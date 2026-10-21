import { QueryClient } from '@tanstack/react-query';
import { beforeEach, describe, expect, it } from 'vitest';

import type { JobEvent } from '@/api/events';
import { qk } from '@/api/queryKeys';
import type {
  AddressMatrix,
  CreditsBalance,
  Job,
  JobListResponse,
  Me,
  Segment,
  SegmentList,
  Speaker,
  SpeakerList,
  Stage,
  Task,
} from '@/api/types';
import { STAGE_NAMES } from '@/api/types';

import { applyJobEvent } from './jobEventCache';

const JOB_ID = 'job_7k2m9qxa';
const AT = '2026-10-07T10:39:13Z';

function stage(name: Stage['name'], status: Stage['status'] = 'pending', progress = 0): Stage {
  return { name, status, progress, started_at: null, finished_at: null, elapsed_sec: null, message: null, error: null };
}

function makeJob(overrides: Partial<Job> = {}): Job {
  return {
    id: JOB_ID,
    title: 'phim_mau_01',
    owner_id: 'usr_4k8m2q7x',
    status: 'running',
    current_stage: 'asr',
    progress: 0.23,
    queue_position: 1,
    cancel_requested: false,
    detected_lang: null,
    detected_lang_prob: null,
    run_no: 1,
    outputs_stale: false,
    review_approved: true,
    has_video: true,
    is_sample: false,
    archived: false,
    options: {
      source_lang: 'auto',
      diarize: { enabled: true, min_speakers: null, max_speakers: 4 },
      translation: { adapter: 'qwen25_hf', max_chars_per_second: 17, glossary: [] },
      tts: { adapter: 'indextts2_vi', duration_mode: 2, default_voice: 'clone' },
      mix: { ducking_db: -12, max_atempo: 1.3, burn_subtitles: false },
    },
    input: { filename: 'phim_mau_01.mp4', size_bytes: 48211967, duration: 312.48 },
    counts: { segments: 0, speakers: 0 },
    address_matrix: null,
    stages: STAGE_NAMES.map((name, i) => stage(name, i < 2 ? 'done' : i === 2 ? 'running' : 'pending', i < 2 ? 1 : 0.42)),
    billing: { kind: 'dub', status: 'held', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' },
    credits_spent: 0,
    error: null,
    thumbnail_url: null,
    created_at: '2026-10-07T10:35:02Z',
    started_at: '2026-10-07T10:35:04Z',
    finished_at: null,
    updated_at: '2026-10-07T10:39:12Z',
    ...overrides,
  };
}

function makeSegment(id: string, version: number, vi: string | null): Segment {
  return {
    id,
    idx: Number(id.slice(4)),
    start: 83.42,
    end: 86.1,
    duration: 2.68,
    speaker: 'spk_0',
    addressee: 'spk_1',
    text: '你怎么现在才来？',
    words: [],
    vi,
    vi_max_chars: 46,
    vi_max_syllables: 11,
    vi_min_syllables: 8,
    asr_confidence: 0.87,
    flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false },
    vi_edited: false,
    timing_edited: false,
    translation: { stale: false },
    version,
    tts: null,
  };
}

function makeSpeaker(id: string, name: string): Speaker {
  return {
    id,
    label: id.toUpperCase(),
    name,
    relation: null,
    segment_count: 41,
    total_speech: 96.4,
    voice_mode: 'clone',
    voice_id: null,
    ref: null,
  };
}

let client: QueryClient;

/** Có một observer giả để query được coi là đang dùng (invalidate sẽ đánh dấu stale). */
function isInvalidated(key: readonly unknown[]): boolean {
  return client.getQueryState(key)?.isInvalidated ?? false;
}

function apply(event: JobEvent) {
  applyJobEvent(client, event);
}

beforeEach(() => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
});

describe('job.status và stage.*', () => {
  it('vá job đang lưu và mục trong danh sách, làm mới danh sách khi trạng thái đổi', () => {
    client.setQueryData(qk.jobs.detail(JOB_ID), makeJob());
    const list: JobListResponse = {
      items: [
        {
          id: JOB_ID,
          title: 'phim_mau_01',
          status: 'running',
          current_stage: 'asr',
          progress: 0.23,
          queue_position: 1,
          source_lang: 'auto',
          detected_lang: null,
          duration: 312.48,
          has_video: true,
          is_sample: false,
          archived: false,
          outputs_stale: false,
          error_code: null,
          billing: null,
          credits_spent: 0,
          thumbnail_url: null,
          created_at: '2026-10-07T10:35:02Z',
          updated_at: '2026-10-07T10:39:12Z',
        },
      ],
      page: 1,
      page_size: 20,
      total: 1,
      status_counts: { queued: 0, running: 1, awaiting_speakers: 0, awaiting_review: 0, completed: 0, failed: 0, cancelled: 0 },
    };
    client.setQueryData(qk.jobs.list({ page: 1 }), list);

    apply({
      type: 'job.status',
      id: null,
      data: {
        job_id: JOB_ID,
        status: 'awaiting_speakers',
        previous: 'running',
        progress: 0.45,
        current_stage: null,
        queue_position: null,
        cancel_requested: false,
        run_no: 1,
        outputs_stale: false,
        error: null,
        at: AT,
      },
    });

    const job = client.getQueryData<Job>(qk.jobs.detail(JOB_ID));
    expect(job?.status).toBe('awaiting_speakers');
    expect(job?.progress).toBe(0.45);
    expect(job?.current_stage).toBeNull();
    expect(job?.queue_position).toBeNull();
    const item = client.getQueryData<JobListResponse>(qk.jobs.list({ page: 1 }))?.items[0];
    expect(item?.status).toBe('awaiting_speakers');
    expect(isInvalidated(qk.jobs.list({ page: 1 }))).toBe(true);
  });

  it('stage.progress cập nhật khâu và tiến độ tổng', () => {
    client.setQueryData(qk.jobs.detail(JOB_ID), makeJob());
    apply({
      type: 'stage.progress',
      id: '1791369553000-0',
      data: { job_id: JOB_ID, stage: 'asr', progress: 0.43, job_progress: 0.24, message: 'Đã nhận dạng 134/312 giây âm thanh', at: AT },
    });
    const job = client.getQueryData<Job>(qk.jobs.detail(JOB_ID));
    const asr = job?.stages.find((s) => s.name === 'asr');
    expect(asr?.progress).toBe(0.43);
    expect(asr?.message).toBe('Đã nhận dạng 134/312 giây âm thanh');
    expect(job?.progress).toBe(0.24);
  });

  it('stage.completed của diarize tải lại câu, nhân vật và số đếm của job', () => {
    client.setQueryData(qk.jobs.detail(JOB_ID), makeJob());
    client.setQueryData(qk.jobs.segments(JOB_ID), { items: [], page: 1, page_size: 1000, total: 0 } satisfies SegmentList);
    client.setQueryData(qk.jobs.speakers(JOB_ID), { items: [] } satisfies SpeakerList);
    apply({
      type: 'stage.completed',
      id: '1791369600000-0',
      data: {
        job_id: JOB_ID,
        stage: 'diarize',
        status: 'done',
        elapsed_sec: 48.2,
        job_progress: 0.45,
        summary: { speakers: 3, segments: 142 },
        at: AT,
      },
    });
    const job = client.getQueryData<Job>(qk.jobs.detail(JOB_ID));
    expect(job?.stages.find((s) => s.name === 'diarize')?.status).toBe('done');
    expect(isInvalidated(qk.jobs.segments(JOB_ID))).toBe(true);
    expect(isInvalidated(qk.jobs.speakers(JOB_ID))).toBe(true);
    expect(isInvalidated(qk.jobs.detail(JOB_ID))).toBe(true);
  });

  it('stage.failed ghi lỗi của khâu', () => {
    client.setQueryData(qk.jobs.detail(JOB_ID), makeJob());
    apply({
      type: 'stage.failed',
      id: '1791369700000-0',
      data: { job_id: JOB_ID, stage: 'asr', error: { code: 'NO_SPEECH_DETECTED', message: 'x', details: {} }, at: AT },
    });
    const asr = client.getQueryData<Job>(qk.jobs.detail(JOB_ID))?.stages.find((s) => s.name === 'asr');
    expect(asr?.status).toBe('failed');
    expect(asr?.error?.code).toBe('NO_SPEECH_DETECTED');
  });
});

describe('segment.updated', () => {
  it('thay câu trong danh sách và câu lẻ, bỏ qua bản cũ hơn', () => {
    const list: SegmentList = {
      items: [makeSegment('seg_00012', 3, 'Sao giờ anh mới tới?'), makeSegment('seg_00013', 2, 'Xin lỗi.')],
      page: 1,
      page_size: 1000,
      total: 2,
    };
    client.setQueryData(qk.jobs.segments(JOB_ID), list);
    const updated = makeSegment('seg_00012', 4, 'Sao giờ này anh mới tới?');
    apply({ type: 'segment.updated', id: '1', data: { job_id: JOB_ID, segment_id: 'seg_00012', fields: ['vi'], segment: updated } });
    let items = client.getQueryData<SegmentList>(qk.jobs.segments(JOB_ID))?.items;
    expect(items?.[0]?.vi).toBe('Sao giờ này anh mới tới?');
    expect(items?.[0]?.version).toBe(4);
    expect(client.getQueryData<Segment>(qk.jobs.segment(JOB_ID, 'seg_00012'))?.version).toBe(4);

    const stale = makeSegment('seg_00012', 3, 'bản cũ');
    apply({ type: 'segment.updated', id: '2', data: { job_id: JOB_ID, segment_id: 'seg_00012', fields: ['vi'], segment: stale } });
    items = client.getQueryData<SegmentList>(qk.jobs.segments(JOB_ID))?.items;
    expect(items?.[0]?.vi).toBe('Sao giờ này anh mới tới?');
  });

  it('danh sách có lọc được lấy lại thay vì vá', () => {
    client.setQueryData(qk.jobs.segments(JOB_ID, { stale: true }), { items: [], page: 1, page_size: 1000, total: 0 });
    apply({
      type: 'segment.updated',
      id: '3',
      data: { job_id: JOB_ID, segment_id: 'seg_00012', fields: ['translation.stale'], segment: makeSegment('seg_00012', 5, 'x') },
    });
    expect(isInvalidated(qk.jobs.segments(JOB_ID, { stale: true }))).toBe(true);
  });

  it('job đã xong thì lấy lại job để biết outputs_stale', () => {
    client.setQueryData(qk.jobs.detail(JOB_ID), makeJob({ status: 'completed', current_stage: null }));
    apply({ type: 'segment.updated', id: '4', data: { job_id: JOB_ID, segment_id: 'seg_00012', fields: ['vi'], segment: makeSegment('seg_00012', 5, 'x') } });
    expect(isInvalidated(qk.jobs.detail(JOB_ID))).toBe(true);
  });
});

describe('speaker.updated', () => {
  it('thay nhân vật, nhân vật bị gộp thì bỏ khỏi danh sách', () => {
    client.setQueryData(qk.jobs.speakers(JOB_ID), {
      items: [makeSpeaker('spk_0', 'Nhân vật 1'), makeSpeaker('spk_1', 'Nhân vật 2'), makeSpeaker('spk_3', 'Nhân vật 4')],
    } satisfies SpeakerList);
    apply({
      type: 'speaker.updated',
      id: '5',
      data: { job_id: JOB_ID, speaker_id: 'spk_0', fields: ['name'], speaker: makeSpeaker('spk_0', 'Lão Trương') },
    });
    apply({ type: 'speaker.updated', id: '6', data: { job_id: JOB_ID, speaker_id: 'spk_3', fields: ['merged'], speaker: null } });
    const names = client.getQueryData<SpeakerList>(qk.jobs.speakers(JOB_ID))?.items.map((s) => s.name);
    expect(names).toEqual(['Lão Trương', 'Nhân vật 2']);
  });
});

describe('task.updated', () => {
  it('tạo hoặc cập nhật task; address_suggest xong thì lấy lại ma trận', () => {
    client.setQueryData(qk.jobs.addressMatrix(JOB_ID), { status: 'suggesting' });
    apply({
      type: 'task.updated',
      id: '7',
      data: {
        job_id: JOB_ID,
        task_id: 'task_3r6t9w2y',
        action: 'address_suggest',
        status: 'running',
        segment_id: null,
        queue_position: null,
        eta_hint: null,
        progress: 0.4,
        result: null,
        error: null,
        at: AT,
      },
    });
    let task = client.getQueryData<Task>(qk.tasks.detail('task_3r6t9w2y'));
    expect(task?.status).toBe('running');
    expect(task?.progress).toBe(0.4);
    expect(task?.finished_at).toBeNull();

    apply({
      type: 'task.updated',
      id: '8',
      data: {
        job_id: JOB_ID,
        task_id: 'task_3r6t9w2y',
        action: 'address_suggest',
        status: 'done',
        segment_id: null,
        queue_position: null,
        eta_hint: null,
        result: { version: 1, cells: 9 },
        error: null,
        at: '2026-10-07T10:50:10Z',
      },
    });
    task = client.getQueryData<Task>(qk.tasks.detail('task_3r6t9w2y'));
    expect(task?.status).toBe('done');
    expect(task?.progress).toBe(1);
    expect(task?.finished_at).toBe('2026-10-07T10:50:10Z');
    expect(isInvalidated(qk.jobs.addressMatrix(JOB_ID))).toBe(true);
  });
});

describe('address_matrix.updated', () => {
  const matrix: AddressMatrix = {
    job_id: JOB_ID,
    version: 2,
    status: 'ready',
    approved_version: null,
    speakers: [],
    self_terms: { spk_0: 'tôi' },
    suggested_self_terms: { spk_0: 'tôi' },
    cells: [{ from: 'spk_2', to: 'spk_1', term: 'cậu', suggested_term: 'cậu', edited: false, line_count: 5 }],
  };

  it('áp phần thay đổi rồi lấy lại bản đầy đủ; cập nhật tóm tắt trên job', () => {
    client.setQueryData(qk.jobs.addressMatrix(JOB_ID), matrix);
    client.setQueryData(qk.jobs.detail(JOB_ID), makeJob({ status: 'awaiting_speakers' }));
    apply({
      type: 'address_matrix.updated',
      id: '9',
      data: {
        job_id: JOB_ID,
        reason: 'edited',
        version: 3,
        status: 'ready',
        changed_cells: [{ from: 'spk_2', to: 'spk_1', term: 'anh', suggested_term: 'cậu', edited: true, line_count: 5 }],
        stale_segments: ['seg_00047'],
        at: AT,
      },
    });
    const next = client.getQueryData<AddressMatrix>(qk.jobs.addressMatrix(JOB_ID));
    expect(next?.version).toBe(3);
    expect(next?.cells[0]?.term).toBe('anh');
    expect(next?.cells[0]?.edited).toBe(true);
    expect(isInvalidated(qk.jobs.addressMatrix(JOB_ID))).toBe(true);
    expect(client.getQueryData<Job>(qk.jobs.detail(JOB_ID))?.address_matrix).toEqual({
      status: 'ready',
      version: 3,
      approved_version: null,
    });
  });

  it('nhận bản đầy đủ trong matrix và bỏ qua phiên bản cũ hơn', () => {
    client.setQueryData(qk.jobs.addressMatrix(JOB_ID), { ...matrix, version: 5 });
    apply({ type: 'address_matrix.updated', id: '10', data: { job_id: JOB_ID, version: 4, status: 'ready', matrix: { ...matrix, version: 4 }, at: AT } });
    expect(client.getQueryData<AddressMatrix>(qk.jobs.addressMatrix(JOB_ID))?.version).toBe(5);
    apply({ type: 'address_matrix.updated', id: '11', data: { job_id: JOB_ID, version: 6, status: 'ready', matrix: { ...matrix, version: 6, approved_version: 6 }, at: AT } });
    expect(client.getQueryData<AddressMatrix>(qk.jobs.addressMatrix(JOB_ID))?.approved_version).toBe(6);
  });
});

describe('credit.updated', () => {
  it('cập nhật chip số dư, phiên và khoản giữ của job', () => {
    const balance: CreditsBalance = {
      balance: 7,
      held: 5,
      minutes_available: 7,
      credits_per_minute: 1,
      low_balance: false,
      low_balance_threshold: 5,
    };
    client.setQueryData(qk.credits.balance(), balance);
    client.setQueryData<Me>(qk.auth.me(), {
      id: 'usr_4k8m2q7x',
      email: 'minhanh@example.com',
      display_name: 'Minh Anh',
      role: 'user',
      status: 'active',
      email_verified: false,
      credits: { balance: 7, held: 5, low_balance: false },
      created_at: '2026-10-01T02:14:09Z',
    });
    client.setQueryData(qk.jobs.detail(JOB_ID), makeJob({ status: 'failed' }));
    apply({
      type: 'credit.updated',
      id: '12',
      data: { job_id: JOB_ID, run_no: 1, kind: 'dub', status: 'released', credits: 5, hold_id: 'hld_9p3x7k2m', balance: 12, held: 0, at: AT },
    });
    expect(client.getQueryData<CreditsBalance>(qk.credits.balance())).toMatchObject({ balance: 12, held: 0 });
    expect(client.getQueryData<Me>(qk.auth.me())?.credits).toMatchObject({ balance: 12, held: 0 });
    expect(client.getQueryData<Job>(qk.jobs.detail(JOB_ID))?.billing).toMatchObject({ status: 'released', credits: 5 });
    expect(isInvalidated(qk.credits.balance())).toBe(true);
  });
});

describe('ping', () => {
  it('không đổi gì', () => {
    client.setQueryData(qk.jobs.detail(JOB_ID), makeJob());
    const before = client.getQueryData<Job>(qk.jobs.detail(JOB_ID));
    apply({ type: 'ping', id: null, data: { at: AT } });
    expect(client.getQueryData<Job>(qk.jobs.detail(JOB_ID))).toBe(before);
  });
});
