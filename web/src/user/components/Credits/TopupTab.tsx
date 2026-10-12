import { Anchor, Button, Progress } from '@mantine/core';
import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

import type { PacksResponse, PaymentMethod } from '@/api/billing';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconAlertCircle, IconCheck, IconCheckCircle, IconChevronRight, IconDownload, IconInfo, IconLock, IconWarning } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { ToneBadge } from '@/shared/components/ToneBadge';
import { formatDateTime, formatMoney, formatNumber } from '@/shared/format';
import { useNow } from '@/shared/hooks/useNow';
import { paths } from '@/shared/routes';

import { IconCard, IconQr, IconReceipt, IconWallet } from './creditIcons';
import classes from './Credits.module.css';
import {
  CHECKOUT_STEP_LABELS,
  checkoutMarks,
  creditsForDuration,
  illustrativeQr,
  METHOD_META,
  methodLabel,
  packMinutesLabel,
  panelTitle,
  payHowto,
  perCreditLabel,
  STEP_MARK_SR,
} from './creditsLogic';
import type { Checkout } from './useCheckout';
import type { InvoiceDownloadState } from './useInvoiceDownload';

const METHOD_ICON: Record<PaymentMethod, ReactNode> = {
  bank_qr: <IconQr />,
  e_wallet: <IconWallet />,
  card: <IconCard />,
};

const SIM_NOTE = 'Thanh toán thử: đây là bản mẫu, không có tiền thật được chuyển.';

export interface TopupTabProps {
  packs: PacksResponse | undefined;
  packsLoading: boolean;
  packsError: unknown;
  onRetryPacks: () => void;
  checkout: Checkout;
  balance: number;
  /** Video để quy đổi "Khoảng N video như …" (video gần đây dài nhất của bạn). */
  reference: { title: string; duration: number } | null;
  invoice: InvoiceDownloadState;
}

function SimNote() {
  return (
    <p className={classes.simNote}>
      <IconInfo size={16} />
      <span>{SIM_NOTE}</span>
    </p>
  );
}

/** Tab "Nạp credit": 4 bước Chọn gói, Chọn cách thanh toán, Thanh toán (thử), Xong. */
export function TopupTab({
  packs,
  packsLoading,
  packsError,
  onRetryPacks,
  checkout,
  balance,
  reference,
  invoice,
}: TopupTabProps) {
  const [copied, setCopied] = useState(false);
  const step = checkout.step;
  const pack = checkout.pack;
  const order = checkout.order;
  const now = useNow(150, step === 'checking');
  const marks = checkoutMarks(step);
  const cpm = packs?.pricing.credits_per_minute ?? 1;
  const inOrder = pack !== null && (step === 'method' || step === 'pay' || step === 'checking' || step === 'failed');
  const showPacks = step === 'pick' || (step !== 'done' && !pack);
  const price = pack ? formatMoney(pack.price_vnd) : '';
  const methods = packs?.methods ?? (['bank_qr', 'e_wallet', 'card'] as const);
  const refCost = reference ? creditsForDuration(reference.duration, cpm) : 0;

  const copyNote = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  let main: ReactNode = null;
  if (step === 'pick' || (step !== 'done' && !pack)) {
    main = (
      <>
        <div className={classes.emptyPick}>
          <span aria-hidden="true" className={classes.emptyIcon}>
            <IconReceipt size={24} />
          </span>
          <span className={classes.orderName}>Bạn chưa chọn gói nào</span>
          <span className={classes.muted13}>
            Chọn một gói credit để bắt đầu. Bạn sẽ xem lại số tiền trước khi thanh toán.
          </span>
        </div>
        <h4 className={classes.subHeading}>Bạn có thể thanh toán bằng</h4>
        <ul className={classes.methodList}>
          {methods.map((m) => (
            <li key={m} className={classes.methodItem}>
              <span aria-hidden="true" className={classes.methodIcon}>
                {METHOD_ICON[m]}
              </span>
              <span>
                <span className={classes.methodTitle}>{METHOD_META[m].label}</span>
                <span className={classes.methodDesc}>{METHOD_META[m].desc}</span>
              </span>
            </li>
          ))}
        </ul>
      </>
    );
  } else if (step === 'method' && pack) {
    main = (
      <>
        <h4 id="method-label" className={classes.payTitle}>
          Chọn cách thanh toán
        </h4>
        <div role="group" aria-labelledby="method-label" className={`${classes.methodGrid} ${classes.mt12}`}>
          {methods.map((m) => (
            <button
              key={m}
              type="button"
              className={classes.methodOpt}
              aria-pressed={checkout.method === m}
              onClick={() => checkout.pickMethod(m)}
            >
              <span aria-hidden="true" className={classes.radio} />
              <span>
                <span className={classes.methodTitle}>{METHOD_META[m].label}</span>
                <span className={classes.methodDesc}>{METHOD_META[m].desc}</span>
              </span>
            </button>
          ))}
        </div>
        <Button
          fullWidth
          className={classes.mt16}
          rightSection={<IconChevronRight size={18} />}
          loading={checkout.working}
          onClick={() => void checkout.toPay()}
        >
          Tiếp tục thanh toán {price}
        </Button>
        <SimNote />
      </>
    );
  } else if (step === 'pay' && pack && order) {
    const isCard = order.method === 'card';
    const redirect = order.next_action?.type === 'redirect' ? order.next_action.redirect_url : null;
    const transferNote = order.method === 'bank_qr' ? (order.next_action?.transfer_note ?? null) : null;
    const amount = formatMoney(order.amount_vnd);
    const validMinutes = Math.max(1, Math.round((Date.parse(order.expires_at) - Date.parse(order.created_at)) / 60000));
    main = (
      <>
        <div className={classes.payHead}>
          <h4 className={classes.payTitle}>{methodLabel(order.method)}</h4>
          <span className={classes.muted13}>{isCard ? 'Bảo mật qua đơn vị thanh toán' : 'Quét bằng điện thoại'}</span>
        </div>
        {isCard || redirect ? (
          <div className={classes.cardSim}>
            <span aria-hidden="true" className={classes.cardSimIcon}>
              <IconLock size={20} />
            </span>
            <span>
              <span className={classes.orderName}>Trang nhập thẻ (bản mẫu)</span>
              <span className={classes.block}>
                Khi dùng thật, bạn nhập thông tin thẻ trên trang bảo mật của đơn vị thanh toán. Ứng dụng không lưu số thẻ
                của bạn.
              </span>
              {redirect ? (
                <Anchor href={redirect} target="_blank" rel="noopener noreferrer">
                  Mở trang thanh toán
                </Anchor>
              ) : (
                <span className={`${classes.block} ${classes.muted13}`}>
                  Bản mẫu này không có ô nhập thẻ. Bạn bấm nút bên dưới để xem kết quả.
                </span>
              )}
            </span>
          </div>
        ) : (
          <div className={classes.qrBox}>
            <div className={classes.qrCol}>
              <div
                role="img"
                aria-label={`Mã QR minh hoạ để thanh toán ${amount} cho đơn ${order.code}`}
                className={classes.qrFrame}
              >
                <div className={classes.qrGrid}>
                  {illustrativeQr(order.next_action?.qr_payload ?? order.code).map((on, i) => (
                    <span key={i} className={classes.qrCell} data-on={on || undefined} />
                  ))}
                </div>
              </div>
              <span className={classes.qrCaption}>Mã QR minh hoạ · có hiệu lực trong {validMinutes} phút</span>
            </div>
            <div className={classes.payInfo}>
              <dl className={classes.payRows}>
                <div className={classes.payRow}>
                  <dt>Số tiền</dt>
                  <dd>{amount}</dd>
                </div>
                {transferNote ? (
                  <div className={classes.payRow}>
                    <dt>Nội dung chuyển khoản</dt>
                    <dd>
                      {transferNote}
                      <Button
                        variant="default"
                        size="xs"
                        h={36}
                        aria-label={
                          copied
                            ? `Đã sao chép nội dung chuyển khoản ${transferNote}`
                            : `Sao chép nội dung chuyển khoản ${transferNote}`
                        }
                        onClick={() => void copyNote(transferNote)}
                      >
                        {copied ? 'Đã sao chép' : 'Sao chép'}
                      </Button>
                    </dd>
                  </div>
                ) : null}
                <div className={classes.payRow}>
                  <dt>Mã đơn hàng</dt>
                  <dd>{order.code}</dd>
                </div>
              </dl>
              <ol className={classes.howto}>
                {payHowto(order.method, amount, transferNote).map((t) => (
                  <li key={t}>{t}</li>
                ))}
              </ol>
            </div>
          </div>
        )}
        <div className={classes.payButtons}>
          <Button className={classes.grow2} onClick={() => void checkout.confirm('succeeded')}>
            {isCard ? `Thanh toán thử ${amount}` : 'Tôi đã thanh toán'}
          </Button>
          <Button variant="default" className={classes.grow1} onClick={checkout.backToMethod}>
            Đổi cách thanh toán
          </Button>
        </div>
        <Button variant="subtle" size="sm" className={classes.mt12} onClick={() => void checkout.confirm('failed')}>
          Giả lập thanh toán thất bại
        </Button>
        <SimNote />
      </>
    );
  } else if (step === 'checking' && pack) {
    const pct = Math.min(96, 8 + Math.round(((now - (checkout.checkingSince ?? now)) / 160) * 12));
    main = (
      <div role="status" className={classes.checking}>
        <div className={classes.checkingHead}>
          <span className={classes.orderName}>Đang chờ xác nhận thanh toán</span>
          <span className={`${classes.muted13} vd-num`}>{pct}%</span>
        </div>
        <Progress size={10} value={pct} aria-label="Đang xác nhận thanh toán" />
      </div>
    );
  } else if (step === 'failed' && pack) {
    main = (
      <section role="alert" aria-labelledby="pay-err-title" className={classes.card}>
        <div className={classes.doneHead}>
          <span aria-hidden="true" className={`${classes.doneIcon} ${classes.dangerIcon}`}>
            <IconWarning size={20} />
          </span>
          <div>
            <h4 id="pay-err-title" className={classes.cardTitle}>
              Thanh toán chưa thành công
            </h4>
            <p className={classes.line}>
              Ngân hàng chưa xác nhận khoản thanh toán. Bạn chưa bị trừ tiền, hãy thử lại hoặc chọn cách khác.
            </p>
            <p className={classes.subLine}>
              {pack.name} · {formatMoney(pack.price_vnd)}. Số dư của bạn vẫn là {formatNumber(balance)} credit.
            </p>
            <div className={classes.payButtons}>
              <Button loading={checkout.working} onClick={() => void checkout.retry()}>
                Thử lại
              </Button>
              <Button variant="default" onClick={checkout.backToMethod}>
                Chọn cách thanh toán khác
              </Button>
            </div>
          </div>
        </div>
      </section>
    );
  } else if (step === 'done' && checkout.succeeded) {
    const done = checkout.succeeded;
    const dlMsg = invoice.message?.where === 'panel' ? invoice.message : null;
    const rows: [string, string][] = [
      ['Gói', `${done.pack.name} · ${formatNumber(done.credits)} credit`],
      ['Số tiền', formatMoney(done.amount_vnd)],
      ['Cách thanh toán', methodLabel(done.method)],
      ['Mã đơn hàng', done.code],
      ['Hoá đơn', done.invoice_no ?? '—'],
      ['Thời gian', done.paid_at ? formatDateTime(done.paid_at) : '—'],
    ];
    main = (
      <>
        <div role="status" className={classes.doneHead}>
          <span aria-hidden="true" className={classes.doneIcon}>
            <IconCheckCircle size={22} />
          </span>
          <span>
            <span className={classes.doneTitle}>Đã cộng {formatNumber(done.credits)} credit</span>
            <span className={classes.block}>
              Số dư mới của bạn là {formatNumber(done.balance_after ?? balance)} credit. Bạn tải hoá đơn minh hoạ bên dưới.
            </span>
          </span>
        </div>
        <dl className={classes.doneRows}>
          {rows.map(([label, value]) => (
            <div key={label} className={classes.doneRow}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <Button component={Link} to={paths.jobs} fullWidth className={classes.mt16}>
          Về Dự án của tôi
        </Button>
        <div className={classes.doneActions}>
          <Button
            variant="default"
            className={classes.grow1}
            leftSection={<IconDownload size={18} />}
            aria-label={done.invoice_no ? `Tải hoá đơn ${done.invoice_no}` : 'Tải hoá đơn'}
            loading={invoice.busyOrderId === done.id}
            onClick={() => void invoice.download(done.id, 'panel')}
          >
            Tải hoá đơn
          </Button>
          <Button variant="subtle" className={classes.grow1} onClick={checkout.newOrder}>
            Mua thêm gói khác
          </Button>
        </div>
        {dlMsg ? (
          <p role="status" className={dlMsg.ok ? classes.okMsg : classes.errMsg}>
            {dlMsg.text}
          </p>
        ) : null}
      </>
    );
  }

  return (
    <section aria-labelledby="topup-title" className={classes.card}>
      <h2 id="topup-title" className={classes.cardTitle}>
        Nạp thêm credit
      </h2>

      <ol aria-label="Các bước nạp credit" className={classes.steps}>
        {CHECKOUT_STEP_LABELS.map((label, i) => {
          const mark = marks[i] ?? 'todo';
          return (
            <li key={label} className={classes.stepItem} data-mark={mark} aria-current={mark === 'current' || mark === 'failed' ? 'step' : undefined}>
              <span aria-hidden="true" className={classes.stepBar} />
              <span className={classes.stepLabelRow}>
                <span aria-hidden="true" className={classes.stepDot}>
                  {mark === 'done' ? <IconCheck size={14} strokeWidth={2.5} /> : mark === 'failed' ? '!' : i + 1}
                </span>
                <span className={classes.stepLabel}>
                  {label}
                  <span className="vd-sr-only">{STEP_MARK_SR[mark]}</span>
                </span>
              </span>
            </li>
          );
        })}
      </ol>

      {checkout.error ? (
        <Notice
          tone="danger"
          role="alert"
          icon={<IconAlertCircle size={20} />}
          title={checkout.error.title}
          className={classes.mt16}
        >
          {checkout.error.text}
        </Notice>
      ) : null}

      <div className={classes.topupLayout}>
        {showPacks ? (
          <div className={classes.packsCol}>
            {packsLoading && !packs ? <LoadingState label="Đang tải các gói credit…" /> : null}
            {packsError && !packs ? <ErrorState error={packsError} onRetry={onRetryPacks} /> : null}
            {packs ? (
              <div role="group" aria-label="Các gói credit" className={classes.packs}>
                {packs.packs.map((p) => {
                  const selected = inOrder && pack.id === p.id;
                  return (
                    <div key={p.id} className={classes.pack} data-selected={selected || undefined}>
                      <div className={classes.packHead}>
                        <h3 className={classes.packName}>{p.name}</h3>
                        {p.badge ? <ToneBadge tone="success">{p.badge}</ToneBadge> : null}
                      </div>
                      <div className={classes.packCredits}>
                        <span className={classes.packNum}>{formatNumber(p.credits)}</span>
                        <span className={classes.packUnit}>credit</span>
                      </div>
                      <div className={classes.packPrice}>{formatMoney(p.price_vnd)}</div>
                      <div className={classes.muted13}>
                        {perCreditLabel(p.price_vnd, p.credits)} · {packMinutesLabel(p.credits, cpm)}
                      </div>
                      {reference && refCost > 0 ? (
                        <div className={classes.muted13}>
                          Khoảng {Math.floor(p.credits / refCost)} video như “{reference.title}”
                        </div>
                      ) : null}
                      <Button
                        variant={selected ? 'light' : 'outline'}
                        fullWidth
                        className={classes.packBtn}
                        aria-pressed={selected}
                        disabled={step === 'checking'}
                        onClick={() => checkout.pickPack(p)}
                      >
                        {selected ? 'Đã chọn' : 'Chọn gói này'}
                        <span className="vd-sr-only">: {p.name}</span>
                      </Button>
                    </div>
                  );
                })}
              </div>
            ) : null}
            <p aria-live="polite" className={classes.packNote}>
              {inOrder
                ? `Bạn đã chọn ${pack.name} (${formatNumber(pack.credits)} credit, ${formatMoney(pack.price_vnd)}).`
                : 'Gói càng lớn, mỗi credit càng rẻ. Credit dùng được cho mọi video và không hết hạn.'}
            </p>
          </div>
        ) : null}

        <div id="don-nap" className={classes.orderPanel}>
          <h3 className={classes.panelTitle}>{panelTitle(step)}</h3>
          <div className={classes.orderRow}>
            {inOrder ? (
              <div className={classes.orderSummaryCol}>
                <div className={classes.orderBox}>
                  <div className={classes.orderHead}>
                    <span>
                      <span className={classes.orderName}>{pack.name}</span>
                      <span className={`${classes.block} ${classes.muted13}`}>
                        {formatNumber(pack.credits)} credit · {packMinutesLabel(pack.credits, cpm)}
                      </span>
                    </span>
                    <span className={classes.orderPrice}>{formatMoney(pack.price_vnd)}</span>
                  </div>
                  <div className={classes.orderAfter}>
                    <span className={classes.muted13}>Số dư sau khi nạp</span>
                    <span className={`${classes.orderName} vd-num`}>{formatNumber(balance + pack.credits)} credit</span>
                  </div>
                  {step === 'method' || step === 'pay' ? (
                    <Button variant="subtle" size="sm" className={classes.mt12} onClick={checkout.changePack}>
                      Đổi gói khác
                    </Button>
                  ) : null}
                </div>
              </div>
            ) : null}
            <div className={classes.orderMainCol}>{main}</div>
          </div>
        </div>
      </div>
    </section>
  );
}
