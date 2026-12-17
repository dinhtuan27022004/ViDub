import { describe, expect, it } from 'vitest';

import {
  aboutMinutes,
  foldText,
  formatCreditDelta,
  formatCredits,
  formatDate,
  formatDateTime,
  formatDayAtTime,
  formatDayTime,
  formatDuration,
  formatFileSize,
  formatMoney,
  formatNumber,
  formatPercent,
  formatRelativeTime,
  formatRemaining,
  formatShortDate,
  formatTime,
  initials,
  toZonedIsoDate,
} from './format';

describe('số và tiền', () => {
  it('nhóm nghìn bằng dấu chấm, thập phân bằng dấu phẩy', () => {
    expect(formatNumber(0)).toBe('0');
    expect(formatNumber(3120)).toBe('3.120');
    expect(formatNumber(8640000)).toBe('8.640.000');
    expect(formatNumber(48.6, 1)).toBe('48,6');
    expect(formatNumber(-6)).toBe('−6');
    expect(formatNumber(Number.NaN)).toBe('—');
  });

  it('tiền ghi dạng 99.000đ', () => {
    expect(formatMoney(99000)).toBe('99.000đ');
    expect(formatMoney(279000)).toBe('279.000đ');
    expect(formatMoney(8640000)).toBe('8.640.000đ');
  });

  it('credit kèm đơn vị, "Miễn phí" khi bằng 0 nếu được yêu cầu', () => {
    expect(formatCredits(6)).toBe('6 credit');
    expect(formatCredits(1250)).toBe('1.250 credit');
    expect(formatCredits(0)).toBe('0 credit');
    expect(formatCredits(0, { freeWhenZero: true })).toBe('Miễn phí');
  });

  it('biến động credit có dấu như lịch sử credit', () => {
    expect(formatCreditDelta(10)).toBe('+10');
    expect(formatCreditDelta(-6)).toBe('−6');
    expect(formatCreditDelta(0)).toBe('0');
    expect(formatCreditDelta(1000)).toBe('+1.000');
  });

  it('phần trăm từ tỉ lệ, kẹp trong 0–100', () => {
    expect(formatPercent(0.62)).toBe('62%');
    expect(formatPercent(1.4)).toBe('100%');
    expect(formatPercent(-1)).toBe('0%');
  });

  it('dung lượng file', () => {
    expect(formatFileSize(512)).toBe('512 B');
    expect(formatFileSize(48_211_967)).toBe('46 MB');
    expect(formatFileSize(1536)).toBe('1,5 KB');
    expect(formatFileSize(51_000_000)).toBe('48,6 MB');
    expect(formatFileSize(500 * 1024 * 1024)).toBe('500 MB');
  });
});

describe('thời lượng', () => {
  it('m:ss như prototype, làm tròn xuống tới giây', () => {
    expect(formatDuration(312.48)).toBe('5:12');
    expect(formatDuration(95)).toBe('1:35');
    expect(formatDuration(59.999)).toBe('0:59');
    expect(formatDuration(0)).toBe('0:00');
    expect(formatDuration(3725)).toBe('1:02:05');
    expect(formatDuration(null)).toBe('0:00');
    expect(formatDuration(-3)).toBe('0:00');
  });

  it('thời gian còn lại bằng lời', () => {
    expect(formatRemaining(30)).toBe('Còn chưa tới 1 phút');
    expect(formatRemaining(150)).toBe('Còn khoảng 3 phút');
    expect(aboutMinutes(60)).toBe(1);
    expect(aboutMinutes(61)).toBe(1);
    expect(aboutMinutes(80)).toBe(2);
  });
});

describe('ngày giờ theo Asia/Ho_Chi_Minh', () => {
  const iso = '2026-10-07T06:02:00Z'; // 13:02 giờ Việt Nam

  it('đổi UTC sang giờ Việt Nam', () => {
    expect(formatDate(iso)).toBe('07/10/2026');
    expect(formatShortDate(iso)).toBe('07/10');
    expect(formatTime(iso)).toBe('13:02');
    expect(formatDateTime(iso)).toBe('07/10/2026 13:02');
    expect(formatDayAtTime(iso)).toBe('07/10 lúc 13:02');
    expect(toZonedIsoDate('2026-09-30T17:30:00Z')).toBe('2026-10-01');
  });

  it('Hôm nay / Hôm qua / ngày cụ thể', () => {
    const now = new Date('2026-10-08T07:32:00Z'); // 14:32 ngày 08/10
    expect(formatDayTime('2026-10-08T07:05:00Z', now)).toBe('Hôm nay, 14:05');
    expect(formatDayTime('2026-10-07T15:40:00Z', now)).toBe('Hôm qua, 22:40');
    expect(formatDayTime('2026-10-06T08:12:00Z', now)).toBe('06/10, 15:12');
    // 23:30 UTC ngày 07/10 đã là 06:30 sáng 08/10 giờ Việt Nam.
    expect(formatDayTime('2026-10-07T23:30:00Z', now)).toBe('Hôm nay, 06:30');
  });

  it('thời điểm tương đối', () => {
    const now = new Date('2026-10-08T07:32:00Z');
    expect(formatRelativeTime('2026-10-08T07:31:58Z', now)).toBe('Vừa xong');
    expect(formatRelativeTime('2026-10-08T07:31:30Z', now)).toBe('30 giây trước');
    expect(formatRelativeTime('2026-10-08T07:29:00Z', now)).toBe('3 phút trước');
    expect(formatRelativeTime('2026-10-08T05:32:00Z', now)).toBe('2 giờ trước');
    expect(formatRelativeTime('2026-10-06T08:12:00Z', now)).toBe('06/10, 15:12');
    expect(formatRelativeTime('không phải ngày', now)).toBe('—');
  });
});

describe('chữ', () => {
  it('chữ viết tắt cho avatar', () => {
    expect(initials('Minh Anh')).toBe('MA');
    expect(initials('Quản trị viên')).toBe('QV');
    expect(initials('Lê Thu Hà')).toBe('LH');
    expect(initials('đức')).toBe('ĐỨ');
    expect(initials('Nhân vật 1 (clip_29m13)')).toBe('NC');
    expect(initials('(( ))')).toBe('?');
    expect(initials('  ')).toBe('?');
    expect(initials(null)).toBe('?');
  });

  it('bỏ dấu để tìm kiếm', () => {
    expect(foldText('Phim mẫu 01')).toBe('phim mau 01');
    expect(foldText('phim_mau_01.mp4')).toBe('phim mau 01 mp4');
    expect(foldText('Đường kẹt xe')).toBe('duong ket xe');
    expect(foldText(undefined)).toBe('');
  });
});
