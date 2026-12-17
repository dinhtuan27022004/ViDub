/**
 * Cách xưng hô trong Sửa phụ đề (docs/adr/1009, 1033): máy tự chọn cách xưng hô trước khi dịch; người dùng đổi ở nút
 * xưng hô đầu thẻ câu (áp dụng ngay cho cặp nhân vật đó) hoặc ở ngăn kéo bảng mọi cặp (áp dụng khi bấm nút hoặc đóng).
 * Phụ đề các câu liên quan được máy sửa theo; liên kết cũ /jobs/:jobId/address mở sẵn ngăn kéo.
 */
import { expect, test, type Page, type Request } from '@playwright/test';

import { API, baseRoutes, makeJob, outputsList, reviewSegments, segmentList, serveMedia, task } from './fixtures/editorResult';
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
    suggested_self_terms: m.suggested_self_terms,
    speakers: m.speakers,
    cells: m.cells.map((c) => (c.from === 'spk_2' && c.to === 'spk_1' ? { ...c, term: 'anh', edited: true } : c)),
    stale_segments: stale,
  };
}

/** 202 của approve khi job đã dịch: một task retranslate gồm mọi câu đổi xưng hô. */
function approved(segments: number, kept: number) {
  return {
    job_id: JOB_ID,
    status: 'awaiting_review',
    approved_version: 4,
    tasks: [{ task_id: 'task_8m2q5w7c', action: 'retranslate', segments, status: 'queued' }],
    kept_manual_edits: kept,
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
  await expect(drawer.getByRole('group', { name: 'Cách các nhân vật xưng hô' })).toBeVisible();
  return drawer;
}

test.describe('Duyệt phụ đề: ngăn kéo Cách xưng hô', () => {
  test('liên kết cũ /address chuyển sang Duyệt phụ đề và mở sẵn ngăn kéo; Đóng thì bỏ ?xung-ho', async ({ page }) => {
    const api = await setup(page, routes());
    await page.goto(`/jobs/${JOB_ID}/address`);
    await expect(page).toHaveURL(`${EDITOR}?xung-ho=1`);
    await expect(page).toHaveTitle('Sửa phụ đề · Lồng Tiếng Việt');
    const drawer = drawerOf(page);
    await expect(drawer).toBeVisible();
    await expect(drawer.getByRole('textbox', { name: 'Lão Trương gọi Nhân vật 2 là' })).toHaveValue('anh');
    // Ma trận: hàng là người nói, cột là người được gọi (kèm Cả nhóm vì có câu nói với cả nhóm), ô chéo là tự xưng
    // kèm chữ "tự xưng", mỗi ô có số câu; cặp không nói với nhau để trống; không còn băng "Ví dụ".
    const table = drawer.getByRole('table', { name: /Người ở hàng gọi người ở cột/ });
    await expect(table.getByRole('columnheader')).toHaveText([
      /Người nói.*gọi/,
      /Lão Trương$/,
      /Nhân vật 2$/,
      /Nhân vật 3$/,
      /Cả nhóm$/,
    ]);
    const laoRow = table.getByRole('row').filter({ has: page.getByRole('rowheader', { name: /Lão Trương/ }) });
    await expect(laoRow.getByRole('textbox', { name: 'Lão Trương tự xưng là' })).toHaveValue('tôi');
    await expect(laoRow.getByText('tự xưng', { exact: true })).toBeVisible();
    await expect(laoRow.getByText('31 câu', { exact: true })).toBeVisible();
    await expect(laoRow.getByText('Lão Trương và Cả nhóm không nói chuyện trực tiếp')).toBeAttached();
    await expect(drawer.getByRole('textbox', { name: 'Nhân vật 2 gọi Lão Trương là' })).toHaveValue('ông');
    await expect(drawer.getByRole('textbox', { name: 'Nhân vật 3 gọi cả nhóm là' })).toHaveValue('mọi người');
    await expect(drawer.getByText(/^Ví dụ:/)).toHaveCount(0);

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
    const apply = drawer.getByRole('button', { name: 'Sửa phụ đề theo bảng này' });
    await expect(apply).toBeDisabled();

    const cell = drawer.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' });
    await cell.fill('anh');
    await cell.blur();
    await expect.poll(() => bodies.length).toBe(1);
    expect(bodies[0]).toEqual({ version: 3, cells: [{ from: 'spk_2', to: 'spk_1', term: 'anh' }] });
    await expect(drawer.getByRole('button', { name: 'Về gợi ý cho cách Nhân vật 3 gọi Nhân vật 2' })).toBeVisible();
    // Bản đã lưu (4) mới hơn bản đã duyệt (3): bấm được.
    await expect(apply).toBeEnabled();
    expect(api.unexpected).toEqual([]);
  });

  test('sửa giới tính: bấm Nữ thì lưu ngay, từ gọi đổi theo và báo đã đổi gì; đóng ngăn là sửa phụ đề', async ({
    page,
  }) => {
    const bodies: unknown[] = [];
    let approveBody: unknown = null;
    await setup(
      page,
      routes({
        [`PUT ${API}/address-matrix`]: (request) => {
          bodies.push(json(request));
          const m = matrix();
          return {
            body: {
              ...saved(45),
              speakers: m.speakers.map((sp) =>
                sp.id === 'spk_0' ? { ...sp, relation: { ...sp.relation, gender: 'female' } } : sp,
              ),
              cells: m.cells.map((c) => (c.to === 'spk_0' ? { ...c, term: 'bà', suggested_term: 'bà' } : c)),
            },
          };
        },
        [`POST ${API}/address-matrix/approve`]: (request) => {
          approveBody = json(request);
          return { status: 202, body: approved(45, 0) };
        },
        'GET /api/v1/tasks/task_8m2q5w7c': { body: task('task_8m2q5w7c', 'retranslate', 'queued') },
      }),
    );
    const drawer = await openDrawer(page);
    const gender = drawer.getByRole('radiogroup', { name: 'Giới tính của Lão Trương' });
    await expect(gender.getByRole('radio', { name: 'Nam' })).toBeChecked();
    await gender.getByText('Nữ', { exact: true }).click();
    await expect.poll(() => bodies.length).toBe(1);
    expect(bodies[0]).toEqual({ version: 3, genders: { spk_0: 'female' } });
    await expect(drawer.getByRole('textbox', { name: 'Nhân vật 2 gọi Lão Trương là' })).toHaveValue('bà');
    await expect(drawer.getByRole('status').filter({ hasText: 'Lão Trương:' })).toHaveText(
      'Lão Trương: Đã đổi theo giới tính mới: Nhân vật 2 gọi “ông” → “bà”, Nhân vật 3 gọi “ông” → “bà”.',
    );
    await expect(gender.getByRole('radio', { name: 'Nữ' })).toBeChecked();

    // Đóng ngăn: áp dụng luôn, máy sửa phụ đề theo cách gọi mới.
    await drawer.getByRole('button', { name: 'Đóng' }).click();
    await expect.poll(() => approveBody).toEqual({ version: 4 });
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

  test('bảng xưng hô: bấm Sửa phụ đề theo bảng này thì duyệt, đóng bảng và báo máy đang sửa các câu', async ({ page }) => {
    let approveBody: unknown = null;
    let polls = 0;
    await setup(
      page,
      routes({
        [`PUT ${API}/address-matrix`]: { body: saved(5) },
        [`POST ${API}/address-matrix/approve`]: (request) => {
          approveBody = json(request);
          return { status: 202, body: approved(5, 0) };
        },
        'GET /api/v1/tasks/task_8m2q5w7c': () => {
          polls += 1;
          return { body: task('task_8m2q5w7c', 'retranslate', polls < 2 ? 'queued' : 'done') };
        },
      }),
    );
    const drawer = await openDrawer(page);
    const cell = drawer.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' });
    await cell.fill('anh');
    await cell.blur();
    const apply = drawer.getByRole('button', { name: 'Sửa phụ đề theo bảng này' });
    await expect(apply).toBeEnabled();
    await apply.click();

    await expect(drawer).toHaveCount(0);
    const notice = page.getByRole('status').filter({ hasText: 'Đang sửa phụ đề theo cách xưng hô mới' });
    await expect(notice).toContainText('Đang sửa 5 câu theo cách xưng hô mới, phụ đề tự cập nhật khi xong.');
    expect(approveBody).toEqual({ version: 4 });
    // Task xong: báo đã đổi.
    await expect(page.getByRole('status').filter({ hasText: 'Đã đổi cách xưng hô' })).toBeVisible();
  });

  test('đóng bảng khi còn chỗ sửa chưa áp dụng thì áp dụng luôn', async ({ page }) => {
    const calls: string[] = [];
    await setup(
      page,
      routes({
        [`PUT ${API}/address-matrix`]: () => {
          calls.push('put');
          return { body: saved(5) };
        },
        [`POST ${API}/address-matrix/approve`]: () => {
          calls.push('approve');
          return { status: 202, body: approved(5, 0) };
        },
        'GET /api/v1/tasks/task_8m2q5w7c': { body: task('task_8m2q5w7c', 'retranslate', 'queued') },
      }),
    );
    const drawer = await openDrawer(page);
    await drawer.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' }).fill('anh');
    await drawer.getByRole('button', { name: 'Đóng', exact: true }).click();
    await expect(drawer).toHaveCount(0);
    await expect.poll(() => calls).toEqual(['put', 'approve']);
    await expect(page.getByRole('status').filter({ hasText: 'Đang sửa phụ đề theo cách xưng hô mới' })).toBeVisible();
  });

  test('nút xưng hô ở đầu thẻ câu: đổi từ gọi thì lưu, duyệt ngay và báo câu đã sửa tay chỉ đổi từ xưng hô', async ({
    page,
  }) => {
    const bodies: unknown[] = [];
    let approveBody: unknown = null;
    await setup(
      page,
      routes({
        [`PUT ${API}/address-matrix`]: (request) => {
          bodies.push(json(request));
          const m = matrix();
          return {
            body: {
              ...saved(2),
              cells: m.cells.map((c) => (c.from === 'spk_0' && c.to === 'spk_1' ? { ...c, term: 'cậu', edited: true } : c)),
            },
          };
        },
        [`POST ${API}/address-matrix/approve`]: (request) => {
          approveBody = json(request);
          return { status: 202, body: approved(2, 1) };
        },
        'GET /api/v1/tasks/task_8m2q5w7c': { body: task('task_8m2q5w7c', 'retranslate', 'queued') },
      }),
    );
    await page.goto(EDITOR);
    // Câu đầu (Lão Trương nói với Nhân vật 2) mở sẵn: đầu thẻ có cách xưng hô của cặp này.
    const chip = page.getByRole('button', { name: /^Cách Lão Trương nói với Nhân vật 2: gọi “anh”, xưng “tôi”/ });
    await expect(chip).toBeVisible();
    await chip.click();
    const form = page.getByRole('form', { name: 'Cách Lão Trương nói với Nhân vật 2' });
    const call = form.getByRole('textbox', { name: 'Lão Trương gọi Nhân vật 2 là' });
    await expect(call).toHaveValue('anh');
    const submit = form.getByRole('button', { name: 'Đổi xưng hô' });
    await expect(submit).toBeDisabled();
    await form.getByRole('group', { name: 'Từ gọi hay dùng' }).getByRole('button', { name: 'cậu', exact: true }).click();
    await expect(call).toHaveValue('cậu');
    // Hai câu của cặp này (câu 1 và câu 3) sẽ được sửa.
    await expect(form.getByRole('status')).toContainText('Sẽ sửa 2 câu (các câu Lão Trương nói với Nhân vật 2).');
    await submit.click();

    await expect(form).toHaveCount(0);
    expect(bodies).toEqual([{ version: 3, cells: [{ from: 'spk_0', to: 'spk_1', term: 'cậu' }] }]);
    expect(approveBody).toEqual({ version: 4 });
    const notice = page.getByRole('status').filter({ hasText: 'Đang sửa phụ đề theo cách xưng hô mới' });
    await expect(notice).toContainText('Đang sửa 2 câu');
    await expect(notice).toContainText('1 câu bạn đã sửa tay chỉ đổi từ xưng hô, phần còn lại giữ nguyên.');
    // Câu đang mở nằm trong lô: báo đang đổi xưng hô, khoá ô lời cho tới khi xong.
    await expect(page.getByRole('status').filter({ hasText: 'Đang đổi xưng hô câu này' })).toBeVisible();
  });

  test('nút xưng hô báo lỗi dễ hiểu khi máy còn đang sửa theo lần đổi trước', async ({ page }) => {
    await setup(
      page,
      routes({
        [`PUT ${API}/address-matrix`]: { body: saved(2) },
        [`POST ${API}/address-matrix/approve`]: {
          status: 409,
          body: errorBody('TASK_ALREADY_PENDING', 'Đang có task', { segment_ids: ['seg_00001'] }),
        },
      }),
    );
    await page.goto(EDITOR);
    await page.getByRole('button', { name: /^Cách Lão Trương nói với Nhân vật 2/ }).click();
    const form = page.getByRole('form', { name: 'Cách Lão Trương nói với Nhân vật 2' });
    await form.getByRole('textbox', { name: 'Lão Trương tự xưng là' }).fill('ta');
    await expect(form.getByRole('status')).toContainText('mọi câu của Lão Trương');
    await form.getByRole('button', { name: 'Đổi xưng hô' }).click();
    await expect(page.getByRole('alert').filter({ hasText: 'Máy đang sửa phụ đề theo lần đổi trước' })).toBeVisible();
    // Chưa áp dụng được: hộp sửa vẫn mở để thử lại.
    await expect(form).toBeVisible();
    await expect(page.getByText('TASK_ALREADY_PENDING')).toHaveCount(0);
  });

  test('video còn chờ xác nhận nhân vật: báo hệ thống đang chọn cách xưng hô, chưa cho áp dụng', async ({ page }) => {
    let current = matrix({ status: 'suggesting', cells: [] });
    const waiting = makeJob('awaiting_speakers', {
      address_matrix: { status: 'suggesting', version: 1, approved_version: null },
    });
    await setup(page, routes({ [`GET ${API}/address-matrix`]: () => ({ body: current }) }, waiting));
    await page.goto(`${EDITOR}?xung-ho=1`);
    const drawer = drawerOf(page);
    await expect(drawer.getByText('Hệ thống đang chọn cách xưng hô')).toBeVisible();
    await expect(drawer.getByRole('group', { name: 'Cách các nhân vật xưng hô' })).toHaveCount(0);
    await expect(drawer.getByRole('button', { name: 'Sửa phụ đề theo bảng này' })).toBeDisabled();

    // Gợi ý xong nhưng job vẫn chờ nhân vật: bảng hiện, chưa duyệt bản nào mà nút vẫn khoá.
    current = matrix();
    await page.reload();
    await expect(drawer.getByRole('group', { name: 'Cách các nhân vật xưng hô' })).toBeVisible();
    await expect(drawer.getByText('Hệ thống đang chọn cách xưng hô')).toBeVisible();
    await expect(drawer.getByRole('button', { name: 'Sửa phụ đề theo bảng này' })).toBeDisabled();
  });
});
