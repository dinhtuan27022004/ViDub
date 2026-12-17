/**
 * Số liệu hiển thị của Trang chủ dựng từ GET /api/v1/me/dashboard (prototype DashboardGold.dc.html): cột biểu đồ
 * "Credit đã dùng 10 ngày qua", thanh "Dự án theo trạng thái" và danh sách "Cần bạn xem". Hàm thuần để unit test.
 */
import type { Dashboard, JobStatus } from '@/api/types';
import { formatCredits, formatShortDate, toZonedIsoDate } from '@/shared/format';
import { JOB_STATUS_GROUPS, groupCount } from '@/shared/jobStatus';
import { paths } from '@/shared/routes';

import { stageErrorText } from '../Jobs/jobMessages';
import { userStepOf } from '../Jobs/jobPresentation';

/** Chiều cao tối đa của cột (px), như prototype. */
export const USAGE_BAR_MAX_PX = 140;

export interface UsageBar {
  date: string;
  /** "05/10" hoặc "Hôm nay". */
  day: string;
  isToday: boolean;
  credits: number;
  /** Chiều cao cột (px); ngày không dùng credit là vạch 2px. */
  height: number;
  /** Nhãn cho trình đọc màn hình: "Ngày 05/10: 6 credit". */
  aria: string;
}

/** Cột của biểu đồ 10 ngày; cột cao nhất cao 140px. */
export function usageBars(days: Dashboard['usage_by_day'], now: Date = new Date()): UsageBar[] {
  const today = toZonedIsoDate(now);
  const max = Math.max(0, ...days.map((d) => d.credits));
  return days.map((d) => {
    const isToday = d.date === today;
    // date là ngày giờ Việt Nam dạng 2026-10-05: lấy giữa trưa để không lệch ngày khi đổi múi giờ.
    const label = formatShortDate(`${d.date}T12:00:00+07:00`);
    return {
      date: d.date,
      day: isToday ? 'Hôm nay' : label,
      isToday,
      credits: d.credits,
      height: d.credits > 0 && max > 0 ? Math.max(4, Math.round((d.credits / max) * USAGE_BAR_MAX_PX)) : 2,
      aria: `${isToday ? 'Hôm nay' : `Ngày ${label}`}: ${formatCredits(d.credits)}`,
    };
  });
}

export interface StatusMixRow {
  key: string;
  label: string;
  count: number;
  /** "44%" */
  percent: string;
  color: string;
}

/** Thẻ "Dự án theo trạng thái": các nhóm có video, theo thứ tự của ô Lọc. */
export function statusMix(counts: Dashboard['status_counts'], total: number): StatusMixRow[] {
  return JOB_STATUS_GROUPS.map((group) => {
    const count = groupCount(counts, group);
    return {
      key: group.key,
      label: group.label,
      count,
      percent: total > 0 ? `${Math.round((count / total) * 100)}%` : '0%',
      color: group.chart,
    };
  }).filter((row) => row.count > 0);
}

export interface TodoItem {
  id: string;
  title: string;
  status: JobStatus;
  text: string;
  action: string;
  to: string;
  /** Bước hiện tại (1–4) khi video đang xử lý; 0 khi đang xếp hàng; null với việc khác (vẽ 4 vạch tiến độ). */
  step: number | null;
}

/** Thứ tự ưu tiên của "Cần bạn xem": việc đang chờ bạn, rồi video gặp sự cố, rồi video đang chạy. */
const TODO_ORDER: Partial<Record<JobStatus, number>> = {
  awaiting_speakers: 0,
  awaiting_review: 0,
  failed: 1,
  running: 2,
  queued: 2,
};

/** "Cần bạn xem" từ 4 dự án gần đây (prototype TODO): việc của bạn, sự cố, tiến độ. */
export function todoItems(recent: Dashboard['recent_jobs']): TodoItem[] {
  const items: (TodoItem & { order: number })[] = [];
  for (const job of recent) {
    const order = TODO_ORDER[job.status];
    if (order === undefined) continue;
    const base = { id: job.id, title: job.title, status: job.status, order, step: null };
    switch (job.status) {
      case 'awaiting_speakers':
        // Job cũ (trước docs/adr/1010) dừng chờ chọn giọng.
        items.push({
          ...base,
          text: 'Video đang chờ bạn bấm lồng tiếng tiếp, hệ thống làm hết phần còn lại.',
          action: 'Lồng tiếng tiếp',
          to: paths.job(job.id),
        });
        break;
      case 'awaiting_review':
        items.push({
          ...base,
          text: 'Hệ thống cần bạn sửa một chút trước khi lồng giọng tiếp.',
          action: 'Sửa rồi lồng tiếp',
          to: paths.jobEditor(job.id),
        });
        break;
      case 'failed':
        items.push({
          ...base,
          text: `${stageErrorText(job.error_code ?? null).title}. Credit giữ tạm cho video này đã được hoàn lại.`,
          action: 'Xem và chạy lại',
          to: paths.job(job.id),
        });
        break;
      case 'running': {
        const step = userStepOf(job.current_stage);
        items.push({
          ...base,
          text: `Bước ${step.n} trên 4 · ${step.label}.`,
          action: 'Xem tiến độ',
          to: paths.job(job.id),
          step: step.n,
        });
        break;
      }
      case 'queued':
        items.push({
          ...base,
          text: 'Đang xếp hàng, sắp bắt đầu.',
          action: 'Xem tiến độ',
          to: paths.job(job.id),
          step: 0,
        });
        break;
      case 'completed':
      case 'cancelled':
        break;
    }
  }
  return items.sort((a, b) => a.order - b.order).map(({ order: _order, ...item }) => item);
}
