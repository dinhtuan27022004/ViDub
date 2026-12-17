/**
 * Điều hướng câu của trang Sửa phụ đề. Trang chỉ còn một bố cục Kịch bản (docs/adr/1034): video và dòng thời gian ở
 * cột trái, danh sách câu đọc như kịch bản ở cột phải, sửa ngay trong danh sách.
 */

/** Câu kề câu đang chọn theo thứ tự thời gian (step -1: câu trước, 1: câu sau); hết danh sách thì null. */
export function neighborIndex(count: number, current: number, step: -1 | 1): number | null {
  if (count === 0) return null;
  if (current < 0) return step === 1 ? 0 : count - 1;
  const next = current + step;
  return next >= 0 && next < count ? next : null;
}
