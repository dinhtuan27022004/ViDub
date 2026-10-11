import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';

/**
 * /admin/users — Người dùng (F61–F63): danh sách có tìm, lọc, sắp xếp; hồ sơ có số dư, điều chỉnh credit kèm lý do, lịch sử credit (CreditLedgerTable audience="admin"), khoá và mở khoá (prototype AdminUsers.dc.html).
 */
export function AdminUsersPage() {
  usePageTitle('Người dùng');
  return <AdminPageHeader title="Người dùng" />;
}
