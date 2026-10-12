import { expect, test } from '@playwright/test';

import { billingRoutes, PRICING } from './fixtures/admin2';
import { errorBody, mockApi } from './mockApi';

test.use({ timezoneId: 'Asia/Ho_Chi_Minh' });

test('Tổng quan: banner thanh toán thử, bốn ô số liệu và doanh thu theo gói', async ({ page }) => {
  const mock = await mockApi(page, billingRoutes());
  await page.goto('/admin/billing');
  await expect(page.getByRole('heading', { level: 1, name: 'Credit và giao dịch' })).toBeVisible();
  await expect(page.getByText('Thanh toán đang ở chế độ thử')).toBeVisible();
  await expect(page.getByRole('tab', { name: /Giao dịch/ })).toContainText('1 đang chờ');
  await expect(page.getByText('Tỷ lệ thành công')).toBeVisible();
  await expect(page.getByText('91%')).toBeVisible();
  const revenue = page.getByRole('list', { name: 'Doanh thu từng gói' });
  await expect(revenue.getByRole('listitem')).toHaveCount(3);
  await expect(revenue).toContainText('Gói Dùng thử');
  await expect(revenue).toContainText('4.455.000đ');
  await expect(revenue).toContainText('45 lượt mua · 52% doanh thu');
  await expect(page.getByText('Gói Lớn chưa có lượt mua nào trong tháng')).toBeVisible();
  // Credit đã bán = 45 × 30 + 15 × 100.
  await expect(page.getByText('2.850').first()).toBeVisible();
  await expect(page.getByText('3.120')).toBeVisible();
  expect(mock.unexpected).toEqual([]);
});

test('Giao dịch: lọc, xuất CSV, xem chi tiết và hoàn tiền có xác nhận', async ({ page }) => {
  let refundCalls = 0;
  const mock = await mockApi(
    page,
    billingRoutes({
      'POST /api/v1/admin/billing/transactions/ord_7n2q4s6v/refund': () => {
        refundCalls += 1;
        return {
          body: {
            id: 'ord_7n2q4s6v',
            status: 'refunded',
            refunded_at: '2026-10-08T11:20:04Z',
            reversal_entry: { id: 'led_7c9e2g4j', type: 'purchase_reversal', amount: -100, balance_after: 10 },
          },
        };
      },
    }),
  );
  await page.route(
    (url) => url.pathname === '/api/v1/admin/billing/transactions' && url.searchParams.get('format') === 'csv',
    (route) =>
      route.fulfill({
        status: 200,
        headers: {
          'Content-Type': 'text/csv; charset=utf-8',
          'Content-Disposition': 'attachment; filename=giao-dich-2026-10.csv',
        },
        body: '﻿code,invoice_no\nGD-10566,HĐ-10566\n',
      }),
  );
  await page.goto('/admin/billing?tab=transactions');
  const table = page.getByRole('table', { name: 'Giao dịch mua credit' });
  await expect(table.getByRole('row')).toHaveCount(5);
  await expect(table).toContainText('GD-10565');
  await expect(table).toContainText('Quét mã QR ngân hàng');

  const filter = page.getByRole('group', { name: 'Lọc theo trạng thái' });
  await expect(filter.getByRole('button', { name: /Thất bại/ })).toContainText('3');
  const filtered = page.waitForRequest((r) => r.url().includes('status=failed'));
  await filter.getByRole('button', { name: /Thất bại/ }).click();
  await filtered;
  await expect(table.getByRole('row')).toHaveCount(2);
  await page.getByRole('button', { name: 'Xoá bộ lọc' }).first().click();
  await expect(table.getByRole('row')).toHaveCount(5);

  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Xuất file CSV' }).click();
  expect((await download).suggestedFilename()).toBe('giao-dich-2026-10.csv');
  await expect(page.getByText('Đã tạo file CSV gồm 4 giao dịch')).toBeVisible();

  await page.getByRole('button', { name: 'Xem chi tiết giao dịch GD-10565 của Trần Quốc Bảo' }).click();
  await expect(page.getByRole('heading', { name: 'Giao dịch GD-10565' })).toBeVisible();
  await expect(page.getByText('Đã cộng 100 credit vào tài khoản của Trần Quốc Bảo.')).toBeVisible();

  await page.getByRole('button', { name: 'Hoàn tiền' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Hoàn 279.000đ cho Trần Quốc Bảo?' });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText('Thanh toán thử');
  await dialog.getByRole('button', { name: 'Giữ nguyên' }).click();
  await expect(dialog).toBeHidden();
  expect(refundCalls).toBe(0);

  await page.getByRole('button', { name: 'Hoàn tiền' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Hoàn tiền' }).click();
  await expect(page.getByText('Đã hoàn 279.000đ cho Trần Quốc Bảo và thu lại 100 credit.')).toBeVisible();
  await expect(page.locator('section[aria-labelledby="tx-detail-title"]')).toContainText('Đã hoàn tiền');
  expect(refundCalls).toBe(1);
  await expect(page.getByRole('link', { name: /Xem ở trang Người dùng/ })).toHaveAttribute('href', '/admin/users?user=usr_5t6y7u8i');

  await page.getByRole('button', { name: 'Về danh sách giao dịch' }).click();
  await expect(table).toBeVisible();
  expect(mock.unexpected).toEqual([]);
});

test('Hoàn tiền bị từ chối vì số dư không đủ: báo bằng lời, không lộ mã lỗi', async ({ page }) => {
  await mockApi(
    page,
    billingRoutes({
      'POST /api/v1/admin/billing/transactions/ord_1a2b3c4d/refund': {
        status: 422,
        body: errorBody('ADJUSTMENT_EXCEEDS_BALANCE', 'Số dư nhỏ hơn số credit của gói'),
      },
    }),
  );
  await page.goto('/admin/billing?tab=transactions');
  await page.getByRole('button', { name: 'Xem chi tiết giao dịch GD-10566 của Đỗ Ngọc Mai' }).click();
  await page.getByRole('button', { name: 'Hoàn tiền' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Hoàn tiền' }).click();
  await expect(page.getByText('Số dư của người dùng không đủ để thu lại credit')).toBeVisible();
  await expect(page.getByText('ADJUSTMENT_EXCEEDS_BALANCE')).toHaveCount(0);
});

test('Bảng giá: kiểm tra ô, xem lại thay đổi, xác nhận rồi lưu', async ({ page }) => {
  let putBody: unknown = null;
  await mockApi(
    page,
    billingRoutes({
      'PUT /api/v1/admin/billing/settings': (request) => {
        putBody = request.postDataJSON();
        return { body: { ...PRICING, credits_per_minute: 2, version: 4, updated_at: '2026-10-08T07:32:00Z' } };
      },
    }),
  );
  await page.goto('/admin/billing?tab=pricing');
  await expect(page.getByText('1 credit / phút, làm tròn lên')).toBeVisible();
  await page.getByRole('button', { name: 'Sửa bảng giá' }).click();
  await expect(page.getByText('Đang sửa, chưa lưu')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Lưu bảng giá' })).toBeDisabled();

  const per = page.getByLabel('Số credit cho mỗi phút video');
  await per.fill('25');
  await page.getByRole('button', { name: 'Lưu bảng giá' }).click();
  await expect(page.getByText('Bạn nhập một số nguyên từ 1 đến 20.')).toBeVisible();
  await expect(page.getByRole('alert').filter({ hasText: 'Có 1 ô cần sửa trước khi lưu.' })).toBeVisible();

  await per.fill('2');
  await expect(page.getByText('Bạn đã đổi 1 mục')).toBeVisible();
  await expect(page.getByText('Credit cho mỗi phút video: 1 credit / phút → 2 credit / phút').first()).toBeVisible();
  await expect(page.getByText('Lồng tiếng video 5:12')).toBeVisible();
  await page.getByRole('button', { name: 'Lưu bảng giá' }).click();
  const confirm = page.getByRole('alertdialog', { name: 'Áp dụng bảng giá mới?' });
  await expect(confirm).toBeVisible();
  await confirm.getByRole('button', { name: 'Lưu và áp dụng' }).click();
  await expect(page.getByText(/Đã lưu bảng giá lúc/)).toBeVisible();
  expect(putBody).toEqual({
    version: 3,
    credits_per_minute: 2,
    signup_bonus: 10,
    extra_version: 'same_as_new',
    rerun_edited: 'free',
    credit_expiry: 'none',
    auto_refund_failed: true,
    auto_refund_cancelled: true,
    low_balance_threshold: 5,
    order_expiry_minutes: 15,
  });
});

test('Gói credit: ngừng bán có xác nhận, thêm gói mới có kiểm tra ô', async ({ page }) => {
  const patches: unknown[] = [];
  let created: unknown = null;
  await mockApi(
    page,
    billingRoutes({
      'PATCH /api/v1/admin/billing/packs/pack_4w6x8y0z': (request) => {
        patches.push(request.postDataJSON());
        return {
          body: { id: 'pack_4w6x8y0z', name: 'Gói Lớn', credits: 300, price_vnd: 749000, badge: null, is_active: false, sort_order: 3, orders_succeeded: 0 },
        };
      },
      'POST /api/v1/admin/billing/packs': (request) => {
        created = request.postDataJSON();
        return {
          status: 201,
          body: { id: 'pack_8q9w0e1r', name: 'Gói Nhóm', credits: 500, price_vnd: 1190000, badge: 'Tiết kiệm 28%', is_active: true, sort_order: 5, orders_succeeded: 0 },
        };
      },
    }),
  );
  await page.goto('/admin/billing?tab=packs');
  const table = page.getByRole('table', { name: 'Các gói credit' });
  await expect(table.getByRole('row')).toHaveCount(5);
  await expect(table).toContainText('Khoảng 2.500đ / credit');
  await expect(table).toContainText('Người dùng không thấy gói này');
  await expect(page.getByText('3 trên 4 gói đang bán.', { exact: false })).toBeVisible();

  await page.getByRole('switch', { name: 'Đang bán Gói Lớn' }).click({ force: true });
  const ask = page.getByRole('alertdialog', { name: 'Ngừng bán Gói Lớn?' });
  await expect(ask).toBeVisible();
  await ask.getByRole('button', { name: 'Ngừng bán' }).click();
  await expect(page.getByText('Đã ngừng bán Gói Lớn. Ai đã mua vẫn giữ nguyên credit.')).toBeVisible();
  expect(patches).toEqual([{ is_active: false }]);

  await page.getByRole('button', { name: 'Thêm gói' }).click();
  await expect(page.getByRole('heading', { name: 'Thêm gói mới' })).toBeVisible();
  await page.getByRole('button', { name: 'Lưu gói mới' }).click();
  await expect(page.getByText('Có 3 ô cần sửa trước khi lưu.')).toBeVisible();
  await page.getByLabel('Tên gói').fill('gói dùng thử');
  await page.getByLabel('Số credit').fill('500');
  await page.getByLabel('Giá bán (đồng)').fill('1.190.000');
  await expect(page.getByText('Đã có gói tên này, bạn chọn tên khác nhé.')).toBeVisible();
  await page.getByLabel('Tên gói').fill('Gói Nhóm');
  await expect(page.getByText('rẻ hơn 28% mỗi credit so với Gói Dùng thử')).toBeVisible();
  await page.getByRole('button', { name: 'Dùng nhãn “Tiết kiệm 28%”' }).click();
  await expect(page.getByLabel('Nhãn trên gói')).toHaveValue('Tiết kiệm 28%');
  await page.getByRole('button', { name: 'Lưu gói mới' }).click();
  await expect(page.getByText(/Đã thêm Gói Nhóm\./)).toBeVisible();
  expect(created).toEqual({ name: 'Gói Nhóm', credits: 500, price_vnd: 1190000, badge: 'Tiết kiệm 28%', is_active: true });
});
