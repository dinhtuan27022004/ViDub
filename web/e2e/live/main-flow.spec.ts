/**
 * Luồng chính trên stack THẬT (không giả lập API), lồng tiếng trước, sửa sau (docs/adr/1010): đăng ký → tải video
 * lên → theo dõi tiến độ qua SSE tới khi ghép video xong → trang video tự mở, tải MP4; credit giữ tạm rồi bị trừ →
 * Cài đặt → Sửa phụ đề (sửa một câu) → Về video → Tạo lại video (miễn phí, chỉ câu đã sửa). Sau đó khu quản trị:
 * tạo admin bằng `python -m app.users.create`, đăng nhập với mã TOTP, điều chỉnh credit của người dùng mới kèm lý
 * do, mở trang Hệ thống.
 *
 * Chỉ chạy khi có LIVE_BASE_URL (stack đã khởi sẵn, xem docs/dev/run-local.md):
 *   source scripts/dev-env.sh && cd web
 *   LIVE_BASE_URL=http://127.0.0.1:15173 npx playwright test -c e2e/live/playwright.live.config.ts
 * Biến tuỳ chọn: LIVE_SAMPLE (video, mặc định data/samples/sample_zh_01/source.mp4), LIVE_SOURCE_LANG (zh|en),
 * LIVE_OPTIONS (JSON options của job gửi kèm, ví dụ preset dịch và TTS cho model thật), LIVE_STAGE_TIMEOUT_MIN
 * (thời gian chờ tối đa mỗi chặng, mặc định 20 phút), LIVE_DOWNLOAD_TO (chép MP4 tải về ra đường dẫn này).
 */
import { execFileSync } from 'node:child_process';
import { copyFileSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

test.skip(!process.env.LIVE_BASE_URL, 'Chỉ chạy trên stack thật: đặt LIVE_BASE_URL');

const here = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(here, '../../..');
const SAMPLE = path.resolve(REPO, process.env.LIVE_SAMPLE ?? 'data/samples/sample_zh_01/source.mp4');
const SOURCE_LANG = process.env.LIVE_SOURCE_LANG ?? 'zh';
const STAGE_TIMEOUT = Number(process.env.LIVE_STAGE_TIMEOUT_MIN ?? 20) * 60_000;
/** Job chạy một mạch từ tải lên tới ghép video (trước đây là ba chặng: nhân vật, dịch, lồng giọng). */
const DUB_TIMEOUT = 3 * STAGE_TIMEOUT;
const PASSWORD = 'phimhay2026';
const EDITED_LINE = 'Sao giờ này anh mới tới vậy?';

interface Credits {
  balance: number;
  held: number;
}

/** Số dư (users.balance, đã trừ phần giữ tạm) và phần giữ tạm của người đang đăng nhập. */
async function credits(request: APIRequestContext): Promise<Credits> {
  const response = await request.get('/api/v1/auth/me');
  expect(response.ok()).toBe(true);
  const me = (await response.json()) as { credits: Credits };
  return me.credits;
}

/** Chip số dư trên thanh trên cùng. */
function balanceChip(page: Page) {
  return page.getByRole('link', { name: /^Số dư \d+ credit/ });
}

/** Chạy lệnh Python của server (cần môi trường của scripts/dev-env.sh: DATABASE_URL, SECRET_KEY...). */
function serverPython(args: string[], input?: string): string {
  return execFileSync('python', args, { cwd: path.join(REPO, 'server'), input, encoding: 'utf8' });
}

test('luồng chính: đăng ký, lồng tiếng một video, tải MP4, rồi quản trị điều chỉnh credit', async ({
  page,
  browser,
}) => {
  const stamp = Date.now().toString(36);
  const errors: string[] = [];
  const watch = (target: Page, who: string) => {
    target.on('pageerror', (error) => errors.push(`${who} pageerror: ${error.message}`));
    target.on('console', (message) => {
      if (message.type() === 'error') errors.push(`${who} console: ${message.text()} @ ${message.location().url}`);
    });
    target.on('response', (response) => {
      if (response.status() >= 500) errors.push(`${who} ${response.status()} ${response.url()}`);
    });
  };
  watch(page, 'user');
  const email = `live_${stamp}@example.com`;
  const displayName = `Người thử ${stamp}`;
  let jobId = '';

  await test.step('đăng ký tài khoản mới: được tặng credit', async () => {
    await page.goto('/login?tab=signup');
    await page.getByLabel('Tên của bạn').fill(displayName);
    await page.getByLabel('Email').fill(email);
    await page.getByLabel('Mật khẩu', { exact: true }).fill(PASSWORD);
    await page.getByLabel('Tôi đồng ý với điều khoản sử dụng').check();
    await page.locator('form').getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
    await expect(page).toHaveURL('/home');
    await expect(balanceChip(page)).toHaveAccessibleName(/^Số dư 10 credit/);
    expect(await credits(page.request)).toMatchObject({ balance: 10, held: 0 });
  });

  await test.step('tải video lên ở /jobs/new, theo dõi tiến độ qua SSE', async () => {
    await page.goto('/jobs/new');
    await expect(page.getByRole('heading', { level: 2, name: 'Chọn video và cách lồng tiếng' })).toBeVisible();
    await page.locator('input[type=file]').setInputFiles(SAMPLE);
    await expect(page.getByText(path.basename(SAMPLE))).toBeVisible();
    await page.getByRole('textbox', { name: 'Ngôn ngữ trong video' }).click();
    await page.getByRole('option', { name: SOURCE_LANG === 'zh' ? 'Tiếng Trung' : 'Tiếng Anh' }).click();
    if (process.env.LIVE_OPTIONS) {
      // Trang tải lên chỉ gửi ngôn ngữ; preset model thật (dịch, TTS) gộp vào trường options ngay trong trình
      // duyệt lúc api/jobs.ts gọi FormData.append('options', ...). Không sửa body multipart ở page.route vì
      // Chromium không đưa phần file của body cho route (body chặn được thiếu video, API trả 422).
      await page.evaluate(`(() => {
        const extra = ${JSON.stringify(process.env.LIVE_OPTIONS)};
        const append = FormData.prototype.append;
        FormData.prototype.append = function (name, value, ...rest) {
          if (name === 'options' && typeof value === 'string') {
            value = JSON.stringify({ ...JSON.parse(value), ...JSON.parse(extra) });
          }
          append.call(this, name, value, ...rest);
        };
      })()`);
    }
    const events = page.waitForResponse(
      (response) => /\/api\/v1\/jobs\/job_[a-z0-9]+\/events/.test(response.url()) && response.status() === 200,
    );
    const created = page.waitForResponse(
      (response) => response.url().endsWith('/api/v1/jobs') && response.request().method() === 'POST',
    );
    await page.getByRole('button', { name: 'Bắt đầu lồng tiếng' }).click();
    const createdResponse = await created;
    expect(createdResponse.status(), await createdResponse.text()).toBe(201);
    await expect(page).toHaveURL(/\/jobs\/job_[a-z0-9]+$/);
    jobId = /\/jobs\/(job_[a-z0-9]+)/.exec(page.url())?.[1] ?? '';
    expect(jobId).not.toBe('');
    const stream = await events;
    expect(stream.headers()['content-type']).toContain('text/event-stream');
    // Tracker theo đủ các khâu tới Ghép thành video và mục cuối Xem video lồng tiếng.
    await expect(page.getByRole('list', { name: 'Các bước hệ thống xử lý' }).getByRole('listitem')).toHaveCount(8);
    // Credit được giữ tạm ngay khi tạo video (video 1 phút = 1 credit): balance đã trừ phần giữ.
    await expect(balanceChip(page)).toHaveAccessibleName(/^Số dư 9 credit/);
    expect(await credits(page.request)).toMatchObject({ balance: 9, held: 1 });
    // Job chạy một mạch không dừng chờ người dùng; SSE báo xong thì trang tự mở trang video.
    await expect(page).toHaveURL(`/jobs/${jobId}/result`, { timeout: DUB_TIMEOUT });
  });

  await test.step('trang video: MP4 tải được, credit bị trừ', async () => {
    await expect(page.getByText('Đã lồng tiếng xong', { exact: true })).toBeVisible({ timeout: STAGE_TIMEOUT });
    await expect(page.getByRole('heading', { level: 2, name: 'Xem video lồng tiếng' })).toBeVisible();
    const link = page.getByRole('link', { name: 'Tải video MP4' });
    await expect(link).toBeVisible();
    const downloading = page.waitForEvent('download');
    await link.click();
    const download = await downloading;
    expect(download.suggestedFilename()).toMatch(/\.mp4$/);
    const file = await download.path();
    expect(statSync(file).size).toBeGreaterThan(100_000);
    // Hộp ftyp của MP4 nằm ở byte 4–8.
    expect(readFileSync(file).subarray(4, 8).toString('latin1')).toBe('ftyp');
    if (process.env.LIVE_DOWNLOAD_TO) copyFileSync(file, path.resolve(REPO, process.env.LIVE_DOWNLOAD_TO));

    // Phần giữ tạm đã chuyển thành trừ thật: số dư 9, không còn giữ tạm.
    await expect.poll(() => credits(page.request), { timeout: 30_000 }).toMatchObject({ balance: 9, held: 0 });
    await page.reload();
    await expect(balanceChip(page)).toHaveAccessibleName(/^Số dư 9 credit/);
  });

  await test.step('Cài đặt → Sửa phụ đề: sửa một câu rồi về video', async () => {
    await page.getByRole('button', { name: 'Cài đặt' }).click();
    const settings = page.getByRole('dialog', { name: 'Cài đặt video' });
    await settings.getByRole('link', { name: /^Sửa phụ đề/ }).click();
    await expect(page).toHaveURL(`/jobs/${jobId}/editor`);
    await expect(page.getByRole('heading', { level: 2, name: 'Sửa phụ đề' })).toBeVisible();
    const list = page.getByRole('list', { name: 'Các câu phụ đề' });
    await expect(list).toBeVisible({ timeout: STAGE_TIMEOUT });
    const box = list.getByRole('textbox', { name: 'Tiếng Việt' });
    await expect(box).toBeEditable({ timeout: STAGE_TIMEOUT });
    const saved = page.waitForResponse(
      (response) => /\/segments\/seg_[a-z0-9]+$/.test(response.url()) && response.request().method() === 'PATCH',
    );
    await box.fill(EDITED_LINE);
    expect((await saved).ok()).toBe(true);
    await expect(list.getByRole('status').filter({ hasText: 'Đã lưu' })).toBeVisible();
    await page.getByRole('link', { name: 'Về video' }).click();
    await expect(page).toHaveURL(`/jobs/${jobId}/result`);
  });

  await test.step('Tạo lại video: chỉ đọc lại câu đã sửa, miễn phí', async () => {
    const banner = page.getByRole('status').filter({ hasText: 'Video chưa có câu bạn vừa sửa' });
    await expect(banner).toBeVisible({ timeout: 30_000 });
    await expect(banner).toContainText('Tạo lại video miễn phí');
    await banner.getByRole('button', { name: 'Tạo lại video' }).click();
    const rebuilding = page.getByRole('status').filter({ hasText: 'Đang tạo lại video với các thay đổi' });
    await expect(rebuilding).toBeVisible();
    // Bản hiện tại vẫn tải được trong lúc tạo lại.
    await expect(page.getByRole('link', { name: 'Tải video MP4' })).toBeVisible();
    await expect(rebuilding).toBeHidden({ timeout: STAGE_TIMEOUT });
    await expect(banner).toBeHidden();
    await expect(page.getByText('Đã lồng tiếng xong', { exact: true })).toBeVisible();

    // Câu đã sửa được dùng cho video (phụ đề lưu trong job).
    const segments = await page.request.get(`/api/v1/jobs/${jobId}/segments`);
    expect(segments.ok()).toBe(true);
    expect(JSON.stringify(await segments.json())).toContain(EDITED_LINE);
    // Tạo lại sau khi sửa không trừ thêm credit (rerun_edited: free).
    expect(await credits(page.request)).toMatchObject({ balance: 9, held: 0 });
  });

  await test.step('quản trị: đăng nhập TOTP, điều chỉnh credit kèm lý do, mở Hệ thống', async () => {
    const adminEmail = `admin_${stamp}@example.com`;
    const adminPassword = `QuanTri@${stamp}`;
    const created = serverPython(
      ['-m', 'app.users.create', '--email', adminEmail, '--role', 'admin', '--display-name', 'Quản trị thử',
        '--no-qr', '--password-stdin'],
      `${adminPassword}\n`,
    );
    const secret = /secret: ([A-Z2-7]+)/.exec(created)?.[1] ?? '';
    expect(secret, created).not.toBe('');
    const totp = () => serverPython(['-c', 'import sys, pyotp; print(pyotp.TOTP(sys.argv[1]).now())', secret]).trim();

    // Phiên quản trị ở một ngữ cảnh trình duyệt riêng, không đè phiên của người dùng.
    const context = await browser.newContext();
    const admin = await context.newPage();
    watch(admin, 'admin');
    await admin.goto('/admin/login');
    await expect(admin.getByRole('heading', { level: 1, name: 'Đăng nhập khu quản trị' })).toBeVisible();
    await admin.getByLabel('Email quản trị').fill(adminEmail);
    await admin.getByLabel('Mật khẩu', { exact: true }).fill(adminPassword);
    await admin.getByLabel('Mã xác thực 6 số').fill(totp());
    await admin.getByRole('button', { name: 'Vào khu quản trị' }).click();
    await expect(admin.getByRole('heading', { level: 1, name: 'Tổng quan' })).toBeVisible();

    await admin.goto('/admin/users');
    await admin.getByLabel('Tìm theo tên hoặc email').fill(email);
    await admin.getByRole('button', { name: `Xem chi tiết ${displayName}` }).click();
    await expect(admin.getByRole('heading', { level: 2, name: displayName })).toBeVisible();
    await expect(admin.getByRole('region', { name: `Số dư của ${displayName}` }).getByText('9', { exact: true }))
      .toBeVisible();
    await admin.getByRole('tab', { name: 'Điều chỉnh credit' }).click();
    await admin.getByLabel('Số credit').fill('5');
    await expect(admin.getByText('9 → 14 credit')).toBeVisible();
    await admin.getByRole('textbox', { name: /^Lý do/ }).fill('Tặng thêm sau buổi thử nghiệm');
    await admin.getByRole('button', { name: 'Xem lại trước khi lưu' }).click();
    const confirm = admin.getByRole('alertdialog', { name: `Cộng 5 credit cho ${displayName}?` });
    await expect(confirm.getByText('Lý do: “Tặng thêm sau buổi thử nghiệm”')).toBeVisible();
    await confirm.getByRole('button', { name: 'Lưu điều chỉnh' }).click();
    await expect(admin.getByText(`Đã cộng 5 credit cho ${displayName}. Số dư mới: 14 credit.`)).toBeVisible();
    expect(await credits(page.request)).toMatchObject({ balance: 14, held: 0 });

    await admin.goto('/admin/system');
    await expect(admin.getByRole('heading', { level: 1, name: 'Hệ thống' })).toBeVisible();
    await expect(admin.getByRole('heading', { name: 'Mọi thứ hoạt động bình thường' })).toBeVisible();
    // admin_session đọc được capabilities (ADR 0980): thanh chỗ trong hàng chờ có số chỗ tối đa.
    await admin.getByRole('tab', { name: 'Hàng chờ' }).click();
    await expect(admin.getByText(/Đang dùng \d+ trên 5 chỗ/)).toBeVisible();
    await context.close();
  });

  // 401 của GET /auth/me trước khi đăng nhập là bình thường; mọi lỗi khác trên trình duyệt là lỗi thật.
  expect(errors.filter((line) => !line.includes('status of 401'))).toEqual([]);
});
