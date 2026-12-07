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

test('mỗi nhân vật một tab, phím mũi tên chuyển tab, Tóm tắt cộng lại 100%', async ({ page }) => {
  const api = await mockApi(page, routes());
  await page.goto(PAGE);
  await expect(page).toHaveTitle('Thông tin nhân vật · Lồng Tiếng Việt');

  const tabs = page.getByRole('tablist', { name: 'Nhân vật trong video' }).getByRole('tab');
  await expect(tabs).toHaveCount(3);
  await expect(tabs.nth(0)).toHaveAttribute('aria-selected', 'true');
  const panel = page.getByRole('tabpanel', { name: 'Nhân vật 1' });
  await expect(panel.getByRole('heading', { level: 2, name: 'Nhân vật 1' })).toBeVisible();
  await expect(panel.getByText('41 câu thoại · nói tổng cộng 1:36')).toBeVisible();
  // Chú thích đoạn mẫu không hiện dưới trình phát: nằm trong title và chữ ẩn cho trình đọc màn hình.
  const caption = 'Đoạn mẫu 8 giây, ghép từ câu lúc 1:23 và 1:35. Chỉ có lời của Nhân vật 1.';
  await expect(panel.getByText(caption)).toBeAttached();
  await expect(panel.locator(`[title="${caption}"]`)).toHaveCount(1);
  await expect(panel.getByRole('button', { name: 'Nghe giọng gốc của Nhân vật 1' })).toBeVisible();
  // Ô tên: gợi ý chỉ cho trình đọc màn hình; ba chế độ giọng là nhóm radio, mô tả ở title.
  await expect(panel.getByLabel('Tên nhân vật')).toHaveAccessibleDescription(
    'Tên hiện trong phụ đề và danh sách câu thoại.',
  );
  const modes = panel.getByRole('radiogroup', { name: 'Giọng Việt' });
  await expect(modes.getByRole('radio')).toHaveCount(3);
  await expect(modes.getByRole('radio', { name: /Giữ giọng gốc của nhân vật/ })).toHaveAttribute(
    'aria-checked',
    'true',
  );
  await expect(modes.getByRole('radio', { name: /Giữ giọng gốc của nhân vật/ })).toHaveAttribute(
    'title',
    'Giọng Việt giống chất giọng nhân vật trong phim.',
  );

  await tabs.nth(0).focus();
  await page.keyboard.press('ArrowRight');
  await expect(tabs.nth(1)).toHaveAttribute('aria-selected', 'true');
  await expect(tabs.nth(1)).toBeFocused();
  await expect(page.getByRole('tabpanel', { name: 'Nhân vật 2' })).toBeVisible();
  await expect(panel).toBeHidden();
  await page.keyboard.press('End');
  await expect(tabs.nth(2)).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('ArrowRight');
  await expect(tabs.nth(0)).toHaveAttribute('aria-selected', 'true');

  // Tóm tắt: phần trăm theo total_speech (96.4, 128.7, 61.5) cộng lại 100.
  const summary = page.getByRole('complementary', { name: 'Tóm tắt nhân vật' });
  await expect(summary.getByText('3 nhân vật, 142 câu thoại. Nhân vật 2 nói nhiều nhất.')).toBeVisible();
  await expect(summary.getByText('41 câu thoại · 34% lời thoại')).toBeVisible();
  await expect(summary.getByText('63 câu thoại · 45% lời thoại')).toBeVisible();
  await expect(summary.getByText('38 câu thoại · 21% lời thoại')).toBeVisible();
  await summary.getByRole('button', { name: 'Mở thẻ Nhân vật 3' }).click();
  await expect(tabs.nth(2)).toHaveAttribute('aria-selected', 'true');
  await expect(tabs.nth(2)).toBeFocused();

  // Đoạn mẫu của Nhân vật 3 có câu chưa rõ lời.
  const third = page.getByRole('tabpanel', { name: 'Nhân vật 3' });
  await expect(third.getByText('Đoạn mẫu có tiếng ồn, lời chưa rõ')).toBeVisible();
  expect(api.unexpected).toEqual([]);
});

test('đổi tên hiện "Chưa lưu" và chấm trên tab; Hoàn tác trả lại tên cũ', async ({ page }) => {
  await mockApi(page, routes());
  await page.goto(PAGE);
  const panel = page.getByRole('tabpanel', { name: 'Nhân vật 1' });
  await panel.getByLabel('Tên nhân vật').fill('Lão Trương');
  await expect(page.getByRole('tab', { name: 'Lão Trương (chưa lưu)' })).toBeVisible();
  const renamed = page.getByRole('tabpanel', { name: 'Lão Trương' });
  await expect(renamed.getByText('Chưa lưu', { exact: true })).toBeVisible();
  await expect(page.getByRole('complementary').getByRole('button', { name: 'Mở thẻ Lão Trương' })).toBeVisible();

  await renamed.getByRole('button', { name: 'Hoàn tác thay đổi chưa lưu của Lão Trương' }).click();
  await expect(page.getByRole('tab', { name: 'Nhân vật 1', exact: true })).toBeVisible();
  await expect(panel.getByLabel('Tên nhân vật')).toHaveValue('Nhân vật 1');
});

test('nhân vật chọn giọng có sẵn mà chưa chọn giọng thì Lưu thay đổi bị chặn và chỉ ra nhân vật đó', async ({ page }) => {
  const api = await mockApi(page, routes());
  await page.goto(PAGE);
  const save = page.getByRole('button', { name: 'Lưu thay đổi' });
  // Chưa sửa gì thì chưa có gì để lưu.
  await expect(save).toBeDisabled();
  await page.getByRole('tab', { name: 'Nhân vật 3' }).click();
  const panel = page.getByRole('tabpanel', { name: 'Nhân vật 3' });
  await panel.getByRole('radio', { name: /Chọn một giọng có sẵn/ }).click();
  await expect(
    panel.getByText('Bạn chọn một giọng bên dưới cho Nhân vật 3 nhé. Nghe thử trước khi chọn cũng được.'),
  ).toBeVisible();
  await expect(save).toBeEnabled();

  await page.getByRole('tab', { name: /Nhân vật 1/ }).click();
  await save.click();
  const alert = page.getByRole('alert').filter({ hasText: 'Nhân vật 3 chưa có giọng nên chưa lưu được' });
  await expect(alert).toBeVisible();
  await alert.getByRole('button', { name: 'Mở Nhân vật 3' }).click();
  await expect(page.getByRole('tab', { name: /Nhân vật 3/ })).toHaveAttribute('aria-selected', 'true');
  expect(api.calls.filter((c) => !c.startsWith('GET'))).toEqual([]);
});

test('Lưu thay đổi gửi PATCH cho từng nhân vật đã đổi rồi báo đã lưu; câu đổi giọng đọc lại khi tạo lại video', async ({
  page,
}) => {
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
      [`PATCH ${JOB_PATH}/speakers/spk_0`]: patched(0, 0),
      [`PATCH ${JOB_PATH}/speakers/spk_1`]: patched(1, 63),
      [`PATCH ${JOB_PATH}/speakers/spk_2`]: patched(2, 38),
    }),
  );
  await page.goto(PAGE);

  // Đặt tên Lão Trương; Nhân vật 2 giọng gốc theo từng câu; Nhân vật 3 chọn Nữ miền Bắc trầm.
  await page.getByRole('tabpanel', { name: 'Nhân vật 1' }).getByLabel('Tên nhân vật').fill('Lão Trương');
  await page.getByRole('tab', { name: /Nhân vật 2/ }).click();
  const second = page.getByRole('tabpanel', { name: 'Nhân vật 2' });
  // Phím mũi tên trong nhóm radio chọn chế độ kế bên.
  await second.getByRole('radio', { name: /Giữ giọng gốc của nhân vật/ }).focus();
  await page.keyboard.press('ArrowRight');
  await expect(second.getByRole('radio', { name: /Giọng gốc theo từng câu/ })).toHaveAttribute('aria-checked', 'true');
  await expect(second.getByRole('radio', { name: /Giọng gốc theo từng câu/ })).toBeFocused();
  await expect(second.getByText('Câu quá ngắn hoặc ồn sẽ dùng đoạn mẫu chung bên dưới.')).toBeVisible();

  await page.getByRole('tab', { name: /Nhân vật 3/ }).click();
  const third = page.getByRole('tabpanel', { name: 'Nhân vật 3' });
  await third.getByRole('radio', { name: /Chọn một giọng có sẵn/ }).click();
  await third.getByRole('button', { name: /^Nữ miền Bắc trầm/ }).click();
  await expect(third.getByRole('button', { name: /^Nữ miền Bắc trầm/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(third.getByText('Quyền dùng giọng Nữ miền Bắc trầm:', { exact: false })).toBeVisible();
  await expect(page.getByRole('complementary').getByText('Giọng Nữ miền Bắc trầm')).toBeVisible();
  await expect(page.getByRole('tab', { name: /\(chưa lưu\)$/ })).toHaveCount(3);

  const save = page.getByRole('button', { name: 'Lưu thay đổi' });
  await save.click();
  const saved = page.getByRole('status').filter({ hasText: 'Đã lưu tên và giọng nhân vật' });
  await expect(saved).toBeVisible();
  await expect(saved).toContainText('101 câu sẽ được đọc lại bằng giọng mới khi bạn tạo lại video.');
  await expect(saved.getByRole('link', { name: 'Về video để tạo lại' })).toHaveAttribute('href', `/jobs/${JOB_ID}/result`);
  // Lưu ngay trên trang: không có hộp xử lý, không chuyển trang; hết thay đổi chưa lưu.
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page).toHaveURL(PAGE);
  await expect(page.getByRole('tab', { name: /\(chưa lưu\)$/ })).toHaveCount(0);
  await expect(page.getByRole('tab', { name: 'Lão Trương', exact: true })).toBeVisible();
  await expect(save).toBeDisabled();

  expect(patches).toEqual([
    { id: 'spk_0', body: { name: 'Lão Trương' } },
    { id: 'spk_1', body: { voice_mode: 'clone_per_line', voice_id: null } },
    { id: 'spk_2', body: { voice_mode: 'voice', voice_id: VOICE_ID } },
  ]);
  expect(api.calls).not.toContain(`POST ${JOB_PATH}/speakers/confirm`);
  expect(api.unexpected).toEqual([]);
});

test('lưu lỗi giữa chừng (giọng đã bị xoá): nhân vật lưu được thì xong, nhân vật lỗi giữ thay đổi và báo bằng lời', async ({
  page,
}) => {
  let voiceLoads = 0;
  await mockApi(
    page,
    routes({
      'GET /api/v1/voices': () => {
        voiceLoads += 1;
        return { body: voices() };
      },
      [`PATCH ${JOB_PATH}/speakers/spk_0`]: { body: { ...speakers().items[0], name: 'Lão Trương', affected_segments: 0 } },
      [`PATCH ${JOB_PATH}/speakers/spk_2`]: {
        status: 404,
        body: errorBody('VOICE_NOT_FOUND', 'Không tìm thấy giọng đọc này.'),
      },
    }),
  );
  await page.goto(PAGE);
  await page.getByRole('tabpanel', { name: 'Nhân vật 1' }).getByLabel('Tên nhân vật').fill('Lão Trương');
  await page.getByRole('tab', { name: /Nhân vật 3/ }).click();
  const third = page.getByRole('tabpanel', { name: 'Nhân vật 3' });
  await third.getByRole('radio', { name: /Chọn một giọng có sẵn/ }).click();
  await third.getByRole('button', { name: /^Nữ miền Bắc trầm/ }).click();
  await expect(third.getByRole('button', { name: /^Nữ miền Bắc trầm/ })).toHaveAttribute('aria-pressed', 'true');
  const loadsBefore = voiceLoads;

  await page.getByRole('button', { name: 'Lưu thay đổi' }).click();
  const alert = page.getByRole('alert').filter({ hasText: 'Không tìm thấy giọng này' });
  await expect(alert).toContainText('Giọng có thể đã bị xoá. Bạn chọn giọng khác nhé.');
  // Lão Trương đã lưu; Nhân vật 3 còn nguyên lựa chọn để chọn lại; danh sách giọng được tải lại.
  await expect(page.getByRole('tab', { name: 'Lão Trương', exact: true })).toBeVisible();
  await expect(page.getByRole('tab', { name: 'Nhân vật 3 (chưa lưu)' })).toBeVisible();
  await expect.poll(() => voiceLoads).toBeGreaterThan(loadsBefore);
  await expect(page.getByText('Đã lưu tên và giọng nhân vật')).toHaveCount(0);
  await expect(page.getByText('VOICE_NOT_FOUND')).toHaveCount(0);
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
  const panel = page.getByRole('tabpanel', { name: 'Nhân vật 1' });
  const box = panel.getByRole('region', { name: 'Thử nghe câu' });
  const send = box.getByRole('button', { name: 'Nghe thử câu này' });
  await expect(send).toBeDisabled();
  await box.getByRole('textbox', { name: 'Nghe Thử' }).fill('Sao giờ anh mới tới?');
  await expect(box.getByText('20 / 200 ký tự')).toBeVisible();
  await send.click();
  await expect(box.getByText('Giọng gốc của Nhân vật 1: “Sao giờ anh mới tới?”')).toBeVisible();
  expect(previewBody).toEqual({ text: 'Sao giờ anh mới tới?', job_id: JOB_ID, speaker_id: 'spk_0' });

  await box.getByRole('textbox', { name: 'Nghe Thử' }).fill('a'.repeat(201));
  await expect(box.getByRole('alert')).toHaveText('Câu dài hơn 200 ký tự, bạn rút ngắn giúp nhé.');
  await expect(send).toBeDisabled();
});

test('chọn lại đoạn mẫu bằng các câu của nhân vật (PUT ref-audio với segment_ids)', async ({ page }) => {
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
  const panel = page.getByRole('tabpanel', { name: 'Nhân vật 3' });
  await panel.getByRole('button', { name: 'Chọn đoạn mẫu khác' }).click();
  await expect(panel.getByRole('heading', { name: 'Chọn giọng mẫu' })).toBeFocused();

  const clips = panel.getByRole('list', { name: 'Chọn đoạn mẫu' });
  await expect(clips.getByText('Lời chưa rõ')).toBeVisible();
  await clips.getByRole('checkbox', { name: 'Chọn câu lúc 3:21 làm đoạn mẫu' }).click();
  await expect(panel.getByText('Đoạn mẫu mới: 1 đoạn · 3,7 giây')).toBeVisible();
  await clips.getByRole('checkbox', { name: 'Chọn câu lúc 3:52 làm đoạn mẫu' }).click();
  await expect(panel.getByText('Độ dài vừa đẹp.')).toBeVisible();
  await panel.getByRole('button', { name: 'Dùng làm đoạn mẫu' }).click();

  await expect(
    panel.getByText('Đã đổi đoạn mẫu. Giọng Việt của Nhân vật 3 sẽ theo đoạn mẫu mới khi lồng tiếng.'),
  ).toBeVisible();
  await expect(
    panel.getByText('Đoạn mẫu bạn chọn: 7 giây, ghép từ câu lúc 3:21 và 3:52. Chỉ có lời của Nhân vật 3.'),
  ).toBeVisible();
  await expect(panel.getByText('Đoạn mẫu có tiếng ồn, lời chưa rõ')).toHaveCount(0);
  expect(putBody).toEqual({ segment_ids: ['seg_00031', 'seg_00047'] });
});

test('gộp nhân vật: xác nhận rồi mở tab của nhân vật được giữ', async ({ page }) => {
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
  const panel = page.getByRole('tabpanel', { name: 'Nhân vật 3' });
  const group = panel.getByRole('group', { name: 'Gộp Nhân vật 3 vào nhân vật nào?' });
  await group.getByRole('button', { name: /Nhân vật 2/ }).click();
  await panel.getByRole('button', { name: 'Gộp nhân vật' }).click();
  const confirmBox = panel.getByRole('alertdialog', { name: 'Gộp Nhân vật 3 vào Nhân vật 2?' });
  await expect(confirmBox).toBeVisible();
  await confirmBox.getByRole('button', { name: 'Gộp nhân vật' }).click();

  await expect(page.getByText('Đã gộp Nhân vật 3 vào Nhân vật 2')).toBeVisible();
  await expect(page.getByRole('tab')).toHaveCount(2);
  await expect(page.getByRole('tab', { name: /Nhân vật 2/ })).toHaveAttribute('aria-selected', 'true');
  expect(mergeBody).toEqual({ source_ids: ['spk_2'], target_id: 'spk_1' });
});

test('đổi tên rồi Lưu thay đổi: chỉ PATCH tên, báo đã lưu, không cần tạo lại video', async ({ page }) => {
  let patchBody: unknown = null;
  const api = await mockApi(
    page,
    routes({
      [`PATCH ${JOB_PATH}/speakers/spk_0`]: (request) => {
        patchBody = json(request);
        return { body: { ...speakers().items[0], name: 'Lão Trương', affected_segments: 0 } };
      },
    }),
  );
  await page.goto(PAGE);
  await page.getByRole('tabpanel', { name: 'Nhân vật 1' }).getByLabel('Tên nhân vật').fill('Lão Trương');
  await page.getByRole('button', { name: 'Lưu thay đổi' }).click();
  const saved = page.getByRole('status').filter({ hasText: 'Đã lưu tên và giọng nhân vật' });
  await expect(saved).toContainText('Thay đổi đã được lưu.');
  // Đổi tên không làm câu nào phải đọc lại: không mời tạo lại video.
  await expect(saved.getByRole('link', { name: 'Về video để tạo lại' })).toHaveCount(0);
  await expect(page).toHaveURL(PAGE);
  expect(patchBody).toEqual({ name: 'Lão Trương' });
  await saved.getByRole('button', { name: 'Đóng thông báo' }).click();
  await expect(saved).toHaveCount(0);
  expect(api.calls.filter((c) => !c.startsWith('GET'))).toEqual([`PATCH ${JOB_PATH}/speakers/spk_0`]);
});

test('video dùng Giọng đọc chuẩn: báo bằng lời và khoá các chế độ Giọng Việt', async ({ page }) => {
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
  const radios = page
    .getByRole('tabpanel', { name: 'Nhân vật 1' })
    .getByRole('radiogroup', { name: 'Giọng Việt' })
    .getByRole('radio');
  await expect(radios).toHaveCount(3);
  for (const radio of await radios.all()) await expect(radio).toBeDisabled();
  await expect(
    page.getByRole('tabpanel', { name: 'Nhân vật 1' }).getByText('Đọc bằng Giọng đọc chuẩn · chỉ để nghe thử.'),
  ).toBeVisible();
  await expect(page.getByRole('complementary').getByText('Giọng đọc chuẩn').first()).toBeVisible();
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
  // Video đang chạy: chưa sửa được tên và giọng.
  await expect(page.getByRole('status').filter({ hasText: 'Video đang được xử lý' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Lưu thay đổi' })).toBeDisabled();
});
