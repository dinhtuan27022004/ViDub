import { expect, test, type Request } from '@playwright/test';

import {
  AUDIO,
  capabilities,
  job,
  JOB_ID,
  JOB_PATH,
  segments,
  SHELL,
  speakers,
  sse,
  VOICE_ID,
  voices,
} from './fixtures/speakersAddress';
import { errorBody, mockApi, type MockRoutes } from './mockApi';

const PAGE = `/jobs/${JOB_ID}/speakers`;

/** Lồng tiếng trước, sửa sau (docs/adr/1010): trang Nhân vật và giọng mở từ trang video khi video đã lồng xong. */
const DONE = job('completed');

const FREE_RERENDER = {
  kind: 'rerender',
  duration: 300,
  minutes: 5,
  credits_per_minute: 1,
  credits: 0,
  free: true,
  balance: 12,
  enough: true,
  shortfall: 0,
  balance_after: 12,
  suggested_pack_id: null,
};

function routes(extra: MockRoutes = {}): MockRoutes {
  return {
    ...SHELL,
    [`GET ${JOB_PATH}`]: { body: DONE },
    [`GET ${JOB_PATH}/events`]: sse(DONE),
    [`GET ${JOB_PATH}/speakers`]: { body: speakers() },
    [`GET ${JOB_PATH}/segments`]: { body: segments() },
    'GET /api/v1/voices': { body: voices() },
    'GET /api/v1/system/capabilities': { body: capabilities() },
    [`GET ${JOB_PATH}/speakers/spk_0/ref-audio`]: AUDIO,
    [`GET ${JOB_PATH}/speakers/spk_1/ref-audio`]: AUDIO,
    [`GET ${JOB_PATH}/speakers/spk_2/ref-audio`]: AUDIO,
    ...extra,
  };
}

function json(request: Request): unknown {
  return JSON.parse(request.postData() ?? 'null');
}

test('danh sách nhân vật bên trái, chi tiết bên phải; phím mũi tên chuyển nhân vật', async ({ page }) => {
  const api = await mockApi(page, routes());
  await page.goto(PAGE);
  await expect(page).toHaveTitle('Nhân vật và giọng · Lồng Tiếng Việt');

  const side = page.getByRole('complementary', { name: 'Danh sách nhân vật' });
  await expect(side.getByText('3 nhân vật · 142 câu thoại')).toBeVisible();
  const tabs = side.getByRole('tablist', { name: 'Nhân vật trong video' }).getByRole('tab');
  await expect(tabs).toHaveCount(3);
  await expect(tabs.nth(0)).toHaveAttribute('aria-selected', 'true');
  // Phần trăm theo total_speech (96.4, 128.7, 61.5) cộng lại 100; giọng gốc là mặc định nên không gắn nhãn.
  await expect(tabs.nth(0)).toContainText('34% lời thoại');
  await expect(tabs.nth(1)).toContainText('45% lời thoại');
  await expect(tabs.nth(2)).toContainText('21% lời thoại');
  await expect(side.getByText('Giọng gốc', { exact: true })).toHaveCount(0);

  const panel = page.getByRole('tabpanel', { name: /Nhân vật 1/ });
  await expect(panel.getByLabel('Tên nhân vật')).toHaveValue('Nhân vật 1');
  await expect(panel.getByText('41 câu thoại · nói 1:36')).toBeVisible();
  const caption = 'Đoạn mẫu 8 giây, ghép từ câu lúc 1:23 và 1:35. Chỉ có lời của Nhân vật 1.';
  await expect(panel.getByText(caption)).toBeAttached();
  await expect(panel.getByRole('button', { name: 'Nghe đoạn mẫu giọng của Nhân vật 1' })).toBeVisible();
  // Hai nguồn giọng, mô tả hiện ngay dưới tên; giọng gốc theo từng câu là ô tích phụ.
  const modes = panel.getByRole('radiogroup', { name: 'Giọng Việt' });
  await expect(modes.getByRole('radio')).toHaveCount(2);
  await expect(modes.getByRole('radio', { name: /Giọng gốc của nhân vật/ })).toHaveAttribute('aria-checked', 'true');
  await expect(panel.getByText('Giọng Việt giống chất giọng nhân vật trong phim.')).toBeVisible();
  await expect(panel.getByRole('checkbox', { name: 'Lấy mẫu theo từng câu' })).not.toBeChecked();
  await expect(panel.getByRole('heading', { name: 'Câu thoại (3)' })).toBeVisible();
  // Không còn nút Lưu thay đổi, thẻ Tóm tắt hay thẻ kịch bản.
  await expect(page.getByRole('button', { name: 'Lưu thay đổi' })).toHaveCount(0);
  await expect(page.getByText('Máy hiểu kịch bản')).toHaveCount(0);

  await tabs.nth(0).focus();
  await page.keyboard.press('ArrowDown');
  await expect(tabs.nth(1)).toHaveAttribute('aria-selected', 'true');
  await expect(tabs.nth(1)).toBeFocused();
  await expect(page.getByRole('tabpanel', { name: /Nhân vật 2/ })).toBeVisible();
  await expect(panel).toBeHidden();
  await page.keyboard.press('End');
  await expect(tabs.nth(2)).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('ArrowDown');
  await expect(tabs.nth(0)).toHaveAttribute('aria-selected', 'true');

  // Đoạn mẫu của Nhân vật 3 có câu chưa rõ lời.
  await tabs.nth(2).click();
  const third = page.getByRole('tabpanel', { name: /Nhân vật 3/ });
  await expect(third.getByText('Đoạn mẫu có tiếng ồn, lời chưa rõ')).toBeVisible();
  expect(api.unexpected).toEqual([]);
});

test('đổi tên lưu ngay khi rời ô; Hoàn tác trả lại tên cũ; Esc bỏ chữ đang gõ', async ({ page }) => {
  const bodies: unknown[] = [];
  await mockApi(
    page,
    routes({
      [`PATCH ${JOB_PATH}/speakers/spk_0`]: (request) => {
        const body = json(request) as Record<string, unknown>;
        bodies.push(body);
        return { body: { ...speakers().items[0], ...body, affected_segments: 0 } };
      },
    }),
  );
  await page.goto(PAGE);
  const panel = page.getByRole('tabpanel', { name: /Nhân vật 1/ });
  const name = panel.getByLabel('Tên nhân vật');
  await name.fill('Lão Trương');
  await name.press('Enter');
  const saved = page.getByRole('status').filter({ hasText: 'Đã đổi tên thành Lão Trương' });
  await expect(saved).toBeVisible();
  await expect(page.getByRole('tab', { name: /Lão Trương/ })).toBeVisible();
  // Đổi tên không làm câu nào phải đọc lại.
  await expect(saved).not.toContainText('đọc lại');

  await saved.getByRole('button', { name: 'Hoàn tác' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Đã hoàn tác' })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Nhân vật 1/ })).toBeVisible();

  await name.fill('Tên gõ dở');
  await name.press('Escape');
  await expect(name).toHaveValue('Nhân vật 1');
  expect(bodies).toEqual([{ name: 'Lão Trương' }, { name: 'Nhân vật 1' }]);
});

test('đổi giọng lưu ngay: lấy mẫu theo từng câu; Giọng có sẵn chỉ lưu khi đã chọn một giọng', async ({ page }) => {
  const patches: { id: string; body: unknown }[] = [];
  const patched = (index: number, affected: number) => (request: Request) => {
    const body = json(request) as Record<string, unknown>;
    const s = speakers().items[index]!;
    patches.push({ id: s.id, body });
    return { body: { ...s, ...body, affected_segments: affected } };
  };
  const api = await mockApi(
    page,
    routes({
      [`PATCH ${JOB_PATH}/speakers/spk_1`]: patched(1, 63),
      [`PATCH ${JOB_PATH}/speakers/spk_2`]: patched(2, 38),
    }),
  );
  await page.goto(PAGE);

  await page.getByRole('tab', { name: /Nhân vật 2/ }).click();
  const second = page.getByRole('tabpanel', { name: /Nhân vật 2/ });
  // Ô tích theo cách đọc đã lưu: đổi sau khi máy chủ trả lời.
  await second.getByRole('checkbox', { name: 'Lấy mẫu theo từng câu' }).click();
  await expect(second.getByRole('checkbox', { name: 'Lấy mẫu theo từng câu' })).toBeChecked();
  const flash = page.getByRole('status').filter({ hasText: 'Đã đổi giọng của Nhân vật 2' });
  await expect(flash).toContainText('63 câu sẽ được đọc lại bằng giọng mới khi bạn tạo lại video.');
  await expect(page.getByRole('tab', { name: /Nhân vật 2/ })).toContainText('Giọng gốc từng câu');

  await page.getByRole('tab', { name: /Nhân vật 3/ }).click();
  const third = page.getByRole('tabpanel', { name: /Nhân vật 3/ });
  await third.getByRole('radio', { name: /Giọng có sẵn/ }).click();
  await expect(third.getByRole('radio', { name: /Giọng có sẵn/ })).toHaveAttribute('aria-checked', 'true');
  // Chưa chọn giọng nào thì chưa lưu gì.
  expect(patches).toHaveLength(1);
  await third.getByRole('button', { name: /^Nữ miền Bắc trầm/ }).click();
  await expect(third.getByRole('button', { name: /^Nữ miền Bắc trầm/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('tab', { name: /Nhân vật 3/ })).toContainText('Giọng Nữ miền Bắc trầm');
  await expect(page.getByRole('status').filter({ hasText: 'Đã đổi giọng của Nhân vật 3' })).toContainText(
    '38 câu sẽ được đọc lại',
  );

  expect(patches).toEqual([
    { id: 'spk_1', body: { voice_mode: 'clone_per_line', voice_id: null } },
    { id: 'spk_2', body: { voice_mode: 'voice', voice_id: VOICE_ID } },
  ]);
  expect(api.calls).not.toContain(`POST ${JOB_PATH}/speakers/confirm`);
  expect(api.unexpected).toEqual([]);
});

test('lưu giọng lỗi (giọng đã bị xoá): báo bằng lời, giữ cách đọc cũ', async ({ page }) => {
  await mockApi(
    page,
    routes({
      [`PATCH ${JOB_PATH}/speakers/spk_2`]: {
        status: 404,
        body: errorBody('VOICE_NOT_FOUND', 'Voice not found'),
      },
    }),
  );
  await page.goto(PAGE);
  await page.getByRole('tab', { name: /Nhân vật 3/ }).click();
  const third = page.getByRole('tabpanel', { name: /Nhân vật 3/ });
  await third.getByRole('radio', { name: /Giọng có sẵn/ }).click();
  await third.getByRole('button', { name: /^Nữ miền Bắc trầm/ }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'Không tìm thấy giọng này' })).toBeVisible();
  await expect(page.getByText('VOICE_NOT_FOUND')).toHaveCount(0);
  await expect(page.getByRole('tab', { name: /Nhân vật 3/ })).not.toContainText('Nữ miền Bắc trầm');
});

test('Thử nghe câu gửi tts/preview theo nhân vật rồi hỏi task tới khi có giọng', async ({ page }) => {
  let previewBody: unknown = null;
  await mockApi(
    page,
    routes({
      'POST /api/v1/tts/preview': (request) => {
        previewBody = json(request);
        return { status: 202, body: { task_id: 'task_9w3c5h7e', status: 'queued', queue_position: 1 } };
      },
      'GET /api/v1/tasks/task_9w3c5h7e': {
        body: {
          task_id: 'task_9w3c5h7e',
          action: 'preview',
          status: 'done',
          job_id: JOB_ID,
          segment_id: null,
          result: { audio_url: '/api/v1/tasks/task_9w3c5h7e/audio', duration: 2.41, adapter: 'indextts2_vi' },
          error: null,
          eta_hint: null,
          created_at: '2026-10-07T11:30:04Z',
          finished_at: '2026-10-07T11:30:41Z',
        },
      },
      'GET /api/v1/tasks/task_9w3c5h7e/audio': AUDIO,
    }),
  );
  await page.goto(PAGE);
  const panel = page.getByRole('tabpanel', { name: /Nhân vật 1/ });
  const box = panel.getByRole('region', { name: 'Thử nghe câu' });
  const send = box.getByRole('button', { name: 'Nghe thử câu này' });
  await expect(send).toBeDisabled();
  await box.getByRole('textbox', { name: 'Nghe thử' }).fill('Sao giờ anh mới tới?');
  await expect(box.getByText('20 / 200 ký tự')).toBeVisible();
  await send.click();
  await expect(box.getByText('Giọng gốc của Nhân vật 1: “Sao giờ anh mới tới?”')).toBeVisible();
  expect(previewBody).toEqual({ text: 'Sao giờ anh mới tới?', job_id: JOB_ID, speaker_id: 'spk_0' });

  await box.getByRole('textbox', { name: 'Nghe thử' }).fill('a'.repeat(201));
  await expect(box.getByRole('alert')).toHaveText('Câu dài hơn 200 ký tự, bạn rút ngắn giúp nhé.');
  await expect(send).toBeDisabled();
});

test('chọn lại đoạn mẫu: tích các câu của nhân vật rồi Dùng làm đoạn mẫu (PUT ref-audio)', async ({ page }) => {
  let putBody: unknown = null;
  await mockApi(
    page,
    routes({
      [`PUT ${JOB_PATH}/speakers/spk_2/ref-audio`]: (request) => {
        putBody = json(request);
        const s = speakers().items[2]!;
        return {
          body: {
            ...s,
            ref: {
              ...s.ref,
              spans: [
                { start: 201.05, end: 204.7 },
                { start: 232.3, end: 235.4 },
              ],
              duration: 6.75,
              source: 'manual',
            },
            affected_segments: 0,
          },
        };
      },
      [`GET ${JOB_PATH}/segments/seg_00031/audio`]: AUDIO,
    }),
  );
  await page.goto(PAGE);
  await page.getByRole('tab', { name: /Nhân vật 3/ }).click();
  const panel = page.getByRole('tabpanel', { name: /Nhân vật 3/ });
  await panel.getByRole('button', { name: 'Chọn đoạn mẫu khác' }).click();
  await expect(panel.getByRole('heading', { name: 'Câu thoại (4)' })).toBeFocused();

  const lines = panel.getByRole('list', { name: 'Câu thoại của Nhân vật 3' });
  await expect(lines.getByText('Lời chưa rõ')).toBeVisible();
  await lines.getByRole('checkbox', { name: /^3:21/ }).check();
  const bar = panel.getByRole('group', { name: 'Việc với các câu đã chọn' });
  await expect(bar.getByText('Đã chọn 1 câu · 3,7 giây')).toBeVisible();
  await lines.getByRole('checkbox', { name: /^3:52/ }).check();
  await expect(bar.getByText('Làm đoạn mẫu: độ dài vừa đẹp.')).toBeVisible();
  await bar.getByRole('button', { name: 'Dùng làm đoạn mẫu' }).click();

  await expect(
    page.getByText('Đã đổi đoạn mẫu. Giọng Việt của Nhân vật 3 sẽ theo đoạn mẫu mới khi tạo lại video.'),
  ).toBeVisible();
  await expect(
    panel.getByText('Đoạn mẫu bạn chọn: 7 giây, ghép từ câu lúc 3:21 và 3:52. Chỉ có lời của Nhân vật 3.'),
  ).toBeAttached();
  await expect(panel.getByText('Đoạn mẫu có tiếng ồn, lời chưa rõ')).toHaveCount(0);
  await expect(bar).toHaveCount(0);
  expect(putBody).toEqual({ segment_ids: ['seg_00031', 'seg_00047'] });
});

test('chuyển câu sang nhân vật khác và tách câu thành nhân vật mới ngay trên trang', async ({ page }) => {
  const calls: { path: string; body: unknown }[] = [];
  const newSpeaker = {
    ...speakers().items[2]!,
    id: 'spk_3',
    label: 'SPK_3',
    name: 'Nhân vật 4',
    segment_count: 1,
    total_speech: 2.7,
    ref: null,
  };
  let list: unknown[] = speakers().items;
  await mockApi(
    page,
    routes({
      [`GET ${JOB_PATH}/speakers`]: () => ({ body: { items: list } }),
      [`POST ${JOB_PATH}/speakers/spk_1/assign`]: (request) => {
        calls.push({ path: 'assign', body: json(request) });
        return {
          body: {
            speaker: { ...speakers().items[1], segment_count: 64 },
            removed_ids: [],
            affected_segments: 1,
          },
        };
      },
      [`POST ${JOB_PATH}/speakers/split`]: (request) => {
        calls.push({ path: 'split', body: json(request) });
        list = [...list, newSpeaker];
        return { status: 201, body: { speaker: newSpeaker, removed_ids: [], affected_segments: 1 } };
      },
    }),
  );
  await page.goto(PAGE);
  await page.getByRole('tab', { name: /Nhân vật 3/ }).click();
  const panel = page.getByRole('tabpanel', { name: /Nhân vật 3/ });
  const lines = panel.getByRole('list', { name: 'Câu thoại của Nhân vật 3' });
  const bar = panel.getByRole('group', { name: 'Việc với các câu đã chọn' });

  await lines.getByRole('checkbox', { name: /^3:52/ }).check();
  await bar.getByRole('button', { name: 'Chuyển sang…' }).click();
  await page.getByRole('menuitem', { name: /Nhân vật 2/ }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Đã chuyển câu này sang Nhân vật 2.' })).toBeVisible();

  await lines.getByRole('checkbox', { name: /^4:08/ }).check();
  await bar.getByRole('button', { name: 'Chuyển sang…' }).click();
  await page.getByRole('menuitem', { name: 'Tách thành nhân vật mới' }).click();
  const split = page.getByRole('status').filter({ hasText: 'Đã tách câu này thành Nhân vật 4.' });
  await expect(split).toContainText('Nhân vật 4 chưa có đoạn giọng mẫu vì lời quá ngắn');
  await split.getByRole('button', { name: 'Mở Nhân vật 4' }).click();
  await expect(page.getByRole('tab', { name: /Nhân vật 4/ })).toHaveAttribute('aria-selected', 'true');

  expect(calls).toEqual([
    { path: 'assign', body: { segment_ids: ['seg_00047'] } },
    { path: 'split', body: { segment_ids: ['seg_00064'] } },
  ]);
});

test('gộp nhân vật từ menu Thêm: xác nhận rồi mở nhân vật được giữ', async ({ page }) => {
  let mergeBody: unknown = null;
  await mockApi(
    page,
    routes({
      [`POST ${JOB_PATH}/speakers/merge`]: (request) => {
        mergeBody = json(request);
        const target = speakers().items[1]!;
        return {
          body: {
            target: { ...target, segment_count: 101, total_speech: 190.2 },
            removed_ids: ['spk_2'],
            affected_segments: 38,
          },
        };
      },
    }),
  );
  await page.goto(PAGE);
  await page.getByRole('tab', { name: /Nhân vật 3/ }).click();
  const panel = page.getByRole('tabpanel', { name: /Nhân vật 3/ });
  await panel.getByRole('button', { name: 'Thêm' }).click();
  await page.getByRole('menuitem', { name: 'Gộp vào nhân vật khác…' }).click();
  const group = panel.getByRole('group', { name: 'Gộp Nhân vật 3 vào nhân vật nào?' });
  await group.getByRole('button', { name: /Nhân vật 2/ }).click();
  await panel.getByRole('button', { name: 'Gộp nhân vật' }).click();
  const confirmBox = panel.getByRole('alertdialog', { name: 'Gộp Nhân vật 3 vào Nhân vật 2?' });
  await expect(confirmBox).toContainText('Muốn tách lại, bạn tích các câu ở mục Câu thoại');
  await confirmBox.getByRole('button', { name: 'Gộp nhân vật' }).click();

  await expect(page.getByText('Đã gộp Nhân vật 3 vào Nhân vật 2')).toBeVisible();
  await expect(page.getByRole('tab')).toHaveCount(2);
  await expect(page.getByRole('tab', { name: /Nhân vật 2/ })).toHaveAttribute('aria-selected', 'true');
  expect(mergeBody).toEqual({ source_ids: ['spk_2'], target_id: 'spk_1' });
});

test('video chưa có các thay đổi: thanh Tạo lại video ngay trên trang (rerun từ tts, chỉ câu đã đổi)', async ({
  page,
}) => {
  const stale = job('completed', { outputs_stale: true });
  let rerunBody: unknown = null;
  await mockApi(
    page,
    routes({
      [`GET ${JOB_PATH}`]: { body: stale },
      [`GET ${JOB_PATH}/events`]: sse(stale),
      'GET /api/v1/credits/estimate': { body: FREE_RERENDER },
      [`POST ${JOB_PATH}/rerun`]: (request) => {
        rerunBody = json(request);
        return {
          status: 202,
          body: {
            id: JOB_ID,
            status: 'queued',
            from_stage: 'tts',
            reset_stages: ['tts', 'mix'],
            stale_segments: 38,
            queue_position: 1,
            run_no: 2,
            tts_adapter: 'indextts2_vi',
            billing: { kind: 'rerender', status: 'free', credits: 0, run_no: 2, hold_id: null },
          },
        };
      },
    }),
  );
  await page.goto(PAGE);
  const bar = page.getByRole('region', { name: 'Tạo lại video' });
  await expect(bar).toContainText('Video chưa có các thay đổi mới');
  await expect(bar).toContainText('miễn phí');
  await bar.getByRole('button', { name: 'Tạo lại video' }).click();
  await expect(page).toHaveURL(`/jobs/${JOB_ID}/result`);
  expect(rerunBody).toEqual({ from_stage: 'tts', only_stale: true, keep_manual_edits: true, expected_credits: 0 });
});

test('video dùng Giọng đọc chuẩn: báo bằng lời và khoá chọn giọng', async ({ page }) => {
  const std = job('completed', {
    options: { ...job().options, tts: { adapter: 'mms_tts_vie', duration_mode: 1, default_voice: 'clone' } },
  });
  await mockApi(
    page,
    routes({
      [`GET ${JOB_PATH}`]: { body: std },
      'GET /api/v1/system/capabilities': { body: capabilities('mms_tts_vie', false) },
    }),
  );
  await page.goto(PAGE);
  await expect(page.getByText('Video này dùng “Giọng đọc chuẩn”: mọi nhân vật đọc chung một giọng')).toBeVisible();
  const panel = page.getByRole('tabpanel', { name: /Nhân vật 1/ });
  const radios = panel.getByRole('radiogroup', { name: 'Giọng Việt' }).getByRole('radio');
  await expect(radios).toHaveCount(2);
  for (const radio of await radios.all()) await expect(radio).toBeDisabled();
  await expect(panel.getByRole('checkbox', { name: 'Lấy mẫu theo từng câu' })).toHaveCount(0);
  await expect(panel.getByText('Đọc bằng Giọng đọc chuẩn · chỉ để nghe thử.')).toBeVisible();
  await expect(page.getByRole('tab').first()).toContainText('Giọng đọc chuẩn');
});

test('chưa có nhân vật (trước khâu nhận ra nhân vật) thì hiện lời và nút xem tiến độ', async ({ page }) => {
  const running = job('running', { current_stage: 'asr' });
  await mockApi(
    page,
    routes({
      [`GET ${JOB_PATH}`]: { body: running },
      [`GET ${JOB_PATH}/events`]: sse(running),
      [`GET ${JOB_PATH}/speakers`]: { body: { items: [] } },
    }),
  );
  await page.goto(PAGE);
  await expect(page.getByRole('heading', { name: 'Hệ thống chưa nhận ra nhân vật' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Xem tiến độ' }).first()).toHaveAttribute('href', `/jobs/${JOB_ID}`);
  // Video đang chạy: chưa sửa được.
  await expect(page.getByRole('status').filter({ hasText: 'Video đang được xử lý' })).toBeVisible();
});
