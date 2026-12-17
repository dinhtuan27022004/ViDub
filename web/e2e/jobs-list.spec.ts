import { expect, test, type Request } from '@playwright/test';

import {
  CAPABILITIES,
  EMPTY_LIST,
  JOB_ITEMS,
  JOB_LIST,
  STATUS_COUNTS,
  estimate,
  jobDetail,
  shellRoutes,
} from './fixtures/jobs';
import { errorBody, mockApi } from './mockApi';

function query(request: Request): URLSearchParams {
  return new URL(request.url()).searchParams;
}

test('Dự án của tôi: thẻ dự án, lọc có số video, tìm, sắp xếp, đổi sang Danh sách, phân trang', async ({ page }) => {
  const seen: string[] = [];
  const api = await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/jobs': (request) => {
      const q = query(request);
      seen.push(q.toString());
      if (q.get('status') === 'failed') {
        const items = JOB_ITEMS.filter((j) => j.status === 'failed');
        return { body: { ...JOB_LIST, items, total: items.length } };
      }
      if (q.get('q') === 'phim mau') {
        const items = JOB_ITEMS.filter((j) => j.title.startsWith('Phim'));
        return { body: { ...JOB_LIST, items, total: items.length } };
      }
      if (q.get('page') === '2') {
        return { body: { ...JOB_LIST, page: 2, items: [{ ...JOB_ITEMS[1], id: 'job_0s5e7m3p', title: 'Phim mẫu 03', is_sample: true }] } };
      }
      return { body: JOB_LIST };
    },
  });
  await page.goto('/jobs');

  await expect(page.getByRole('heading', { level: 1, name: 'Dự án của tôi' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Lồng tiếng video mới' })).toHaveAttribute('href', '/jobs/new');
  const cards = page.getByRole('article');
  await expect(cards).toHaveCount(8);

  const failedCard = cards.filter({ hasText: 'Trailer mới' });
  await expect(failedCard.getByText('Gặp sự cố', { exact: true })).toBeVisible();
  await expect(failedCard.getByLabel('Đã hoàn 5 credit')).toBeVisible();
  await expect(failedCard.getByRole('link', { name: 'Trailer mới' })).toHaveAttribute('href', '/jobs/job_5r8t2w6y');
  const running = cards.filter({ hasText: 'Clip tiếng Anh 03' });
  await expect(running.getByRole('progressbar', { name: 'Tiến độ Clip tiếng Anh 03' })).toHaveAttribute(
    'aria-valuetext',
    '71% · Bước 3 trên 4 · Lồng giọng tiếng Việt',
  );
  await expect(running.getByRole('button', { name: /^Xoá video Clip tiếng Anh 03: Video đang được xử lý/ })).toBeDisabled();
  const sample = cards.filter({ hasText: 'Phim mẫu 02' });
  await expect(sample.getByText('Ví dụ có sẵn')).toBeVisible();
  await expect(sample.getByRole('button', { name: /Xoá video Phim mẫu 02: Video ví dụ có sẵn/ })).toBeDisabled();
  await expect(cards.filter({ hasText: 'Phim mẫu 01' }).getByRole('link', { name: 'Tải video Phim mẫu 01 về' })).toHaveAttribute(
    'href',
    '/api/v1/jobs/job_4n8w2c5r/outputs/video',
  );
  await expect(page.getByText(/TTS_FAILED|LANGUAGE_NOT_SUPPORTED|job_/)).toHaveCount(0);

  // Ô Lọc có số video từng mục; chọn Gặp sự cố gửi status=failed.
  await page.getByRole('textbox', { name: 'Lọc' }).click();
  const options = page.getByRole('option');
  await expect(options).toHaveText([/Tất cả\s*9/, /Đang xử lý\s*1/, /Chờ bạn duyệt\s*1/, /Đã xong\s*4/, /Gặp sự cố\s*1/, /Đã huỷ\s*2/]);
  await options.filter({ hasText: 'Gặp sự cố' }).click();
  await expect(page).toHaveURL('/jobs?status=failed');
  await expect(cards).toHaveCount(2);
  expect(seen.at(-1)).toContain('status=failed');

  // Tìm không dấu.
  await page.getByRole('textbox', { name: 'Lọc' }).click();
  await page.getByRole('option').filter({ hasText: 'Tất cả' }).click();
  await page.getByRole('searchbox', { name: 'Tìm theo tên video' }).fill('phim mau');
  await expect(page).toHaveURL('/jobs?q=phim+mau');
  await expect(cards).toHaveCount(2);

  // Sắp xếp theo tên, rồi dạng Danh sách.
  await page.getByRole('searchbox', { name: 'Tìm theo tên video' }).fill('');
  // Ô tìm trễ 300 ms rồi danh sách đổi (trang có thanh cuộn, ô chọn dời chỗ): chờ đủ thẻ rồi mới mở Sắp xếp.
  await expect(page).toHaveURL('/jobs');
  await expect(cards).toHaveCount(JOB_ITEMS.length);
  await page.getByRole('textbox', { name: 'Sắp xếp' }).click();
  await page.getByRole('option', { name: 'Theo tên, A đến Z' }).click();
  await expect.poll(() => seen.at(-1)).toContain('sort=title');
  await page.getByText('Danh sách', { exact: true }).click();
  const table = page.getByRole('table', { name: 'Dự án của tôi' });
  await expect(table).toBeVisible();
  await expect(table.getByRole('columnheader', { name: 'Tên video' })).toHaveAttribute('aria-sort', 'ascending');
  await expect(table.getByRole('row', { name: /Trailer mới/ })).toContainText('Đã hoàn 5 credit');
  await expect(table.getByRole('row', { name: /Phim mẫu 01/ })).toContainText('Đã dùng 18 credit');

  // Phân trang 8 video mỗi trang.
  const pager = page.getByRole('navigation', { name: 'Phân trang' });
  await expect(pager.getByText('Trang 1/2')).toBeVisible();
  await pager.getByRole('button', { name: 'Trang sau' }).click();
  await expect(pager.getByText('Trang 2/2')).toBeVisible();
  await expect(table.getByRole('row', { name: /Phim mẫu 03/ })).toBeVisible();
  expect(api.unexpected).toEqual([]);
});

test('chưa có video: hướng dẫn 3 bước và nút Lồng tiếng video đầu tiên', async ({ page }) => {
  const api = await mockApi(page, { ...shellRoutes({ balance: 10, minutes_available: 10 }), 'GET /api/v1/jobs': { body: EMPTY_LIST } });
  await page.goto('/jobs');
  await expect(page.getByRole('heading', { level: 2, name: '3 bước để có video lồng tiếng Việt' })).toBeVisible();
  await expect(page.getByRole('listitem')).toHaveText([
    /Tải video lên\s*MP4, MKV, MOV hoặc WEBM, tối đa 30 phút\./,
    /Xem lại phụ đề/,
    /Tải video lồng tiếng/,
  ]);
  await expect(page.getByText('Bạn đang có 10 credit, đủ lồng khoảng 10 phút video.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Lồng tiếng video đầu tiên' })).toHaveAttribute('href', '/jobs/new');
  await expect(page.getByRole('searchbox')).toHaveCount(0);
  expect(api.unexpected).toEqual([]);
});

test('lọc không ra kết quả: khung trống có nút Xem tất cả video', async ({ page }) => {
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/jobs': (request) =>
      query(request).get('status')
        ? { body: { ...JOB_LIST, items: [], total: 0 } }
        : { body: JOB_LIST },
  });
  await page.goto('/jobs?status=cancelled');
  await expect(page.getByRole('heading', { name: 'Chưa có video nào ở mục “Đã huỷ”' })).toBeVisible();
  await expect(page.getByText('Không có video nào bị huỷ.')).toBeVisible();
  await page.getByRole('button', { name: 'Xem tất cả video' }).click();
  await expect(page).toHaveURL('/jobs');
  await expect(page.getByRole('article')).toHaveCount(8);
});

test('xoá video có hộp xác nhận ngay dưới nút, xong thì báo bằng lời', async ({ page }) => {
  let deleted = false;
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/jobs': () => ({
      body: deleted
        ? { ...JOB_LIST, items: JOB_ITEMS.filter((j) => j.id !== 'job_3p9x2w7e'), status_counts: { ...STATUS_COUNTS, completed: 3 } }
        : JOB_LIST,
    }),
    'DELETE /api/v1/jobs/job_3p9x2w7e': () => {
      deleted = true;
      return { status: 204 };
    },
  });
  await page.goto('/jobs');
  const card = page.getByRole('article').filter({ hasText: 'Tập 2 cắt' });
  await card.getByRole('button', { name: 'Xoá video Tập 2 cắt' }).click();
  const dialog = card.getByRole('alertdialog', { name: 'Xoá video “Tập 2 cắt”?' });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText('Xoá video không hoàn lại 5 credit đã dùng cho video này.')).toBeVisible();
  await dialog.getByRole('button', { name: 'Giữ lại' }).click();
  await expect(dialog).toHaveCount(0);

  await card.getByRole('button', { name: 'Xoá video Tập 2 cắt' }).click();
  await card.getByRole('alertdialog').getByRole('button', { name: 'Xoá video' }).click();
  await expect(page.getByText('Đã xoá “Tập 2 cắt”')).toBeVisible();
  await expect(page.getByRole('article').filter({ hasText: 'Tập 2 cắt' })).toHaveCount(0);
});

test('huỷ lồng tiếng video cũ đang chờ bạn: hoàn credit đang giữ', async ({ page }) => {
  let cancelled = false;
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/jobs': () => ({
      body: cancelled
        ? {
            ...JOB_LIST,
            items: JOB_ITEMS.map((j) =>
              j.id === 'job_6p9r2t5v'
                ? { ...j, status: 'cancelled', billing: { kind: 'dub', status: 'released', credits: 3, run_no: 1, hold_id: 'hld_c' } }
                : j,
            ),
          }
        : JOB_LIST,
    }),
    'POST /api/v1/jobs/job_6p9r2t5v/cancel': () => {
      cancelled = true;
      return {
        body: {
          id: 'job_6p9r2t5v',
          status: 'cancelled',
          cancel_requested: false,
          billing: { kind: 'dub', status: 'released', credits: 3, run_no: 1, hold_id: 'hld_c' },
        },
      };
    },
  });
  await page.goto('/jobs');
  const card = page.getByRole('article').filter({ hasText: 'Phỏng vấn tiếng Anh' });
  await card.getByRole('button', { name: 'Thao tác khác cho video Phỏng vấn tiếng Anh' }).click();
  // Video cũ dừng chờ chọn giọng (trước docs/adr/1010): lồng tiếng tiếp ở trang tiến độ.
  await expect(page.getByRole('menuitem', { name: 'Lồng tiếng tiếp' })).toHaveAttribute('href', '/jobs/job_6p9r2t5v');
  await page.getByRole('menuitem', { name: /Huỷ lồng tiếng · Hoàn 3 credit/ }).click();
  const dialog = card.getByRole('alertdialog', { name: 'Huỷ lồng tiếng “Phỏng vấn tiếng Anh”?' });
  await expect(dialog.getByText('3 credit đang giữ tạm được hoàn lại cho bạn.')).toBeVisible();
  await dialog.getByRole('button', { name: 'Huỷ lồng tiếng' }).click();
  await expect(page.getByText('Đã huỷ lồng tiếng “Phỏng vấn tiếng Anh”')).toBeVisible();
  await expect(
    page.getByText('Đã hoàn 3 credit vào tài khoản. Phụ đề và những câu bạn đã sửa vẫn được giữ để lồng lại sau.'),
  ).toBeVisible();
});

test('Thao tác khác theo trạng thái; video đang chạy lồng tiếng xong thì báo kèm Xem video', async ({ page }) => {
  let done = false;
  // Video Phỏng vấn tiếng Anh dừng chờ sửa trước khi lồng giọng (docs/adr/1010).
  const items = () =>
    JOB_ITEMS.map((j) => {
      if (j.id === 'job_6p9r2t5v') return { ...j, status: 'awaiting_review' };
      if (j.id === 'job_3t6w9y2b' && done) {
        return { ...j, status: 'completed', progress: 1, current_stage: null, billing: { ...j.billing!, status: 'charged' } };
      }
      return j;
    });
  const api = await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/jobs': () => ({ body: { ...JOB_LIST, items: items() } }),
  });
  await page.goto('/jobs');
  await expect(page.getByRole('article')).toHaveCount(8);
  done = true;
  // Danh sách tự làm mới khi còn video đang chạy: video vừa lồng xong thì báo và mời xem video.
  const toast = page.getByRole('status').filter({ hasText: '“Clip tiếng Anh 03” đã lồng tiếng xong' });
  await expect(toast).toBeVisible({ timeout: 15_000 });
  await expect(toast).toContainText('Đã trừ 2 credit giữ tạm cho video này.');
  await expect(toast.getByRole('link', { name: 'Xem video' })).toHaveAttribute('href', '/jobs/job_3t6w9y2b/result');

  const menuOf = async (title: string) => {
    await page.keyboard.press('Escape');
    await expect(page.getByRole('menu')).toHaveCount(0);
    const name = `Thao tác khác cho video ${title}`;
    await page.getByRole('article').filter({ hasText: title }).getByRole('button', { name }).click();
    return page.getByRole('menu', { name });
  };
  // Video đã xong: xem video, sửa nhân vật và giọng hoặc sửa phụ đề rồi tạo lại (miễn phí).
  let menu = await menuOf('Tập 2 cắt');
  await expect(menu.getByRole('menuitem', { name: 'Xem video' })).toHaveAttribute('href', '/jobs/job_3p9x2w7e/result');
  await expect(menu.getByRole('menuitem', { name: 'Sửa nhân vật và giọng · Miễn phí' })).toHaveAttribute(
    'href',
    '/jobs/job_3p9x2w7e/speakers',
  );
  await expect(menu.getByRole('menuitem', { name: 'Sửa phụ đề rồi tạo lại video · Miễn phí' })).toHaveAttribute(
    'href',
    '/jobs/job_3p9x2w7e/editor',
  );
  // Video ví dụ có sẵn: chỉ xem, không sửa.
  menu = await menuOf('Phim mẫu 02');
  await expect(menu.getByRole('menuitem', { name: 'Xem video' })).toHaveAttribute('href', '/jobs/job_9c3v6b2d/result');
  await expect(menu.getByRole('menuitem', { name: /^Sửa/ })).toHaveCount(0);
  // Dừng chờ sửa: mở phụ đề để sửa rồi lồng tiếp.
  menu = await menuOf('Phỏng vấn tiếng Anh');
  await expect(menu.getByRole('menuitem', { name: 'Sửa rồi lồng tiếp' })).toHaveAttribute(
    'href',
    '/jobs/job_6p9r2t5v/editor',
  );
  expect(api.unexpected).toEqual([]);
});

test('lồng lại video gặp sự cố: báo trước chi phí, gửi rerun kèm expected_credits', async ({ page }) => {
  let body: unknown = null;
  const failed = jobDetail(
    'job_5r8t2w6y',
    'failed',
    { extract: { status: 'done' }, separate: { status: 'done' }, asr: { status: 'done' }, diarize: { status: 'done' }, translate: { status: 'done' }, tts: { status: 'failed', progress: 0.13 } },
    {
      title: 'Trailer mới',
      input: { filename: 'trailer_moi.mp4', size_bytes: 1, duration: 270 },
      options: {
        source_lang: 'en',
        diarize: { enabled: true, min_speakers: null, max_speakers: null },
        translation: { adapter: 'qwen25_hf', max_chars_per_second: 17, glossary: [] },
        tts: { adapter: 'f5tts_vi', duration_mode: 2, default_voice: 'clone' },
        mix: { ducking_db: -12, max_atempo: 1.3, burn_subtitles: false },
      },
      billing: { kind: 'dub', status: 'released', credits: 5, run_no: 1, hold_id: 'hld_d' },
      error: { code: 'TTS_FAILED', message: 'x', details: { stage: 'tts', adapter_code: 'REF_TEXT_REQUIRED', segment_id: 'seg_00047' } },
    },
  );
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/jobs': { body: JOB_LIST },
    'GET /api/v1/jobs/job_5r8t2w6y': { body: failed },
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'GET /api/v1/credits/estimate': (request) => {
      expect(query(request).get('from_stage')).toBe('tts');
      expect(query(request).get('tts_adapter')).toBe('indextts2_vi');
      return { body: estimate(5, 12, 270) };
    },
    'POST /api/v1/jobs/job_5r8t2w6y/rerun': (request) => {
      body = request.postDataJSON();
      return {
        status: 202,
        body: {
          id: 'job_5r8t2w6y',
          status: 'queued',
          from_stage: 'tts',
          reset_stages: ['tts', 'mix'],
          stale_segments: 60,
          queue_position: 1,
          run_no: 2,
          tts_adapter: 'indextts2_vi',
          billing: { kind: 'dub', status: 'held', credits: 5, run_no: 2, hold_id: 'hld_x' },
        },
      };
    },
  });
  await page.goto('/jobs?status=failed');
  const card = page.getByRole('article').filter({ hasText: 'Trailer mới' });
  await card.getByRole('button', { name: 'Thao tác khác cho video Trailer mới' }).click();
  await page.getByRole('menuitem', { name: /Lồng lại · 5 credit/ }).click();
  const dialog = card.getByRole('alertdialog', { name: 'Lồng lại “Trailer mới”?' });
  await expect(dialog.getByText('Hệ thống làm tiếp từ bước “Lồng giọng tiếng Việt”.')).toBeVisible();
  await expect(
    dialog.getByText(
      'Dùng 5 credit (4:30 làm tròn lên thành 5 phút). Credit được giữ tạm, chỉ bị trừ khi video lồng xong. Số dư sau khi lồng: 7 credit.',
    ),
  ).toBeVisible();
  await expect(dialog.getByRole('link', { name: 'Chọn đoạn mẫu khác' })).toHaveAttribute('href', '/jobs/job_5r8t2w6y/speakers');
  await expect(dialog.getByText(/f5tts|indextts/)).toHaveCount(0);
  await dialog.getByRole('button', { name: 'Lồng lại bằng “Giữ giọng nhân vật”' }).click();
  await expect(page.getByText('Đã bắt đầu lồng lại “Trailer mới”')).toBeVisible();
  expect(body).toEqual({ from_stage: 'tts', options: { tts: { adapter: 'indextts2_vi' } }, expected_credits: 5 });
});

test('lồng lại khi thiếu credit: báo bằng lời, có Nạp thêm credit, không có nút xác nhận', async ({ page }) => {
  await mockApi(page, {
    ...shellRoutes({ balance: 1 }),
    'GET /api/v1/jobs': { body: JOB_LIST },
    'GET /api/v1/jobs/job_1w6y4n2s': {
      body: jobDetail('job_1w6y4n2s', 'cancelled', { extract: { status: 'done' } }, { title: 'Trailer ngắn' }),
    },
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'GET /api/v1/credits/estimate': { body: estimate(2, 1, 72) },
  });
  await page.goto('/jobs');
  const card = page.getByRole('article').filter({ hasText: 'Trailer ngắn' });
  await card.getByRole('button', { name: 'Thao tác khác cho video Trailer ngắn' }).click();
  // Thẻ này ở hàng cuối: menu vừa gắn còn nằm ở đầu trang, bấm ngay thì Playwright cuộn trang về đó
  // và menu bị ẩn vì nút mở ra khỏi màn hình. Chờ menu về đúng chỗ rồi mới bấm.
  const redub = page.getByRole('menuitem', { name: /Lồng lại/ });
  await expect(redub).toBeInViewport();
  await redub.click();
  const dialog = card.getByRole('alertdialog');
  await expect(dialog.getByText('Bạn cần 2 credit, hiện có 1 credit')).toBeVisible();
  await expect(dialog.getByRole('link', { name: 'Nạp thêm credit' })).toHaveAttribute('href', '/credits');
  await expect(dialog.getByRole('button', { name: /^Lồng lại/ })).toHaveCount(0);
});

test('danh sách lỗi: báo bằng lời, không lộ mã lỗi', async ({ page }) => {
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/jobs': { status: 400, body: errorBody('VALIDATION_ERROR', 'page_size quá lớn') },
  });
  await page.goto('/jobs');
  await expect(page.getByRole('heading', { name: 'Thông tin chưa hợp lệ' })).toBeVisible();
  await expect(page.getByText('VALIDATION_ERROR')).toHaveCount(0);
});
