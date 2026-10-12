import { expect, test, type Request } from '@playwright/test';

import { errorBody, mockApi } from './mockApi';
import {
  CAPABILITIES,
  JOB_INTERVIEW,
  mockAudio,
  silentWav,
  USER_BASE,
  VOICE_BUILTIN_1,
  VOICE_BUILTIN_2,
  VOICE_BUILTIN_3,
  VOICE_OWN,
  voicesPage,
} from './fixtures/voicesCreditsMos';

const ALL_VOICES = [VOICE_BUILTIN_1, VOICE_BUILTIN_2, VOICE_BUILTIN_3, VOICE_OWN];

function baseRoutes(voices: unknown[] = ALL_VOICES) {
  return {
    ...USER_BASE,
    'GET /api/v1/voices': { body: voicesPage(voices) },
    'GET /api/v1/system/capabilities': { body: CAPABILITIES },
    'GET /api/v1/jobs/job_7k2m9qxa': { body: { id: 'job_7k2m9qxa', title: 'Phim mẫu 01' } },
  };
}

test('danh sách giọng: hai nhóm, tìm không dấu, lọc, giọng thiếu lời của đoạn mẫu', async ({ page }) => {
  const api = await mockApi(page, baseRoutes());
  await mockAudio(page);
  await page.goto('/voices');

  await expect(page.getByRole('heading', { level: 1, name: 'Giọng đọc' })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Danh sách giọng/ })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText('4 giọng: 3 giọng có sẵn và 1 giọng của bạn.')).toBeVisible();
  await expect(page.getByRole('heading', { level: 4, name: 'Nữ miền Bắc trầm' })).toBeVisible();
  await expect(page.getByText('Giọng nữ · đoạn mẫu 9 giây')).toBeVisible();
  await expect(page.getByText('Chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu')).toBeVisible();
  // Giọng có sẵn không có Đổi tên, Xoá.
  await expect(page.getByRole('button', { name: /^Đổi tên/ })).toHaveCount(0);

  await page.getByRole('searchbox', { name: 'Tìm theo tên giọng' }).fill('nu tre');
  await expect(page.getByText('Đang hiện 1 trong 4 giọng.')).toBeVisible();
  await expect(page.getByRole('heading', { level: 4 })).toHaveText(['Nữ trẻ']);
  await page.getByRole('button', { name: 'Xoá bộ lọc' }).click();

  await page.getByRole('radiogroup', { name: 'Nhóm giọng' }).getByText('Giọng của bạn').click();
  await expect(page.getByRole('heading', { level: 4 })).toHaveText(['Lão Trương (Phim mẫu 01)']);
  await expect(page.getByText('Lưu từ trang Thông tin nhân vật · ngày 07/10/2026')).toBeVisible();

  // Nghe mẫu giọng: nút đổi thành Tạm dừng.
  await page.getByRole('button', { name: 'Nghe giọng Lão Trương (Phim mẫu 01)' }).click();
  await expect(page.getByRole('button', { name: /giọng Lão Trương \(Phim mẫu 01\)$/ }).first()).toBeVisible();

  expect(api.unexpected).toEqual([]);
});

test('đổi tên giọng của bạn', async ({ page }) => {
  let patchBody: unknown = null;
  const api = await mockApi(page, {
    ...baseRoutes(),
    'PATCH /api/v1/voices/voice_9t4w6p2c': (req: Request) => {
      patchBody = req.postDataJSON();
      return { body: { ...VOICE_OWN, name: 'Lão Trương', gender: 'male' } };
    },
  });
  await page.goto('/voices');
  await page.getByRole('radiogroup', { name: 'Nhóm giọng' }).getByText('Giọng của bạn').click();
  await page.getByRole('button', { name: 'Đổi tên giọng Lão Trương (Phim mẫu 01)' }).click();
  const name = page.getByRole('textbox', { name: 'Tên giọng' });
  await name.fill('   ');
  await page.getByRole('button', { name: 'Lưu', exact: true }).click();
  await expect(page.getByText('Bạn đặt tên cho giọng nhé.')).toBeVisible();
  await name.fill('Lão Trương');
  await page.getByRole('button', { name: 'Lưu', exact: true }).click();
  await expect(page.getByText('Đã lưu thông tin giọng “Lão Trương”')).toBeVisible();
  await expect(page.getByText('Giọng đọc giữ nguyên nên không video nào phải làm lại.')).toBeVisible();
  expect(patchBody).toEqual({ name: 'Lão Trương', gender: 'male' });
  await expect(page.getByRole('heading', { level: 4, name: 'Lão Trương' })).toBeVisible();
  expect(api.unexpected).toEqual([]);
});

test('xoá giọng đang dùng: hỏi lại rồi xoá với force=true', async ({ page }) => {
  const deletes: string[] = [];
  let listed: unknown[] = ALL_VOICES;
  const api = await mockApi(page, {
    ...baseRoutes(),
    'GET /api/v1/voices': () => ({ body: voicesPage(listed) }),
    [`GET /api/v1/jobs/${JOB_INTERVIEW.id}`]: { body: JOB_INTERVIEW },
    'DELETE /api/v1/voices/voice_9t4w6p2c': (req: Request) => {
      const force = new URL(req.url()).searchParams.get('force');
      deletes.push(force ?? '');
      if (force === 'true') {
        listed = [VOICE_BUILTIN_1, VOICE_BUILTIN_2, VOICE_BUILTIN_3];
        return { status: 204 };
      }
      return {
        status: 409,
        body: errorBody('VOICE_IN_USE', 'Giọng đang dùng', {
          speakers: [{ job_id: JOB_INTERVIEW.id, speaker_id: 'spk_1' }],
        }),
      };
    },
  });
  await page.goto('/voices');
  await page.getByRole('radiogroup', { name: 'Nhóm giọng' }).getByText('Giọng của bạn').click();
  await page.getByRole('button', { name: 'Xoá giọng Lão Trương (Phim mẫu 01)' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Xoá giọng “Lão Trương (Phim mẫu 01)”?' });
  await expect(dialog).toContainText('Giọng sẽ biến mất khỏi Giọng đọc');
  await dialog.getByRole('button', { name: 'Xoá giọng' }).click();

  await expect(dialog).toContainText('Giọng này đang được dùng cho một nhân vật trong video “Phỏng vấn tiếng Anh”.');
  await dialog.getByRole('button', { name: 'Vẫn xoá giọng' }).click();

  await expect(page.getByText('Đã xoá giọng “Lão Trương (Phim mẫu 01)”')).toBeVisible();
  await expect(
    page.getByText('Một nhân vật trong video “Phỏng vấn tiếng Anh” đã quay về “Giữ giọng gốc của nhân vật”.', {
      exact: false,
    }),
  ).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Bạn chưa có giọng riêng' })).toBeVisible();
  expect(deletes).toEqual(['false', 'true']);
  // Không lộ mã lỗi kỹ thuật.
  await expect(page.getByText('VOICE_IN_USE')).toHaveCount(0);
  expect(api.unexpected).toEqual([]);
});

test('nghe thử với câu của bạn: gửi task, chờ, phát kết quả', async ({ page }) => {
  let previewBody: Record<string, unknown> | null = null;
  let polls = 0;
  const api = await mockApi(page, {
    ...baseRoutes(),
    'POST /api/v1/tts/preview': (req: Request) => {
      previewBody = req.postDataJSON() as Record<string, unknown>;
      return { status: 202, body: { task_id: 'task_9w3c5h7e', status: 'queued', queue_position: 1 } };
    },
    'GET /api/v1/tasks/task_9w3c5h7e': () => {
      polls += 1;
      const done = polls >= 2;
      return {
        body: {
          task_id: 'task_9w3c5h7e',
          action: 'preview',
          status: done ? 'done' : 'running',
          job_id: null,
          segment_id: null,
          result: done ? { audio_url: '/api/v1/tasks/task_9w3c5h7e/audio', duration: 2.41, adapter: 'indextts2_vi' } : null,
          error: null,
          eta_hint: 'Đang nạp model, khoảng 30 giây',
          created_at: '2026-10-07T11:30:04Z',
          finished_at: done ? '2026-10-07T11:30:41Z' : null,
        },
      };
    },
  });
  const audio = await mockAudio(page);
  await page.goto('/voices');
  await page.getByRole('button', { name: /Nghe thử với câu của bạn\s*: Nam miền Nam/ }).click();
  await expect(page).toHaveURL(/\/voices\?tab=test$/);
  await expect(page.getByRole('button', { name: /Nam miền Nam/ })).toHaveAttribute('aria-pressed', 'true');

  const sentence = page.getByRole('textbox', { name: 'Câu để nghe thử' });
  await expect(sentence).toHaveValue('Sao giờ anh mới tới?');
  await sentence.fill('a'.repeat(201));
  await expect(page.getByText('Câu dài 201 ký tự, tối đa 200. Bạn rút gọn bớt nhé.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Nghe thử', exact: true })).toBeDisabled();
  await page.getByRole('button', { name: 'Dùng lại câu mẫu' }).click();

  await page.getByRole('button', { name: 'Nghe thử', exact: true }).click();
  await expect(page.getByText('“Sao giờ anh mới tới?” · Nam miền Nam')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Bạn vừa nghe' })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText('Nam miền Nam · đọc bằng Giữ giọng nhân vật')).toBeVisible();
  expect(previewBody).toEqual({ text: 'Sao giờ anh mới tới?', voice_id: 'voice_9q2m4c1z', adapter: null });
  await expect.poll(() => audio.some((u) => u.includes('/tasks/task_9w3c5h7e/audio'))).toBe(true);
  // Trang người dùng không hiện mã task hay tên adapter.
  await expect(page.getByText('task_9w3c5h7e')).toHaveCount(0);
  await expect(page.getByText('indextts2_vi')).toHaveCount(0);
  expect(api.unexpected).toEqual([]);
});

test('nghe thử tạm gián đoạn khi máy chủ báo GPU không sẵn sàng; bản nhanh cần lời của đoạn mẫu', async ({ page }) => {
  const api = await mockApi(page, {
    ...baseRoutes(),
    'POST /api/v1/tts/preview': { status: 503, body: errorBody('GPU_UNAVAILABLE', 'Worker GPU mất heartbeat') },
  });
  await page.goto('/voices?tab=test');
  await page.getByRole('button', { name: 'Nghe thử', exact: true }).click();
  await expect(page.getByText('Chưa nghe thử được lúc này')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Thử lại' })).toBeVisible();

  await page.getByRole('button', { name: /Nữ trẻ/ }).click();
  await page.getByRole('button', { name: /Tuỳ chọn nâng cao/ }).click();
  await page.getByRole('combobox', { name: 'Đọc bằng' }).selectOption('giu_giong_nhanh');
  await expect(page.getByText('Giọng “Nữ trẻ” chưa có lời của đoạn mẫu nên chưa đọc được bằng bản nhanh.')).toBeVisible();
  await page.getByRole('button', { name: 'Đọc bằng Giữ giọng nhân vật' }).click();
  await expect(page.getByRole('combobox', { name: 'Đọc bằng' })).toHaveValue('giu_giong');
  expect(api.unexpected).toEqual([]);
});

test('thêm giọng qua 3 bước: báo file quá ngắn, rồi lưu file hợp lệ kèm xác nhận quyền dùng giọng', async ({ page }) => {
  let uploaded: string | null = null;
  const created = {
    id: 'voice_8b5n2t6q',
    is_builtin: false,
    name: 'Giọng nam trầm (Minh)',
    gender: 'male',
    duration: 8,
    ref_text: null,
    source: { type: 'upload' },
    consent_note: 'Tôi xác nhận…',
    created_at: '2026-10-08T07:40:00Z',
  };
  let listed: unknown[] = ALL_VOICES;
  const api = await mockApi(page, {
    ...baseRoutes(),
    'GET /api/v1/voices': () => ({ body: voicesPage(listed) }),
    'POST /api/v1/voices': (req: Request) => {
      uploaded = req.postDataBuffer()?.toString('latin1') ?? '';
      listed = [...ALL_VOICES, created];
      return { status: 201, body: created, headers: { Location: '/api/v1/voices/voice_8b5n2t6q' } };
    },
  });
  await mockAudio(page);
  await page.goto('/voices');
  await page.getByRole('button', { name: 'Thêm giọng của bạn' }).first().click();
  await expect(page.getByRole('heading', { name: 'Thêm giọng của bạn', level: 2 })).toBeVisible();
  await expect(page.getByText('Để lưu giọng, bạn cần chọn đoạn ghi âm, đặt tên giọng và đánh dấu ô xác nhận quyền dùng giọng.')).toBeVisible();

  const input = page.getByTestId('voice-file-input');
  await input.setInputFiles({ name: 'ghi_am_ngan.wav', mimeType: 'audio/wav', buffer: silentWav(2) });
  await expect(page.getByText('Đoạn ghi âm quá ngắn')).toBeVisible();
  await expect(page.getByText('File ghi_am_ngan.wav chỉ dài 2 giây, chưa đủ để giữ chất giọng.', { exact: false })).toBeVisible();

  await input.setInputFiles({ name: 'giong_minh.wav', mimeType: 'audio/wav', buffer: silentWav(8) });
  await expect(page.getByText('Độ dài vừa đẹp.')).toBeVisible();
  await page.getByRole('textbox', { name: 'Tên giọng' }).fill('Giọng nam trầm (Minh)');
  await page.getByRole('radiogroup', { name: 'Loại giọng' }).getByText('Giọng nam').click();
  await expect(page.getByRole('button', { name: 'Lưu giọng' })).toBeDisabled();
  await page.getByRole('checkbox').check();
  await page.getByRole('textbox', { name: 'Ghi chú (không bắt buộc)' }).fill('Anh Minh đồng ý, có văn bản ký ngày 30/09/2026.');
  await expect(page.getByText('Sẵn sàng. Bấm “Lưu giọng” để thêm vào mục Giọng của bạn.')).toBeVisible();
  await page.getByRole('button', { name: 'Lưu giọng' }).click();

  await expect(page.getByText('Đã thêm giọng “Giọng nam trầm (Minh)”')).toBeVisible();
  expect(uploaded).toContain('name="name"');
  expect(uploaded).toContain('name="gender"');
  expect(uploaded).toContain('male');
  expect(uploaded).toContain('name="consent_note"');
  expect(uploaded).toContain('name="file"; filename="giong_minh.wav"');

  await page.getByRole('button', { name: 'Xem trong danh sách' }).click();
  const card = page.getByRole('article', { name: 'Giọng nam trầm (Minh)' });
  await expect(card).toBeVisible();
  await expect(card.getByText('Mới', { exact: true })).toBeVisible();
  expect(api.unexpected).toEqual([]);
});
