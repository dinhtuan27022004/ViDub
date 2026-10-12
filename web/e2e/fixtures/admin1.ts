/**
 * Dữ liệu giả lập cho e2e khu quản trị phần 1 (Đăng nhập quản trị, Tổng quan, Người dùng), lấy theo ví dụ của
 * hợp đồng API (docs/spec/06-hợp-đồng-api--02-endpoint.md, mục /api/v1/admin/*).
 */
import type { MockResponse } from '../mockApi';

export const ADMIN_ME = {
  user: { id: 'usr_9q2w7e4r', display_name: 'Quản trị viên', role: 'admin', email: 'quantri@example.com' },
  expires_at: '2026-10-08T22:32:20Z',
};

export const ADMIN_LOGIN_OK = {
  user: { id: 'usr_9q2w7e4r', email: 'quantri@example.com', display_name: 'Quản trị viên', role: 'admin' },
  expires_at: '2026-10-08T22:32:20Z',
};

export const HEALTH_OK: MockResponse = {
  body: { status: 'ok', checks: { db: 'ok' }, gpu_last_heartbeat: null, time: '2026-10-08T14:32:20Z' },
};

const DAILY_14 = [
  ['2026-09-25', 236],
  ['2026-09-26', 251],
  ['2026-09-27', 198],
  ['2026-09-28', 274],
  ['2026-09-29', 289],
  ['2026-09-30', 305],
  ['2026-10-01', 312],
  ['2026-10-02', 356],
  ['2026-10-03', 401],
  ['2026-10-04', 377],
  ['2026-10-05', 428],
  ['2026-10-06', 455],
  ['2026-10-07', 539],
  ['2026-10-08', 252],
].map(([date, credits]) => ({ date, credits }));

export function adminStats(range: '7d' | '14d' | '30d' = '14d') {
  const days = range === '7d' ? DAILY_14.slice(-7) : DAILY_14;
  return {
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
    credits_used_daily: days,
    queue: {
      running: 1,
      queued: 3,
      awaiting_speakers: 3,
      awaiting_review: 4,
      summary: '1 video đang xử lý, 3 video đang xếp hàng',
    },
    recent_orders: [
      { id: 'ord_5h8j2k4m', user: 'Lê Thu Hà', pack_name: 'Gói Dùng thử', amount_vnd: 99000, status: 'pending' },
      { id: 'ord_7n2q4s6v', user: 'Trần Quốc Bảo', pack_name: 'Gói Phổ biến', amount_vnd: 279000, status: 'succeeded' },
      { id: 'ord_9b3d5f7h', user: 'Nguyễn Hoàng Nam', pack_name: 'Gói Lớn', amount_vnd: 749000, status: 'refunded' },
    ],
    incidents: [
      {
        job_id: 'job_9w3e5r7t',
        title: 'phong_su_bien',
        user: 'Trần Quốc Bảo',
        error_code: 'GPU_OUT_OF_MEMORY',
        refunded_credits: 4,
      },
      {
        job_id: 'job_2k4m6p8r',
        title: 'bai_hoc_so_3',
        user: 'Lê Thu Hà',
        error_code: 'NO_SPEECH_DETECTED',
        refunded_credits: 2,
      },
    ],
  };
}

export const SYSTEM_STATUS = {
  version: '0.1.0',
  profile: 'gpu12',
  gpu: {
    name: 'RTX 5070 Ti',
    memory_total_mb: 16303,
    memory_used_mb: 13200,
    utilization_percent: 87,
    online: true,
    last_heartbeat: '2026-10-08T07:32:15Z',
    current_job_id: 'job_2c8v5n1d',
    current_stage: 'tts',
    current_adapter: 'indextts2_vi',
  },
  cpu_worker: { online: true, last_heartbeat: '2026-10-08T07:32:15Z' },
  queue: {
    items: [
      {
        job_id: 'job_2c8v5n1d',
        title: 'Clip tiếng Anh 03',
        owner_id: 'usr_4k8m2q7x',
        owner_name: 'Minh Anh',
        status: 'running',
        current_stage: 'tts',
        position: 1,
      },
    ],
    tasks_queued: 0,
  },
  models: {
    separate: { adapter: 'demucs', model: 'htdemucs' },
    asr: { adapter: 'faster_whisper', model: 'large-v3' },
    diarize: { adapter: 'pyannote', model: null },
    translate: { adapter: 'llm_api', model: null },
    tts: { adapter: 'indextts2_vi', model: null },
    mix: { adapter: 'ffmpeg_mix', model: null },
  },
  storage: { data_dir: '/data', free_gb: 120.5 },
  time: '2026-10-08T07:32:20Z',
};

export const MINH_ANH = {
  id: 'usr_4k8m2q7x',
  display_name: 'Minh Anh',
  email: 'minhanh@example.com',
  role: 'user',
  status: 'active',
  balance: 12,
  held: 5,
  jobs: 9,
  created_at: '2026-10-01T02:14:09Z',
  last_active_at: '2026-10-08T07:05:12Z',
};

export const HOANG_LONG = {
  id: 'usr_8z4c2v6q',
  display_name: 'Nguyễn Hoàng Long',
  email: 'hoanglong@example.com',
  role: 'user',
  status: 'locked',
  balance: 4,
  held: 0,
  jobs: 6,
  created_at: '2026-09-28T10:03:00Z',
  last_active_at: '2026-10-07T01:30:00Z',
};

export function usersPage(items: unknown[], total = items.length, page = 1, pageSize = 20) {
  return { items, page, page_size: pageSize, total };
}

export function minhAnhDetail(balance = 12, adjusted = 0) {
  return {
    user: {
      id: MINH_ANH.id,
      display_name: 'Minh Anh',
      email: 'minhanh@example.com',
      role: 'user',
      status: 'active',
      lock: null,
      created_at: MINH_ANH.created_at,
      last_active_at: MINH_ANH.last_active_at,
    },
    credits: { balance, held: 5, bonus: 10, purchased: 30, adjusted, charged: 23 },
    jobs: { total: 9, completed: 4, failed: 1, cancelled: 2, in_progress: 2 },
    recent_jobs: [],
  };
}

export const MINH_ANH_LEDGER = {
  items: [
    {
      id: 'led_9a1b2c3d',
      category: 'usage',
      type: 'hold',
      amount: -2,
      balance_after: 12,
      hold_status: 'held',
      description: 'Lồng tiếng “Clip tiếng Anh 03”',
      job: { id: 'job_2c8v5n1d', title: 'Clip tiếng Anh 03', run_no: 1 },
      order_id: null,
      reason: null,
      created_at: '2026-10-08T07:05:00Z',
    },
    {
      id: 'led_6c7d8e9f',
      category: 'refund',
      type: 'release',
      amount: 5,
      balance_after: 35,
      hold_status: null,
      description: 'Hoàn credit “Trailer mới” gặp sự cố',
      job: { id: 'job_5r8t2w6y', title: 'Trailer mới', run_no: 1 },
      order_id: null,
      reason: null,
      created_at: '2026-10-06T03:19:00Z',
    },
    {
      id: 'led_1x2y3z4w',
      category: 'refund',
      type: 'release',
      amount: 2,
      balance_after: 40,
      hold_status: null,
      description: 'Hoàn credit “Trailer ngắn”: Bạn đã huỷ video',
      job: { id: 'job_1w6y4n2s', title: 'Trailer ngắn', run_no: 1 },
      order_id: null,
      reason: null,
      created_at: '2026-10-04T07:53:00Z',
    },
  ],
  page: 1,
  page_size: 10,
  total: 3,
};

export const MINH_ANH_JOBS = {
  items: [
    {
      id: 'job_5r8t2w6y',
      title: 'Trailer mới',
      owner: { id: MINH_ANH.id, display_name: 'Minh Anh' },
      status: 'failed',
      duration: 270.0,
      billing: { kind: 'dub', status: 'released', credits: 5, run_no: 1, hold_id: 'hld_9p3x7k2m' },
      credits_spent: 0,
      error_code: 'TTS_FAILED',
      created_at: '2026-10-06T03:05:10Z',
    },
    {
      id: 'job_7k2m9qxa',
      title: 'Phim mẫu 01',
      owner: { id: MINH_ANH.id, display_name: 'Minh Anh' },
      status: 'completed',
      duration: 312.0,
      billing: { kind: 'new_version', status: 'charged', credits: 6, run_no: 3, hold_id: null },
      credits_spent: 18,
      error_code: null,
      created_at: '2026-10-07T06:02:00Z',
    },
  ],
  page: 1,
  page_size: 5,
  total: 2,
};

export const MINH_ANH_TRANSACTIONS = {
  summary: {
    total: 1,
    succeeded: 1,
    pending: 0,
    failed: 0,
    expired: 0,
    refunded: 0,
    revenue_vnd: 99000,
    success_rate: 1,
  },
  items: [
    {
      id: 'ord_3m5n7p9q',
      code: 'GD-10507',
      invoice_no: 'HD-2026-0107',
      user: { id: MINH_ANH.id, display_name: 'Minh Anh' },
      pack_name: 'Gói Dùng thử',
      amount_vnd: 99000,
      method: 'bank_qr',
      status: 'succeeded',
      created_at: '2026-10-03T02:15:00Z',
    },
  ],
  page: 1,
  page_size: 1,
  total: 1,
};
