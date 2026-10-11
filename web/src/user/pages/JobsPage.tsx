import { HealthBanner } from '@/shared/components/HealthBanner';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { PageContainer, PageHeader } from '../components/PageContainer';

/**
 * /jobs — Dự án của tôi (F30, F31–F33, F39): lưới hoặc bảng video, tìm, lọc theo trạng thái, sắp xếp, phân trang;
 * banner "Hệ thống đang chậm…" khi /health báo vấn đề (prototype Jobs.dc.html).
 */
export function JobsPage() {
  usePageTitle('Dự án của tôi');
  return (
    <PageContainer>
      <PageHeader title="Dự án của tôi" />
      <HealthBanner />
    </PageContainer>
  );
}
