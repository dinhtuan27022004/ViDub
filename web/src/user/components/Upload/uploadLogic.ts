/**
 * Logic thuần của trang Tải lên và xử lý (prototype JobProgress.dc.html, F01, F05): kiểm tra file phía trình
 * duyệt, tracker từ "Tải video lên" tới "Xem video lồng tiếng" (lồng tiếng trước, sửa sau: docs/adr/1010), phần
 * trăm tổng và thời gian còn lại.
 */
import type { Job, Stage, StageName } from '@/api/types';
import { formatDuration, formatFileSize, formatRemaining } from '@/shared/format';

import { userStepOf } from '../Jobs/jobPresentation';

/* ------------------------------------------------------------------ kiểm tra file */

export const VIDEO_EXTENSIONS = ['mp4', 'mkv', 'mov', 'webm'] as const;

/** accept của ô chọn file. */
export const VIDEO_ACCEPT = '.mp4,.mkv,.mov,.webm,video/mp4,video/x-matroska,video/quicktime,video/webm';

export interface UploadLimits {
  /** MB (1 MB = 1024 × 1024 byte, như trình duyệt). */
  maxUploadMb: number;
  /** Giây. */
  maxDuration: number;
}

export const DEFAULT_LIMITS: UploadLimits = { maxUploadMb: 2048, maxDuration: 1800 };

export interface FileProblem {
  title: string;
  text: string;
}

export function fileExtension(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot >= 0 ? name.slice(dot + 1).toLowerCase() : '';
}

/** Tên video trên giao diện trước khi máy chủ đặt tên: tên file bỏ đuôi. */
export function titleFromFilename(name: string): string {
  const dot = name.lastIndexOf('.');
  const stem = dot > 0 ? name.slice(0, dot) : name;
  return stem || name;
}

/**
 * Kiểm tra file trước khi gửi: đuôi (MP4, MKV, MOV, WEBM), dung lượng và độ dài (khi trình duyệt đọc được).
 * Trả null khi dùng được.
 */
export function checkVideoFile(
  file: { name: string; size: number },
  duration: number | null,
  limits: UploadLimits = DEFAULT_LIMITS,
): FileProblem | null {
  const ext = fileExtension(file.name);
  const sizeText = formatFileSize(file.size);
  if (!(VIDEO_EXTENSIONS as readonly string[]).includes(ext)) {
    return {
      title: 'Chưa đọc được file này',
      text: `${file.name} (${sizeText}). Bạn chọn video MP4, MKV, MOV hoặc WEBM nhé.`,
    };
  }
  if (file.size > limits.maxUploadMb * 1024 * 1024) {
    return {
      title: `Video lớn hơn ${limits.maxUploadMb} MB`,
      text: `${file.name} (${sizeText}). Bạn chọn video nhỏ hơn hoặc xuất lại với dung lượng thấp hơn nhé.`,
    };
  }
  if (duration !== null && duration > limits.maxDuration) {
    const minutes = Math.round(limits.maxDuration / 60);
    return {
      title: `Video dài quá ${minutes} phút`,
      text: `${file.name} dài ${formatDuration(duration)}. Bạn cắt video ngắn hơn ${minutes} phút rồi tải lên lại nhé.`,
    };
  }
  if (file.size === 0) {
    return { title: 'Chưa đọc được file này', text: `${file.name} trống. Bạn chọn video khác nhé.` };
  }
  return null;
}

/**
 * Đọc độ dài video ngay trên trình duyệt (không gửi gì lên máy chủ). Trình duyệt không đọc được (ví dụ codec lạ
 * trong MKV) thì trả null: máy chủ vẫn kiểm bằng ffprobe khi nhận file.
 */
export function readVideoDuration(file: Blob, timeoutMs = 8000): Promise<number | null> {
  return new Promise((resolve) => {
    if (typeof document === 'undefined' || typeof URL.createObjectURL !== 'function') {
      resolve(null);
      return;
    }
    const video = document.createElement('video');
    const url = URL.createObjectURL(file);
    let done = false;
    const finish = (value: number | null) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      video.removeAttribute('src');
      video.load();
      URL.revokeObjectURL(url);
      resolve(value);
    };
    const timer = setTimeout(() => finish(null), timeoutMs);
    video.preload = 'metadata';
    video.muted = true;
    video.onloadedmetadata = () => finish(Number.isFinite(video.duration) && video.duration > 0 ? video.duration : null);
    video.onerror = () => finish(null);
    video.src = url;
  });
}

/* ------------------------------------------------------------------ tracker */

export type TrackerState = 'pending' | 'running' | 'done' | 'failed' | 'stopped' | 'next';

export interface TrackerItem {
  label: string;
  state: TrackerState;
  /** 0–1. */
  fraction: number;
  stateText: string;
}

export interface TrackerView {
  title: string;
  /** 0–100. */
  percent: number;
  items: TrackerItem[];
  /** Đã lồng tiếng xong, sẵn sàng xem video. */
  ready: boolean;
  tone: 'primary' | 'success' | 'danger' | 'neutral';
  /** Nhãn tròn trên tiêu đề ("Đang tải lên", "Đang xếp hàng", "Xong"...). */
  badge: string;
}

/** Nhãn mặc định theo sắc thái của tracker. */
const TONE_BADGE: Record<TrackerView['tone'], string> = {
  primary: 'Đang xử lý',
  success: 'Sẵn sàng',
  danger: 'Gặp sự cố',
  neutral: 'Đã dừng',
};

/** Các nhóm khâu từ sau khi tải lên tới khi có video lồng tiếng (mục 2–7 của tracker). */
const GROUPS: readonly { label: string; stages: readonly StageName[] }[] = [
  { label: 'Tách lời khỏi nhạc nền', stages: ['extract', 'separate'] },
  { label: 'Nhận dạng lời thoại', stages: ['asr'] },
  { label: 'Nhận ra nhân vật', stages: ['diarize'] },
  { label: 'Đọc hiểu và dịch phụ đề', stages: ['translate'] },
  { label: 'Lồng giọng tiếng Việt', stages: ['tts'] },
  { label: 'Ghép thành video', stages: ['mix'] },
];

const UPLOAD_LABEL = 'Tải video lên';
const RESULT_LABEL = 'Xem video lồng tiếng';

function isDone(stage: Stage | undefined): boolean {
  return stage?.status === 'done' || stage?.status === 'skipped';
}

function stateText(state: TrackerState, fraction: number): string {
  switch (state) {
    case 'done':
      return 'Xong';
    case 'failed':
      return 'Gặp sự cố';
    case 'running':
      return `${Math.round(fraction * 100)}%`;
    case 'next':
      return 'Sẵn sàng';
    case 'stopped':
      return 'Đã dừng';
    case 'pending':
      return 'Chưa bắt đầu';
  }
}

function item(label: string, state: TrackerState, fraction: number, text?: string): TrackerItem {
  return { label, state, fraction, stateText: text ?? stateText(state, fraction) };
}

/** Phần trăm khi chưa có job: trung bình các mục trừ mục cuối (Xem video). */
function percentOf(items: readonly TrackerItem[]): number {
  const work = items.slice(0, -1);
  return Math.round((work.reduce((sum, x) => sum + (x.state === 'done' ? 1 : x.fraction), 0) / work.length) * 100);
}

export type UploadMoment =
  | { kind: 'uploading'; fraction: number }
  | { kind: 'checking' }
  | { kind: 'failed'; fraction: number; title: string }
  | { kind: 'cancelled' };

/** Tracker khi file còn đang gửi (chưa có job). */
export function uploadTracker(moment: UploadMoment): TrackerView {
  const rest = GROUPS.map((g) => item(g.label, 'pending', 0));
  let first: TrackerItem;
  let title: string;
  let tone: TrackerView['tone'] = 'primary';
  switch (moment.kind) {
    case 'uploading':
      first = item(UPLOAD_LABEL, 'running', moment.fraction);
      title = `Đang tải lên ${Math.floor(moment.fraction * 100)}%`;
      break;
    case 'checking':
      first = item(UPLOAD_LABEL, 'running', 1, 'Đang kiểm tra video');
      title = 'Đang kiểm tra video';
      break;
    case 'failed':
      first = item(UPLOAD_LABEL, 'failed', moment.fraction);
      title = moment.title;
      tone = 'danger';
      break;
    case 'cancelled':
      first = item(UPLOAD_LABEL, 'stopped', 0, 'Đã huỷ');
      title = 'Đã huỷ tải lên';
      tone = 'neutral';
      break;
  }
  const items = [first, ...rest, item(RESULT_LABEL, 'pending', 0)];
  const badge =
    moment.kind === 'uploading' || moment.kind === 'checking'
      ? 'Đang tải lên'
      : moment.kind === 'cancelled'
        ? 'Đã huỷ'
        : TONE_BADGE[tone];
  return { title, percent: percentOf(items), items, ready: false, tone, badge };
}

/** Tracker của một job đã tạo (theo stages và trạng thái, cập nhật qua SSE). */
export function jobTracker(job: Job): TrackerView {
  const byName = new Map(job.stages.map((s) => [s.name, s]));
  const groupItems = GROUPS.map((g) => {
    const stages = g.stages.map((name) => byName.get(name));
    const fraction = stages.reduce((sum, s) => sum + (isDone(s) ? 1 : (s?.progress ?? 0)), 0) / stages.length;
    if (stages.some((s) => s?.status === 'failed')) return item(g.label, 'failed', fraction);
    if (stages.every(isDone)) return item(g.label, 'done', 1);
    if (stages.some((s) => s?.status === 'running')) return item(g.label, 'running', fraction);
    if (stages.some(isDone)) {
      return job.status === 'cancelled' ? item(g.label, 'stopped', fraction) : item(g.label, 'running', fraction);
    }
    return item(g.label, 'pending', 0);
  });
  const ready = job.status === 'completed';
  const last = ready ? item(RESULT_LABEL, 'next', 0) : item(RESULT_LABEL, 'pending', 0);
  const items = [item(UPLOAD_LABEL, 'done', 1), ...groupItems, last];
  const running = groupItems.find((x) => x.state === 'running');
  const anyFail = groupItems.some((x) => x.state === 'failed');

  let title: string;
  let tone: TrackerView['tone'] = 'primary';
  switch (job.status) {
    case 'queued':
      title = 'Đang chờ xử lý';
      break;
    case 'running':
      title = running ? `Hệ thống đang xử lý: ${running.label.toLowerCase()}` : 'Hệ thống đang xử lý';
      break;
    case 'awaiting_speakers':
      // Job cũ (trước docs/adr/1010) dừng chờ chọn giọng: bấm "Lồng tiếng tiếp" để chạy hết.
      title = 'Video đang chờ bạn lồng tiếng tiếp';
      tone = 'neutral';
      break;
    case 'awaiting_review':
      title = job.pause_reason ? 'Cần bạn sửa một chút trước khi lồng giọng' : 'Phụ đề đã sẵn sàng, đang chờ bạn';
      tone = 'neutral';
      break;
    case 'completed':
      title = 'Đã lồng tiếng xong';
      tone = 'success';
      break;
    case 'failed':
      title = anyFail || !ready ? 'Xử lý gặp sự cố' : 'Lồng tiếng dừng lại vì gặp sự cố';
      tone = 'danger';
      break;
    case 'cancelled':
      title = 'Bạn đã huỷ lồng tiếng';
      tone = 'neutral';
      break;
  }
  const badge: Partial<Record<Job['status'], string>> = {
    queued: 'Đang xếp hàng',
    awaiting_speakers: 'Chờ bạn',
    awaiting_review: 'Chờ bạn sửa',
    completed: 'Xong',
    cancelled: 'Đã huỷ',
  };
  const percent = ready ? 100 : Math.round(Math.min(1, Math.max(0, job.progress)) * 100);
  return { title, percent, items, ready, tone, badge: badge[job.status] ?? TONE_BADGE[tone] };
}

/* ------------------------------------------------------------------ thời gian còn lại */

/**
 * Thời gian (giây, GPU) của từng khâu với video 5:12: tách nhạc tới nhận ra nhân vật theo prototype TECH; dịch
 * (LLM qua API, gồm đọc hiểu kịch bản và soát lại) ước 90 giây; lồng giọng khoảng 1,95 lần độ dài video (ADR 0999);
 * ghép video 30 giây.
 */
const REF_SECONDS: Record<StageName, number> = {
  extract: 3,
  separate: 36,
  asr: 58,
  diarize: 25,
  translate: 90,
  tts: 609,
  mix: 30,
};
const REF_DURATION = 312.48;
const ALL_STAGES: readonly StageName[] = ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'];

/**
 * Số giây còn lại tới khi video lồng tiếng xong: khâu đang chạy ước theo tốc độ thật (đã chạy / tiến độ), khâu sau
 * ước theo độ dài video. null khi không ước được (job không chạy).
 */
export function secondsUntilDone(job: Job): number | null {
  if (job.status !== 'running') return null;
  const scale = (job.input.duration ?? REF_DURATION) / REF_DURATION;
  let total = 0;
  let counted = false;
  for (const name of ALL_STAGES) {
    const stage = job.stages.find((s) => s.name === name);
    if (!stage || isDone(stage)) continue;
    const ref = REF_SECONDS[name] * scale;
    if (stage.status === 'running') {
      const p = Math.min(0.99, Math.max(0, stage.progress));
      const measured = stage.elapsed_sec !== null && p >= 0.05 ? (stage.elapsed_sec * (1 - p)) / p : null;
      total += measured ?? ref * (1 - p);
    } else {
      total += ref;
    }
    counted = true;
  }
  return counted ? total : null;
}

/** Dòng dưới tracker: thời gian còn lại, chỗ trong hàng chờ hoặc bước đang làm. */
export function trackerSubline(job: Job): string | null {
  if (job.status === 'queued') {
    return job.queue_position && job.queue_position > 1
      ? `Đang xếp hàng · Trước bạn còn ${job.queue_position - 1} video`
      : 'Đang xếp hàng · Sắp bắt đầu';
  }
  if (job.status !== 'running') return null;
  if (job.cancel_requested) return 'Hệ thống đang dừng trong vài giây.';
  const left = secondsUntilDone(job);
  if (left !== null) return `${formatRemaining(left)}, rồi bạn xem được video lồng tiếng`;
  const step = userStepOf(job.current_stage);
  return `Bước ${step.n} trên 4 · ${step.label}`;
}

/** Dòng dưới tracker khi đang gửi file: "30,1 MB / 48,6 MB · Còn khoảng 5 giây". */
export function uploadSubline(loaded: number, total: number, bytesPerSecond: number | null): string {
  const sent = `${formatFileSize(loaded)} / ${formatFileSize(total)}`;
  if (!bytesPerSecond || bytesPerSecond <= 0 || total <= loaded) return sent;
  const seconds = Math.max(1, Math.round((total - loaded) / bytesPerSecond));
  const left = seconds < 60 ? `Còn khoảng ${seconds} giây` : `Còn khoảng ${Math.ceil(seconds / 60)} phút`;
  return `${sent} · ${left}`;
}
