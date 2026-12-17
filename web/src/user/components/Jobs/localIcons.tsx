/**
 * Biểu tượng chỉ dùng ở Trang chủ, Dự án của tôi và Tải lên và xử lý (nét 1.75, viewBox 24, chép từ prototype).
 * Biểu tượng dùng chung nằm ở src/shared/components/icons.tsx.
 */
import type { ReactNode, SVGProps } from 'react';

interface LocalIconProps extends Omit<SVGProps<SVGSVGElement>, 'children'> {
  size?: number;
}

function Svg({ size = 18, children, ...rest }: LocalIconProps & { children: ReactNode }) {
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

/** Ba chấm (Thao tác khác). */
export function IconMore(props: LocalIconProps) {
  return (
    <Svg {...props}>
      <circle cx="5" cy="12" r="1.25" fill="currentColor" />
      <circle cx="12" cy="12" r="1.25" fill="currentColor" />
      <circle cx="19" cy="12" r="1.25" fill="currentColor" />
    </Svg>
  );
}

/** Mũi tên lên khay (ô kéo thả video). */
export function IconUpload(props: LocalIconProps) {
  return (
    <Svg {...props}>
      <path d="M12 16V4" />
      <path d="m7 9 5-5 5 5" />
      <path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
    </Svg>
  );
}

/** Tam giác cảnh báo (thẻ sự cố). */
export function IconTriangleAlert(props: LocalIconProps) {
  return (
    <Svg {...props}>
      <path d="M10.3 4.2 2.6 17.5a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0z" />
      <path d="M12 10v4" />
      <path d="M12 17h.01" />
    </Svg>
  );
}

/** Mũi tên phải nhỏ (mở "Lồng lại bằng giọng khác"). */
export function IconChevronRightSmall(props: LocalIconProps) {
  return (
    <Svg {...props}>
      <path d="m9 6 6 6-6 6" />
    </Svg>
  );
}

/** Dấu trên đồng xu credit (đồng xu tròn nền đỏ ở chân thẻ, hộp xác nhận). */
export function IconCoinMark(props: LocalIconProps) {
  return (
    <Svg strokeWidth={3.4} {...props}>
      <path d="M12 6v12M8 10h6a2 2 0 0 1 0 4H9" />
    </Svg>
  );
}

/** Ba vạch nhấp nhô (đang xử lý). */
export function IconWave(props: LocalIconProps & { className?: string; barClassName?: string }) {
  const { barClassName, ...rest } = props;
  return (
    <svg
      width={props.size ?? 26}
      height={props.size ?? 26}
      viewBox="0 0 26 26"
      aria-hidden="true"
      focusable="false"
      fill="currentColor"
      {...rest}
    >
      <rect className={barClassName} x="3" y="3" width="4" height="20" rx="2" />
      <rect className={barClassName} x="11" y="3" width="4" height="20" rx="2" style={{ animationDelay: '-0.3s' }} />
      <rect className={barClassName} x="19" y="3" width="4" height="20" rx="2" style={{ animationDelay: '-0.6s' }} />
    </svg>
  );
}
