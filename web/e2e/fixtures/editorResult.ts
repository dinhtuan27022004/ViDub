/**
 * Dữ liệu giả lập cho e2e của Duyệt phụ đề và Xem và tải về (e2e/editor*.spec.ts, e2e/result*.spec.ts), theo ví dụ
 * của Hợp đồng API (job_7k2m9qxa, Phim mẫu 01) nhưng mốc thời gian dời về đầu một video mẫu 12 giây do ffmpeg tạo.
 */
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import type { Page } from '@playwright/test';

import { BALANCE, ME, type MockResponse, type MockRoutes } from '../mockApi';

export const JOB_ID = 'job_7k2m9qxa';
export const API = `/api/v1/jobs/${JOB_ID}`;

const STAGES = ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'] as const;

type JobStatus = 'awaiting_review' | 'completed' | 'queued' | 'running' | 'failed' | 'awaiting_speakers';

export function makeJob(status: JobStatus, over: Record<string, unknown> = {}) {
  const doneUpTo = status === 'completed' ? 7 : status === 'awaiting_speakers' ? 4 : 5;
  return {
    id: JOB_ID,
    title: 'Phim mẫu 01',
    owner_id: ME.id,
    status,
    current_stage: null,
    progress: status === 'completed' ? 1 : 0.7,
    queue_position: null,
    cancel_requested: false,
    detected_lang: 'zh',
    detected_lang_prob: 0.98,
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
    input: { filename: 'phim_mau_01.mp4', size_bytes: 48211967, duration: 12 },
    counts: { segments: 4, speakers: 2 },
    address_matrix: { status: 'ready', version: 2, approved_version: 2 },
    stages: STAGES.map((name, i) => ({
      name,
      status: i < doneUpTo ? 'done' : 'pending',
      progress: i < doneUpTo ? 1 : 0,
      started_at: null,
      finished_at: null,
      elapsed_sec: null,
      message: null,
      error: null,
    })),
    billing:
      status === 'completed'
        ? { kind: 'dub', status: 'charged', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' }
        : { kind: 'dub', status: 'held', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' },
    credits_spent: status === 'completed' ? 6 : 0,
    error: null,
    thumbnail_url: null,
    created_at: '2026-10-07T10:35:02Z',
    started_at: '2026-10-07T10:35:04Z',
    finished_at: null,
    updated_at: '2026-10-07T11:04:40Z',
    ...over,
  };
}

const NO_FLAGS = { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false };

/** Câu thoại theo schema Segment của hợp đồng. */
export interface SegmentFixture {
  id: string;
  idx: number;
  start: number;
  end: number;
  duration: number;
  speaker: string | null;
  addressee: string | null;
  text: string;
  words: unknown[];
  vi: string | null;
  vi_max_chars: number;
  vi_max_syllables: number;
  vi_min_syllables: number;
  asr_confidence: number | null;
  flags: typeof NO_FLAGS;
  vi_edited: boolean;
  timing_edited: boolean;
  translation: { stale: boolean };
  version: number;
  tts: Record<string, unknown> | null;
  /** Câu không lời giữ tiếng gốc (ADR 0997). */
  keep_original?: boolean;
  keep_original_by?: 'rule' | 'llm' | 'user' | null;
}

export function makeSegment(idx: number, over: Partial<SegmentFixture> = {}): SegmentFixture {
  const start = over.start ?? idx * 2;
  const end = over.end ?? start + 1.8;
  return {
    id: `seg_${String(idx).padStart(5, '0')}`,
    idx,
    start,
    end,
    duration: Math.round((end - start) * 100) / 100,
    speaker: idx % 2 === 1 ? 'spk_0' : 'spk_1',
    addressee: idx % 2 === 1 ? 'spk_1' : 'spk_0',
    text: '你怎么现在才来？',
    words: [],
    vi: 'Sao giờ anh mới tới?',
    vi_max_chars: 46,
    // ngân sách âm tiết (ADR 0993): "Sao giờ anh mới tới?" 5 âm tiết là Hơi ngắn so với 6–10
    vi_max_syllables: 10,
    vi_min_syllables: 6,
    asr_confidence: 0.9,
    flags: NO_FLAGS,
    vi_edited: false,
    timing_edited: false,
    translation: { stale: false },
    version: 2,
    tts: null,
    keep_original: false,
    keep_original_by: null,
    ...over,
  };
}

/** Bốn câu: câu 1 bình thường, câu 2 chưa có lời, câu 3 quá dài, câu 4 lệch xưng hô. */
export function reviewSegments(): SegmentFixture[] {
  return [
    makeSegment(1, { start: 1, end: 3.6, text: '你怎么现在才来？', vi: 'Sao giờ anh mới tới?' }),
    makeSegment(2, { start: 4, end: 6.5, text: '路上堵车了，对不起。', vi: null }),
    makeSegment(3, {
      start: 7,
      end: 9.4,
      text: '这件事我们明天再说，今天大家都累了。',
      vi: 'Chuyện này mai bàn tiếp đi, hôm nay ai cũng mệt rồi.', // 12 âm tiết
      vi_max_chars: 40,
      vi_max_syllables: 9,
      vi_min_syllables: 6,
      flags: { ...NO_FLAGS, too_long: true },
    }),
    makeSegment(4, {
      start: 9.8,
      end: 11.5,
      text: '那我先走了。',
      vi: 'Vậy cháu về trước nhé.',
      flags: { ...NO_FLAGS, address_mismatch: true },
    }),
  ];
}

export function segmentList(items: readonly unknown[]) {
  return { items, page: 1, page_size: 1000, total: items.length };
}

export const SPEAKERS = {
  items: [
    {
      id: 'spk_0',
      label: 'Nhân vật 1',
      name: 'Lão Trương',
      relation: null,
      segment_count: 2,
      total_speech: 4.3,
      voice_mode: 'clone',
      voice_id: null,
      ref: null,
    },
    {
      id: 'spk_1',
      label: 'Nhân vật 2',
      name: 'Nhân vật 2',
      relation: null,
      segment_count: 2,
      total_speech: 4.2,
      voice_mode: 'clone',
      voice_id: null,
      ref: null,
    },
  ],
};

/**
 * Danh sách file kết quả. `previews`: có thêm bản xem trước 480p (source_preview của video gốc, preview của video đã
 * lồng khi có video) như job tạo sau khi pipeline ghi bản xem trước.
 */
export function outputsList(withVideo: boolean, outputsStale = false, previews = false) {
  const items: unknown[] = [
    {
      kind: 'background',
      run_no: null,
      tts_adapter: null,
      filename: 'phim_mau_01_bgm.wav',
      content_type: 'audio/wav',
      size: 55121516,
      url: `${API}/outputs/background`,
      created_at: '2026-10-07T10:37:40Z',
    },
    {
      kind: 'source',
      run_no: null,
      tts_adapter: null,
      filename: 'phim_mau_01.mp4',
      content_type: 'video/mp4',
      size: 48211967,
      url: `${API}/outputs/source`,
      created_at: '2026-10-07T10:35:02Z',
    },
  ];
  if (previews) {
    items.push({
      kind: 'source_preview',
      run_no: null,
      tts_adapter: null,
      filename: 'phim_mau_01_480p.mp4',
      content_type: 'video/mp4',
      size: 8657385,
      url: `${API}/outputs/source_preview`,
      created_at: '2026-10-07T10:35:20Z',
    });
  }
  if (withVideo) {
    items.unshift({
      kind: 'video',
      run_no: 1,
      tts_adapter: 'indextts2_vi',
      filename: 'phim_mau_01_vi.mp4',
      content_type: 'video/mp4',
      size: 50331221,
      url: `${API}/outputs/video?run_no=1`,
      created_at: '2026-10-07T11:06:49Z',
    });
    if (previews) {
      items.splice(1, 0, {
        kind: 'preview',
        run_no: 1,
        tts_adapter: 'indextts2_vi',
        filename: 'phim_mau_01_vi_480p.mp4',
        content_type: 'video/mp4',
        size: 8822731,
        url: `${API}/outputs/preview?run_no=1`,
        created_at: '2026-10-07T11:06:55Z',
      });
    }
  }
  return { job_id: JOB_ID, run_no: 1, outputs_stale: outputsStale, items };
}

/** Ảnh chụp job.status; outputs_stale theo job để sự kiện không xoá cờ của GET job (nút Tạo lại video cần cờ này). */
export function sse(status: JobStatus, outputsStale = false): MockResponse {
  const snapshot = {
    job_id: JOB_ID,
    status,
    previous: null,
    progress: 0.7,
    current_stage: null,
    queue_position: null,
    cancel_requested: false,
    run_no: 1,
    outputs_stale: outputsStale,
    error: null,
    at: '2026-10-07T11:04:40Z',
  };
  return {
    headers: { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' },
    raw: `retry: 60000\n\nevent: job.status\ndata: ${JSON.stringify(snapshot)}\n\n`,
  };
}

/** Các route chung của trang một video (phiên, số dư, job, SSE, nhân vật). `job` là hàm khi job đổi giữa test. */
export function baseRoutes(job: ReturnType<typeof makeJob> | (() => ReturnType<typeof makeJob>)): MockRoutes {
  const current = typeof job === 'function' ? job : () => job;
  return {
    'GET /api/v1/auth/me': { body: ME },
    'GET /api/v1/credits/balance': { body: BALANCE },
    [`GET ${API}`]: () => ({ body: current() }),
    // Ảnh chụp job.status lúc kết nối theo đúng job hiện tại.
    [`GET ${API}/events`]: () => sse(current().status, current().outputs_stale),
    [`GET ${API}/speakers`]: { body: SPEAKERS },
    // Nút xưng hô ở đầu thẻ câu đọc ma trận (docs/adr/1033).
    [`GET ${API}/address-matrix`]: { body: ADDRESS_MATRIX },
  };
}

/** Ma trận xưng hô version 2 đã duyệt của job mẫu: Lão Trương gọi Nhân vật 2 là "anh", Nhân vật 2 gọi lại "ông". */
export const ADDRESS_MATRIX = {
  job_id: JOB_ID,
  version: 2,
  status: 'ready',
  approved_version: 2,
  speakers: [
    { id: 'spk_0', name: 'Lão Trương', relation: { age_group: 'older', gender: 'male', role: null } },
    { id: 'spk_1', name: 'Nhân vật 2', relation: { age_group: 'younger', gender: 'male', role: null } },
  ],
  self_terms: { spk_0: 'tôi', spk_1: 'tôi' },
  suggested_self_terms: { spk_0: 'tôi', spk_1: 'tôi' },
  cells: [
    { from: 'spk_0', to: 'spk_1', term: 'anh', suggested_term: 'anh', edited: false, line_count: 2 },
    { from: 'spk_0', to: 'all', term: null, suggested_term: null, edited: false, line_count: 0 },
    { from: 'spk_1', to: 'spk_0', term: 'ông', suggested_term: 'ông', edited: false, line_count: 2 },
    { from: 'spk_1', to: 'all', term: 'mọi người', suggested_term: 'mọi người', edited: false, line_count: 0 },
  ],
};

export function task(id: string, action: string, status: 'queued' | 'done' | 'failed', result: unknown = null) {
  return {
    task_id: id,
    action,
    status,
    job_id: JOB_ID,
    segment_id: null,
    result,
    error: null,
    eta_hint: null,
    created_at: '2026-10-07T11:05:00Z',
    finished_at: status === 'queued' ? null : '2026-10-07T11:05:10Z',
  };
}

/**
 * Video mẫu 12 giây (hình thử + tiếng sine) tạo bằng ffmpeg trong thư mục tạm; null nếu máy không có ffmpeg.
 */
export function sampleVideo(): string | null {
  const dir = path.join(os.tmpdir(), 'vidub-e2e');
  const file = path.join(dir, 'sample-12s.mp4');
  if (existsSync(file)) return file;
  try {
    mkdirSync(dir, { recursive: true });
    execFileSync(
      'ffmpeg',
      [
        '-y',
        '-loglevel',
        'error',
        '-f',
        'lavfi',
        '-i',
        'testsrc=size=320x180:rate=15:duration=12',
        '-f',
        'lavfi',
        '-i',
        'sine=frequency=440:duration=12',
        '-c:v',
        'libx264',
        '-pix_fmt',
        'yuv420p',
        '-c:a',
        'aac',
        '-movflags',
        '+faststart',
        '-shortest',
        file,
      ],
      { stdio: 'ignore' },
    );
    return existsSync(file) ? file : null;
  } catch {
    return null;
  }
}

/**
 * Phục vụ video mẫu cho outputs/source, outputs/video và bản xem trước (source_preview, preview) (đăng ký sau mockApi
 * nên được ưu tiên); audio của câu và âm thanh nền trả 204 để trình phát không báo lỗi mạng.
 */
export async function serveMedia(page: Page, video: string | null): Promise<string[]> {
  const requested: string[] = [];
  await page.route(
    (url) => /\/outputs\/(source|video|preview|source_preview)$/.test(url.pathname),
    async (route) => {
      requested.push(new URL(route.request().url()).pathname);
      if (!video) {
        await route.fulfill({ status: 404, body: '' });
        return;
      }
      // Trả theo Range như máy chủ thật (206), nếu không trình duyệt coi video là không tua được.
      const data = readFileSync(video);
      const range = /bytes=(\d+)-(\d*)/.exec(route.request().headers().range ?? '');
      if (!range) {
        await route.fulfill({
          status: 200,
          body: data,
          headers: { 'Content-Type': 'video/mp4', 'Accept-Ranges': 'bytes', 'Content-Length': String(data.length) },
        });
        return;
      }
      const start = Number(range[1]);
      const end = range[2] ? Math.min(Number(range[2]), data.length - 1) : data.length - 1;
      await route.fulfill({
        status: 206,
        body: data.subarray(start, end + 1),
        headers: {
          'Content-Type': 'video/mp4',
          'Accept-Ranges': 'bytes',
          'Content-Range': `bytes ${start}-${end}/${data.length}`,
          'Content-Length': String(end - start + 1),
        },
      });
    },
  );
  await page.route(
    (url) => /\/segments\/seg_\d+\/audio$/.test(url.pathname) || url.pathname.endsWith('/outputs/background'),
    async (route) => {
      requested.push(new URL(route.request().url()).pathname);
      await route.fulfill({ status: 204, body: '' });
    },
  );
  return requested;
}
