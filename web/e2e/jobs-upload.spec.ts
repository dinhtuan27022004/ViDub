import { expect, test } from '@playwright/test';

import {
  CAPABILITIES,
  SAMPLE_WEBM,
  estimate,
  jobDetail,
  shellRoutes,
  sse,
  statusEvent,
} from './fixtures/jobs';
import { outputsList, reviewSegments, segmentList } from './fixtures/editorResult';
import { settle } from './fixtures/ui';
import { errorBody, mockApi } from './mockApi';

const NEW_ID = 'job_7k2m9qxa';

const DONE = { status: 'done' } as const;

function queuedJob() {
  return jobDetail(NEW_ID, 'queued', {}, { title: 'sample-3s', queue_position: 2 });
}

test('chọn file sai đuôi: báo ngay trên form, không gửi request nào', async ({ page }) => {
  const api = await mockApi(page, { ...shellRoutes(), 'GET /api/v1/system/capabilities': { body: CAPABILITIES } });
  await page.goto('/jobs/new');
  await expect(page.getByRole('heading', { level: 2, name: 'Chọn video và cách lồng tiếng' })).toBeVisible();
  await expect(page.getByText('MP4, MKV, MOV hoặc WEBM · tối đa 10 phút và 500 MB')).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Vị trí' }).getByText('Lồng tiếng video mới')).toBeVisible();
  await expect(page.getByRole('list', { name: 'Các bước của video' })).toHaveCount(0);

  await page.locator('input[type=file]').setInputFiles({
    name: 'trailer.avi',
    mimeType: 'video/x-msvideo',
    buffer: Buffer.alloc(2048),
  });
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('Chưa đọc được file này');
  await expect(alert).toContainText('trailer.avi (2 KB). Bạn chọn video MP4, MKV, MOV hoặc WEBM nhé.');
  await expect(alert.getByRole('button', { name: 'Chọn file khác' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Bắt đầu lồng tiếng' })).toHaveCount(0);
  expect(api.calls.filter((c) => c.startsWith('POST'))).toEqual([]);
  expect(api.unexpected).toEqual([]);
});

test('thiếu credit: báo bằng lời kèm Nạp thêm credit, nút Bắt đầu bị khoá', async ({ page }) => {
  await mockApi(page, {
    ...shellRoutes({ balance: 0 }),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'GET /api/v1/credits/estimate': { body: estimate(1, 0, 3.008) },
  });
  await page.goto('/jobs/new');
  await page.locator('input[type=file]').setInputFiles(SAMPLE_WEBM);
  await expect(page.getByText('sample-3s.webm')).toBeVisible();
  await expect(page.getByText('26,9 KB · dài 0:03')).toBeVisible();
  await expect(page.getByText('Bạn chưa đủ credit')).toBeVisible();
  await expect(page.getByText('Video dài 0:03 cần 1 credit, bạn đang có 0 credit. Nạp thêm để bắt đầu lồng tiếng.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Nạp thêm credit' })).toHaveAttribute('href', '/credits');
  await expect(page.getByRole('button', { name: 'Bắt đầu lồng tiếng' })).toBeDisabled();
});

test('tải lên thành công: gửi multipart kèm ngôn ngữ và expected_credits, cùng trang đổi URL sang tiến độ', async ({
  page,
}) => {
  let posted: { body: string; contentType: string } | null = null;
  const api = await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'GET /api/v1/credits/estimate': (request) => {
      expect(new URL(request.url()).searchParams.get('duration')).toMatch(/^3\.0/);
      return { body: estimate(1, 12, 3.008) };
    },
    'POST /api/v1/jobs': (request) => {
      posted = { body: request.postDataBuffer()?.toString('latin1') ?? '', contentType: request.headers()['content-type'] ?? '' };
      return { status: 201, body: queuedJob(), headers: { Location: `/api/v1/jobs/${NEW_ID}` } };
    },
    [`GET /api/v1/jobs/${NEW_ID}`]: { body: queuedJob() },
    [`GET /api/v1/jobs/${NEW_ID}/events`]: sse([{ event: 'job.status', data: statusEvent(queuedJob(), null) }]),
  });
  await page.goto('/jobs/new');
  await page.locator('input[type=file]').setInputFiles(SAMPLE_WEBM);
  await page.getByRole('textbox', { name: 'Ngôn ngữ trong video' }).click();
  await page.getByRole('option', { name: 'Tiếng Anh' }).click();
  await expect(page.getByRole('textbox', { name: 'Ngôn ngữ lồng tiếng' })).toHaveValue('Tiếng Việt');
  await page.getByRole('button', { name: 'Bắt đầu lồng tiếng' }).click();

  await expect(page).toHaveURL(`/jobs/${NEW_ID}`);
  await expect(page.getByText('Đã tải lên xong')).toBeVisible();
  await expect(page.getByText('Hệ thống đã nhận video, giữ tạm 6 credit và xếp hàng xử lý.')).toBeVisible();
  await expect(page.getByRole('heading', { level: 2, name: 'Đang chờ xử lý' })).toBeVisible();
  await expect(page.getByText('Đang xếp hàng · Trước bạn còn 1 video')).toBeVisible();
  const steps = page.getByRole('list', { name: 'Các bước hệ thống xử lý' }).getByRole('listitem');
  await expect(steps).toHaveText([
    /Tải video lên\s*Xong/,
    /Tách lời khỏi nhạc nền\s*Chưa bắt đầu/,
    /Nhận dạng lời thoại\s*Chưa bắt đầu/,
    /Nhận ra nhân vật\s*Chưa bắt đầu/,
    /Đọc hiểu và dịch phụ đề\s*Chưa bắt đầu/,
    /Lồng giọng tiếng Việt\s*Chưa bắt đầu/,
    /Ghép thành video\s*Chưa bắt đầu/,
    /Xem video lồng tiếng\s*Chưa bắt đầu/,
  ]);
  await expect(page.getByRole('button', { name: 'Huỷ lồng tiếng' })).toBeVisible();

  expect(posted).not.toBeNull();
  const sent = posted as unknown as { body: string; contentType: string };
  expect(sent.contentType).toMatch(/^multipart\/form-data; boundary=/);
  expect(sent.body).toContain('name="file"; filename="sample-3s.webm"');
  expect(sent.body).toContain('name="expected_credits"\r\n\r\n1\r\n');
  expect(sent.body).toContain('name="options"\r\n\r\n{"source_lang":"en"}\r\n');
  expect(api.unexpected).toEqual([]);
});

test('hệ thống đang bận (429): báo bằng lời, nút Thử lại gửi lại', async ({ page }) => {
  let attempts = 0;
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'GET /api/v1/credits/estimate': { body: estimate(1, 12, 3.008) },
    'POST /api/v1/jobs': () => {
      attempts += 1;
      return { status: 429, body: errorBody('QUEUE_FULL', 'Hàng đợi đầy', { scope: 'user', limit: 2 }) };
    },
  });
  await page.goto('/jobs/new');
  await page.locator('input[type=file]').setInputFiles(SAMPLE_WEBM);
  await page.getByRole('button', { name: 'Bắt đầu lồng tiếng' }).click();
  await expect(page.getByText('Bạn đang có 2 video đang xử lý')).toBeVisible();
  await expect(page.getByRole('heading', { level: 2, name: 'Chưa gửi được video' })).toBeVisible();
  await expect(page.getByText('QUEUE_FULL')).toHaveCount(0);
  await expect(page.getByRole('navigation', { name: 'Vị trí' }).getByText('sample-3s')).toBeVisible();
  await page.getByRole('button', { name: 'Thử lại' }).click();
  await expect.poll(() => attempts).toBe(2);
});

test('video không đọc được (422): báo bằng lời, có Về Dự án của tôi', async ({ page }) => {
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'GET /api/v1/credits/estimate': { body: estimate(1, 12, 3.008) },
    'POST /api/v1/jobs': { status: 422, body: errorBody('MEDIA_PROBE_FAILED', 'x', { reason: 'no_audio_stream' }) },
  });
  await page.goto('/jobs/new');
  await page.locator('input[type=file]').setInputFiles(SAMPLE_WEBM);
  await page.getByRole('button', { name: 'Bắt đầu lồng tiếng' }).click();
  await expect(page.getByText('Hệ thống không đọc được video này')).toBeVisible();
  await expect(page.getByText('Video không có tiếng nên chưa lồng tiếng được. Bạn chưa mất credit nào.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Về Dự án của tôi' }).last()).toHaveAttribute('href', '/jobs');
  await page.getByRole('button', { name: 'Chọn video khác' }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'Chọn video và cách lồng tiếng' })).toBeVisible();
});

test('tiến độ theo SSE: chạy một mạch tới ghép video, lồng xong thì sau 1,5 giây tự mở trang video', async ({ page }) => {
  // Lồng tiếng trước, sửa sau (docs/adr/1010): job không dừng chờ chọn giọng hay duyệt phụ đề.
  const phases = [
    jobDetail(
      NEW_ID,
      'running',
      { extract: DONE, separate: DONE, asr: { status: 'running', progress: 0.42, elapsed_sec: 42 } },
      { current_stage: 'asr', progress: 0.23 },
    ),
    jobDetail(
      NEW_ID,
      'running',
      {
        extract: DONE,
        separate: DONE,
        asr: DONE,
        diarize: DONE,
        translate: DONE,
        tts: DONE,
        mix: { status: 'running', progress: 0.5 },
      },
      { current_stage: 'mix', progress: 0.95 },
    ),
    jobDetail(
      NEW_ID,
      'completed',
      { extract: DONE, separate: DONE, asr: DONE, diarize: DONE, translate: DONE, tts: DONE, mix: DONE },
      { progress: 1, billing: { kind: 'dub', status: 'charged', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' } },
    ),
  ];
  let phase = 0;
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    [`GET /api/v1/jobs/${NEW_ID}`]: () => ({ body: phases[phase] }),
    // Trình duyệt nối lại sau 300 ms, mỗi lần nhận ảnh chụp của chặng hiện tại.
    [`GET /api/v1/jobs/${NEW_ID}/events`]: () =>
      sse([{ event: 'job.status', data: statusEvent(phases[phase]!, null) }], 300),
    // Trang video mở sau khi lồng xong.
    [`GET /api/v1/jobs/${NEW_ID}/outputs`]: { body: outputsList(true) },
    [`GET /api/v1/jobs/${NEW_ID}/segments`]: { body: segmentList(reviewSegments()) },
  });
  await page.goto(`/jobs/${NEW_ID}`);
  await expect(page.getByRole('heading', { level: 2, name: 'Hệ thống đang xử lý: nhận dạng lời thoại' })).toBeVisible();
  await expect(page.getByText('23%')).toBeVisible();
  await expect(page.getByText('Còn khoảng 14 phút, rồi bạn xem được video lồng tiếng')).toBeVisible();
  const steps = page.getByRole('list', { name: 'Các bước hệ thống xử lý' }).getByRole('listitem');
  await expect(steps).toHaveText([
    /Tải video lên\s*Xong/,
    /Tách lời khỏi nhạc nền\s*Xong/,
    /Nhận dạng lời thoại\s*42%/,
    /Nhận ra nhân vật\s*Chưa bắt đầu/,
    /Đọc hiểu và dịch phụ đề\s*Chưa bắt đầu/,
    /Lồng giọng tiếng Việt\s*Chưa bắt đầu/,
    /Ghép thành video\s*Chưa bắt đầu/,
    /Xem video lồng tiếng\s*Chưa bắt đầu/,
  ]);
  await expect(page.locator('li[aria-current="step"]')).toHaveText(/Nhận dạng lời thoại\s*42%/);

  // Qua nhận ra nhân vật, dịch và lồng giọng mà không dừng: đang ghép video.
  phase = 1;
  await expect(page.getByRole('heading', { level: 2, name: 'Hệ thống đang xử lý: ghép thành video' })).toBeVisible();
  await expect(page.getByText('95%')).toBeVisible();
  await expect(page.getByText('Còn chưa tới 1 phút, rồi bạn xem được video lồng tiếng')).toBeVisible();
  await expect(steps.nth(3)).toHaveText(/Nhận ra nhân vật\s*Xong/);
  await expect(steps.nth(5)).toHaveText(/Lồng giọng tiếng Việt\s*Xong/);
  await expect(page.locator('li[aria-current="step"]')).toHaveText(/Ghép thành video\s*50%/);

  phase = 2;
  await expect(page.getByRole('heading', { level: 2, name: 'Đã lồng tiếng xong' })).toBeVisible();
  await expect(page.getByText('Đang mở video lồng tiếng…')).toBeVisible();
  await expect(page.getByText('100%')).toBeVisible();
  await expect(page.locator('li[aria-current="step"]')).toHaveText(/Xem video lồng tiếng\s*Sẵn sàng/);
  await expect(page.getByRole('link', { name: 'Xem video' })).toHaveAttribute('href', `/jobs/${NEW_ID}/result`);
  await expect(page).toHaveURL(`/jobs/${NEW_ID}/result`, { timeout: 5000 });
  await expect(page.getByText('Đã lồng tiếng xong', { exact: true })).toBeVisible();
});

test('video cũ còn dừng chờ chọn giọng: trang tiến độ có Lồng tiếng tiếp, chạy tiếp tới khi có video', async ({ page }) => {
  let rerunBody: unknown = null;
  let waiting = true;
  const old = jobDetail(
    NEW_ID,
    'awaiting_speakers',
    { extract: DONE, separate: DONE, asr: DONE, diarize: DONE },
    { progress: 0.45 },
  );
  const queued = jobDetail(
    NEW_ID,
    'queued',
    { extract: DONE, separate: DONE, asr: DONE, diarize: DONE },
    { progress: 0.45, queue_position: 1 },
  );
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    [`GET /api/v1/jobs/${NEW_ID}`]: () => ({ body: waiting ? old : queued }),
    [`GET /api/v1/jobs/${NEW_ID}/events`]: sse([{ event: 'job.status', data: statusEvent(old, null) }]),
    'GET /api/v1/credits/estimate': (request) => {
      expect(new URL(request.url()).searchParams.get('job_id')).toBe(NEW_ID);
      return { body: estimate(6, 12, 312.48) };
    },
    [`POST /api/v1/jobs/${NEW_ID}/rerun`]: (request) => {
      rerunBody = request.postDataJSON();
      waiting = false;
      return {
        status: 202,
        body: {
          id: NEW_ID,
          status: 'queued',
          from_stage: 'translate',
          reset_stages: ['translate', 'tts', 'mix'],
          stale_segments: 0,
          queue_position: 1,
          run_no: 1,
          tts_adapter: 'indextts2_vi',
          billing: { kind: 'dub', status: 'held', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' },
        },
      };
    },
  });
  await page.goto(`/jobs/${NEW_ID}`);
  await expect(page.getByRole('heading', { level: 2, name: 'Video đang chờ bạn lồng tiếng tiếp' })).toBeVisible();
  await expect(page.getByText('Lồng tiếng tiếp: Dùng 6 credit (5:12 làm tròn lên thành 6 phút).', { exact: false })).toBeVisible();
  // Không còn bước chọn giọng: không có lối sang Thông tin nhân vật.
  await expect(page.getByRole('link', { name: 'Chọn giọng nhân vật' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Lồng tiếng tiếp' }).click();
  await expect.poll(() => rerunBody).toEqual({ from_stage: null, expected_credits: 6 });
  await expect(page.getByRole('heading', { level: 2, name: 'Đang chờ xử lý' })).toBeVisible();
});

test('dừng chờ sửa trước khi lồng giọng: trang tiến độ mời Sửa rồi lồng tiếp', async ({ page }) => {
  const paused = jobDetail(
    NEW_ID,
    'awaiting_review',
    { extract: DONE, separate: DONE, asr: DONE, diarize: DONE, translate: DONE },
    { progress: 0.6, pause_reason: 'segments_bad_time' },
  );
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    [`GET /api/v1/jobs/${NEW_ID}`]: { body: paused },
    [`GET /api/v1/jobs/${NEW_ID}/events`]: sse([{ event: 'job.status', data: statusEvent(paused, null) }]),
  });
  await page.goto(`/jobs/${NEW_ID}`);
  await expect(page.getByRole('heading', { level: 2, name: 'Cần bạn sửa một chút trước khi lồng giọng' })).toBeVisible();
  await expect(page.getByText('Chờ bạn sửa', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Sửa rồi lồng tiếp' })).toHaveAttribute('href', `/jobs/${NEW_ID}/editor`);
});

test('huỷ lồng tiếng khi đang chạy: hộp xác nhận nổi dưới nút, đang dừng rồi báo đã hoàn credit', async ({ page }) => {
  let cancelled = false;
  const running = jobDetail(
    NEW_ID,
    'running',
    { extract: DONE, separate: DONE, asr: { status: 'running', progress: 0.4, elapsed_sec: 40 } },
    { current_stage: 'asr', progress: 0.2 },
  );
  const stopped = jobDetail(
    NEW_ID,
    'cancelled',
    { extract: DONE, separate: DONE },
    { billing: { kind: 'dub', status: 'released', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' } },
  );
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    [`GET /api/v1/jobs/${NEW_ID}`]: () => ({ body: cancelled ? stopped : running }),
    [`GET /api/v1/jobs/${NEW_ID}/events`]: sse([{ event: 'job.status', data: statusEvent(running, null) }]),
    [`POST /api/v1/jobs/${NEW_ID}/cancel`]: () => {
      cancelled = true;
      return { status: 202, body: { id: NEW_ID, status: 'running', cancel_requested: true } };
    },
    'GET /api/v1/credits/estimate': { body: estimate(6, 12, 312.48) },
  });
  await page.goto(`/jobs/${NEW_ID}`);
  await page.getByRole('button', { name: 'Huỷ lồng tiếng' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Huỷ lồng tiếng “phim_mau_01”?' });
  await expect(dialog).toContainText(
    'Hệ thống dừng bước Chép và dịch lời thoại trong vài giây và hoàn lại 6 credit đang giữ tạm. Các bước đã xong được giữ lại để bạn lồng tiếp sau.',
  );
  await dialog.getByRole('button', { name: 'Huỷ lồng tiếng' }).click();
  // 202: máy chủ đang dừng; trang hỏi lại job và thấy đã huỷ xong.
  await expect(page.getByText('Đã huỷ lồng tiếng', { exact: true })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText(/Đã hoàn 6 credit vào tài khoản của bạn\./)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Lồng tiếng tiếp' })).toBeEnabled();
  await expect(page.getByText('Lồng tiếng tiếp: Dùng 6 credit (5:12 làm tròn lên thành 6 phút).', { exact: false })).toBeVisible();
});

test('gặp sự cố ở bước lồng giọng: thẻ sự cố bằng lời, credit đã hoàn, lồng lại bằng giọng khác', async ({ page }) => {
  let rerunBody: unknown = null;
  const failed = jobDetail(
    NEW_ID,
    'failed',
    { extract: DONE, separate: DONE, asr: DONE, diarize: DONE, translate: DONE, tts: { status: 'failed', progress: 0.13 } },
    {
      title: 'Phim mẫu 01',
      options: {
        source_lang: 'zh',
        diarize: { enabled: true, min_speakers: null, max_speakers: null },
        translation: { adapter: 'qwen25_hf', max_chars_per_second: 17, glossary: [] },
        tts: { adapter: 'f5tts_vi', duration_mode: 2, default_voice: 'clone' },
        mix: { ducking_db: -12, max_atempo: 1.3, burn_subtitles: false },
      },
      address_matrix: { status: 'ready', version: 4, approved_version: 4 },
      billing: { kind: 'dub', status: 'released', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' },
      error: {
        code: 'TTS_FAILED',
        message: 'adapter lỗi',
        details: { stage: 'tts', adapter_code: 'REF_TEXT_REQUIRED', adapter: 'f5tts_vi', segment_id: 'seg_00047' },
      },
    },
  );
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    [`GET /api/v1/jobs/${NEW_ID}`]: { body: failed },
    [`GET /api/v1/jobs/${NEW_ID}/events`]: sse([{ event: 'job.status', data: statusEvent(failed, null) }]),
    [`GET /api/v1/jobs/${NEW_ID}/segments/seg_00047`]: {
      body: { id: 'seg_00047', idx: 47, start: 232.4, end: 235.1, duration: 2.7, speaker: 'spk_2', text: '你好', vi: 'Xin chào' },
    },
    [`GET /api/v1/jobs/${NEW_ID}/speakers`]: {
      body: { items: [{ id: 'spk_2', label: 'SPK_2', name: 'Nhân vật 3', voice_mode: 'clone' }] },
    },
    'GET /api/v1/credits/estimate': (request) => {
      const adapter = new URL(request.url()).searchParams.get('tts_adapter');
      return { body: estimate(6, 12, 312.48, adapter === 'indextts2_vi' ? 'dub' : 'new_version') };
    },
    [`POST /api/v1/jobs/${NEW_ID}/rerun`]: (request) => {
      rerunBody = request.postDataJSON();
      return {
        status: 202,
        body: {
          id: NEW_ID,
          status: 'queued',
          from_stage: 'tts',
          reset_stages: ['tts', 'mix'],
          stale_segments: 142,
          queue_position: 1,
          run_no: 2,
          tts_adapter: 'mms_tts_vie',
          billing: { kind: 'new_version', status: 'held', credits: 6, run_no: 2, hold_id: 'hld_7w3k5n8r' },
        },
      };
    },
  });
  await page.goto(`/jobs/${NEW_ID}`);
  const card = page.getByRole('region', { name: 'Chưa lồng được giọng cho Nhân vật 3' });
  await expect(card).toBeVisible();
  await expect(
    card.getByText(
      'Đoạn giọng mẫu của nhân vật này chưa rõ lời nên giọng nhanh không dùng được. Bạn không mất credit: 6 credit đã được hoàn lại vào tài khoản.',
    ),
  ).toBeVisible();
  await expect(card).toContainText('Video dừng ở câu lúc 3:52 của Nhân vật 3.');
  await expect(card.getByRole('link', { name: 'Chọn đoạn mẫu khác' })).toHaveAttribute('href', `/jobs/${NEW_ID}/speakers`);
  await expect(page.getByRole('button', { name: 'Lồng lại bằng “Giữ giọng nhân vật”' })).toBeEnabled();
  await expect(page.getByText(/f5tts|TTS_FAILED|REF_TEXT|indextts|mms_tts/)).toHaveCount(0);

  await card.getByRole('button', { name: 'Lồng lại bằng giọng khác' }).click();
  // Khung chọn giọng khác mở bằng hiệu ứng: đợi xong rồi mới mở danh sách giọng, nếu không danh sách đóng giữa chừng.
  await settle(page);
  await page.getByRole('textbox', { name: 'Giọng lồng tiếng' }).click();
  await settle(page);
  await expect(page.getByRole('option')).toHaveText([
    'Giọng đọc chuẩn',
    'Giữ giọng nhân vật · bản nhanh (vừa gặp sự cố)',
    'Giọng mới của nhóm (sắp có)',
  ]);
  await page.getByRole('option', { name: 'Giọng đọc chuẩn' }).click();
  await expect(card.getByText('Một giọng chung cho mọi nhân vật, không giữ chất giọng. Giữ tạm 6 credit như lần đầu.')).toBeVisible();
  await card.getByRole('button', { name: 'Lồng lại', exact: true }).click();
  await expect(page.getByText('Đã xếp hàng lồng lại bằng “Giọng đọc chuẩn”')).toBeVisible();
  expect(rerunBody).toEqual({ from_stage: 'tts', expected_credits: 6, options: { tts: { adapter: 'mms_tts_vie' } } });
});

test('đang tải lên: thanh phần trăm và Huỷ tải lên có hộp xác nhận, huỷ thì không tạo video', async ({ page }) => {
  let posts = 0;
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'POST /api/v1/jobs': async () => {
      posts += 1;
      await new Promise((resolve) => setTimeout(resolve, 30_000));
      return { status: 201, body: queuedJob() };
    },
  });
  // Giới hạn tốc độ gửi để thấy phần trăm và kịp bấm "Huỷ tải lên".
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.emulateNetworkConditions', {
    offline: false,
    latency: 0,
    downloadThroughput: -1,
    uploadThroughput: 256 * 1024,
  });
  await page.goto('/jobs/new');
  // File không giải mã được: trình duyệt không đọc được độ dài, máy chủ sẽ tự kiểm.
  await page.locator('input[type=file]').setInputFiles({
    name: 'phim_mau_01.mp4',
    mimeType: 'video/mp4',
    buffer: Buffer.alloc(8 * 1024 * 1024, 1),
  });
  await page.getByRole('button', { name: 'Bắt đầu lồng tiếng' }).click();
  await expect(page.getByRole('heading', { level: 2, name: /^Đang tải lên \d+%$/ })).toBeVisible();
  await expect(page.locator('li[aria-current="step"]')).toHaveText(/Tải video lên\s*\d+%/);
  await expect(page.getByText('Bạn giữ trang này mở cho tới khi tải lên xong nhé.')).toBeVisible();

  await page.getByRole('button', { name: 'Huỷ tải lên' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Huỷ tải lên “phim_mau_01”?' });
  await expect(dialog).toContainText('Bạn chưa mất credit nào.');
  await dialog.getByRole('button', { name: 'Huỷ tải lên' }).click();
  await expect(page.getByText('Video không được lưu lên hệ thống')).toBeVisible();
  await expect(page.getByRole('heading', { level: 2, name: 'Đã huỷ tải lên' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Về Dự án của tôi' }).last()).toHaveAttribute('href', '/jobs');
  await expect(page).toHaveURL('/jobs/new');
  expect(posts).toBeLessThanOrEqual(1);
});
