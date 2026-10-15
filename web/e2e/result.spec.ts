import { expect, test } from '@playwright/test';

import {
  API,
  JOB_ID,
  baseRoutes,
  makeJob,
  outputsList,
  reviewSegments,
  sampleVideo,
  segmentList,
  serveMedia,
} from './fixtures/editorResult';
import { mockApi } from './mockApi';

const RESULT = `/jobs/${JOB_ID}/result`;

function doneSegments(staleFirst = false) {
  return reviewSegments().map((s, i) => ({
    ...s,
    vi: s.vi ?? 'Đường kẹt xe quá, xin lỗi nhé.',
    tts: {
      status: 'done',
      stale: staleFirst && i === 0,
      audio_url: `${API}/segments/${s.id}/audio?kind=tts`,
      duration: 2,
      target_duration: 2,
      duration_mode: 2,
      speed: 1,
    },
  }));
}

test.describe('Xem và tải về', () => {
  test('video lồng tiếng có phụ đề song ngữ, đổi tiếng giữ chỗ đang xem, tải MP4 bản mới nhất', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('completed')),
      [`GET ${API}/outputs`]: { body: outputsList(true) },
      [`GET ${API}/segments`]: { body: segmentList(doneSegments()) },
    });
    const video = sampleVideo();
    const media = await serveMedia(page, video);
    await page.goto(RESULT);

    await expect(page).toHaveTitle('Xem và tải về · Lồng Tiếng Việt');
    const steps = page.getByRole('list', { name: 'Các bước của video' }).getByRole('link');
    await expect(steps.nth(3)).toHaveAccessibleName('Hoàn thành (bước hiện tại)');
    await expect(page.getByRole('heading', { level: 2, name: 'Xem video lồng tiếng' })).toBeVisible();

    const download = page.getByRole('link', { name: 'Tải video MP4' });
    await expect(download).toHaveAttribute('href', `${API}/outputs/video?run_no=1`);
    await expect(download).toHaveAttribute('download', 'phim_mau_01_vi.mp4');
    await expect(page.getByText('phim_mau_01_vi.mp4 · 48 MB')).toBeVisible();
    await expect(page.getByText('Video chưa có câu bạn vừa sửa')).toHaveCount(0);
    // Không có chip chọn bản hay thẻ chất lượng.
    await expect(page.getByText('Chất lượng', { exact: true })).toHaveCount(0);

    // Tua tới câu đầu: khung hiện câu gốc và lời Việt.
    const seek = page.getByRole('slider', { name: 'Vị trí trong video' });
    await seek.fill('2');
    await expect(page.getByText('你怎么现在才来？')).toBeVisible();
    await expect(page.getByText('Sao giờ anh mới tới?')).toBeVisible();
    await expect(seek).toHaveAttribute('aria-valuetext', '0:02 trên 0:12');

    if (video) {
      await page.getByRole('button', { name: 'Tua tới 5 giây' }).click();
      await expect(seek).toHaveAttribute('aria-valuetext', '0:07 trên 0:12');
      await page.getByRole('button', { name: 'Lùi 5 giây' }).click();
      await expect(seek).toHaveAttribute('aria-valuetext', '0:02 trên 0:12');
    }

    const frame = page.getByRole('region', { name: 'Xem video lồng tiếng' });
    await expect(frame.getByText('Tiếng Việt', { exact: true }).first()).toBeVisible();
    await page.getByRole('group', { name: 'Âm thanh' }).getByRole('button', { name: 'Tiếng gốc' }).click();
    await expect(page.getByText('Đã chuyển sang tiếng gốc. Video vẫn ở 0:02, đúng chỗ bạn đang xem.')).toBeVisible();
    await expect(page.locator('video')).toHaveAttribute('src', `${API}/outputs/source`);
    await expect.poll(() => media.includes(`${API}/outputs/source`)).toBe(true);

    // Tắt phụ đề.
    await page.getByRole('button', { name: 'Phụ đề' }).click();
    await expect(page.getByText('你怎么现在才来？')).toHaveCount(0);

    await expect(page.getByText(/seg_\d|spk_\d|indextts|job_7k2m9qxa/)).toHaveCount(0);
    expect(api.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('có bản xem trước 480p: trình phát dùng preview và source_preview, nút tải về vẫn là MP4 đầy đủ', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('completed')),
      [`GET ${API}/outputs`]: { body: outputsList(true, false, true) },
      [`GET ${API}/segments`]: { body: segmentList(doneSegments()) },
    });
    const video = sampleVideo();
    const media = await serveMedia(page, video);
    await page.goto(RESULT);

    const player = page.locator('video');
    await expect(player).toHaveAttribute('src', `${API}/outputs/preview?run_no=1`);
    const download = page.getByRole('link', { name: 'Tải video MP4' });
    await expect(download).toHaveAttribute('href', `${API}/outputs/video?run_no=1`);
    await expect(download).toHaveAttribute('download', 'phim_mau_01_vi.mp4');
    await expect(page.getByText('phim_mau_01_vi.mp4 · 48 MB')).toBeVisible();

    // Phụ đề vẫn theo thời điểm của video; đổi tiếng giữ chỗ đang xem và chuyển sang bản xem trước của video gốc.
    const seek = page.getByRole('slider', { name: 'Vị trí trong video' });
    await seek.fill('2');
    await expect(page.getByText('你怎么现在才来？')).toBeVisible();
    await expect(page.getByText('Sao giờ anh mới tới?')).toBeVisible();
    await page.getByRole('group', { name: 'Âm thanh' }).getByRole('button', { name: 'Tiếng gốc' }).click();
    await expect(page.getByText('Đã chuyển sang tiếng gốc. Video vẫn ở 0:02, đúng chỗ bạn đang xem.')).toBeVisible();
    await expect(player).toHaveAttribute('src', `${API}/outputs/source_preview`);
    await page.getByRole('group', { name: 'Âm thanh' }).getByRole('button', { name: 'Tiếng Việt' }).click();
    await expect(player).toHaveAttribute('src', `${API}/outputs/preview?run_no=1`);
    if (video) {
      await expect.poll(() => media.includes(`${API}/outputs/source_preview`)).toBe(true);
      await expect.poll(() => media.includes(`${API}/outputs/preview`)).toBe(true);
      await expect(seek).toHaveAttribute('aria-valuetext', '0:02 trên 0:12');
    }
    // Trình phát không tải file đầy đủ.
    expect(media.filter((p) => p.endsWith('/outputs/video') || p.endsWith('/outputs/source'))).toEqual([]);
    expect(api.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('sửa câu sau khi có video: banner nhắc tạo lại, nút mở Duyệt phụ đề', async ({ page }) => {
    await mockApi(page, {
      ...baseRoutes(makeJob('completed', { outputs_stale: true })),
      [`GET ${API}/outputs`]: { body: outputsList(true, true) },
      [`GET ${API}/segments`]: { body: segmentList(doneSegments(true)) },
      'GET /api/v1/credits/estimate': {
        body: {
          kind: 'rerender',
          duration: 12,
          minutes: 1,
          credits_per_minute: 1,
          credits: 0,
          free: true,
          balance: 12,
          enough: true,
          shortfall: 0,
          balance_after: 12,
          suggested_pack_id: null,
        },
      },
    });
    await serveMedia(page, null);
    await page.goto(RESULT);
    const banner = page.getByRole('status').filter({ hasText: 'Video chưa có câu bạn vừa sửa' });
    await expect(banner).toBeVisible();
    await expect(banner).toContainText('Bạn đã sửa câu lúc 0:01 sau khi video được tạo.');
    await expect(banner).toContainText('Tạo lại video miễn phí, chỉ câu đã sửa được đọc lại.');
    await expect(page.getByText('Chưa có câu vừa sửa', { exact: true })).toBeVisible();
    await banner.getByRole('link', { name: 'Xem câu đã sửa và tạo lại video' }).click();
    await expect(page).toHaveURL(`/jobs/${JOB_ID}/editor`);
  });

  test('chưa lồng tiếng xong: báo bằng lời và mở đúng bước', async ({ page }) => {
    await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/outputs`]: { body: outputsList(false) },
      [`GET ${API}/segments`]: { body: segmentList(reviewSegments()) },
    });
    await page.goto(RESULT);
    await expect(page.getByRole('heading', { name: 'Video đang được chuẩn bị' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Mở Duyệt phụ đề' })).toHaveAttribute('href', `/jobs/${JOB_ID}/editor`);
  });
});
