/**
 * Bộ chữ và cách tính tiến độ cho hộp xử lý giữa các bước (ProcessingDialog), theo prototype:
 * - address: sau "Tiếp tục" ở Thông tin nhân vật, theo task address_suggest (task.updated);
 * - translate: sau "Tiếp tục" ở Ma trận xưng hô, theo khâu translate (stage.progress);
 * - dub: sau "Tiếp tục" ở Duyệt phụ đề, theo khâu tts rồi mix.
 */
import type { AddressMatrixStatus, Job, Stage, StageName, Task } from '@/api/types';

export type ProcessingKind = 'address' | 'translate' | 'dub';

export interface ProcessingPreset {
  title: string;
  description: string;
  steps: readonly string[];
}

export const PROCESSING_PRESETS: Record<ProcessingKind, ProcessingPreset> = {
  address: {
    title: 'Đang chuẩn bị ma trận xưng hô',
    description: 'Hệ thống lưu lựa chọn của bạn và gợi ý cách các nhân vật gọi nhau.',
    steps: ['Lưu tên và giọng nhân vật', 'Phân tích quan hệ giữa các nhân vật', 'Gợi ý cách xưng hô'],
  },
  translate: {
    title: 'Đang dịch phụ đề',
    description: 'Hệ thống dịch lời thoại sang tiếng Việt theo ma trận xưng hô bạn vừa chốt.',
    steps: [
      'Lưu ma trận xưng hô',
      'Dịch lời thoại sang tiếng Việt',
      'Áp cách xưng hô vào từng câu',
      'Kiểm tra độ dài câu',
    ],
  },
  dub: {
    title: 'Đang lồng tiếng',
    description: 'Hệ thống đọc lời tiếng Việt bằng giọng từng nhân vật rồi ghép thành video.',
    steps: ['Lưu phụ đề', 'Lồng giọng tiếng Việt', 'Ghép với nhạc nền', 'Xuất video MP4'],
  },
};

export interface ProcessingState {
  /** 0–100. */
  percent: number;
  /** Bước đang làm (đánh số từ 0). */
  activeStep: number;
  done: boolean;
  failed: boolean;
}

const clamp01 = (value: number | null | undefined): number =>
  typeof value === 'number' && Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 0;

function stageOf(job: Job, name: StageName): Stage | undefined {
  return job.stages.find((s) => s.name === name);
}

const FAILED: ProcessingState = { percent: 0, activeStep: 0, done: false, failed: true };

/** Hộp "Đang chuẩn bị ma trận xưng hô" theo task address_suggest (hoặc ma trận đã ready). */
export function addressProcessing(
  task: Pick<Task, 'status' | 'progress'> | null | undefined,
  matrixStatus?: AddressMatrixStatus | null,
): ProcessingState {
  if (task?.status === 'failed') return FAILED;
  if (task?.status === 'done' || matrixStatus === 'ready') {
    return { percent: 100, activeStep: 2, done: true, failed: false };
  }
  if (task?.status === 'running') {
    const p = clamp01(task.progress ?? 0.5);
    return { percent: Math.round(34 + p * 60), activeStep: p < 0.5 ? 1 : 2, done: false, failed: false };
  }
  return { percent: task ? 10 : 5, activeStep: 0, done: false, failed: false };
}

/** Hộp "Đang dịch phụ đề" theo khâu translate của job. */
export function translateProcessing(job: Job | null | undefined): ProcessingState {
  if (!job) return { percent: 5, activeStep: 0, done: false, failed: false };
  const stage = stageOf(job, 'translate');
  if (job.status === 'failed' || job.status === 'cancelled' || stage?.status === 'failed') return FAILED;
  if (stage?.status === 'done' || stage?.status === 'skipped' || job.status === 'awaiting_review' || job.status === 'completed') {
    return { percent: 100, activeStep: 3, done: true, failed: false };
  }
  if (stage?.status === 'running') {
    const p = clamp01(stage.progress);
    return { percent: Math.round(25 + p * 70), activeStep: p < 0.6 ? 1 : p < 0.85 ? 2 : 3, done: false, failed: false };
  }
  return { percent: 10, activeStep: 0, done: false, failed: false };
}

/** Hộp "Đang lồng tiếng" theo khâu tts (khoảng 3/4 thời gian) rồi mix. */
export function dubProcessing(job: Job | null | undefined): ProcessingState {
  if (!job) return { percent: 5, activeStep: 0, done: false, failed: false };
  const tts = stageOf(job, 'tts');
  const mix = stageOf(job, 'mix');
  if (job.status === 'failed' || job.status === 'cancelled' || tts?.status === 'failed' || mix?.status === 'failed') {
    return FAILED;
  }
  if (job.status === 'completed') return { percent: 100, activeStep: 3, done: true, failed: false };
  if (mix?.status === 'running' || mix?.status === 'done') {
    const p = mix.status === 'done' ? 1 : clamp01(mix.progress);
    return { percent: Math.round(80 + p * 20), activeStep: p < 0.6 ? 2 : 3, done: false, failed: false };
  }
  if (tts?.status === 'running' || tts?.status === 'done') {
    const p = tts.status === 'done' ? 1 : clamp01(tts.progress);
    return { percent: Math.round(10 + p * 70), activeStep: 1, done: false, failed: false };
  }
  return { percent: 5, activeStep: 0, done: false, failed: false };
}
