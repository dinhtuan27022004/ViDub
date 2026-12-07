/**
 * Ngăn kéo "Cách xưng hô" trong Duyệt phụ đề (docs/adr/1009): máy tự chọn cách xưng hô trước khi dịch, người dùng
 * sửa ma trận ở đây; liên kết cũ /jobs/:jobId/address chuyển về Duyệt phụ đề và mở sẵn ngăn kéo.
 */
import { expect, test, type Page, type Request } from '@playwright/test';

import { API, baseRoutes, makeJob, outputsList, reviewSegments, segmentList, serveMedia } from './fixtures/editorResult';
import { JOB_ID, matrix } from './fixtures/speakersAddress';
import { errorBody, mockApi, type MockRoutes } from './mockApi';

const EDITOR = `/jobs/${JOB_ID}/editor`;

/** Job đã dịch, ma trận version 3 đã duyệt. */
const REVIEWED = makeJob('awaiting_review', { address_matrix: { status: 'ready', version: 3, approved_version: 3 } });

function routes(extra: MockRoutes = {}, job = REVIEWED): MockRoutes {
  return {
    ...baseRoutes(job),
    [`GET ${API}/segments`]: { body: segmentList(reviewSegments()) },
    [`GET ${API}/outputs`]: { body: outputsList(false) },
    [`GET ${API}/address-matrix`]: { body: matrix({ approved_version: 3 }) },
    ...extra,
  };
}

function json(request: Request): unknown {
  return JSON.parse(request.postData() ?? 'null');
}

/** Response của PUT: ma trận version 4 với ô Nhân vật 3 gọi Nhân vật 2 đã sửa thành "anh". */
function saved(stale = 0) {
  const m = matrix();
  return {
    job_id: JOB_ID,
    version: 4,
    status: 'ready',
    approved_version: 3,
    self_terms: m.self_terms,
    cells: m.cells.map((c) => (c.from === 'spk_2' && c.to === 'spk_1' ? { ...c, term: 'anh', edited: true } : c)),
    stale_segments: stale,
  };
}

/** Giả lập API rồi phục vụ media (đăng ký sau mockApi để được ưu tiên). */
async function setup(page: Page, all: MockRoutes) {
  const api = await mockApi(page, all);
  await serveMedia(page, null);
  return api;
}

const drawerOf = (page: Page) => page.getByRole('dialog', { name: 'Cách xưng hô' });

async function openDrawer(page: Page) {
  await page.goto(EDITOR);
  await page.getByRole('button', { name: 'Xưng hô' }).click();
  const drawer = drawerOf(page);
  await expect(drawer.getByRole('table', { name: 'Người ở hàng gọi người ở cột như thế nào' })).toBeVisible();
  return drawer;
}

test.describe('Duyệt phụ đề: ngăn kéo Cách xưng hô', () => {
  test('liên kết cũ /address chuyển sang Duyệt phụ đề và mở sẵn ngăn kéo; Đóng thì bỏ ?xung-ho', async ({ page }) => {
    const api = await setup(page, routes());
    await page.goto(`/jobs/${JOB_ID}/address`);
    await expect(page).toHaveURL(`${EDITOR}?xung-ho=1`);
    await expect(page).toHaveTitle('Duyệt phụ đề · Lồng Tiếng Việt');
    const drawer = drawerOf(page);
    await expect(drawer).toBeVisible();
    await expect(drawer.getByRole('textbox', { name: 'Lão Trương gọi Nhân vật 2 là' })).toHaveValue('anh');
    await expect(drawer.getByText('Ví dụ: Nhân vật 2 gọi Lão Trương là “ông”.')).toBeVisible();

    await drawer.getByRole('button', { name: 'Đóng' }).click();
    await expect(drawer).toHaveCount(0);
    await expect(page).toHaveURL(EDITOR);
    expect(api.unexpected).toEqual([]);
  });

  test('nút Xưng hô mở ngăn kéo; sửa ô rồi rời ô thì PUT kèm version', async ({ page }) => {
    const bodies: unknown[] = [];
    const api = await setup(
      page,
      routes({
        [`PUT ${API}/address-matrix`]: (request) => {
          bodies.push(json(request));
          return { body: saved(5) };
        },
      }),
    );
    const drawer = await openDrawer(page);
    // Bản đang có đã được duyệt: chưa có gì để áp dụng.
    const apply = drawer.getByRole('button', { name: 'Áp dụng' });
    await expect(apply).toBeDisabled();

    const cell = drawer.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' });
    await cell.fill('anh');
    await expect(drawer.getByText('Ví dụ: Nhân vật 3 gọi Nhân vật 2 là “anh”.')).toBeVisible();
    await cell.blur();
    await expect.poll(() => bodies.length).toBe(1);
    expect(bodies[0]).toEqual({ version: 3, cells: [{ from: 'spk_2', to: 'spk_1', term: 'anh' }] });
    await expect(drawer.getByRole('button', { name: 'Về gợi ý cho cách Nhân vật 3 gọi Nhân vật 2' })).toBeVisible();
    // Bản đã lưu (4) mới hơn bản đã duyệt (3): Áp dụng bấm được.
    await expect(apply).toBeEnabled();
    expect(api.unexpected).toEqual([]);
  });

  test('409 VERSION_CONFLICT: báo "Cách xưng hô vừa được thay đổi", giữ ô đang sửa, Lưu các ô của tôi gửi lại', async ({
    page,
  }) => {
    const versions: number[] = [];
    await setup(
      page,
      routes({
        [`PUT ${API}/address-matrix`]: (request) => {
          const body = json(request) as { version: number };
          versions.push(body.version);
          if (body.version === 3) {
            return {
              status: 409,
              body: errorBody('VERSION_CONFLICT', 'Ma trận đã đổi', {
                current: matrix({ version: 7, approved_version: 3 }),
              }),
            };
          }
          return { body: { ...saved(), version: 8 } };
        },
      }),
    );
    const drawer = await openDrawer(page);
    const cell = drawer.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' });
    await cell.fill('anh');
    await cell.blur();
    const alert = drawer.getByRole('alert').filter({ hasText: 'Cách xưng hô vừa được thay đổi' });
    await expect(alert).toBeVisible();
    await expect(alert.getByRole('button', { name: 'Dùng bản mới' })).toBeVisible();
    await expect(cell).toHaveValue('anh');
    await expect(page.getByText('VERSION_CONFLICT')).toHaveCount(0);

    await alert.getByRole('button', { name: 'Lưu các ô của tôi' }).click();
    await expect(alert).toHaveCount(0);
    expect(versions).toEqual([3, 7]);
  });

  test('Áp dụng khi video đã dịch: duyệt kèm version, báo số câu đang dịch lại', async ({ page }) => {
    let approveBody: unknown = null;
    await setup(
      page,
      routes({
        [`PUT ${API}/address-matrix`]: { body: saved(5) },
        [`POST ${API}/address-matrix/approve`]: (request) => {
          approveBody = json(request);
          return {
            status: 202,
            body: {
              job_id: JOB_ID,
              status: 'awaiting_review',
              approved_version: 4,
              tasks: [
                { task_id: 'task_8m2q5w7c', action: 'retranslate', segments: 3, status: 'queued' },
                { task_id: 'task_9n3r6x8d', action: 'retranslate', segments: 2, status: 'queued' },
              ],
              kept_manual_edits: 0,
            },
          };
        },
      }),
    );
    const drawer = await openDrawer(page);
    const cell = drawer.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' });
    await cell.fill('anh');
    await cell.blur();
    const apply = drawer.getByRole('button', { name: 'Áp dụng' });
    await expect(apply).toBeEnabled();
    await apply.click();

    const done = drawer.getByText('Đã áp dụng cách xưng hô');
    await expect(done).toBeVisible();
    await expect(drawer.getByText(/Đang dịch lại 5 câu theo cách xưng hô mới/)).toBeVisible();
    expect(approveBody).toEqual({ version: 4 });
    // Đã duyệt bản hiện tại: không còn gì để áp dụng.
    await expect(apply).toBeDisabled();
  });

  test('video còn chờ xác nhận nhân vật: báo hệ thống đang chọn cách xưng hô, không cho Áp dụng', async ({ page }) => {
    let current = matrix({ status: 'suggesting', cells: [] });
    const waiting = makeJob('awaiting_speakers', {
      address_matrix: { status: 'suggesting', version: 1, approved_version: null },
    });
    await setup(page, routes({ [`GET ${API}/address-matrix`]: () => ({ body: current }) }, waiting));
    await page.goto(`${EDITOR}?xung-ho=1`);
    const drawer = drawerOf(page);
    await expect(drawer.getByText('Hệ thống đang chọn cách xưng hô')).toBeVisible();
    await expect(drawer.getByRole('table')).toHaveCount(0);
    await expect(drawer.getByRole('button', { name: 'Áp dụng' })).toBeDisabled();

    // Gợi ý xong nhưng job vẫn chờ nhân vật: bảng hiện, chưa duyệt bản nào mà Áp dụng vẫn khoá.
    current = matrix();
    await page.reload();
    await expect(drawer.getByRole('table', { name: 'Người ở hàng gọi người ở cột như thế nào' })).toBeVisible();
    await expect(drawer.getByText('Hệ thống đang chọn cách xưng hô')).toBeVisible();
    await expect(drawer.getByRole('button', { name: 'Áp dụng' })).toBeDisabled();
  });
});
