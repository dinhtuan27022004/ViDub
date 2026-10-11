import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';

/**
 * /admin/system — Hệ thống (F39, F40, F42, F64): máy xử lý, hàng chờ, bộ giọng và công cụ, lưu trữ, tự làm mới; tab Lưu trữ có Dọn video cũ (prototype System.dc.html).
 */
export function SystemPage() {
  usePageTitle('Hệ thống');
  return <AdminPageHeader title="Hệ thống" />;
}
