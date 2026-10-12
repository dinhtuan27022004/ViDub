import { expect, test, type Page } from '@playwright/test';

import { BALANCE, ME, PACKS, UNAUTHORIZED, errorBody, mockApi, type MockRoutes } from './mockApi';

const LOGIN_RESPONSE = {
  user: { id: ME.id, email: ME.email, display_name: ME.display_name, role: 'user', status: 'active' },
  credits: ME.credits,
};

/** /api giả lập cho /login: chưa có phiên cho tới khi `signedIn()` được gọi; trang đích (/home) có số dư. */
function authRoutes(extra: MockRoutes = {}) {
  let session = false;
  const routes: MockRoutes = {
    'GET /api/v1/auth/me': () => (session ? { body: ME } : UNAUTHORIZED),
    'GET /api/v1/billing/packs': { body: PACKS },
    'GET /api/v1/credits/balance': { body: BALANCE },
    'GET /api/v1/me/dashboard': { status: 404, body: errorBody('NOT_FOUND') },
    'GET /api/v1/health': { body: { status: 'ok' } },
    ...extra,
  };
  return { routes, signedIn: () => (session = true) };
}

const loginForm = (page: Page) => page.locator('form');
const loginButton = (page: Page) => loginForm(page).getByRole('button', { name: 'Đăng nhập', exact: true });

test('đăng nhập đúng: gửi email, mật khẩu, ghi nhớ 7 ngày rồi vào Trang chủ', async ({ page }) => {
  const auth = authRoutes();
  let body: unknown = null;
  const api = await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/login': (request) => {
      body = request.postDataJSON();
      auth.signedIn();
      return { body: LOGIN_RESPONSE };
    },
  });
  await page.goto('/login');

  await expect(page.getByRole('heading', { level: 1, name: 'Chào mừng bạn trở lại' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Đăng nhập', pressed: true })).toBeVisible();
  await expect(page.getByLabel('Ghi nhớ tôi trên máy này trong 7 ngày')).toBeChecked();
  await expect(page.getByText('Tặng 10 credit')).toBeVisible();

  await page.getByLabel('Email').fill('minhanh@example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('phimhay2026');
  await page.getByRole('button', { name: 'Hiện mật khẩu' }).click();
  await expect(page.getByLabel('Mật khẩu', { exact: true })).toHaveAttribute('type', 'text');
  await loginButton(page).click();

  await expect(page).toHaveURL('/home');
  expect(body).toEqual({ email: 'minhanh@example.com', password: 'phimhay2026', remember_me: true });
  expect(api.calls).toContain('POST /api/v1/auth/login');
});

test('đăng nhập quay lại đúng trang trong ?next=', async ({ page }) => {
  const auth = authRoutes({ 'GET /api/v1/voices': { body: { items: [], page: 1, page_size: 20, total: 0 } } });
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/login': () => {
      auth.signedIn();
      return { body: LOGIN_RESPONSE };
    },
  });
  await page.goto('/login?next=%2Fvoices');
  await page.getByLabel('Email').fill('minhanh@example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('phimhay2026');
  await page.getByLabel('Ghi nhớ tôi trên máy này trong 7 ngày').uncheck();
  await expect(page.getByText('Bạn sẽ cần đăng nhập lại mỗi khi mở lại trình duyệt.', { exact: false })).toBeVisible();
  await page.getByLabel('Mật khẩu', { exact: true }).press('Enter');
  await expect(page).toHaveURL('/voices');
});

test('sai mật khẩu: báo câu chung, không lộ mã lỗi', async ({ page }) => {
  const auth = authRoutes();
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/login': {
      status: 401,
      body: errorBody('INVALID_CREDENTIALS', 'Email hoặc mật khẩu chưa đúng'),
    },
  });
  await page.goto('/login');

  // Kiểm tra trước khi gửi: ô trống, email sai dạng.
  await loginButton(page).click();
  await expect(page.getByText('Bạn nhập email để đăng nhập nhé.')).toBeVisible();
  await expect(page.getByText('Bạn nhập mật khẩu để đăng nhập nhé.')).toBeVisible();
  await page.getByLabel('Email').fill('minhanh@example');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('phimhay2025');
  await loginButton(page).click();
  await expect(page.getByText('Email này chưa đúng dạng, ví dụ: ten@example.com.')).toBeVisible();

  await page.getByLabel('Email').fill('minhanh@example.com');
  await loginButton(page).click();
  await expect(page.getByText('Email hoặc mật khẩu chưa đúng. Bạn kiểm tra lại rồi thử lần nữa.')).toBeVisible();
  await expect(page.getByText(/Mẹo: bạn để ý phím viết hoa/)).toBeVisible();
  await expect(page.getByLabel('Mật khẩu', { exact: true })).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByText('INVALID_CREDENTIALS')).toHaveCount(0);
  await expect(page).toHaveURL('/login');
  await expect(loginButton(page)).toBeEnabled();
});

test('sai 3 lần (429): nút Đăng nhập khoá, đếm ngược rồi tự mở lại', async ({ page }) => {
  const auth = authRoutes();
  let attempts = 0;
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/login': () => {
      attempts += 1;
      return {
        status: 429,
        headers: { 'Retry-After': '3' },
        body: errorBody('RATE_LIMITED', 'Bạn thử lại sau 3 giây.', { retry_after: 3 }),
      };
    },
  });
  await page.goto('/login');
  await page.getByLabel('Email').fill('minhanh@example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('phimhay2025');
  await loginButton(page).click();

  const banner = page.getByRole('alert').filter({ hasText: 'Bạn đợi một chút rồi thử lại nhé' });
  await expect(banner).toBeVisible();
  await expect(banner).toContainText('tạm dừng đăng nhập 3 giây');
  await expect(banner).toContainText(/Còn [1-3] giây/);
  await expect(loginButton(page)).toBeDisabled();
  await expect(page.getByText('Nút Đăng nhập tự mở lại khi hết 3 giây chờ.')).toBeVisible();
  await expect(page.getByText('RATE_LIMITED')).toHaveCount(0);

  await expect(loginButton(page)).toBeEnabled({ timeout: 6000 });
  await expect(banner).toHaveCount(0);
  await expect(page.getByText('Bạn có thể đăng nhập lại')).toBeVisible();
  expect(attempts).toBe(1);
});

test('tạo tài khoản: kiểm tra từng ô, gửi đúng trường, nhận 10 credit rồi vào Trang chủ', async ({ page }) => {
  const auth = authRoutes();
  let body: unknown = null;
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/register': (request) => {
      body = request.postDataJSON();
      auth.signedIn();
      return {
        status: 201,
        body: { ...ME, credits: { balance: 10, held: 0, low_balance: false }, email_verified: undefined },
      };
    },
  });
  await page.goto('/login');
  await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Tạo tài khoản miễn phí' })).toBeVisible();

  const form = page.locator('form');
  await form.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
  await expect(page.getByText('Bạn nhập tên để hiện trên tài khoản nhé.')).toBeVisible();
  await expect(page.getByText('Bạn nhập email để tạo tài khoản nhé.')).toBeVisible();
  await expect(page.getByText('Mật khẩu cần ít nhất 8 ký tự.')).toBeVisible();
  await expect(page.getByText('Bạn cần đồng ý với điều khoản.')).toBeVisible();

  await page.getByLabel('Tên của bạn').fill('Minh Anh');
  await page.getByLabel('Email').fill('minhanh@example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('abc');
  await expect(page.getByText('Còn ngắn')).toBeVisible();
  await page.getByLabel('Mật khẩu', { exact: true }).fill('phimhay2026');
  await expect(page.getByText('Dùng được')).toBeVisible();
  await page.getByLabel('Tôi đồng ý với điều khoản sử dụng').check();
  await expect(
    page.getByText('Sau khi tạo, bạn vào thẳng trang lồng tiếng với 10 credit trong tài khoản.'),
  ).toBeVisible();
  await form.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();

  await expect(page).toHaveURL('/home');
  expect(body).toEqual({
    email: 'minhanh@example.com',
    password: 'phimhay2026',
    display_name: 'Minh Anh',
    accept_terms: true,
  });
});

test('tạo tài khoản bằng email đã có: báo và gợi ý đăng nhập bằng email đó', async ({ page }) => {
  const auth = authRoutes();
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/register': { status: 409, body: errorBody('EMAIL_TAKEN', 'Email đã có tài khoản') },
  });
  await page.goto('/login?tab=signup');
  await page.getByLabel('Tên của bạn').fill('Minh Anh');
  await page.getByLabel('Email').fill('MinhAnh@Example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('phimhay2026');
  await page.getByLabel('Tôi đồng ý với điều khoản sử dụng').check();
  await page.locator('form').getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();

  await expect(page.getByText('Email này đã có tài khoản.')).toBeVisible();
  await expect(page.getByText('Có thể bạn đã đăng ký trước đây.')).toBeVisible();
  await expect(page.getByText('EMAIL_TAKEN')).toHaveCount(0);
  await page.getByRole('button', { name: 'Đăng nhập bằng email này' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Chào mừng bạn trở lại' })).toBeVisible();
  await expect(page.getByLabel('Email')).toHaveValue('MinhAnh@Example.com');
});

test('mật khẩu bị máy chủ từ chối (422 WEAK_PASSWORD) thì báo ngay dưới ô', async ({ page }) => {
  const auth = authRoutes();
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/register': { status: 422, body: errorBody('WEAK_PASSWORD', 'Mật khẩu yếu') },
  });
  await page.goto('/login?tab=signup');
  await page.getByLabel('Tên của bạn').fill('Minh Anh');
  await page.getByLabel('Email').fill('minhanh@example.com');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('minhanh@example.com');
  await page.getByLabel('Tôi đồng ý với điều khoản sử dụng').check();
  await page.locator('form').getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
  await expect(page.getByText('Mật khẩu cần khác email của bạn.')).toBeVisible();
});

test('quên mật khẩu: gửi link, gửi lại, dùng email khác', async ({ page }) => {
  const auth = authRoutes();
  const sent: unknown[] = [];
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/password-reset/request': (request) => {
      sent.push(request.postDataJSON());
      return { status: 202, body: { message: 'Nếu email này có tài khoản, bạn sẽ nhận được thư trong vài phút.' } };
    },
  });
  await page.goto('/login');
  await page.getByLabel('Email').fill('minhanh@example.com');
  await page.getByRole('button', { name: 'Quên mật khẩu?' }).click();

  await expect(page.getByRole('heading', { level: 1, name: 'Đặt lại mật khẩu' })).toBeVisible();
  await expect(page.getByLabel('Email của bạn')).toHaveValue('minhanh@example.com');
  await expect(page.getByText('Link đặt lại mật khẩu dùng được trong 30 phút.')).toBeVisible();
  await page.getByRole('button', { name: 'Gửi link đặt lại mật khẩu' }).click();

  await expect(page.getByRole('heading', { level: 1, name: 'Bạn kiểm tra email nhé' })).toBeVisible();
  await expect(page.getByText('Đã gửi link tới minhanh@example.com')).toBeVisible();
  await page.getByRole('button', { name: 'Gửi lại link' }).click();
  await expect(page.getByText('Đã gửi lại một link mới. Link cũ không còn dùng được.')).toBeVisible();
  expect(sent).toEqual([{ email: 'minhanh@example.com' }, { email: 'minhanh@example.com' }]);

  await page.getByRole('button', { name: 'Dùng email khác' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Đặt lại mật khẩu' })).toBeVisible();
  await page.getByRole('button', { name: 'Quay lại đăng nhập' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Chào mừng bạn trở lại' })).toBeVisible();
});

test('link đặt mật khẩu mới trong thư: đặt xong quay về đăng nhập; link hết hạn thì mời gửi link mới', async ({
  page,
}) => {
  const auth = authRoutes();
  let body: unknown = null;
  let expired = false;
  await mockApi(page, {
    ...auth.routes,
    'POST /api/v1/auth/password-reset/confirm': (request) => {
      body = request.postDataJSON();
      return expired ? { status: 410, body: errorBody('TOKEN_INVALID') } : { status: 204 };
    },
  });
  await page.goto('/login?reset=tok_abc123');
  await expect(page.getByRole('heading', { level: 1, name: 'Đặt mật khẩu mới' })).toBeVisible();
  await page.getByRole('textbox', { name: 'Mật khẩu mới' }).fill('phimhay2027!');
  await page.getByRole('button', { name: 'Lưu mật khẩu mới' }).click();
  await expect(page.getByText('Đã đặt mật khẩu mới')).toBeVisible();
  await expect(page).toHaveURL('/login');
  expect(body).toEqual({ token: 'tok_abc123', new_password: 'phimhay2027!' });

  expired = true;
  await page.goto('/login?reset=tok_old');
  await page.getByRole('textbox', { name: 'Mật khẩu mới' }).fill('phimhay2027!');
  await page.getByRole('button', { name: 'Lưu mật khẩu mới' }).click();
  await expect(page.getByText('Link đặt lại mật khẩu đã hết hạn')).toBeVisible();
  await page.getByRole('button', { name: 'Gửi link mới' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Đặt lại mật khẩu' })).toBeVisible();
});

test('đã đăng nhập mà mở /login thì vào thẳng Trang chủ', async ({ page }) => {
  const auth = authRoutes();
  auth.signedIn();
  await mockApi(page, auth.routes);
  await page.goto('/login');
  await expect(page).toHaveURL('/home');
});
