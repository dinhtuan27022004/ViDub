import { expect, test, type Request } from '@playwright/test';

import {
  API,
  JOB_ID,
  baseRoutes,
  makeJob,
  makeSegment,
  outputsList,
  reviewSegments,
  sampleVideo,
  segmentList,
  serveMedia,
  task,
} from './fixtures/editorResult';
import { mockApi } from './mockApi';

const EDITOR = `/jobs/${JOB_ID}/editor`;

function json(request: Request): Record<string, unknown> {
  return (request.postDataJSON() ?? {}) as Record<string, unknown>;
}

/** WAV im lặng 8 kHz mono 16 bit, đủ để trình duyệt phát được. */
function silentWav(seconds: number): Buffer {
  const data = Buffer.alloc(16_000 * seconds);
  const head = Buffer.alloc(44);
  head.write('RIFF', 0);
  head.writeUInt32LE(36 + data.length, 4);
  head.write('WAVEfmt ', 8);
  head.writeUInt32LE(16, 16);
  head.writeUInt16LE(1, 20);
  head.writeUInt16LE(1, 22);
  head.writeUInt32LE(8_000, 24);
  head.writeUInt32LE(16_000, 28);
  head.writeUInt16LE(2, 32);
  head.writeUInt16LE(16, 34);
  head.write('data', 36);
  head.writeUInt32LE(data.length, 40);
  return Buffer.concat([head, data]);
}

test.describe('Duyệt phụ đề', () => {
  test('danh sách câu song ngữ, bấm câu thì mở tại chỗ và video tua tới câu; gõ lời thì tự lưu, Hoàn tác trả lời cũ', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const segments = reviewSegments();
    const patches: Record<string, unknown>[] = [];
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/segments`]: { body: segmentList(segments) },
      [`GET ${API}/outputs`]: { body: outputsList(false) },
      [`PATCH ${API}/segments/seg_00001`]: (request) => {
        const body = json(request);
        patches.push(body);
        const current = segments[0]!;
        const next = { ...current, vi: body.vi as string, vi_edited: true, version: (body.version as number) + 1 };
        segments[0] = next;
        return { body: next };
      },
    });
    await serveMedia(page, sampleVideo());
    await page.goto(EDITOR);

    await expect(page).toHaveTitle('Sửa phụ đề · Lồng Tiếng Việt');
    const list = page.getByRole('list', { name: 'Các câu phụ đề' });
    await expect(list.getByRole('listitem')).toHaveCount(4);
    // Câu đầu mở sẵn; các câu khác là dòng bấm được.
    await expect(page.getByRole('heading', { level: 3, name: 'Lão Trương' })).toBeVisible();
    const row2 = list.getByRole('button', { name: /0:04\s*Nhân vật 2/ });
    await expect(row2).toContainText('路上堵车了，对不起。');
    await expect(row2).toContainText('Chưa có lời tiếng Việt');

    await row2.click();
    await expect(page.getByRole('heading', { level: 3, name: 'Nhân vật 2' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Thu gọn câu 0:04–0:06' })).toBeVisible();
    // Video tua tới câu: phụ đề trên khung hiện lời gốc và nhãn nhân vật · thời điểm.
    const player = page.getByRole('region', { name: 'Video gốc' });
    await expect(player.getByText('路上堵车了，对不起。')).toBeVisible();
    await expect(player.getByText('[Chưa có lời tiếng Việt]')).toBeVisible();
    await expect(player.getByText('Nhân vật 2 · 0:04')).toBeVisible();
    await expect(page.getByText('Chưa có lời Việt', { exact: true })).toBeVisible();

    // Mở lại câu 1 trên dòng thời gian rồi sửa lời.
    await page.getByRole('button', { name: 'Lão Trương · 0:01–0:03' }).click();
    const vi = page.getByRole('textbox', { name: 'Tiếng Việt' });
    await expect(vi).toHaveValue('Sao giờ anh mới tới?');
    // Độ dài tính bằng âm tiết (ADR 0993): 5 âm tiết dưới mức nên có 6 thì Hơi ngắn, vẫn lưu được.
    await expect(page.locator('#ed-vi-fit')).toHaveText('Hơi ngắn · 5 / 10 âm tiết');
    await expect(page.locator('#ed-vi-help')).toContainText('nên có khoảng 6–10 âm tiết');
    await vi.fill('Sao giờ này anh mới tới?');
    await expect(page.locator('#ed-vi-fit')).toHaveText('Vừa khít · 6 / 10 âm tiết');
    await expect(page.getByRole('status').filter({ hasText: 'Đang lưu…' })).toBeVisible();
    await expect(page.getByRole('status').filter({ hasText: 'Đã lưu' })).toBeVisible({ timeout: 5000 });
    expect(patches).toEqual([{ vi: 'Sao giờ này anh mới tới?', version: 2 }]);

    // Gõ quá vi_max_syllables: ô chuyển đỏ và báo dư (17 âm tiết, tối đa 10).
    await vi.fill('Sao giờ này anh mới tới đây vậy, mọi người chờ anh lâu lắm rồi đó nha?');
    await expect(vi).toHaveAttribute('aria-invalid', 'true');
    await expect(page.locator('#ed-vi-fit')).toHaveText('Quá dài · 17 / 10 âm tiết');
    await expect(page.locator('#ed-vi-help')).toContainText('Dư 7 âm tiết');
    await expect(page.getByRole('status').filter({ hasText: 'Đã lưu' })).toBeVisible({ timeout: 5000 });

    // Hoàn tác trả về lời trước đợt gõ (cả đợt gõ liền là một lần sửa), PATCH kèm version mới nhất.
    await page.getByRole('button', { name: 'Hoàn tác: sửa lời câu lúc 0:01' }).click();
    await expect(vi).toHaveValue('Sao giờ anh mới tới?');
    await expect(page.getByText('Đã hoàn tác: sửa lời câu lúc 0:01.')).toBeVisible();
    await expect.poll(() => patches.length).toBe(3);
    expect(patches[2]).toEqual({ vi: 'Sao giờ anh mới tới?', version: 4 });
    await expect(page.getByRole('button', { name: 'Hoàn tác (chưa có thay đổi)' })).toBeDisabled();

    // Không lộ chuỗi kỹ thuật.
    await expect(page.getByText(/seg_\d|spk_\d|job_7k2m9qxa|VI_TOO_LONG/)).toHaveCount(0);
    expect(api.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('dừng vì nhân vật chưa có giọng: báo lý do; Dịch giúp tôi chạy task; câu chưa có lời không chặn Tiếp tục lồng tiếng', async ({
    page,
  }) => {
    const segments = reviewSegments();
    // Hai câu chưa có lời Việt: câu 2 và câu 3.
    segments[2] = { ...segments[2]!, vi: null, flags: { ...segments[2]!.flags, too_long: false } };
    let taskPolls = 0;
    let approveCalls = 0;
    let job = makeJob('awaiting_review', { pause_reason: 'speakers_without_voice' });
    await mockApi(page, {
      ...baseRoutes(() => job),
      [`GET ${API}/segments`]: { body: segmentList(segments) },
      [`GET ${API}/outputs`]: { body: outputsList(false) },
      [`POST ${API}/approve`]: () => {
        approveCalls += 1;
        job = makeJob('running', { current_stage: 'tts' });
        return {
          status: 202,
          body: {
            id: JOB_ID,
            status: 'queued',
            next_stage: 'tts',
            summary: {
              segments: 4,
              vi_edited_segments: 0,
              speakers: 2,
              speakers_using_clone: 1,
              speakers_using_clone_per_line: 0,
              speakers_using_voice: 1,
            },
            warnings: [],
          },
        };
      },
      [`POST ${API}/segments/seg_00002/retranslate`]: {
        status: 202,
        body: {
          task_id: 'task_m7c3v8wq',
          action: 'retranslate',
          status: 'queued',
          job_id: JOB_ID,
          segment_id: 'seg_00002',
          queue_position: 1,
          eta_hint: 'Đang nạp model, khoảng 30 giây',
        },
      },
      'GET /api/v1/tasks/task_m7c3v8wq': () => {
        taskPolls += 1;
        if (taskPolls < 2) return { body: task('task_m7c3v8wq', 'retranslate', 'queued') };
        segments[1] = { ...segments[1]!, vi: 'Đường kẹt xe quá, xin lỗi nhé.', version: 3 };
        return { body: task('task_m7c3v8wq', 'retranslate', 'done', { vi: 'Đường kẹt xe quá, xin lỗi nhé.' }) };
      },
      [`GET ${API}/segments/seg_00002`]: () => ({ body: segments[1] }),
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);

    // Lý do dừng (docs/adr/1010) và lối sửa: mở Nhân vật và giọng.
    const paused = page.getByRole('alert').filter({ hasText: 'Có nhân vật chưa có giọng nên chưa lồng giọng được' });
    await expect(paused).toBeVisible();
    await expect(paused).toContainText('rồi quay lại bấm “Tiếp tục lồng tiếng”');
    await expect(paused.getByRole('link', { name: 'Mở Nhân vật và giọng' })).toHaveAttribute(
      'href',
      `/jobs/${JOB_ID}/speakers`,
    );
    await expect(page.getByText('4 câu · 2 câu chưa có lời')).toBeVisible();

    await page.getByRole('list', { name: 'Các câu phụ đề' }).getByRole('button', { name: /0:04\s*Nhân vật 2/ }).click();
    await expect(page.getByRole('heading', { level: 3, name: 'Nhân vật 2' })).toBeVisible();
    await page.getByRole('button', { name: 'Dịch giúp tôi' }).click();
    await expect(page.getByText('Đang dịch câu này')).toBeVisible();
    await expect(page.getByText('Đã có bản dịch mới, vừa khít 7 / 10 âm tiết.', { exact: false })).toBeVisible({
      timeout: 10_000,
    });
    await expect(page.getByRole('textbox', { name: 'Tiếng Việt' })).toHaveValue('Đường kẹt xe quá, xin lỗi nhé.');
    // Chưa ưng thì Hoàn tác về lời cũ (trống).
    await expect(page.getByRole('button', { name: 'Hoàn tác: dịch câu lúc 0:04' })).toBeEnabled();
    await expect(page.getByText('4 câu · 1 câu chưa có lời')).toBeVisible();

    // Còn câu 3 chưa có lời vẫn lồng tiếp được: video phát tiếng gốc ở câu đó.
    await page.getByRole('button', { name: 'Tiếp tục lồng tiếng' }).click();
    await expect(page.getByRole('dialog', { name: 'Đang lồng tiếng' })).toBeVisible();
    expect(approveCalls).toBe(1);
    await expect(page.getByText(/Còn \d+ câu chưa có lời tiếng Việt/)).toHaveCount(0);
  });

  test('giọng đọc tạm dừng: Tiếp tục lồng tiếng gửi approve, hộp Đang lồng tiếng chạy tới 100% rồi tự mở trang video', async ({
    page,
  }) => {
    const segments = reviewSegments().map((s) => (s.vi === null ? { ...s, vi: 'Kẹt xe quá, xin lỗi.' } : s));
    let status: 'awaiting_review' | 'running' | 'completed' = 'awaiting_review';
    await mockApi(page, {
      ...baseRoutes(() =>
        makeJob(
          status,
          status === 'running'
            ? { current_stage: 'tts' }
            : status === 'awaiting_review'
              ? { pause_reason: 'tts_unavailable' }
              : {},
        ),
      ),
      [`GET ${API}/segments`]: { body: segmentList(segments) },
      [`GET ${API}/outputs`]: () => ({ body: outputsList(status === 'completed') }),
      [`POST ${API}/approve`]: () => {
        status = 'completed';
        return {
          status: 202,
          body: {
            id: JOB_ID,
            status: 'queued',
            next_stage: 'tts',
            summary: {
              segments: 4,
              vi_edited_segments: 0,
              speakers: 2,
              speakers_using_clone: 2,
              speakers_using_clone_per_line: 0,
              speakers_using_voice: 0,
            },
            warnings: [{ code: 'VI_TOO_LONG', segment_id: 'seg_00003', message: 'Bản dịch 12 âm tiết, vượt tối đa 9 âm tiết' }],
          },
        };
      },
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);
    await expect(page.getByRole('alert').filter({ hasText: 'Giọng đọc của video này đang tạm dừng' })).toContainText(
      'Bạn thử bấm “Tiếp tục lồng tiếng” sau ít phút, phụ đề vẫn được giữ.',
    );
    await page.getByRole('button', { name: 'Tiếp tục lồng tiếng' }).click();
    const dialog = page.getByRole('dialog', { name: 'Đang lồng tiếng' });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText('Ghép với nhạc nền')).toBeVisible();
    await expect(page).toHaveURL(`/jobs/${JOB_ID}/result`, { timeout: 10_000 });
    await expect(page.getByRole('link', { name: 'Tải video MP4' })).toBeVisible();
  });

  for (const status of ['awaiting_review', 'completed'] as const) {
    test(`câu hơi dài (${status}): Rút gọn giúp tôi cả 1 câu gửi một lô rồi báo đã rút gọn`, async ({ page }) => {
      const segments = reviewSegments();
      let batchBody: Record<string, unknown> | null = null;
      await mockApi(page, {
        ...baseRoutes(makeJob(status)),
        [`GET ${API}/segments`]: () => ({ body: segmentList(segments) }),
        [`GET ${API}/outputs`]: { body: outputsList(status === 'completed') },
        [`POST ${API}/segments/shorten`]: (request) => {
          batchBody = json(request);
          return {
            status: 202,
            body: {
              task_id: 'task_4h7k2m9q',
              action: 'shorten',
              status: 'queued',
              job_id: JOB_ID,
              segment_ids: ['seg_00003'],
              queue_position: 1,
              eta_hint: null,
            },
          };
        },
        'GET /api/v1/tasks/task_4h7k2m9q': () => {
          segments[2] = { ...segments[2]!, vi: 'Mai bàn tiếp nhé, ai cũng mệt rồi.', version: 3, flags: { ...segments[2]!.flags, too_long: false } };
          return {
            body: task('task_4h7k2m9q', 'shorten', 'done', {
              items: [
                {
                  segment_id: 'seg_00003',
                  vi: 'Mai bàn tiếp nhé, ai cũng mệt rồi.',
                  previous_vi: 'Chuyện này mai bàn tiếp đi, hôm nay ai cũng mệt rồi.',
                  still_too_long: false,
                },
              ],
            }),
          };
        },
      });
      await serveMedia(page, null);
      await page.goto(EDITOR);
      await expect(page.getByText('Còn 1 câu hơi dài')).toBeVisible();
      await page.getByRole('button', { name: 'Rút gọn giúp tôi cả 1 câu' }).click();
      await expect(page.getByText('Đã rút gọn 1 câu')).toBeVisible({ timeout: 10_000 });
      expect(batchBody).toEqual({ segment_ids: ['seg_00003'] });
    });
  }

  test('nghe giọng cũ rồi sửa lời: nút đổi thành Tạo giọng mới và nghe thử, bấm thì tạo giọng mới', async ({ page }) => {
    const ready = { status: 'done', stale: false, audio_url: `${API}/segments/seg_00001/audio?kind=tts`, duration: 1, target_duration: 1, duration_mode: 2, speed: 1 };
    let segment: Record<string, unknown> = { ...reviewSegments()[0]!, tts: ready };
    let synthesized = 0;
    await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/segments`]: () => ({ body: segmentList([segment, ...reviewSegments().slice(1)]) }),
      [`GET ${API}/outputs`]: { body: outputsList(false) },
      [`PATCH ${API}/segments/seg_00001`]: (request) => {
        segment = { ...segment, ...json(request), version: 9, vi_edited: true, tts: { ...ready, stale: true } };
        return { body: segment };
      },
      [`POST ${API}/segments/seg_00001/synthesize`]: () => {
        synthesized += 1;
        return {
          status: 202,
          body: { task_id: 'task_k2p9x4mz', action: 'synthesize', status: 'queued', job_id: JOB_ID, segment_id: 'seg_00001', queue_position: 1, eta_hint: null },
        };
      },
      'GET /api/v1/tasks/task_k2p9x4mz': { body: task('task_k2p9x4mz', 'synthesize', 'queued', null) },
    });
    await serveMedia(page, null);
    await page.route(`**${API}/segments/seg_00001/audio*`, (route) => route.fulfill({ contentType: 'audio/wav', body: silentWav(1) }));
    await page.goto(EDITOR);
    await page.getByRole('button', { name: 'Nghe thử giọng Việt' }).click();
    await expect(page.getByRole('button', { name: 'Tạm dừng giọng Việt' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Nghe thử giọng Việt' })).toBeVisible();
    await page.getByRole('textbox', { name: 'Tiếng Việt' }).fill('Giờ này anh mới tới à?');
    await page.getByRole('button', { name: 'Tạo giọng mới và nghe thử' }).click();
    await expect(page.getByRole('button', { name: 'Đang tạo giọng Việt mới cho câu này' })).toBeDisabled();
    expect(synthesized).toBe(1);
  });

  test('Cần kiểm tra khi lệch xưng hô: Đã kiểm tra xong thì nhãn mất; tắt tiếng track chỉ đổi ở trình phát', async ({
    page,
  }) => {
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/segments`]: { body: segmentList(reviewSegments()) },
      [`GET ${API}/outputs`]: { body: outputsList(false) },
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);
    await page.getByRole('list', { name: 'Các câu phụ đề' }).getByRole('button', { name: /0:09/ }).click();
    await expect(page.getByText('Cần kiểm tra', { exact: true })).toBeVisible();
    await expect(page.getByText('Xưng hô có thể chưa khớp ma trận.')).toBeVisible();
    await page.getByRole('button', { name: 'Đã kiểm tra xong' }).click();
    await expect(page.getByText('Đã ghi nhận: bạn đã kiểm tra câu này.')).toBeVisible();
    await expect(page.getByText('Cần kiểm tra', { exact: true })).toHaveCount(0);

    const timeline = page.getByRole('region', { name: 'Dòng thời gian' });
    const muteBg = timeline.getByRole('button', { name: 'Tắt âm thanh nền' });
    await muteBg.click();
    await expect(muteBg).toHaveAttribute('aria-pressed', 'true');
    const muteLao = timeline.getByRole('button', { name: 'Tắt tiếng Lão Trương' });
    await muteLao.click();
    await expect(muteLao).toHaveAttribute('aria-pressed', 'true');
    // Không có request ghi nào: chỉ đổi ở trình phát.
    expect(api.calls.filter((c) => !c.startsWith('GET'))).toEqual([]);
  });

  test('Nghe thử giọng Việt: câu chưa có giọng thì tạo giọng mới rồi báo đã có giọng nghe thử', async ({ page }) => {
    const segments = reviewSegments();
    await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/segments`]: { body: segmentList(segments) },
      [`GET ${API}/outputs`]: { body: outputsList(false) },
      [`POST ${API}/segments/seg_00001/synthesize`]: {
        status: 202,
        body: {
          task_id: 'task_k2p9x4mz',
          action: 'synthesize',
          status: 'queued',
          job_id: JOB_ID,
          segment_id: 'seg_00001',
          queue_position: 1,
          eta_hint: null,
        },
      },
      'GET /api/v1/tasks/task_k2p9x4mz': () => {
        segments[0] = {
          ...segments[0]!,
          version: 3,
          tts: { status: 'done', stale: false, audio_url: `${API}/segments/seg_00001/audio?kind=tts`, duration: 2.4, target_duration: 2.6, duration_mode: 2, speed: 1 },
        };
        return { body: task('task_k2p9x4mz', 'synthesize', 'done', { audio_url: 'x', duration: 2.4, adapter: 'indextts2_vi' }) };
      },
      [`GET ${API}/segments/seg_00001`]: () => ({ body: segments[0] }),
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);
    await page.getByRole('button', { name: 'Tạo giọng mới và nghe thử' }).click();
    await expect(page.getByRole('button', { name: 'Đang tạo giọng Việt mới cho câu này' })).toBeDisabled();
    await expect(page.getByText('Đã tạo giọng nghe thử.', { exact: true })).toBeVisible({ timeout: 10_000 });
  });

  test('video đã xong: Tạo lại video với các thay đổi gửi rerun từ tts, chỉ câu đã đổi, miễn phí; câu chưa có lời không chặn', async ({
    page,
  }) => {
    // Câu 2 chưa có lời Việt: khâu tts bỏ qua, video phát tiếng gốc ở câu đó (docs/adr/1010).
    const segments = reviewSegments().map((s, i) => ({
      ...s,
      tts:
        s.vi === null
          ? null
          : { status: 'done', stale: i === 0, audio_url: `${API}/segments/${s.id}/audio?kind=tts`, duration: 2, target_duration: 2, duration_mode: 2, speed: 1 },
    }));
    let rerunBody: Record<string, unknown> | null = null;
    let job = makeJob('completed', { outputs_stale: true });
    await mockApi(page, {
      ...baseRoutes(() => job),
      [`GET ${API}/segments`]: { body: segmentList(segments) },
      [`GET ${API}/outputs`]: { body: outputsList(true, true) },
      'GET /api/v1/credits/estimate': {
        body: { kind: 'rerender', duration: 12, minutes: 1, credits_per_minute: 1, credits: 0, free: true, balance: 12, enough: true, shortfall: 0, balance_after: 12, suggested_pack_id: null },
      },
      [`POST ${API}/rerun`]: (request) => {
        rerunBody = json(request);
        job = makeJob('queued', {
          run_no: 2,
          billing: { kind: 'rerender', status: 'free', credits: 0, run_no: 2, hold_id: null },
          stages: makeJob('completed').stages.map((s) => (s.name === 'tts' || s.name === 'mix' ? { ...s, status: 'pending', progress: 0 } : s)),
        });
        return {
          status: 202,
          body: {
            id: JOB_ID,
            status: 'queued',
            from_stage: 'tts',
            reset_stages: ['tts', 'mix'],
            stale_segments: 1,
            queue_position: 1,
            run_no: 2,
            tts_adapter: 'indextts2_vi',
            billing: { kind: 'rerender', status: 'free', credits: 0, run_no: 2, hold_id: null },
          },
        };
      },
    });
    await serveMedia(page, sampleVideo());
    await page.goto(EDITOR);
    await expect(page.getByRole('region', { name: 'Video đã lồng tiếng' })).toBeVisible();
    await expect(page.getByRole('group', { name: 'Âm thanh' }).getByRole('button', { name: 'Tiếng Việt' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(page.getByText('Cần đọc lại giọng', { exact: true })).toBeVisible();
    await expect(page.getByText('4 câu · 1 câu chưa có lời')).toBeVisible();
    const rerun = page.getByRole('button', { name: 'Tạo lại video với các thay đổi · Miễn phí' });
    await rerun.click();
    await expect(page.getByText(/Còn \d+ câu chưa có lời tiếng Việt/)).toHaveCount(0);
    await expect(page.getByText('Đang tạo lại video với các thay đổi')).toBeVisible();
    await expect(page.getByText('Hệ thống chỉ đọc lại giọng cho 1 câu đã sửa', { exact: false })).toBeVisible();
    await expect(page.getByText('Miễn phí, không trừ credit.', { exact: false })).toBeVisible();
    expect(rerunBody).toEqual({ from_stage: 'tts', only_stale: true, keep_manual_edits: true, expected_credits: 0 });
    // Đang tạo lại: câu chỉ đọc, nút chính là Xem tiến độ.
    await expect(page.getByText('Video đang được tạo lại nên tạm thời chưa sửa được.', { exact: false })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Xem tiến độ' }).first()).toBeVisible();
  });

  test('có bản xem trước 480p: video gốc phát source_preview, video đã lồng phát preview', async ({ page }) => {
    const segments = reviewSegments().map((s) => ({
      ...s,
      vi: s.vi ?? 'Kẹt xe quá, xin lỗi.',
      tts: { status: 'done', stale: false, audio_url: `${API}/segments/${s.id}/audio?kind=tts`, duration: 2, target_duration: 2, duration_mode: 2, speed: 1 },
    }));
    let status: 'awaiting_review' | 'completed' = 'awaiting_review';
    const api = await mockApi(page, {
      ...baseRoutes(() => makeJob(status)),
      [`GET ${API}/segments`]: { body: segmentList(segments) },
      [`GET ${API}/outputs`]: () => ({ body: outputsList(status === 'completed', false, true) }),
    });
    const media = await serveMedia(page, sampleVideo());
    await page.goto(EDITOR);
    await expect(page.getByRole('region', { name: 'Video gốc' })).toBeVisible();
    const player = page.locator('video');
    await expect(player).toHaveAttribute('src', `${API}/outputs/source_preview`);

    status = 'completed';
    await page.goto(EDITOR);
    await expect(page.getByRole('region', { name: 'Video đã lồng tiếng' })).toBeVisible();
    await expect(player).toHaveAttribute('src', `${API}/outputs/preview?run_no=1`);
    await page.getByRole('group', { name: 'Âm thanh' }).getByRole('button', { name: 'Tiếng gốc' }).click();
    await expect(player).toHaveAttribute('src', `${API}/outputs/source_preview`);
    expect(media.filter((p) => p.endsWith('/outputs/video') || p.endsWith('/outputs/source'))).toEqual([]);
    expect(api.unexpected).toEqual([]);
  });

  test('phóng to khung phim: vẫn sửa câu ở cột phải, Esc hoặc Thoát phóng to để về; thu gọn câu thì khung sửa nhắc chọn câu', async ({
    page,
  }) => {
    await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/segments`]: { body: segmentList(reviewSegments()) },
      [`GET ${API}/outputs`]: { body: outputsList(false) },
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);
    const zoom = page.getByRole('button', { name: 'Phóng to khung phim' });
    await zoom.click();
    await expect(page.getByRole('button', { name: 'Thu nhỏ khung phim' })).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByRole('textbox', { name: 'Tiếng Việt' })).toBeEditable();
    await page.getByRole('list', { name: 'Các câu phụ đề' }).getByRole('button', { name: /0:04/ }).click();
    await expect(page.getByRole('heading', { level: 3, name: 'Nhân vật 2' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('button', { name: 'Thoát phóng to' })).toHaveCount(0);
    await zoom.click();
    await page.getByRole('button', { name: 'Thoát phóng to' }).click();
    await expect(zoom).toHaveAttribute('aria-pressed', 'false');

    // Kịch bản: thu gọn câu thì câu trở lại thành một dòng trong danh sách.
    await page.getByRole('button', { name: 'Thu gọn câu 0:04–0:06' }).click();
    await expect(page.getByRole('textbox', { name: 'Tiếng Việt' })).toHaveCount(0);
    await expect(page.getByRole('list', { name: 'Các câu phụ đề' }).getByRole('button', { name: /0:04/ })).toBeVisible();
    // Phóng to có khung sửa riêng cạnh danh sách gọn: chưa chọn câu thì nhắc chọn câu.
    await zoom.click();
    await expect(page.getByText('Chọn một câu trong danh sách hoặc trên dòng thời gian để sửa.')).toBeVisible();
    await page.getByRole('list', { name: 'Các câu phụ đề' }).getByRole('button', { name: /0:01/ }).click();
    const panel = page.getByRole('region', { name: 'Sửa câu đang chọn' });
    await expect(panel.getByText(/^Câu\s*1\s*\/\s*4$/)).toBeVisible();
    await expect(panel.getByRole('button', { name: 'Câu trước' })).toBeDisabled();
    await panel.getByRole('button', { name: 'Câu sau' }).click();
    await expect(page.getByRole('heading', { level: 3, name: 'Nhân vật 2' })).toBeVisible();
    await expect(panel.getByText(/^Câu\s*2\s*\/\s*4$/)).toBeVisible();
  });

  test('một bố cục Kịch bản hai cột đều nhau; bấm dòng thời gian mở ngay câu ở chỗ bấm; Alt+↑/↓ đổi câu', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/segments`]: { body: segmentList(reviewSegments()) },
      [`GET ${API}/outputs`]: { body: outputsList(false) },
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);

    // Không còn nút đổi bố cục; câu đầu mở khung sửa ngay trong kịch bản.
    await expect(page.getByRole('group', { name: 'Bố cục' })).toHaveCount(0);
    const list = page.getByRole('list', { name: 'Các câu phụ đề' });
    await expect(list.getByRole('textbox', { name: 'Tiếng Việt' })).toHaveValue('Sao giờ anh mới tới?');

    // Hai cột đều nhau: video và dòng thời gian bên trái, kịch bản bên phải.
    const player = await page.getByRole('region', { name: 'Video gốc' }).boundingBox();
    const script = await page.getByRole('region', { name: 'Phụ đề tiếng Việt' }).boundingBox();
    expect(player && script).toBeTruthy();
    if (player && script) {
      expect(script.x).toBeGreaterThan(player.x + player.width - 1);
      expect(Math.abs(script.width - player.width)).toBeLessThan(4);
    }

    // Bấm vào thước thời gian ngay trên khối câu 0:07: câu đó mở ngay ở cột phải.
    const timeline = page.getByRole('region', { name: 'Dòng thời gian' });
    const clip = await timeline.getByRole('button', { name: /0:07/ }).boundingBox();
    const lanes = timeline.locator('[data-seek="true"]');
    const lanesBox = await lanes.boundingBox();
    expect(clip && lanesBox).toBeTruthy();
    if (clip && lanesBox) {
      await lanes.click({ position: { x: clip.x + clip.width / 2 - lanesBox.x, y: 6 } });
    }
    await expect(list.getByRole('textbox', { name: 'Tiếng Việt' })).toHaveValue(
      'Chuyện này mai bàn tiếp đi, hôm nay ai cũng mệt rồi.',
    );
    await expect(page.getByRole('button', { name: 'Thu gọn câu 0:07–0:09' })).toBeInViewport();
    await expect(timeline.getByLabel('Vị trí hiện tại')).toHaveText(/0:0[78]/);

    await page.keyboard.press('Alt+ArrowDown');
    await expect(list.getByRole('textbox', { name: 'Tiếng Việt' })).toHaveValue('Vậy cháu về trước nhé.');
    await page.keyboard.press('Alt+ArrowUp');
    await expect(list.getByRole('textbox', { name: 'Tiếng Việt' })).toHaveValue(
      'Chuyện này mai bàn tiếp đi, hôm nay ai cũng mệt rồi.',
    );
    expect(errors).toEqual([]);
  });

  test('đang lồng tiếng lần đầu: Sửa phụ đề chỉ đọc, báo Đang lồng tiếng Việt, nút chính là Xem tiến độ', async ({ page }) => {
    const job = makeJob('running', { current_stage: 'tts', pause_reason: null });
    job.stages = job.stages.map((s) => (s.name === 'tts' ? { ...s, status: 'running', progress: 0.4 } : s));
    const api = await mockApi(page, {
      ...baseRoutes(job),
      [`GET ${API}/segments`]: { body: segmentList(reviewSegments()) },
      [`GET ${API}/outputs`]: { body: outputsList(false) },
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);

    const notice = page.getByRole('status').filter({ hasText: 'Đang lồng tiếng Việt' });
    await expect(notice).toBeVisible();
    await expect(notice).toContainText('Hệ thống đang đọc lời tiếng Việt cho 4 câu.');
    await expect(notice).toContainText('sửa được khi video lồng xong');
    await expect(page.getByRole('link', { name: 'Xem tiến độ' }).first()).toHaveAttribute('href', `/jobs/${JOB_ID}`);
    await expect(page.getByRole('button', { name: /^Tiếp tục/ })).toHaveCount(0);
    // Phụ đề và video vẫn xem được; câu đang mở chỉ đọc.
    await expect(page.getByRole('list', { name: 'Các câu phụ đề' }).getByRole('listitem')).toHaveCount(4);
    await expect(
      page.getByText('Video đang được lồng tiếng nên tạm thời chưa sửa được.', { exact: false }),
    ).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Tiếng Việt' })).toHaveCount(0);
    expect(api.calls.filter((c) => !c.startsWith('GET'))).toEqual([]);
  });

  test('1000 câu: danh sách ảo chỉ dựng phần đang thấy và cuộn được tới câu cuối', async ({ page }) => {
    const many = Array.from({ length: 1000 }, (_, i) =>
      makeSegment(i + 1, { start: i * 3, end: i * 3 + 2.5, vi: `Câu số ${i + 1}` }),
    );
    await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review', { input: { filename: 'dai.mp4', size_bytes: 1, duration: 3000 } })),
      [`GET ${API}/segments`]: { body: segmentList(many) },
      [`GET ${API}/outputs`]: { body: outputsList(false) },
    });
    await serveMedia(page, null);
    const started = Date.now();
    await page.goto(EDITOR);
    const list = page.getByRole('list', { name: 'Các câu phụ đề' });
    await expect(list.getByText('Câu số 2', { exact: true })).toBeVisible();
    expect(Date.now() - started).toBeLessThan(15_000);
    expect(await list.getByRole('listitem').count()).toBeLessThan(60);
    await list.evaluate((el) => {
      el.scrollTop = el.scrollHeight;
    });
    await expect(list.getByText('Câu số 1000', { exact: true })).toBeVisible();
  });
});
