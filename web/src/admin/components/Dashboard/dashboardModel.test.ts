import { describe, expect, it } from 'vitest';

import {
  avatarColor,
  chartScale,
  dayMonth,
  incidentProblem,
  incidentRefund,
  monthSpans,
  needsAttention,
  ordersSummary,
  queueView,
  readSeen,
  SEEN_STORAGE_KEY,
  usageSummary,
  weekdayOf,
  writeSeen,
} from './dashboardModel';

describe('ngày', () => {
  it('thứ và ngày/tháng theo lịch', () => {
    expect(weekdayOf('2026-10-07')).toBe('Thứ Tư');
    expect(weekdayOf('2026-10-11')).toBe('Chủ nhật');
    expect(dayMonth('2026-09-05')).toBe('05/09');
  });

  it('gộp ngày theo tháng', () => {
    const days = ['2026-09-29', '2026-09-30', '2026-10-01'].map((date) => ({ date, credits: 1 }));
    expect(monthSpans(days)).toEqual([
      { month: 9, span: 2 },
      { month: 10, span: 1 },
    ]);
  });
});

describe('usageSummary', () => {
  it('tổng, trung bình không tính hôm nay, ngày cao nhất', () => {
    const days = [
      { date: '2026-10-06', credits: 455 },
      { date: '2026-10-07', credits: 539 },
      { date: '2026-10-08', credits: 252 },
    ];
    expect(usageSummary(days, '2026-10-08')).toEqual({
      total: 1246,
      average: 497,
      peak: { date: '2026-10-07', credits: 539 },
    });
    expect(usageSummary([], '2026-10-08')).toEqual({ total: 0, average: null, peak: null });
  });
});

describe('chartScale', () => {
  it('bước tròn và vạch trên cùng không thấp hơn cột cao nhất', () => {
    expect(chartScale(539)).toEqual({ top: 600, ticks: [0, 200, 400, 600] });
    expect(chartScale(0)).toEqual({ top: 3, ticks: [0, 1, 2, 3] });
    expect(chartScale(14).top).toBeGreaterThanOrEqual(14);
    expect(chartScale(1200).ticks).toEqual([0, 500, 1000, 1500]);
  });
});

describe('queueView', () => {
  it('đếm chỗ trên 5 chỗ và nhãn', () => {
    const v = queueView({ running: 2, queued: 1, awaiting_speakers: 3, awaiting_review: 4, summary: '' });
    expect(v.slots).toEqual(['running', 'running', 'queued', 'free', 'free']);
    expect(v.headline).toBe('2 video đang xử lý, 1 video đang xếp hàng.');
    expect(v.badge.label).toBe('Bình thường');
    expect(v.waitingUsers).toBe('Đang chờ người dùng: 3 chờ thông tin nhân vật, 4 chờ duyệt phụ đề.');
    expect(v.free).toBe(2);
  });

  it('đầy hàng chờ', () => {
    const v = queueView({ running: 1, queued: 5, awaiting_speakers: 0, awaiting_review: 0, summary: '' });
    expect(v.badge).toEqual({ label: 'Đã đầy', tone: 'danger' });
    expect(v.free).toBe(0);
    expect(v.slots).toHaveLength(5);
    expect(v.waitingUsers).toBeNull();
    expect(queueView({ running: 0, queued: 0, awaiting_speakers: 0, awaiting_review: 0, summary: '' }).headline).toBe(
      'Không có video nào đang xử lý.',
    );
  });
});

describe('giao dịch và sự cố', () => {
  const order = (status: 'pending' | 'succeeded' | 'failed' | 'refunded' | 'expired') => ({
    id: 'ord',
    user: 'A',
    pack_name: 'Gói',
    amount_vnd: 1,
    status,
  });

  it('lọc đơn cần chú ý và tóm tắt', () => {
    expect(needsAttention(order('pending'))).toBe(true);
    expect(needsAttention(order('refunded'))).toBe(false);
    expect(ordersSummary([order('succeeded'), order('pending'), order('refunded')])).toBe(
      '3 giao dịch mới nhất: 1 thành công, 1 đang chờ, 0 thất bại, 1 đã hoàn tiền.',
    );
    expect(ordersSummary([])).toBe('Chưa có giao dịch nào.');
  });

  it('sự cố bằng lời, không lộ mã', () => {
    expect(incidentProblem('TTS_FAILED')).toBe('Chưa lồng được giọng cho một nhân vật');
    expect(incidentProblem('SOMETHING_NEW')).toBe('Hệ thống gặp sự cố khi xử lý video');
    expect(incidentRefund(4)).toBe('Đã hoàn 4 credit');
    expect(incidentRefund(0)).toBe('Không trừ credit');
  });
});

describe('ghi nhớ sự cố đã xem', () => {
  it('đọc, ghi và chịu được dữ liệu hỏng hoặc bộ nhớ bị chặn', () => {
    const store = new Map<string, string>();
    const storage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
    };
    writeSeen(storage, new Set(['job_1', 'job_2']));
    expect([...readSeen(storage)]).toEqual(['job_1', 'job_2']);
    store.set(SEEN_STORAGE_KEY, '{hỏng');
    expect(readSeen(storage).size).toBe(0);
    const throwing = {
      getItem: () => {
        throw new Error('blocked');
      },
      setItem: () => {
        throw new Error('blocked');
      },
    };
    expect(readSeen(throwing).size).toBe(0);
    expect(() => writeSeen(throwing, new Set(['x']))).not.toThrow();
    expect(readSeen(null).size).toBe(0);
  });
});

describe('avatarColor', () => {
  it('cố định cho mỗi tên và là màu oklch', () => {
    expect(avatarColor('Minh Anh')).toBe(avatarColor('Minh Anh'));
    expect(avatarColor('Minh Anh')).toMatch(/^oklch\(52% 0\.15 \d+\)$/);
  });
});
