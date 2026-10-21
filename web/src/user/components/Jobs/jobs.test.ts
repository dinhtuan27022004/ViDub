import { describe, expect, it } from 'vitest';

import type { Job, JobListItem, JobStatusCounts, Stage, StageName } from '@/api/types';

import { cancelMessage, deleteMessage, stageErrorText, transitionMessage } from './jobMessages';
import {
  creditLabel,
  creditNumber,
  deleteBlockedReason,
  firstUnfinishedStage,
  keptStepLabels,
  languageLabel,
  minutesOf,
  progressCaption,
  userStepOf,
} from './jobPresentation';
import { emptyFilteredText, filterCount, jobsListParams, readJobsView, writeJobsView } from './jobsList';
import { planRerun, rerunCreditText } from './rerunPlan';

const COUNTS: JobStatusCounts = {
  queued: 0,
  running: 1,
  awaiting_speakers: 1,
  awaiting_review: 0,
  completed: 4,
  failed: 1,
  cancelled: 2,
};

function item(patch: Partial<JobListItem> = {}): JobListItem {
  return {
    id: 'job_5r8t2w6y',
    title: 'Trailer mới',
    status: 'failed',
    current_stage: null,
    progress: 0.64,
    queue_position: null,
    source_lang: 'en',
    detected_lang: 'en',
    duration: 270,
    has_video: true,
    is_sample: false,
    archived: false,
    outputs_stale: false,
    error_code: 'TTS_FAILED',
    billing: { kind: 'dub', status: 'released', credits: 5, run_no: 1, hold_id: 'hld_1' },
    credits_spent: 0,
    thumbnail_url: null,
    created_at: '2026-10-06T03:05:00Z',
    updated_at: '2026-10-06T03:19:00Z',
    ...patch,
  };
}

const ORDER: StageName[] = ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'];

function stages(statuses: Stage['status'][]): Stage[] {
  return ORDER.map((name, i) => ({
    name,
    status: statuses[i] ?? 'pending',
    progress: statuses[i] === 'done' ? 1 : 0,
    started_at: null,
    finished_at: null,
    elapsed_sec: null,
    message: null,
    error: null,
  }));
}

function job(patch: Partial<Job> = {}): Job {
  return {
    id: 'job_7k2m9qxa',
    title: 'Phim mẫu 01',
    owner_id: 'usr_1',
    status: 'failed',
    current_stage: null,
    progress: 0.64,
    queue_position: null,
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
      tts: { adapter: 'f5tts_vi', duration_mode: 2, default_voice: 'clone' },
      mix: { ducking_db: -12, max_atempo: 1.3, burn_subtitles: false },
    },
    input: { filename: 'phim_mau_01.mp4', size_bytes: 48211967, duration: 312.48 },
    counts: { segments: 142, speakers: 3 },
    address_matrix: { status: 'ready', version: 4, approved_version: 4 },
    stages: stages(['done', 'done', 'done', 'done', 'done', 'failed', 'pending']),
    billing: { kind: 'dub', status: 'released', credits: 6, run_no: 1, hold_id: 'hld_2' },
    credits_spent: 0,
    error: {
      code: 'TTS_FAILED',
      message: 'x',
      details: { stage: 'tts', adapter_code: 'REF_TEXT_REQUIRED', segment_id: 'seg_00047' },
    },
    thumbnail_url: null,
    created_at: '2026-10-07T06:02:14Z',
    started_at: null,
    finished_at: null,
    updated_at: '2026-10-07T06:10:00Z',
    ...patch,
  };
}

describe('jobPresentation', () => {
  it('đổi khâu kỹ thuật thành 4 bước người dùng thấy', () => {
    expect(userStepOf('extract').n).toBe(1);
    expect(userStepOf('diarize').label).toBe('Chép và dịch lời thoại');
    expect(userStepOf('tts').label).toBe('Lồng giọng tiếng Việt');
    expect(userStepOf('mix').n).toBe(4);
    expect(userStepOf(null).n).toBe(1);
    expect(keptStepLabels('tts')).toEqual(['Phân tích âm thanh', 'Chép và dịch lời thoại']);
    expect(keptStepLabels('extract')).toEqual([]);
    expect(firstUnfinishedStage(job())).toBe('tts');
  });

  it('ngôn ngữ: chọn tay, tự nhận biết đã nghe ra, chưa nghe ra', () => {
    expect(languageLabel('zh', null)).toBe('Tiếng Trung');
    expect(languageLabel('auto', 'en')).toBe('Tiếng Anh');
    expect(languageLabel('auto', 'ja')).toBe('Tự nhận biết ngôn ngữ');
    expect(languageLabel('auto', null)).toBe('Tự nhận biết ngôn ngữ');
  });

  it('dòng credit của từng video như prototype', () => {
    expect(creditLabel(item())).toBe('Đã hoàn 5 credit');
    expect(creditLabel(item({ status: 'completed', credits_spent: 18, billing: null }))).toBe('Đã dùng 18 credit');
    expect(creditLabel(item({ status: 'awaiting_review', billing: { kind: 'dub', status: 'held', credits: 3, run_no: 1, hold_id: 'h' } }))).toBe(
      'Đang giữ tạm 3 credit',
    );
    expect(creditLabel(item({ is_sample: true, status: 'completed' }))).toBe('Miễn phí · Ví dụ có sẵn');
    expect(creditLabel(item({ status: 'cancelled', billing: null }))).toBe('Chưa dùng credit');
    expect(creditNumber(item({ is_sample: true }))).toBe(0);
    expect(creditNumber(item({ billing: null, credits_spent: 0 }))).toBe(5);
    expect(minutesOf(312.48)).toBe(6);
    expect(minutesOf(300)).toBe(5);
    expect(minutesOf(null)).toBe(0);
  });

  it('không xoá được video mẫu và video đang xử lý', () => {
    expect(deleteBlockedReason(item({ is_sample: true }))).toBe('Video ví dụ có sẵn nên không xoá được.');
    expect(deleteBlockedReason(item({ status: 'running' }))).toMatch(/huỷ lồng tiếng trước/);
    expect(deleteBlockedReason(item({ status: 'awaiting_review' }))).toBeNull();
  });

  it('câu của vòng tiến độ', () => {
    expect(progressCaption(item({ status: 'running', progress: 0.713, current_stage: 'tts' }))).toBe(
      '71% · Bước 3 trên 4 · Lồng giọng tiếng Việt',
    );
    expect(progressCaption(item({ status: 'queued', progress: 0, queue_position: 3 }))).toBe(
      '0% · Đang xếp hàng, trước bạn còn 2 video',
    );
  });
});

describe('jobsList', () => {
  it('đọc và ghi trạng thái trang trên URL, bỏ giá trị mặc định', () => {
    const view = readJobsView(new URLSearchParams('status=failed&q=phim&sort=title&page=2&view=rows'));
    expect(view).toEqual({ filter: 'failed', q: 'phim', sort: 'title', page: 2, layout: 'rows' });
    expect(writeJobsView(view).toString()).toBe('status=failed&q=phim&sort=title&page=2&view=rows');
    expect(readJobsView(new URLSearchParams('status=bogus&sort=x&page=-1'))).toEqual({
      filter: 'all',
      q: '',
      sort: 'newest',
      page: 1,
      layout: 'cards',
    });
    expect(writeJobsView(readJobsView(new URLSearchParams())).toString()).toBe('');
  });

  it('tham số GET /jobs: Đang xử lý gửi queued,running; Chờ bạn duyệt gửi hai trạng thái chờ', () => {
    const base = readJobsView(new URLSearchParams('status=running'));
    expect(jobsListParams(base, ' phim ')).toEqual({
      page: 1,
      page_size: 8,
      status: ['queued', 'running'],
      q: 'phim',
      sort: 'newest',
    });
    const awaiting = readJobsView(new URLSearchParams('status=awaiting'));
    expect(jobsListParams(awaiting, '').status).toEqual(['awaiting_speakers', 'awaiting_review']);
    expect(jobsListParams(readJobsView(new URLSearchParams()), '').status).toBeUndefined();
  });

  it('số video của từng mục lọc', () => {
    expect(filterCount(COUNTS, 'all')).toBe(9);
    expect(filterCount(COUNTS, 'awaiting')).toBe(1);
    expect(filterCount(COUNTS, 'cancelled')).toBe(2);
    expect(filterCount(null, 'all')).toBe(0);
  });

  it('khung trống khi lọc hoặc tìm không ra', () => {
    const search = emptyFilteredText({ filter: 'failed', q: 'abc', sort: 'newest', page: 1, layout: 'cards' });
    expect(search.title).toBe('Không tìm thấy video nào');
    expect(search.text).toContain('“abc” trong mục Gặp sự cố');
    expect(search.button).toBe('Xoá tìm kiếm');
    const filter = emptyFilteredText({ filter: 'completed', q: '', sort: 'newest', page: 1, layout: 'cards' });
    expect(filter.title).toBe('Chưa có video nào ở mục “Đã xong”');
    expect(filter.text).toBe('Video lồng tiếng xong sẽ hiện ở đây.');
  });
});

describe('jobMessages', () => {
  it('lỗi khâu thành lời, không lộ mã', () => {
    expect(stageErrorText('TTS_FAILED').title).toBe('Chưa lồng được giọng');
    expect(stageErrorText(null).title).toBe('Hệ thống gặp sự cố khi xử lý video');
    expect(stageErrorText({ code: 'LANGUAGE_NOT_SUPPORTED', message: '', details: { detected_lang: 'ja' } }).title).toBe(
      'Video nói tiếng Nhật, hiện hệ thống mới nhận tiếng Anh và tiếng Trung',
    );
  });

  it('báo khi video đổi trạng thái, kèm credit được hoàn', () => {
    const failed = transitionMessage(item({ status: 'running' }), item());
    expect(failed?.tone).toBe('danger');
    expect(failed?.text).toBe('Chưa lồng được giọng. Bạn không mất credit: 5 credit đã được hoàn lại vào tài khoản.');
    expect(failed?.text).not.toContain('TTS_FAILED');
    const done = transitionMessage(
      item({ status: 'running' }),
      item({ status: 'completed', billing: { kind: 'dub', status: 'charged', credits: 5, run_no: 1, hold_id: 'h' } }),
    );
    expect(done?.title).toBe('“Trailer mới” đã lồng tiếng xong');
    expect(done?.link?.to).toBe('/jobs/job_5r8t2w6y/result');
    expect(transitionMessage(item({ status: 'running' }), item({ status: 'awaiting_speakers' }))?.link?.to).toBe(
      '/jobs/job_5r8t2w6y/speakers',
    );
    expect(transitionMessage(item(), item())).toBeNull();
    expect(transitionMessage(item(), item({ status: 'queued' }))).toBeNull();
  });

  it('kết quả huỷ và xoá', () => {
    const held = item({ status: 'awaiting_review', billing: { kind: 'dub', status: 'held', credits: 3, run_no: 1, hold_id: 'h' } });
    expect(cancelMessage(held, 200, 3).text).toBe(
      'Đã hoàn 3 credit vào tài khoản. Phụ đề và những câu bạn đã sửa vẫn được giữ để lồng lại sau.',
    );
    const running = item({ status: 'running', billing: { kind: 'dub', status: 'held', credits: 2, run_no: 1, hold_id: 'h' } });
    expect(cancelMessage(running, 202, null)).toMatchObject({
      tone: 'info',
      text: 'Hệ thống dừng trong vài giây rồi hoàn 2 credit cho bạn.',
    });
    expect(deleteMessage(held).text).toBe('Đã hoàn 3 credit đang giữ tạm vào tài khoản của bạn.');
    expect(deleteMessage(item()).text).toBe('Video, phụ đề và các bản lồng tiếng của video này đã được xoá.');
  });
});

describe('rerunPlan', () => {
  it('lồng giọng gặp sự cố với bản nhanh: lồng lại từ tts bằng "Giữ giọng nhân vật"', () => {
    const plan = planRerun(job(), 'indextts2_vi');
    expect(plan.body).toEqual({ from_stage: 'tts', options: { tts: { adapter: 'indextts2_vi' } } });
    expect(plan.confirmLabel).toBe('Lồng lại bằng “Giữ giọng nhân vật”');
    expect(plan.voiceRetry).toBe(true);
    expect(plan.description).toBe('Hệ thống làm tiếp từ bước “Lồng giọng tiếng Việt”.');
    expect(plan.kept).toBe('Phần đã xong được giữ lại nên lần này nhanh hơn: Phân tích âm thanh, Chép và dịch lời thoại.');
    expect(plan.note?.text).toContain('đoạn giọng mẫu của một nhân vật chưa rõ lời');
    expect(JSON.stringify(plan)).not.toContain('f5tts_vi');
  });

  it('ngôn ngữ chưa hỗ trợ: phải chọn ngôn ngữ', () => {
    const plan = planRerun(
      job({
        stages: stages(['done', 'done', 'failed']),
        error: { code: 'LANGUAGE_NOT_SUPPORTED', message: '', details: { detected_lang: 'ja' } },
      }),
      'indextts2_vi',
    );
    expect(plan.needLang).toBe(true);
    expect(plan.body).toEqual({ from_stage: null });
    expect(plan.note?.text).toMatch(/^Video nói tiếng Nhật/);
  });

  it('video huỷ chưa làm bước nào: làm lại từ đầu', () => {
    const plan = planRerun(job({ status: 'cancelled', error: null, stages: stages([]) }), 'indextts2_vi');
    expect(plan.description).toBe('Hệ thống làm lại video này từ đầu, bắt đầu từ bước “Phân tích âm thanh”.');
    expect(plan.kept).toBeNull();
  });

  it('câu chi phí theo báo giá', () => {
    const base = {
      kind: 'dub' as const,
      duration: 270,
      minutes: 5,
      credits_per_minute: 1,
      credits: 5,
      free: false,
      balance: 12,
      enough: true,
      shortfall: 0,
      balance_after: 7,
      suggested_pack_id: null,
    };
    expect(rerunCreditText(base)).toBe(
      'Dùng 5 credit (4:30 làm tròn lên thành 5 phút). Credit được giữ tạm, chỉ bị trừ khi video lồng xong. Số dư sau khi lồng: 7 credit.',
    );
    expect(rerunCreditText({ ...base, kind: 'rerender', free: true, credits: 0 })).toBe('Lần này miễn phí.');
    expect(rerunCreditText({ ...base, kind: 'reuse_hold', credits: 0 })).toBe(
      'Miễn phí, credit đang giữ tạm vẫn dành cho video này.',
    );
  });
});
