/**
 * Trạng thái job bằng lời và màu theo prototype (STATUS của Dự án của tôi, Trang chủ, khu quản trị).
 * awaiting_speakers và awaiting_review cùng là "Chờ bạn duyệt"; queued và running gộp thành "Đang xử lý"
 * ở ô Lọc và thẻ "Dự án theo trạng thái".
 */
import type { JobStatus, JobStatusCounts } from '@/api/types';

import { color } from './theme/tokens';

export interface JobStatusMeta {
  /** Nhãn cho người dùng. */
  label: string;
  /** Nhãn ở khu quản trị (bước của người dùng ghi rõ "người dùng"). */
  adminLabel: string;
  /** Chữ của huy hiệu. */
  color: string;
  /** Nền của huy hiệu. */
  bg: string;
  /** Chấm trạng thái trên thẻ dự án. */
  dot: string;
}

const AWAITING: Omit<JobStatusMeta, 'label' | 'adminLabel'> = {
  color: color.warning,
  bg: color.warningSoft,
  dot: color.warningChart,
};

export const JOB_STATUS_META: Record<JobStatus, JobStatusMeta> = {
  queued: { label: 'Đang xếp hàng', adminLabel: 'Đang xếp hàng', color: color.neutral, bg: color.neutralSoft, dot: '#8A909C' },
  running: { label: 'Đang xử lý', adminLabel: 'Đang xử lý', color: color.primary, bg: color.primarySoft, dot: color.primary },
  awaiting_speakers: { label: 'Chờ bạn duyệt', adminLabel: 'Chờ người dùng duyệt', ...AWAITING },
  awaiting_review: { label: 'Chờ bạn duyệt', adminLabel: 'Chờ người dùng duyệt', ...AWAITING },
  completed: { label: 'Đã xong', adminLabel: 'Đã xong', color: color.success, bg: color.successSoft, dot: '#1F8A4C' },
  failed: { label: 'Gặp sự cố', adminLabel: 'Gặp sự cố', color: color.danger, bg: color.dangerSoft, dot: color.dangerDot },
  cancelled: { label: 'Đã huỷ', adminLabel: 'Đã huỷ', color: color.neutral, bg: color.neutralSoft, dot: '#8A909C' },
};

export function jobStatusLabel(status: JobStatus, audience: 'user' | 'admin' = 'user'): string {
  const meta = JOB_STATUS_META[status];
  return audience === 'admin' ? meta.adminLabel : meta.label;
}

/** Job đang chiếm hàng đợi (tính vào giới hạn 2 video mỗi tài khoản, 5 toàn hệ thống). */
export function isJobActive(status: JobStatus): boolean {
  return status === 'queued' || status === 'running';
}

/** Job đang chờ người dùng (Thông tin nhân vật, Ma trận xưng hô hoặc Duyệt phụ đề). */
export function isJobAwaitingUser(status: JobStatus): boolean {
  return status === 'awaiting_speakers' || status === 'awaiting_review';
}

/** Job đã dừng hẳn (không còn khâu nào chạy). */
export function isJobFinished(status: JobStatus): boolean {
  return status === 'completed' || status === 'failed' || status === 'cancelled';
}

export type JobStatusGroupKey = 'running' | 'awaiting' | 'completed' | 'failed' | 'cancelled';

export interface JobStatusGroup {
  key: JobStatusGroupKey;
  label: string;
  /** Giá trị gửi cho tham số status của GET /api/v1/jobs. */
  statuses: readonly JobStatus[];
  /** Màu trên biểu đồ "Dự án theo trạng thái". */
  chart: string;
}

/** Thứ tự như ô Lọc của Dự án của tôi (sau mục "Tất cả"). */
export const JOB_STATUS_GROUPS: readonly JobStatusGroup[] = [
  { key: 'running', label: 'Đang xử lý', statuses: ['queued', 'running'], chart: color.primary },
  { key: 'awaiting', label: 'Chờ bạn duyệt', statuses: ['awaiting_speakers', 'awaiting_review'], chart: color.warningChart },
  { key: 'completed', label: 'Đã xong', statuses: ['completed'], chart: color.success },
  { key: 'failed', label: 'Gặp sự cố', statuses: ['failed'], chart: color.danger },
  { key: 'cancelled', label: 'Đã huỷ', statuses: ['cancelled'], chart: color.borderStrong },
];

/** Số video của một nhóm từ status_counts của API. */
export function groupCount(counts: Partial<JobStatusCounts> | null | undefined, group: JobStatusGroup): number {
  if (!counts) return 0;
  return group.statuses.reduce((sum, status) => sum + (counts[status] ?? 0), 0);
}

/** Tổng số video (mục "Tất cả"). */
export function totalCount(counts: Partial<JobStatusCounts> | null | undefined): number {
  if (!counts) return 0;
  return Object.values(counts).reduce<number>((sum, n) => sum + n, 0);
}
