/**
 * Dữ liệu giả cho e2e của Thông tin nhân vật và Ma trận xưng hô, theo ví dụ của Hợp đồng API (job_7k2m9qxa,
 * Phim mẫu 01, 3 nhân vật).
 */
import { BALANCE, ME, type MockResponse } from '../mockApi';

export const JOB_ID = 'job_7k2m9qxa';
export const JOB_PATH = `/api/v1/jobs/${JOB_ID}`;

const STAGE_NAMES = ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'] as const;

export type JobStatusValue = 'awaiting_speakers' | 'queued' | 'running' | 'awaiting_review' | 'completed';

/** Job ở trạng thái cho trước; translateDone đánh dấu khâu translate đã xong. */
export function job(status: JobStatusValue = 'awaiting_speakers', extra: Record<string, unknown> = {}) {
  const doneCount = status === 'awaiting_review' ? 5 : status === 'completed' ? 7 : 4;
  return {
    id: JOB_ID,
    title: 'Phim mẫu 01',
    owner_id: ME.id,
    status,
    current_stage: status === 'running' ? 'translate' : null,
    progress: 0.45,
    queue_position: status === 'queued' ? 1 : null,
    cancel_requested: false,
    detected_lang: 'zh',
    detected_lang_prob: 0.98,
    run_no: 1,
    outputs_stale: false,
    review_approved: true,
    has_video: true,
    is_sample: false,
    archived: false,
    options: {
      source_lang: 'auto',
      diarize: { enabled: true, min_speakers: null, max_speakers: null },
      translation: { adapter: 'qwen25_hf', max_chars_per_second: 17, glossary: [] },
      tts: { adapter: 'indextts2_vi', duration_mode: 2, default_voice: 'clone' },
      mix: { ducking_db: -12, max_atempo: 1.3, burn_subtitles: false },
    },
    input: { filename: 'phim_mau_01.mp4', size_bytes: 48211967, duration: 312.48 },
    counts: { segments: 142, speakers: 3 },
    address_matrix: null,
    stages: STAGE_NAMES.map((name, i) => ({
      name,
      status: i < doneCount ? 'done' : 'pending',
      progress: i < doneCount ? 1 : 0,
      started_at: null,
      finished_at: null,
      elapsed_sec: null,
      message: null,
      error: null,
    })),
    billing: { kind: 'dub', status: 'held', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' },
    credits_spent: 0,
    error: null,
    thumbnail_url: null,
    created_at: '2026-10-07T10:35:02Z',
    started_at: '2026-10-07T10:35:04Z',
    finished_at: null,
    updated_at: '2026-10-07T10:49:40Z',
    ...extra,
  };
}

/** Luồng SSE chỉ có ảnh chụp job.status; retry ngắn để trình duyệt nối lại nhanh khi test cần sự kiện mới. */
export function sse(data: ReturnType<typeof job>, retryMs = 60_000): MockResponse {
  const snapshot = {
    job_id: JOB_ID,
    status: data.status,
    previous: null,
    progress: data.progress,
    current_stage: data.current_stage,
    queue_position: data.queue_position,
    cancel_requested: false,
    run_no: 1,
    outputs_stale: false,
    review_approved: true,
    error: null,
    stages: data.stages,
    at: '2026-10-07T10:49:40Z',
  };
  return {
    headers: { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' },
    raw: `retry: ${retryMs}\n\nevent: job.status\ndata: ${JSON.stringify(snapshot)}\n\n`,
  };
}

function ref(id: string, spans: { start: number; end: number }[], duration: number) {
  return { audio_url: `${JOB_PATH}/speakers/${id}/ref-audio`, spans, duration, source: 'auto' };
}

export function speakers() {
  return {
    items: [
      {
        id: 'spk_0',
        label: 'SPK_0',
        name: 'Nhân vật 1',
        relation: null,
        segment_count: 41,
        total_speech: 96.4,
        voice_mode: 'clone',
        voice_id: null,
        ref: ref('spk_0', [{ start: 83.42, end: 86.1 }, { start: 95.2, end: 100.9 }], 8.38),
      },
      {
        id: 'spk_1',
        label: 'SPK_1',
        name: 'Nhân vật 2',
        relation: null,
        segment_count: 63,
        total_speech: 128.7,
        voice_mode: 'clone',
        voice_id: null,
        ref: ref('spk_1', [{ start: 86.4, end: 88.95 }, { start: 112.1, end: 118.3 }], 8.75),
      },
      {
        id: 'spk_2',
        label: 'SPK_2',
        name: 'Nhân vật 3',
        relation: null,
        segment_count: 38,
        total_speech: 61.5,
        voice_mode: 'clone',
        voice_id: null,
        ref: ref('spk_2', [{ start: 197.2, end: 200.6 }, { start: 201.05, end: 204.7 }], 7.05),
      },
    ],
  };
}

function seg(idx: number, speaker: string, start: number, end: number, text: string, flags: Partial<Record<string, boolean>> = {}) {
  return {
    id: `seg_${String(idx).padStart(5, '0')}`,
    idx,
    start,
    end,
    duration: Math.round((end - start) * 100) / 100,
    speaker,
    addressee: null,
    text,
    words: [],
    vi: null,
    vi_max_chars: 40,
    vi_max_syllables: 10,
    vi_min_syllables: 7,
    asr_confidence: flags.low_confidence ? 0.55 : 0.93,
    flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false, ...flags },
    vi_edited: false,
    timing_edited: false,
    translation: { stale: false },
    version: 1,
    tts: null,
  };
}

export function segments() {
  const items = [
    seg(11, 'spk_1', 79.8, 82.95, '老张，你还在等我吗？'),
    seg(12, 'spk_0', 83.42, 86.1, '你怎么现在才来？'),
    seg(13, 'spk_1', 86.4, 88.95, '路上堵车了，对不起。'),
    seg(16, 'spk_0', 95.2, 100.9, '别提了，老板又把预算砍了一半。'),
    seg(18, 'spk_0', 103.4, 106.8, '先喝口茶，明天再想办法。'),
    seg(21, 'spk_1', 112.1, 118.3, '我早就跟你说过，这个项目没那么简单。'),
    seg(30, 'spk_2', 197.2, 200.6, '大家先安静一下，听我说。', { low_confidence: true }),
    seg(31, 'spk_2', 201.05, 204.7, '这件事我们明天再说。'),
    seg(47, 'spk_2', 232.3, 235.4, '明天早上八点到，谁都别迟到。'),
    seg(64, 'spk_2', 248.4, 251.1, '算了，先回去吧。'),
  ];
  return { items, page: 1, page_size: 1000, total: items.length };
}

export const VOICE_ID = 'voice_3h8d1x7k';

export function voices() {
  const items = [
    {
      id: VOICE_ID,
      is_builtin: true,
      name: 'Nữ miền Bắc trầm',
      gender: 'female',
      duration: 9.4,
      ref_text: 'Hôm nay tôi đọc thử vài câu.',
      source: { type: 'upload' },
      consent_note: 'Giọng của thành viên nhóm, đã đồng ý cho dùng trong ứng dụng.',
      created_at: '2026-10-07T09:12:30Z',
    },
    {
      id: 'voice_9q2m4c1z',
      is_builtin: true,
      name: 'Nam miền Nam',
      gender: 'male',
      duration: 7.1,
      ref_text: null,
      source: { type: 'upload' },
      consent_note: 'Người thu âm đã đồng ý bằng văn bản ngày 29/09/2026.',
      created_at: '2026-10-07T09:12:30Z',
    },
  ];
  return { items, page: 1, page_size: 200, total: items.length };
}

export function capabilities(adapter = 'indextts2_vi', clone = true) {
  return {
    source_langs: ['auto', 'en', 'zh'],
    tts: { engine: adapter, duration_modes: [1, 2], duration_factor_range: [0.5, 2.0] },
    adapters: {
      tts: [
        {
          name: adapter,
          default: true,
          clone,
          needs_ref_text: false,
          duration_modes: [1, 2],
          duration_factor_range: [0.5, 2.0],
          languages: ['vi'],
          available: true,
        },
      ],
      translate: [],
    },
    billing: { credits_per_minute: 1 },
    diarize: true,
    limits: {},
  };
}

/** Ma trận theo ví dụ GET address-matrix của hợp đồng. */
export function matrix(extra: Record<string, unknown> = {}) {
  return {
    job_id: JOB_ID,
    version: 3,
    status: 'ready',
    approved_version: null,
    speakers: [
      { id: 'spk_0', name: 'Lão Trương', relation: { age_group: 'older', gender: 'male', role: null } },
      { id: 'spk_1', name: 'Nhân vật 2', relation: { age_group: 'younger', gender: 'male', role: null } },
      { id: 'spk_2', name: 'Nhân vật 3', relation: { age_group: null, gender: null, role: 'superior' } },
    ],
    self_terms: { spk_0: 'tôi', spk_1: 'tôi', spk_2: 'tôi' },
    suggested_self_terms: { spk_0: 'tôi', spk_1: 'tôi', spk_2: 'tôi' },
    cells: [
      { from: 'spk_0', to: 'spk_1', term: 'anh', suggested_term: 'anh', edited: false, line_count: 31 },
      { from: 'spk_0', to: 'spk_2', term: 'sếp', suggested_term: 'sếp', edited: false, line_count: 4 },
      { from: 'spk_0', to: 'all', term: null, suggested_term: null, edited: false, line_count: 0 },
      { from: 'spk_1', to: 'spk_0', term: 'ông', suggested_term: 'ông', edited: false, line_count: 38 },
      { from: 'spk_1', to: 'spk_2', term: 'sếp', suggested_term: 'sếp', edited: false, line_count: 6 },
      { from: 'spk_1', to: 'all', term: 'mọi người', suggested_term: 'mọi người', edited: false, line_count: 2 },
      { from: 'spk_2', to: 'spk_0', term: 'ông', suggested_term: 'ông', edited: false, line_count: 7 },
      { from: 'spk_2', to: 'spk_1', term: 'cậu', suggested_term: 'cậu', edited: false, line_count: 5 },
      { from: 'spk_2', to: 'all', term: 'mọi người', suggested_term: 'mọi người', edited: false, line_count: 11 },
    ],
    ...extra,
  };
}

/** Request chung của khung người dùng. */
export const SHELL = {
  'GET /api/v1/auth/me': { body: ME },
  'GET /api/v1/credits/balance': { body: BALANCE },
};

/** Âm thanh giả (trình duyệt không phát được, chỉ để request không lọt ra ngoài). */
export const AUDIO: MockResponse = { headers: { 'Content-Type': 'audio/wav' }, raw: '' };
