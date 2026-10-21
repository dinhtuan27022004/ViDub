/**
 * Ba bố cục của trang Duyệt phụ đề, người dùng đổi qua lại và trình duyệt nhớ lựa chọn (giống giao diện sáng/tối):
 *
 * - `table` (Bảng): video lớn bên trái, bảng phụ đề tiếng Việt bên phải; câu đang chọn mở ra sửa ngay trong bảng.
 * - `script` (Kịch bản): video và dòng thời gian ở trên, danh sách câu đọc như kịch bản ở dưới, sửa ngay trong danh sách.
 * - `focus` (Từng câu): video khổ rộng, khung sửa một câu kèm nút câu trước/câu sau, danh sách câu gọn ở cột phải.
 */
export type EditorLayout = 'table' | 'script' | 'focus';

export const EDITOR_LAYOUTS: readonly { value: EditorLayout; label: string }[] = [
  { value: 'table', label: 'Bảng' },
  { value: 'script', label: 'Kịch bản' },
  { value: 'focus', label: 'Từng câu' },
];

export const DEFAULT_LAYOUT: EditorLayout = 'table';

const LAYOUT_KEY = 'vidub:editor:layout';

export function isEditorLayout(value: unknown): value is EditorLayout {
  return value === 'table' || value === 'script' || value === 'focus';
}

export function loadLayout(): EditorLayout {
  try {
    const raw = window.localStorage.getItem(LAYOUT_KEY);
    return isEditorLayout(raw) ? raw : DEFAULT_LAYOUT;
  } catch {
    return DEFAULT_LAYOUT;
  }
}

export function saveLayout(layout: EditorLayout): void {
  try {
    window.localStorage.setItem(LAYOUT_KEY, layout);
  } catch {
    // Trình duyệt chặn lưu trữ: bố cục chỉ giữ trong lần xem này.
  }
}

/** Câu kề câu đang chọn theo thứ tự thời gian (step -1: câu trước, 1: câu sau); hết danh sách thì null. */
export function neighborIndex(count: number, current: number, step: -1 | 1): number | null {
  if (count === 0) return null;
  if (current < 0) return step === 1 ? 0 : count - 1;
  const next = current + step;
  return next >= 0 && next < count ? next : null;
}
