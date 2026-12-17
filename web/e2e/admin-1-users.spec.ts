import { expect, test, type Page, type Request } from '@playwright/test';

import {
  ADMIN_ME,
  HEALTH_OK,
  HOANG_LONG,
  MINH_ANH,
  MINH_ANH_JOBS,
  MINH_ANH_LEDGER,
  MINH_ANH_TRANSACTIONS,
  adminStats,
  minhAnhDetail,
  usersPage,
} from './fixtures/admin1';
import { errorBody, mockApi, type MockRoutes } from './mockApi';

const DETAIL_PATH = `/api/v1/admin/users/${MINH_ANH.id}`;

function query(request: Request) {
  return new URL(request.url()).searchParams;
}

interface UsersState {
  balance: number;
  status: 'active' | 'locked';
  userQueries: string[];
  ledgerQueries: string[];
  adjustRequests: { body: unknown; key: string | undefined }[];
  lockBodies: unknown[];
}

async function mockUsers(page: Page, extra: MockRoutes = {}) {
  const state: UsersState = {
    balance: 12,
    status: 'active',
    userQueries: [],
    ledgerQueries: [],
    adjustRequests: [],
    lockBodies: [],
  };
  const detail = () => {
    const body = minhAnhDetail(state.balance, state.balance - 12);
    if (state.status === 'locked') {
      return {
        ...body,
        user: {
          ...body.user,
          status: 'locked',
          lock: {
            locked_at: '2026-10-08T03:02:11Z',
            reason: 'Kiểm tra giao dịch bất thường',
            locked_by: { id: 'usr_9q2w7e4r', display_name: 'Quản trị viên' },
          },
        },
      };
    }
    return body;
  };
  const api = await mockApi(page, {
    'GET /api/v1/admin/auth/me': { body: ADMIN_ME },
    'GET /api/v1/health': HEALTH_OK,
    'GET /api/v1/admin/stats': { body: adminStats() },
    'GET /api/v1/admin/users': (request) => {
      const q = query(request);
      state.userQueries.push(q.toString());
      if (q.get('page_size') === '1') {
        const status = q.get('status');
        return { body: usersPage([], status === 'active' ? 241 : status === 'locked' ? 7 : 248, 1, 1) };
      }
      const search = q.get('q');
      if (search === 'khongco') return { body: usersPage([], 0) };
      if (search === 'minh') return { body: usersPage([MINH_ANH], 1) };
      if (q.get('status') === 'locked') return { body: usersPage([HOANG_LONG], 7) };
      return { body: usersPage([MINH_ANH, HOANG_LONG], 248) };
    },
    [`GET ${DETAIL_PATH}`]: () => ({ body: detail() }),
    [`GET ${DETAIL_PATH}/ledger`]: (request) => {
      const q = query(request);
      state.ledgerQueries.push(q.toString());
      const category = q.get('category');
      const items = category ? MINH_ANH_LEDGER.items.filter((i) => i.category === category) : MINH_ANH_LEDGER.items;
      return { body: { ...MINH_ANH_LEDGER, items, total: items.length } };
    },
    'GET /api/v1/admin/jobs': { body: MINH_ANH_JOBS },
    'GET /api/v1/admin/billing/transactions': { body: MINH_ANH_TRANSACTIONS },
    [`POST ${DETAIL_PATH}/credits`]: (request) => {
      const body = request.postDataJSON() as { amount: number; reason: string };
      state.adjustRequests.push({ body, key: request.headers()['idempotency-key'] });
      const before = state.balance;
      state.balance += body.amount;
      return {
        status: 201,
        body: {
          entry: {
            id: 'led_5w7y9a2c',
            type: 'adjust',
            amount: body.amount,
            balance_after: state.balance,
            reason: body.reason,
            actor: { id: 'usr_9q2w7e4r', display_name: 'Quản trị viên' },
          },
          user_id: MINH_ANH.id,
          balance_before: before,
          balance: state.balance,
        },
      };
    },
    [`POST ${DETAIL_PATH}/lock`]: (request) => {
      state.lockBodies.push(request.postDataJSON());
      state.status = 'locked';
      return { body: { id: MINH_ANH.id, status: 'locked', lock: detail().user.lock, balance: state.balance } };
    },
    ...extra,
  });
  return { api, state };
}

test('danh sách: ô số liệu, bảng, tìm theo tên gửi q và câu chân bảng', async ({ page }) => {
  const { api, state } = await mockUsers(page);
  await page.goto('/admin/users');
  await expect(page.getByRole('heading', { level: 1, name: 'Người dùng' })).toBeVisible();
  await expect(page.getByText('+31 người mới tuần này')).toBeVisible();
  await expect(page.getByText('241', { exact: true }).first()).toBeVisible();

  const table = page.getByRole('table', { name: 'Người dùng' });
  await expect(table.getByRole('row')).toHaveCount(3);
  await expect(table.getByRole('row').nth(1)).toContainText('Minh Anh');
  await expect(table.getByRole('row').nth(1)).toContainText('Giữ tạm 5 credit');
  await expect(table.getByRole('row').nth(2)).toContainText('Đã khoá');
  await expect(
    page.getByText('Đang hiện 2 trong 248 người dùng, sắp xếp theo hoạt động gần đây.', { exact: false }),
  ).toBeVisible();

  await page.getByLabel('Tìm theo tên hoặc email').fill('minh');
  await expect(page).toHaveURL('/admin/users?q=minh');
  await expect(table.getByRole('row')).toHaveCount(2);
  await expect(page.getByText('Tìm thấy 1 người khớp với “minh”, sắp xếp theo hoạt động gần đây.')).toBeVisible();
  expect(state.userQueries.some((q) => q.includes('q=minh'))).toBe(true);

  await page.getByLabel('Sắp xếp').selectOption('balance');
  await expect(page).toHaveURL('/admin/users?q=minh&sort=balance');

  await page.getByLabel('Tìm theo tên hoặc email').fill('khongco');
  await expect(page.getByRole('heading', { name: 'Không tìm thấy ai khớp với “khongco”' })).toBeVisible();
  await page.getByRole('button', { name: 'Xoá tìm kiếm' }).click();
  await expect(page.getByLabel('Tìm theo tên hoặc email')).toHaveValue('');
  await expect(table.getByRole('row')).toHaveCount(3);
  expect(api.unexpected).toEqual([]);
});

test('chi tiết: số dư, điều chỉnh credit có bước xem lại và Idempotency-Key', async ({ page }) => {
  const { state } = await mockUsers(page);
  await page.goto('/admin/users');
  await page.getByRole('button', { name: 'Xem chi tiết Minh Anh' }).click();
  await expect(page).toHaveURL(`/admin/users?user=${MINH_ANH.id}`);
  await expect(page.getByRole('heading', { level: 2, name: 'Minh Anh' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Gửi email' })).toHaveAttribute('href', 'mailto:minhanh@example.com');

  const balance = page.getByRole('region', { name: 'Số dư của Minh Anh' });
  await expect(balance.getByText('12', { exact: true })).toBeVisible();
  await expect(balance.getByText('Đang giữ tạm 5 credit cho 2 video chưa xong.')).toBeVisible();
  await expect(balance.getByText('10 tặng khi đăng ký, 30 mua')).toBeVisible();
  await expect(balance.getByText('Gói Dùng thử · 99.000đ')).toBeVisible();
  await expect(balance.getByText(/Quét mã QR ngân hàng · .* · Mã GD-10507/)).toBeVisible();

  await page.getByRole('tab', { name: 'Điều chỉnh credit' }).click();
  await expect(page).toHaveURL(`/admin/users?user=${MINH_ANH.id}&tab=dieu_chinh`);
  await page.getByLabel('Số credit').fill('501');
  await expect(page.getByText('Mỗi lần chỉ điều chỉnh tối đa 500 credit.')).toBeVisible();
  await page.getByLabel('Số credit').fill('5');
  await expect(page.getByText('12 → 17 credit')).toBeVisible();
  await page.getByRole('button', { name: 'Xem lại trước khi lưu' }).click();
  await expect(page.getByText('Ghi lý do để người dùng và cả nhóm hiểu vì sao số dư thay đổi.')).toBeVisible();
  await page.getByRole('button', { name: 'Bù cho video gặp sự cố' }).click();
  await page.getByRole('button', { name: 'Xem lại trước khi lưu' }).click();

  const confirm = page.getByRole('alertdialog', { name: 'Cộng 5 credit cho Minh Anh?' });
  await expect(confirm).toBeVisible();
  await expect(confirm.getByText('Số dư sẽ đổi từ 12 thành 17 credit.', { exact: false })).toBeVisible();
  await expect(confirm.getByText('Lý do: “Bù cho video gặp sự cố”')).toBeVisible();
  expect(state.adjustRequests).toHaveLength(0);
  await confirm.getByRole('button', { name: 'Lưu điều chỉnh' }).click();

  await expect(page.getByText('Đã cộng 5 credit cho Minh Anh. Số dư mới: 17 credit.')).toBeVisible();
  expect(state.adjustRequests).toHaveLength(1);
  expect(state.adjustRequests[0]?.body).toEqual({ amount: 5, reason: 'Bù cho video gặp sự cố' });
  expect(state.adjustRequests[0]?.key?.length ?? 0).toBeGreaterThanOrEqual(8);
  await expect(page.getByText('12 credit, chưa đổi')).toHaveCount(0);
  await expect(page.getByText('17 credit, chưa đổi')).toBeVisible();
});

test('trừ quá số dư: máy chủ trả 422 thì báo ở ô số credit', async ({ page }) => {
  await mockUsers(page, {
    [`POST ${DETAIL_PATH}/credits`]: {
      status: 422,
      body: errorBody('ADJUSTMENT_EXCEEDS_BALANCE', 'Trừ nhiều hơn số dư', { balance: 7 }),
    },
  });
  await page.goto(`/admin/users?user=${MINH_ANH.id}&tab=dieu_chinh`);
  await page.getByRole('button', { name: 'Trừ credit' }).click();
  await page.getByLabel('Số credit').fill('10');
  await page.getByRole('textbox', { name: /^Lý do/ }).fill('Thu lại credit tặng nhầm');
  await page.getByRole('button', { name: 'Xem lại trước khi lưu' }).click();
  await page.getByRole('button', { name: 'Lưu điều chỉnh' }).click();
  await expect(page.getByText('Chỉ trừ được tối đa 7 credit, bằng số dư hiện có.')).toBeVisible();
  await expect(page.getByText('ADJUSTMENT_EXCEEDS_BALANCE')).toHaveCount(0);
});

test('lịch sử credit dùng bảng chung, lọc theo loại; video chỉ đọc', async ({ page }) => {
  const { state } = await mockUsers(page);
  await page.goto(`/admin/users?user=${MINH_ANH.id}&tab=lich_su`);
  const ledger = page.getByRole('table', { name: 'Lịch sử credit của Minh Anh' });
  await expect(ledger.getByRole('row')).toHaveCount(4);
  await expect(ledger.getByText('Hoàn credit “Trailer ngắn”: Người dùng đã huỷ video')).toBeVisible();
  await expect(ledger.getByText('Đang giữ tạm')).toBeVisible();
  await page.getByRole('radiogroup', { name: 'Lọc lịch sử credit' }).getByText('Hoàn', { exact: true }).click();
  await expect(ledger.getByRole('row')).toHaveCount(3);
  expect(state.ledgerQueries.some((q) => q.includes('category=refund'))).toBe(true);

  await page.getByRole('tab', { name: 'Video' }).click();
  const videos = page.getByRole('list', { name: 'Video của Minh Anh' });
  await expect(videos.getByRole('listitem')).toHaveCount(2);
  await expect(videos.getByText('Chưa lồng được giọng cho một nhân vật')).toBeVisible();
  await expect(videos.getByText('Đã hoàn 5 credit')).toBeVisible();
  await expect(videos.getByText('18 credit')).toBeVisible();
  await expect(videos.getByRole('link')).toHaveCount(0);
  await expect(page.getByText('TTS_FAILED', { exact: false })).toBeHidden();
});

test('khoá tài khoản: lý do bắt buộc ít nhất 10 ký tự, xong thì hiện banner đang bị khoá', async ({ page }) => {
  const { state } = await mockUsers(page);
  await page.goto(`/admin/users?user=${MINH_ANH.id}&tab=trang_thai`);
  await expect(page.getByText('Minh Anh đăng nhập và lồng tiếng bình thường.')).toBeVisible();
  await page.getByRole('button', { name: 'Khoá tài khoản' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Khoá tài khoản của Minh Anh?' });
  await dialog.getByLabel(/Lý do khoá/).fill('Nghi ngờ');
  await dialog.getByRole('button', { name: 'Khoá tài khoản' }).click();
  await expect(dialog.getByText('Lý do hơi ngắn, bạn ghi rõ hơn một chút (ít nhất 10 ký tự).')).toBeVisible();
  expect(state.lockBodies).toHaveLength(0);

  await dialog.getByLabel(/Lý do khoá/).fill('Kiểm tra giao dịch bất thường');
  await dialog.getByRole('button', { name: 'Khoá tài khoản' }).click();
  await expect(
    page.getByText('Đã khoá tài khoản của Minh Anh. Người này không đăng nhập được cho tới khi bạn mở khoá.'),
  ).toBeVisible();
  expect(state.lockBodies).toEqual([{ reason: 'Kiểm tra giao dịch bất thường' }]);
  await expect(page.getByText('Tài khoản này đang bị khoá')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Mở khoá tài khoản' })).toBeVisible();
});

test('người dùng không tồn tại: báo không tìm thấy và về danh sách', async ({ page }) => {
  await mockUsers(page, {
    'GET /api/v1/admin/users/usr_khongco': { status: 404, body: errorBody('USER_NOT_FOUND', 'Không có') },
  });
  await page.goto('/admin/users?user=usr_khongco');
  await expect(page.getByRole('heading', { name: 'Không tìm thấy người dùng này' })).toBeVisible();
  await page.getByRole('button', { name: 'Về danh sách' }).click();
  await expect(page).toHaveURL('/admin/users');
  await expect(page.getByRole('table', { name: 'Người dùng' })).toBeVisible();
});
