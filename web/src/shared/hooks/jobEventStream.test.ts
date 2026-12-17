import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { JobEvent } from '@/api/events';

import { JobEventStream, type EventSourceLike, type JobEventConnection } from './jobEventStream';

/** EventSource giả: test tự gọi open/emit/fail như trình duyệt. */
class FakeEventSource implements EventSourceLike {
  static instances: FakeEventSource[] = [];
  readyState = 0;
  onopen: EventSourceLike['onopen'] = null;
  onerror: EventSourceLike['onerror'] = null;
  closed = false;
  private listeners = new Map<string, ((ev: MessageEvent<string>) => void)[]>();

  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (ev: MessageEvent<string>) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close() {
    this.closed = true;
    this.readyState = 2;
  }

  open() {
    this.readyState = 1;
    this.onopen?.call(this, new Event('open'));
  }

  emit(type: string, data: unknown, lastEventId = '') {
    const raw = typeof data === 'string' ? data : JSON.stringify(data);
    for (const listener of this.listeners.get(type) ?? []) {
      listener({ data: raw, lastEventId } as MessageEvent<string>);
    }
  }

  /** Lỗi mạng: trình duyệt tự nối lại (CONNECTING) hoặc bỏ cuộc (CLOSED). */
  fail(fatal: boolean) {
    this.readyState = fatal ? 2 : 0;
    this.onerror?.call(this, new Event('error'));
  }
}

function latest(): FakeEventSource {
  const source = FakeEventSource.instances.at(-1);
  if (!source) throw new Error('chưa có EventSource');
  return source;
}

interface Harness {
  stream: JobEventStream;
  events: JobEvent[];
  states: JobEventConnection[];
  resyncs: number;
  poll: ReturnType<typeof vi.fn<() => Promise<'continue' | 'stop'>>>;
}

function setup(pollResult: 'continue' | 'stop' = 'continue'): Harness {
  const harness: Harness = {
    stream: undefined as unknown as JobEventStream,
    events: [],
    states: [],
    resyncs: 0,
    poll: vi.fn<() => Promise<'continue' | 'stop'>>().mockResolvedValue(pollResult),
  };
  harness.stream = new JobEventStream({
    url: '/api/v1/jobs/job_7k2m9qxa/events',
    eventSourceFactory: (url) => new FakeEventSource(url),
    onEvent: (event) => harness.events.push(event),
    onStateChange: (state) => harness.states.push(state),
    onResync: () => {
      harness.resyncs += 1;
    },
    poll: harness.poll,
    random: () => 0.5,
  });
  return harness;
}

beforeEach(() => {
  FakeEventSource.instances = [];
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('JobEventStream', () => {
  it('mở EventSource tới luồng của job và chuyển sự kiện đã parse', () => {
    const h = setup();
    h.stream.start();
    expect(latest().url).toBe('/api/v1/jobs/job_7k2m9qxa/events');
    latest().open();
    latest().emit('job.status', { job_id: 'job_7k2m9qxa', status: 'running', previous: null });
    latest().emit('stage.progress', { job_id: 'job_7k2m9qxa', stage: 'asr', progress: 0.43 }, '1791369553000-0');
    latest().emit('stage.progress', '{không phải json', '1791369554000-0');
    expect(h.states).toEqual(['connecting', 'open']);
    expect(h.events.map((e) => [e.type, e.id])).toEqual([
      ['job.status', null],
      ['stage.progress', '1791369553000-0'],
    ]);
    expect(h.stream.lastId).toBe('1791369554000-0');
    expect(h.resyncs).toBe(0);
    h.stream.stop();
  });

  it('trình duyệt tự nối lại (gửi Last-Event-ID): không tải lại dữ liệu, lỗi liên tục thì hỏi job mỗi 3 giây', async () => {
    const h = setup();
    h.stream.start();
    const source = latest();
    source.open();
    source.emit('stage.started', { job_id: 'j', stage: 'asr' }, '1-0');

    source.fail(false);
    expect(h.stream.connection).toBe('reconnecting');
    source.fail(false);
    expect(h.poll).not.toHaveBeenCalled();
    source.fail(false);
    expect(h.stream.connection).toBe('polling');
    await vi.advanceTimersByTimeAsync(0);
    expect(h.poll).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(3000);
    expect(h.poll).toHaveBeenCalledTimes(2);

    // Cùng EventSource nối lại được: dừng hỏi, không cần tải lại vì đã có Last-Event-ID.
    source.open();
    expect(h.stream.connection).toBe('open');
    await vi.advanceTimersByTimeAsync(10_000);
    expect(h.poll).toHaveBeenCalledTimes(2);
    expect(h.resyncs).toBe(0);
    expect(FakeEventSource.instances).toHaveLength(1);
    h.stream.stop();
  });

  it('EventSource bỏ cuộc: mở kết nối mới sau thời gian chờ tăng dần và tải lại dữ liệu khi nối được', async () => {
    const h = setup();
    h.stream.start();
    latest().open();
    latest().fail(true);
    expect(latest().closed).toBe(true);
    expect(h.stream.connection).toBe('polling');

    await vi.advanceTimersByTimeAsync(999);
    expect(FakeEventSource.instances).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeEventSource.instances).toHaveLength(2);

    // Lần hai cũng hỏng: chờ gấp đôi.
    latest().fail(true);
    await vi.advanceTimersByTimeAsync(1999);
    expect(FakeEventSource.instances).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeEventSource.instances).toHaveLength(3);

    latest().open();
    expect(h.stream.connection).toBe('open');
    expect(h.resyncs).toBe(1);
    h.stream.stop();
  });

  it('không có sự kiện hay ping quá 45 giây thì coi như mất kết nối', async () => {
    const h = setup();
    h.stream.start();
    latest().open();
    await vi.advanceTimersByTimeAsync(30_000);
    latest().emit('ping', { at: '2026-10-07T10:50:25Z' });
    await vi.advanceTimersByTimeAsync(44_000);
    expect(FakeEventSource.instances).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(FakeEventSource.instances[0]?.closed).toBe(true);
    expect(h.stream.connection).toBe('polling');
    await vi.advanceTimersByTimeAsync(1_000);
    expect(FakeEventSource.instances).toHaveLength(2);
    h.stream.stop();
  });

  it('job không còn hoặc hết phiên (poll trả stop): dừng hẳn', async () => {
    const h = setup('stop');
    h.stream.start();
    latest().fail(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(h.poll).toHaveBeenCalledTimes(1);
    expect(h.stream.connection).toBe('closed');
    await vi.advanceTimersByTimeAsync(60_000);
    expect(FakeEventSource.instances).toHaveLength(1);
  });

  it('dừng rồi bắt đầu hỏi lại khi lượt hỏi cũ chưa xong: chỉ còn một vòng hỏi', async () => {
    const h = setup();
    let release: ((value: 'continue') => void) | null = null;
    h.poll.mockImplementationOnce(() => new Promise((resolve) => (release = resolve)));
    h.stream.start();
    const source = latest();
    source.fail(false);
    source.fail(false);
    source.fail(false); // bắt đầu hỏi, lượt đầu còn treo
    expect(h.poll).toHaveBeenCalledTimes(1);
    source.open(); // dừng hỏi
    source.fail(false);
    source.fail(false);
    source.fail(false); // hỏi lại: lượt mới
    expect(h.poll).toHaveBeenCalledTimes(2);
    (release as ((value: 'continue') => void) | null)?.('continue');
    await vi.advanceTimersByTimeAsync(3000);
    expect(h.poll).toHaveBeenCalledTimes(3);
    await vi.advanceTimersByTimeAsync(3000);
    expect(h.poll).toHaveBeenCalledTimes(4);
    h.stream.stop();
  });

  it('stop() đóng kết nối và huỷ mọi hẹn giờ', async () => {
    const h = setup();
    h.stream.start();
    latest().open();
    latest().fail(true);
    h.stream.stop();
    expect(h.stream.connection).toBe('closed');
    await vi.advanceTimersByTimeAsync(120_000);
    expect(FakeEventSource.instances).toHaveLength(1);
    expect(h.poll.mock.calls.length).toBeLessThanOrEqual(1);
    // Sự kiện tới sau khi dừng bị bỏ qua.
    FakeEventSource.instances[0]?.emit('job.status', { job_id: 'j', status: 'completed' });
    expect(h.events).toHaveLength(0);
  });
});
