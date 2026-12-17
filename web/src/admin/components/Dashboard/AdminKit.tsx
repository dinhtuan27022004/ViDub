import { Tabs } from '@mantine/core';
import type { CSSProperties, ReactNode } from 'react';

import type { Tone } from '@/shared/theme/tokens';

import kit from './AdminKit.module.css';
import { delay } from './kitStyle';
import { useCountUp } from './useCountUp';

/** Số đếm lên tới `value` (làm tròn rồi định dạng bằng `format`). */
export function CountUp({
  value,
  format,
  wait = 0,
}: {
  value: number;
  format: (n: number) => string;
  /** Chờ trước khi đếm (ms). */
  wait?: number;
}) {
  const shown = useCountUp(value, { delay: wait });
  return <>{format(Math.round(shown))}</>;
}

export interface KitBadgeProps {
  tone?: Tone;
  /** Chấm tròn đầu nhãn; "live" là chấm nhấp nháy. */
  dot?: boolean | 'live';
  size?: 'sm';
  role?: 'status';
  className?: string;
  children: ReactNode;
}

/** Nhãn trạng thái bo tròn 30px (b-ok, b-warn, b-err, b-neu, b-run, b-vio của prototype). */
export function KitBadge({ tone = 'neutral', dot = false, size, role, className, children }: KitBadgeProps) {
  return (
    <span role={role} className={className ? `${kit.badge} ${className}` : kit.badge} data-tone={tone} data-size={size}>
      {dot ? <span aria-hidden="true" className={dot === 'live' ? `${kit.dot} ${kit.live}` : kit.dot} /> : null}
      {children}
    </span>
  );
}

export interface KitTabItem<T extends string> {
  value: T;
  label: ReactNode;
  /** Bên phải nhãn: số chưa xem, "1 đang chờ", "Đã khoá". */
  extra?: ReactNode;
}

interface KitTabsListProps<T extends string> {
  label: string;
  items: readonly KitTabItem<T>[];
  /** pill: viên thuốc có nền trắng trượt theo tab (mặc định); line: gạch chân đỏ bật ra. */
  variant?: 'pill' | 'line';
  className?: string;
}

/**
 * Hàng tab đặt trong `<Tabs>` của Mantine (giữ phím mũi tên, aria-selected, aria-controls). Kiểu viên thuốc có ô
 * trắng trượt sang tab đang mở do theme vẽ; kiểu gạch chân có vạch đỏ bật ra (chi tiết người dùng). Màn hình hẹp
 * thì hàng tab cuộn ngang trong khung.
 */
export function KitTabsList<T extends string>({ label, items, variant = 'pill', className }: KitTabsListProps<T>) {
  const pill = variant === 'pill';
  return (
    <div className={className ? `${kit.tabScroll} ${className}` : kit.tabScroll}>
      <Tabs.List aria-label={label} className={pill ? undefined : kit.lineList}>
        {items.map((t) => (
          <Tabs.Tab key={t.value} value={t.value} className={pill ? undefined : kit.lineTab} rightSection={t.extra}>
            {t.label}
          </Tabs.Tab>
        ))}
      </Tabs.List>
    </div>
  );
}

export interface StatTileProps {
  label: ReactNode;
  value: ReactNode;
  note?: ReactNode;
  noteTone?: 'success';
  /** Biểu tượng trong ô vuông bo góc bên phải nhãn. */
  icon?: ReactNode;
  iconTone?: 'danger';
  /** Trễ hiện dần (ms). */
  wait?: number;
  className?: string;
  children?: ReactNode;
}

/** Ô số liệu: nhãn, số lớn, ghi chú; nhấc lên và hiện vạch đỏ mép trên khi rê chuột. */
export function StatTile({ label, value, note, noteTone, icon, iconTone, wait = 0, className, children }: StatTileProps) {
  return (
    <div className={`${kit.card} ${kit.tile} ${kit.lift} vd-fade-up${className ? ` ${className}` : ''}`} style={delay(wait)}>
      <div className={kit.tileTop}>
        <span className={kit.tileLabel}>{label}</span>
        {icon ? (
          <span aria-hidden="true" className={kit.tileIcon} data-tone={iconTone}>
            {icon}
          </span>
        ) : null}
      </div>
      <div className={kit.tileValue}>{value}</div>
      {note ? (
        <div className={kit.tileNote} data-tone={noteTone}>
          {note}
        </div>
      ) : null}
      {children}
    </div>
  );
}

/** Ảnh đại diện chữ cái; `color` (từ avatarColor) tô nền màu theo tên, không có thì nền xám. */
export function Avatar({ text, color, className }: { text: string; color?: string; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={className ? `${kit.avatar} ${className}` : kit.avatar}
      data-colored={color ? '' : undefined}
      style={color ? ({ '--avatar-bg': color } as CSSProperties) : undefined}
    >
      {text}
    </span>
  );
}

/** Khung xương lúc tải: các khối nhấp nháy theo bố cục trang và chữ "Đang tải…" cho trình đọc màn hình. */
export function SkeletonBlocks({ rows, label = 'Đang tải…' }: { rows: ReactNode; label?: string }) {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className={kit.skeletonStack}>
      {rows}
      <span className={kit.sub}>{label}</span>
    </div>
  );
}

/** Một khối xương. */
export function Bone({ height, width, radius }: { height: number; width?: string; radius?: number }) {
  return (
    <span
      aria-hidden="true"
      className={`${kit.skeleton} vd-skeleton`}
      style={{ height, width, borderRadius: radius }}
    />
  );
}
