import { ToneBadge } from '@/shared/components/ToneBadge';
import { formatNumber } from '@/shared/format';

import { SpeakerAvatar } from './SpeakerAvatar';
import { speakerColor, speakerInitials, type VoiceUse } from './speakerModel';
import classes from './Speakers.module.css';

/** Phần trăm tối thiểu để ghi số trên đoạn của thanh phân bố (thanh hẹp khoảng 280 px). */
const SHARE_LABEL_MIN = 10;

export interface SummaryItem {
  id: string;
  name: string;
  colorIndex: number;
  segmentCount: number;
  /** Phần trăm lời thoại (theo total_speech, cộng lại 100). */
  share: number;
  use: VoiceUse;
}

export interface SpeakerSummaryProps {
  items: readonly SummaryItem[];
  onOpen: (id: string) => void;
}

/**
 * Thẻ "Tóm tắt" bên phải: số nhân vật, số câu, ai nói nhiều nhất, thanh tỉ lệ lời thoại (các phần màu nhân vật mọc ra
 * từ trái) và giọng của từng người.
 */
export function SpeakerSummary({ items, onOpen }: SpeakerSummaryProps) {
  const totalLines = items.reduce((sum, i) => sum + i.segmentCount, 0);
  const top = items.slice().sort((a, b) => b.share - a.share)[0];
  const text = `${items.length} nhân vật, ${formatNumber(totalLines)} câu thoại.${
    items.length > 1 && top ? ` ${top.name} nói nhiều nhất.` : ''
  }`;
  return (
    <section aria-label="Tóm tắt nhân vật" className={`${classes.card} ${classes.asideCard}`}>
      <div className={classes.summary}>
        <h2 className={classes.summaryTitle}>Tóm tắt</h2>
        <p className={`${classes.summaryText} vd-num`}>{text}</p>
        <div
          role="img"
          aria-label={`Phần lời thoại của từng nhân vật: ${items.map((i) => `${i.name} ${i.share}%`).join(', ')}`}
          className={classes.dist}
        >
          {items.map((i) => (
            <span
              key={i.id}
              className={`${classes.distPart} vd-num`}
              style={{ flex: `${Math.max(i.share, 0.0001)} 1 0px`, background: speakerColor(i.colorIndex) }}
              title={`${i.name}: ${i.share}%`}
            >
              {/* Đoạn hẹp không đủ chỗ cho chữ (nhiều nhân vật nói ít): chỉ ghi số khi từ 10% trở lên. */}
              {i.share >= SHARE_LABEL_MIN ? `${i.share}%` : null}
            </span>
          ))}
        </div>
        <ul className={classes.summaryList}>
          {items.map((i) => (
            <li key={i.id} className={classes.summaryItem}>
              <SpeakerAvatar text={speakerInitials(i.name)} colorIndex={i.colorIndex} size={38} />
              <span className={classes.summaryName}>
                <button
                  type="button"
                  className={classes.nameButton}
                  aria-label={`Mở thẻ ${i.name}`}
                  onClick={() => onOpen(i.id)}
                >
                  {i.name}
                </button>
                <span className={`${classes.summaryLines} vd-num`}>
                  {formatNumber(i.segmentCount)} câu thoại · {i.share}% lời thoại
                </span>
              </span>
              <ToneBadge tone={i.use.tone} size="md" className={classes.summaryBadge}>
                {i.use.badge}
              </ToneBadge>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
