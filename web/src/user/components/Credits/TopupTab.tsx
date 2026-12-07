import { useState, type CSSProperties, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

import type { PacksResponse, PaymentMethod } from '@/api/billing';
import { IconAlertCircle, IconChevronRight, IconCredit, IconDownload, IconInfo, IconLock, IconWarning } from '@/shared/components/icons';
import { formatDateTime, formatMoney, formatNumber } from '@/shared/format';
import { useNow } from '@/shared/hooks/useNow';
import { paths } from '@/shared/routes';

import { IconCard, IconQr, IconReceipt, IconTick, IconWallet } from './creditIcons';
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
import { Banner, LoadError, Spinner } from './CreditsUi';
import type { Checkout } from './useCheckout';
import type { InvoiceDownloadState } from './useInvoiceDownload';

const METHOD_ICON: Record<PaymentMethod, ReactNode> = {
  bank_qr: <IconQr size={22} strokeWidth={1.9} />,
  e_wallet: <IconWallet size={22} strokeWidth={1.9} />,
  card: <IconCard size={22} strokeWidth={1.9} />,
};

const SIM_NOTE = 'Thanh toán thử: đây là bản mẫu, không có tiền thật được chuyển.';

const delay = (ms: number): CSSProperties => ({ animationDelay: `calc(var(--vd-motion-k) * ${ms}ms)` });

const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(' ');

export interface TopupTabProps {
  packs: PacksResponse | undefined;
  packsLoading: boolean;
  packsError: unknown;
  onRetryPacks: () => void;
  checkout: Checkout;
  balance: number;
  /** Số dư đang hiện (đếm lên sau khi nạp). */
  shownBalance: number;
  /** Số credit vừa nạp: hiện "+N credit" bay lên ở màn "Xong"; 0 khi không có. */
  gain: number;
  /** Video để quy đổi "Khoảng N video như …" (video gần đây dài nhất của bạn). */
  reference: { title: string; duration: number } | null;
  invoice: InvoiceDownloadState;
}

function SimNote() {
  return (
    <p className={classes.simNote}>
      <IconInfo size={18} strokeWidth={2} />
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
  shownBalance,
  gain,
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
  /** Thanh toán thật (SePay, docs/adr/1029): không có nhãn và nút giả lập. */
  const simulated = packs?.simulated ?? true;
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
      <div className={`${classes.flow} ${classes.fadeUp}`}>
        <div className={classes.empty}>
          <span aria-hidden="true" className={classes.eico}>
            <IconReceipt size={26} strokeWidth={1.9} />
          </span>
          <strong>Bạn chưa chọn gói nào</strong>
          <span className={classes.hint}>
            Chọn một gói credit để bắt đầu. Bạn sẽ xem lại số tiền trước khi thanh toán.
          </span>
        </div>
        <h4 className={classes.subHeading}>Bạn có thể thanh toán bằng</h4>
        <ul className={classes.mlist}>
          {methods.map((m) => (
            <li key={m}>
              <span aria-hidden="true" className={classes.mico}>
                {METHOD_ICON[m]}
              </span>
              <span>
                <span className={classes.mt}>{METHOD_META[m].label}</span>
                <span className={classes.md}>{METHOD_META[m].desc}</span>
              </span>
            </li>
          ))}
        </ul>
      </div>
    );
  } else if (step === 'method' && pack) {
    main = (
      <div className={`${classes.flow} ${classes.fadeUp}`}>
        <h4 id="method-label" className={classes.stepTitle}>
          Chọn cách thanh toán
        </h4>
        <div role="group" aria-labelledby="method-label" className={classes.mgrid}>
          {methods.map((m) => (
            <button
              key={m}
              type="button"
              className={classes.mopt}
              aria-pressed={checkout.method === m}
              onClick={() => checkout.pickMethod(m)}
            >
              <span aria-hidden="true" className={classes.radio} />
              <span>
                <span className={classes.mt}>{METHOD_META[m].label}</span>
                <span className={classes.md}>{METHOD_META[m].desc}</span>
              </span>
            </button>
          ))}
        </div>
        <button
          type="button"
          className={cx(classes.btn, classes.btnFull)}
          disabled={checkout.working}
          aria-busy={checkout.working || undefined}
          onClick={() => void checkout.toPay()}
        >
          {checkout.working ? <Spinner onBrand /> : null}
          Tiếp tục thanh toán {price}
          <IconChevronRight size={20} strokeWidth={2.6} />
        </button>
        {simulated ? <SimNote /> : null}
      </div>
    );
  } else if (step === 'pay' && pack && order) {
    const isCard = order.method === 'card';
    const real = order.provider === 'sepay';
    const action = order.next_action;
    const qrImage = action?.qr_image_url ?? null;
    const redirect = order.next_action?.type === 'redirect' ? order.next_action.redirect_url : null;
    const transferNote = order.method === 'bank_qr' ? (order.next_action?.transfer_note ?? null) : null;
    const amount = formatMoney(order.amount_vnd);
    const validMinutes = Math.max(1, Math.round((Date.parse(order.expires_at) - Date.parse(order.created_at)) / 60000));
    main = (
      <div className={`${classes.flow} ${classes.fadeUp}`}>
        <div className={classes.payHead}>
          <h4 className={classes.stepTitle}>{methodLabel(order.method)}</h4>
          <span className={classes.hint}>{isCard ? 'Bảo mật qua đơn vị thanh toán' : 'Quét bằng điện thoại'}</span>
        </div>
        {isCard || redirect ? (
          <div className={classes.cardSim}>
            <span aria-hidden="true" className={classes.mico}>
              <IconLock size={22} strokeWidth={1.9} />
            </span>
            <span className={classes.cardSimBody}>
              <strong>Trang nhập thẻ (bản mẫu)</strong>
              <span>
                Khi dùng thật, bạn nhập thông tin thẻ trên trang bảo mật của đơn vị thanh toán. Ứng dụng không lưu số thẻ
                của bạn.
              </span>
              {redirect ? (
                <a className={classes.link} href={redirect} target="_blank" rel="noopener noreferrer">
                  Mở trang thanh toán
                </a>
              ) : (
                <span className={classes.hint}>Bản mẫu này không có ô nhập thẻ. Bạn bấm nút bên dưới để xem kết quả.</span>
              )}
            </span>
          </div>
        ) : (
          <div className={classes.qrbox}>
            <div className={classes.qrcol}>
              {qrImage ? (
                <div className={cx(classes.qrframe, classes.pop)}>
                  <img
                    className={classes.qrimg}
                    src={qrImage}
                    alt={`Mã VietQR chuyển khoản ${amount} cho đơn ${order.code}`}
                    width={220}
                    height={220}
                  />
                </div>
              ) : (
                <div
                  role="img"
                  aria-label={`Mã QR minh hoạ để thanh toán ${amount} cho đơn ${order.code}`}
                  className={cx(classes.qrframe, classes.pop)}
                >
                  <div className={classes.qrgrid}>
                    {illustrativeQr(action?.qr_payload ?? order.code).map((on, i) => (
                      <span key={i} className={classes.qrCell} data-on={on || undefined} />
                    ))}
                  </div>
                  <span aria-hidden="true" className={classes.scan} />
                </div>
              )}
              <span className={classes.qrcap}>
                {real
                  ? `Mã VietQR · quét bằng ứng dụng ngân hàng · đơn giữ trong ${validMinutes} phút`
                  : `Mã QR minh hoạ · có hiệu lực trong ${validMinutes} phút`}
              </span>
            </div>
            <div className={classes.pinfo}>
              <dl className={classes.prows}>
                <div>
                  <dt>Số tiền</dt>
                  <dd className={classes.amount}>{amount}</dd>
                </div>
                {transferNote ? (
                  <div>
                    <dt>Nội dung chuyển khoản</dt>
                    <dd>
                      <span className={classes.mono}>{transferNote}</span>
                      <button
                        type="button"
                        className={cx(classes.btn2, classes.btn2Xs)}
                        aria-label={
                          copied
                            ? `Đã sao chép nội dung chuyển khoản ${transferNote}`
                            : `Sao chép nội dung chuyển khoản ${transferNote}`
                        }
                        onClick={() => void copyNote(transferNote)}
                      >
                        {copied ? <IconTick size={16} className={cx(classes.tick, classes.copyTick)} /> : null}
                        {copied ? 'Đã sao chép' : 'Sao chép'}
                      </button>
                    </dd>
                  </div>
                ) : null}
                {real && action?.bank_name ? (
                  <div>
                    <dt>Ngân hàng</dt>
                    <dd>{action.bank_name}</dd>
                  </div>
                ) : null}
                {real && action?.account_number ? (
                  <div>
                    <dt>Số tài khoản</dt>
                    <dd className={classes.mono}>{action.account_number}</dd>
                  </div>
                ) : null}
                {real && action?.account_name ? (
                  <div>
                    <dt>Chủ tài khoản</dt>
                    <dd>{action.account_name}</dd>
                  </div>
                ) : null}
                <div>
                  <dt>Mã đơn hàng</dt>
                  <dd className={classes.mono}>{order.code}</dd>
                </div>
              </dl>
              <ol className={classes.howto}>
                {payHowto(order.method, amount, transferNote, real).map((t) => (
                  <li key={t}>{t}</li>
                ))}
              </ol>
            </div>
          </div>
        )}
        {real ? (
          <>
            <p role="status" className={classes.waitBank}>
              <Spinner />
              <span>Đang chờ ngân hàng báo tiền về. Bạn cứ để trang này mở, credit sẽ tự được cộng.</span>
            </p>
            <div>
              <button type="button" className={cx(classes.link, classes.linkMuted)} onClick={checkout.changePack}>
                Chọn gói khác
              </button>
            </div>
          </>
        ) : (
          <>
            <div className={classes.pbtns}>
              <button
                type="button"
                className={cx(classes.btn, classes.btnSm, classes.grow2)}
                onClick={() => void checkout.confirm('succeeded')}
              >
                {isCard ? `Thanh toán thử ${amount}` : 'Tôi đã thanh toán'}
              </button>
              <button type="button" className={classes.btn2} onClick={checkout.backToMethod}>
                Đổi cách thanh toán
              </button>
            </div>
            <div>
              <button
                type="button"
                className={cx(classes.link, classes.linkMuted)}
                onClick={() => void checkout.confirm('failed')}
              >
                Giả lập thanh toán thất bại
              </button>
            </div>
            <SimNote />
          </>
        )}
      </div>
    );
  } else if (step === 'checking' && pack) {
    const pct = Math.min(96, 8 + Math.round(((now - (checkout.checkingSince ?? now)) / 160) * 12));
    main = (
      <div role="status" className={cx(classes.checking, classes.fadeUp)}>
        <div className={classes.checkHead}>
          <Spinner size="lg" />
          <strong>Đang chờ xác nhận thanh toán</strong>
          <span className={cx(classes.hint, classes.checkPct)}>{pct}%</span>
        </div>
        <div
          className={classes.prog}
          role="progressbar"
          aria-label="Đang xác nhận thanh toán"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
        >
          <div className={classes.pfill} style={{ width: `${pct}%` }} />
        </div>
      </div>
    );
  } else if (step === 'failed' && pack) {
    main = (
      <section role="alert" aria-labelledby="pay-err-title" className={cx(classes.failed, classes.shake)}>
        <span aria-hidden="true" className={classes.errIco}>
          <IconWarning size={24} strokeWidth={2} />
        </span>
        <div className={classes.failedBody}>
          <h4 id="pay-err-title">Thanh toán chưa thành công</h4>
          <p>Ngân hàng chưa xác nhận khoản thanh toán. Bạn chưa bị trừ tiền, hãy thử lại hoặc chọn cách khác.</p>
          <p className={classes.hint}>
            {pack.name} · {formatMoney(pack.price_vnd)}. Số dư của bạn vẫn là {formatNumber(balance)} credit.
          </p>
          <div className={classes.pbtns}>
            <button
              type="button"
              className={cx(classes.btn, classes.btnSm)}
              disabled={checkout.working}
              aria-busy={checkout.working || undefined}
              onClick={() => void checkout.retry()}
            >
              {checkout.working ? <Spinner onBrand /> : null}
              Thử lại
            </button>
            <button type="button" className={classes.btn2} onClick={checkout.backToMethod}>
              Chọn cách thanh toán khác
            </button>
          </div>
        </div>
      </section>
    );
  } else if (step === 'done' && checkout.succeeded) {
    const done = checkout.succeeded;
    const dlMsg = invoice.message?.where === 'panel' ? invoice.message : null;
    const busy = invoice.busyOrderId === done.id;
    const rows: [string, string][] = [
      ['Gói', `${done.pack.name} · ${formatNumber(done.credits)} credit`],
      ['Số tiền', formatMoney(done.amount_vnd)],
      ['Cách thanh toán', methodLabel(done.method)],
      ['Mã đơn hàng', done.code],
      ['Hoá đơn', done.invoice_no ?? '—'],
      ['Thời gian', done.paid_at ? formatDateTime(done.paid_at) : '—'],
    ];
    main = (
      <div className={cx(classes.done, classes.fadeUp)}>
        <div className={classes.doneHead}>
          <span aria-hidden="true" className={cx(classes.doneIco, classes.pop)}>
            <IconTick size={30} strokeWidth={2.8} className={classes.tick} />
            {gain > 0 ? <span className={cx(classes.gain, classes.doneGain)}>+{formatNumber(gain)} credit</span> : null}
          </span>
          <span className={classes.minw0}>
            <span role="status" className={classes.dtitle}>
              Đã cộng {formatNumber(done.credits)} credit
            </span>
            <span className={classes.block}>
              Số dư mới của bạn là{' '}
              <strong className={cx(classes.dnum, gain > 0 && classes.bump)}>{formatNumber(shownBalance)}</strong> credit.
              {done.provider === 'sepay' ? 'Bạn tải biên nhận bên dưới.' : 'Bạn tải hoá đơn minh hoạ bên dưới.'}
            </span>
          </span>
        </div>
        <dl className={classes.drows}>
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <Link to={paths.jobs} className={cx(classes.btn, classes.btnFull)}>
          Về Dự án của tôi
        </Link>
        <div className={classes.pbtns}>
          <button
            type="button"
            className={classes.btn2}
            aria-label={done.invoice_no ? `Tải hoá đơn ${done.invoice_no}` : 'Tải hoá đơn'}
            disabled={busy}
            aria-busy={busy || undefined}
            onClick={() => void invoice.download(done.id, 'panel')}
          >
            {busy ? <Spinner /> : <IconDownload size={18} strokeWidth={2.2} />}
            Tải hoá đơn
          </button>
          <button type="button" className={cx(classes.link, classes.linkCenter)} onClick={checkout.newOrder}>
            Mua thêm gói khác
          </button>
        </div>
        {dlMsg ? (
          <p role="status" className={dlMsg.ok ? classes.msgOk : classes.msgErr}>
            {dlMsg.text}
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <section
      aria-labelledby="topup-title"
      className={cx(classes.card, classes.sectionCard, classes.fadeUp)}
      style={delay(120)}
    >
      <div className={classes.sectionHead}>
        <h2 id="topup-title" className={classes.sectionTitle}>
          Nạp thêm credit
        </h2>
        {simulated ? (
          <span className={classes.badge} data-tone="warning">
            <IconInfo size={16} strokeWidth={2.2} />
            Thanh toán thử
          </span>
        ) : null}
      </div>

      <ol aria-label="Các bước nạp credit" className={classes.steps}>
        {CHECKOUT_STEP_LABELS.map((label, i) => {
          const mark = marks[i] ?? 'todo';
          return (
            <li
              key={label}
              className={classes.step}
              data-mark={mark}
              aria-current={mark === 'current' || mark === 'failed' ? 'step' : undefined}
            >
              <span aria-hidden="true" className={classes.sbar} />
              <span className={classes.srow}>
                <span aria-hidden="true" className={classes.sdot}>
                  {mark === 'done' ? (
                    <IconTick size={16} className={classes.tick} />
                  ) : mark === 'failed' ? (
                    '!'
                  ) : (
                    i + 1
                  )}
                </span>
                <span>
                  {label}
                  <span className="vd-sr-only">{STEP_MARK_SR[mark]}</span>
                </span>
              </span>
            </li>
          );
        })}
      </ol>

      {checkout.error ? (
        <Banner tone="danger" role="alert" icon={<IconAlertCircle size={24} strokeWidth={2} />} title={checkout.error.title}>
          {checkout.error.text}
        </Banner>
      ) : null}

      <div className={classes.tlay}>
        {showPacks ? (
          <div className={classes.pcol}>
            {packsLoading && !packs ? (
              <div role="status" aria-busy="true" className={classes.flow}>
                <p className={classes.loadRow}>
                  <Spinner />
                  Đang tải các gói credit…
                </p>
                <div className={classes.packs}>
                  <span className={cx(classes.packsSkel, 'vd-skeleton')} />
                  <span className={cx(classes.packsSkel, 'vd-skeleton')} />
                  <span className={cx(classes.packsSkel, 'vd-skeleton')} />
                </div>
              </div>
            ) : null}
            {packsError && !packs ? <LoadError error={packsError} onRetry={onRetryPacks} /> : null}
            {packs ? (
              <div role="group" aria-label="Các gói credit" className={classes.packs}>
                {packs.packs.map((p, i) => {
                  const selected = inOrder && pack.id === p.id;
                  return (
                    <div
                      key={p.id}
                      className={cx(classes.pack, classes.fadeUp)}
                      style={delay(160 + i * 80)}
                      data-selected={selected || undefined}
                    >
                      <div className={classes.packHead}>
                        <span aria-hidden="true" className={classes.coins}>
                          <IconCredit size={26} strokeWidth={1.9} />
                        </span>
                        {p.badge ? (
                          <span className={classes.badge} data-tone="success">
                            {p.badge}
                          </span>
                        ) : null}
                      </div>
                      <h3 className={classes.pname}>{p.name}</h3>
                      <div className={classes.pcredits}>
                        <span className={classes.pnum}>{formatNumber(p.credits)}</span>
                        <span className={classes.punit}>credit</span>
                      </div>
                      <div className={classes.pprice}>{formatMoney(p.price_vnd)}</div>
                      <div className={classes.hint}>
                        {perCreditLabel(p.price_vnd, p.credits)} · {packMinutesLabel(p.credits, cpm)}
                      </div>
                      {reference && refCost > 0 ? (
                        <div className={classes.hint}>
                          Khoảng {Math.floor(p.credits / refCost)} video như “{reference.title}”
                        </div>
                      ) : null}
                      <button
                        type="button"
                        className={cx(selected ? cx(classes.btn, classes.btnSm) : classes.btn2, classes.packBtn)}
                        aria-pressed={selected}
                        disabled={step === 'checking'}
                        onClick={() => checkout.pickPack(p)}
                      >
                        {selected ? 'Đã chọn' : 'Chọn gói này'}
                        <span className="vd-sr-only">: {p.name}</span>
                      </button>
                    </div>
                  );
                })}
              </div>
            ) : null}
            <p aria-live="polite" className={cx(classes.hint, classes.packNote)}>
              {inOrder
                ? `Bạn đã chọn ${pack.name} (${formatNumber(pack.credits)} credit, ${formatMoney(pack.price_vnd)}).`
                : 'Gói càng lớn, mỗi credit càng rẻ. Credit dùng được cho mọi video và không hết hạn.'}
            </p>
          </div>
        ) : null}

        <div id="don-nap" className={classes.panel}>
          <h3 className={classes.ptitle}>{panelTitle(step)}</h3>
          <div className={classes.orow}>
            {inOrder ? (
              <div className={classes.ocol}>
                <div className={cx(classes.obox, classes.fadeUp)}>
                  <div className={classes.oHead}>
                    <span className={classes.minw0}>
                      <span className={classes.oName}>{pack.name}</span>
                      <span className={cx(classes.hint, classes.block)}>
                        {formatNumber(pack.credits)} credit · {packMinutesLabel(pack.credits, cpm)}
                      </span>
                    </span>
                    <span className={classes.oPrice}>{formatMoney(pack.price_vnd)}</span>
                  </div>
                  <div className={classes.oAfter}>
                    <span className={classes.hint}>Số dư sau khi nạp</span>
                    <span className={classes.oAfterValue}>{formatNumber(balance + pack.credits)} credit</span>
                  </div>
                  {step === 'method' || step === 'pay' ? (
                    <div>
                      <button type="button" className={cx(classes.link, classes.linkFlush)} onClick={checkout.changePack}>
                        Đổi gói khác
                      </button>
                    </div>
                  ) : null}
                </div>
              </div>
            ) : null}
            <div className={classes.mcol}>{main}</div>
          </div>
        </div>
      </div>
    </section>
  );
}
