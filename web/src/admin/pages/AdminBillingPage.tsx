import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';

/**
 * /admin/billing — Credit và giao dịch (F66, F67): Tổng quan doanh thu, Giao dịch (lọc, xuất CSV, hoàn tiền), Bảng giá, Gói credit; thanh toán thử (prototype AdminBilling.dc.html).
 */
export function AdminBillingPage() {
  usePageTitle('Credit và giao dịch');
  return <AdminPageHeader title="Credit và giao dịch" />;
}
