/**
 * Dữ liệu giả lập cho e2e của ba trang quản trị Credit và giao dịch, Khảo sát chất lượng, Hệ thống
 * (theo ví dụ của docs/spec/06-hợp-đồng-api--02-endpoint.md).
 */
import type { Request } from '@playwright/test';

import type { MockResponse, MockRoutes } from '../mockApi';

export const ADMIN_ME = {
  user: { id: 'usr_9q2w7e4r', display_name: 'Quản trị viên', role: 'admin', email: 'quantri@example.com' },
  expires_at: '2026-10-08T22:32:20Z',
};

/** Mọi trang quản trị cần phiên quản trị. */
export function adminRoutes(extra: MockRoutes): MockRoutes {
  return { 'GET /api/v1/admin/auth/me': { body: ADMIN_ME }, ...extra };
}

/* ------------------------------------------------------------------ Credit và giao dịch */

export const ADMIN_PACKS = {
  packs: [
    { id: 'pack_2d4f6h8k', name: 'Gói Dùng thử', credits: 30, price_vnd: 99000, badge: null, is_active: true, sort_order: 1, orders_succeeded: 45 },
    { id: 'pack_3p5r7t9v', name: 'Gói Phổ biến', credits: 100, price_vnd: 279000, badge: 'Tiết kiệm 15%', is_active: true, sort_order: 2, orders_succeeded: 15 },
    { id: 'pack_4w6x8y0z', name: 'Gói Lớn', credits: 300, price_vnd: 749000, badge: null, is_active: true, sort_order: 3, orders_succeeded: 0 },
    { id: 'pack_6k8m2p4r', name: 'Gói Sinh viên', credits: 50, price_vnd: 129000, badge: null, is_active: false, sort_order: 4, orders_succeeded: 0 },
  ],
};

export const PUBLIC_PACKS = {
  packs: ADMIN_PACKS.packs.filter((p) => p.is_active).map(({ id, name, credits, price_vnd, badge }) => ({ id, name, credits, price_vnd, badge })),
  pricing: { credits_per_minute: 1, signup_bonus: 10 },
  methods: ['bank_qr', 'e_wallet', 'card'],
  simulated: true,
};

export const PRICING = {
  version: 3,
  credits_per_minute: 1,
  signup_bonus: 10,
  extra_version: 'same_as_new',
  rerun_edited: 'free',
  credit_expiry: 'none',
  auto_refund_failed: true,
  auto_refund_cancelled: true,
  low_balance_threshold: 5,
  order_expiry_minutes: 15,
  updated_at: '2026-10-01T00:00:00Z',
};

export const SUMMARY = {
  total: 66,
  succeeded: 60,
  pending: 1,
  failed: 3,
  expired: 0,
  refunded: 2,
  revenue_vnd: 8640000,
  success_rate: 0.91,
};

const PACK_SUMMARY: Record<string, { succeeded: number; revenue_vnd: number }> = {
  pack_2d4f6h8k: { succeeded: 45, revenue_vnd: 4455000 },
  pack_3p5r7t9v: { succeeded: 15, revenue_vnd: 4185000 },
  pack_4w6x8y0z: { succeeded: 0, revenue_vnd: 0 },
  pack_6k8m2p4r: { succeeded: 0, revenue_vnd: 0 },
};

export const TRANSACTIONS = [
  { id: 'ord_1a2b3c4d', code: 'GD-10566', invoice_no: 'HĐ-10566', user: { id: 'usr_1m2n3b4v', display_name: 'Đỗ Ngọc Mai' }, pack_name: 'Gói Dùng thử', amount_vnd: 99000, method: 'e_wallet', status: 'succeeded', created_at: '2026-10-08T06:58:00Z' },
  { id: 'ord_7n2q4s6v', code: 'GD-10565', invoice_no: 'HĐ-10565', user: { id: 'usr_5t6y7u8i', display_name: 'Trần Quốc Bảo' }, pack_name: 'Gói Phổ biến', amount_vnd: 279000, method: 'bank_qr', status: 'succeeded', created_at: '2026-10-08T04:20:00Z' },
  { id: 'ord_5h8j2k4m', code: 'GD-10561', invoice_no: null, user: { id: 'usr_6h3j8k1m', display_name: 'Vũ Thanh Tâm' }, pack_name: 'Gói Phổ biến', amount_vnd: 279000, method: 'e_wallet', status: 'pending', created_at: '2026-10-08T02:31:00Z' },
  { id: 'ord_3x4c5v6b', code: 'GD-10564', invoice_no: null, user: { id: 'usr_9o8i7u6y', display_name: 'Lê Thu Hà' }, pack_name: 'Gói Dùng thử', amount_vnd: 99000, method: 'card', status: 'failed', created_at: '2026-10-08T03:47:00Z' },
];

/** GET /admin/billing/transactions: summary theo gói khi có pack_id, lọc status cho items. */
export function transactionsHandler(request: Request): MockResponse {
  const url = new URL(request.url());
  const packId = url.searchParams.get('pack_id');
  const status = url.searchParams.get('status');
  const pageSize = Number(url.searchParams.get('page_size') ?? 20);
  const packSummary = packId ? PACK_SUMMARY[packId] : undefined;
  const summary = packSummary ? { ...SUMMARY, ...packSummary } : SUMMARY;
  const items = TRANSACTIONS.filter((t) => !status || t.status === status).slice(0, pageSize);
  return {
    body: { summary, items, page: 1, page_size: pageSize, total: status ? items.length : TRANSACTIONS.length },
  };
}

export const STATS = {
  timezone: 'Asia/Ho_Chi_Minh',
  generated_at: '2026-10-08T07:32:20Z',
  tiles: {
    users_total: 248,
    users_new_this_week: 31,
    jobs_today: 42,
    credits_used_this_month: 3120,
    revenue_this_month_vnd: 8640000,
    jobs_failed_24h: 2,
  },
  credits_used_daily: [{ date: '2026-10-08', credits: 252 }],
  queue: { running: 1, queued: 3, awaiting_speakers: 3, awaiting_review: 4, summary: '1 video đang xử lý, 3 video đang xếp hàng' },
  recent_orders: [],
  incidents: [
    { job_id: 'job_9w3e5r7t', title: 'phong_su_bien', user: 'Trần Quốc Bảo', error_code: 'GPU_OUT_OF_MEMORY', refunded_credits: 4 },
    { job_id: 'job_2k4m6p8r', title: 'bai_hoc_so_3', user: 'Lê Thu Hà', error_code: 'NO_SPEECH_DETECTED', refunded_credits: 2 },
  ],
};

export function billingRoutes(extra: MockRoutes = {}): MockRoutes {
  return adminRoutes({
    'GET /api/v1/admin/billing/packs': { body: ADMIN_PACKS },
    'GET /api/v1/billing/packs': { body: PUBLIC_PACKS },
    'GET /api/v1/admin/billing/settings': { body: PRICING },
    'GET /api/v1/admin/billing/transactions': transactionsHandler,
    'GET /api/v1/admin/stats': { body: STATS },
    ...extra,
  });
}

/* ------------------------------------------------------------------ Khảo sát */

export const MOS_SETS = {
  items: [
    {
      id: 'set_4m8q2x7c',
      name: 'Bộ chính v1',
      status: 'open',
      main: true,
      systems: ['human_ref', 'indextts2_vi_m2', 'indextts25_vi_m2', 'indextts25_vi_m3', 'f5tts_vi_m2', 'mms_tts_vie_m1'],
      sentences: 30,
      items: 180,
      items_per_session: 30,
      raters: 14,
      ratings: 420,
      min_raters: 20,
      target_raters: 24,
      link: '/eval/set_4m8q2x7c',
      created_at: '2026-10-02T03:00:00Z',
      closed_at: null,
    },
    {
      id: 'set_9d2k5p1w',
      name: 'Bộ thử nghiệm',
      status: 'closed',
      main: false,
      systems: ['indextts2_vi_m2', 'f5tts_vi_m2', 'mms_tts_vie_m1'],
      sentences: 10,
      items: 30,
      items_per_session: 10,
      raters: 3,
      ratings: 30,
      min_raters: null,
      target_raters: null,
      link: '/eval/set_9d2k5p1w',
      created_at: '2026-09-28T03:00:00Z',
      closed_at: '2026-10-01T10:00:00Z',
    },
  ],
};

const score = (mean: number, ci95: number) => ({ mean, ci95 });

export const MOS_RESULTS = {
  set_id: 'set_4m8q2x7c',
  status: 'open',
  raters: 14,
  ratings: 420,
  min_raters: 20,
  enough_raters: false,
  systems: [
    { system: 'human_ref', n: 70, naturalness: score(4.52, 0.14), similarity: null, sync: null },
    { system: 'indextts2_vi_m2', n: 70, naturalness: score(3.61, 0.19), similarity: score(3.48, 0.21), sync: score(3.72, 0.24) },
    { system: 'indextts25_vi_m2', n: 70, naturalness: score(3.84, 0.18), similarity: score(3.66, 0.2), sync: score(3.79, 0.23) },
    { system: 'indextts25_vi_m3', n: 70, naturalness: score(3.79, 0.19), similarity: score(3.63, 0.21), sync: score(3.95, 0.22) },
    { system: 'f5tts_vi_m2', n: 70, naturalness: score(3.52, 0.2), similarity: score(3.41, 0.22), sync: score(3.88, 0.23) },
    { system: 'mms_tts_vie_m1', n: 70, naturalness: score(2.86, 0.21), similarity: score(1.62, 0.17), sync: null },
  ],
};

export const MOS_CSV =
  'system,n,naturalness_mean,naturalness_ci95,similarity_mean,similarity_ci95,sync_mean,sync_ci95\nhuman_ref,70,4.52,0.14,,,,\n';

/** GET /eval/mos/results: format=csv trả file, json trả MOS_RESULTS. */
export function mosResultsHandler(request: Request): MockResponse {
  const url = new URL(request.url());
  if (url.searchParams.get('format') === 'csv') {
    return {
      raw: MOS_CSV,
      headers: {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': 'attachment; filename="mos_set_4m8q2x7c.csv"',
      },
    };
  }
  return { body: MOS_RESULTS };
}

/* ------------------------------------------------------------------ Hệ thống */

/** Trạng thái GET /system/status với heartbeat "vừa xong" so với `now`. */
export function systemStatus(now: Date, over: { gpuOnline?: boolean; gpuBeatAgo?: number; free?: number } = {}) {
  const ago = (s: number) => new Date(now.getTime() - s * 1000).toISOString();
  return {
    version: '1.0.0',
    profile: 'gpu12',
    gpu: {
      name: 'NVIDIA GeForce RTX 5070 Ti',
      memory_total_mb: 16303,
      memory_used_mb: 7840,
      utilization_percent: 87,
      online: over.gpuOnline ?? true,
      last_heartbeat: ago(over.gpuBeatAgo ?? 3),
      current_job_id: 'job_7k2m9qxa',
      current_stage: 'tts',
      current_adapter: 'indextts2_vi',
    },
    cpu_worker: { online: true, last_heartbeat: ago(1) },
    queue: {
      items: [
        { job_id: 'job_7k2m9qxa', title: 'Clip tiếng Anh 03', owner_id: 'usr_4k8m2q7x', owner_name: 'Minh Anh', status: 'running', current_stage: 'tts', position: 1 },
        { job_id: 'job_2c8v5n1d', title: 'Cảnh đêm 3', owner_id: 'usr_6h3j8k1m', owner_name: 'Vũ Thanh Tâm', status: 'queued', current_stage: null, position: 2 },
      ],
      tasks_queued: 1,
    },
    models: {
      separate: { adapter: 'demucs', model: 'htdemucs' },
      asr: { adapter: 'faster_whisper', model: 'large-v3 int8_float16' },
      diarize: { adapter: 'pyannote', model: 'pyannote/speaker-diarization-community-1' },
      translate: { adapter: 'llm_api', model: 'gemini-flash' },
      tts: { adapter: 'indextts2_vi', model: 'dinhthuan/index-tts-2-vietnamese' },
      mix: { adapter: 'ffmpeg_mix', model: null },
    },
    storage: { data_dir: '/data', free_gb: over.free ?? 182.4 },
    time: now.toISOString(),
  };
}

export function health(checks: Partial<Record<'database' | 'redis' | 'gpu_worker' | 'cpu_worker' | 'disk', string>> = {}) {
  const all = { database: 'ok', redis: 'ok', gpu_worker: 'ok', cpu_worker: 'ok', disk: 'ok', ...checks };
  const ok = Object.values(all).every((v) => v === 'ok');
  return { status: ok ? 'ok' : 'degraded', checks: all, gpu_last_heartbeat: null, time: '2026-10-08T07:32:20Z' };
}

export const CAPABILITIES = {
  source_langs: ['auto', 'en', 'zh'],
  tts: { engine: 'indextts2_vi', duration_modes: [1, 2], duration_factor_range: [0.5, 2.0] },
  adapters: {
    tts: [
      { name: 'indextts2_vi', default: true, clone: true, needs_ref_text: false, duration_modes: [1, 2], duration_factor_range: [0.5, 2.0], languages: ['vi'], available: true },
      { name: 'f5tts_vi', default: false, clone: true, needs_ref_text: true, duration_modes: [1, 2], duration_factor_range: [0.5, 2.0], languages: ['vi'], available: true },
      { name: 'vixtts', default: false, clone: true, needs_ref_text: false, duration_modes: [1], duration_factor_range: [0.8, 1.25], languages: ['vi'], available: false },
      { name: 'mms_tts_vie', default: false, clone: false, needs_ref_text: false, duration_modes: [1], duration_factor_range: [0.8, 1.25], languages: ['vi'], available: true },
    ],
    translate: [
      { name: 'xah', default: true, languages: ['en', 'zh'], uses_context: true, respects_max_chars: true, available: true },
      { name: 'nllb200', default: false, languages: ['en', 'zh'], uses_context: false, respects_max_chars: false, available: true },
    ],
  },
  billing: { credits_per_minute: 1, signup_bonus: 10, rounding: 'ceil_minute', extra_version: 'same_as_new', rerun_edited: 'free', credit_expiry: 'none' },
  diarize: true,
  limits: { max_upload_mb: 2048, max_media_duration: 3600, max_active_jobs: 5, max_active_jobs_per_user: 2, voice_sample_seconds: [5, 15], preview_max_chars: 300 },
};
