import { expect, test } from '@playwright/test';

import { adminRoutes, MOS_CSV, MOS_SETS, mosResultsHandler } from './fixtures/admin2';
import { errorBody, mockApi } from './mockApi';

function evalRoutes(extra = {}) {
  return adminRoutes({
    'GET /api/v1/eval/mos/sets': { body: MOS_SETS },
    'GET /api/v1/eval/mos/results': mosResultsHandler,
    ...extra,
  });
}

test('Tổng quan: thẻ khảo sát, tiến độ người nghe và đổi sang bộ đã đóng', async ({ page }) => {
  const mock = await mockApi(page, evalRoutes());
  await page.goto('/admin/eval');
  await expect(page.getByRole('heading', { level: 1, name: 'Khảo sát chất lượng' })).toBeVisible();
  await expect(page.getByText('2 khảo sát · 1 đang mở')).toBeVisible();
  const cards = page.getByRole('group', { name: 'Các khảo sát' });
  await expect(cards.getByRole('button', { name: /Bộ chính v1/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(cards).toContainText('Cần thêm 6 người để đủ mức tối thiểu 20 người.');
  const progress = page.getByRole('progressbar');
  await expect(progress).toHaveAttribute('aria-valuenow', '14');
  await expect(progress).toHaveAttribute('aria-valuemax', '24');
  await expect(page.getByText('Cần thêm 6 người nữa để đạt mức tối thiểu.', { exact: false })).toBeVisible();
  await expect(page.getByText('420', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Mở trang khảo sát' })).toHaveAttribute('href', '/eval/set_4m8q2x7c');

  await cards.getByRole('button', { name: /Bộ thử nghiệm/ }).click();
  await expect(page).toHaveURL(/set=set_9d2k5p1w/);
  await expect(page.getByText('Khảo sát đã đóng với 3 người tham gia')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Chia sẻ link khảo sát' })).toBeDisabled();
  expect(mock.unexpected).toEqual([]);
});

test('Chia sẻ link: link đầy đủ và chép lời mời', async ({ page, context, baseURL }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await mockApi(page, evalRoutes());
  await page.goto('/admin/eval');
  await page.getByRole('button', { name: 'Chia sẻ link khảo sát' }).click();
  await expect(page.getByRole('tab', { name: 'Chia sẻ link' })).toHaveAttribute('aria-selected', 'true');
  const link = `${baseURL ?? ''}/eval/set_4m8q2x7c`;
  await expect(page.getByRole('textbox', { name: 'Link khảo sát' })).toHaveValue(link);
  await page.getByRole('button', { name: 'Sao chép link' }).click();
  await expect(page.getByRole('button', { name: 'Đã chép' })).toBeVisible();
  await expect(page.getByText('Đã chép link. Bạn dán vào tin nhắn để gửi cho người nghe.')).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(link);
  await page.getByRole('button', { name: 'Chép lời mời' }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(`Link khảo sát: ${link}`);
});

test('Kết quả: thanh điểm kèm khoảng tin cậy, đổi câu hỏi, sắp xếp, tải CSV', async ({ page }) => {
  await mockApi(page, evalRoutes());
  await page.goto('/admin/eval?tab=results');
  await expect(page.getByText('Chỉ để tham khảo')).toBeVisible();
  const bars = page.getByRole('list', { name: 'Độ tự nhiên: điểm của 6 giọng' });
  await expect(bars.getByRole('listitem')).toHaveCount(6);
  await expect(
    bars.getByRole('img', {
      name: 'Giọng mới của nhóm: 3,84 trên 5 điểm, Tốt; khoảng tin cậy 95% từ 3,66 đến 4,02',
    }),
  ).toBeVisible();
  await expect(bars.getByRole('listitem').filter({ hasText: 'Cao nhất' })).toContainText('Giọng mới của nhóm');

  await page.getByRole('group', { name: 'Chọn câu hỏi để xem điểm' }).getByRole('button', { name: 'Giống giọng gốc' }).click();
  const sim = page.getByRole('list', { name: 'Giống giọng gốc: điểm của 6 giọng' });
  await expect(sim.getByRole('listitem').first()).toContainText('Không tính');

  await page.getByRole('group', { name: 'Chọn câu hỏi để xem điểm' }).getByRole('button', { name: 'Khớp thời gian' }).click();
  await page.getByRole('textbox', { name: 'Sắp xếp' }).click();
  await page.getByRole('option', { name: 'Điểm cao đến thấp' }).click();
  const sync = page.getByRole('list', { name: 'Khớp thời gian: điểm của 6 giọng' });
  await expect(sync.getByRole('listitem').first()).toContainText('Giọng mới của nhóm · khớp chính xác');
  await expect(sync.getByRole('listitem').last()).toContainText('Không đo');

  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Tải kết quả (CSV)' }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe('mos_set_4m8q2x7c.csv');
  const path = await file.path();
  const { readFile } = await import('node:fs/promises');
  expect(await readFile(path, 'utf-8')).toBe(MOS_CSV);
  await expect(page.getByText('Đã tạo file kết quả')).toBeVisible();

  await page.getByRole('tab', { name: 'Đọc kết quả' }).click();
  await expect(page.getByText('chưa đủ chắc để nói giọng nào hơn').first()).toBeVisible();
  await expect(page.getByText('Giọng người thật được 4,52 điểm về độ tự nhiên.', { exact: false })).toBeVisible();
});

test('Giọng và người nghe: xoá một lượt trả lời theo mã có xác nhận', async ({ page }) => {
  const deleted: string[] = [];
  await mockApi(
    page,
    evalRoutes({
      'DELETE /api/v1/admin/eval/mos/responses/5Q8W-2E3R': () => {
        deleted.push('5Q8W-2E3R');
        return { status: 204 };
      },
      'DELETE /api/v1/admin/eval/mos/responses/AAAA-BBBB': {
        status: 404,
        body: errorBody('MOS_SESSION_NOT_FOUND', 'Không có lượt trả lời'),
      },
    }),
  );
  await page.goto('/admin/eval?tab=voices');
  await expect(page.getByRole('heading', { name: 'Các giọng trong khảo sát' })).toBeVisible();
  await expect(page.getByText('Giọng người thật (bản tham chiếu)')).toBeVisible();

  const input = page.getByLabel('Mã lượt trả lời');
  await input.fill('5Q8W');
  await page.getByRole('button', { name: 'Xoá lượt trả lời' }).click();
  await expect(page.getByText('Mã gồm 8 chữ hoặc số, ví dụ 5Q8W-2E3R.')).toBeVisible();

  await input.fill('aaaabbbb');
  await page.getByRole('button', { name: 'Xoá lượt trả lời' }).click();
  await page.getByRole('alertdialog', { name: 'Xoá lượt trả lời AAAA-BBBB?' }).getByRole('button', { name: 'Xoá lượt trả lời' }).click();
  await expect(page.getByText('Không tìm thấy lượt trả lời này')).toBeVisible();
  await page.getByRole('button', { name: 'Giữ nguyên' }).click();

  await input.fill('5q8w2e3r');
  await page.getByRole('button', { name: 'Xoá lượt trả lời' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Xoá lượt trả lời 5Q8W-2E3R?' });
  await dialog.getByRole('button', { name: 'Xoá lượt trả lời' }).click();
  await expect(page.getByText('Đã xoá lượt trả lời 5Q8W-2E3R.', { exact: false })).toBeVisible();
  expect(deleted).toEqual(['5Q8W-2E3R']);
});

test('Chưa có khảo sát nào: hướng dẫn 3 bước và Kiểm tra lại', async ({ page }) => {
  let calls = 0;
  await mockApi(
    page,
    adminRoutes({
      'GET /api/v1/eval/mos/sets': () => {
        calls += 1;
        return { body: { items: [] } };
      },
    }),
  );
  await page.goto('/admin/eval');
  await expect(page.getByRole('heading', { name: 'Chưa có khảo sát nào' })).toBeVisible();
  await expect(page.getByText('Nhóm tạo khảo sát')).toBeVisible();
  await page.getByRole('button', { name: 'Kiểm tra lại' }).click();
  await expect(page.getByText(/Đã kiểm tra lại lúc \d\d:\d\d, vẫn chưa có khảo sát nào\./)).toBeVisible();
  expect(calls).toBeGreaterThanOrEqual(2);
});
