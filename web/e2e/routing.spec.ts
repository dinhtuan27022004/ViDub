import { expect, test } from '@playwright/test';

import {
  API,
  JOB_ID,
  baseRoutes,
  makeJob,
  outputsList,
  reviewSegments,
  segmentList,
  serveMedia,
} from './fixtures/editorResult';
import { DASHBOARD, JOB_LIST } from './fixtures/jobs';
import { capabilities, matrix, voices } from './fixtures/speakersAddress';
import { BALANCE, ME, UNAUTHORIZED, errorBody, mockApi } from './mockApi';

const HEALTH_OK = {
  status: 'ok',
  checks: { database: 'ok', redis: 'ok', gpu_worker: 'ok', cpu_worker: 'ok', disk: 'ok' },
  gpu_last_heartbeat: '2026-10-07T10:58:20Z',
  time: '2026-10-07T10:58:25Z',
};

test('chưa đăng nhập mở /jobs thì sang /login, giữ đường quay lại', async ({ page }) => {
  await mockApi(page, { 'GET /api/v1/auth/me': UNAUTHORIZED });
  await page.goto('/jobs?status=failed');
  await expect(page).toHaveURL('/login?next=%2Fjobs%3Fstatus%3Dfailed');
  await expect(page.getByRole('heading', { level: 1, name: 'Chào mừng bạn trở lại' })).toBeVisible();
});

test('Trang chủ trong khung người dùng: thanh trên cùng theo prototype, không có lối vào quản trị', async ({ page }) => {
  const api = await mockApi(page, {
    'GET /api/v1/auth/me': { body: ME },
    'GET /api/v1/credits/balance': { body: BALANCE },
    'GET /api/v1/health': { body: HEALTH_OK },
    'GET /api/v1/me/dashboard': { body: DASHBOARD },
    'GET /api/v1/jobs': { body: JOB_LIST },
  });
  await page.goto('/home');

  await expect(page.getByRole('heading', { level: 1, name: 'Chào Minh Anh' })).toBeVisible();
  await expect(page).toHaveTitle('Trang chủ · Lồng Tiếng Việt');
  const header = page.getByRole('banner');
  await expect(header.getByRole('link', { name: 'Lồng Tiếng Việt' })).toHaveAttribute('href', '/home');
  const nav = page.getByRole('navigation', { name: 'Điều hướng chính' });
  await expect(nav.getByRole('link')).toHaveText(['Dự án của tôi', 'Giọng đọc', 'Credit']);
  const chip = header.getByRole('link', { name: 'Số dư 12 credit. Nạp credit' });
  await expect(chip).toHaveAttribute('href', '/credits');
  await expect(header.getByText('Minh Anh')).toBeVisible();
  await expect(header.getByRole('button', { name: 'Đăng xuất' })).toBeVisible();
  await expect(page.locator('a[href^="/admin"], a[href^="/eval"]')).toHaveCount(0);

  await nav.getByRole('link', { name: 'Dự án của tôi' }).click();
  await expect(page).toHaveURL('/jobs');
  await expect(nav.getByRole('link', { name: 'Dự án của tôi' })).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('heading', { level: 1, name: 'Dự án của tôi' })).toBeVisible();
  // Hệ thống bình thường: không có banner nào, không có chữ "Hệ thống sẵn sàng".
  await expect(page.getByText('Hệ thống đang chậm')).toHaveCount(0);
  await expect(page.getByText('Hệ thống sẵn sàng')).toHaveCount(0);
  expect(api.unexpected).toEqual([]);
});

test('Dự án của tôi báo "Hệ thống đang chậm…" bằng lời khi /health degraded', async ({ page }) => {
  await mockApi(page, {
    'GET /api/v1/auth/me': { body: ME },
    'GET /api/v1/credits/balance': { body: BALANCE },
    'GET /api/v1/health': {
      body: { ...HEALTH_OK, status: 'degraded', checks: { ...HEALTH_OK.checks, gpu_worker: 'offline' } },
    },
  });
  await page.goto('/jobs');
  await expect(page.getByText('Hệ thống đang chậm, video mới sẽ chờ lâu hơn')).toBeVisible();
  await expect(page.getByText(/Tự kiểm tra lại sau \d+ giây/)).toBeVisible();
  await expect(page.getByText(/worker|GPU/i)).toHaveCount(0);
});

test('phiên hết hạn giữa chừng (401) thì về /login', async ({ page }) => {
  let meCalls = 0;
  await mockApi(page, {
    'GET /api/v1/auth/me': () => {
      meCalls += 1;
      return { body: ME };
    },
    'GET /api/v1/credits/balance': UNAUTHORIZED,
  });
  await page.goto('/voices');
  await expect(page).toHaveURL('/login?next=%2Fvoices');
  expect(meCalls).toBeGreaterThan(0);
});

test('trang video là nơi về: Cài đặt mở các công cụ, công cụ có thanh "Về video" thay thanh hành trình', async ({
  page,
}) => {
  const api = await mockApi(page, {
    ...baseRoutes(makeJob('completed')),
    [`GET ${API}/outputs`]: { body: outputsList(true) },
    [`GET ${API}/segments`]: { body: segmentList(reviewSegments()) },
    [`GET ${API}/address-matrix`]: { body: matrix({ approved_version: 3 }) },
    'GET /api/v1/voices': { body: voices() },
    'GET /api/v1/system/capabilities': { body: capabilities() },
  });
  await serveMedia(page, null);
  const RESULT = `/jobs/${JOB_ID}/result`;
  const settings = page.getByRole('toolbar', { name: 'Chỉnh sửa video' });
  const openTool = async (name: string) => {
    await page.getByRole('button', { name: 'Cài đặt' }).click();
    await settings.getByRole('link', { name }).click();
    await expect(settings).toHaveCount(0);
  };
  const back = page.getByRole('link', { name: 'Về video' });

  await page.goto(RESULT);
  const crumbs = page.getByRole('navigation', { name: 'Vị trí' });
  await expect(crumbs.getByRole('link', { name: 'Dự án của tôi' })).toHaveAttribute('href', '/jobs');
  await expect(crumbs.getByText('Phim mẫu 01')).toBeVisible();
  await expect(page.getByRole('heading', { level: 1, name: 'Phim mẫu 01' })).toBeAttached();
  // Thanh hành trình 4 bước đã bỏ (docs/adr/1010).
  await expect(page.getByRole('list', { name: 'Các bước của video' })).toHaveCount(0);

  // Nhân vật và giọng: thanh công cụ có Về video, tên công cụ và một dòng giải thích; thay đổi lưu ngay (ADR 1032).
  await openTool('Nhân vật và giọng');
  await expect(page).toHaveURL(`/jobs/${JOB_ID}/speakers`);
  await expect(page).toHaveTitle('Nhân vật và giọng · Lồng Tiếng Việt');
  await expect(page.getByRole('heading', { level: 2, name: 'Nhân vật và giọng' })).toBeVisible();
  await expect(
    page.getByText('Chọn nhân vật để đổi tên, giọng và câu thoại. Thay đổi được lưu ngay.'),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Lưu thay đổi' })).toHaveCount(0);
  await expect(page.getByRole('list', { name: 'Các bước của video' })).toHaveCount(0);
  await expect(back).toHaveAttribute('href', RESULT);
  await back.click();
  await expect(page).toHaveURL(RESULT);

  // Sửa phụ đề: nút chính là Tạo lại video, chưa sửa gì thì chưa bấm được.
  await openTool('Sửa phụ đề và xưng hô');
  await expect(page).toHaveURL(`/jobs/${JOB_ID}/editor`);
  await expect(page).toHaveTitle('Sửa phụ đề · Lồng Tiếng Việt');
  await expect(page.getByRole('heading', { level: 2, name: 'Sửa phụ đề' })).toBeVisible();
  await expect(
    page.getByText('Sửa lời Việt, nghe thử giọng mới. Câu đã sửa được đọc lại khi bạn tạo lại video.'),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Tạo lại video với các thay đổi' })).toBeDisabled();
  // Cách xưng hô nằm trong Sửa phụ đề (docs/adr/1033): nút Xưng hô mở bảng mọi cặp nhân vật.
  await page.getByRole('button', { name: 'Xưng hô' }).click();
  await expect(page.getByRole('dialog', { name: 'Cách xưng hô' })).toBeVisible();
  await page.getByRole('button', { name: 'Đóng', exact: true }).click();
  await back.click();
  await expect(page).toHaveURL(RESULT);

  // Liên kết cũ của trang Cách xưng hô vẫn mở Sửa phụ đề với bảng xưng hô.
  await page.goto(`/jobs/${JOB_ID}/address`);
  await expect(page).toHaveURL(`/jobs/${JOB_ID}/editor?xung-ho=1`);
  await expect(page.getByRole('dialog', { name: 'Cách xưng hô' })).toBeVisible();
  expect(api.unexpected).toEqual([]);
});

test('video không tồn tại hiện lời dễ hiểu, không lộ mã lỗi', async ({ page }) => {
  await mockApi(page, {
    'GET /api/v1/auth/me': { body: ME },
    'GET /api/v1/credits/balance': { body: BALANCE },
    'GET /api/v1/jobs/job_4n8w2c5r': { status: 404, body: errorBody('JOB_NOT_FOUND', 'Không có job này') },
    'GET /api/v1/jobs/job_4n8w2c5r/events': { status: 404, body: errorBody('JOB_NOT_FOUND') },
  });
  await page.goto('/jobs/job_4n8w2c5r/result');
  await expect(page.getByRole('heading', { name: 'Không tìm thấy video này' })).toBeVisible();
  await expect(page.getByText('JOB_NOT_FOUND')).toHaveCount(0);
});

test('khu quản trị nạp lười: trang người dùng không tải chunk admin; chưa có phiên thì sang /admin/login', async ({
  page,
}) => {
  const scripts: string[] = [];
  page.on('request', (request) => {
    if (request.resourceType() === 'script') scripts.push(new URL(request.url()).pathname);
  });
  await mockApi(page, {
    'GET /api/v1/auth/me': UNAUTHORIZED,
    'GET /api/v1/admin/auth/me': UNAUTHORIZED,
  });

  await page.goto('/login');
  await expect(page.getByRole('heading', { level: 1, name: 'Chào mừng bạn trở lại' })).toBeVisible();
  expect(scripts.some((path) => path.includes('/src/admin/'))).toBe(false);

  await page.goto('/admin/users');
  await expect(page).toHaveURL('/admin/login?next=%2Fadmin%2Fusers');
  await expect(page.getByRole('heading', { level: 1, name: 'Đăng nhập khu quản trị' })).toBeVisible();
  expect(scripts.some((path) => path.includes('/src/admin/'))).toBe(true);
});

test('khu quản trị: thanh bên sáng với 5 mục; đường cũ /system chuyển sang /admin/system', async ({ page }) => {
  await mockApi(page, {
    'GET /api/v1/admin/auth/me': {
      body: {
        user: { id: 'usr_9q2w7e4r', display_name: 'Quản trị viên', role: 'admin', email: 'quantri@example.com' },
        expires_at: '2026-10-08T22:32:20Z',
      },
    },
  });
  await page.goto('/system');
  await expect(page).toHaveURL('/admin/system');
  await expect(page.getByRole('heading', { level: 1, name: 'Hệ thống' })).toBeVisible();
  const sidebar = page.getByRole('complementary', { name: 'Thanh điều hướng quản trị' });
  await expect(sidebar).toHaveCSS('background-color', 'rgb(255, 255, 255)');
  const nav = sidebar.getByRole('navigation', { name: 'Trang quản trị' });
  await expect(nav.getByRole('link')).toHaveText([
    'Tổng quan',
    'Người dùng',
    'Credit và giao dịch',
    'Khảo sát chất lượng',
    'Hệ thống',
  ]);
  const active = nav.getByRole('link', { name: 'Hệ thống' });
  await expect(active).toHaveAttribute('aria-current', 'page');
  // Mục đang mở: chữ đỏ đậm #B01F33 trên nền đỏ nhạt #FDF2F3.
  await expect(active).toHaveCSS('color', 'rgb(176, 31, 51)');
  await expect(active).toHaveCSS('background-color', 'rgb(253, 242, 243)');
  await expect(sidebar.getByText('Khu quản trị', { exact: true })).toBeVisible();
  await expect(sidebar.getByText('QV')).toBeVisible();

  await nav.getByRole('link', { name: 'Người dùng' }).click();
  await expect(page).toHaveURL('/admin/users');
  await expect(page.getByRole('heading', { level: 1, name: 'Người dùng' })).toBeVisible();
});

test('trang khảo sát công khai /eval/:setId không cần đăng nhập', async ({ page }) => {
  const api = await mockApi(page, {
    'GET /api/v1/eval/mos/sets/set_4m8q2x7c/status': { body: { set_id: 'set_4m8q2x7c', status: 'open' } },
  });
  await page.goto('/eval/set_4m8q2x7c');
  await expect(page.getByRole('heading', { level: 1, name: 'Khảo sát giọng lồng tiếng' })).toBeVisible();
  expect(new Set(api.calls)).toEqual(new Set(['GET /api/v1/eval/mos/sets/set_4m8q2x7c/status']));
});
