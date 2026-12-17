import { expect, test } from '@playwright/test';

import { DASHBOARD, NEW_DASHBOARD, shellRoutes } from './fixtures/jobs';
import { mockApi } from './mockApi';

test.use({ timezoneId: 'Asia/Ho_Chi_Minh' });

test('Trang chủ: lời chào, số dư, số video, Cần bạn xem, biểu đồ, trạng thái, dự án gần đây', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-10-10T05:00:00Z'));
  const api = await mockApi(page, { ...shellRoutes(), 'GET /api/v1/me/dashboard': { body: DASHBOARD } });
  await page.goto('/home');

  await expect(page.getByRole('heading', { level: 1, name: 'Chào Minh Anh' })).toBeVisible();
  await expect(page.getByRole('main').getByRole('link', { name: 'Lồng tiếng video mới' })).toHaveAttribute(
    'href',
    '/jobs/new',
  );

  const glance = page.getByRole('main').getByRole('list').first();
  await expect(glance.getByRole('listitem')).toHaveText([/Số dư\s*12\s*credit\s*MINH ANH\s*Nạp credit/, /Đang xử lý\s*1 video/, /Đã xong\s*4 video/]);

  const todo = page.getByRole('region', { name: 'Cần bạn xem' });
  await expect(todo.getByRole('link')).toHaveText(['Lồng tiếng tiếp', 'Xem và chạy lại', 'Xem tiến độ']);
  // Video cũ còn dừng chờ chọn giọng (trước docs/adr/1010): mở trang tiến độ để lồng tiếng tiếp.
  await expect(todo.getByText('Video đang chờ bạn bấm lồng tiếng tiếp, hệ thống làm hết phần còn lại.')).toBeVisible();
  await expect(todo.getByRole('link', { name: 'Lồng tiếng tiếp' })).toHaveAttribute('href', '/jobs/job_6p9r2t5v');
  await expect(todo.getByText('Chưa lồng được giọng. Credit giữ tạm cho video này đã được hoàn lại.')).toBeVisible();
  await expect(page.getByText('TTS_FAILED')).toHaveCount(0);

  const usage = page.getByRole('region', { name: 'Credit đã dùng 10 ngày qua' });
  await expect(usage.getByText('23 credit')).toBeVisible();
  await expect(usage.getByText(/khoảng 23 phút video/)).toBeVisible();
  const bars = usage.getByRole('list', { name: 'Credit đã dùng theo ngày' }).getByRole('listitem');
  await expect(bars).toHaveCount(10);
  await expect(bars.nth(4)).toHaveAccessibleName('Ngày 05/10: 6 credit');
  await expect(bars.nth(9)).toHaveAccessibleName('Hôm nay: 0 credit');
  await expect(usage.getByText('Đang giữ tạm 5 credit cho 2 video chưa xong, chưa tính vào biểu đồ.')).toBeVisible();
  await expect(usage.getByRole('link', { name: 'Xem lịch sử credit' })).toHaveAttribute('href', '/credits');

  const mix = page.getByRole('region', { name: 'Dự án theo trạng thái' });
  await expect(mix.getByText('9', { exact: true })).toBeVisible();
  await expect(mix.getByRole('listitem')).toHaveText([
    /Đang xử lý\s*1\s*11%/,
    /Chờ bạn duyệt\s*1\s*11%/,
    /Đã xong\s*4\s*44%/,
    /Gặp sự cố\s*1\s*11%/,
    /Đã huỷ\s*2\s*22%/,
  ]);

  const recent = page.getByRole('region', { name: 'Dự án gần đây' });
  await expect(recent.getByRole('listitem')).toHaveCount(4);
  await expect(recent.getByRole('link', { name: 'Mở Phỏng vấn tiếng Anh' })).toHaveAttribute('href', '/jobs/job_6p9r2t5v');
  await expect(recent.getByRole('link', { name: 'Mở Phim mẫu 01' })).toHaveAttribute('href', '/jobs/job_4n8w2c5r/result');
  await expect(recent.getByRole('link', { name: 'Mở Clip tiếng Anh 03' })).toHaveAttribute('href', '/jobs/job_3t6w9y2b');
  await expect(recent.getByText('08/10 lúc 14:05')).toBeVisible();
  await expect(page.getByText('Lồng tiếng video đầu tiên của bạn')).toHaveCount(0);
  expect(api.unexpected).toEqual([]);
});

test('Trang chủ của tài khoản mới: chỉ ô Số dư và lời mời lồng video đầu tiên', async ({ page }) => {
  const api = await mockApi(page, {
    ...shellRoutes({ balance: 10, held: 0, minutes_available: 10 }),
    'GET /api/v1/me/dashboard': { body: NEW_DASHBOARD },
  });
  await page.goto('/home');

  const welcome = page.getByRole('region', { name: 'Lồng tiếng video đầu tiên của bạn' });
  await expect(welcome).toBeVisible();
  await expect(
    welcome.getByText('Bạn có 10 credit tặng, đủ lồng khoảng 10 phút video tiếng Anh hoặc tiếng Trung.'),
  ).toBeVisible();
  await expect(page.getByText('Đang xử lý')).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Dự án gần đây' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Credit đã dùng 10 ngày qua' })).toHaveCount(0);

  await welcome.getByRole('link', { name: 'Lồng tiếng video mới' }).click();
  await expect(page).toHaveURL('/jobs/new');
  expect(api.unexpected.filter((call) => call !== 'GET /api/v1/system/capabilities')).toEqual([]);
});

test('Trang chủ báo lỗi bằng lời khi không tải được số liệu', async ({ page }) => {
  await mockApi(page, {
    ...shellRoutes(),
    'GET /api/v1/me/dashboard': { status: 500, body: { error: { code: 'INTERNAL_ERROR', message: 'boom', details: {} } } },
  });
  await page.goto('/home');
  await expect(page.getByRole('heading', { name: 'Hệ thống đang gặp trục trặc' })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText('INTERNAL_ERROR')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Thử lại' })).toBeVisible();
});
