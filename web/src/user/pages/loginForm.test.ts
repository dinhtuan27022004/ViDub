import { describe, expect, it } from 'vitest';

import { ApiError } from '@/api/client';

import {
  emailError,
  formatWait,
  isValidEmail,
  lockSeconds,
  newPasswordError,
  passwordStrength,
  secondsLeft,
  signupPath,
  weakPasswordMessage,
} from './loginForm';

describe('kiểm tra email', () => {
  it('nhận email đúng dạng, bỏ khoảng trắng hai đầu', () => {
    expect(isValidEmail(' minhanh@example.com ')).toBe(true);
    expect(isValidEmail('minhanh@example')).toBe(false);
    expect(isValidEmail('minh anh@example.com')).toBe(false);
  });

  it('báo ô trống bằng câu của form, sai dạng bằng câu chung', () => {
    expect(emailError('  ', 'Bạn nhập email để đăng nhập nhé.')).toBe('Bạn nhập email để đăng nhập nhé.');
    expect(emailError('abc', 'x')).toBe('Email này chưa đúng dạng, ví dụ: ten@example.com.');
    expect(emailError('a@b.vn', 'x')).toBe('');
  });
});

describe('mật khẩu mới', () => {
  it('cần 8 đến 128 ký tự', () => {
    expect(newPasswordError('1234567')).toBe('Mật khẩu cần ít nhất 8 ký tự.');
    expect(newPasswordError('12345678')).toBe('');
    expect(newPasswordError('x'.repeat(129))).toBe('Mật khẩu dài tối đa 128 ký tự.');
  });

  it('422 WEAK_PASSWORD với mật khẩu đủ dài nghĩa là trùng email', () => {
    expect(weakPasswordMessage('123456')).toBe('Mật khẩu cần ít nhất 8 ký tự.');
    expect(weakPasswordMessage('minhanh@example.com')).toBe('Mật khẩu cần khác email của bạn.');
  });

  it('độ mạnh 3 vạch theo prototype, chữ có dấu không tính là ký hiệu', () => {
    expect(passwordStrength('')).toEqual({ level: 0, label: '', hint: 'Ít nhất 8 ký tự.' });
    expect(passwordStrength('abc')).toEqual({ level: 1, label: 'Còn ngắn', hint: 'Thêm 5 ký tự nữa.' });
    expect(passwordStrength('phimhay2026').label).toBe('Dùng được');
    expect(passwordStrength('phimhay2026').hint).toBe('Thêm một ký hiệu như ! hoặc # để mạnh hơn.');
    expect(passwordStrength('lồngtiếng').hint).toBe('Thêm số hoặc ký hiệu để mạnh hơn.');
    expect(passwordStrength('phimhay!').hint).toBe('Thêm một chữ số để mạnh hơn.');
    expect(passwordStrength('phimhay2026!').level).toBe(3);
    expect(passwordStrength('mộtcâurấtdàiđây').level).toBe(3);
  });
});

describe('tạm dừng đăng nhập (429)', () => {
  it('lấy retry_after của lỗi, mặc định 60 giây', () => {
    const limited = new ApiError({ status: 429, code: 'RATE_LIMITED', message: '', retryAfter: 42.2 });
    expect(lockSeconds(limited)).toBe(43);
    expect(lockSeconds(new ApiError({ status: 429, code: 'RATE_LIMITED', message: '' }))).toBe(60);
    expect(lockSeconds(new Error('x'))).toBe(60);
  });

  it('ghi thời gian chờ bằng lời', () => {
    expect(formatWait(60)).toBe('1 phút');
    expect(formatWait(45)).toBe('45 giây');
    expect(formatWait(90)).toBe('1 phút 30 giây');
  });

  it('đếm ngược làm tròn lên, không âm', () => {
    expect(secondsLeft(10_000, 0)).toBe(10);
    expect(secondsLeft(10_000, 9_001)).toBe(1);
    expect(secondsLeft(10_000, 12_000)).toBe(0);
  });
});

it('Dùng thử mở tab Tạo tài khoản', () => {
  expect(signupPath('/login')).toBe('/login?tab=signup');
});
