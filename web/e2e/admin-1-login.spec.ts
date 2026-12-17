import { expect, test } from '@playwright/test';

import { ADMIN_LOGIN_OK, ADMIN_ME, HEALTH_OK, SYSTEM_STATUS, adminStats } from './fixtures/admin1';
import { UNAUTHORIZED, errorBody, mockApi, type MockRoutes } from './mockApi';

/** /api giả lập cho /admin/login: chưa có phiên cho tới khi `signIn()`; trang đích /admin có số liệu. */
function loginRoutes(extra: MockRoutes = {}) {
  let session = false;
  const routes: MockRoutes = {
    'GET /api/v1/admin/auth/me': () => (session ? { body: ADMIN_ME } : UNAUTHORIZED),
    'GET /api/v1/health': HEALTH_OK,
    'GET /api/v1/admin/stats': { body: adminStats() },
    'GET /api/v1/system/status': { body: SYSTEM_STATUS },
    ...extra,
  };
  return { routes, signIn: () => (session = true) };
}

test('chưa có phiên quản trị: /admin chuyển sang /admin/login rồi đăng nhập xong quay lại', async ({ page }) => {
  const auth = loginRoutes();
  let body: unknown = null;
  const api = await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/admin/auth/login': (request) => {
      body = request.postDataJSON();
      auth.signIn();
      return { body: ADMIN_LOGIN_OK };
    },
  });
  await page.goto('/admin');
  await expect(page).toHaveURL('/admin/login?next=%2Fadmin');
  await expect(page.getByRole('heading', { level: 1, name: 'Đăng nhập khu quản trị' })).toBeVisible();
  await expect(page.getByText('Hệ thống sẵn sàng')).toBeVisible();
  await expect(page.getByText('Bạn cần email quản trị, mật khẩu và mã xác thực 6 số trên điện thoại.')).toBeVisible();

  await page.getByLabel('Email quản trị').fill('quantri@example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('QuanTri@2026');
  // Mã chỉ giữ chữ số, tối đa 6.
  await page.getByLabel('Mã xác thực 6 số').fill('204 816 99');
  await expect(page.getByLabel('Mã xác thực 6 số')).toHaveValue('204816');
  await expect(page.getByText('6/6 số')).toBeVisible();
  await page.getByRole('button', { name: 'Vào khu quản trị' }).click();

  await expect(page).toHaveURL('/admin');
  await expect(page.getByRole('heading', { level: 1, name: 'Tổng quan' })).toBeVisible();
  expect(body).toEqual({ email: 'quantri@example.com', password: 'QuanTri@2026', otp_code: '204816' });
  expect(api.unexpected).toEqual([]);
});

test('kiểm tra ô trước khi gửi: email, mật khẩu, mã thiếu số', async ({ page }) => {
  const auth = loginRoutes();
  const api = await mockApi(page, auth.routes);
  await page.goto('/admin/login');
  await page.getByRole('button', { name: 'Vào khu quản trị' }).click();
  await expect(page.getByText('Bạn nhập email quản trị để đăng nhập nhé.')).toBeVisible();
  await expect(page.getByText('Bạn nhập mật khẩu để đăng nhập nhé.')).toBeVisible();
  await expect(page.getByText('Bạn nhập mã xác thực 6 số trong ứng dụng trên điện thoại nhé.')).toBeVisible();

  await page.getByLabel('Email quản trị').fill('quantri@');
  await page.getByLabel('Mã xác thực 6 số').fill('2048');
  await page.getByRole('button', { name: 'Vào khu quản trị' }).click();
  await expect(page.getByText('Email này chưa đúng dạng, ví dụ: ten@example.com.')).toBeVisible();
  await expect(page.getByText('Mã còn thiếu 2 số, bạn nhập đủ 6 số nhé.')).toBeVisible();
  expect(api.calls).not.toContain('POST /api/v1/admin/auth/login');

  // Hai mục trợ giúp mở ngay tại chỗ.
  await page.getByRole('button', { name: 'Quên mật khẩu?' }).click();
  await expect(page.getByText('mật khẩu quản trị không được đặt lại qua email', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Không lấy được mã?' }).click();
  await expect(page.getByText('thiết lập lại mã xác thực cho tài khoản của bạn', { exact: false })).toBeVisible();
});

test('sai mật khẩu, sai mã rồi lần thứ 3 bị tạm dừng 1 phút; không lộ mã lỗi', async ({ page }) => {
  const auth = loginRoutes();
  let attempt = 0;
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/admin/auth/login': () => {
      attempt += 1;
      if (attempt === 1) return { status: 401, body: errorBody('INVALID_CREDENTIALS', 'Email hoặc mật khẩu chưa đúng') };
      if (attempt === 2) return { status: 401, body: errorBody('TOTP_INVALID', 'Mã sai') };
      return {
        status: 429,
        headers: { 'Retry-After': '60' },
        body: errorBody('RATE_LIMITED', 'Thử lại sau', { retry_after: 60 }),
      };
    },
  });
  await page.goto('/admin/login');
  await page.getByLabel('Email quản trị').fill('quantri@example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('QuanTri@2025');
  await page.getByLabel('Mã xác thực 6 số').fill('731592');
  const submit = page.getByRole('button', { name: 'Vào khu quản trị' });
  await submit.click();
  await expect(page.getByText('Email hoặc mật khẩu chưa đúng. Bạn kiểm tra lại rồi thử lần nữa.')).toBeVisible();
  await expect(page.getByText('Còn 2 lần thử. Sau 3 lần chưa đúng liên tiếp, đăng nhập tạm dừng 1 phút.')).toBeVisible();

  await submit.click();
  await expect(
    page.getByText('Mã xác thực chưa đúng hoặc đã hết hạn. Bạn nhập mã mới đang hiện trong ứng dụng nhé.'),
  ).toBeVisible();
  await expect(page.getByText('Còn 1 lần thử.', { exact: false })).toBeVisible();

  await submit.click();
  await expect(page.getByRole('alert').filter({ hasText: 'Bạn đợi một chút rồi thử lại nhé' })).toBeVisible();
  await expect(page.getByText(/Còn (60|59|58) giây/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Vào khu quản trị' })).toBeDisabled();
  await expect(page.getByLabel('Mã xác thực 6 số')).toHaveValue('');
  await expect(page.getByText(/INVALID_CREDENTIALS|TOTP_INVALID|RATE_LIMITED/)).toHaveCount(0);
});

test('tài khoản người dùng bị từ chối ở ô email, kèm lối về trang người dùng', async ({ page }) => {
  const auth = loginRoutes();
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/admin/auth/login': {
      status: 403,
      body: errorBody('FORBIDDEN', 'Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.', {
        reason: 'not_admin',
      }),
    },
  });
  await page.goto('/admin/login');
  await page.getByLabel('Email quản trị').fill('minhanh@example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('phimhay2026');
  await page.getByLabel('Mã xác thực 6 số').fill('204816');
  await page.getByRole('button', { name: 'Vào khu quản trị' }).click();
  const error = page.getByRole('alert').filter({ hasText: 'Email này là tài khoản người dùng' });
  await expect(error).toBeVisible();
  await expect(error.getByRole('link', { name: 'Về trang người dùng' })).toHaveAttribute('href', '/login');
});

test('đang đăng nhập bằng tài khoản người dùng (403): báo chưa có quyền thay vì chuyển trang', async ({ page }) => {
  await mockApi(page, {
    'GET /api/v1/admin/auth/me': { status: 403, body: errorBody('FORBIDDEN', 'Không có quyền') },
  });
  await page.goto('/admin/users');
  await expect(page).toHaveURL('/admin/users');
  await expect(page.getByRole('heading', { name: 'Bạn chưa có quyền vào khu quản trị' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Đăng nhập quản trị' })).toHaveAttribute(
    'href',
    '/admin/login?next=%2Fadmin%2Fusers',
  );
  await expect(page.getByRole('link', { name: 'Về trang người dùng' })).toHaveAttribute('href', '/home');
});

test('đã có phiên quản trị thì /admin/login vào thẳng trang trong ?next=', async ({ page }) => {
  await mockApi(page, {
    'GET /api/v1/admin/auth/me': { body: ADMIN_ME },
    'GET /api/v1/health': HEALTH_OK,
    'GET /api/v1/admin/stats': { body: adminStats() },
    'GET /api/v1/system/status': { body: SYSTEM_STATUS },
  });
  await page.goto('/admin/login?next=%2Fadmin');
  await expect(page).toHaveURL('/admin');
  await expect(page.getByRole('heading', { level: 1, name: 'Tổng quan' })).toBeVisible();
});
