/**
 * Dữ liệu giả lập cho e2e của Giọng đọc, Credit và trang khảo sát MOS (theo ví dụ của Hợp đồng API), cùng tiện ích
 * trả audio cho thẻ <audio>/<video>.
 */
import type { Page } from '@playwright/test';

import { BALANCE, ME } from '../mockApi';

/** WAV PCM 8 bit mono 8 kHz im lặng dài `seconds` giây. */
export function silentWav(seconds: number): Buffer {
  const rate = 8000;
  const samples = Math.round(rate * seconds);
  const buf = Buffer.alloc(44 + samples);
  buf.write('RIFF', 0, 'ascii');
  buf.writeUInt32LE(36 + samples, 4);
  buf.write('WAVE', 8, 'ascii');
  buf.write('fmt ', 12, 'ascii');
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(rate, 24);
  buf.writeUInt32LE(rate, 28);
  buf.writeUInt16LE(1, 32);
  buf.writeUInt16LE(8, 34);
  buf.write('data', 36, 'ascii');
  buf.writeUInt32LE(samples, 40);
  buf.fill(0x80, 44);
  return buf;
}

/**
 * Trả WAV ngắn cho mọi đường dẫn audio (…/audio) và đoạn phim; đăng ký sau mockApi nên được ưu tiên.
 * Trả về danh sách URL đã được tải.
 */
export async function mockAudio(page: Page): Promise<string[]> {
  const urls: string[] = [];
  const wav = silentWav(1.2);
  await page.route(
    (url) => url.pathname.startsWith('/api/') && url.pathname.endsWith('/audio'),
    async (route) => {
      urls.push(route.request().url());
      await route.fulfill({ status: 200, contentType: 'audio/wav', body: wav });
    },
  );
  return urls;
}

export const USER_BASE = {
  'GET /api/v1/auth/me': { body: ME },
  'GET /api/v1/credits/balance': { body: BALANCE },
};

/* ------------------------------------------------------------------ Giọng đọc */

export const VOICE_BUILTIN_1 = {
  id: 'voice_3h8d1x7k',
  is_builtin: true,
  name: 'Nữ miền Bắc trầm',
  gender: 'female',
  duration: 9.4,
  ref_text: 'Hôm nay tôi đọc thử vài câu.',
  source: { type: 'upload' },
  consent_note: 'Giọng của thành viên nhóm, đã đồng ý cho dùng trong ứng dụng.',
  created_at: '2026-09-28T03:00:00Z',
};

export const VOICE_BUILTIN_2 = {
  id: 'voice_9q2m4c1z',
  is_builtin: true,
  name: 'Nam miền Nam',
  gender: 'male',
  duration: 7.1,
  ref_text: 'Xin chào các bạn.',
  source: { type: 'upload' },
  consent_note: 'Người thu âm đã đồng ý bằng văn bản ngày 29/09/2026.',
  created_at: '2026-09-29T03:00:00Z',
};

export const VOICE_BUILTIN_3 = {
  id: 'voice_5t7w0b3e',
  is_builtin: true,
  name: 'Nữ trẻ',
  gender: 'female',
  duration: 6.2,
  ref_text: null,
  source: { type: 'upload' },
  consent_note: 'Tình nguyện viên thu âm, chỉ dùng trong ứng dụng.',
  created_at: '2026-10-02T03:00:00Z',
};

export const VOICE_OWN = {
  id: 'voice_9t4w6p2c',
  is_builtin: false,
  name: 'Lão Trương (Phim mẫu 01)',
  gender: 'male',
  duration: 8.38,
  ref_text: null,
  source: { type: 'speaker', job_id: 'job_7k2m9qxa', speaker_id: 'spk_0' },
  consent_note: 'Lưu từ Phim mẫu 01 ngày 07/10/2026, mẫu cắt từ video của chính người dùng',
  created_at: '2026-10-07T11:25:03Z',
};

export function voicesPage(items: unknown[]) {
  return { items, page: 1, page_size: 200, total: items.length };
}

const ttsAdapter = (name: string, extra: Record<string, unknown>) => ({
  name,
  default: false,
  clone: true,
  needs_ref_text: false,
  duration_modes: [1, 2],
  duration_factor_range: [0.5, 2.0],
  languages: ['vi'],
  available: true,
  ...extra,
});

export const CAPABILITIES = {
  source_langs: ['auto', 'en', 'zh'],
  tts: { engine: 'indextts2_vi', duration_modes: [1, 2], duration_factor_range: [0.5, 2.0] },
  adapters: {
    tts: [
      ttsAdapter('indextts2_vi', { default: true }),
      ttsAdapter('f5tts_vi', { needs_ref_text: true }),
      ttsAdapter('mms_tts_vie', { clone: false, duration_modes: [1], duration_factor_range: [0.8, 1.25] }),
    ],
    translate: [],
  },
  billing: {
    credits_per_minute: 1,
    signup_bonus: 10,
    rounding: 'ceil_minute',
    extra_version: 'same_as_new',
    rerun_edited: 'free',
    credit_expiry: 'none',
  },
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

export const JOB_INTERVIEW = {
  id: 'job_6t1r8m3k',
  title: 'Phỏng vấn tiếng Anh',
};

/* ------------------------------------------------------------------ Credit */

let ledgerSeq = 0;
function led(patch: Record<string, unknown>) {
  ledgerSeq += 1;
  return {
    id: `led_${String(ledgerSeq).padStart(4, '0')}`,
    category: 'usage',
    type: 'hold',
    amount: 0,
    balance_after: 0,
    hold_status: null,
    description: '',
    job: null,
    order_id: null,
    reason: null,
    created_at: '2026-10-05T02:00:00Z',
    ...patch,
  };
}

/** Lịch sử của Minh Anh (mới nhất trước): nạp 40, đã trừ 23, đang giữ 5, đã hoàn 9, số dư 12. */
export const LEDGER_ITEMS = [
  led({ amount: -2, balance_after: 12, hold_status: 'held', description: 'Lồng tiếng “Clip tiếng Anh 03”', job: { id: 'job_3w5e7r9t', title: 'Clip tiếng Anh 03', run_no: 1 }, created_at: '2026-10-08T07:05:00Z' }),
  led({ amount: -6, balance_after: 14, hold_status: 'charged', description: 'Bản giọng đọc chuẩn “Phim mẫu 01”', job: { id: 'job_7k2m9qxa', title: 'Phim mẫu 01', run_no: 3 }, created_at: '2026-10-07T06:31:00Z' }),
  led({ amount: -6, balance_after: 20, hold_status: 'charged', description: 'Bản giọng nhanh “Phim mẫu 01”', job: { id: 'job_7k2m9qxa', title: 'Phim mẫu 01', run_no: 2 }, created_at: '2026-10-07T06:24:00Z' }),
  led({ amount: -6, balance_after: 26, hold_status: 'charged', description: 'Lồng tiếng “Phim mẫu 01”', job: { id: 'job_7k2m9qxa', title: 'Phim mẫu 01', run_no: 1 }, created_at: '2026-10-07T06:02:00Z' }),
  led({ amount: -3, balance_after: 32, hold_status: 'held', description: 'Lồng tiếng “Phỏng vấn tiếng Anh”', job: { id: 'job_6t1r8m3k', title: 'Phỏng vấn tiếng Anh', run_no: 1 }, created_at: '2026-10-06T09:20:00Z' }),
  led({ category: 'refund', type: 'release', amount: 5, balance_after: 35, description: 'Hoàn credit “Trailer mới” gặp sự cố', created_at: '2026-10-06T03:19:00Z' }),
  led({ amount: -5, balance_after: 30, hold_status: 'released', description: 'Lồng tiếng “Trailer mới”', created_at: '2026-10-06T03:05:00Z' }),
  led({ amount: -5, balance_after: 35, hold_status: 'charged', description: 'Lồng tiếng “Tập 2 cắt”', created_at: '2026-10-05T08:32:00Z' }),
  led({ category: 'refund', type: 'release', amount: 2, balance_after: 40, description: 'Hoàn credit “Hội thoại dài” gặp sự cố', created_at: '2026-10-05T02:16:00Z' }),
  led({ amount: -2, balance_after: 38, hold_status: 'released', description: 'Lồng tiếng “Hội thoại dài”', created_at: '2026-10-05T02:14:00Z' }),
  led({ category: 'refund', type: 'release', amount: 2, balance_after: 40, description: 'Hoàn credit “Trailer ngắn”', created_at: '2026-10-04T07:53:00Z' }),
  led({ amount: -2, balance_after: 38, hold_status: 'released', description: 'Lồng tiếng “Trailer ngắn”', created_at: '2026-10-04T07:50:00Z' }),
  led({ category: 'topup', type: 'purchase', amount: 30, balance_after: 40, description: 'Mua Gói Dùng thử', order_id: 'ord_8c4v6b2n', created_at: '2026-10-03T02:15:00Z' }),
  led({ category: 'topup', type: 'signup_bonus', amount: 10, balance_after: 10, description: 'Tặng khi đăng ký', created_at: '2026-10-01T01:47:00Z' }),
];

export function ledgerPage(items: unknown[], page = 1, pageSize = 100, total = items.length) {
  return { items, page, page_size: pageSize, total };
}

export const PACKS = {
  packs: [
    { id: 'pack_2d4f6h8k', name: 'Gói Dùng thử', credits: 30, price_vnd: 99000, badge: null },
    { id: 'pack_3p5r7t9v', name: 'Gói Phổ biến', credits: 100, price_vnd: 279000, badge: 'Tiết kiệm 15%' },
    { id: 'pack_4w6x8y0z', name: 'Gói Lớn', credits: 300, price_vnd: 749000, badge: null },
  ],
  pricing: { credits_per_minute: 1, signup_bonus: 10 },
  methods: ['bank_qr', 'e_wallet', 'card'],
  simulated: true,
};

export const ORDER_PENDING = {
  id: 'ord_3x7m2k9q',
  code: 'GD-10567',
  status: 'pending',
  pack: { id: 'pack_3p5r7t9v', name: 'Gói Phổ biến' },
  credits: 100,
  amount_vnd: 279000,
  method: 'bank_qr',
  provider: 'simulated',
  next_action: { type: 'qr', qr_payload: 'LTV-DEMO|GD-10567|279000', transfer_note: 'GD10567' },
  created_at: '2026-10-08T07:35:10Z',
  expires_at: '2026-10-08T07:50:10Z',
  paid_at: null,
  ledger_entry_id: null,
  balance_after: null,
  invoice_no: null,
};

export const ORDER_SUCCEEDED = {
  ...ORDER_PENDING,
  status: 'succeeded',
  next_action: null,
  paid_at: '2026-10-08T07:36:02Z',
  ledger_entry_id: 'led_8r2t4v6x',
  balance_after: 112,
  invoice_no: 'HĐ-10567',
};

export const ORDER_FAILED = { ...ORDER_PENDING, status: 'failed', next_action: null };

export const INVOICE = {
  invoice_no: 'HĐ-10507',
  order_id: 'ord_8c4v6b2n',
  code: 'GD-10507',
  buyer: { name: 'Minh Anh', email: 'minhanh@example.com' },
  pack_name: 'Gói Dùng thử',
  credits: 30,
  amount_vnd: 99000,
  method: 'bank_qr',
  paid_at: '2026-10-03T02:15:00Z',
  simulated: true,
  note: 'Hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế',
  refunded_at: null,
};

export const DASHBOARD = {
  balance: 12,
  held: { credits: 5, jobs: 2 },
  usage_by_day: [],
  usage_total: 23,
  status_counts: { queued: 0, running: 1, awaiting_speakers: 0, awaiting_review: 1, completed: 3, failed: 1, cancelled: 1 },
  total_jobs: 7,
  recent_jobs: [
    { id: 'job_3w5e7r9t', title: 'Clip tiếng Anh 03', status: 'running', duration: 95, current_stage: 'asr', thumbnail_url: null, created_at: '2026-10-08T07:05:00Z' },
    { id: 'job_7k2m9qxa', title: 'Phim mẫu 01', status: 'completed', duration: 312.48, current_stage: null, thumbnail_url: null, created_at: '2026-10-07T06:02:00Z' },
  ],
};

/* ------------------------------------------------------------------ MOS */

export const MOS_SET = 'set_4m8q2x7c';
export const MOS_SESSION_ID = 'mos_5q8w2e3r';

export const MOS_CRITERIA = [
  { key: 'naturalness', label: 'Giọng nghe có tự nhiên không?', min: 1, max: 5 },
  { key: 'similarity', label: 'Giọng có giống giọng gốc của nhân vật không?', min: 1, max: 5 },
  { key: 'sync', label: 'Lời nói có khớp với khẩu hình và thời gian không?', min: 1, max: 5, only_with_video: true },
];

export const MOS_ITEMS = [
  {
    item_id: 'mi_q7w2k9ze',
    audio_url: `/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=${MOS_SESSION_ID}`,
    reference_url: `/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=${MOS_SESSION_ID}&kind=reference`,
    video_url: `/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=${MOS_SESSION_ID}&kind=video`,
    text_vi: 'Sao giờ anh mới tới?',
  },
  {
    item_id: 'mi_3v8n1c6x',
    audio_url: `/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=${MOS_SESSION_ID}`,
    reference_url: `/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=${MOS_SESSION_ID}&kind=reference`,
    video_url: null,
    text_vi: 'Đường kẹt xe quá, xin lỗi nhé.',
  },
];

export function mosSession(rated: string[], raterName: string | null = 'Hội đồng 1') {
  return {
    session_id: MOS_SESSION_ID,
    response_code: '5Q8W-2E3R',
    set_id: MOS_SET,
    rater_name: raterName,
    criteria: MOS_CRITERIA,
    items: MOS_ITEMS,
    total: MOS_ITEMS.length,
    rated_item_ids: rated,
  };
}
