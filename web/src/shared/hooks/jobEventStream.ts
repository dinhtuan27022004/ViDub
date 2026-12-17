/**
 * Quản lý kết nối SSE của một job, không phụ thuộc React (useJobEvents bọc lớp này; unit test dùng
 * EventSource giả).
 *
 * Theo hợp đồng (docs/spec/06-hợp-đồng-api--01-quy-ước-chung.md, mục SSE):
 * - Dùng EventSource; khi rớt mạng trình duyệt tự nối lại và tự gửi header Last-Event-ID nên nhận bù đủ sự kiện.
 * - EventSource bỏ cuộc (máy chủ trả lỗi HTTP, proxy 502) hoặc im lặng quá lâu (không có ping 15 giây/lần) thì
 *   tự mở kết nối mới sau thời gian chờ tăng dần. Kết nối mới không gửi được Last-Event-ID nên khi mở lại sẽ gọi
 *   `onResync` để tải lại job, câu thoại, nhân vật (nhánh "id quá cũ" của hợp đồng).
 * - Lỗi liên tục thì hỏi GET /api/v1/jobs/{job_id} mỗi 3 giây cho tới khi SSE nối lại.
 */
import { JOB_EVENT_NAMES, type JobEvent, type JobEventName } from '@/api/events';

/** Trạng thái kết nối để trang hiện "Đang kết nối lại…" nếu cần. */
export type JobEventConnection = 'connecting' | 'open' | 'reconnecting' | 'polling' | 'closed';

/** Phần của EventSource mà lớp này dùng (để thay bằng bản giả khi test). */
export interface EventSourceLike {
  readonly readyState: number;
  onopen: ((this: EventSourceLike, ev: Event) => unknown) | null;
  onerror: ((this: EventSourceLike, ev: Event) => unknown) | null;
  addEventListener(type: string, listener: (ev: MessageEvent<string>) => void): void;
  close(): void;
}

export type EventSourceFactory = (url: string) => EventSourceLike;

/** readyState của EventSource. */
const CLOSED = 2;

export interface JobEventStreamOptions {
  url: string;
  onEvent: (event: JobEvent) => void;
  onStateChange?: (state: JobEventConnection) => void;
  /** Kết nối lại bằng EventSource mới (mất Last-Event-ID): trang cần tải lại dữ liệu của job. */
  onResync?: () => void;
  /** Hỏi trạng thái job khi SSE lỗi; trả 'stop' để dừng hẳn (job không còn, hết phiên). */
  poll: () => Promise<'continue' | 'stop'>;
  eventSourceFactory?: EventSourceFactory;
  /** Chu kỳ hỏi dự phòng (mặc định 3 giây theo hợp đồng). */
  pollIntervalMs?: number;
  /** Số lần lỗi liên tiếp trước khi bắt đầu hỏi dự phòng. */
  errorThreshold?: number;
  /** Thời gian chờ trước lần kết nối lại đầu tiên, nhân đôi mỗi lần, tối đa maxBackoffMs. */
  initialBackoffMs?: number;
  maxBackoffMs?: number;
  /** Không nhận được gì (kể cả ping 15 giây) quá thời gian này thì coi như mất kết nối. */
  heartbeatTimeoutMs?: number;
  /** Nguồn số ngẫu nhiên cho độ lệch thời gian chờ (test truyền hàm cố định). */
  random?: () => number;
}

const defaultFactory: EventSourceFactory = (url) => new EventSource(url) as unknown as EventSourceLike;

export class JobEventStream {
  private readonly opts: Required<Omit<JobEventStreamOptions, 'onStateChange' | 'onResync'>> &
    Pick<JobEventStreamOptions, 'onStateChange' | 'onResync'>;
  private source: EventSourceLike | null = null;
  private state: JobEventConnection = 'closed';
  private stopped = true;
  private consecutiveErrors = 0;
  private reconnectAttempt = 0;
  private needsResync = false;
  private everOpened = false;
  private lastEventId: string | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private heartbeatTimer: ReturnType<typeof setTimeout> | null = null;
  private pollTimer: ReturnType<typeof setTimeout> | null = null;
  private polling = false;
  /** Tăng mỗi lần bắt đầu hoặc dừng hỏi dự phòng; vòng hỏi cũ thấy khác số thì tự dừng. */
  private pollGeneration = 0;

  constructor(options: JobEventStreamOptions) {
    this.opts = {
      eventSourceFactory: defaultFactory,
      pollIntervalMs: 3000,
      errorThreshold: 3,
      initialBackoffMs: 1000,
      maxBackoffMs: 30_000,
      heartbeatTimeoutMs: 45_000,
      random: Math.random,
      ...options,
    };
  }

  /** Id của sự kiện cuối cùng đã nhận (id của Redis Stream). */
  get lastId(): string | null {
    return this.lastEventId;
  }

  get connection(): JobEventConnection {
    return this.state;
  }

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.setState('connecting');
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    this.closeSource();
    this.clearTimer('reconnectTimer');
    this.clearTimer('heartbeatTimer');
    this.stopPolling();
    this.setState('closed');
  }

  private setState(next: JobEventConnection): void {
    if (this.state === next) return;
    this.state = next;
    this.opts.onStateChange?.(next);
  }

  private clearTimer(name: 'reconnectTimer' | 'heartbeatTimer' | 'pollTimer'): void {
    const timer = this[name];
    if (timer !== null) {
      clearTimeout(timer);
      this[name] = null;
    }
  }

  private closeSource(): void {
    const source = this.source;
    if (!source) return;
    source.onopen = null;
    source.onerror = null;
    source.close();
    this.source = null;
  }

  private connect(): void {
    if (this.stopped) return;
    this.closeSource();
    const source = this.opts.eventSourceFactory(this.opts.url);
    this.source = source;
    source.onopen = () => this.handleOpen(source);
    source.onerror = () => this.handleError(source);
    for (const name of JOB_EVENT_NAMES) {
      source.addEventListener(name, (ev) => this.handleMessage(source, name, ev));
    }
    this.armHeartbeat();
  }

  private handleOpen(source: EventSourceLike): void {
    if (this.stopped || source !== this.source) return;
    this.consecutiveErrors = 0;
    this.reconnectAttempt = 0;
    this.stopPolling();
    this.setState('open');
    this.armHeartbeat();
    const resync = this.needsResync || (this.everOpened && this.lastEventId === null);
    this.everOpened = true;
    this.needsResync = false;
    if (resync) this.opts.onResync?.();
  }

  private handleMessage(source: EventSourceLike, name: JobEventName, ev: MessageEvent<string>): void {
    if (this.stopped || source !== this.source) return;
    this.armHeartbeat();
    const id = ev.lastEventId ? ev.lastEventId : null;
    if (id) this.lastEventId = id;
    let data: unknown;
    try {
      data = JSON.parse(ev.data);
    } catch {
      return;
    }
    if (!data || typeof data !== 'object') return;
    this.opts.onEvent({ type: name, data, id } as JobEvent);
  }

  private handleError(source: EventSourceLike): void {
    if (this.stopped || source !== this.source) return;
    this.consecutiveErrors += 1;
    if (source.readyState === CLOSED) {
      // Trình duyệt không tự nối lại nữa: mở EventSource mới sau thời gian chờ.
      this.dropAndReconnect();
      return;
    }
    // Trình duyệt đang tự nối lại (sẽ gửi Last-Event-ID).
    if (this.consecutiveErrors >= this.opts.errorThreshold) {
      this.startPolling();
    } else {
      this.setState('reconnecting');
    }
  }

  /** Bỏ kết nối hiện tại, hỏi dự phòng trong lúc chờ, rồi mở EventSource mới. */
  private dropAndReconnect(): void {
    this.closeSource();
    this.clearTimer('heartbeatTimer');
    this.needsResync = true;
    this.startPolling();
    this.scheduleReconnect();
  }

  private scheduleReconnect(): void {
    if (this.stopped || this.reconnectTimer !== null) return;
    const base = Math.min(this.opts.maxBackoffMs, this.opts.initialBackoffMs * 2 ** this.reconnectAttempt);
    // Lệch ±20% để nhiều tab không cùng nối lại một lúc.
    const delay = Math.round(base * (0.8 + 0.4 * this.opts.random()));
    this.reconnectAttempt += 1;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (this.stopped) return;
      this.connect();
    }, delay);
  }

  private armHeartbeat(): void {
    this.clearTimer('heartbeatTimer');
    if (this.stopped || this.opts.heartbeatTimeoutMs <= 0) return;
    this.heartbeatTimer = setTimeout(() => {
      this.heartbeatTimer = null;
      if (this.stopped || !this.source) return;
      // Không có ping quá lâu: kết nối có thể đã chết mà trình duyệt chưa biết.
      this.dropAndReconnect();
    }, this.opts.heartbeatTimeoutMs);
  }

  private startPolling(): void {
    if (this.stopped) return;
    this.setState('polling');
    if (this.polling) return;
    this.polling = true;
    this.pollGeneration += 1;
    void this.pollOnce(this.pollGeneration);
  }

  private stopPolling(): void {
    this.polling = false;
    this.pollGeneration += 1;
    this.clearTimer('pollTimer');
  }

  /** Vòng hỏi `generation` còn hiệu lực (đọc lại sau mỗi lần await vì stop() có thể được gọi giữa chừng). */
  private isPolling(generation: number): boolean {
    return !this.stopped && this.polling && generation === this.pollGeneration;
  }

  private async pollOnce(generation: number): Promise<void> {
    if (!this.isPolling(generation)) return;
    let verdict: 'continue' | 'stop';
    try {
      verdict = await this.opts.poll();
    } catch {
      verdict = 'continue';
    }
    if (!this.isPolling(generation)) return;
    if (verdict === 'stop') {
      this.stop();
      return;
    }
    this.pollTimer = setTimeout(() => {
      this.pollTimer = null;
      void this.pollOnce(generation);
    }, this.opts.pollIntervalMs);
  }
}
