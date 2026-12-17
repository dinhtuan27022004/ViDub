import { expect, test, type Page } from '@playwright/test';

import { ADMIN_ME, HEALTH_OK, SYSTEM_STATUS, adminStats } from './fixtures/admin1';
import { mockApi } from './mockApi';

async function openDashboard(page: Page, path = '/admin') {
  const ranges: string[] = [];
  const api = await mockApi(page, {
    'GET /api/v1/admin/auth/me': { body: ADMIN_ME },
    'GET /api/v1/health': HEALTH_OK,
    'GET /api/v1/admin/stats': (request) => {
      const range = (new URL(request.url()).searchParams.get('range') ?? '14d') as '7d' | '14d' | '30d';
      ranges.push(range);
      return { body: adminStats(range) };
    },
    'GET /api/v1/system/status': { body: SYSTEM_STATUS },
  });
  await page.goto(path);
  await expect(page.getByRole('heading', { level: 1, name: 'Tổng quan' })).toBeVisible();
  return { api, ranges };
}

test('Tình hình chung: 5 ô số liệu, hàng chờ 5 chỗ, máy xử lý và lối tắt', async ({ page }) => {
  const { api } = await openDashboard(page);
  await expect(page.getByRole('link', { name: /Mọi thứ hoạt động bình thường/ })).toHaveAttribute('href', '/admin/system');
  await expect(page.getByRole('tab', { name: 'Tình hình chung' })).toHaveAttribute('aria-selected', 'true');

  await expect(page.getByText('248', { exact: true })).toBeVisible();
  await expect(page.getByText('+31 người mới tuần này')).toBeVisible();
  await expect(page.getByText('42', { exact: true })).toBeVisible();
  await expect(page.getByText('Tính đến 14:32')).toBeVisible();
  await expect(page.getByText('3.120', { exact: true })).toBeVisible();
  await expect(page.getByText('Doanh thu tháng 10')).toBeVisible();
  await expect(page.getByText('8.640.000đ')).toBeVisible();

  const queue = page.getByRole('region', { name: 'Hàng chờ xử lý' });
  await expect(queue.getByText('1 video đang xử lý, 3 video đang xếp hàng.')).toBeVisible();
  await expect(queue.getByText('Đang dùng 4 trên 5 chỗ')).toBeVisible();
  await expect(queue.getByText('Gần đầy')).toBeVisible();
  await expect(queue.getByRole('img', { name: '1 chỗ đang xử lý, 3 chỗ đang xếp hàng, 1 chỗ còn trống' })).toBeVisible();
  await expect(queue.getByText('Đang lồng giọng cho “Clip tiếng Anh 03” của Minh Anh.')).toBeVisible();
  await expect(queue.getByText('Đang chờ người dùng: 3 chờ thông tin nhân vật, 4 chờ duyệt phụ đề.')).toBeVisible();
  // Tên adapter, id job chỉ nằm trong "Chi tiết kỹ thuật" (thu gọn).
  await expect(queue.getByText('indextts2_vi', { exact: false })).toBeHidden();

  const shortcuts = page.getByRole('region', { name: 'Lối tắt' });
  await expect(shortcuts.getByRole('link', { name: /Điều chỉnh credit cho người dùng/ })).toHaveAttribute(
    'href',
    '/admin/users',
  );
  expect(api.unexpected).toEqual([]);
});

test('Mức sử dụng credit: đổi 7 ngày gọi lại range, bấm cột đọc số của ngày', async ({ page }) => {
  const { ranges } = await openDashboard(page);
  await page.getByRole('tab', { name: 'Mức sử dụng credit' }).click();
  await expect(page).toHaveURL('/admin?tab=credit');
  await expect(page.getByRole('heading', { name: 'Credit sử dụng 14 ngày qua' })).toBeVisible();
  await expect(page.getByText('Thứ Tư, 07/10 · 539 credit')).toBeVisible();
  await expect(page.getByText('Ngày dùng nhiều nhất')).toBeVisible();

  await page.getByRole('button', { name: 'Thứ Hai, 05/10: 428 credit' }).click();
  await expect(page.getByText('Thứ Hai, 05/10 · 428 credit')).toBeVisible();
  await expect(page.getByRole('button', { name: /Thứ Năm, 08\/10: 252 credit \(hôm nay, tính đến 14:32\)/ })).toBeVisible();

  await page.getByText('7 ngày', { exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Credit sử dụng 7 ngày qua' })).toBeVisible();
  await expect(page.getByText('Credit đã dùng 7 ngày qua')).toBeVisible();
  expect(ranges).toContain('7d');

  await page.getByText('Xem dạng bảng').click();
  const table = page.getByRole('table', { name: 'Credit sử dụng mỗi ngày' });
  await expect(table.getByRole('row')).toHaveCount(7);
});

test('Giao dịch mới: lọc Cần chú ý; Sự cố: đánh dấu đã xem và nhớ sau khi tải lại', async ({ page }) => {
  await openDashboard(page, '/admin?tab=giao_dich');
  const list = page.getByRole('list', { name: 'Danh sách giao dịch' });
  await expect(list.getByRole('listitem')).toHaveCount(3);
  await expect(page.getByText('3 giao dịch mới nhất: 1 thành công, 1 đang chờ, 0 thất bại, 1 đã hoàn tiền.')).toBeVisible();
  await page.getByText('Cần chú ý 1').click();
  await expect(list.getByRole('listitem')).toHaveCount(1);
  await expect(list.getByText('Lê Thu Hà')).toBeVisible();
  await expect(list.getByText('Đang chờ xác nhận thanh toán, chưa cộng credit.')).toBeVisible();

  const incidentsTab = page.getByRole('tab', { name: /Sự cố cần xem/ });
  await expect(incidentsTab).toContainText('2');
  await incidentsTab.click();
  const incidents = page.getByRole('list', { name: 'Danh sách sự cố' });
  await expect(incidents.getByText('“phong_su_bien” của Trần Quốc Bảo')).toBeVisible();
  await expect(incidents.getByText('Máy xử lý thiếu bộ nhớ khi chạy')).toBeVisible();
  await expect(incidents.getByText('Đã hoàn 4 credit')).toBeVisible();
  await expect(page.getByText('GPU_OUT_OF_MEMORY', { exact: false })).toBeHidden();
  const incidentCard = page.getByRole('region', { name: 'Sự cố cần xem' });
  await expect(incidentCard.getByRole('status')).toHaveText('2 chưa xem');

  await page.getByRole('button', { name: /Đánh dấu đã xem\s*: “phong_su_bien”/ }).click();
  await page.getByRole('button', { name: /Đánh dấu đã xem\s*: “bai_hoc_so_3”/ }).click();
  await expect(page.getByText('Bạn đã xem hết sự cố trong 24 giờ qua.')).toBeVisible();
  await expect(incidentCard.getByText('Đã xem hết', { exact: true })).toBeVisible();

  await page.reload();
  await expect(page.getByRole('button', { name: /Đánh dấu đã xem\s*: “phong_su_bien”/ })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(page.getByRole('region', { name: 'Sự cố cần xem' }).getByText('Đã xem hết', { exact: true })).toBeVisible();
});

test('lỗi khi tải số liệu: báo bằng lời và cho thử lại', async ({ page }) => {
  let fail = true;
  await mockApi(page, {
    'GET /api/v1/admin/auth/me': { body: ADMIN_ME },
    'GET /api/v1/health': HEALTH_OK,
    'GET /api/v1/admin/stats': () => {
      return fail
        ? { status: 400, body: { error: { code: 'VALIDATION_ERROR', message: 'x', details: {} } } }
        : { body: adminStats() };
    },
    'GET /api/v1/system/status': { body: SYSTEM_STATUS },
  });
  await page.goto('/admin');
  await expect(page.getByRole('heading', { name: 'Thông tin chưa hợp lệ' })).toBeVisible();
  fail = false;
  await page.getByRole('button', { name: 'Thử lại' }).click();
  await expect(page.getByText('+31 người mới tuần này')).toBeVisible();
});
