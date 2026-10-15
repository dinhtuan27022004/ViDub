/**
 * Logic thuần của trang Tổng quan (prototype AdminDashboard.dc.html, dữ liệu GET /api/v1/admin/stats): tóm tắt
 * mức dùng credit, thang của biểu đồ cột, hàng chờ theo 5 chỗ, nhãn giao dịch và sự cố bằng lời.
 */
import type { AdminStats, AdminStatsOrder, OrderStatus } from '@/api/admin';
import type { StageName } from '@/api/types';
import type { Tone } from '@/shared/theme/tokens';

/** 5 job queued cộng running toàn hệ thống (QUEUE_FULL, docs/spec/06-hợp-đồng-api--04-mã-lỗi.md). */
export const SYSTEM_QUEUE_LIMIT = 5;

export interface DailyPoint {
  /** 2026-10-08 (giờ Việt Nam). */
  date: string;
  credits: number;
}

const WEEKDAYS = ['Chủ nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy'] as const;

function parts(iso: string): [number, number, number] {
  const [y = '1970', m = '1', d = '1'] = iso.split('-');
  return [Number(y), Number(m), Number(d)];
}

/** "Thứ Ba" cho ngày 2026-10-06. */
export function weekdayOf(iso: string): string {
  const [y, m, d] = parts(iso);
  return WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()] ?? '';
}

/** "06/10" */
export function dayMonth(iso: string): string {
  const [, m, d] = parts(iso);
  return `${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}`;
}

/** Số tháng (1–12) của một ngày. */
export function monthOf(iso: string): number {
  return parts(iso)[1];
}

export interface UsageSummary {
  total: number;
  /** Trung bình mỗi ngày, không tính hôm nay vì chưa hết ngày; null khi chỉ có hôm nay. */
  average: number | null;
  peak: DailyPoint | null;
}

export function usageSummary(days: readonly DailyPoint[], today: string): UsageSummary {
  const total = days.reduce((sum, d) => sum + d.credits, 0);
  const full = days.filter((d) => d.date !== today);
  const average = full.length ? Math.round(full.reduce((sum, d) => sum + d.credits, 0) / full.length) : null;
  const peak = days.reduce<DailyPoint | null>((best, d) => ((best?.credits ?? -1) < d.credits ? d : best), null);
  return { total, average, peak };
}

/**
 * Thang trục dọc 4 vạch (0 và 3 vạch đều nhau) với bước tròn 1, 2 hoặc 5 × 10^k, để cột cao nhất nằm dưới
 * vạch trên cùng như prototype (0, 200, 400, 600).
 */
export function chartScale(max: number): { top: number; ticks: number[] } {
  const target = Math.max(3, max) / 3;
  const power = 10 ** Math.floor(Math.log10(target));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= target) ?? 10 * power;
  return { top: step * 3, ticks: [0, step, step * 2, step * 3] };
}

/** Nhóm các ngày liên tiếp theo tháng cho hàng "Tháng 9 · Tháng 10" dưới trục ngang. */
export function monthSpans(days: readonly DailyPoint[]): { month: number; span: number }[] {
  const out: { month: number; span: number }[] = [];
  for (const d of days) {
    const month = monthOf(d.date);
    const last = out[out.length - 1];
    if (last?.month === month) last.span += 1;
    else out.push({ month, span: 1 });
  }
  return out;
}

export interface QueueView {
  limit: number;
  running: number;
  queued: number;
  /** Số chỗ đang dùng (running + queued), tối đa bằng limit trên thanh. */
  used: number;
  free: number;
  /** Nhãn trạng thái hàng chờ. */
  badge: { label: string; tone: Tone };
  /** Câu chính, ví dụ "2 video đang xử lý, 1 video đang xếp hàng." */
  headline: string;
  /** Câu phụ: video mới sẽ ra sao. */
  detail: string;
  /** Video đang chờ người dùng (không chiếm chỗ). */
  waitingUsers: string | null;
  /** Ô của thanh 5 chỗ. */
  slots: ('running' | 'queued' | 'free')[];
}

export function queueView(queue: AdminStats['queue'], limit = SYSTEM_QUEUE_LIMIT): QueueView {
  const running = queue.running;
  const queued = queue.queued;
  const used = running + queued;
  const free = Math.max(0, limit - used);
  const full = used >= limit;
  const badge: QueueView['badge'] = full
    ? { label: 'Đã đầy', tone: 'danger' }
    : used >= limit - 1
      ? { label: 'Gần đầy', tone: 'warning' }
      : { label: 'Bình thường', tone: 'success' };
  const headline =
    used === 0
      ? 'Không có video nào đang xử lý.'
      : queued === 0
        ? `${running} video đang xử lý.`
        : running === 0
          ? `${queued} video đang xếp hàng.`
          : `${running} video đang xử lý, ${queued} video đang xếp hàng.`;
  const detail = full
    ? 'Hàng chờ đã đầy, người tạo video mới được báo thử lại sau ít phút.'
    : queued > 0
      ? `Video mới sẽ xếp sau ${queued} video đang chờ.`
      : 'Video mới được bắt đầu ngay.';
  const waiting: string[] = [];
  if (queue.awaiting_speakers > 0) waiting.push(`${queue.awaiting_speakers} chờ thông tin nhân vật`);
  if (queue.awaiting_review > 0) waiting.push(`${queue.awaiting_review} chờ duyệt phụ đề`);
  const slots: QueueView['slots'] = [];
  for (let i = 0; i < limit; i += 1) slots.push(i < running ? 'running' : i < used ? 'queued' : 'free');
  return {
    limit,
    running,
    queued,
    used,
    free,
    badge,
    headline,
    detail,
    waitingUsers: waiting.length ? `Đang chờ người dùng: ${waiting.join(', ')}.` : null,
    slots,
  };
}

/** Trạng thái đơn mua bằng lời (prototype TX_STATUS). */
export const ORDER_STATUS_META: Record<OrderStatus, { label: string; tone: Tone; hint: string | null }> = {
  succeeded: { label: 'Thành công', tone: 'success', hint: null },
  pending: { label: 'Đang chờ', tone: 'warning', hint: 'Đang chờ xác nhận thanh toán, chưa cộng credit.' },
  failed: { label: 'Thất bại', tone: 'danger', hint: 'Thanh toán không thành công, người dùng chưa bị trừ tiền.' },
  expired: { label: 'Hết hạn', tone: 'neutral', hint: 'Đơn quá hạn thanh toán, chưa cộng credit.' },
  refunded: { label: 'Đã hoàn tiền', tone: 'neutral', hint: 'Tiền đã được hoàn lại cho người dùng.' },
};

/** Đơn cần chú ý: đang chờ hoặc thất bại. */
export function needsAttention(order: AdminStatsOrder): boolean {
  return order.status === 'pending' || order.status === 'failed';
}

/** "5 giao dịch mới nhất: 3 thành công, 1 đang chờ, 1 thất bại." */
export function ordersSummary(orders: readonly AdminStatsOrder[]): string {
  if (orders.length === 0) return 'Chưa có giao dịch nào.';
  const count = (s: OrderStatus) => orders.filter((o) => o.status === s).length;
  const parts = [`${count('succeeded')} thành công`, `${count('pending')} đang chờ`, `${count('failed')} thất bại`];
  const refunded = count('refunded');
  if (refunded) parts.push(`${refunded} đã hoàn tiền`);
  return `${orders.length} giao dịch mới nhất: ${parts.join(', ')}.`;
}

/** Sự cố bằng lời cho quản trị viên; mã lỗi chỉ nằm trong "Chi tiết kỹ thuật". */
const INCIDENT_TEXT: Record<string, string> = {
  TTS_FAILED: 'Chưa lồng được giọng cho một nhân vật',
  LANGUAGE_NOT_SUPPORTED: 'Video nói ngôn ngữ chưa hỗ trợ',
  NO_SPEECH_DETECTED: 'Video không có lời thoại',
  GPU_OUT_OF_MEMORY: 'Máy xử lý thiếu bộ nhớ khi chạy',
  MODEL_LOAD_FAILED: 'Máy xử lý chưa nạp được model',
  WORKER_LOST: 'Máy xử lý mất kết nối giữa chừng',
  STAGE_TIMEOUT: 'Một bước xử lý chạy quá thời gian cho phép',
  FFMPEG_FAILED: 'Lỗi khi đọc hoặc ghép âm thanh, hình ảnh',
  MEDIA_PROBE_FAILED: 'Hệ thống không đọc được video',
};

export function incidentProblem(errorCode: string): string {
  return INCIDENT_TEXT[errorCode] ?? 'Hệ thống gặp sự cố khi xử lý video';
}

export function incidentRefund(credits: number): string {
  return credits > 0 ? `Đã hoàn ${credits} credit` : 'Không trừ credit';
}

/* ------------------------------------------------------------------ "Đánh dấu đã xem" */

/** Khoá localStorage: danh sách job_id sự cố quản trị viên đã xem (chỉ nhắc việc trên máy này). */
export const SEEN_STORAGE_KEY = 'vd-admin-incidents-seen';
const SEEN_LIMIT = 200;

export function readSeen(storage: Pick<Storage, 'getItem'> | null): Set<string> {
  try {
    const raw = storage?.getItem(SEEN_STORAGE_KEY);
    if (!raw) return new Set();
    const parsed: unknown = JSON.parse(raw);
    return new Set(Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : []);
  } catch {
    return new Set();
  }
}

export function writeSeen(storage: Pick<Storage, 'setItem'> | null, seen: ReadonlySet<string>): void {
  try {
    storage?.setItem(SEEN_STORAGE_KEY, JSON.stringify([...seen].slice(-SEEN_LIMIT)));
  } catch {
    // Trình duyệt chặn lưu trữ: chỉ mất phần ghi nhớ, trang vẫn chạy.
  }
}

/** localStorage nếu dùng được (chế độ riêng tư có thể ném lỗi khi truy cập). */
export function browserStorage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage;
  } catch {
    return null;
  }
}

/* ------------------------------------------------------------------ máy xử lý chính */


/** Việc máy xử lý đang làm theo khâu, viết bằng lời (không hiện tên khâu hay adapter). */
const STAGE_ACTIVITY: Record<StageName, string> = {
  extract: 'Đang đọc video',
  separate: 'Đang tách lời thoại khỏi nhạc nền',
  asr: 'Đang nghe lời thoại',
  diarize: 'Đang nhận ra từng nhân vật',
  translate: 'Đang dịch sang tiếng Việt',
  tts: 'Đang lồng giọng',
  mix: 'Đang ghép video',
};

/** "Đang lồng giọng cho “Clip tiếng Anh 03” của Minh Anh." */
export function gpuActivity(stage: StageName | null, title: string | null, owner: string | null): string {
  const what = stage ? STAGE_ACTIVITY[stage] : 'Đang xử lý';
  if (!title) return `${what}.`;
  return owner ? `${what} cho “${title}” của ${owner}.` : `${what} cho “${title}”.`;
}

/* ------------------------------------------------------------------ ảnh đại diện */

/** 8 sắc độ (độ oklch) cho ảnh đại diện chữ cái, như bảng màu COLORS của prototype (cam, xanh, lục, hồng…). */
const AVATAR_HUES = [45, 260, 170, 350, 290, 20, 210, 25] as const;

/**
 * Màu nền ảnh đại diện theo tên, cố định cho mỗi người (băm tên như colorOf() của prototype). oklch độ sáng 52%
 * nên chữ trắng đọc được ở cả giao diện sáng và tối.
 */
export function avatarColor(name: string): string {
  let h = 0;
  for (const ch of name) h = (h * 31 + (ch.codePointAt(0) ?? 0)) >>> 0;
  const hue = AVATAR_HUES[h % AVATAR_HUES.length] ?? 260;
  return `oklch(52% 0.15 ${hue})`;
}
