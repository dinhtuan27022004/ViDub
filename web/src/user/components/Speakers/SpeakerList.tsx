import { useEffect, useRef, type KeyboardEvent } from 'react';

import { ToneBadge } from '@/shared/components/ToneBadge';

import { SpeakerAvatar } from './SpeakerAvatar';
import { speakerColor, speakerInitials, type VoiceUse } from './speakerModel';
import classes from './Speakers.module.css';

export interface SpeakerListItem {
  id: string;
  name: string;
  colorIndex: number;
  /** "Nữ", "Nam" hoặc null. */
  gender: string | null;
  /** Phần trăm lời thoại (cộng lại 100). */
  share: number;
  /** Nhãn giọng khi khác mặc định (giọng gốc của nhân vật thì null để danh sách đỡ lặp chữ). */
  use: VoiceUse | null;
}

export interface SpeakerListProps {
  items: readonly SpeakerListItem[];
  activeId: string;
  onSelect: (id: string) => void;
  /** Đổi lên mỗi lần cần đưa focus vào nhân vật đang chọn (sau khi gộp, chuyển hết câu). */
  focusToken: number;
}

/**
 * Danh sách nhân vật bên trái (UC07 bước 2): mỗi dòng là một tab dọc (role tablist) với tên, giới tính, phần lời
 * thoại và giọng đang dùng, nên không cần thẻ Tóm tắt riêng. Phím mũi tên lên/xuống, Home, End chuyển nhân vật.
 */
export function SpeakerList({ items, activeId, onSelect, focusToken }: SpeakerListProps) {
  const listRef = useRef<HTMLDivElement | null>(null);
  const focusNext = useRef(false);

  useEffect(() => {
    if (!focusNext.current) return;
    focusNext.current = false;
    listRef.current?.querySelector<HTMLButtonElement>(`[data-tab-id="${CSS.escape(activeId)}"]`)?.focus();
  }, [activeId]);

  useEffect(() => {
    if (focusToken === 0) return;
    listRef.current?.querySelector<HTMLButtonElement>('[aria-selected="true"]')?.focus();
  }, [focusToken]);

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const last = items.length - 1;
    const to =
      e.key === 'ArrowDown'
        ? (index + 1) % items.length
        : e.key === 'ArrowUp'
          ? (index - 1 + items.length) % items.length
          : e.key === 'Home'
            ? 0
            : e.key === 'End'
              ? last
              : null;
    if (to === null) return;
    e.preventDefault();
    const next = items[to];
    if (!next) return;
    focusNext.current = true;
    onSelect(next.id);
  };

  return (
    <div
      ref={listRef}
      role="tablist"
      aria-label="Nhân vật trong video"
      aria-orientation="vertical"
      className={classes.list}
    >
      {items.map((item, index) => {
        const selected = item.id === activeId;
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            id={`tab-${item.id}`}
            data-tab-id={item.id}
            aria-selected={selected}
            aria-controls={`nv-${item.id}`}
            tabIndex={selected ? 0 : -1}
            className={classes.listItem}
            onClick={() => onSelect(item.id)}
            onKeyDown={(e) => onKeyDown(e, index)}
          >
            <SpeakerAvatar text={speakerInitials(item.name)} colorIndex={item.colorIndex} size={40} />
            <span className={classes.listText}>
              <span className={classes.listName}>{item.name}</span>
              <span className={`${classes.listMeta} vd-num`}>
                {item.gender ? `${item.gender} · ` : ''}
                {item.share}% lời thoại
              </span>
              <span aria-hidden="true" className={classes.listShare}>
                <span style={{ width: `${Math.max(item.share, 2)}%`, background: speakerColor(item.colorIndex) }} />
              </span>
            </span>
            {item.use ? (
              <ToneBadge tone={item.use.tone} className={classes.listBadge}>
                {item.use.badge}
              </ToneBadge>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
