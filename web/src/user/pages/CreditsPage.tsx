import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { useSearchParams } from 'react-router-dom';

import { packsQuery } from '@/api/billing';
import { fullLedgerQuery } from '@/api/credits';
import { balanceQuery, dashboardQuery } from '@/api/queries';
import { capabilitiesQuery } from '@/api/voices';
import { formatNumber } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { BalanceTab } from '../components/Credits/BalanceTab';
import { IconReceipt } from '../components/Credits/creditIcons';
import classes from '../components/Credits/Credits.module.css';
import { lowBalanceText, summarizeLedger } from '../components/Credits/creditsLogic';
import { Banner, LoadError } from '../components/Credits/CreditsUi';
import { HistoryTab } from '../components/Credits/HistoryTab';
import { TopupTab } from '../components/Credits/TopupTab';
import { useCheckout } from '../components/Credits/useCheckout';
import { useCountUp } from '../components/Credits/useCountUp';
import { useInvoiceDownload } from '../components/Credits/useInvoiceDownload';
import { PageContainer } from '../components/PageContainer';

type CreditsTab = 'balance' | 'topup' | 'history';
const TABS: readonly CreditsTab[] = ['balance', 'topup', 'history'];
const TAB_LABELS: Record<CreditsTab, string> = { balance: 'Số dư', topup: 'Nạp credit', history: 'Lịch sử' };

/** Thời gian hiện "+N credit" bay lên sau khi nạp (khớp chuyển động 1,4 giây của artboard). */
const GAIN_MS = 1600;

/**
 * /credits — Credit và thanh toán (F50, F53–F55), artboard CreditsGold.dc.html: tab Số dư, Nạp credit (thanh toán
 * thử), Lịch sử dùng CreditLedgerTable trong src/shared/components. Tab chọn qua ?tab=balance|topup|history (trang
 * khác mở thẳng phần nạp bằng /credits?tab=topup).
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
  const shownBalance = useCountUp(balance.data?.balance ?? null);
  const [gain, setGain] = useState(0);
  const tabRefs = useRef<Partial<Record<CreditsTab, HTMLButtonElement | null>>>({});

  // Vừa nạp xong: "+N credit" bay lên và số dư nảy nhẹ trong lúc đếm lên.
  const succeededId = checkout.succeeded?.id ?? null;
  const succeededCredits = checkout.succeeded?.credits ?? 0;
  useEffect(() => {
    if (!succeededId) return undefined;
    const show = setTimeout(() => setGain(succeededCredits), 20);
    const hide = setTimeout(() => setGain(0), GAIN_MS);
    return () => {
      clearTimeout(show);
      clearTimeout(hide);
    };
  }, [succeededId, succeededCredits]);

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

  /** Mũi tên trái/phải, Home, End chuyển tab và đưa focus theo (mẫu tablist của WAI-ARIA). */
  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const i = TABS.indexOf(tab);
    let next: number | null = null;
    if (event.key === 'ArrowRight') next = (i + 1) % TABS.length;
    else if (event.key === 'ArrowLeft') next = (i - 1 + TABS.length) % TABS.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = TABS.length - 1;
    if (next === null) return;
    event.preventDefault();
    const key = TABS[next] ?? 'balance';
    goTab(key);
    tabRefs.current[key]?.focus();
  };

  const header = (
    <div className={classes.head}>
      <h1 className={`${classes.title} ${classes.fadeUp}`}>Credit và thanh toán</h1>
      <button type="button" className={classes.btn2} onClick={() => goTab('history')}>
        <IconReceipt size={20} strokeWidth={1.9} />
        Xem lịch sử credit
      </button>
    </div>
  );

  if (!balance.data) {
    return (
      <PageContainer className={classes.page}>
        {header}
        {balance.isError ? (
          <LoadError variant="card" error={balance.error} onRetry={() => void balance.refetch()} />
        ) : (
          <div role="status" aria-live="polite" aria-busy="true" className={classes.pageSkeleton}>
            <span className="vd-sr-only">Đang tải…</span>
            <span className={`${classes.skel} vd-skeleton`} style={{ width: 420, maxWidth: '100%', height: 60, borderRadius: 14 }} />
            <div className={classes.skelRow}>
              <div className={classes.skelCol}>
                <span className={`${classes.skel} vd-skeleton`} style={{ height: 300, borderRadius: 24 }} />
                <span className={`${classes.skel} vd-skeleton`} style={{ height: 260, borderRadius: 20 }} />
              </div>
              <span className={`${classes.skel} vd-skeleton`} style={{ flex: '1 1 380px', height: 584, borderRadius: 20 }} />
            </div>
          </div>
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
  const tabIndex = TABS.indexOf(tab);

  return (
    <PageContainer className={classes.page}>
      {header}

      {showLow ? (
        <Banner tone="warning" title="Số dư sắp hết">
          {lowBalanceText(bal.balance, bal.minutes_available)}{' '}
          <button type="button" className={classes.inl} onClick={() => goTab('topup')}>
            Chọn gói credit
          </button>
        </Banner>
      ) : null}

      {showSuccess ? (
        <Banner
          tone="success"
          title={`Đã cộng ${formatNumber(succeeded.credits)} credit`}
          onClose={() => setSuccessClosed(succeeded.id)}
        >
          Số dư mới của bạn là {formatNumber(succeeded.balance_after ?? bal.balance)} credit.
        </Banner>
      ) : null}

      {showFail ? (
        <Banner tone="danger" title="Thanh toán chưa thành công">
          Bạn chưa bị trừ tiền, số dư vẫn là {formatNumber(bal.balance)} credit.{' '}
          <button type="button" className={classes.inl} onClick={() => goTab('topup')}>
            Thử lại hoặc chọn cách thanh toán khác
          </button>
        </Banner>
      ) : null}

      <div
        role="tablist"
        aria-label="Credit và thanh toán"
        className={`${classes.tabs} ${classes.pageTabs} ${classes.fadeUp}`}
        style={{ animationDelay: 'calc(var(--vd-motion-k) * 60ms)' }}
      >
        <span
          aria-hidden="true"
          className={classes.indicator}
          style={{ width: `calc((100% - 10px) / ${TABS.length})`, transform: `translateX(${tabIndex * 100}%)` }}
        />
        {TABS.map((key) => (
          <button
            key={key}
            ref={(el) => {
              tabRefs.current[key] = el;
            }}
            type="button"
            role="tab"
            id={`credits-tab-${key}`}
            aria-selected={key === tab}
            aria-controls={`credits-panel-${key}`}
            tabIndex={key === tab ? 0 : -1}
            className={classes.tabBtn}
            onClick={() => goTab(key)}
            onKeyDown={onTabKey}
          >
            {TAB_LABELS[key]}
            {key === 'history' && ledger.data ? <span className={classes.cnt}>{ledger.data.total}</span> : null}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`credits-panel-${tab}`} aria-labelledby={`credits-tab-${tab}`} className={classes.stack}>
        {tab === 'balance' ? (
          <BalanceTab
            balance={bal}
            shownBalance={shownBalance}
            gain={gain}
            summary={summary}
            recentJobs={recentJobs}
            capabilities={caps.data}
            topupPrimary={step === 'pick'}
            onTopup={() => goTab('topup')}
          />
        ) : null}

        {tab === 'topup' ? (
          <TopupTab
            packs={packs.data}
            packsLoading={packs.isPending}
            packsError={packs.error}
            onRetryPacks={() => void packs.refetch()}
            checkout={checkout}
            balance={bal.balance}
            shownBalance={shownBalance}
            gain={gain}
            reference={reference}
            invoice={invoice}
          />
        ) : null}

        {tab === 'history' ? (
          <HistoryTab
            summary={summary}
            balance={bal.balance}
            held={bal.held}
            freshIds={checkout.freshLedgerIds}
            invoice={invoice}
          />
        ) : null}
      </div>
    </PageContainer>
  );
}
