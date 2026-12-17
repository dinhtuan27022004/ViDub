/**
 * Nút "Tải hoá đơn": đọc hoá đơn minh hoạ của đơn (JSON để biết số HĐ-…), rồi lưu trang hoá đơn in được
 * (format=html, có ghi rõ "không phải hoá đơn thuế") về máy. Trình duyệt mở file này và in ra PDF được.
 */
import { useState } from 'react';

import { getInvoice, getInvoiceHtml } from '@/api/billing';
import { friendlyError } from '@/shared/errors';

export interface InvoiceDownloadState {
  /** Đơn đang tải. */
  busyOrderId: string | null;
  /** Câu báo kết quả và nơi bấm (để hiện ngay dưới nút đó). */
  message: { text: string; ok: boolean; where: string } | null;
  download: (orderId: string, where: string) => Promise<void>;
  clear: () => void;
}

/** Tên file an toàn từ số hoá đơn: "HĐ-10567" → "hoa-don-HD-10567.html". */
export function invoiceFileName(invoiceNo: string): string {
  const ascii = invoiceNo
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/Đ/g, 'D')
    .replace(/đ/g, 'd')
    .replace(/[^A-Za-z0-9-]+/g, '-');
  return `hoa-don-${ascii}.html`;
}

function saveFile(content: string, fileName: string): void {
  const blob = new Blob([content], { type: 'text/html;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  link.rel = 'noopener';
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function useInvoiceDownload(): InvoiceDownloadState {
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const [message, setMessage] = useState<InvoiceDownloadState['message']>(null);

  const download = async (orderId: string, where: string) => {
    setBusyOrderId(orderId);
    setMessage(null);
    try {
      const invoice = await getInvoice(orderId);
      const html = await getInvoiceHtml(orderId);
      saveFile(html, invoiceFileName(invoice.invoice_no));
      setMessage({
        text: `Đã tải hoá đơn ${invoice.invoice_no} về máy của bạn. Đây là hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế.`,
        ok: true,
        where,
      });
    } catch (error) {
      const f = friendlyError(error);
      setMessage({ text: `${f.title}. ${f.text}`, ok: false, where });
    } finally {
      setBusyOrderId(null);
    }
  };

  return { busyOrderId, message, download, clear: () => setMessage(null) };
}
