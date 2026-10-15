import { useState, type CSSProperties } from 'react';

import type { CreditsBalance, Dashboard } from '@/api/types';
import type { Capabilities } from '@/api/voices';
import { IconChevronRight, IconCredit, IconLock, IconPlus, IconRefresh } from '@/shared/components/icons';
import { formatDayTime, formatDuration, formatNumber } from '@/shared/format';

import classes from './Credits.module.css';
import {
  balanceFormula,
  creditsForDuration,
  expiryText,
  heldLine,
  pricingRulesText,
  type LedgerSummary,
} from './creditsLogic';
import { Spinner } from './CreditsUi';

export interface BalanceTabProps {
  balance: CreditsBalance;
  /** Số dư đang hiện trên thẻ (đếm lên tới balance.balance). */
  shownBalance: number;
  /** Số credit vừa nạp: hiện "+N credit" bay lên; 0 khi không có. */
  gain: number;
  /** null khi chưa đọc xong toàn bộ lịch sử. */
  summary: LedgerSummary | null;
  recentJobs: Dashboard['recent_jobs'];
  capabilities: Capabilities | undefined;
  /** Nút chính là "Nạp thêm credit" khi chưa có đơn đang làm dở. */
  topupPrimary: boolean;
  onTopup: () => void;
}

const delay = (ms: number): CSSProperties => ({ animationDelay: `calc(var(--vd-motion-k) * ${ms}ms)` });

/** Tab "Số dư": thẻ số dư tối, ô Đã nạp / Đã dùng / Đang giữ tạm, cách tính credit. */
export function BalanceTab({
  balance,
  shownBalance,
  gain,
  summary,
  recentJobs,
  capabilities,
  topupPrimary,
  onTopup,
}: BalanceTabProps) {
  const [heldOpen, setHeldOpen] = useState(false);
  const cpm = balance.credits_per_minute;
  const rules = pricingRulesText(capabilities?.billing);
  const heldRows = summary?.heldRows ?? [];
  const examples = recentJobs
    .filter((j): j is typeof j & { duration: number } => typeof j.duration === 'number' && j.duration > 0)
    .slice()
    .sort((a, b) => a.duration - b.duration)
    .slice(0, 3)
    .map((j) => ({ id: j.id, title: j.title, duration: j.duration, credits: creditsForDuration(j.duration, cpm) }));
  const tooShortFor = balance.low_balance ? examples.find((e) => e.credits > balance.balance) : undefined;
  const formula = summary ? balanceFormula(summary, balance.balance, balance.held) : null;
  const sampleCost = creditsForDuration(312, cpm);

  return (
    <div className={classes.balanceLayout}>
      <div className={classes.balanceCol}>
        <section aria-labelledby="balance-title" className={`${classes.bal} ${classes.fadeUp}`} style={delay(120)}>
          <div className={classes.balTop}>
            <h2 id="balance-title" className={classes.balLabel}>
              Số dư của bạn
            </h2>
            <span aria-hidden="true" className={classes.chip} />
          </div>
          <div className={classes.balRow}>
            <div className={classes.balInfo}>
              <div className={classes.balValue}>
                <span className={`${classes.big} ${gain > 0 ? classes.bump : ''}`}>{formatNumber(shownBalance)}</span>
                <span className={classes.bigUnit}>credit</span>
                {gain > 0 ? (
                  <span aria-hidden="true" className={`${classes.gain} ${classes.balGain}`}>
                    +{formatNumber(gain)} credit
                  </span>
                ) : null}
              </div>
              <p className={classes.balMinutes}>Đủ lồng khoảng {formatNumber(balance.minutes_available)} phút video.</p>
              <p className={classes.balHeld}>{heldLine(balance.held, heldRows.length, expiryText(capabilities?.billing))}</p>
              {tooShortFor ? (
                <p className={classes.balLow}>
                  Chưa đủ cho một video dài {formatDuration(tooShortFor.duration)} như “{tooShortFor.title}”, video đó
                  cần {tooShortFor.credits} credit.
                </p>
              ) : null}
            </div>
            {topupPrimary ? (
              <button type="button" className={classes.btn} onClick={onTopup}>
                <IconPlus size={20} strokeWidth={2.8} />
                Nạp thêm credit
              </button>
            ) : (
              <button type="button" className={classes.topupGhost} onClick={onTopup}>
                Nạp thêm credit
              </button>
            )}
          </div>
        </section>

        <section
          aria-label="Tổng hợp credit"
          className={`${classes.card} ${classes.summaryCard} ${classes.fadeUp}`}
          style={delay(200)}
        >
          {summary ? (
            <>
              <dl className={classes.tiles}>
                <div className={classes.tile}>
                  <dt>Đã nạp</dt>
                  <dd className={classes.tileValue}>
                    {formatNumber(summary.totalIn)} <span className={classes.tileUnit}>credit</span>
                  </dd>
                  <dd className={classes.tileSub}>
                    {summary.signupBonus > 0
                      ? `Gồm ${formatNumber(summary.signupBonus)} credit tặng khi đăng ký`
                      : 'Từ các gói bạn đã mua'}
                  </dd>
                </div>
                <div className={classes.tile}>
                  <dt>Đã dùng</dt>
                  <dd className={classes.tileValue}>
                    {formatNumber(summary.charged)} <span className={classes.tileUnit}>credit</span>
                  </dd>
                  <dd className={classes.tileSub}>{summary.chargedCount} bản lồng tiếng đã xong</dd>
                </div>
                <div className={classes.tile}>
                  <dt>Đang giữ tạm</dt>
                  <dd className={classes.tileValue}>
                    {formatNumber(balance.held)} <span className={classes.tileUnit}>credit</span>
                  </dd>
                  <dd className={classes.tileSub}>{heldRows.length} video chưa xong</dd>
                </div>
              </dl>
              {formula ? <p className={classes.formula}>{formula}</p> : null}
              {summary.refundCount > 0 ? (
                <p className={`${classes.hint} ${classes.m0}`}>
                  Đã hoàn lại {formatNumber(summary.refunded)} credit cho {summary.refundCount} video gặp sự cố hoặc bị
                  huỷ, nên phần này không tính vào số đã dùng.
                </p>
              ) : null}

              {heldRows.length > 0 ? (
                <div>
                  <button
                    type="button"
                    className={classes.toggle}
                    aria-expanded={heldOpen}
                    aria-controls="held-list"
                    onClick={() => setHeldOpen((o) => !o)}
                  >
                    <IconChevronRight size={18} strokeWidth={2.4} />
                    {heldOpen ? 'Ẩn danh sách giữ tạm' : `Xem credit đang giữ tạm cho ${heldRows.length} video`}
                  </button>
                  {heldOpen ? (
                    <ul id="held-list" className={classes.held}>
                      {heldRows.map((row) => (
                        <li key={row.id}>
                          <span className={classes.minw0}>
                            <span className={classes.heldText}>{row.description}</span>
                            <span className={`${classes.hint} ${classes.block}`}>
                              Bắt đầu {formatDayTime(row.created_at).toLowerCase()}
                            </span>
                          </span>
                          <span className={classes.badge} data-tone="warning">
                            Đang giữ tạm {formatNumber(Math.abs(row.amount))} credit
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : (
            <p className={classes.loadRow}>
              <Spinner />
              Đang tải tổng hợp credit…
            </p>
          )}
        </section>
      </div>

      <section
        aria-labelledby="how-title"
        className={`${classes.card} ${classes.howCard} ${classes.fadeUp}`}
        style={delay(180)}
      >
        <h2 id="how-title" className={classes.cardTitle}>
          Credit hoạt động thế nào
        </h2>
        <ul className={classes.how}>
          <li>
            <span aria-hidden="true" className={classes.howIco}>
              <IconCredit size={24} strokeWidth={1.9} />
            </span>
            <span>
              <span className={classes.howTitle}>Cách tính</span>
              {cpm === 1 ? '1 credit' : `${cpm} credit`} = 1 phút video được lồng tiếng, làm tròn lên theo phút. Video dài
              5:12 cần {sampleCost} credit.
            </span>
          </li>
          <li>
            <span aria-hidden="true" className={classes.howIco}>
              <IconLock size={24} strokeWidth={1.9} />
            </span>
            <span>
              <span className={classes.howTitle}>Giữ tạm rồi mới trừ</span>
              Khi bạn bắt đầu, credit được giữ tạm và chỉ bị trừ khi video lồng xong. Nếu video gặp sự cố hoặc bạn huỷ,
              credit được hoàn lại ngay.
            </span>
          </li>
          <li>
            <span aria-hidden="true" className={classes.howIco}>
              <IconRefresh size={24} strokeWidth={1.9} />
            </span>
            <span>
              <span className={classes.howTitle}>{rules.title}</span>
              {rules.text}
            </span>
          </li>
        </ul>
        {examples.length ? (
          <div className={classes.ex}>
            <h3>Ví dụ từ video của bạn</h3>
            <ul>
              {examples.map((e) => (
                <li key={e.id}>
                  <span>
                    {e.title} · {formatDuration(e.duration)}
                  </span>
                  <strong>{e.credits} credit</strong>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </section>
    </div>
  );
}
