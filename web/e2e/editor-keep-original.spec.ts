import { expect, test, type Request } from '@playwright/test';

import {
  API,
  JOB_ID,
  baseRoutes,
  makeJob,
  outputsList,
  reviewSegments,
  segmentList,
  serveMedia,
  task,
} from './fixtures/editorResult';
import { mockApi } from './mockApi';

const EDITOR = `/jobs/${JOB_ID}/editor`;

function json(request: Request): Record<string, unknown> {
  return (request.postDataJSON() ?? {}) as Record<string, unknown>;
}

test.describe('Duyệt phụ đề: câu giữ tiếng gốc (tiếng hét, cảm thán)', () => {
  test('câu không lời hiện nhãn thay ô lời Việt, Dịch câu này thì dịch lại; Giữ tiếng gốc cho câu thường', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const segments = reviewSegments();
    segments[2] = {
      ...segments[2]!,
      text: '啊——！',
      vi: null,
      keep_original: true,
      keep_original_by: 'rule',
      flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false },
    };
    const patches: { id: string; body: Record<string, unknown> }[] = [];
    let polls = 0;
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/segments`]: () => ({ body: segmentList(segments) }),
      [`GET ${API}/outputs`]: { body: outputsList(false) },
      [`PATCH ${API}/segments/seg_00003`]: (request) => {
        const body = json(request);
        patches.push({ id: 'seg_00003', body });
        segments[2] = {
          ...segments[2]!,
          keep_original: body.keep_original as boolean,
          keep_original_by: 'user',
          vi: null,
          version: (body.version as number) + 1,
        };
        return { body: segments[2] };
      },
      [`POST ${API}/segments/seg_00003/retranslate`]: {
        status: 202,
        body: {
          task_id: 'task_k3p9x2wq',
          action: 'retranslate',
          status: 'queued',
          job_id: JOB_ID,
          segment_id: 'seg_00003',
          queue_position: 1,
          eta_hint: null,
        },
      },
      'GET /api/v1/tasks/task_k3p9x2wq': () => {
        polls += 1;
        if (polls < 2) return { body: task('task_k3p9x2wq', 'retranslate', 'queued') };
        segments[2] = { ...segments[2]!, vi: 'Á á á!', version: segments[2]!.version + 1 };
        return { body: task('task_k3p9x2wq', 'retranslate', 'done', { vi: 'Á á á!' }) };
      },
      [`GET ${API}/segments/seg_00003`]: () => ({ body: segments[2] }),
      [`PATCH ${API}/segments/seg_00001`]: (request) => {
        const body = json(request);
        patches.push({ id: 'seg_00001', body });
        segments[0] = {
          ...segments[0]!,
          keep_original: true,
          keep_original_by: 'user',
          vi: null,
          version: (body.version as number) + 1,
        };
        return { body: segments[0] };
      },
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);

    const list = page.getByRole('list', { name: 'Các câu phụ đề' });
    const row3 = list.getByRole('button', { name: /0:07\s*Lão Trương/ });
    await expect(row3).toContainText('啊——！');
    await expect(row3).toContainText('Giữ tiếng gốc');
    await expect(row3).not.toContainText('Chưa có lời tiếng Việt');

    // Mở câu không lời: câu gốc và nhãn mờ, không có ô lời tiếng Việt hay thanh độ dài.
    await row3.click();
    const note = page.getByRole('note');
    await expect(note).toContainText('Giữ tiếng gốc (tiếng hét, cảm thán)');
    await expect(note).toContainText('video giữ nguyên giọng gốc của diễn viên');
    await expect(page.getByRole('textbox', { name: 'Tiếng Việt' })).toHaveCount(0);
    await expect(page.locator('#ed-vi-fit')).toHaveCount(0);
    await expect(page.locator('#cau-dang-sua').getByText('Chưa có lời Việt', { exact: true })).toHaveCount(0);
    // Phụ đề trên khung chỉ có câu gốc.
    const player = page.getByRole('region', { name: 'Video gốc' });
    await expect(player.getByText('啊——！')).toBeVisible();
    await expect(player.getByText('[Chưa có lời tiếng Việt]')).toHaveCount(0);

    // Câu giữ tiếng gốc không bị tính là câu thiếu lời (chỉ còn câu 2).
    await expect(page.getByText('4 câu · 1 câu chưa có lời')).toBeVisible();

    // Dịch câu này: bỏ giữ tiếng gốc rồi dịch lại câu đó.
    await note.getByRole('button', { name: 'Dịch câu này' }).click();
    await expect.poll(() => patches.length).toBe(1);
    expect(patches[0]).toEqual({ id: 'seg_00003', body: { keep_original: false, version: 2 } });
    const vi = page.getByRole('textbox', { name: 'Tiếng Việt' });
    await expect(vi).toHaveValue('Á á á!', { timeout: 10_000 });
    await expect(page.getByText(/Đã có bản dịch mới/)).toBeVisible();

    // Câu thường: nút Giữ tiếng gốc.
    await list.getByRole('button', { name: /0:01\s*Lão Trương/ }).click();
    await page.getByRole('button', { name: 'Giữ tiếng gốc', exact: true }).click();
    await expect.poll(() => patches.length).toBe(2);
    expect(patches[1]).toEqual({ id: 'seg_00001', body: { keep_original: true, version: 2 } });
    await expect(page.getByRole('note')).toContainText('Giữ tiếng gốc (tiếng hét, cảm thán)');
    await expect(page.getByText(/Đã giữ tiếng gốc cho câu này/)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Hoàn tác: giữ tiếng gốc câu lúc 0:01' })).toBeEnabled();

    await expect(page.getByText(/seg_\d|spk_\d|job_7k2m9qxa|keep_original/)).toHaveCount(0);
    expect(api.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('lọc câu nên xem lại (?can-xem-lai) bỏ qua câu giữ tiếng gốc', async ({ page }) => {
    const segments = reviewSegments();
    segments[2] = {
      ...segments[2]!,
      text: '啊——！',
      vi: null,
      keep_original: true,
      keep_original_by: 'rule',
      flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false },
    };
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('completed')),
      [`GET ${API}/segments`]: { body: segmentList(segments) },
      [`GET ${API}/outputs`]: { body: outputsList(true) },
    });
    await serveMedia(page, null);
    await page.goto(`${EDITOR}?can-xem-lai=1`);
    await expect(page.getByRole('status').filter({ hasText: 'Đang hiện 2 câu máy đánh dấu nên xem lại' })).toBeVisible();
    // Câu 2 chưa có lời, câu 4 lệch xưng hô; câu 3 không lời giữ tiếng gốc nên không cần xem.
    const rows = page.getByRole('list', { name: 'Các câu phụ đề' }).getByRole('listitem');
    await expect(rows).toHaveCount(2);
    await expect(rows.nth(0)).toContainText('0:04');
    await expect(rows.nth(1)).toContainText('0:09');
    expect(api.unexpected).toEqual([]);
  });
});
