import { expect, test, type Request } from '@playwright/test';

import { BALANCE, errorBody, mockApi } from './mockApi';
import {
  CAPABILITIES,
  DASHBOARD,
  INVOICE,
  LEDGER_ITEMS,
  ledgerPage,
  ORDER_FAILED,
  ORDER_PENDING,
  ORDER_SUCCEEDED,
  PACKS,
  USER_BASE,
} from './fixtures/voicesCreditsMos';

/** GET /credits/ledger theo category, page, page_size như máy chủ. */
function ledgerHandler(items: typeof LEDGER_ITEMS, seen?: string[]) {
  return (req: Request) => {
    const url = new URL(req.url());
    seen?.push(url.search);
    const category = url.searchParams.get('category');
    const page = Number(url.searchParams.get('page') ?? '1');
    const size = Number(url.searchParams.get('page_size') ?? '20');
    const filtered = category ? items.filter((i) => i.category === category) : items;
    return { body: ledgerPage(filtered.slice((page - 1) * size, page * size), page, size, filtered.length) };
  };
}

function routes(extra: Record<string, unknown> = {}) {
  return {
    ...USER_BASE,
    'GET /api/v1/credits/ledger': ledgerHandler(LEDGER_ITEMS),
    'GET /api/v1/billing/packs': { body: PACKS },
    'GET /api/v1/me/dashboard': { body: DASHBOARD },
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    ...extra,
  } as Parameters<typeof mockApi>[1];
}

test('tab Số dư: số dư, phần giữ tạm, tổng nạp và dùng, cách tính', async ({ page }) => {
  const api = await mockApi(page, routes());
  await page.goto('/credits');
  await expect(page.getByRole('heading', { level: 1, name: 'Credit và thanh toán' })).toBeVisible();
  await expect(page.getByRole('tab', { name: 'Số dư' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('tab', { name: /Lịch sử/ })).toContainText('14');
  await expect(page.getByText('Đủ lồng khoảng 12 phút video.')).toBeVisible();
  await expect(page.getByText('Đang giữ tạm 5 credit cho 2 video chưa xong. Credit không hết hạn.')).toBeVisible();
  await expect(page.getByText('40 đã nạp − 23 đã dùng − 5 đang giữ tạm = 12 credit bạn dùng được.')).toBeVisible();
  await expect(page.getByText('Gồm 10 credit tặng khi đăng ký')).toBeVisible();
  await expect(
    page.getByText('Đã hoàn lại 9 credit cho 3 video gặp sự cố hoặc bị huỷ, nên phần này không tính vào số đã dùng.'),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Xem credit đang giữ tạm cho 2 video' }).click();
  await expect(page.getByText('Lồng tiếng “Phỏng vấn tiếng Anh”')).toBeVisible();
  await expect(page.getByText('Đang giữ tạm 3 credit')).toBeVisible();
  await expect(page.getByText('Video dài 5:12 cần 6 credit.', { exact: false })).toBeVisible();
  await expect(page.getByText('Clip tiếng Anh 03 · 1:35')).toBeVisible();
  // Không có banner số dư sắp hết khi low_balance false.
  await expect(page.getByText('Số dư sắp hết')).toHaveCount(0);
  expect(api.unexpected).toEqual([]);
});

test('số dư thấp: banner dẫn sang Nạp credit', async ({ page }) => {
  await mockApi(
    page,
    routes({
      'GET /api/v1/credits/balance': { body: { ...BALANCE, balance: 2, held: 15, minutes_available: 2, low_balance: true } },
    }),
  );
  await page.goto('/credits');
  await expect(page.getByText('Số dư sắp hết')).toBeVisible();
  await expect(
    page.getByText('Bạn còn 2 credit, chỉ đủ lồng khoảng 2 phút video. Bạn nạp thêm để lồng video tiếp theo nhé.'),
  ).toBeVisible();
  await expect(page.getByText('Chưa đủ cho một video dài 1:35 như “Clip tiếng Anh 03”, video đó cần 2 credit.')).toHaveCount(0);
  await expect(page.getByText('Chưa đủ cho một video dài 5:12 như “Phim mẫu 01”, video đó cần 6 credit.')).toBeVisible();
  await page.getByRole('button', { name: 'Chọn gói credit' }).click();
  await expect(page).toHaveURL(/\/credits\?tab=topup$/);
  await expect(page.getByRole('group', { name: 'Các gói credit' })).toBeVisible();
});

test('nạp credit bằng thanh toán thử: chọn gói, quét QR, xác nhận, tải hoá đơn', async ({ page }) => {
  let orderBody: unknown = null;
  let idemKey: string | undefined;
  let confirmBody: unknown = null;
  let balance = BALANCE;
  const api = await mockApi(
    page,
    routes({
      'GET /api/v1/credits/balance': () => ({ body: balance }),
      'POST /api/v1/billing/orders': (req: Request) => {
        orderBody = req.postDataJSON();
        idemKey = req.headers()['idempotency-key'];
        return { status: 201, body: ORDER_PENDING, headers: { Location: '/api/v1/billing/orders/ord_3x7m2k9q' } };
      },
      'POST /api/v1/billing/orders/ord_3x7m2k9q/confirm': (req: Request) => {
        confirmBody = req.postDataJSON();
        balance = { ...BALANCE, balance: 112, minutes_available: 112 };
        return { body: ORDER_SUCCEEDED };
      },
      'GET /api/v1/billing/orders/ord_3x7m2k9q/invoice': (req: Request) => {
        const format = new URL(req.url()).searchParams.get('format');
        if (format === 'html') {
          return {
            raw: '<!doctype html><title>HĐ-10567</title><p>Hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế</p>',
            headers: { 'Content-Type': 'text/html; charset=utf-8' },
          };
        }
        return { body: { ...INVOICE, invoice_no: 'HĐ-10567', order_id: 'ord_3x7m2k9q', code: 'GD-10567' } };
      },
    }),
  );
  await page.goto('/credits?tab=topup');
  await expect(page.getByText('Bạn chưa chọn gói nào')).toBeVisible();
  await expect(page.getByText('3.300đ / credit · Khoảng 30 phút video')).toBeVisible();
  await expect(page.getByText('Khoảng 2.500đ / credit · Khoảng 300 phút video')).toBeVisible();
  await expect(page.getByText('Tiết kiệm 15%')).toBeVisible();

  await page.getByRole('button', { name: /Chọn gói này\s*: Gói Phổ biến/ }).click();
  await expect(page.getByText('Số dư sau khi nạp')).toBeVisible();
  await expect(page.getByText('112 credit')).toBeVisible();
  await expect(page.getByRole('button', { name: /Quét mã QR ngân hàng/ })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'Tiếp tục thanh toán 279.000đ' }).click();

  await expect(page.getByRole('img', { name: 'Mã QR minh hoạ để thanh toán 279.000đ cho đơn GD-10567' })).toBeVisible();
  await expect(page.getByText('Mã QR minh hoạ · có hiệu lực trong 15 phút')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sao chép nội dung chuyển khoản GD10567' })).toBeVisible();
  await expect(page.getByText('Thanh toán thử: đây là bản mẫu, không có tiền thật được chuyển.')).toBeVisible();
  expect(orderBody).toEqual({ pack_id: 'pack_3p5r7t9v', method: 'bank_qr' });
  expect(idemKey).toMatch(/.{8,}/);

  await page.getByRole('button', { name: 'Tôi đã thanh toán' }).click();
  await expect(page.getByText('Đang chờ xác nhận thanh toán')).toBeVisible();
  await expect(page.getByText('Đã cộng 100 credit')).toBeVisible();
  await expect(page.getByText('Số dư mới của bạn là 112 credit.', { exact: false })).toBeVisible();
  await expect(page.getByText('HĐ-10567')).toBeVisible();
  expect(confirmBody).toEqual({ outcome: 'succeeded' });
  // Chip số dư trên thanh trên cùng cập nhật.
  await expect(page.getByRole('link', { name: 'Số dư 112 credit. Nạp credit' })).toBeVisible();

  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Tải hoá đơn HĐ-10567' }).click();
  expect((await download).suggestedFilename()).toBe('hoa-don-HD-10567.html');
  await expect(
    page.getByText('Đã tải hoá đơn HĐ-10567 về máy của bạn. Đây là hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế.'),
  ).toBeVisible();

  await page.getByRole('button', { name: 'Mua thêm gói khác' }).click();
  await expect(page.getByText('Bạn chưa chọn gói nào')).toBeVisible();
  expect(api.unexpected).toEqual([]);
});

test('thanh toán chưa thành công: thẻ báo lỗi, banner ở tab khác, thử lại tạo đơn mới', async ({ page }) => {
  let orders = 0;
  const api = await mockApi(
    page,
    routes({
      'POST /api/v1/billing/orders': () => {
        orders += 1;
        return {
          status: 201,
          body: {
            ...ORDER_PENDING,
            pack: { id: 'pack_2d4f6h8k', name: 'Gói Dùng thử' },
            credits: 30,
            amount_vnd: 99000,
            method: 'card',
            next_action: null,
          },
        };
      },
      'POST /api/v1/billing/orders/ord_3x7m2k9q/confirm': {
        body: { ...ORDER_FAILED, credits: 30, amount_vnd: 99000, method: 'card' },
      },
    }),
  );
  await page.goto('/credits?tab=topup');
  await page.getByRole('button', { name: /Chọn gói này\s*: Gói Dùng thử/ }).click();
  await page.getByRole('button', { name: /Thẻ quốc tế/ }).click();
  await page.getByRole('button', { name: 'Tiếp tục thanh toán 99.000đ' }).click();
  await expect(page.getByText('Trang nhập thẻ (bản mẫu)')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Thanh toán thử 99.000đ' })).toBeVisible();
  await page.getByRole('button', { name: 'Giả lập thanh toán thất bại' }).click();
  await expect(page.getByRole('heading', { name: 'Thanh toán chưa thành công' })).toBeVisible();
  await expect(page.getByText('Gói Dùng thử · 99.000đ. Số dư của bạn vẫn là 12 credit.')).toBeVisible();

  await page.getByRole('tab', { name: 'Số dư' }).click();
  await expect(page.getByText('Bạn chưa bị trừ tiền, số dư vẫn là 12 credit.', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Thử lại hoặc chọn cách thanh toán khác' }).click();
  await page.getByRole('button', { name: 'Thử lại', exact: true }).click();
  await expect(page.getByText('Trang nhập thẻ (bản mẫu)')).toBeVisible();
  expect(orders).toBe(2);
  expect(api.unexpected).toEqual([]);
});

test('đơn hết hạn: báo bằng lời và quay về chọn gói', async ({ page }) => {
  await mockApi(
    page,
    routes({
      'POST /api/v1/billing/orders': { status: 201, body: ORDER_PENDING },
      'POST /api/v1/billing/orders/ord_3x7m2k9q/confirm': { status: 410, body: errorBody('ORDER_EXPIRED', 'Đơn quá hạn') },
    }),
  );
  await page.goto('/credits?tab=topup');
  await page.getByRole('button', { name: /Chọn gói này\s*: Gói Phổ biến/ }).click();
  await page.getByRole('button', { name: 'Tiếp tục thanh toán 279.000đ' }).click();
  await page.getByRole('button', { name: 'Tôi đã thanh toán' }).click();
  await expect(page.getByText('Đơn đã hết hạn thanh toán')).toBeVisible();
  await expect(page.getByText('Bạn chưa chọn gói nào')).toBeVisible();
  await expect(page.getByText('ORDER_EXPIRED')).toHaveCount(0);
});

test('tab Lịch sử: lọc theo loại, phân trang, tải hoá đơn của dòng mua gói', async ({ page }) => {
  const seen: string[] = [];
  const api = await mockApi(
    page,
    routes({
      'GET /api/v1/credits/ledger': ledgerHandler(LEDGER_ITEMS, seen),
      'GET /api/v1/billing/orders/ord_8c4v6b2n/invoice': (req: Request) =>
        new URL(req.url()).searchParams.get('format') === 'html'
          ? { raw: '<!doctype html><title>HĐ-10507</title>', headers: { 'Content-Type': 'text/html; charset=utf-8' } }
          : { body: INVOICE },
    }),
  );
  await page.goto('/credits');
  await page.getByRole('button', { name: 'Xem lịch sử credit' }).click();
  await expect(page).toHaveURL(/tab=history/);
  await expect(page.getByText('14 lần nạp, sử dụng và hoàn credit. Số dư hiện tại: 12 credit.')).toBeVisible();
  const table = page.getByRole('table', { name: 'Lịch sử credit' });
  await expect(table.getByRole('row')).toHaveCount(11);
  await expect(page.getByText('Dòng 1 đến 10 trong 14 dòng')).toBeVisible();
  await expect(table.getByText('Bản 3')).toBeVisible();
  await page.getByRole('button', { name: 'Trang sau' }).click();
  await expect(page.getByText('Dòng 11 đến 14 trong 14 dòng')).toBeVisible();

  const filters = page.getByRole('group', { name: 'Lọc lịch sử credit' });
  await filters.getByRole('button', { name: /^Hoàn/ }).click();
  await expect(filters.getByRole('button', { name: /^Hoàn/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(
    page.getByText('3 lần hoàn, tổng cộng +9 credit. Credit được hoàn tự động khi video gặp sự cố hoặc bị huỷ.'),
  ).toBeVisible();
  await expect(table.getByRole('row')).toHaveCount(4);
  expect(seen.some((q) => q.includes('category=refund') && q.includes('page=1'))).toBe(true);

  await filters.getByRole('button', { name: /^Nạp/ }).click();
  const download = page.waitForEvent('download');
  await table.getByRole('button', { name: 'Tải hoá đơn: Mua Gói Dùng thử' }).click();
  expect((await download).suggestedFilename()).toBe('hoa-don-HD-10507.html');
  await expect(page.getByText('Đã tải hoá đơn HĐ-10507 về máy của bạn.', { exact: false })).toBeVisible();
  expect(api.unexpected).toEqual([]);
});
