import { expect, test } from '@playwright/test';

import { adminRoutes, CAPABILITIES, health, STATS, systemStatus } from './fixtures/admin2';
import { errorBody, mockApi, type MockRoutes } from './mockApi';

function systemRoutes(over: { status?: () => unknown; health?: () => unknown; extra?: MockRoutes } = {}): MockRoutes {
  return adminRoutes({
    'GET /api/v1/system/status': () => ({ body: over.status ? over.status() : systemStatus(new Date()) }),
    'GET /api/v1/health': () => ({ body: over.health ? over.health() : health() }),
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'GET /api/v1/admin/stats': { body: STATS },
    ...over.extra,
  });
}

test('Tổng quan: mọi thứ bình thường, từng phần của hệ thống, sự cố gần đây bằng lời', async ({ page }) => {
  const mock = await mockApi(page, systemRoutes());
  await page.goto('/admin/system');
  await expect(page.getByRole('heading', { level: 1, name: 'Hệ thống' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Mọi thứ hoạt động bình thường' })).toBeVisible();
  const parts = page.getByRole('list', { name: 'Từng phần của hệ thống' });
  await expect(parts.getByRole('listitem')).toHaveCount(5);
  await expect(parts).toContainText('Còn 182,4 GB trống');
  const incidents = page.getByRole('list', { name: 'Danh sách sự cố' });
  await expect(incidents).toContainText('“phong_su_bien” của Trần Quốc Bảo');
  await expect(incidents).toContainText('Đã hoàn 4 credit');
  await expect(incidents).not.toContainText('GPU_OUT_OF_MEMORY');
  await expect(page.getByText(/Tự cập nhật sau \d giây/)).toBeVisible();
  expect(mock.unexpected).toEqual([]);
});

test('Tự cập nhật mỗi 5 giây, dừng và tiếp tục', async ({ page }) => {
  let calls = 0;
  await mockApi(
    page,
    systemRoutes({
      status: () => {
        calls += 1;
        return systemStatus(new Date());
      },
    }),
  );
  await page.goto('/admin/system');
  await expect(page.getByRole('heading', { name: 'Mọi thứ hoạt động bình thường' })).toBeVisible();
  await expect.poll(() => calls, { timeout: 8000 }).toBeGreaterThanOrEqual(2);
  await page.getByRole('button', { name: 'Dừng tự cập nhật' }).click();
  await expect(page.getByText('Đã tạm dừng tự cập nhật')).toBeVisible();
  const paused = calls;
  await page.waitForTimeout(6000);
  expect(calls).toBe(paused);
  await page.getByRole('button', { name: 'Cập nhật ngay' }).click();
  await expect.poll(() => calls).toBe(paused + 1);
  await page.getByRole('button', { name: 'Tiếp tục tự cập nhật' }).click();
  await expect(page.getByText(/Tự cập nhật sau \d giây/)).toBeVisible();
});

test('Máy xử lý mất kết nối: việc cần làm, tab có chấm báo, kiểm tra lại', async ({ page }) => {
  await mockApi(
    page,
    systemRoutes({
      status: () => systemStatus(new Date(), { gpuOnline: false, gpuBeatAgo: 300 }),
      health: () => health({ gpu_worker: 'offline' }),
    }),
  );
  await page.goto('/admin/system');
  await expect(page.getByRole('heading', { name: 'Máy xử lý mất kết nối, video mới đang chờ' })).toBeVisible();
  await expect(page.getByText('Việc cần làm')).toBeVisible();
  await expect(page.getByRole('tab', { name: /^Máy xử lý\s*, có sự cố$/ })).toBeVisible();
  await page.getByRole('button', { name: 'Kiểm tra lại ngay' }).click();
  await expect(page.getByText(/Đã kiểm tra lại lúc .*máy xử lý mất kết nối/)).toBeVisible();

  await page.getByRole('tab', { name: /^Máy xử lý\s*, có sự cố$/ }).click();
  await expect(page.getByText('Máy chưa kết nối lại. Số liệu dưới đây lấy từ lần báo cáo cuối lúc', { exact: false })).toBeVisible();
  await page.getByRole('tab', { name: /^Hàng chờ\s*, có sự cố$/ }).click();
  await expect(page.getByText('Tạm dừng ở bước Lồng giọng tiếng Việt')).toBeVisible();
});

test('Máy xử lý, Hàng chờ, Bộ giọng và công cụ', async ({ page }) => {
  await mockApi(page, systemRoutes());
  await page.goto('/admin/system?tab=machine');
  await expect(page.getByText('NVIDIA GeForce RTX 5070 Ti', { exact: true })).toBeVisible();
  await expect(page.getByText('87%')).toBeVisible();
  await expect(page.getByText('Đã dùng 48% bộ nhớ')).toBeVisible();
  // Hợp đồng chưa có nhiệt độ: ghi "Chưa có" (ADR 0950).
  await expect(page.getByText('Máy chưa gửi số đo nhiệt độ')).toBeVisible();
  await expect(page.getByText('Lồng giọng cho “Clip tiếng Anh 03”', { exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Máy chạy việc' })).toBeVisible();

  await page.getByRole('tab', { name: 'Hàng chờ' }).click();
  await expect(page.getByText('1 video đang xử lý, 1 video đang xếp hàng.')).toBeVisible();
  await expect(page.getByText('Đang dùng 2 trên 5 chỗ')).toBeVisible();
  const queue = page.getByRole('list', { name: 'Video trong hàng chờ' });
  await expect(queue.getByRole('listitem')).toHaveCount(2);
  await expect(queue).toContainText('Đang ở bước Lồng giọng tiếng Việt');

  await page.getByRole('tab', { name: 'Bộ giọng và công cụ' }).click();
  await expect(page.getByText('10 trên 11 bộ đã cài')).toBeVisible();
  const voices = page.getByRole('list', { name: 'Giọng lồng tiếng' });
  await expect(voices.getByRole('listitem')).toHaveCount(4);
  await expect(voices.getByRole('listitem').first()).toContainText('Giữ giọng nhân vật');
  await expect(voices.getByRole('listitem').first()).toContainText('Mặc định');
  await expect(voices.getByRole('listitem').first()).toContainText('Đang chạy');
  await expect(voices.getByRole('listitem').filter({ hasText: 'Bản thử nghiệm giữ chất giọng' })).toContainText('Chưa cài');
  await page.getByRole('group', { name: 'Lọc theo nhóm' }).getByRole('button', { name: /Dịch/ }).click();
  await expect(page.getByRole('list', { name: 'Dịch' })).toContainText('Dịch theo ngữ cảnh qua dịch vụ XAH');
});

test('Bộ giọng và công cụ khi không đọc được capabilities: chỉ bộ mặc định, không chuyển trang đăng nhập', async ({ page }) => {
  await mockApi(
    page,
    systemRoutes({
      extra: { 'GET /api/v1/system/capabilities': { status: 401, body: errorBody('UNAUTHORIZED', 'Cần đăng nhập') } },
    }),
  );
  await page.goto('/admin/system?tab=engines');
  await expect(page.getByText('Chưa đọc được danh sách đầy đủ các bộ giọng và cách dịch đang cài.', { exact: false })).toBeVisible();
  await expect(page).toHaveURL(/\/admin\/system/);
});

test('Lưu trữ: xem trước dọn video cũ, chọn Dọn sâu rồi xác nhận', async ({ page }) => {
  const bodies: unknown[] = [];
  await mockApi(
    page,
    systemRoutes({
      extra: {
        'POST /api/v1/system/cleanup': (request) => {
          const body = request.postDataJSON() as { older_than_days: number; dry_run: boolean; archive: boolean };
          bodies.push(body);
          const freed = body.archive ? 26 * 1024 ** 3 : 18.4 * 1024 ** 3;
          return {
            body: {
              ...body,
              jobs: 12,
              archived_jobs: body.archive && !body.dry_run ? 12 : 0,
              freed_bytes: Math.round(freed),
            },
          };
        },
      },
    }),
  );
  await page.goto('/admin/system?tab=storage');
  await expect(page.getByRole('heading', { name: 'Ổ lưu trữ' })).toBeVisible();
  await expect(page.getByText('Còn nhiều chỗ')).toBeVisible();
  await page.getByRole('button', { name: 'Xem trước sẽ dọn gì' }).click();
  await expect(page.getByRole('heading', { name: '12 video cũ hơn 30 ngày, tổng 18,4 GB' })).toBeVisible();
  expect(bodies).toEqual([
    { older_than_days: 30, dry_run: true, archive: false },
    { older_than_days: 30, dry_run: true, archive: true },
  ]);
  await expect(page.getByRole('heading', { name: 'Ổ lưu trữ' })).toBeHidden();
  await page.getByLabel('Dọn sâu: xoá luôn các file âm thanh tách riêng và các bản lồng cũ').check();
  await expect(page.getByText('Đã tính thêm 7,6 GB vào tổng ở trên.')).toBeVisible();
  await expect(page.getByRole('alert').filter({ hasText: '12 video sẽ chuyển sang lưu trữ' })).toBeVisible();
  await page.getByRole('button', { name: 'Dọn sâu 12 video' }).click();
  await expect(page.getByText('Đã dọn sâu và lưu trữ 12 video, giải phóng 26 GB')).toBeVisible();
  expect(bodies.at(-1)).toEqual({ older_than_days: 30, dry_run: false, archive: true });
  await expect(page.getByText(/Vừa giải phóng 26 GB lúc/)).toBeVisible();
});
