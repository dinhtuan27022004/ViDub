import { Notice } from '@/shared/components/Notice';

/** Banner "Thanh toán đang ở chế độ thử" khi PAYMENT_PROVIDER là simulated (GET /billing/packs `simulated`). */
export function SimulatedNotice() {
  return (
    <Notice tone="warning" title="Thanh toán đang ở chế độ thử">
      Các giao dịch ở trang này dùng thanh toán thử, không có tiền thật được chuyển. Hoàn tiền và kiểm tra thanh toán ở
      trang này cũng chỉ là mô phỏng.
    </Notice>
  );
}
