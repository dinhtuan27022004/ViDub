import { useEffect, useRef, type KeyboardEvent } from 'react';

import { SpeakerAvatar } from './SpeakerAvatar';
import { speakerInitials } from './speakerModel';
import classes from './Speakers.module.css';

export interface SpeakerTabItem {
  id: string;
  name: string;
  colorIndex: number;
  dirty: boolean;
}

export interface SpeakerTabsProps {
  items: readonly SpeakerTabItem[];
  activeId: string;
  onSelect: (id: string) => void;
  /** Đổi lên mỗi lần cần đưa focus vào tab đang chọn (mở từ Tóm tắt, sau khi gộp). */
  focusToken: number;
}

/**
 * Mỗi nhân vật một tab (role tablist): phím mũi tên trái/phải, Home, End chuyển tab; chỉ tab đang chọn nằm trong
 * thứ tự Tab. Tab có thay đổi chưa lưu có chấm cam; tab đang chọn nổi lên nền trắng với vạch đỏ trượt ra bên dưới.
 * Nhiều nhân vật thì dải tab cuộn ngang và giữ tab đang chọn ở giữa.
 */
export function SpeakerTabs({ items, activeId, onSelect, focusToken }: SpeakerTabsProps) {
  const listRef = useRef<HTMLDivElement | null>(null);
  const focusNext = useRef(false);

  useEffect(() => {
    const list = listRef.current;
    const tab = list?.querySelector<HTMLButtonElement>(`[data-tab-id="${CSS.escape(activeId)}"]`);
    if (!list || !tab) return;
    if (list.scrollWidth > list.clientWidth) {
      list.scrollTo({
        left: Math.max(0, tab.offsetLeft - (list.clientWidth - tab.offsetWidth) / 2),
        behavior: 'smooth',
      });
    }
    if (focusNext.current) {
      focusNext.current = false;
      tab.focus();
    }
  }, [activeId]);

  useEffect(() => {
    if (focusToken === 0) return;
    listRef.current?.querySelector<HTMLButtonElement>('[aria-selected="true"]')?.focus();
  }, [focusToken]);

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const last = items.length - 1;
    const to =
      e.key === 'ArrowRight'
        ? (index + 1) % items.length
        : e.key === 'ArrowLeft'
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
    <div className={classes.tabsWrap}>
      <div ref={listRef} role="tablist" aria-label="Nhân vật trong video" className={classes.tabs}>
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
              className={classes.tab}
              onClick={() => onSelect(item.id)}
              onKeyDown={(e) => onKeyDown(e, index)}
            >
              <SpeakerAvatar text={speakerInitials(item.name)} colorIndex={item.colorIndex} size={40} />
              <span className={classes.tabName}>
                {item.name}
                {item.dirty ? <span className="vd-sr-only"> (chưa lưu)</span> : null}
              </span>
              {item.dirty ? <span aria-hidden="true" className={classes.unsavedDot} title="Chưa lưu" /> : null}
              <span aria-hidden="true" className={classes.uline} />
            </button>
          );
        })}
      </div>
    </div>
  );
}
