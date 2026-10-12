import { Button } from '@mantine/core';
import { useState } from 'react';

import type { CreditsBalance, Dashboard } from '@/api/types';
import type { Capabilities } from '@/api/voices';
import { ToneBadge } from '@/shared/components/ToneBadge';
import { IconChevronRight, IconCredit, IconLock, IconRefresh } from '@/shared/components/icons';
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

export interface BalanceTabProps {
  balance: CreditsBalance;
  /** null khi chưa đọc xong toàn bộ lịch sử. */
  summary: LedgerSummary | null;
  recentJobs: Dashboard['recent_jobs'];
  capabilities: Capabilities | undefined;
  /** Nút chính là "Nạp thêm credit" khi chưa có đơn đang làm dở. */
  topupPrimary: boolean;
  onTopup: () => void;
}

/** Tab "Số dư": số dư, phần đang giữ tạm, tổng nạp và dùng, cách tính credit. */
export function BalanceTab({ balance, summary, recentJobs, capabilities, topupPrimary, onTopup }: BalanceTabProps) {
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
      <section aria-labelledby="balance-title" className={`${classes.card} ${classes.balanceCard}`}>
        <div className={classes.balanceTop}>
          <div>
            <h2 id="balance-title" className={classes.balanceLabel}>
              Số dư của bạn
            </h2>
            <div className={classes.balanceValue}>
              <span className={classes.bigNum}>{formatNumber(balance.balance)}</span>
              <span className={classes.unit}>credit</span>
            </div>
            <p className={classes.line}>Đủ lồng khoảng {formatNumber(balance.minutes_available)} phút video.</p>
            <p className={classes.subLine}>{heldLine(balance.held, heldRows.length, expiryText(capabilities?.billing))}</p>
            {tooShortFor ? (
              <p className={classes.lowLine}>
                Chưa đủ cho một video dài {formatDuration(tooShortFor.duration)} như “{tooShortFor.title}”, video đó cần{' '}
                {tooShortFor.credits} credit.
              </p>
            ) : null}
          </div>
          <Button variant={topupPrimary ? 'filled' : 'default'} onClick={onTopup}>
            Nạp thêm credit
          </Button>
        </div>

        <div role="separator" className={classes.separator} />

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
              <p className={classes.subLine}>
                Đã hoàn lại {formatNumber(summary.refunded)} credit cho {summary.refundCount} video gặp sự cố hoặc bị huỷ,
                nên phần này không tính vào số đã dùng.
              </p>
            ) : null}

            {heldRows.length > 0 ? (
              <div className={classes.heldWrap}>
                <button
                  type="button"
                  className={classes.toggle}
                  aria-expanded={heldOpen}
                  aria-controls="held-list"
                  onClick={() => setHeldOpen((o) => !o)}
                >
                  <IconChevronRight size={16} />
                  {heldOpen ? 'Ẩn danh sách giữ tạm' : `Xem credit đang giữ tạm cho ${heldRows.length} video`}
                </button>
                {heldOpen ? (
                  <ul id="held-list" className={classes.heldList}>
                    {heldRows.map((row) => (
                      <li key={row.id} className={classes.heldRow}>
                        <span>
                          <span className={classes.heldText}>{row.description}</span>
                          <span className={classes.heldNote}>Bắt đầu {formatDayTime(row.created_at).toLowerCase()}</span>
                        </span>
                        <ToneBadge tone="warning">Đang giữ tạm {formatNumber(Math.abs(row.amount))} credit</ToneBadge>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}
          </>
        ) : (
          <p className={classes.subLine}>Đang tải tổng hợp credit…</p>
        )}
      </section>

      <section aria-labelledby="how-title" className={`${classes.card} ${classes.howCard}`}>
        <h2 id="how-title" className={classes.cardTitle}>
          Credit hoạt động thế nào
        </h2>
        <ul className={classes.howList}>
          <li className={classes.howItem}>
            <span aria-hidden="true" className={classes.howIcon}>
              <IconCredit />
            </span>
            <span>
              <span className={classes.howTitle}>Cách tính</span>
              {cpm === 1 ? '1 credit' : `${cpm} credit`} = 1 phút video được lồng tiếng, làm tròn lên theo phút. Video dài
              5:12 cần {sampleCost} credit.
            </span>
          </li>
          <li className={classes.howItem}>
            <span aria-hidden="true" className={classes.howIcon}>
              <IconLock />
            </span>
            <span>
              <span className={classes.howTitle}>Giữ tạm rồi mới trừ</span>
              Khi bạn bắt đầu, credit được giữ tạm và chỉ bị trừ khi video lồng xong. Nếu video gặp sự cố hoặc bạn huỷ,
              credit được hoàn lại ngay.
            </span>
          </li>
          <li className={classes.howItem}>
            <span aria-hidden="true" className={classes.howIcon}>
              <IconRefresh />
            </span>
            <span>
              <span className={classes.howTitle}>{rules.title}</span>
              {rules.text}
            </span>
          </li>
        </ul>
        {examples.length ? (
          <div className={classes.examples}>
            <h3 className={classes.examplesTitle}>Ví dụ từ video của bạn</h3>
            <ul className={classes.exampleList}>
              {examples.map((e) => (
                <li key={e.id} className={classes.exampleRow}>
                  <span>
                    {e.title} · {formatDuration(e.duration)}
                  </span>
                  <span className={classes.exampleCost}>{e.credits} credit</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </section>
    </div>
  );
}
