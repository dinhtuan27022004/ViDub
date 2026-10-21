import { useVirtualizer } from '@tanstack/react-virtual';
import { useEffect, useRef, type ReactNode } from 'react';

import type { Segment } from '@/api/types';

import { clock, fitOf, isMissingVi, rangeLabel, viSyllables, type FlagView, type SpeakerInfo } from './editorModel';
import classes from './Editor.module.css';
import { KEEP_ORIGINAL_SHORT } from './keepOriginal';

export interface RowView {
  who: SpeakerInfo;
  vi: string | null;
  chips: readonly Pick<FlagView, 'key' | 'label' | 'tone'>[];
  /** Câu giữ tiếng gốc (ADR 0997): nhãn mờ thay lời tiếng Việt. */
  kept?: boolean;
}

/**
 * Kiểu hàng: `table` 3 cột (Thời gian · Phụ đề tiếng Việt kèm lời gốc · Lồng tiếng), `script` lời Việt chữ lớn như
 * kịch bản, `compact` một dòng mỗi câu cho cột hẹp (bố cục Từng câu, phóng to khung phim).
 */
export type ListVariant = 'table' | 'script' | 'compact';

export interface SegmentListProps {
  segments: readonly Segment[];
  selectedId: string | null;
  /** Câu video đang phát tới (vạch trái, nhãn "Đang phát"). */
  playingId: string | null;
  sourceLang: string;
  /** Nhãn lời gốc: "Tiếng Trung", "Tiếng Anh". */
  sourceLabel: string;
  rowView: (segment: Segment) => RowView;
  onPick: (segment: Segment) => void;
  variant: ListVariant;
  /** Có thì câu đang chọn mở khung sửa ngay trong danh sách; không thì là hàng tô nền kèm chữ "Đang sửa". */
  renderSelected?: (segment: Segment) => ReactNode;
  /** Lời nhắc ở đầu bảng (ví dụ "Còn 3 câu hơi dài"). */
  header?: ReactNode;
  /** Đổi bố cục: cuộn lại tới câu đang chọn. */
  layoutKey?: string;
}

/** Ước lượng chiều cao một hàng trước khi đo. */
const ROW_ESTIMATE: Record<ListVariant, number> = { table: 76, script: 84, compact: 58 };

function Chip({ label, tone, live = false }: { label: string; tone: string; live?: boolean }) {
  return (
    <span className={classes.badge} data-tone={tone}>
      {live ? <span aria-hidden="true" className={classes.badgeDot} data-live="true" /> : null}
      {label}
    </span>
  );
}

/** Màu chấm trạng thái của hàng gọn. */
function statusTone(view: RowView, segment: Segment): string {
  if (view.kept) return 'neutral';
  const chip = view.chips[0];
  if (chip) return chip.tone;
  return fitOf(viSyllables(view.vi ?? ''), segment).short ? 'warning' : 'success';
}

/**
 * Danh sách câu dạng ảo (@tanstack/react-virtual), tới 1000 câu vẫn cuộn mượt. Câu đang chọn được cuộn lên đầu khung
 * khi đổi câu; khi phát, câu đang phát luôn nằm trong khung. Lời gốc và lời Việt dài bị cắt bớt dòng để một câu lạ (ví
 * dụ tiếng cười kéo dài) không đẩy cả bảng; khung sửa vẫn có đủ lời.
 */
export function SegmentList({
  segments,
  selectedId,
  playingId,
  sourceLang,
  sourceLabel,
  rowView,
  onPick,
  variant,
  renderSelected,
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
    estimateSize: () => ROW_ESTIMATE[variant],
    getItemKey: (index) => segments[index]?.id ?? index,
    overscan: 6,
    // Hàng tiêu đề cột (cao khoảng 40px) dính đầu khung: chừa chỗ để câu đang phát không bị khuất.
    scrollPaddingEnd: 44,
  });

  // Đổi câu hoặc đổi bố cục: đưa câu đó lên đầu khung cuộn của bảng (không cuộn cả trang).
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

  const head =
    variant === 'table' ? (
      <div aria-hidden="true" className={classes.gridHead}>
        <span>Thời gian</span>
        <span>Phụ đề tiếng Việt</span>
        <span>Lồng tiếng</span>
      </div>
    ) : variant === 'compact' ? (
      <div aria-hidden="true" className={classes.gridHead}>
        <span>Tất cả câu</span>
        <span className={classes.gridHeadCount}>
          {selectedIndex >= 0 ? `${selectedIndex + 1} / ${segments.length}` : `${segments.length} câu`}
        </span>
      </div>
    ) : null;

  return (
    <div className={classes.listCol}>
      <section aria-label="Phụ đề tiếng Việt" className={classes.listSection}>
        {header}
        <div
          ref={scrollRef}
          className={classes.listScroll}
          data-variant={variant}
          role="list"
          aria-label="Các câu phụ đề"
        >
          {head}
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
              const fit = kept || missing ? null : fitOf(viSyllables(view.vi ?? ''), segment);

              const when = (
                <span className={classes.rowWhen}>
                  <span className={classes.rowStart}>{selected ? rangeLabel(segment) : clock(segment.start)}</span>
                  <span className={classes.rowWho}>
                    <span aria-hidden="true" className={classes.dot} />
                    <span>{view.who.name}</span>
                  </span>
                </span>
              );
              const viLine = (
                <span className={classes.rowVi} data-missing={missing} data-keep={kept}>
                  {viText}
                </span>
              );
              const srcLine = (
                <span className={classes.rowSrc}>
                  <span className={classes.srcTag}>{sourceLabel}</span>
                  <span lang={sourceLang}>{segment.text}</span>
                </span>
              );
              const chips =
                view.chips.length > 0 || playing ? (
                  <span className={classes.chips}>
                    {view.chips.map((chip) => (
                      <Chip key={chip.key} label={chip.label} tone={chip.tone} />
                    ))}
                    {playing ? <Chip label="Đang phát" tone="success" live /> : null}
                  </span>
                ) : null;

              let cells: ReactNode;
              if (variant === 'compact') {
                cells = (
                  <>
                    <span className={classes.rowStart}>{clock(segment.start)}</span>
                    <span className={classes.rowMain}>
                      <span className={classes.rowWho}>
                        <span>{view.who.name}</span>
                      </span>
                      {viLine}
                    </span>
                    <span className={classes.rowStatus} data-tone={statusTone(view, segment)}>
                      <span className={classes.srOnly}>
                        {view.chips[0]?.label ?? (kept ? KEEP_ORIGINAL_SHORT : (fit?.label ?? ''))}
                      </span>
                    </span>
                  </>
                );
              } else {
                // Bảng và Kịch bản cùng các ô; CSS (data-variant) đổi cỡ chữ và độ rộng cột.
                cells = (
                  <>
                    {when}
                    <span className={classes.rowMain}>
                      {viLine}
                      {srcLine}
                    </span>
                    <span className={classes.rowBadges}>
                      {chips ?? (fit ? <Chip label={fit.label} tone={fit.short ? 'warning' : 'success'} /> : null)}
                    </span>
                  </>
                );
              }

              return (
                <div
                  key={item.key}
                  role="listitem"
                  data-index={item.index}
                  ref={virtualizer.measureElement}
                  className={classes.listItem}
                  style={{ transform: `translateY(${item.start}px)` }}
                >
                  {selected && renderSelected ? (
                    <div className={classes.inlineEdit} aria-current="true">
                      {renderSelected(segment)}
                    </div>
                  ) : selected ? (
                    <div className={`${classes.row} ${classes.selRow}`} aria-current="true" data-spk={view.who.palette}>
                      {cells}
                      {variant === 'compact' ? null : (
                        <span aria-hidden="true" className={classes.selMark}>
                          Đang sửa
                        </span>
                      )}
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
