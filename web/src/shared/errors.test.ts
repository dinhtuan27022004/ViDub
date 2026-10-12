import { describe, expect, it } from 'vitest';

import { ApiError, CLIENT_ERROR } from '@/api/client';

import { friendlyError, isNotFoundError } from './errors';

const apiError = (status: number, code: string, details: Record<string, unknown> = {}) =>
  new ApiError({ status, code, message: 'Adapter f5tts_vi trả về audio rỗng', details });

describe('friendlyError', () => {
  it('không bao giờ lộ mã lỗi hay câu kỹ thuật của máy chủ', () => {
    const codes = ['TTS_FAILED', 'GPU_OUT_OF_MEMORY', 'JOB_NOT_FOUND', 'INTERNAL_ERROR', 'HTTP_502', 'XYZ'];
    for (const code of codes) {
      const result = friendlyError(apiError(code === 'JOB_NOT_FOUND' ? 404 : 500, code));
      expect(`${result.title} ${result.text}`).not.toContain(code);
      expect(`${result.title} ${result.text}`).not.toContain('f5tts_vi');
    }
  });

  it('câu theo spec cho các mã thường gặp', () => {
    expect(friendlyError(apiError(404, 'JOB_NOT_FOUND')).title).toBe('Không tìm thấy video này');
    expect(friendlyError(apiError(401, 'INVALID_CREDENTIALS')).title).toBe('Email hoặc mật khẩu chưa đúng');
    expect(friendlyError(apiError(422, 'MEDIA_PROBE_FAILED', { reason: 'no_audio_stream' }))).toEqual({
      title: 'Hệ thống không đọc được video này',
      text: 'Video không có tiếng nên chưa lồng tiếng được.',
    });
    expect(friendlyError(apiError(429, 'QUEUE_FULL', { scope: 'system', limit: 5 })).title).toBe(
      'Hệ thống đang bận, chưa nhận thêm video',
    );
    expect(friendlyError(apiError(429, 'QUEUE_FULL', { scope: 'user', limit: 2 })).title).toBe(
      'Bạn đang có 2 video đang xử lý',
    );
  });

  it('quá giới hạn tần suất: thời gian chờ ghi bằng giây hoặc phút', () => {
    const limited = (retryAfter: number) =>
      friendlyError(new ApiError({ status: 429, code: 'RATE_LIMITED', message: '', retryAfter })).text;
    expect(limited(42.2)).toBe('Bạn thử lại sau 43 giây.');
    expect(limited(3326)).toBe('Bạn thử lại sau 56 phút.');
  });

  it('thiếu credit ghi cần bao nhiêu và đang có bao nhiêu', () => {
    const result = friendlyError(apiError(402, 'INSUFFICIENT_CREDITS', { required: 6, balance: 2, shortfall: 4 }));
    expect(result.title).toBe('Bạn chưa đủ credit');
    expect(result.text).toContain('6 credit');
    expect(result.text).toContain('2 credit');
  });

  it('ngôn ngữ chưa hỗ trợ ghi tên ngôn ngữ', () => {
    const result = friendlyError(apiError(0, 'LANGUAGE_NOT_SUPPORTED', { detected_lang: 'ja' }));
    expect(result.title).toBe('Video nói tiếng Nhật, hiện hệ thống mới nhận tiếng Anh và tiếng Trung');
  });

  it('mất mạng, lỗi máy chủ, lỗi lập trình và câu riêng của trang', () => {
    expect(friendlyError(new ApiError({ status: 0, code: CLIENT_ERROR.NETWORK, message: '' })).title).toBe('Mất kết nối');
    expect(friendlyError(apiError(503, 'SOMETHING')).title).toBe('Hệ thống đang gặp trục trặc');
    expect(friendlyError(new Error('boom')).title).toBe('Chưa thực hiện được');
    expect(
      friendlyError(apiError(415, 'UNSUPPORTED_MEDIA_TYPE'), {
        UNSUPPORTED_MEDIA_TYPE: { title: 'Chưa đọc được file này', text: 'Bạn chọn video MP4, MKV, MOV hoặc WEBM nhé.' },
      }).text,
    ).toBe('Bạn chọn video MP4, MKV, MOV hoặc WEBM nhé.');
  });

  it('nhận ra lỗi không tìm thấy', () => {
    expect(isNotFoundError(apiError(404, 'JOB_NOT_FOUND'))).toBe(true);
    expect(isNotFoundError(apiError(409, 'JOB_BUSY'))).toBe(false);
    expect(isNotFoundError('x')).toBe(false);
  });
});
