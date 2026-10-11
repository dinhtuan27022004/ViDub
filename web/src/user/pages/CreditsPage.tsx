import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { PageContainer, PageHeader } from '../components/PageContainer';

/**
 * /credits — Credit và thanh toán (F50, F53–F55): tab Số dư, Nạp credit (thanh toán thử), Lịch sử dùng
 * CreditLedgerTable trong src/shared/components (prototype Credits.dc.html).
 */
export function CreditsPage() {
  usePageTitle('Credit và thanh toán');
  return (
    <PageContainer>
      <PageHeader title="Credit và thanh toán" />
    </PageContainer>
  );
}
