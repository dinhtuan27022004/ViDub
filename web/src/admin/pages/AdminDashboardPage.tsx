import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';

/**
 * /admin — Tổng quan (F65): người dùng, video hôm nay, credit đã dùng, doanh thu tháng, sự cố, hàng chờ, biểu đồ credit theo ngày, lối tắt (GET /api/v1/admin/stats, prototype AdminDashboard.dc.html).
 */
export function AdminDashboardPage() {
  usePageTitle('Tổng quan');
  return <AdminPageHeader title="Tổng quan" />;
}
