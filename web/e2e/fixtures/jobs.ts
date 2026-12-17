/**
 * Dữ liệu giả cho e2e của Trang chủ, Dự án của tôi và Tải lên và xử lý, theo ví dụ của Hợp đồng API và tài khoản
 * mẫu Minh Anh (9 video, 12 credit).
 */
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { BALANCE, ME, type MockResponse, type MockRoutes } from '../mockApi';

/** Video WEBM 3 giây có tiếng (VP8 + Opus) để trình duyệt đọc được độ dài. */
export const SAMPLE_WEBM = path.join(path.dirname(fileURLToPath(import.meta.url)), 'sample-3s.webm');

export const HEALTH_OK = {
  status: 'ok',
  checks: { database: 'ok', redis: 'ok', gpu_worker: 'ok', cpu_worker: 'ok', disk: 'ok' },
  gpu_last_heartbeat: '2026-10-07T10:58:20Z',
  time: '2026-10-07T10:58:25Z',
};

/** Mock chung của khung người dùng (thanh trên cùng, banner sức khoẻ). */
export function shellRoutes(balance: Partial<typeof BALANCE> = {}): MockRoutes {
  return {
    'GET /api/v1/auth/me': { body: ME },
    'GET /api/v1/credits/balance': { body: { ...BALANCE, ...balance } },
    'GET /api/v1/health': { body: HEALTH_OK },
  };
}

export const STATUS_COUNTS = {
  queued: 0,
  running: 1,
  awaiting_speakers: 1,
  awaiting_review: 0,
  completed: 4,
  failed: 1,
  cancelled: 2,
};

export const DASHBOARD = {
  balance: 12,
  held: { credits: 5, jobs: 2 },
  usage_by_day: [
    { date: '2026-10-01', credits: 0 },
    { date: '2026-10-02', credits: 2 },
    { date: '2026-10-03', credits: 3 },
    { date: '2026-10-04', credits: 0 },
    { date: '2026-10-05', credits: 6 },
    { date: '2026-10-06', credits: 0 },
    { date: '2026-10-07', credits: 6 },
    { date: '2026-10-08', credits: 6 },
    { date: '2026-10-09', credits: 0 },
    { date: '2026-10-10', credits: 0 },
  ],
  usage_total: 23,
  status_counts: STATUS_COUNTS,
  total_jobs: 9,
  recent_jobs: [
    { id: 'job_3t6w9y2b', title: 'Clip tiếng Anh 03', status: 'running', duration: 95.0, current_stage: 'tts', thumbnail_url: null, created_at: '2026-10-08T07:05:00Z' },
    { id: 'job_4n8w2c5r', title: 'Phim mẫu 01', status: 'completed', duration: 312.48, current_stage: null, thumbnail_url: null, created_at: '2026-10-07T06:02:00Z' },
    { id: 'job_6p9r2t5v', title: 'Phỏng vấn tiếng Anh', status: 'awaiting_speakers', duration: 146.0, current_stage: null, thumbnail_url: null, created_at: '2026-10-06T09:20:00Z' },
    { id: 'job_5r8t2w6y', title: 'Trailer mới', status: 'failed', duration: 270.0, current_stage: null, error_code: 'TTS_FAILED', thumbnail_url: null, created_at: '2026-10-06T03:05:00Z' },
  ],
};

export const NEW_DASHBOARD = {
  balance: 10,
  held: { credits: 0, jobs: 0 },
  usage_by_day: DASHBOARD.usage_by_day.map((d) => ({ ...d, credits: 0 })),
  usage_total: 0,
  status_counts: { queued: 0, running: 0, awaiting_speakers: 0, awaiting_review: 0, completed: 0, failed: 0, cancelled: 0 },
  total_jobs: 0,
  recent_jobs: [],
};

type Billing = { kind: string; status: string; credits: number; run_no: number; hold_id: string | null } | null;

function listItem(
  id: string,
  title: string,
  status: string,
  duration: number,
  extra: Partial<{
    progress: number;
    current_stage: string | null;
    source_lang: string;
    detected_lang: string | null;
    is_sample: boolean;
    error_code: string | null;
    billing: Billing;
    credits_spent: number;
    created_at: string;
  }> = {},
) {
  return {
    id,
    title,
    status,
    current_stage: null,
    progress: status === 'completed' ? 1 : 0,
    queue_position: null,
    source_lang: 'en',
    detected_lang: 'en',
    duration,
    has_video: true,
    is_sample: false,
    archived: false,
    outputs_stale: false,
    error_code: null,
    billing: null as Billing,
    credits_spent: 0,
    thumbnail_url: null,
    created_at: '2026-10-05T08:00:00Z',
    updated_at: '2026-10-08T08:00:00Z',
    ...extra,
  };
}

/** 9 video của Minh Anh (prototype Jobs.dc.html, mới nhất trước). */
export const JOB_ITEMS = [
  listItem('job_3t6w9y2b', 'Clip tiếng Anh 03', 'running', 95, {
    progress: 0.71,
    current_stage: 'tts',
    billing: { kind: 'dub', status: 'held', credits: 2, run_no: 1, hold_id: 'hld_a' },
    created_at: '2026-10-08T07:05:00Z',
  }),
  listItem('job_4n8w2c5r', 'Phim mẫu 01', 'completed', 312.48, {
    source_lang: 'zh',
    detected_lang: 'zh',
    billing: { kind: 'new_version', status: 'charged', credits: 6, run_no: 3, hold_id: 'hld_b' },
    credits_spent: 18,
    created_at: '2026-10-07T06:02:00Z',
  }),
  listItem('job_6p9r2t5v', 'Phỏng vấn tiếng Anh', 'awaiting_speakers', 146, {
    progress: 0.45,
    billing: { kind: 'dub', status: 'held', credits: 3, run_no: 1, hold_id: 'hld_c' },
    created_at: '2026-10-06T09:20:00Z',
  }),
  listItem('job_5r8t2w6y', 'Trailer mới', 'failed', 270, {
    progress: 0.64,
    error_code: 'TTS_FAILED',
    billing: { kind: 'dub', status: 'released', credits: 5, run_no: 1, hold_id: 'hld_d' },
    created_at: '2026-10-06T03:05:00Z',
  }),
  listItem('job_3p9x2w7e', 'Tập 2 cắt', 'completed', 288, {
    source_lang: 'zh',
    detected_lang: 'zh',
    billing: { kind: 'dub', status: 'charged', credits: 5, run_no: 1, hold_id: 'hld_e' },
    credits_spent: 5,
    created_at: '2026-10-05T08:32:00Z',
  }),
  listItem('job_5m7c3b9h', 'Hội thoại dài', 'failed', 107, {
    source_lang: 'auto',
    detected_lang: 'ja',
    progress: 0.15,
    error_code: 'LANGUAGE_NOT_SUPPORTED',
    billing: { kind: 'dub', status: 'released', credits: 2, run_no: 1, hold_id: 'hld_f' },
    created_at: '2026-10-05T02:14:00Z',
  }),
  listItem('job_1w6y4n2s', 'Trailer ngắn', 'cancelled', 72, {
    progress: 0.09,
    billing: { kind: 'dub', status: 'released', credits: 2, run_no: 1, hold_id: 'hld_g' },
    created_at: '2026-10-04T07:50:00Z',
  }),
  listItem('job_9c3v6b2d', 'Phim mẫu 02', 'completed', 220, {
    is_sample: true,
    billing: { kind: 'exempt', status: 'exempt', credits: 0, run_no: 1, hold_id: null },
    created_at: '2026-10-01T01:47:00Z',
  }),
];

export const JOB_LIST = { items: JOB_ITEMS, page: 1, page_size: 8, total: 9, status_counts: STATUS_COUNTS };

export const EMPTY_LIST = {
  items: [],
  page: 1,
  page_size: 8,
  total: 0,
  status_counts: NEW_DASHBOARD.status_counts,
};

export const CAPABILITIES = {
  source_langs: ['auto', 'en', 'zh'],
  tts: { engine: 'indextts2_vi', duration_modes: [1, 2], duration_factor_range: [0.5, 2.0] },
  adapters: {
    tts: [
      { name: 'indextts2_vi', default: true, clone: true, needs_ref_text: false, duration_modes: [1, 2], duration_factor_range: [0.5, 2.0], languages: ['vi'], available: true },
      { name: 'f5tts_vi', default: false, clone: true, needs_ref_text: true, duration_modes: [1, 2], duration_factor_range: [0.5, 2.0], languages: ['vi'], available: true },
      { name: 'mms_tts_vie', default: false, clone: false, needs_ref_text: false, duration_modes: [1], duration_factor_range: [0.8, 1.25], languages: ['vi'], available: true },
    ],
    translate: [
      { name: 'qwen25_hf', default: true, languages: ['en', 'zh'], uses_context: true, respects_max_chars: true, available: true },
    ],
  },
  billing: { credits_per_minute: 1, signup_bonus: 10, rounding: 'ceil_minute', extra_version: 'same_as_new', rerun_edited: 'free', credit_expiry: 'none' },
  diarize: true,
  limits: {
    max_upload_mb: 500,
    max_media_duration: 600,
    max_active_jobs: 5,
    max_active_jobs_per_user: 2,
    voice_sample_seconds: [5, 15],
    preview_max_chars: 200,
  },
};

export function estimate(credits: number, balance = 12, duration = credits * 60, kind = 'dub') {
  const enough = balance >= credits;
  return {
    kind,
    duration,
    minutes: Math.ceil(duration / 60),
    credits_per_minute: 1,
    credits,
    free: credits === 0,
    balance,
    enough,
    shortfall: Math.max(0, credits - balance),
    balance_after: enough ? balance - credits : balance,
    suggested_pack_id: enough ? null : 'pack_2d4f6h8k',
  };
}

const STAGE_NAMES = ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'] as const;
type StageNameValue = (typeof STAGE_NAMES)[number];

export interface StageSpec {
  status?: 'pending' | 'running' | 'done' | 'failed' | 'skipped';
  progress?: number;
  elapsed_sec?: number | null;
}

/** Job chi tiết (GET /jobs/{id}) với trạng thái và khâu cho trước. */
export function jobDetail(
  id: string,
  status: string,
  stageSpec: Partial<Record<StageNameValue, StageSpec>>,
  extra: Record<string, unknown> = {},
) {
  return {
    id,
    title: 'phim_mau_01',
    owner_id: ME.id,
    status,
    current_stage: null,
    progress: 0,
    queue_position: null,
    cancel_requested: false,
    detected_lang: null,
    detected_lang_prob: null,
    run_no: 1,
    outputs_stale: false,
    pause_reason: null,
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
    counts: { segments: 0, speakers: 0 },
    address_matrix: null,
    stages: STAGE_NAMES.map((name) => ({
      name,
      status: stageSpec[name]?.status ?? 'pending',
      progress: stageSpec[name]?.progress ?? (stageSpec[name]?.status === 'done' ? 1 : 0),
      started_at: null,
      finished_at: null,
      elapsed_sec: stageSpec[name]?.elapsed_sec ?? null,
      message: null,
      error: null,
    })),
    billing: { kind: 'dub', status: 'held', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' },
    credits_spent: 0,
    error: null,
    thumbnail_url: null,
    created_at: '2026-10-07T10:35:02Z',
    started_at: null,
    finished_at: null,
    updated_at: '2026-10-07T10:39:12Z',
    ...extra,
  };
}

export interface SseEvent {
  event: string;
  data: unknown;
  id?: string;
}

/**
 * Luồng SSE trả một lần. Mặc định retry dài để trình duyệt không nối lại trong lúc test; retry ngắn khi test cần mỗi
 * lần nối lại nhận ảnh chụp mới.
 */
export function sse(events: readonly SseEvent[], retryMs = 60_000): MockResponse {
  const body = events
    .map((e) => `${e.id ? `id: ${e.id}\n` : ''}event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`)
    .join('');
  return {
    headers: { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' },
    raw: `retry: ${retryMs}\n\n${body}`,
  };
}

/** Sự kiện job.status (ảnh chụp lúc kết nối khi previous là null và không có id). */
export function statusEvent(job: ReturnType<typeof jobDetail>, previous: string | null, extra: Record<string, unknown> = {}) {
  return {
    job_id: job.id,
    status: job.status,
    previous,
    progress: job.progress,
    current_stage: job.current_stage,
    queue_position: job.queue_position,
    cancel_requested: job.cancel_requested,
    run_no: job.run_no,
    outputs_stale: false,
    error: job.error,
    stages: job.stages,
    at: '2026-10-07T10:49:40Z',
    ...extra,
  };
}
