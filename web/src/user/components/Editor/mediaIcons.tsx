/**
 * Biểu tượng riêng của trình phát và dòng thời gian (chép từ Editor.dc.html, Result.dc.html), cùng nét 1.75 như
 * src/shared/components/icons.tsx. Mặc định aria-hidden; nút chỉ có biểu tượng tự đặt aria-label.
 */
import type { ReactNode, SVGProps } from 'react';

interface MediaIconProps extends Omit<SVGProps<SVGSVGElement>, 'children'> {
  size?: number;
}

function Svg({ size = 18, children, ...rest }: MediaIconProps & { children: ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      {children}
    </svg>
  );
}

/** Loa đang bật. */
export function IconVolume(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="M11 5 6 9H3v6h3l5 4z" />
      <path d="M15.5 8.5a5 5 0 0 1 0 7" />
      <path d="M18.5 5.5a9 9 0 0 1 0 13" />
    </Svg>
  );
}

/** Loa đã tắt. */
export function IconVolumeOff(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="M11 5 6 9H3v6h3l5 4z" />
      <path d="m22 9-6 6" />
      <path d="m16 9 6 6" />
    </Svg>
  );
}

/** Mở dòng thời gian toàn chiều rộng. */
export function IconExpand(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="M15 3h6v6" />
      <path d="M9 21H3v-6" />
      <path d="M21 3l-7 7" />
      <path d="M3 21l7-7" />
    </Svg>
  );
}

/** Thu gọn dòng thời gian. */
export function IconShrink(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="M4 14h6v6" />
      <path d="M20 10h-6V4" />
      <path d="M14 10l7-7" />
      <path d="M3 21l7-7" />
    </Svg>
  );
}

/** Lùi 5 giây. */
export function IconBack(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="m11 7-5 5 5 5" />
      <path d="m18 7-5 5 5 5" />
    </Svg>
  );
}

/** Tua tới 5 giây. */
export function IconForward(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="m13 7 5 5-5 5" />
      <path d="m6 7 5 5-5 5" />
    </Svg>
  );
}

/** Thu gọn câu đang mở (mũi tên lên). */
export function IconChevronUp(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="m6 15 6-6 6 6" />
    </Svg>
  );
}

/** Câu trước (mũi tên trái). */
export function IconChevronLeft(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="m15 6-6 6 6 6" />
    </Svg>
  );
}

/** Câu sau (mũi tên phải). */
export function IconChevronRight(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="m9 6 6 6-6 6" />
    </Svg>
  );
}

/** Hoàn tác (mũi tên vòng ngược). */
export function IconUndo(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <path d="M3 12a9 9 0 1 0 9-9c-2.5 0-4.9 1-6.7 2.7L3 8" />
      <path d="M3 3v5h5" />
    </Svg>
  );
}

/** Vòng quay chờ (nút tạo giọng). Xoay bằng CSS. */
export function IconSpinner({ className, ...props }: MediaIconProps) {
  return (
    <Svg strokeWidth={2.5} className={className} {...props}>
      <circle cx="12" cy="12" r="9" opacity={0.3} />
      <path d="M12 3a9 9 0 0 1 9 9" />
    </Svg>
  );
}

/** Khoá (câu tạm thời chưa sửa được). */
export function IconLockSmall(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <rect x="5" y="11" width="14" height="10" rx="2" />
      <path d="M8 11V8a4 4 0 0 1 8 0v3" />
    </Svg>
  );
}

/** Phim (nút tải video MP4). */
export function IconFilmStrip(props: MediaIconProps) {
  return (
    <Svg {...props}>
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <path d="M7 4v16" />
      <path d="M17 4v16" />
      <path d="M3 9h4" />
      <path d="M3 15h4" />
      <path d="M17 9h4" />
      <path d="M17 15h4" />
    </Svg>
  );
}
