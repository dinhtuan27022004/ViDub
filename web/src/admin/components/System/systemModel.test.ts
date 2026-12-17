import { describe, expect, it } from 'vitest';

import type { Capabilities, HealthResponse, SystemStatus } from '@/api/adminSystem';

import {
  cleanupEmptyText,
  engineRows,
  formatClock,
  gpuState,
  heartbeatAge,
  overallState,
  workerState,
} from './systemModel';

const NOW = Date.parse('2026-10-07T10:58:25Z');

function status(over: { gpu?: Partial<SystemStatus['gpu']>; cpu?: Partial<SystemStatus['cpu_worker']>; free?: number } = {}): SystemStatus {
  return {
    version: '1.0.0',
    profile: 'gpu12',
    gpu: {
      name: 'NVIDIA GeForce RTX 3060',
      memory_total_mb: 12288,
      memory_used_mb: 7840,
      utilization_percent: 87,
      online: true,
      last_heartbeat: '2026-10-07T10:58:20Z',
      current_job_id: 'job_7k2m9qxa',
      current_stage: 'tts',
      current_adapter: 'indextts2_vi',
      ...over.gpu,
    },
    cpu_worker: { online: true, last_heartbeat: '2026-10-07T10:58:18Z', ...over.cpu },
    queue: {
      items: [
        {
          job_id: 'job_7k2m9qxa',
          title: 'phim_mau_01',
          owner_id: 'usr_4k8m2q7x',
          owner_name: 'Minh Anh',
          status: 'running',
          current_stage: 'tts',
          position: 1,
        },
      ],
      tasks_queued: 1,
    },
    models: {
      separate: { adapter: 'demucs', model: 'htdemucs' },
      asr: { adapter: 'faster_whisper', model: 'large-v3' },
      diarize: { adapter: 'pyannote', model: 'pyannote/speaker-diarization-3.1' },
      translate: { adapter: 'qwen25_hf', model: 'Qwen2.5-7B-Instruct' },
      tts: { adapter: 'indextts2_vi', model: 'dinhthuan/index-tts-2-vietnamese' },
      mix: { adapter: 'ffmpeg_mix', model: null },
    },
    storage: { data_dir: '/data', free_gb: over.free ?? 182.4 },
    time: '2026-10-07T10:58:25Z',
  };
}

function health(checks: Partial<HealthResponse['checks']> = {}): HealthResponse {
  const all = { database: 'ok', redis: 'ok', gpu_worker: 'ok', cpu_worker: 'ok', disk: 'ok', ...checks } as const;
  const ok = Object.values(all).every((v) => v === 'ok');
  return { status: ok ? 'ok' : 'degraded', checks: all, gpu_last_heartbeat: null, time: '2026-10-07T10:58:25Z' };
}

describe('heartbeat', () => {
  it('tuổi heartbeat và giờ Việt Nam', () => {
    expect(heartbeatAge('2026-10-07T10:58:20Z', NOW)).toBe(5);
    expect(heartbeatAge(null, NOW)).toBeNull();
    expect(formatClock('2026-10-07T07:31:05Z')).toBe('14:31:05');
  });
  it('trạng thái máy theo online, tuổi heartbeat và việc đang làm', () => {
    expect(workerState(true, '2026-10-07T10:58:20Z', NOW, true)).toBe('busy');
    expect(workerState(true, '2026-10-07T10:58:20Z', NOW, false)).toBe('idle');
    expect(workerState(true, '2026-10-07T10:58:00Z', NOW, true)).toBe('slow');
    expect(workerState(false, '2026-10-07T10:50:00Z', NOW, false)).toBe('down');
    expect(workerState(false, null, NOW, false)).toBe('never');
  });
});

describe('tình trạng chung', () => {
  it('mọi thứ bình thường', () => {
    const o = overallState(status(), health(), NOW);
    expect(o.tone).toBe('ok');
    expect(o.title).toBe('Mọi thứ hoạt động bình thường');
    expect(o.todo).toBe('');
    expect(o.impact.map((i) => i.word)).toEqual(['Bình thường', 'Bình thường', 'Bình thường']);
    expect(o.checks.map((c) => [c.name, c.word, c.note])).toEqual([
      ['Dữ liệu tài khoản và video', 'Hoạt động', 'Đọc và lưu bình thường'],
      ['Hàng chờ', 'Hoạt động', 'Nhận và chia việc bình thường'],
      ['Máy xử lý chính', 'Hoạt động', 'Báo cáo 5 giây trước'],
      ['Máy chạy việc nhẹ', 'Hoạt động', 'Báo cáo 7 giây trước'],
      ['Ổ lưu trữ', 'Hoạt động', 'Còn 182,4 GB trống'],
    ]);
    expect(o.gpuTrouble).toBeNull();
  });

  it('máy xử lý chính mất kết nối là vấn đề nặng nhất', () => {
    const s = status({ gpu: { online: false, last_heartbeat: '2026-10-07T07:31:05Z' }, free: 20 });
    const o = overallState(s, health({ gpu_worker: 'offline', disk: 'low' }), NOW);
    expect(o.tone).toBe('down');
    expect(o.title).toBe('Máy xử lý mất kết nối, video mới đang chờ');
    expect(o.desc).toContain('Từ 14:31:05');
    expect(o.impact[1]).toEqual({ label: 'Nghe thử giọng', word: 'Tạm ngừng', tone: 'down' });
    expect(o.gpuTrouble).toBe('down');
    expect(o.checks.find((c) => c.name === 'Ổ lưu trữ')?.word).toBe('Sắp đầy');
  });

  it('máy xử lý chậm, ổ sắp đầy, kho dữ liệu lỗi', () => {
    expect(overallState(status({ gpu: { last_heartbeat: '2026-10-07T10:58:00Z' } }), health(), NOW).title).toBe(
      'Máy xử lý đang chậm, video mới sẽ chờ lâu hơn',
    );
    expect(overallState(status({ free: 30 }), health({ disk: 'low' }), NOW).title).toBe('Ổ lưu trữ sắp đầy');
    expect(overallState(status(), health({ database: 'error' }), NOW).title).toBe('Hệ thống không đọc được dữ liệu');
    // Chưa có /health: dựa vào free_gb.
    expect(overallState(status({ free: 12 }), null, NOW).title).toBe('Ổ lưu trữ sắp đầy');
  });

  it('máy chạy việc nhẹ chưa từng báo cáo', () => {
    const o = overallState(status({ cpu: { online: false, last_heartbeat: null } }), health({ cpu_worker: 'offline' }), NOW);
    expect(o.title).toBe('Máy chạy việc nhẹ mất kết nối, video mới đang chờ');
    expect(o.desc.startsWith('Hệ thống chưa nhận được báo cáo')).toBe(true);
    expect(gpuState(status(), NOW)).toBe('busy');
  });
});

describe('bộ giọng và công cụ', () => {
  const caps: Capabilities = {
    source_langs: ['auto', 'en', 'zh'],
    tts: { engine: 'indextts2_vi', duration_modes: [1, 2], duration_factor_range: [0.5, 2] },
    adapters: {
      tts: [
        {
          name: 'indextts2_vi',
          default: true,
          clone: true,
          needs_ref_text: false,
          duration_modes: [1, 2],
          duration_factor_range: [0.5, 2],
          languages: ['vi'],
          available: true,
        },
        {
          name: 'mms_tts_vie',
          default: false,
          clone: false,
          needs_ref_text: false,
          duration_modes: [1],
          duration_factor_range: [0.8, 1.25],
          languages: ['vi'],
          available: false,
        },
      ],
      translate: [
        { name: 'nllb200', default: false, languages: ['en', 'zh'], uses_context: false, respects_max_chars: false, available: true },
      ],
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
      max_upload_mb: 2048,
      max_media_duration: 3600,
      max_active_jobs: 5,
      max_active_jobs_per_user: 2,
      voice_sample_seconds: [5, 15],
      preview_max_chars: 300,
    },
  };

  it('đổi capabilities thành tên dễ hiểu và chip khả năng', () => {
    const rows = engineRows(caps, status());
    const main = rows.find((r) => r.key === 'tts:indextts2_vi');
    expect(main).toMatchObject({ name: 'Giữ giọng nhân vật', isDefault: true, isRunning: true, status: 'Sẵn sàng' });
    expect(main?.caps.map((c) => c.label)).toEqual([
      'Giữ chất giọng nhân vật',
      'Khớp khẩu hình được',
      'Tốc độ đọc chỉnh được: 0,5 đến 2 lần',
    ]);
    const mms = rows.find((r) => r.key === 'tts:mms_tts_vie');
    expect(mms).toMatchObject({ name: 'Giọng đọc chuẩn', status: 'Chưa cài', tone: 'off' });
    expect(mms?.caps.filter((c) => c.warn).map((c) => c.label)).toEqual([
      'Một giọng chung, không giữ chất giọng',
      'Chưa khớp khẩu hình',
    ]);
    expect(mms?.caps.at(-1)?.label).toBe('Tốc độ đọc chỉnh được: 0,8 đến 1,25 lần');
    const nllb = rows.find((r) => r.key === 'translate:nllb200');
    expect(nllb?.caps.map((c) => c.label)).toEqual([
      'Dịch từng câu riêng',
      'Không giữ câu vừa thời gian nói',
      'Từ tiếng Anh và tiếng Trung',
    ]);
    expect(rows.filter((r) => r.group === 'other').map((r) => r.name)).toEqual([
      'Tách âm thanh khỏi video',
      'Tách lời thoại khỏi nhạc nền',
      'Chép lời thoại',
      'Nhận ra từng nhân vật',
      'Ghép thành video',
    ]);
  });

  it('không có capabilities thì chỉ có bộ mặc định của từng bước', () => {
    const rows = engineRows(null, status());
    expect(rows.filter((r) => r.group !== 'other').map((r) => [r.name, r.status])).toEqual([
      ['Giữ giọng nhân vật', 'Đang dùng'],
      ['Dịch theo ngữ cảnh cả đoạn', 'Đang dùng'],
    ]);
  });
});

describe('dọn video cũ', () => {
  it('câu khi không còn gì để dọn', () => {
    expect(cleanupEmptyText('30', false, true)).toBe(
      'Video cũ hơn 30 ngày đã được dọn rồi. Nếu vẫn cần thêm chỗ, bạn có thể chọn Dọn sâu ngay bên dưới.',
    );
    expect(cleanupEmptyText('60', true, false)).toBe(
      'Không còn video nào cũ hơn 60 ngày cần dọn sâu. Các video còn lại đều mới hơn 60 ngày hoặc thuộc nhóm luôn giữ.',
    );
  });
});
