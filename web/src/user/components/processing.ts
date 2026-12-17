/**
 * Bộ chữ và cách tính tiến độ cho hộp "Đang lồng tiếng" (ProcessingDialog) theo prototype: sau "Tiếp tục lồng tiếng"
 * khi job dừng chờ sửa (docs/adr/1010), theo khâu tts rồi mix.
 */
import type { Job, Stage, StageName } from '@/api/types';

export type ProcessingKind = 'dub';

export interface ProcessingPreset {
  title: string;
  description: string;
  steps: readonly string[];
}

export const PROCESSING_PRESETS: Record<ProcessingKind, ProcessingPreset> = {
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
