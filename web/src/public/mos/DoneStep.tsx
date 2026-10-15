import { Button } from '@mantine/core';
import { useEffect, useRef, useState, type CSSProperties } from 'react';

import { IconCheck } from '@/shared/components/icons';

import classes from '../MosPage.module.css';

import { IconCopy } from './mosIcons';
import { friendlyCode } from './mosLogic';
import { ProgressTicks } from './ProgressTicks';

/** Hướng bay của các mảnh pháo giấy quanh dấu tích (px). */
const SPARKS: readonly (readonly [number, number])[] = [
  [-70, -40],
  [64, -52],
  [-84, 18],
  [80, 22],
  [-30, -74],
  [36, -70],
  [-56, 60],
  [58, 58],
];

export interface DoneStepProps {
  responseCode: string;
  raterName: string | null;
  saved: number;
  total: number;
  flags: readonly boolean[];
}

/** Bước 4 "Hoàn tất": cảm ơn, số câu đã trả lời và mã lượt trả lời để xin rút lại. */
export function DoneStep({ responseCode, raterName, saved, total, flags }: DoneStepProps) {
  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const code = friendlyCode(responseCode);

  useEffect(
    () => () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    },
    [],
  );

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setCopyFailed(false);
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopyFailed(true);
    }
  };

  return (
    <section aria-labelledby="done-title" className={classes.card}>
      <div className={classes.doneTop}>
        <span aria-hidden="true" className={classes.doneIcon}>
          <svg
            width="44"
            height="44"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M5 12.5l4.5 4.5L19 7.5" />
          </svg>
          {SPARKS.map(([dx, dy], i) => (
            <span
              key={i}
              className={classes.spark}
              style={
                {
                  '--dx': `${dx}px`,
                  '--dy': `${dy}px`,
                  animationDelay: `calc(var(--vd-motion-k) * ${250 + i * 40}ms)`,
                } as CSSProperties
              }
            />
          ))}
        </span>
        <h1 id="done-title" className={`${classes.title} ${classes.doneTitle}`}>
          Cảm ơn bạn đã hoàn thành khảo sát
        </h1>
        <p className={classes.lead}>
          Bạn đã trả lời đủ {saved}/{total} câu. Câu trả lời của bạn giúp nhóm làm giọng lồng tiếng Việt tự nhiên hơn.
          Bạn có thể đóng trang này.
        </p>
      </div>

      <ProgressTicks
        flags={flags}
        current={-1}
        label="Tiến độ khảo sát"
        valueText={`Đã trả lời ${saved} trên ${total} câu`}
      />

      <dl className={classes.doneStats}>
        <div className={classes.doneStat}>
          <dt>Câu đã trả lời</dt>
          <dd className="vd-num">
            {saved}/{total}
          </dd>
        </div>
        <div className={classes.doneStat}>
          <dt>Biệt danh</dt>
          <dd data-empty={raterName ? undefined : true}>{raterName ?? 'Không đặt'}</dd>
        </div>
      </dl>

      <div role="separator" className={classes.separator} />

      <h2 className={classes.h2}>Muốn rút lại câu trả lời?</h2>
      <p className={`${classes.small14} ${classes.doneText}`}>
        Bạn gửi mã dưới đây cho người đã chia sẻ link khảo sát với bạn, nhóm sẽ xoá mọi câu trả lời gắn với mã này. Nhóm
        chỉ lưu biệt danh, không lưu tên thật hay email.
      </p>
      <div className={classes.codeBox}>
        <span>
          <span className={classes.codeLabel}>Mã lượt trả lời của bạn</span>
          <span className={classes.code}>{code}</span>
        </span>
        <Button
          variant="default"
          size="lg"
          leftSection={copied ? <IconCheck size={18} strokeWidth={2} /> : <IconCopy size={18} />}
          onClick={() => void copy()}
        >
          {copied ? 'Đã chép mã' : 'Sao chép mã'}
        </Button>
      </div>
      <p role="status" className={classes.copyMsg}>
        {copied ? `Đã chép mã ${code}. Bạn dán vào tin nhắn gửi cho người đã chia sẻ link nhé.` : ''}
        {copyFailed ? `Máy chưa cho chép tự động. Bạn ghi lại mã ${code} nhé.` : ''}
      </p>
    </section>
  );
}
