import { expect, test } from '@playwright/test';

import { PACKS, UNAUTHORIZED, mockApi } from './mockApi';

test('trang giới thiệu: đủ các phần, không gọi API nào', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const api = await mockApi(page, {});
  await page.goto('/');

  await expect(page.getByRole('heading', { level: 1, name: 'Lồng tiếng Việt cho phim tiếng Anh và tiếng Trung' })).toBeVisible();
  await expect(page).toHaveTitle('Lồng Tiếng Việt');
  const nav = page.getByRole('navigation', { name: 'Trang giới thiệu' });
  await expect(nav.getByRole('link')).toHaveText(['Giới thiệu', 'Chức năng', 'Video demo']);
  await expect(page.getByText('Đăng kí ngay để nhận được 10 credit miễn phí!')).toBeVisible();

  const features = page.getByRole('heading', { level: 3 });
  await expect(features).toHaveText([
    'Tách lời thoại khỏi nhạc nền',
    'Dịch theo ngữ cảnh',
    'Giữ giọng từng nhân vật',
    'Khớp thời lượng',
    'Sửa phụ đề trước khi lồng',
    'Tải về đủ bộ',
  ]);
  await expect(page.getByText('Bảng giá')).toHaveCount(0);

  const demos = page.getByRole('list', { name: 'Chọn video demo' }).getByRole('button');
  await expect(demos).toHaveCount(4);
  await expect(demos.first()).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('heading', { level: 2, name: 'Lồng tiếng video đầu tiên của bạn' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Tham gia khảo sát giọng lồng tiếng' })).toHaveAttribute(
    'href',
    /^\/eval\/set_/,
  );
  // Không có lối vào khu quản trị.
  await expect(page.locator('a[href^="/admin"]')).toHaveCount(0);

  expect(api.calls).toEqual([]);
  expect(errors).toEqual([]);
});

test('video demo: phim lồng tiếng thật, chọn phim, chuyển Tiếng gốc đổi sang file gốc', async ({ page }) => {
  await mockApi(page, {});
  await page.goto('/');
  const player = page.getByRole('region', { name: /Trình phát video demo/ });
  const video = player.locator('video');

  await expect(player).toHaveAccessibleName('Trình phát video demo: Gladiator');
  await expect(video).toHaveAttribute('src', '/demo/gladiator.vi.mp4');
  await expect(video).toHaveAttribute('poster', '/demo/gladiator.jpg');

  await page.getByRole('button', { name: /A Few Good Men/ }).click();
  await expect(player).toHaveAccessibleName('Trình phát video demo: A Few Good Men');
  await expect(video).toHaveAttribute('src', '/demo/a-few-good-men.vi.mp4');
  await expect(player.getByText('Lồng tiếng Việt', { exact: true })).toBeVisible();

  await player.getByRole('button', { name: 'Tiếng gốc' }).click();
  await expect(player.getByRole('button', { name: 'Tiếng gốc' })).toHaveAttribute('aria-pressed', 'true');
  await expect(video).toHaveAttribute('src', '/demo/a-few-good-men.orig.mp4');
  await expect(player.getByText('Tiếng gốc · tiếng anh')).toBeVisible();

  // Cả hai bản và ảnh bìa đều được máy chủ web phục vụ.
  for (const path of ['/demo/a-few-good-men.vi.mp4', '/demo/a-few-good-men.orig.mp4', '/demo/a-few-good-men.jpg']) {
    const response = await page.request.get(path);
    expect(response.ok(), path).toBe(true);
  }
});

test('nút Đăng nhập trên thanh đầu trang mở /login; Dùng thử mở tab Tạo tài khoản', async ({ page }) => {
  await mockApi(page, {
    'GET /api/v1/auth/me': UNAUTHORIZED,
    'GET /api/v1/billing/packs': { body: PACKS },
  });
  await page.goto('/');
  await page.getByRole('banner').getByRole('link', { name: 'Đăng nhập' }).click();
  await expect(page).toHaveURL('/login');
  await expect(page.getByRole('heading', { level: 1, name: 'Chào mừng bạn trở lại' })).toBeVisible();

  await page.goto('/');
  await page.getByRole('main').getByRole('link', { name: 'Dùng thử', exact: true }).click();
  await expect(page).toHaveURL('/login?tab=signup');
  await expect(page.getByRole('heading', { level: 1, name: 'Tạo tài khoản miễn phí' })).toBeVisible();
});
