import { describe, expect, it } from 'vitest';

import type { Job, Stage, StageName, StageStatus } from '@/api/types';
import { STAGE_NAMES } from '@/api/types';

import { journeyProgress, journeyStepState, type JourneyProgress, type JourneyStepKey } from './journey';
import { addressProcessing, dubProcessing, translateProcessing } from './processing';

function stages(states: Partial<Record<StageName, readonly [StageStatus, number?]>>): Stage[] {
  return STAGE_NAMES.map((name) => {
    const [status, progress] = states[name] ?? ['pending', 0];
    return {
      name,
      status,
      progress: progress ?? (status === 'done' ? 1 : 0),
      started_at: null,
      finished_at: null,
      elapsed_sec: null,
      message: null,
      error: null,
    };
  });
}

function job(overrides: Partial<Job>): Job {
  return { status: 'running', current_stage: null, address_matrix: null, stages: stages({}), ...overrides } as Job;
}

const DONE_TO_DIARIZE = { extract: ['done'], separate: ['done'], asr: ['done'], diarize: ['done'] } as const;

describe('journeyProgress', () => {
  it('theo trạng thái job', () => {
    expect(journeyProgress(undefined)).toEqual({ reached: 'speakers', failed: null });
    expect(journeyProgress(job({ status: 'awaiting_speakers' }))).toEqual({ reached: 'speakers', failed: null });
    expect(
      journeyProgress(job({ status: 'awaiting_speakers', address_matrix: { status: 'ready', version: 1, approved_version: null } })),
    ).toEqual({ reached: 'address', failed: null });
    expect(journeyProgress(job({ status: 'awaiting_review' }))).toEqual({ reached: 'editor', failed: null });
    expect(journeyProgress(job({ status: 'completed' }))).toEqual({ reached: 'result', failed: null });
  });

  it('đang dịch thì đã xong ma trận; đang lồng giọng thì đã xong duyệt phụ đề', () => {
    expect(
      journeyProgress(job({ status: 'running', current_stage: 'translate', stages: stages({ ...DONE_TO_DIARIZE, translate: ['running', 0.3] }) })),
    ).toEqual({ reached: 'address', failed: null });
    expect(
      journeyProgress(job({ status: 'queued', current_stage: 'tts', stages: stages({ ...DONE_TO_DIARIZE, translate: ['done'] }) })),
    ).toEqual({ reached: 'editor', failed: null });
  });

  it('gặp sự cố ở khâu lồng giọng thì bước Hoàn thành tô đỏ', () => {
    const failed = job({
      status: 'failed',
      stages: stages({ ...DONE_TO_DIARIZE, translate: ['done'], tts: ['failed', 0.4] }),
    });
    expect(journeyProgress(failed)).toEqual({ reached: 'editor', failed: 'result' });
  });

  it('trạng thái từng bước khi đang ở một trang', () => {
    const progress: JourneyProgress = { reached: 'address', failed: null };
    const states = (current: JourneyStepKey) =>
      (['speakers', 'address', 'editor', 'result'] as const).map((step) => journeyStepState(step, current, progress));
    expect(states('address')).toEqual(['done', 'current', 'todo', 'todo']);
    expect(states('speakers')).toEqual(['current', 'done', 'todo', 'todo']);
    expect(journeyStepState('result', 'editor', { reached: 'editor', failed: 'result' })).toBe('failed');
  });
});

describe('tiến độ của hộp xử lý', () => {
  it('Đang chuẩn bị ma trận xưng hô theo task address_suggest', () => {
    expect(addressProcessing(null)).toMatchObject({ activeStep: 0, done: false });
    expect(addressProcessing({ status: 'queued', progress: null })).toMatchObject({ percent: 10, activeStep: 0 });
    expect(addressProcessing({ status: 'running', progress: 0.2 })).toMatchObject({ percent: 46, activeStep: 1 });
    expect(addressProcessing({ status: 'running', progress: 0.8 })).toMatchObject({ activeStep: 2 });
    expect(addressProcessing({ status: 'done', progress: 1 })).toMatchObject({ percent: 100, done: true });
    expect(addressProcessing(null, 'ready')).toMatchObject({ done: true });
    expect(addressProcessing({ status: 'failed', progress: null })).toMatchObject({ failed: true });
  });

  it('Đang dịch phụ đề theo khâu translate', () => {
    expect(translateProcessing(job({ status: 'queued', stages: stages(DONE_TO_DIARIZE) }))).toMatchObject({ activeStep: 0, percent: 10 });
    expect(
      translateProcessing(job({ status: 'running', stages: stages({ ...DONE_TO_DIARIZE, translate: ['running', 0.5] }) })),
    ).toMatchObject({ activeStep: 1, percent: 60 });
    expect(
      translateProcessing(job({ status: 'running', stages: stages({ ...DONE_TO_DIARIZE, translate: ['running', 0.9] }) })),
    ).toMatchObject({ activeStep: 3 });
    expect(translateProcessing(job({ status: 'awaiting_review' }))).toMatchObject({ percent: 100, done: true });
    expect(translateProcessing(job({ status: 'failed' }))).toMatchObject({ failed: true });
  });

  it('Đang lồng tiếng theo khâu tts rồi mix', () => {
    const base = { ...DONE_TO_DIARIZE, translate: ['done'] } as const;
    expect(dubProcessing(job({ status: 'queued', stages: stages(base) }))).toMatchObject({ activeStep: 0, percent: 5 });
    expect(dubProcessing(job({ status: 'running', stages: stages({ ...base, tts: ['running', 0.5] }) }))).toMatchObject({
      activeStep: 1,
      percent: 45,
    });
    expect(
      dubProcessing(job({ status: 'running', stages: stages({ ...base, tts: ['done'], mix: ['running', 0.2] }) })),
    ).toMatchObject({ activeStep: 2, percent: 84 });
    expect(
      dubProcessing(job({ status: 'running', stages: stages({ ...base, tts: ['done'], mix: ['running', 0.9] }) })),
    ).toMatchObject({ activeStep: 3 });
    expect(dubProcessing(job({ status: 'completed' }))).toMatchObject({ percent: 100, done: true });
    expect(dubProcessing(job({ status: 'running', stages: stages({ ...base, tts: ['failed'] }) }))).toMatchObject({ failed: true });
  });
});
