/**
 * Lưu một file (CSV) đã tải bằng fetch về máy người dùng: tạo object URL, bấm một thẻ <a download> tạm rồi thu
 * hồi URL. Dùng chung cho CSV giao dịch và CSV kết quả khảo sát.
 */
import type { DownloadedFile } from '@/api/adminBilling';

export function saveFile({ blob, filename }: DownloadedFile): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.rel = 'noopener';
  link.style.display = 'none';
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Trình duyệt cần URL còn sống tới khi bắt đầu tải.
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
