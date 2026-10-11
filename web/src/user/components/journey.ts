/**
 * Thanh hành trình 4 bước của một video (docs/spec/05-…-01-nguyên-tắc…): Thông tin nhân vật, Ma trận xưng hô,
 * Duyệt phụ đề, Hoàn thành. Bước nào cũng bấm được; trang Tải lên và xử lý không có thanh này.
 */
import type { Job, StageName } from '@/api/types';
import { paths } from '@/shared/routes';

export type JourneyStepKey = 'speakers' | 'address' | 'editor' | 'result';

export interface JourneyStepDef {
  key: JourneyStepKey;
  label: string;
  /** title của liên kết. */
  hint: string;
  path: (jobId: string) => string;
}

export const JOURNEY_STEPS: readonly JourneyStepDef[] = [
  { key: 'speakers', label: 'Thông tin nhân vật', hint: 'Mở trang Thông tin nhân vật', path: paths.jobSpeakers },
  { key: 'address', label: 'Ma trận xưng hô', hint: 'Mở trang Ma trận xưng hô', path: paths.jobAddress },
  { key: 'editor', label: 'Duyệt phụ đề', hint: 'Mở trang Duyệt phụ đề', path: paths.jobEditor },
  { key: 'result', label: 'Hoàn thành', hint: 'Mở trang Hoàn thành', path: paths.jobResult },
];

export type JourneyStepState = 'done' | 'current' | 'todo' | 'failed';

export function journeyIndex(key: JourneyStepKey): number {
  return JOURNEY_STEPS.findIndex((step) => step.key === key);
}

export interface JourneyProgress {
  /** Bước xa nhất đã dùng được (các bước tới đây hiện "đã xong"). */
  reached: JourneyStepKey;
  /** Bước gặp sự cố (tô đỏ), nếu có. */
  failed: JourneyStepKey | null;
}

const STAGE_ORDER: readonly StageName[] = ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'];

function stageDone(job: Job, stage: StageName): boolean {
  const s = job.stages.find((item) => item.name === stage);
  return s?.status === 'done' || s?.status === 'skipped';
}

/** Khâu đang làm hoặc gặp lỗi: current_stage, nếu không có thì khâu đầu tiên chưa xong. */
function activeStage(job: Job): StageName | null {
  if (job.current_stage) return job.current_stage;
  const failedStage = job.stages.find((s) => s.status === 'failed');
  if (failedStage) return failedStage.name;
  return STAGE_ORDER.find((name) => !stageDone(job, name)) ?? null;
}

/** Bước hành trình ứng với khâu đang chạy hoặc lỗi. */
function stepOfStage(stage: StageName | null): JourneyStepKey {
  switch (stage) {
    case 'translate':
      return 'editor';
    case 'tts':
    case 'mix':
      return 'result';
    default:
      return 'speakers';
  }
}

/**
 * Suy bước đã tới và bước gặp sự cố từ trạng thái job:
 * - completed: tới Hoàn thành; awaiting_review: tới Duyệt phụ đề;
 * - awaiting_speakers: tới Ma trận xưng hô khi đã có ma trận (đã bấm Tiếp tục ở bước 1), ngược lại bước 1;
 * - đang dịch: đã xong Ma trận xưng hô; đang lồng giọng hoặc ghép: đã xong Duyệt phụ đề;
 * - failed: bước chứa khâu lỗi tô đỏ.
 */
export function journeyProgress(job: Job | null | undefined): JourneyProgress {
  if (!job) return { reached: 'speakers', failed: null };
  switch (job.status) {
    case 'completed':
      return { reached: 'result', failed: null };
    case 'awaiting_review':
      return { reached: 'editor', failed: null };
    case 'awaiting_speakers':
      return { reached: job.address_matrix ? 'address' : 'speakers', failed: null };
    case 'failed': {
      const step = stepOfStage(activeStage(job));
      const before = journeyIndex(step) - 1;
      const reached = before >= 0 ? (JOURNEY_STEPS[before]?.key ?? 'speakers') : 'speakers';
      return { reached, failed: step };
    }
    case 'queued':
    case 'running':
    case 'cancelled': {
      const step = stepOfStage(activeStage(job));
      if (step === 'result') return { reached: 'editor', failed: null };
      if (step === 'editor') return { reached: 'address', failed: null };
      return { reached: 'speakers', failed: null };
    }
  }
}

/** Trạng thái hiển thị của từng bước khi đang ở trang `current`. */
export function journeyStepState(
  step: JourneyStepKey,
  current: JourneyStepKey,
  progress: JourneyProgress,
): JourneyStepState {
  if (progress.failed === step) return 'failed';
  if (step === current) return 'current';
  return journeyIndex(step) <= journeyIndex(progress.reached) ? 'done' : 'todo';
}
