import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { useMe } from '../auth/useMe';
import { PageContainer, PageHeader } from '../components/PageContainer';

/**
 * /home — Trang chủ (F72, F77): lời chào, nút Lồng tiếng video mới, số dư, số video đang xử lý và đã xong, biểu đồ
 * credit 10 ngày, dự án theo trạng thái, 4 dự án gần đây (GET /api/v1/me/dashboard, prototype Dashboard.dc.html).
 */
export function DashboardPage() {
  usePageTitle('Trang chủ');
  const me = useMe();
  return (
    <PageContainer layout="stack">
      <PageHeader title={me.data ? `Chào ${me.data.display_name}` : 'Trang chủ'} />
    </PageContainer>
  );
}
