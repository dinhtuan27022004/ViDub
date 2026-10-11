import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { PageContainer, PageHeader } from '../components/PageContainer';

/**
 * /voices — Giọng đọc (F23, F24): giọng có sẵn và giọng của bạn, nghe, tìm, đổi tên, xoá, nghe thử câu tự nhập;
 * thêm giọng qua 3 bước (prototype Voices.dc.html).
 */
export function VoicesPage() {
  usePageTitle('Giọng đọc');
  return (
    <PageContainer>
      <PageHeader title="Giọng đọc" />
    </PageContainer>
  );
}
