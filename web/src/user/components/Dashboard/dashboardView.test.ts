import { describe, expect, it } from 'vitest';

import type { Dashboard } from '@/api/types';

import { statusMix, todoItems, usageBars } from './dashboardView';

const DASHBOARD: Dashboard = {
  balance: 12,
  held: { credits: 5, jobs: 2 },
  usage_by_day: [
    { date: '2026-10-01', credits: 0 },
    { date: '2026-10-02', credits: 2 },
    { date: '2026-10-03', credits: 3 },
    { date: '2026-10-04', credits: 0 },
    { date: '2026-10-05', credits: 6 },
    { date: '2026-10-06', credits: 0 },
    { date: '2026-10-07', credits: 6 },
    { date: '2026-10-08', credits: 6 },
    { date: '2026-10-09', credits: 0 },
    { date: '2026-10-10', credits: 0 },
  ],
  usage_total: 23,
  status_counts: { queued: 0, running: 1, awaiting_speakers: 1, awaiting_review: 0, completed: 4, failed: 1, cancelled: 2 },
  total_jobs: 9,
  recent_jobs: [
    { id: 'job_3t6w9y2b', title: 'Clip tiếng Anh 03', status: 'running', duration: 95, current_stage: 'asr', thumbnail_url: null, created_at: '2026-10-08T07:05:00Z' },
    { id: 'job_4n8w2c5r', title: 'Phim mẫu 01', status: 'completed', duration: 312.48, current_stage: null, thumbnail_url: null, created_at: '2026-10-07T06:02:00Z' },
    { id: 'job_6p9r2t5v', title: 'Phỏng vấn tiếng Anh', status: 'awaiting_speakers', duration: 146, current_stage: null, thumbnail_url: null, created_at: '2026-10-06T09:20:00Z' },
    { id: 'job_5r8t2w6y', title: 'Trailer mới', status: 'failed', duration: 270, current_stage: null, error_code: 'TTS_FAILED', thumbnail_url: null, created_at: '2026-10-06T03:05:00Z' },
  ],
};

describe('Trang chủ', () => {
  it('biểu đồ 10 ngày: cột cao nhất 140px, ngày không dùng là vạch 2px, cột cuối là Hôm nay', () => {
    const bars = usageBars(DASHBOARD.usage_by_day, new Date('2026-10-10T05:00:00Z'));
    expect(bars).toHaveLength(10);
    expect(bars.map((b) => b.height)).toEqual([2, 47, 70, 2, 140, 2, 140, 140, 2, 2]);
    expect(bars[4]?.day).toBe('05/10');
    expect(bars[4]?.aria).toBe('Ngày 05/10: 6 credit');
    expect(bars[9]).toMatchObject({ day: 'Hôm nay', isToday: true, aria: 'Hôm nay: 0 credit' });
    expect(bars.reduce((sum, b) => sum + b.credits, 0)).toBe(23);
  });

  it('dự án theo trạng thái: gộp nhóm như ô Lọc, phần trăm trên tổng', () => {
    expect(statusMix(DASHBOARD.status_counts, DASHBOARD.total_jobs).map((r) => [r.label, r.count, r.percent])).toEqual([
      ['Đang xử lý', 1, '11%'],
      ['Chờ bạn duyệt', 1, '11%'],
      ['Đã xong', 4, '44%'],
      ['Gặp sự cố', 1, '11%'],
      ['Đã huỷ', 2, '22%'],
    ]);
  });

  it('Cần bạn xem: việc của bạn trước, rồi sự cố, rồi tiến độ; không lộ mã lỗi', () => {
    const todo = todoItems(DASHBOARD.recent_jobs);
    expect(todo.map((t) => [t.title, t.action, t.to])).toEqual([
      ['Phỏng vấn tiếng Anh', 'Chọn giọng nhân vật', '/jobs/job_6p9r2t5v/speakers'],
      ['Trailer mới', 'Xem và chạy lại', '/jobs/job_5r8t2w6y'],
      ['Clip tiếng Anh 03', 'Xem tiến độ', '/jobs/job_3t6w9y2b'],
    ]);
    expect(todo[2]?.text).toBe('Bước 2 trên 4 · Chép và dịch lời thoại.');
    expect(todo[1]?.text).not.toContain('TTS_FAILED');
  });
});
