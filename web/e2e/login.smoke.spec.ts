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
  await expect(
    page.getByText('Lồng tiếng Việt cho video tiếng Anh và tiếng Trung, giữ giọng từng nhân vật.'),
  ).toBeVisible();
  // Thẻ đăng nhập dùng đúng màu và font của prototype.
  const card = page.locator('section[aria-labelledby="auth-title"]');
  await expect(card).toHaveCSS('background-color', 'rgb(255, 255, 255)');
  await expect(card).toHaveCSS('border-top-color', 'rgb(221, 225, 231)');
  await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(245, 246, 248)');
  await expect(page.locator('body')).toHaveCSS('font-family', /Be Vietnam Pro/);
  // Trang đăng nhập không có liên kết vào khu quản trị.
  await expect(page.locator('a[href^="/admin"]')).toHaveCount(0);

  expect(api.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});
