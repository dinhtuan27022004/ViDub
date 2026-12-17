import { describe, expect, it } from 'vitest';

import { ApiError, CLIENT_ERROR } from '@/api/client';
import type { TtsAdapterCapability } from '@/api/jobs';
import type { Job, Segment, Speaker, Stage, StageName } from '@/api/types';

import { altVoiceHelp, alternativeVoices, incidentView } from './incident';
import { uploadErrorView } from './uploadErrors';
import {
  checkVideoFile,
  jobTracker,
  secondsUntilDone,
  titleFromFilename,
  trackerSubline,
  uploadSubline,
  uploadTracker,
} from './uploadLogic';

const ORDER: StageName[] = ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'];

function stages(spec: Partial<Record<StageName, Partial<Stage>>>): Stage[] {
  return ORDER.map((name) => ({
    name,
    status: 'pending',
    progress: 0,
    started_at: null,
    finished_at: null,
    elapsed_sec: null,
    message: null,
    error: null,
    ...spec[name],
  }));
}

const DONE = { status: 'done', progress: 1 } as const;

function job(patch: Partial<Job> = {}): Job {
  return {
    id: 'job_7k2m9qxa',
    title: 'phim_mau_01',
    owner_id: 'usr_1',
    status: 'running',
    current_stage: 'asr',
    progress: 0.23,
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
    stages: stages({ extract: DONE, separate: DONE, asr: { status: 'running', progress: 0.42, elapsed_sec: 42 } }),
    billing: { kind: 'dub', status: 'held', credits: 6, run_no: 1, hold_id: 'hld_1' },
    credits_spent: 0,
    error: null,
    thumbnail_url: null,
    created_at: '2026-10-07T10:35:02Z',
    started_at: null,
    finished_at: null,
    updated_at: '2026-10-07T10:39:12Z',
    ...patch,
  };
}

describe('kiểm tra file trên trình duyệt', () => {
  it('nhận MP4, MKV, MOV, WEBM; báo lời dễ hiểu cho đuôi lạ, quá lớn, quá dài', () => {
    expect(checkVideoFile({ name: 'phim_mau_01.MP4', size: 48 * 1024 * 1024 }, 312)).toBeNull();
    expect(checkVideoFile({ name: 'clip.webm', size: 1000 }, null)).toBeNull();
    expect(checkVideoFile({ name: 'trailer.avi', size: 94_791_270 }, null)).toEqual({
      title: 'Chưa đọc được file này',
      text: 'trailer.avi (90,4 MB). Bạn chọn video MP4, MKV, MOV hoặc WEBM nhé.',
    });
    expect(checkVideoFile({ name: 'big.mp4', size: 2049 * 1024 * 1024 }, null)?.title).toBe('Video lớn hơn 2048 MB');
    expect(checkVideoFile({ name: 'long.mkv', size: 1000 }, 1801)).toEqual({
      title: 'Video dài quá 30 phút',
      text: 'long.mkv dài 30:01. Bạn cắt video ngắn hơn 30 phút rồi tải lên lại nhé.',
    });
    expect(checkVideoFile({ name: 'empty.mp4', size: 0 }, null)?.title).toBe('Chưa đọc được file này');
    expect(titleFromFilename('phim_mau_01.mp4')).toBe('phim_mau_01');
    expect(titleFromFilename('.mp4')).toBe('.mp4');
  });
});

describe('tracker từ tải lên tới video lồng tiếng', () => {
  it('đang tải lên: mục đầu chạy, phần trăm tổng là 1/7 của phần đã gửi', () => {
    const view = uploadTracker({ kind: 'uploading', fraction: 0.62 });
    expect(view.items.map((i) => i.label)).toEqual([
      'Tải video lên',
      'Tách lời khỏi nhạc nền',
      'Nhận dạng lời thoại',
      'Nhận ra nhân vật',
      'Đọc hiểu và dịch phụ đề',
      'Lồng giọng tiếng Việt',
      'Ghép thành video',
      'Xem video lồng tiếng',
    ]);
    expect(view.items[0]).toMatchObject({ state: 'running', stateText: '62%' });
    expect(view.title).toBe('Đang tải lên 62%');
    expect(view.percent).toBe(9);
    expect(uploadTracker({ kind: 'checking' }).items[0]?.stateText).toBe('Đang kiểm tra video');
    expect(uploadTracker({ kind: 'cancelled' }).title).toBe('Đã huỷ tải lên');
  });

  it('job đang nhận dạng lời: mục theo khâu, phần trăm theo tiến độ của job, tiêu đề bằng lời', () => {
    const view = jobTracker(job());
    expect(view.items.map((i) => i.state)).toEqual([
      'done',
      'done',
      'running',
      'pending',
      'pending',
      'pending',
      'pending',
      'pending',
    ]);
    expect(view.items[2]?.stateText).toBe('42%');
    expect(view.percent).toBe(23);
    expect(view.title).toBe('Hệ thống đang xử lý: nhận dạng lời thoại');
    expect(view.ready).toBe(false);
  });

  it('lồng tiếng xong: mục cuối Sẵn sàng, 100%', () => {
    const done = jobTracker(
      job({
        status: 'completed',
        progress: 1,
        stages: stages({ extract: DONE, separate: DONE, asr: DONE, diarize: DONE, translate: DONE, tts: DONE, mix: DONE }),
      }),
    );
    expect(done.ready).toBe(true);
    expect(done.items[7]).toMatchObject({ state: 'next', stateText: 'Sẵn sàng' });
    expect(done.items.slice(0, 7).every((i) => i.state === 'done')).toBe(true);
    expect(done.title).toBe('Đã lồng tiếng xong');
    expect(done.percent).toBe(100);
  });

  it('dừng chờ sửa trước khi lồng giọng, và job cũ chờ chọn giọng', () => {
    const paused = jobTracker(job({ status: 'awaiting_review', pause_reason: 'speakers_without_voice' }));
    expect(paused.title).toBe('Cần bạn sửa một chút trước khi lồng giọng');
    expect(paused.badge).toBe('Chờ bạn sửa');
    expect(paused.ready).toBe(false);
    const old = jobTracker(job({ status: 'awaiting_speakers' }));
    expect(old.title).toBe('Video đang chờ bạn lồng tiếng tiếp');
    expect(old.badge).toBe('Chờ bạn');
  });

  it('gặp sự cố và đã huỷ', () => {
    const failed = jobTracker(
      job({ status: 'failed', stages: stages({ extract: DONE, separate: DONE, asr: { status: 'failed', progress: 0.3 } }) }),
    );
    expect(failed.items[2]?.stateText).toBe('Gặp sự cố');
    expect(failed.title).toBe('Xử lý gặp sự cố');
    const cancelled = jobTracker(job({ status: 'cancelled', stages: stages({ extract: DONE }) }));
    expect(cancelled.items[1]?.state).toBe('stopped');
    expect(cancelled.title).toBe('Bạn đã huỷ lồng tiếng');
  });

  it('nhãn tròn trên tiêu đề theo trạng thái', () => {
    expect(uploadTracker({ kind: 'uploading', fraction: 0.2 }).badge).toBe('Đang tải lên');
    expect(uploadTracker({ kind: 'checking' }).badge).toBe('Đang tải lên');
    expect(uploadTracker({ kind: 'failed', fraction: 0.4, title: 'Tải lên dừng ở 40%' }).badge).toBe('Gặp sự cố');
    expect(uploadTracker({ kind: 'cancelled' }).badge).toBe('Đã huỷ');
    expect(jobTracker(job()).badge).toBe('Đang xử lý');
    expect(jobTracker(job({ status: 'queued' })).badge).toBe('Đang xếp hàng');
    expect(jobTracker(job({ status: 'awaiting_review' })).badge).toBe('Chờ bạn sửa');
    expect(jobTracker(job({ status: 'completed' })).badge).toBe('Xong');
    expect(jobTracker(job({ status: 'failed' })).badge).toBe('Gặp sự cố');
    expect(jobTracker(job({ status: 'cancelled' })).badge).toBe('Đã huỷ');
  });

  it('thời gian còn lại tới khi có video lồng tiếng', () => {
    // asr: đã chạy 42 giây được 42% → còn 58 giây; diarize 25, dịch 90, lồng giọng 609, ghép 30 giây.
    expect(secondsUntilDone(job())).toBeCloseTo(812, 0);
    expect(trackerSubline(job())).toBe('Còn khoảng 14 phút, rồi bạn xem được video lồng tiếng');
    expect(trackerSubline(job({ status: 'queued', queue_position: 3 }))).toBe('Đang xếp hàng · Trước bạn còn 2 video');
    expect(trackerSubline(job({ status: 'queued', queue_position: 1 }))).toBe('Đang xếp hàng · Sắp bắt đầu');
    expect(trackerSubline(job({ cancel_requested: true }))).toBe('Hệ thống đang dừng trong vài giây.');
    expect(trackerSubline(job({ status: 'awaiting_speakers' }))).toBeNull();
    expect(uploadSubline(31_562_138, 50_960_793, 3_774_874)).toBe('30,1 MB / 48,6 MB · Còn khoảng 5 giây');
    expect(uploadSubline(10, 100, null)).toBe('10 B / 100 B');
  });
});

describe('lỗi khi gửi video', () => {
  it('đổi mã lỗi thành lời và nút chính', () => {
    const network = uploadErrorView(new ApiError({ status: 0, code: CLIENT_ERROR.NETWORK, message: '' }), 0.62);
    expect(network).toMatchObject({ head: 'Tải lên dừng ở 62%', title: 'Mất kết nối khi đang tải lên', action: 'reupload' });
    const queue = uploadErrorView(new ApiError({ status: 429, code: 'QUEUE_FULL', message: '', details: { scope: 'user', limit: 2 } }), 0);
    expect(queue.title).toBe('Bạn đang có 2 video đang xử lý');
    expect(queue.action).toBe('retry');
    const credit = uploadErrorView(
      new ApiError({ status: 402, code: 'INSUFFICIENT_CREDITS', message: '', details: { required: 6, balance: 2 } }),
      1,
    );
    expect(credit.action).toBe('topup');
    expect(credit.text).toContain('cần 6 credit, bạn đang có 2 credit');
    const probe = uploadErrorView(new ApiError({ status: 422, code: 'MEDIA_PROBE_FAILED', message: '', details: { reason: 'unreadable' } }), 1);
    expect(probe).toMatchObject({ head: 'Video này chưa dùng được', action: 'toJobs', badFile: true });
    for (const view of [network, queue, credit, probe]) expect(JSON.stringify(view)).not.toMatch(/[A-Z]{3,}_[A-Z]/);
  });
});

describe('thẻ sự cố', () => {
  const adapters: TtsAdapterCapability[] = [
    { name: 'indextts2_vi', default: true, clone: true, needs_ref_text: false, duration_modes: [1, 2], duration_factor_range: [0.5, 2], languages: ['vi'], available: true },
    { name: 'f5tts_vi', default: false, clone: true, needs_ref_text: true, duration_modes: [1, 2], duration_factor_range: [0.5, 2], languages: ['vi'], available: true },
    { name: 'indextts25_base', default: false, clone: true, needs_ref_text: false, duration_modes: [1, 2], duration_factor_range: [0.5, 2], languages: ['zh', 'en'], available: true },
    { name: 'mms_tts_vie', default: false, clone: false, needs_ref_text: false, duration_modes: [1], duration_factor_range: [0.8, 1.25], languages: ['vi'], available: true },
  ] as TtsAdapterCapability[];
  const failedJob = job({
    status: 'failed',
    options: { ...job().options, tts: { adapter: 'f5tts_vi', duration_mode: 2, default_voice: 'clone' } },
    stages: stages({ extract: DONE, separate: DONE, asr: DONE, diarize: DONE, translate: DONE, tts: { status: 'failed', progress: 0.13 } }),
    billing: { kind: 'dub', status: 'released', credits: 6, run_no: 1, hold_id: 'h' },
    error: { code: 'TTS_FAILED', message: '', details: { stage: 'tts', adapter_code: 'REF_TEXT_REQUIRED', segment_id: 'seg_00047' } },
  });
  const segment = { id: 'seg_00047', start: 232.4, speaker: 'spk_2' } as Segment;
  const speakers = [{ id: 'spk_2', name: 'Nhân vật 3' }] as Speaker[];

  it('lồng giọng bằng bản nhanh lỗi: tên nhân vật, credit được hoàn, vị trí dừng, nút chính', () => {
    const view = incidentView(failedJob, { defaultAdapter: 'indextts2_vi', ttsAdapters: adapters, segment, speakers });
    expect(view.title).toBe('Chưa lồng được giọng cho Nhân vật 3');
    expect(view.reason).toBe(
      'Đoạn giọng mẫu của nhân vật này chưa rõ lời nên giọng nhanh không dùng được. Bạn không mất credit: 6 credit đã được hoàn lại vào tài khoản.',
    );
    expect(view.where).toEqual({ time: 232.4, speaker: 'Nhân vật 3' });
    expect(view.kept).toBe('Phân tích âm thanh và phụ đề bạn đã duyệt vẫn được giữ, nên lồng lại nhanh hơn.');
    expect(view.primaryLabel).toBe('Lồng lại bằng “Giữ giọng nhân vật”');
    expect(view.primaryBody).toEqual({ from_stage: 'tts', options: { tts: { adapter: 'indextts2_vi' } } });
    expect(view.altVoices).toEqual([
      { value: 'mms_tts_vie', label: 'Giọng đọc chuẩn', disabled: false },
      { value: 'f5tts_vi', label: 'Giữ giọng nhân vật · bản nhanh (vừa gặp sự cố)', disabled: false },
      { value: 'indextts25_vi', label: 'Giọng mới của nhóm (sắp có)', disabled: true },
    ]);
    expect(JSON.stringify({ ...view, primaryBody: null, altVoices: null })).not.toMatch(/f5tts|TTS_FAILED|REF_TEXT/);
  });

  it('không biết câu dừng: vẫn có tiêu đề chung, không có vị trí', () => {
    const view = incidentView(failedJob, { defaultAdapter: 'indextts2_vi', ttsAdapters: adapters, segment: null, speakers: [] });
    expect(view.title).toBe('Chưa lồng được giọng');
    expect(view.where).toBeNull();
  });

  it('bộ giọng khác chỉ gồm giọng tiếng Việt có tên cho người dùng', () => {
    expect(alternativeVoices(adapters, 'indextts2_vi', 'indextts2_vi').map((v) => v.value)).toEqual([
      'f5tts_vi',
      'mms_tts_vie',
      'indextts25_vi',
    ]);
    expect(altVoiceHelp('mms_tts_vie', 'f5tts_vi', 'Nhân vật 3', 6)).toBe(
      'Một giọng chung cho mọi nhân vật, không giữ chất giọng. Giữ tạm 6 credit như lần đầu.',
    );
    expect(altVoiceHelp('f5tts_vi', 'f5tts_vi', 'Nhân vật 3', 6)).toMatch(/^Đoạn giọng mẫu của Nhân vật 3 vẫn chưa rõ lời/);
  });
});
