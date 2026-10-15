import { expect, test, type Request } from '@playwright/test';

import { job, JOB_ID, JOB_PATH, matrix, SHELL, sse } from './fixtures/speakersAddress';
import { errorBody, mockApi, type MockRoutes } from './mockApi';

const PAGE = `/jobs/${JOB_ID}/address`;

function routes(extra: MockRoutes = {}): MockRoutes {
  const waiting = job('awaiting_speakers', { address_matrix: { status: 'ready', version: 3, approved_version: null } });
  return {
    ...SHELL,
    [`GET ${JOB_PATH}`]: { body: waiting },
    [`GET ${JOB_PATH}/events`]: sse(waiting),
    [`GET ${JOB_PATH}/address-matrix`]: { body: matrix() },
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
    approved_version: null,
    self_terms: m.self_terms,
    cells: m.cells.map((c) => (c.from === 'spk_2' && c.to === 'spk_1' ? { ...c, term: 'anh', edited: true } : c)),
    stale_segments: stale,
  };
}

test('bảng người nói × người nghe gọn: số câu, Gợi ý, Tự xưng trong title và chữ ẩn, "—" cho cặp không nói với nhau', async ({
  page,
}) => {
  const api = await mockApi(page, routes());
  await page.goto(PAGE);
  await expect(page).toHaveTitle('Ma trận xưng hô · Lồng Tiếng Việt');
  await expect(page.locator('li[aria-current="step"]')).toHaveText(/Ma trận xưng hô/);

  const table = page.getByRole('table', { name: 'Người ở hàng gọi người ở cột như thế nào' });
  await expect(table.getByRole('columnheader')).toHaveText([
    'Người nói ↓ · Người nghe →',
    /Lão Trương/,
    /Nhân vật 2/,
    /Nhân vật 3/,
    /Cả nhóm/,
  ]);
  // Mô tả quan hệ không hiện dưới tên: nằm trong title của ô tiêu đề hàng và chữ ẩn.
  await expect(table.getByRole('rowheader')).toHaveText([
    /Lão Trương, Nam · lớn tuổi/,
    /Nhân vật 2, Nam · trẻ hơn/,
    /Nhân vật 3, Chưa rõ · cấp trên/,
  ]);
  await expect(table.getByRole('rowheader').first()).toHaveAttribute('title', 'Lão Trương · Nam · lớn tuổi');
  const ltToN2 = table.getByRole('textbox', { name: 'Lão Trương gọi Nhân vật 2 là' });
  await expect(ltToN2).toHaveValue('anh');
  // Số câu và "Gợi ý" không hiện chữ nhỏ dưới ô: là mô tả của ô nhập và title của ô.
  await expect(ltToN2).toHaveAccessibleDescription('31 câu · Gợi ý');
  await expect(page.locator('[title="Lão Trương gọi Nhân vật 2 · 31 câu · Gợi ý"]')).toHaveCount(1);
  await expect(table.getByRole('textbox', { name: 'Nhân vật 2 gọi Lão Trương là' })).toHaveValue('ông');
  const ltSelf = table.getByRole('textbox', { name: 'Lão Trương tự xưng là' });
  await expect(ltSelf).toHaveValue('tôi');
  await expect(ltSelf).toHaveAccessibleDescription('Tự xưng · Gợi ý');
  const firstRow = table.getByRole('row').nth(1);
  await expect(firstRow.getByText('Lão Trương và Cả nhóm: hai nhân vật này không nói chuyện trực tiếp')).toBeAttached();
  await expect(table.getByRole('textbox', { name: 'Lão Trương gọi Cả nhóm là' })).toHaveCount(0);

  // Banner ví dụ theo ô đang chọn: mặc định cặp nói nhiều nhất.
  await expect(page.getByText('Ví dụ: Nhân vật 2 gọi Lão Trương là “ông”.')).toBeVisible();
  await table.getByRole('textbox', { name: 'Nhân vật 3 tự xưng là' }).focus();
  await expect(page.getByText('Ví dụ: Nhân vật 3 tự xưng là “tôi”.')).toBeVisible();
  expect(api.unexpected).toEqual([]);
});

test('sửa ô rồi rời ô thì PUT kèm version; ô hiện "Về gợi ý", bấm thì gửi term null', async ({ page }) => {
  const bodies: unknown[] = [];
  await mockApi(
    page,
    routes({
      [`PUT ${JOB_PATH}/address-matrix`]: (request) => {
        const body = json(request) as { version: number };
        bodies.push(body);
        if (body.version === 4) {
          return { body: { ...saved(), version: 5, cells: matrix().cells } };
        }
        return { body: saved() };
      },
    }),
  );
  await page.goto(PAGE);
  const cell = page.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' });
  await cell.fill('anh');
  await expect(page.getByText('Ví dụ: Nhân vật 3 gọi Nhân vật 2 là “anh”.')).toBeVisible();
  await cell.blur();
  await expect.poll(() => bodies.length).toBe(1);
  expect(bodies[0]).toEqual({ version: 3, cells: [{ from: 'spk_2', to: 'spk_1', term: 'anh' }] });

  const reset = page.getByRole('button', { name: 'Về gợi ý cho cách Nhân vật 3 gọi Nhân vật 2' });
  await expect(reset).toBeVisible();
  await expect(reset).toHaveAttribute('title', 'Về gợi ý');
  await expect(cell).toHaveAccessibleDescription(/^\d+ câu$/);
  await reset.click();
  await expect.poll(() => bodies.length).toBe(2);
  expect(bodies[1]).toEqual({ version: 4, cells: [{ from: 'spk_2', to: 'spk_1', term: null }] });
  await expect(cell).toHaveValue('cậu');
  await expect(reset).toHaveCount(0);
});

test('409 VERSION_CONFLICT: lấy bản trên máy chủ, giữ ô đang sửa và cho chọn', async ({ page }) => {
  let puts = 0;
  await mockApi(
    page,
    routes({
      [`PUT ${JOB_PATH}/address-matrix`]: (request) => {
        puts += 1;
        const body = json(request) as { version: number };
        if (body.version === 3) {
          return {
            status: 409,
            body: errorBody('VERSION_CONFLICT', 'Ma trận đã đổi', { current: matrix({ version: 7 }) }),
          };
        }
        return { body: { ...saved(), version: 8 } };
      },
    }),
  );
  await page.goto(PAGE);
  const cell = page.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' });
  await cell.fill('anh');
  await cell.blur();
  const alert = page.getByRole('alert').filter({ hasText: 'Ma trận vừa được thay đổi' });
  await expect(alert).toBeVisible();
  await expect(cell).toHaveValue('anh');
  await expect(page.getByText('VERSION_CONFLICT')).toHaveCount(0);

  await alert.getByRole('button', { name: 'Lưu các ô của tôi' }).click();
  await expect(alert).toHaveCount(0);
  expect(puts).toBe(2);
});

test('Tiếp tục: lưu ô còn sửa dở, duyệt, hộp "Đang dịch phụ đề" chạy rồi mở Duyệt phụ đề', async ({ page }) => {
  let approved = false;
  let approveBody: unknown = null;
  let putBody: unknown = null;
  const reviewed = job('awaiting_review', { address_matrix: { status: 'ready', version: 4, approved_version: 4 } });
  await mockApi(
    page,
    routes({
      [`GET ${JOB_PATH}`]: () => ({
        body: approved
          ? reviewed
          : job('awaiting_speakers', { address_matrix: { status: 'ready', version: 3, approved_version: null } }),
      }),
      // Trình duyệt nối lại SSE sau 300 ms; sau khi duyệt, ảnh chụp mới báo job đã dịch xong.
      [`GET ${JOB_PATH}/events`]: () =>
        approved
          ? sse(reviewed, 300)
          : sse(
              job('awaiting_speakers', { address_matrix: { status: 'ready', version: 3, approved_version: null } }),
              300,
            ),
      [`PUT ${JOB_PATH}/address-matrix`]: (request) => {
        putBody = json(request);
        return { body: saved() };
      },
      [`POST ${JOB_PATH}/address-matrix/approve`]: (request) => {
        approveBody = json(request);
        approved = true;
        return {
          status: 202,
          body: { job_id: JOB_ID, status: 'queued', next_stage: 'translate', approved_version: 4, queue_position: 1 },
        };
      },
    }),
  );
  await page.goto(PAGE);
  await page.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' }).fill('anh');
  await page.getByRole('button', { name: 'Tiếp tục' }).click();

  const dialog = page.getByRole('dialog', { name: 'Đang dịch phụ đề' });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText('Dịch lời thoại sang tiếng Việt', { exact: true })).toBeVisible();
  await expect(page).toHaveURL(`/jobs/${JOB_ID}/editor`, { timeout: 20_000 });
  expect(putBody).toEqual({ version: 3, cells: [{ from: 'spk_2', to: 'spk_1', term: 'anh' }] });
  expect(approveBody).toEqual({ version: 4 });
});

test('video đã dịch: lưu ô báo số câu sẽ dịch lại; Tiếp tục duyệt rồi mở thẳng Duyệt phụ đề', async ({ page }) => {
  let approveBody: unknown = null;
  const reviewed = job('awaiting_review', { address_matrix: { status: 'ready', version: 3, approved_version: 3 } });
  await mockApi(
    page,
    routes({
      [`GET ${JOB_PATH}`]: { body: reviewed },
      [`GET ${JOB_PATH}/events`]: sse(reviewed),
      [`GET ${JOB_PATH}/address-matrix`]: { body: matrix({ approved_version: 3 }) },
      [`PUT ${JOB_PATH}/address-matrix`]: { body: { ...saved(5), approved_version: 3 } },
      [`POST ${JOB_PATH}/address-matrix/approve`]: (request) => {
        approveBody = json(request);
        return {
          status: 202,
          body: {
            job_id: JOB_ID,
            status: 'awaiting_review',
            approved_version: 4,
            tasks: [{ task_id: 'task_8m2q5w7c', action: 'retranslate', segments: 5, status: 'queued' }],
            kept_manual_edits: 0,
          },
        };
      },
    }),
  );
  await page.goto(PAGE);
  const cell = page.getByRole('textbox', { name: 'Nhân vật 3 gọi Nhân vật 2 là' });
  await cell.fill('anh');
  await cell.blur();
  await expect(page.getByText('5 câu sẽ được dịch lại theo cách xưng hô mới khi bạn bấm Tiếp tục.')).toBeVisible();
  await page.getByRole('button', { name: 'Tiếp tục' }).click();
  await expect(page).toHaveURL(`/jobs/${JOB_ID}/editor`);
  expect(approveBody).toEqual({ version: 4 });
});

test('chưa xác nhận nhân vật (404) thì mời quay lại Thông tin nhân vật', async ({ page }) => {
  await mockApi(
    page,
    routes({
      [`GET ${JOB_PATH}/address-matrix`]: {
        status: 404,
        body: errorBody('ADDRESS_MATRIX_NOT_FOUND', 'Chưa có ma trận'),
      },
    }),
  );
  await page.goto(PAGE);
  await expect(page.getByRole('heading', { name: 'Ma trận xưng hô chưa sẵn sàng' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Mở Thông tin nhân vật' })).toHaveAttribute(
    'href',
    `/jobs/${JOB_ID}/speakers`,
  );
  await expect(page.getByRole('button', { name: 'Tiếp tục' })).toBeDisabled();
  await expect(page.getByText('ADDRESS_MATRIX_NOT_FOUND')).toHaveCount(0);
});

test('đang gợi ý (status suggesting) thì chờ, không cho Tiếp tục', async ({ page }) => {
  await mockApi(
    page,
    routes({ [`GET ${JOB_PATH}/address-matrix`]: { body: matrix({ status: 'suggesting', cells: [] }) } }),
  );
  await page.goto(PAGE);
  await expect(page.getByText('Hệ thống đang gợi ý cách xưng hô')).toBeVisible();
  await expect(page.getByRole('table')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Tiếp tục' })).toBeDisabled();
});
