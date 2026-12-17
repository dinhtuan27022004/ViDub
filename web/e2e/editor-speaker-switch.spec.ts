import { expect, test, type Request } from '@playwright/test';

import {
  API,
  JOB_ID,
  SPEAKERS,
  baseRoutes,
  makeJob,
  outputsList,
  reviewSegments,
  segmentList,
  serveMedia,
} from './fixtures/editorResult';
import { settle } from './fixtures/ui';
import { mockApi } from './mockApi';

const EDITOR = `/jobs/${JOB_ID}/editor`;

function json(request: Request): Record<string, unknown> {
  return (request.postDataJSON() ?? {}) as Record<string, unknown>;
}

test.describe('Duyệt phụ đề: đổi người nói của câu (ADR 1005)', () => {
  test('chọn lại nhân vật có sẵn và tách câu thành nhân vật mới', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const segments = reviewSegments();
    let speakers = SPEAKERS.items.map((s) => ({ ...s }));
    const calls: { url: string; body: Record<string, unknown> }[] = [];
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('awaiting_review')),
      [`GET ${API}/speakers`]: () => ({ body: { items: speakers } }),
      [`GET ${API}/segments`]: () => ({ body: segmentList(segments) }),
      [`GET ${API}/outputs`]: { body: outputsList(false) },
      [`POST ${API}/speakers/spk_0/assign`]: (request) => {
        const body = json(request);
        calls.push({ url: 'assign', body });
        segments[3] = { ...segments[3]!, speaker: 'spk_0', addressee: null, version: segments[3]!.version + 1 };
        speakers = speakers.map((s) => ({ ...s, segment_count: s.id === 'spk_0' ? 3 : 1 }));
        return { body: { speaker: speakers[0], removed_ids: [], affected_segments: 1 } };
      },
      [`POST ${API}/speakers/split`]: (request) => {
        const body = json(request);
        calls.push({ url: 'split', body });
        const created = {
          id: 'spk_2',
          label: 'SPK_2',
          name: 'Nhân vật 3',
          relation: null,
          segment_count: 1,
          total_speech: 2.5,
          voice_mode: 'clone',
          voice_id: null,
          ref: null,
        };
        segments[1] = { ...segments[1]!, speaker: 'spk_2', version: segments[1]!.version + 1 };
        speakers = [...speakers.filter((s) => s.id !== 'spk_1'), created];
        return { status: 201, body: { speaker: created, removed_ids: ['spk_1'], affected_segments: 1 } };
      },
    });
    await serveMedia(page, null);
    await page.goto(EDITOR);

    const list = page.getByRole('list', { name: 'Các câu phụ đề' });
    // Câu 4 của Nhân vật 2: chuyển sang Lão Trương.
    await list.getByRole('button', { name: /0:09\s*Nhân vật 2/ }).click();
    // Mở câu thì trang cuộn câu vào giữa: đợi cuộn xong mới mở menu, nếu không menu đóng giữa chừng.
    await settle(page);
    await page.getByRole('button', { name: 'Nhân vật 2. Đổi người nói của câu này' }).click();
    await expect(page.getByText('Câu này do ai nói?')).toBeVisible();
    await settle(page);
    await page.getByRole('menuitem', { name: 'Lão Trương' }).click();
    await expect.poll(() => calls.length).toBe(1);
    expect(calls[0]).toEqual({ url: 'assign', body: { segment_ids: ['seg_00004'] } });
    await expect(page.getByText(/Đã chuyển câu này sang Lão Trương\./)).toBeVisible();
    await expect(page.getByText(/cần dịch lại cho đúng cách xưng hô/)).toBeVisible();
    // Câu đang mở là khung sửa ngay trong bảng (không phải nút), tên người nói đã đổi.
    await expect(list.getByRole('listitem').filter({ hasText: '0:09–0:11' }).filter({ hasText: 'Lão Trương' })).toBeVisible();

    // Câu 2 (chưa có lời Việt): tách thành nhân vật mới; Nhân vật 2 hết câu nên bị bỏ.
    await list.getByRole('button', { name: /0:04\s*Nhân vật 2/ }).click();
    await settle(page);
    await page.getByRole('button', { name: 'Nhân vật 2. Đổi người nói của câu này' }).click();
    await expect(page.getByText('Câu này do ai nói?')).toBeVisible();
    await settle(page);
    await page.getByRole('menuitem', { name: 'Tách thành nhân vật mới' }).click();
    await expect.poll(() => calls.length).toBe(2);
    expect(calls[1]).toEqual({ url: 'split', body: { segment_ids: ['seg_00002'] } });
    const message = page.getByText(/Đã tách câu này thành Nhân vật 3\./);
    await expect(message).toBeVisible();
    await expect(message).toContainText('chưa có đoạn giọng mẫu');
    await expect(message).toContainText('Nhân vật 2 không còn câu nào');
    await expect(list.getByRole('listitem').filter({ hasText: '0:04–0:06' }).filter({ hasText: 'Nhân vật 3' })).toBeVisible();

    await expect(page.getByText(/seg_\d|spk_\d|job_7k2m9qxa/)).toHaveCount(0);
    expect(api.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });
});
