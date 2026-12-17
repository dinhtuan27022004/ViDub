import { describe, expect, it } from 'vitest';

import { ApiError } from '@/api/client';

import {
  codeMessage,
  hasIssues,
  loginNote,
  readLoginFailure,
  sanitizeCode,
  secondsLeft,
  validateAdminLogin,
} from './adminLoginForm';

const err = (status: number, code: string, details: Record<string, unknown> = {}, retryAfter: number | null = null) =>
  new ApiError({ status, code, message: 'x', details, retryAfter });

describe('sanitizeCode', () => {
  it('chỉ giữ chữ số, tối đa 6', () => {
    expect(sanitizeCode('204 816')).toBe('204816');
    expect(sanitizeCode('12a34b5678')).toBe('123456');
    expect(sanitizeCode('')).toBe('');
  });
});

describe('validateAdminLogin', () => {
  it('báo ô trống, email sai dạng, mã thiếu số', () => {
    expect(validateAdminLogin({ email: '', password: '', code: '' })).toEqual({
      email: 'empty',
      password: 'empty',
      code: 'empty',
    });
    const issues = validateAdminLogin({ email: 'quantri@', password: 'x', code: '123' });
    expect(issues).toEqual({ email: 'format', password: '', code: 'short' });
    expect(codeMessage(issues.code, '123')).toBe('Mã còn thiếu 3 số, bạn nhập đủ 6 số nhé.');
  });

  it('đủ thông tin thì không có lỗi', () => {
    const issues = validateAdminLogin({ email: ' quantri@example.com ', password: 'a', code: '204816' });
    expect(hasIssues(issues)).toBe(false);
  });
});

describe('readLoginFailure', () => {
  it('sai mật khẩu và sai mã tính là một lần thử', () => {
    expect(readLoginFailure(err(401, 'INVALID_CREDENTIALS'))).toEqual({
      kind: 'field',
      issues: { email: '', password: 'wrong', code: '' },
      countsAsFailure: true,
    });
    expect(readLoginFailure(err(401, 'TOTP_INVALID'))).toMatchObject({
      kind: 'field',
      issues: { code: 'wrong' },
      countsAsFailure: true,
    });
  });

  it('tài khoản người dùng bị từ chối ở ô email', () => {
    expect(readLoginFailure(err(403, 'FORBIDDEN', { reason: 'not_admin' }))).toMatchObject({
      kind: 'field',
      issues: { email: 'not_admin' },
      countsAsFailure: false,
    });
  });

  it('429 tạm dừng theo Retry-After, details hoặc mặc định 60 giây', () => {
    expect(readLoginFailure(err(429, 'RATE_LIMITED', {}, 42))).toEqual({ kind: 'locked', seconds: 42 });
    expect(readLoginFailure(err(429, 'RATE_LIMITED', { retry_after: 30 }))).toEqual({ kind: 'locked', seconds: 30 });
    expect(readLoginFailure(err(429, 'RATE_LIMITED'))).toEqual({ kind: 'locked', seconds: 60 });
  });

  it('VALIDATION_ERROR gắn vào đúng ô', () => {
    const failure = readLoginFailure(err(400, 'VALIDATION_ERROR', { fields: [{ field: 'otp_code', issue: 'pattern' }] }));
    expect(failure).toMatchObject({ kind: 'field', issues: { code: 'short', email: '', password: '' } });
  });

  it('lỗi khác thành câu chung, không lộ mã lỗi', () => {
    const failure = readLoginFailure(err(500, 'INTERNAL_ERROR'));
    expect(failure.kind).toBe('notice');
    expect(JSON.stringify(failure)).not.toContain('INTERNAL_ERROR');
    expect(readLoginFailure(err(403, 'ACCOUNT_LOCKED'))).toMatchObject({
      kind: 'notice',
      notice: { title: 'Tài khoản quản trị này đang bị khoá' },
    });
    expect(readLoginFailure(new Error('x')).kind).toBe('notice');
  });
});

describe('loginNote', () => {
  it('đếm số lần thử còn lại', () => {
    expect(loginNote({ locked: false, checking: false, fails: 1 })).toEqual({
      text: 'Còn 2 lần thử. Sau 3 lần chưa đúng liên tiếp, đăng nhập tạm dừng 1 phút.',
      warn: true,
    });
    expect(loginNote({ locked: false, checking: false, fails: 0 }).warn).toBe(false);
    expect(loginNote({ locked: true, checking: false, fails: 2 }).text).toContain('Trong lúc chờ');
  });
});

describe('secondsLeft', () => {
  it('làm tròn lên và không âm', () => {
    expect(secondsLeft(10_500, 10_000)).toBe(1);
    expect(secondsLeft(9_000, 10_000)).toBe(0);
  });
});
