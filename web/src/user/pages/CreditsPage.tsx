import { Button, CloseButton, Tabs } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import { packsQuery } from '@/api/billing';
import { fullLedgerQuery } from '@/api/credits';
import { balanceQuery, dashboardQuery } from '@/api/queries';
import { capabilitiesQuery } from '@/api/voices';
import { ErrorState } from '@/shared/components/ErrorState';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { formatNumber } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { BalanceTab } from '../components/Credits/BalanceTab';
import { IconReceipt } from '../components/Credits/creditIcons';
import classes from '../components/Credits/Credits.module.css';
import { lowBalanceText, summarizeLedger } from '../components/Credits/creditsLogic';
import { HistoryTab } from '../components/Credits/HistoryTab';
import { TopupTab } from '../components/Credits/TopupTab';
import { useCheckout } from '../components/Credits/useCheckout';
import { useInvoiceDownload } from '../components/Credits/useInvoiceDownload';
import { PageContainer, PageHeader } from '../components/PageContainer';

type CreditsTab = 'balance' | 'topup' | 'history';
const TABS: readonly CreditsTab[] = ['balance', 'topup', 'history'];

/**
 * /credits — Credit và thanh toán (F50, F53–F55): tab Số dư, Nạp credit (thanh toán thử), Lịch sử dùng
 * CreditLedgerTable trong src/shared/components (prototype Credits.dc.html). Tab chọn qua ?tab=balance|topup|history
 * (trang khác mở thẳng phần nạp bằng /credits?tab=topup).
 */
export function CreditsPage() {
  usePageTitle('Credit và thanh toán');
  const [params, setParams] = useSearchParams();
  const rawTab = params.get('tab');
  const tab: CreditsTab = TABS.includes(rawTab as CreditsTab) ? (rawTab as CreditsTab) : 'balance';
  const balance = useQuery(balanceQuery());
  const ledger = useQuery(fullLedgerQuery());
  const packs = useQuery(packsQuery());
  const dashboard = useQuery(dashboardQuery());
  const caps = useQuery(capabilitiesQuery());
  const checkout = useCheckout();
  const invoice = useInvoiceDownload();
  const [successClosed, setSuccessClosed] = useState<string | null>(null);

  const goTab = (next: CreditsTab) => {
    setParams(
      (old) => {
        const p = new URLSearchParams(old);
        if (next === 'balance') p.delete('tab');
        else p.set('tab', next);
        return p;
      },
      { replace: true },
    );
  };

  const header = (
    <PageHeader
      title="Credit và thanh toán"
      actions={
        <Button variant="default" leftSection={<IconReceipt size={18} />} onClick={() => goTab('history')}>
          Xem lịch sử credit
        </Button>
      }
    />
  );

  if (!balance.data) {
    return (
      <PageContainer>
        {header}
        {balance.isError ? (
          <ErrorState error={balance.error} onRetry={() => void balance.refetch()} />
        ) : (
          <LoadingState />
        )}
      </PageContainer>
    );
  }

  const bal = balance.data;
  const summary = ledger.data ? summarizeLedger(ledger.data.items) : null;
  const step = checkout.step;
  const succeeded = checkout.succeeded;
  const recentJobs = dashboard.data?.recent_jobs ?? [];
  const reference =
    recentJobs
      .filter((j): j is typeof j & { duration: number } => typeof j.duration === 'number' && j.duration > 0)
      .sort((a, b) => b.duration - a.duration)
      .map((j) => ({ title: j.title, duration: j.duration }))[0] ?? null;

  const showLow = bal.low_balance && step !== 'done' && !(tab === 'topup' && step !== 'pick');
  const showSuccess =
    succeeded !== null && successClosed !== succeeded.id && !(tab === 'topup' && step !== 'pick');
  const showFail = step === 'failed' && checkout.pack !== null && tab !== 'topup';

  return (
    <PageContainer>
      {header}

      {showLow ? (
        <Notice tone="warning" title="Số dư sắp hết" className={classes.banner}>
          {lowBalanceText(bal.balance, bal.minutes_available)}{' '}
          <button type="button" className={classes.linkBtn} onClick={() => goTab('topup')}>
            Chọn gói credit
          </button>
        </Notice>
      ) : null}

      {showSuccess ? (
        <Notice
          tone="success"
          title={`Đã cộng ${formatNumber(succeeded.credits)} credit`}
          className={classes.banner}
          actions={<CloseButton aria-label="Đóng thông báo" onClick={() => setSuccessClosed(succeeded.id)} />}
        >
          Số dư mới của bạn là {formatNumber(succeeded.balance_after ?? bal.balance)} credit.
        </Notice>
      ) : null}

      {showFail ? (
        <Notice tone="danger" title="Thanh toán chưa thành công" className={classes.banner}>
          Bạn chưa bị trừ tiền, số dư vẫn là {formatNumber(bal.balance)} credit.{' '}
          <button type="button" className={classes.linkBtn} onClick={() => goTab('topup')}>
            Thử lại hoặc chọn cách thanh toán khác
          </button>
        </Notice>
      ) : null}

      <Tabs value={tab} onChange={(value) => goTab((value as CreditsTab | null) ?? 'balance')} keepMounted={false}>
        <Tabs.List aria-label="Credit và thanh toán" className={classes.tabs}>
          <Tabs.Tab value="balance">Số dư</Tabs.Tab>
          <Tabs.Tab value="topup">Nạp credit</Tabs.Tab>
          <Tabs.Tab
            value="history"
            rightSection={ledger.data ? <span className={classes.tabCount}>{ledger.data.total}</span> : undefined}
          >
            Lịch sử
          </Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="balance">
          <BalanceTab
            balance={bal}
            summary={summary}
            recentJobs={recentJobs}
            capabilities={caps.data}
            topupPrimary={step === 'pick'}
            onTopup={() => goTab('topup')}
          />
        </Tabs.Panel>

        <Tabs.Panel value="topup">
          <TopupTab
            packs={packs.data}
            packsLoading={packs.isPending}
            packsError={packs.error}
            onRetryPacks={() => void packs.refetch()}
            checkout={checkout}
            balance={bal.balance}
            reference={reference}
            invoice={invoice}
          />
        </Tabs.Panel>

        <Tabs.Panel value="history">
          <HistoryTab
            summary={summary}
            balance={bal.balance}
            held={bal.held}
            freshIds={checkout.freshLedgerIds}
            invoice={invoice}
          />
        </Tabs.Panel>
      </Tabs>
    </PageContainer>
  );
}
