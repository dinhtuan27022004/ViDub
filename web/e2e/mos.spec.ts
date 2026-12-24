import { expect, test, type Page, type Request } from '@playwright/test';

import { errorBody, mockApi } from './mockApi';
import { mockAudio, MOS_SESSION_ID, MOS_SET, mosSession } from './fixtures/voicesCreditsMos';

const STORAGE_KEY = `vidub.mos.${MOS_SET}`;
/** Trang kiểm tra link ngay khi mở (docs/adr/1041). */
const SET_STATUS = `GET /api/v1/eval/mos/sets/${MOS_SET}/status`;
const SET_OPEN = { [SET_STATUS]: { body: { set_id: MOS_SET, status: 'open' } } };

async function rememberSession(page: Page) {
  await page.addInitScript(
    ([key, sid]) => window.localStorage.setItem(key, JSON.stringify({ sessionId: sid })),
    [STORAGE_KEY, MOS_SESSION_ID] as const,
  );
}

async function answer(page: Page, value: string) {
  await page.getByRole('button', { name: new RegExp(`^${value}\\s`) }).click();
}

test('khảo sát từ đầu trên điện thoại: biệt danh, kiểm tra tai nghe, chấm 2 câu, nhận mã lượt trả lời', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  let created: unknown = null;
  const ratings: unknown[] = [];
  const api = await mockApi(page, {
    ...SET_OPEN,
    'POST /api/v1/eval/mos/sessions': (req: Request) => {
      created = req.postDataJSON();
      return { status: 201, body: mosSession([], null), headers: { Location: `/api/v1/eval/mos/sessions/${MOS_SESSION_ID}` } };
    },
    [`POST /api/v1/eval/mos/sessions/${MOS_SESSION_ID}/ratings`]: (req: Request) => {
      ratings.push(req.postDataJSON());
      return { body: { session_id: MOS_SESSION_ID, saved: 1, rated: ratings.length, remaining: 2 - ratings.length } };
    },
  });
  const audio = await mockAudio(page);
  await page.goto(`/eval/${MOS_SET}`);

  await expect(page.getByRole('heading', { level: 1, name: 'Khảo sát giọng lồng tiếng' })).toBeVisible();
  await expect(page.getByText('30 câu thoại')).toBeVisible();
  // Không cuộn ngang trên điện thoại.
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  await page.getByRole('button', { name: /Xem trước các câu hỏi/ }).click();
  await expect(page.getByRole('heading', { name: 'Bạn sẽ được hỏi gì' })).toBeVisible();
  await page.getByRole('button', { name: 'Quay lại' }).click();

  const nick = page.getByRole('textbox', { name: 'Biệt danh (không bắt buộc)' });
  await nick.fill('x'.repeat(41));
  await expect(page.getByText('Biệt danh hơi dài, bạn rút gọn còn tối đa 40 ký tự nhé.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Bắt đầu' })).toBeDisabled();
  await nick.fill('Mèo Mun');
  await page.getByRole('button', { name: 'Bắt đầu' }).click();
  // Lượt khảo sát được tạo và ghi nhớ bất đồng bộ sau khi bấm: chờ tới khi có, không đọc ngay một lần.
  await expect.poll(() => created).toEqual({ set_id: MOS_SET, rater_name: 'Mèo Mun' });
  await expect
    .poll(() => page.evaluate((k) => window.localStorage.getItem(k), STORAGE_KEY))
    .toBe(JSON.stringify({ sessionId: MOS_SESSION_ID }));

  // Bước 2: tiếng bíp lần đầu ở tai phải.
  await expect(page.getByRole('heading', { name: 'Kiểm tra tai nghe' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Bắt đầu nghe' })).toBeDisabled();
  await page.getByRole('button', { name: 'Phát tiếng bíp' }).click();
  await expect(page.getByRole('button', { name: 'Phát lại' })).toBeVisible({ timeout: 5000 });
  await page.getByRole('button', { name: /^Trái/ }).click();
  await expect(page.getByText('Chưa khớp: tiếng bíp phát ở tai phải')).toBeVisible();
  await page.getByRole('button', { name: 'Phát lại' }).click();
  await expect(page.getByRole('button', { name: 'Phát lại' })).toBeEnabled({ timeout: 5000 });
  await page.getByRole('button', { name: /^Trái/ }).click();
  await expect(page.getByText('Đúng rồi, tiếng bíp phát ở tai trái')).toBeVisible();
  await page.getByRole('button', { name: 'Bắt đầu nghe' }).click();

  // Câu 1 có đoạn phim: 3 câu hỏi.
  await expect(page.getByRole('heading', { name: 'Câu 1/2' })).toBeVisible();
  await expect(page.getByText('“Sao giờ anh mới tới?”')).toBeVisible();
  await page.getByRole('button', { name: 'Phát đoạn lồng tiếng' }).click();
  await expect.poll(() => audio.some((u) => u.includes('mi_q7w2k9ze/audio'))).toBe(true);
  await expect(page.getByRole('button', { name: 'Câu hỏi tiếp' })).toBeDisabled();
  await answer(page, '4');
  await page.getByRole('button', { name: 'Câu hỏi tiếp' }).click();
  await expect(page.getByText('Giọng thật của nhân vật (tiếng gốc)')).toBeVisible();
  await answer(page, '3');
  await page.getByRole('button', { name: 'Câu hỏi tiếp' }).click();
  await expect(page.getByRole('button', { name: 'Phát đoạn phim' })).toBeVisible();
  await answer(page, '4');
  await page.getByRole('button', { name: /Thêm nhận xét/ }).click();
  await page.getByRole('textbox', { name: 'Nhận xét cho câu 1' }).fill('Cuối câu hơi nhanh');
  await page.getByRole('button', { name: 'Câu tiếp' }).click();

  // Câu 2 không có đoạn phim: 2 câu hỏi.
  await expect(page.getByRole('heading', { name: 'Câu 2/2' })).toBeVisible();
  await expect(page.getByText('Đã tự lưu câu 1')).toBeVisible();
  await expect(page.getByText('Câu thoại này không kèm đoạn phim')).toBeVisible();
  await answer(page, '3');
  await page.getByRole('button', { name: 'Câu hỏi tiếp' }).click();
  await answer(page, '2');
  await page.getByRole('button', { name: 'Lưu và hoàn tất' }).click();

  await expect(page.getByRole('heading', { name: 'Cảm ơn bạn đã hoàn thành khảo sát' })).toBeVisible();
  await expect(page.getByText('5Q8W-2E3R')).toBeVisible();
  await expect(page.getByText('Mèo Mun')).toBeVisible();
  expect(ratings).toEqual([
    { ratings: [{ item_id: 'mi_q7w2k9ze', naturalness: 4, similarity: 3, sync: 4, comment: 'Cuối câu hơi nhanh' }] },
    { ratings: [{ item_id: 'mi_3v8n1c6x', naturalness: 3, similarity: 2, sync: null, comment: null }] },
  ]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(api.unexpected).toEqual([]);
});

test('mở lại link trên cùng máy: làm tiếp từ câu chưa trả lời', async ({ page }) => {
  await rememberSession(page);
  const api = await mockApi(page, {
    ...SET_OPEN,
    [`GET /api/v1/eval/mos/sessions/${MOS_SESSION_ID}`]: { body: mosSession(['mi_q7w2k9ze']) },
  });
  await mockAudio(page);
  await page.goto(`/eval/${MOS_SET}`);
  await expect(page.getByRole('heading', { name: 'Bạn đang làm dở' })).toBeVisible();
  await expect(page.getByText('Lần trước, trên máy này, bạn (biệt danh “Hội đồng 1”) đã trả lời 1/2 câu.')).toBeVisible();
  await page.getByRole('button', { name: 'Làm tiếp từ câu 2' }).click();
  await expect(page.getByRole('heading', { name: 'Câu 2/2' })).toBeVisible();
  await expect(page.getByText('Đã trả lời 1/2 câu')).toBeVisible();

  // Quay lại câu đã lưu: không hiện điểm cũ, cho giữ câu trả lời cũ.
  await page.getByRole('button', { name: 'Quay lại' }).click();
  await expect(page.getByRole('heading', { name: 'Câu 1/2' })).toBeVisible();
  await expect(page.getByText('Câu này bạn đã trả lời rồi.', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: /Giữ câu trả lời cũ, sang câu 2/ }).click();
  await expect(page.getByRole('heading', { name: 'Câu 2/2' })).toBeVisible();
  expect(api.unexpected).toEqual([]);
});

test('bắt đầu lại từ đầu giữ phần cũ và tạo phiên mới', async ({ page }) => {
  await rememberSession(page);
  let posts = 0;
  await mockApi(page, {
    ...SET_OPEN,
    [`GET /api/v1/eval/mos/sessions/${MOS_SESSION_ID}`]: { body: mosSession(['mi_q7w2k9ze']) },
    'POST /api/v1/eval/mos/sessions': () => {
      posts += 1;
      return { status: 201, body: { ...mosSession([], null), session_id: 'mos_7h3k8d2p', response_code: '7H3K-8D2P' } };
    },
  });
  await page.goto(`/eval/${MOS_SET}`);
  await page.getByRole('button', { name: 'Bắt đầu lại từ đầu' }).click();
  await expect(page.getByText('1 câu bạn trả lời lần trước vẫn được giữ và tính vào kết quả. Lần này bạn làm lại từ câu 1.')).toBeVisible();
  await page.getByRole('button', { name: 'Bắt đầu' }).click();
  await expect(page.getByRole('heading', { name: 'Kiểm tra tai nghe' })).toBeVisible();
  expect(posts).toBe(1);
  expect(await page.evaluate((k) => window.localStorage.getItem(k), STORAGE_KEY)).toBe(
    JSON.stringify({ sessionId: 'mos_7h3k8d2p' }),
  );
});

test('phiên cũ đã bị xoá: báo không tìm thấy phần làm dở, bắt đầu lại được', async ({ page }) => {
  await rememberSession(page);
  const api = await mockApi(page, {
    ...SET_OPEN,
    [`GET /api/v1/eval/mos/sessions/${MOS_SESSION_ID}`]: {
      status: 404,
      body: errorBody('MOS_SESSION_NOT_FOUND', 'Không có phiên'),
    },
  });
  await page.goto(`/eval/${MOS_SET}`);
  await expect(page.getByText('Không tìm thấy phần bạn làm dở')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Bắt đầu' })).toBeEnabled();
  await page.getByRole('button', { name: 'Đóng thông báo' }).click();
  await expect(page.getByText('Không tìm thấy phần bạn làm dở')).toHaveCount(0);
  await expect(page.getByText('MOS_SESSION_NOT_FOUND')).toHaveCount(0);
  expect(api.unexpected).toEqual([]);
});

test('mạng chập chờn khi nộp: giữ lựa chọn, Thử lại gửi lần nữa', async ({ page }) => {
  await rememberSession(page);
  let calls = 0;
  await mockApi(page, {
    ...SET_OPEN,
    [`GET /api/v1/eval/mos/sessions/${MOS_SESSION_ID}`]: { body: mosSession(['mi_q7w2k9ze']) },
    [`POST /api/v1/eval/mos/sessions/${MOS_SESSION_ID}/ratings`]: () => {
      calls += 1;
      if (calls === 1) return { status: 502, body: errorBody('BAD_GATEWAY', 'proxy') };
      return { body: { session_id: MOS_SESSION_ID, saved: 1, rated: 2, remaining: 0 } };
    },
  });
  await mockAudio(page);
  await page.goto(`/eval/${MOS_SET}`);
  await page.getByRole('button', { name: 'Làm tiếp từ câu 2' }).click();
  await answer(page, '5');
  await page.getByRole('button', { name: 'Câu hỏi tiếp' }).click();
  await answer(page, '4');
  await page.getByRole('button', { name: 'Lưu và hoàn tất' }).click();
  await expect(page.getByText('Chưa lưu được câu trả lời của câu 2')).toBeVisible();
  await expect(page.getByText('Chưa lưu được câu 2')).toBeVisible();
  await expect(page.getByRole('button', { name: /^4\s/ })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'Thử lại' }).click();
  await expect(page.getByRole('heading', { name: 'Cảm ơn bạn đã hoàn thành khảo sát' })).toBeVisible();
  expect(calls).toBe(2);
});

test('link sai: báo ngay khi mở, không hiện màn chào', async ({ page }) => {
  const bad = `${MOS_SET}.`;
  const api = await mockApi(page, {
    [`GET /api/v1/eval/mos/sets/${encodeURIComponent(bad)}/status`]: {
      status: 400,
      body: errorBody('VALIDATION_ERROR', 'Dữ liệu gửi lên không hợp lệ.', {
        fields: [{ field: 'set_id', issue: 'Không có bộ khảo sát này' }],
      }),
    },
  });
  await page.goto(`/eval/${bad}`);
  await expect(page.getByRole('heading', { level: 1, name: 'Link khảo sát không đúng' })).toBeVisible();
  await expect(page.getByText(bad, { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Bắt đầu' })).toHaveCount(0);
  await expect(page.getByText('VALIDATION_ERROR')).toHaveCount(0);
  expect(api.unexpected).toEqual([]);
  // StrictMode ở dev gắn lại component nên có thể gọi hai lần; chỉ cần không có POST tạo phiên.
  expect(new Set(api.calls)).toEqual(new Set([`GET /api/v1/eval/mos/sets/${encodeURIComponent(bad)}/status`]));
});

test('khảo sát đã đóng: báo ngay khi mở', async ({ page }) => {
  await mockApi(page, { [SET_STATUS]: { body: { set_id: MOS_SET, status: 'closed' } } });
  await page.goto(`/eval/${MOS_SET}`);
  await expect(page.getByRole('heading', { level: 1, name: 'Khảo sát đã đóng' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Bắt đầu' })).toHaveCount(0);
});

test('khảo sát đóng sau khi mở trang: báo bằng lời khi bấm Bắt đầu', async ({ page }) => {
  await mockApi(page, {
    ...SET_OPEN,
    'POST /api/v1/eval/mos/sessions': { status: 409, body: errorBody('MOS_SET_CLOSED', 'Bộ đã đóng') },
  });
  await page.goto(`/eval/${MOS_SET}`);
  await page.getByRole('button', { name: 'Bắt đầu' }).click();
  await expect(page.getByText('Khảo sát đã đóng')).toBeVisible();
  await expect(page.getByText('MOS_SET_CLOSED')).toHaveCount(0);
});
