/**
 * Ô Lọc, Sắp xếp, kiểu hiển thị và tham số URL của Dự án của tôi (prototype Jobs.dc.html, GET /api/v1/jobs).
 * Trạng thái trang nằm trên URL (?status=failed&q=phim&sort=title&page=2&view=rows) để quay lại vẫn giữ nguyên.
 */
import type { JobListParams, JobSort, JobStatus, JobStatusCounts } from '@/api/types';
import { JOB_STATUS_GROUPS, groupCount, totalCount, type JobStatusGroupKey } from '@/shared/jobStatus';

/** Số video mỗi trang: một hàng thẻ hoặc một bảng ngắn, vừa một màn hình (prototype PER_PAGE). */
export const JOBS_PAGE_SIZE = 8;

/** Hỏi lại danh sách khi còn video đang chạy (tiến độ trên thẻ tự cập nhật). */
export const JOBS_REFRESH_MS = 5_000;

export type JobFilterKey = 'all' | JobStatusGroupKey;
export type JobLayout = 'cards' | 'rows';

export interface JobFilterOption {
  key: JobFilterKey;
  label: string;
  statuses: readonly JobStatus[];
}

export const JOB_FILTERS: readonly JobFilterOption[] = [
  { key: 'all', label: 'Tất cả', statuses: [] },
  ...JOB_STATUS_GROUPS.map((group) => ({ key: group.key, label: group.label, statuses: group.statuses })),
];

export const JOB_SORTS: readonly { key: JobSort; label: string }[] = [
  { key: 'newest', label: 'Mới nhất trước' },
  { key: 'oldest', label: 'Cũ nhất trước' },
  { key: 'title', label: 'Theo tên, A đến Z' },
  { key: 'longest', label: 'Video dài nhất trước' },
];

export const JOB_LAYOUTS: readonly { key: JobLayout; label: string }[] = [
  { key: 'cards', label: 'Lưới' },
  { key: 'rows', label: 'Danh sách' },
];

/** Câu của khung trống khi một mục lọc không có video nào. */
const EMPTY_TEXT: Record<Exclude<JobFilterKey, 'all'>, string> = {
  running: 'Hiện không có video nào đang xử lý.',
  awaiting: 'Không có video nào đang chờ bạn duyệt phụ đề.',
  completed: 'Video lồng tiếng xong sẽ hiện ở đây.',
  failed: 'Không có video nào gặp sự cố.',
  cancelled: 'Không có video nào bị huỷ.',
};

export interface JobsViewState {
  filter: JobFilterKey;
  q: string;
  sort: JobSort;
  page: number;
  layout: JobLayout;
}

function isFilterKey(value: string | null): value is JobFilterKey {
  return JOB_FILTERS.some((f) => f.key === value);
}

function isSortKey(value: string | null): value is JobSort {
  return JOB_SORTS.some((s) => s.key === value);
}

/** Đọc trạng thái trang từ URL; giá trị lạ thì về mặc định. */
export function readJobsView(params: URLSearchParams): JobsViewState {
  const filter = params.get('status');
  const sort = params.get('sort');
  const page = Number(params.get('page') ?? '1');
  return {
    filter: isFilterKey(filter) ? filter : 'all',
    q: params.get('q') ?? '',
    sort: isSortKey(sort) ? sort : 'newest',
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    layout: params.get('view') === 'rows' ? 'rows' : 'cards',
  };
}

/** Ghi trạng thái lên URL, bỏ các giá trị mặc định cho gọn. */
export function writeJobsView(state: JobsViewState): URLSearchParams {
  const out = new URLSearchParams();
  if (state.filter !== 'all') out.set('status', state.filter);
  if (state.q) out.set('q', state.q);
  if (state.sort !== 'newest') out.set('sort', state.sort);
  if (state.page > 1) out.set('page', String(state.page));
  if (state.layout !== 'cards') out.set('view', state.layout);
  return out;
}

/** Tham số GET /api/v1/jobs ứng với trạng thái trang (q đã được trễ 300 ms ở trang). */
export function jobsListParams(state: JobsViewState, q: string): JobListParams {
  const filter = JOB_FILTERS.find((f) => f.key === state.filter);
  return {
    page: state.page,
    page_size: JOBS_PAGE_SIZE,
    status: filter && filter.statuses.length > 0 ? filter.statuses : undefined,
    q: q.trim() ? q.trim() : undefined,
    sort: state.sort,
  };
}

/** Số video của một mục lọc từ status_counts. */
export function filterCount(counts: JobStatusCounts | null | undefined, key: JobFilterKey): number {
  if (key === 'all') return totalCount(counts);
  const group = JOB_STATUS_GROUPS.find((g) => g.key === key);
  return group ? groupCount(counts, group) : 0;
}

export function filterLabel(key: JobFilterKey): string {
  return JOB_FILTERS.find((f) => f.key === key)?.label ?? 'Tất cả';
}

/** Khung "lọc không ra kết quả": có từ khoá thì nói về tìm kiếm, không thì nói về mục lọc. */
export function emptyFilteredText(state: JobsViewState): { title: string; text: string; button: string } {
  const q = state.q.trim();
  const label = filterLabel(state.filter);
  if (q) {
    return {
      title: 'Không tìm thấy video nào',
      text: `Không có video nào có tên khớp “${q}”${
        state.filter !== 'all' ? ` trong mục ${label}` : ''
      }. Bạn thử gõ một phần tên video, có dấu hay không dấu đều được.`,
      button: 'Xoá tìm kiếm',
    };
  }
  return {
    title: `Chưa có video nào ở mục “${label}”`,
    text: state.filter === 'all' ? '' : EMPTY_TEXT[state.filter],
    button: 'Xem tất cả video',
  };
}
