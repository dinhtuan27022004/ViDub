import { expect, test } from '@playwright/test';

import {
  API,
  JOB_ID,
  baseRoutes,
  makeJob,
  outputsList,
  reviewSegments,
  sampleVideo,
  segmentList,
  serveMedia,
  type SegmentFixture,
} from './fixtures/editorResult';
import { CAPABILITIES } from './fixtures/jobs';
import { mockApi } from './mockApi';

const RESULT = `/jobs/${JOB_ID}/result`;

/** Báo giá tạo lại video đã trả bằng cùng giọng: miễn phí (rerun_edited: free, docs/adr/1010). */
const FREE_RERENDER = {
  kind: 'rerender',
  duration: 12,
  minutes: 1,
  credits_per_minute: 1,
  credits: 0,
  free: true,
  balance: 12,
  enough: true,
  shortfall: 0,
  balance_after: 12,
  suggested_pack_id: null,
};

function doneSegments(staleFirst = false): SegmentFixture[] {
  return reviewSegments().map((s, i) => ({
    ...s,
    vi: s.vi ?? 'Đường kẹt xe quá, xin lỗi nhé.',
    tts: {
      status: 'done',
      stale: staleFirst && i === 0,
      audio_url: `${API}/segments/${s.id}/audio?kind=tts`,
      duration: 2,
      target_duration: 2,
      duration_mode: 2,
      speed: 1,
    },
  }));
}

test.describe('Xem và tải về', () => {
  test('video lồng tiếng có phụ đề song ngữ, đổi tiếng giữ chỗ đang xem, tải MP4 bản mới nhất', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('completed')),
      [`GET ${API}/outputs`]: { body: outputsList(true) },
      [`GET ${API}/segments`]: { body: segmentList(doneSegments()) },
    });
    const video = sampleVideo();
    const media = await serveMedia(page, video);
    await page.goto(RESULT);

    await expect(page).toHaveTitle('Xem và tải về · Lồng Tiếng Việt');
    // Trang video là nơi về của video (docs/adr/1010): không còn thanh hành trình, đầu trang báo đã lồng tiếng xong và
    // có nút Cài đặt gom các chức năng chỉnh sửa.
    await expect(page.getByText('Đã lồng tiếng xong', { exact: true })).toBeVisible();
    await expect(page.getByRole('list', { name: 'Các bước của video' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Cài đặt' })).toBeVisible();
    await expect(page.getByRole('heading', { level: 2, name: 'Xem video lồng tiếng' })).toBeVisible();
    // Video chưa có câu nào sửa sau lúc tạo; máy đánh dấu 2 câu nên xem lại (câu 3 dài, câu 4 lệch xưng hô).
    const review = page.getByRole('status').filter({ hasText: 'Máy đánh dấu 2 câu nên xem lại' });
    await expect(review).toBeVisible();
    await expect(review.getByRole('link', { name: 'Xem các câu này' })).toHaveAttribute(
      'href',
      `/jobs/${JOB_ID}/editor?can-xem-lai=1`,
    );

    const download = page.getByRole('link', { name: 'Tải video MP4' });
    await expect(download).toHaveAttribute('href', `${API}/outputs/video?run_no=1`);
    await expect(download).toHaveAttribute('download', 'phim_mau_01_vi.mp4');
    await expect(page.getByText('phim_mau_01_vi.mp4 · 48 MB')).toBeVisible();
    await expect(page.getByText('Video chưa có câu bạn vừa sửa')).toHaveCount(0);
    // Không có chip chọn bản hay thẻ chất lượng.
    await expect(page.getByText('Chất lượng', { exact: true })).toHaveCount(0);

    // Tua tới câu đầu: khung hiện câu gốc và lời Việt.
    const seek = page.getByRole('slider', { name: 'Vị trí trong video' });
    await seek.fill('2');
    await expect(page.getByText('你怎么现在才来？')).toBeVisible();
    await expect(page.getByText('Sao giờ anh mới tới?')).toBeVisible();
    await expect(seek).toHaveAttribute('aria-valuetext', '0:02 trên 0:12');

    if (video) {
      await page.getByRole('button', { name: 'Tua tới 5 giây' }).click();
      await expect(seek).toHaveAttribute('aria-valuetext', '0:07 trên 0:12');
      await page.getByRole('button', { name: 'Lùi 5 giây' }).click();
      await expect(seek).toHaveAttribute('aria-valuetext', '0:02 trên 0:12');
    }

    const frame = page.getByRole('region', { name: 'Xem video lồng tiếng' });
    await expect(frame.getByText('Tiếng Việt', { exact: true }).first()).toBeVisible();
    await page.getByRole('group', { name: 'Âm thanh' }).getByRole('button', { name: 'Tiếng gốc' }).click();
    await expect(page.getByText('Đã chuyển sang tiếng gốc. Video vẫn ở 0:02, đúng chỗ bạn đang xem.')).toBeVisible();
    await expect(page.locator('video')).toHaveAttribute('src', `${API}/outputs/source`);
    await expect.poll(() => media.includes(`${API}/outputs/source`)).toBe(true);

    // Tắt phụ đề.
    await page.getByRole('button', { name: 'Phụ đề' }).click();
    await expect(page.getByText('你怎么现在才来？')).toHaveCount(0);

    await expect(page.getByText(/seg_\d|spk_\d|indextts|job_7k2m9qxa/)).toHaveCount(0);
    expect(api.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('có bản xem trước 480p: trình phát dùng preview và source_preview, nút tải về vẫn là MP4 đầy đủ', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('completed')),
      [`GET ${API}/outputs`]: { body: outputsList(true, false, true) },
      [`GET ${API}/segments`]: { body: segmentList(doneSegments()) },
    });
    const video = sampleVideo();
    const media = await serveMedia(page, video);
    await page.goto(RESULT);

    const player = page.locator('video');
    await expect(player).toHaveAttribute('src', `${API}/outputs/preview?run_no=1`);
    const download = page.getByRole('link', { name: 'Tải video MP4' });
    await expect(download).toHaveAttribute('href', `${API}/outputs/video?run_no=1`);
    await expect(download).toHaveAttribute('download', 'phim_mau_01_vi.mp4');
    await expect(page.getByText('phim_mau_01_vi.mp4 · 48 MB')).toBeVisible();

    // Phụ đề vẫn theo thời điểm của video; đổi tiếng giữ chỗ đang xem và chuyển sang bản xem trước của video gốc.
    const seek = page.getByRole('slider', { name: 'Vị trí trong video' });
    await seek.fill('2');
    await expect(page.getByText('你怎么现在才来？')).toBeVisible();
    await expect(page.getByText('Sao giờ anh mới tới?')).toBeVisible();
    await page.getByRole('group', { name: 'Âm thanh' }).getByRole('button', { name: 'Tiếng gốc' }).click();
    await expect(page.getByText('Đã chuyển sang tiếng gốc. Video vẫn ở 0:02, đúng chỗ bạn đang xem.')).toBeVisible();
    await expect(player).toHaveAttribute('src', `${API}/outputs/source_preview`);
    await page.getByRole('group', { name: 'Âm thanh' }).getByRole('button', { name: 'Tiếng Việt' }).click();
    await expect(player).toHaveAttribute('src', `${API}/outputs/preview?run_no=1`);
    if (video) {
      await expect.poll(() => media.includes(`${API}/outputs/source_preview`)).toBe(true);
      await expect.poll(() => media.includes(`${API}/outputs/preview`)).toBe(true);
      await expect(seek).toHaveAttribute('aria-valuetext', '0:02 trên 0:12');
    }
    // Trình phát không tải file đầy đủ.
    expect(media.filter((p) => p.endsWith('/outputs/video') || p.endsWith('/outputs/source'))).toEqual([]);
    expect(api.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('sửa câu sau khi có video: banner nhắc tạo lại; Tạo lại video gửi rerun từ tts chỉ câu đã sửa, miễn phí', async ({
    page,
  }) => {
    let rerunBody: unknown = null;
    let job = makeJob('completed', { outputs_stale: true });
    const api = await mockApi(page, {
      ...baseRoutes(() => job),
      [`GET ${API}/outputs`]: { body: outputsList(true, true) },
      [`GET ${API}/segments`]: { body: segmentList(doneSegments(true)) },
      'GET /api/v1/credits/estimate': { body: FREE_RERENDER },
      [`POST ${API}/rerun`]: (request) => {
        rerunBody = request.postDataJSON();
        job = makeJob('queued', {
          run_no: 2,
          billing: { kind: 'rerender', status: 'free', credits: 0, run_no: 2, hold_id: null },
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
    await serveMedia(page, null);
    await page.goto(RESULT);
    const banner = page.getByRole('status').filter({ hasText: 'Video chưa có câu bạn vừa sửa' });
    await expect(banner).toBeVisible();
    await expect(banner).toContainText('Bạn đã sửa câu lúc 0:01 sau khi video được tạo.');
    await expect(banner).toContainText('Tạo lại video miễn phí, chỉ câu đã sửa được đọc lại.');
    await expect(page.getByText('Chưa có câu vừa sửa', { exact: true })).toBeVisible();
    await expect(banner.getByRole('link', { name: 'Xem câu đã sửa' })).toHaveAttribute('href', `/jobs/${JOB_ID}/editor`);
    // Có câu sửa thì banner nhắc tạo lại thay cho thông báo câu nên xem lại.
    await expect(page.getByText(/Máy đánh dấu \d+ câu nên xem lại/)).toHaveCount(0);

    await banner.getByRole('button', { name: 'Tạo lại video' }).click();
    await expect.poll(() => rerunBody).toEqual({
      from_stage: 'tts',
      only_stale: true,
      keep_manual_edits: true,
      expected_credits: 0,
    });
    // Đang tạo lại: banner nhắc biến mất, bản hiện tại vẫn xem và tải được.
    const rebuilding = page.getByRole('status').filter({ hasText: 'Đang tạo lại video với các thay đổi' });
    await expect(rebuilding).toBeVisible();
    await expect(rebuilding).toContainText('Bản hiện tại vẫn xem và tải được tới khi bản mới xong.');
    await expect(rebuilding.getByRole('link', { name: 'Xem tiến độ' })).toHaveAttribute('href', `/jobs/${JOB_ID}`);
    await expect(banner).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Tải video MP4' })).toBeVisible();
    expect(api.unexpected).toEqual([]);
  });

  test('Cài đặt mở ngăn kéo Cài đặt video: công cụ chỉnh sửa, câu nên xem lại, Làm lại có báo giá rồi chạy lại', async ({
    page,
  }) => {
    const segments = doneSegments();
    // Đủ bốn lý do: câu 1 có thể nghe nhầm, câu 2 chưa có lời Việt, câu 3 dài, câu 4 lệch xưng hô.
    segments[0] = { ...segments[0]!, flags: { ...segments[0]!.flags, low_confidence: true } };
    segments[1] = { ...segments[1]!, vi: null };
    const estimates: (string | null)[] = [];
    let rerunBody: unknown = null;
    let job = makeJob('completed');
    const api = await mockApi(page, {
      ...baseRoutes(() => job),
      [`GET ${API}/outputs`]: { body: outputsList(true) },
      [`GET ${API}/segments`]: { body: segmentList(segments) },
      'GET /api/v1/credits/estimate': (request) => {
        const from = new URL(request.url()).searchParams.get('from_stage');
        estimates.push(from);
        return { body: from === 'translate' ? { ...FREE_RERENDER, kind: 'dub', credits: 6, free: false, balance_after: 6 } : FREE_RERENDER };
      },
      [`POST ${API}/rerun`]: (request) => {
        rerunBody = request.postDataJSON();
        job = makeJob('queued', { billing: { kind: 'rerender', status: 'free', credits: 0, run_no: 2, hold_id: null } });
        return {
          status: 202,
          body: {
            id: JOB_ID,
            status: 'queued',
            from_stage: 'diarize',
            reset_stages: ['diarize', 'translate', 'tts', 'mix'],
            stale_segments: 4,
            queue_position: 1,
            run_no: 2,
            tts_adapter: 'indextts2_vi',
            billing: { kind: 'rerender', status: 'free', credits: 0, run_no: 2, hold_id: null },
          },
        };
      },
      'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    });
    await serveMedia(page, null);
    await page.goto(RESULT);

    await page.getByRole('button', { name: 'Cài đặt' }).click();
    const drawer = page.getByRole('dialog', { name: 'Cài đặt video' });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText('Video đang được xử lý', { exact: false })).toHaveCount(0);

    const tools = drawer.getByRole('region', { name: 'Chỉnh sửa' });
    await expect(tools.getByRole('link')).toHaveCount(3);
    await expect(tools.getByRole('link', { name: /^Nhân vật và giọng/ })).toHaveAttribute('href', `/jobs/${JOB_ID}/speakers`);
    await expect(tools.getByRole('link', { name: /^Sửa phụ đề/ })).toHaveAttribute('href', `/jobs/${JOB_ID}/editor`);
    await expect(tools.getByRole('link', { name: /^Cách xưng hô/ })).toHaveAttribute(
      'href',
      `/jobs/${JOB_ID}/editor?xung-ho=1`,
    );

    const review = drawer.getByRole('region', { name: 'Câu nên xem lại' });
    await expect(review.getByText('Máy đánh dấu 4 câu nên xem lại:')).toBeVisible();
    await expect(review.getByRole('listitem')).toHaveText([
      '1 câu chưa có lời Việt, đang phát tiếng gốc',
      '1 câu xưng hô có thể chưa khớp',
      '1 câu có thể nghe nhầm lời gốc',
      '1 câu dài so với lúc nhân vật nói',
    ]);
    await expect(review.getByRole('link', { name: 'Xem các câu này' })).toHaveAttribute(
      'href',
      `/jobs/${JOB_ID}/editor?can-xem-lai=1`,
    );

    // Chưa sửa gì sau lần tạo video: chưa tạo lại được.
    await expect(drawer.getByRole('button', { name: 'Tạo lại video với các thay đổi' })).toBeDisabled();
    await expect(drawer.getByText('Chưa có thay đổi nào.', { exact: false })).toBeVisible();

    // Làm lại: bấm mới hỏi lại kèm báo giá; Thôi thì đóng hộp hỏi, không gửi gì.
    const redo = drawer.getByRole('region', { name: 'Làm lại' });
    const retranslate = redo.getByRole('button', { name: /^Dịch lại cả video/ });
    await expect(retranslate).toHaveAttribute('aria-expanded', 'false');
    await retranslate.click();
    await expect(retranslate).toHaveAttribute('aria-expanded', 'true');
    await expect(redo.getByText('Lần này tốn 6 credit.')).toBeVisible();
    await redo.getByRole('button', { name: 'Thôi' }).click();
    await expect(redo.getByRole('button', { name: 'Dịch lại và lồng lại' })).toHaveCount(0);
    expect(estimates).toEqual(['translate']);

    const rediarize = redo.getByRole('button', { name: /^Nhận lại nhân vật/ });
    await rediarize.click();
    await expect(redo.getByText('Miễn phí, không trừ credit.')).toBeVisible();
    expect(api.unexpected).toEqual([]);
    await redo.getByRole('button', { name: 'Nhận lại và lồng lại' }).click();
    // Chạy lại từ khâu nhận ra nhân vật, giữ câu đã sửa tay, rồi mở trang tiến độ.
    await expect(page).toHaveURL(`/jobs/${JOB_ID}`);
    expect(rerunBody).toEqual({ from_stage: 'diarize', keep_manual_edits: true, expected_credits: 0 });
    await expect(page.getByRole('heading', { level: 2, name: 'Đang chờ xử lý' })).toBeVisible();
  });

  test('Xem các câu này mở Sửa phụ đề chỉ với câu máy đánh dấu; Hiện tất cả câu bỏ lọc', async ({ page }) => {
    const api = await mockApi(page, {
      ...baseRoutes(makeJob('completed')),
      [`GET ${API}/outputs`]: { body: outputsList(true) },
      [`GET ${API}/segments`]: { body: segmentList(doneSegments()) },
    });
    await serveMedia(page, null);
    await page.goto(RESULT);
    await page.getByRole('button', { name: 'Cài đặt' }).click();
    const drawer = page.getByRole('dialog', { name: 'Cài đặt video' });
    await drawer.getByRole('link', { name: 'Xem các câu này' }).click();

    await expect(page).toHaveURL(`/jobs/${JOB_ID}/editor?can-xem-lai=1`);
    await expect(drawer).toHaveCount(0);
    const notice = page.getByRole('status').filter({ hasText: 'Đang hiện 2 câu máy đánh dấu nên xem lại' });
    await expect(notice).toBeVisible();
    const list = page.getByRole('list', { name: 'Các câu phụ đề' });
    // Chỉ câu 3 (dài) và câu 4 (lệch xưng hô).
    await expect(list.getByRole('listitem')).toHaveCount(2);
    await expect(list.getByRole('listitem').nth(0)).toContainText('0:07');
    await expect(list.getByRole('listitem').nth(1)).toContainText('0:09');

    await notice.getByRole('button', { name: 'Hiện tất cả câu' }).click();
    await expect(page).toHaveURL(`/jobs/${JOB_ID}/editor`);
    await expect(notice).toHaveCount(0);
    await expect(list.getByRole('listitem')).toHaveCount(4);
    expect(api.unexpected).toEqual([]);
  });

  test('chưa lồng tiếng xong: báo bằng lời và mở đúng trang, chưa có nút Cài đặt', async ({ page }) => {
    let job = makeJob('running', { current_stage: 'tts' });
    await mockApi(page, {
      ...baseRoutes(() => job),
      [`GET ${API}/outputs`]: { body: outputsList(false) },
      [`GET ${API}/segments`]: { body: segmentList(reviewSegments()) },
    });
    await page.goto(RESULT);
    await expect(page.getByRole('heading', { name: 'Video đang được chuẩn bị' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Xem tiến độ' })).toHaveAttribute('href', `/jobs/${JOB_ID}`);
    await expect(page.getByRole('button', { name: 'Cài đặt' })).toHaveCount(0);

    // Dừng chờ sửa trước khi lồng giọng (nhân vật chưa có giọng): mở Duyệt phụ đề.
    job = makeJob('awaiting_review', { pause_reason: 'speakers_without_voice' });
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Video đang được chuẩn bị' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Mở Duyệt phụ đề' })).toHaveAttribute('href', `/jobs/${JOB_ID}/editor`);
  });
});
