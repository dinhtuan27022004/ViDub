import { expect, test } from '@playwright/test';

import { PACKS, UNAUTHORIZED, mockApi } from './mockApi';

test('trang /login hiện đúng khung của prototype, không gọi API lạ', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => {
    // GET /auth/me trả 401 là bình thường ở trang đăng nhập (trang hỏi phiên để chuyển người đã đăng nhập vào trong).
    if (message.type() === 'error' && !message.text().includes('status of 401')) errors.push(message.text());
  });
  const api = await mockApi(page, { 'GET /api/v1/auth/me': UNAUTHORIZED, 'GET /api/v1/billing/packs': { body: PACKS } });

  await page.goto('/login');

  await expect(page.getByRole('heading', { level: 1, name: 'Chào mừng bạn trở lại' })).toBeVisible();
  await expect(page).toHaveTitle('Đăng nhập · Lồng Tiếng Việt');
  await expect(page.locator('html')).toHaveAttribute('lang', 'vi');
  const logo = page.getByRole('link', { name: 'Lồng Tiếng Việt' });
  await expect(logo).toBeVisible();
  await expect(logo).toHaveAttribute('href', '/');
  await expect(page.getByText('Phim Tây, phim Trung giờ nói tiếng Việt ngon ơ 🎬')).toBeVisible();
  // Trang điện ảnh luôn nền tối (prototype LoginGold), kể cả khi máy đang ở giao diện sáng: nền trang, thẻ kính mờ
  // và ô nhập tối.
  await expect(page.locator('html')).toHaveAttribute('data-mantine-color-scheme', 'light');
  await expect(page.locator('[data-variant="user"]')).toHaveCSS('background-color', 'rgb(11, 11, 15)');
  const card = page.locator('section[aria-labelledby="auth-title"]');
  await expect(card).toBeVisible();
  await expect(card.locator('> div')).toHaveCSS('backdrop-filter', /blur\(30px\)/);
  await expect(page.getByLabel('Email')).toHaveCSS('background-color', 'rgba(8, 8, 12, 0.45)');
  await expect(page.getByRole('heading', { level: 1 })).toHaveCSS('color', 'rgb(242, 236, 235)');
  await expect(page.locator('body')).toHaveCSS('font-family', /Be Vietnam Pro/);
  // Trang đăng nhập không có liên kết vào khu quản trị.
  await expect(page.locator('a[href^="/admin"]')).toHaveCount(0);

  expect(api.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});
