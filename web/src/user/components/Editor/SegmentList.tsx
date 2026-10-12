import { useVirtualizer } from '@tanstack/react-virtual';
import { useEffect, useRef, type ReactNode } from 'react';

import type { Segment } from '@/api/types';

import { clock, isMissingVi, type FlagView, type SpeakerInfo } from './editorModel';
import classes from './Editor.module.css';

export interface RowView {
  who: SpeakerInfo;
  vi: string | null;
  chips: readonly Pick<FlagView, 'key' | 'label' | 'tone'>[];
}

export interface SegmentListProps {
  segments: readonly Segment[];
  selectedId: string | null;
  /** Câu video đang phát tới (tô nền, nhãn "Đang phát"). */
  playingId: string | null;
  sourceLang: string;
  rowView: (segment: Segment) => RowView;
  onPick: (segment: Segment) => void;
  /** Câu đang mở, hiện tại chỗ. */
  renderOpen: (segment: Segment) => ReactNode;
  /** Lời nhắc ở đầu danh sách (ví dụ "Còn 3 câu hơi dài"). */
  header?: ReactNode;
  /** Danh sách cao bằng cột trái (600px) hoặc thấp hơn khi dòng thời gian mở toàn chiều rộng (360px). */
  tall: boolean;
}

/** Ước lượng chiều cao trước khi đo: một dòng câu khoảng 84px, câu đang mở khoảng 420px. */
const ROW_ESTIMATE = 84;
const OPEN_ESTIMATE = 420;

/**
 * Danh sách câu song ngữ dạng ảo (@tanstack/react-virtual), tới 1000 câu vẫn cuộn mượt. Câu đang mở hiện tại chỗ và
 * được cuộn lên đầu khung khi đổi câu, như prototype.
 */
export function SegmentList({
  segments,
  selectedId,
  playingId,
  sourceLang,
  rowView,
  onPick,
  renderOpen,
  header,
  tall,
}: SegmentListProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const selectedIndex = selectedId ? segments.findIndex((s) => s.id === selectedId) : -1;

  // useVirtualizer trả hàm không ghi nhớ được; danh sách này không dùng React Compiler nên an toàn.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: segments.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: (index) => (index === selectedIndex ? OPEN_ESTIMATE : ROW_ESTIMATE),
    getItemKey: (index) => segments[index]?.id ?? index,
    overscan: 6,
  });

  // Mở câu khác: đưa câu đó lên đầu khung cuộn của danh sách (không cuộn cả trang).
  useEffect(() => {
    if (selectedIndex < 0) return;
    virtualizer.scrollToIndex(selectedIndex, { align: 'start' });
  }, [selectedIndex, virtualizer]);

  const items = virtualizer.getVirtualItems();

  return (
    <div className={classes.listCol} data-tall={tall}>
      <section aria-labelledby="list-title" className={classes.listSection}>
        <h2 id="list-title" className="vd-sr-only">
          Phụ đề tiếng Việt
        </h2>
        {header}
        <div ref={scrollRef} className={classes.listScroll} role="list" aria-label="Các câu phụ đề">
          <div className={classes.listInner} style={{ height: `${virtualizer.getTotalSize()}px` }}>
            {items.map((item) => {
              const segment = segments[item.index];
              if (!segment) return null;
              const open = segment.id === selectedId;
              const view = rowView(segment);
              const playing = segment.id === playingId;
              const chips = playing
                ? [...view.chips, { key: 'playing', label: 'Đang phát', tone: 'success' as const }]
                : view.chips;
              const missing = isMissingVi(view.vi);
              return (
                <div
                  key={item.key}
                  role="listitem"
                  data-index={item.index}
                  ref={virtualizer.measureElement}
                  className={classes.listItem}
                  data-playing={playing}
                  data-open={open}
                  style={{ transform: `translateY(${item.start}px)` }}
                >
                  {open ? (
                    <div className={classes.openWrap}>{renderOpen(segment)}</div>
                  ) : (
                    <button
                      type="button"
                      className={classes.row}
                      aria-expanded="false"
                      onClick={() => onPick(segment)}
                    >
                      <span className={classes.rowMeta}>
                        <span className={classes.rowStart}>{clock(segment.start)}</span>
                        <span className={classes.rowWho} data-spk={view.who.palette}>
                          {view.who.name}
                        </span>
                      </span>
                      <span className={classes.rowText}>
                        <span lang={sourceLang} className={classes.rowSrc}>
                          {segment.text}
                        </span>
                        <span className={classes.rowVi} data-missing={missing}>
                          {missing ? 'Chưa có lời tiếng Việt' : view.vi}
                        </span>
                      </span>
                      {chips.length > 0 ? (
                        <span className={classes.chips}>
                          {chips.map((chip) => (
                            <span key={chip.key} className={classes.chip} data-tone={chip.tone}>
                              <span aria-hidden="true" className={classes.chipDot} />
                              <span className={classes.chipTip}>{chip.label}</span>
                            </span>
                          ))}
                        </span>
                      ) : null}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
}
