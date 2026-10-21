import { expect, test } from '@playwright/test';

import { DASHBOARD, JOB_LIST } from './fixtures/jobs';
import { BALANCE, ME, UNAUTHORIZED, errorBody, mockApi } from './mockApi';

const JOB_ID = 'job_7k2m9qxa';

const HEALTH_OK = {
  status: 'ok',
  checks: { database: 'ok', redis: 'ok', gpu_worker: 'ok', cpu_worker: 'ok', disk: 'ok' },
  gpu_last_heartbeat: '2026-10-07T10:58:20Z',
  time: '2026-10-07T10:58:25Z',
};

const JOB = {
  id: JOB_ID,
  title: 'Phim mẫu 01',
  owner_id: ME.id,
  status: 'awaiting_speakers',
  current_stage: null,
  progress: 0.45,
  queue_position: null,
  cancel_requested: false,
  detected_lang: 'zh',
  detected_lang_prob: 0.98,
  run_no: 1,
  outputs_stale: false,
  review_approved: true,
  has_video: true,
  is_sample: false,
  archived: false,
  options: {
    source_lang: 'auto',
    diarize: { enabled: true, min_speakers: null, max_speakers: null },
    translation: { adapter: 'qwen25_hf', max_chars_per_second: 17, glossary: [] },
    tts: { adapter: 'indextts2_vi', duration_mode: 2, default_voice: 'clone' },
    mix: { ducking_db: -12, max_atempo: 1.3, burn_subtitles: false },
  },
  input: { filename: 'phim_mau_01.mp4', size_bytes: 48211967, duration: 312.48 },
  counts: { segments: 142, speakers: 3 },
  address_matrix: null,
  stages: ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'].map((name, i) => ({
    name,
    status: i < 4 ? 'done' : 'pending',
    progress: i < 4 ? 1 : 0,
    started_at: null,
    finished_at: null,
    elapsed_sec: null,
    message: null,
    error: null,
  })),
  billing: { kind: 'dub', status: 'held', credits: 6, run_no: 1, hold_id: 'hld_2m7q4w9c' },
  credits_spent: 0,
  error: null,
  thumbnail_url: null,
  created_at: '2026-10-07T10:35:02Z',
  started_at: '2026-10-07T10:35:04Z',
  finished_at: null,
  updated_at: '2026-10-07T10:49:40Z',
};

const SNAPSHOT = {
  job_id: JOB_ID,
  status: 'awaiting_speakers',
  previous: null,
  progress: 0.45,
  current_stage: null,
  queue_position: null,
  cancel_requested: false,
  run_no: 1,
  outputs_stale: false,
  error: null,
  at: '2026-10-07T10:49:40Z',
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

test('trang của một video có thanh hành trình 4 bước, bước nào cũng bấm được', async ({ page }) => {
  await mockApi(page, {
    'GET /api/v1/auth/me': { body: ME },
    'GET /api/v1/credits/balance': { body: BALANCE },
    [`GET /api/v1/jobs/${JOB_ID}`]: { body: JOB },
    [`GET /api/v1/jobs/${JOB_ID}/events`]: {
      headers: { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' },
      raw: `retry: 60000\n\nevent: job.status\ndata: ${JSON.stringify(SNAPSHOT)}\n\n`,
    },
  });
  await page.goto(`/jobs/${JOB_ID}/speakers`);

  const crumbs = page.getByRole('navigation', { name: 'Vị trí' });
  await expect(crumbs.getByRole('link', { name: 'Dự án của tôi' })).toHaveAttribute('href', '/jobs');
  await expect(crumbs.getByText('Phim mẫu 01')).toBeVisible();
  await expect(page.getByRole('heading', { level: 1, name: 'Phim mẫu 01' })).toBeAttached();

  const steps = page.getByRole('list', { name: 'Các bước của video' }).getByRole('link');
  await expect(steps).toHaveCount(4);
  // Số thứ tự chỉ để nhìn (aria-hidden như prototype); trình đọc màn hình nghe tên bước kèm trạng thái.
  await expect(steps).toHaveText([
    /^1\.\s*Thông tin nhân vật/,
    /^2\.\s*Ma trận xưng hô/,
    /^3\.\s*Duyệt phụ đề/,
    /^4\.\s*Hoàn thành/,
  ]);
  await expect(steps.nth(0)).toHaveAccessibleName('Thông tin nhân vật (bước hiện tại)');
  await expect(steps.nth(1)).toHaveAccessibleName('Ma trận xưng hô (chưa tới)');
  await expect(steps.nth(2)).toHaveAccessibleName('Duyệt phụ đề (chưa tới)');
  await expect(steps.nth(3)).toHaveAccessibleName('Hoàn thành (chưa tới)');
  // Bước hiện tại nền than #18181B (giao diện sáng).
  await expect(steps.nth(0)).toHaveCSS('background-color', 'rgb(24, 24, 27)');
  await expect(page.locator('li[aria-current="step"]')).toHaveText(/Thông tin nhân vật/);

  await steps.nth(2).click();
  await expect(page).toHaveURL(`/jobs/${JOB_ID}/editor`);
  await expect(page).toHaveTitle('Duyệt phụ đề · Lồng Tiếng Việt');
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
  const api = await mockApi(page, {});
  await page.goto('/eval/set_4m8q2x7c');
  await expect(page.getByRole('heading', { level: 1, name: 'Khảo sát giọng lồng tiếng' })).toBeVisible();
  expect(api.calls).toEqual([]);
});
