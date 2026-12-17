/**
 * Cách nói về một video cho người dùng (dùng chung cho Trang chủ, Dự án của tôi và Tải lên và xử lý): 4 bước
 * người dùng thấy thay cho 7 khâu kỹ thuật, tên ngôn ngữ, tên bộ giọng thay cho tên adapter, dòng credit của
 * từng video. Không hàm nào trả về mã lỗi, tên khâu hay tên adapter.
 */
import type { Job, JobBilling, JobListItem, JobStatus, SourceLang, StageName } from '@/api/types';
import { formatCredits, formatDuration } from '@/shared/format';

/** Bốn bước người dùng thấy (prototype STEPS), mỗi bước gồm vài khâu kỹ thuật. */
export interface UserStep {
  n: 1 | 2 | 3 | 4;
  label: string;
  stages: readonly StageName[];
}

const FIRST_STEP: UserStep = { n: 1, label: 'Phân tích âm thanh', stages: ['extract', 'separate'] };

export const USER_STEPS: readonly UserStep[] = [
  FIRST_STEP,
  { n: 2, label: 'Chép và dịch lời thoại', stages: ['asr', 'diarize', 'translate'] },
  { n: 3, label: 'Lồng giọng tiếng Việt', stages: ['tts'] },
  { n: 4, label: 'Ghép thành video', stages: ['mix'] },
];

/** Bước người dùng chứa khâu kỹ thuật (khâu null coi như bước 1). */
export function userStepOf(stage: StageName | null | undefined): UserStep {
  const found = stage ? USER_STEPS.find((step) => step.stages.includes(stage)) : undefined;
  return found ?? FIRST_STEP;
}

/** Khâu đầu tiên chưa xong của job (khâu lỗi, đang chạy hoặc đang chờ); null khi mọi khâu đã xong. */
export function firstUnfinishedStage(job: Pick<Job, 'stages'>): StageName | null {
  const stage = job.stages.find((s) => s.status !== 'done' && s.status !== 'skipped');
  return stage ? stage.name : null;
}

/** Tên các bước đã xong trọn vẹn trước bước chứa `stage` ("Phân tích âm thanh, Chép và dịch lời thoại"). */
export function keptStepLabels(stage: StageName | null): string[] {
  const step = userStepOf(stage);
  return USER_STEPS.filter((s) => s.n < step.n).map((s) => s.label);
}

/* ------------------------------------------------------------------ ngôn ngữ */

const LANG_NAMES: Record<string, string> = { en: 'Tiếng Anh', zh: 'Tiếng Trung' };

/** Lựa chọn của ô "Ngôn ngữ trong video". */
export const SOURCE_LANG_OPTIONS: readonly { value: SourceLang; label: string }[] = [
  { value: 'auto', label: 'Tự nhận biết' },
  { value: 'en', label: 'Tiếng Anh' },
  { value: 'zh', label: 'Tiếng Trung' },
];

/** Ngôn ngữ của video: ngôn ngữ đã chọn, hoặc ngôn ngữ hệ thống nghe ra khi để Tự nhận biết. */
export function languageLabel(sourceLang: SourceLang, detectedLang: string | null): string {
  if (sourceLang !== 'auto') return LANG_NAMES[sourceLang] ?? 'Tự nhận biết ngôn ngữ';
  if (detectedLang && LANG_NAMES[detectedLang]) return LANG_NAMES[detectedLang];
  return 'Tự nhận biết ngôn ngữ';
}

/* ------------------------------------------------------------------ bộ giọng */

/**
 * Tên bộ giọng cho người dùng theo adapter TTS (luồng 5, prototype JobProgress): không bao giờ hiện tên adapter.
 * Adapter không có trong bảng thì không được đưa ra giao diện người dùng.
 */
export const VOICE_SET_LABELS: Readonly<Record<string, string>> = {
  indextts2_vi: 'Giữ giọng nhân vật',
  f5tts_vi: 'Giữ giọng nhân vật · bản nhanh',
  mms_tts_vie: 'Giọng đọc chuẩn',
  indextts25_vi: 'Giọng mới của nhóm',
};

/** Adapter của "Giọng mới của nhóm" (chỉ có sau khi đăng ký checkpoint fine-tune). */
export const TEAM_VOICE_ADAPTER = 'indextts25_vi';

export function voiceSetLabel(adapter: string | null | undefined): string | null {
  if (!adapter) return null;
  return VOICE_SET_LABELS[adapter] ?? null;
}

/* ------------------------------------------------------------------ credit */

type CreditFields = Pick<JobListItem, 'status' | 'is_sample' | 'credits_spent' | 'duration'> & {
  billing: JobBilling | null;
};

/** Số credit một video cần, 1 credit mỗi phút làm tròn lên (dùng khi chưa có báo giá của máy chủ). */
export function minutesOf(durationSec: number | null): number {
  if (durationSec === null || !Number.isFinite(durationSec) || durationSec <= 0) return 0;
  return Math.ceil(durationSec / 60 - 1e-9);
}

/**
 * Dòng credit của một video (prototype creditLabel): "Miễn phí · Ví dụ có sẵn", "Đang giữ tạm 3 credit",
 * "Đã dùng 18 credit", "Đã hoàn 5 credit" hoặc "Chưa dùng credit".
 */
export function creditLabel(job: CreditFields): string {
  if (job.is_sample) return 'Miễn phí · Ví dụ có sẵn';
  const billing = job.billing;
  if (billing?.status === 'held' && billing.credits > 0) return `Đang giữ tạm ${formatCredits(billing.credits)}`;
  if (job.status === 'completed') return `Đã dùng ${formatCredits(job.credits_spent)}`;
  if (billing?.status === 'released' && billing.credits > 0) return `Đã hoàn ${formatCredits(billing.credits)}`;
  if (job.credits_spent > 0) return `Đã dùng ${formatCredits(job.credits_spent)}`;
  return 'Chưa dùng credit';
}

/** Con số credit nhỏ trên thẻ dự án: đã dùng, đang giữ, hoặc số video sẽ cần. */
export function creditNumber(job: CreditFields): number {
  if (job.is_sample) return 0;
  if (job.credits_spent > 0) return job.credits_spent;
  if (job.billing && job.billing.credits > 0) return job.billing.credits;
  return minutesOf(job.duration);
}

/** Số credit đã được hoàn cho lượt hiện tại (khoản giữ released), 0 nếu không có. */
export function refundedCredits(billing: JobBilling | null | undefined): number {
  return billing?.status === 'released' ? billing.credits : 0;
}

/** Số credit đang giữ tạm cho lượt hiện tại. */
export function heldCredits(billing: JobBilling | null | undefined): number {
  return billing?.status === 'held' ? billing.credits : 0;
}

/** "Dùng 5 credit (4:30 làm tròn lên thành 5 phút)." */
export function costSentence(credits: number, durationSec: number | null, minutes: number): string {
  if (durationSec === null) return `Dùng ${formatCredits(credits)}.`;
  return `Dùng ${formatCredits(credits)} (${formatDuration(durationSec)} làm tròn lên thành ${minutes} phút).`;
}

/** Trạng thái nào còn huỷ được (Huỷ lồng tiếng). */
export function isCancellable(status: JobStatus): boolean {
  return status === 'queued' || status === 'running' || status === 'awaiting_speakers' || status === 'awaiting_review';
}

/** Trạng thái nào lồng lại được (Lồng lại, Lồng tiếng tiếp). */
export function isRerunnable(status: JobStatus): boolean {
  return status === 'failed' || status === 'cancelled';
}

/** Lý do không xoá được video (video mẫu, đang xử lý); null khi xoá được. */
export function deleteBlockedReason(job: Pick<JobListItem, 'is_sample' | 'status'>): string | null {
  if (job.is_sample) return 'Video ví dụ có sẵn nên không xoá được.';
  if (job.status === 'queued' || job.status === 'running') {
    return 'Video đang được xử lý. Bạn huỷ lồng tiếng trước rồi mới xoá được.';
  }
  return null;
}

/** Câu của vòng tiến độ trên thẻ: "64% · Bước 3 trên 4 · Lồng giọng tiếng Việt". */
export function progressCaption(job: Pick<JobListItem, 'status' | 'progress' | 'current_stage' | 'queue_position'>): string {
  const p = Math.max(0, Math.min(100, Math.floor(job.progress * 100)));
  if (job.status === 'queued') {
    return job.queue_position && job.queue_position > 1
      ? `${p}% · Đang xếp hàng, trước bạn còn ${job.queue_position - 1} video`
      : `${p}% · Đang xếp hàng, sắp bắt đầu`;
  }
  const step = userStepOf(job.current_stage);
  return `${p}% · Bước ${step.n} trên 4 · ${step.label}`;
}
