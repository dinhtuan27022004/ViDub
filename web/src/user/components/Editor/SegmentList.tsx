import { useVirtualizer } from '@tanstack/react-virtual';
import { useEffect, useRef, type ReactNode } from 'react';

import type { Segment } from '@/api/types';

import { clock, isMissingVi, rangeLabel, type FlagView, type SpeakerInfo } from './editorModel';
import classes from './Editor.module.css';
import { KEEP_ORIGINAL_SHORT } from './keepOriginal';

export interface RowView {
  who: SpeakerInfo;
  vi: string | null;
  chips: readonly Pick<FlagView, 'key' | 'label' | 'tone'>[];
  /** Câu giữ tiếng gốc (ADR 0997): nhãn mờ thay lời tiếng Việt. */
  kept?: boolean;
}

export interface SegmentListProps {
  segments: readonly Segment[];
  selectedId: string | null;
  /** Câu video đang phát tới (vạch trái, nhãn "Đang phát"). */
  playingId: string | null;
  sourceLang: string;
  /** Tiêu đề cột lời gốc: "Tiếng Trung", "Tiếng Anh". */
  sourceLabel: string;
  rowView: (segment: Segment) => RowView;
  onPick: (segment: Segment) => void;
  /** Lời nhắc ở đầu bảng (ví dụ "Còn 3 câu hơi dài"). */
  header?: ReactNode;
  /** Đổi bố cục (phóng to khung phim): cuộn lại tới câu đang chọn. */
  layoutKey?: string;
}

/** Ước lượng chiều cao một hàng trước khi đo. */
const ROW_ESTIMATE = 76;

function Chip({ label, tone, live = false }: { label: string; tone: string; live?: boolean }) {
  return (
    <span className={classes.badge} data-tone={tone}>
      {live ? <span aria-hidden="true" className={classes.badgeDot} data-live="true" /> : null}
      {label}
    </span>
  );
}

/**
 * Bảng câu song ngữ dạng ảo (@tanstack/react-virtual), tới 1000 câu vẫn cuộn mượt: hàng tiêu đề cột dính đầu khung,
 * mỗi câu một hàng 4 cột (Thời gian · Nhân vật · lời gốc · Tiếng Việt), nhãn trạng thái dưới hàng. Câu đang chọn là
 * hàng tô nền kèm chữ "Đang sửa" (câu được sửa ở khung bên phải), được cuộn lên đầu khung khi đổi câu; khi phát, câu
 * đang phát luôn nằm trong khung.
 */
export function SegmentList({
  segments,
  selectedId,
  playingId,
  sourceLang,
  sourceLabel,
  rowView,
  onPick,
  header,
  layoutKey,
}: SegmentListProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const selectedIndex = selectedId ? segments.findIndex((s) => s.id === selectedId) : -1;
  const playingIndex = playingId ? segments.findIndex((s) => s.id === playingId) : -1;

  // useVirtualizer trả hàm không ghi nhớ được; danh sách này không dùng React Compiler nên an toàn.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: segments.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_ESTIMATE,
    getItemKey: (index) => segments[index]?.id ?? index,
    overscan: 6,
    // Các hàng nằm dưới hàng tiêu đề cột (cao khoảng 44px): chừa chỗ ở mép dưới để câu đang phát không bị khuất.
    scrollPaddingEnd: 44,
  });

  // Đổi câu: đưa câu đó lên đầu khung cuộn của bảng (ngay dưới hàng tiêu đề cột, không cuộn cả trang).
  useEffect(() => {
    if (selectedIndex < 0) return;
    virtualizer.scrollToIndex(selectedIndex, { align: 'start' });
  }, [selectedIndex, virtualizer, layoutKey]);

  // Đang phát: câu đang phát luôn nằm trong khung.
  useEffect(() => {
    if (playingIndex < 0 || playingIndex === selectedIndex) return;
    virtualizer.scrollToIndex(playingIndex, { align: 'auto' });
  }, [playingIndex, selectedIndex, virtualizer]);

  const items = virtualizer.getVirtualItems();

  return (
    <div className={classes.listCol}>
      <section aria-labelledby="list-title" className={classes.listSection}>
        <div className={classes.listTitle}>
          <h2 id="list-title">Phụ đề tiếng Việt</h2>
        </div>
        {header}
        <div ref={scrollRef} className={classes.listScroll} role="list" aria-label="Các câu phụ đề">
          <div aria-hidden="true" className={classes.gridHead}>
            <span>Thời gian</span>
            <span>Nhân vật</span>
            <span>{sourceLabel}</span>
            <span>Tiếng Việt</span>
          </div>
          <div className={classes.listInner} style={{ height: `${virtualizer.getTotalSize()}px` }}>
            {items.map((item) => {
              const segment = segments[item.index];
              if (!segment) return null;
              const selected = segment.id === selectedId;
              const view = rowView(segment);
              const playing = segment.id === playingId;
              const kept = view.kept === true;
              const missing = !kept && isMissingVi(view.vi);
              const viText = kept ? KEEP_ORIGINAL_SHORT : missing ? 'Chưa có lời tiếng Việt' : view.vi;
              const cells = (
                <>
                  <span className={classes.rowStart}>{selected ? rangeLabel(segment) : clock(segment.start)}</span>
                  <span className={classes.rowWho}>
                    <span aria-hidden="true" className={classes.dot} />
                    <span>{view.who.name}</span>
                  </span>
                  <span lang={sourceLang} className={classes.rowSrc}>
                    {segment.text}
                  </span>
                  <span className={classes.rowVi} data-missing={missing} data-keep={kept}>
                    {viText}
                  </span>
                </>
              );
              return (
                <div
                  key={item.key}
                  role="listitem"
                  data-index={item.index}
                  ref={virtualizer.measureElement}
                  className={classes.listItem}
                  style={{ transform: `translateY(${item.start}px)` }}
                >
                  {selected ? (
                    <div className={`${classes.row} ${classes.selRow}`} aria-current="true" data-spk={view.who.palette}>
                      {cells}
                      <span aria-hidden="true" className={classes.selMark}>
                        Đang sửa
                      </span>
                    </div>
                  ) : (
                    <button
                      type="button"
                      className={classes.row}
                      data-spk={view.who.palette}
                      data-playing={playing}
                      onClick={() => onPick(segment)}
                    >
                      {cells}
                      {view.chips.length > 0 || playing ? (
                        <span className={classes.chips}>
                          {view.chips.map((chip) => (
                            <Chip key={chip.key} label={chip.label} tone={chip.tone} />
                          ))}
                          {playing ? <Chip label="Đang phát" tone="success" live /> : null}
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
