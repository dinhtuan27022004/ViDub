/** Biểu tượng riêng của trang Credit (nét 1.75, chép từ artboard CreditsGold.dc.html). */
import type { ReactNode, SVGProps } from 'react';

type Props = Omit<SVGProps<SVGSVGElement>, 'children'> & { size?: number };

function Svg({ size = 18, children, ...rest }: Props & { children: ReactNode }) {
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

/** Biên lai (Xem lịch sử credit, chưa chọn gói). */
export function IconReceipt(props: Props) {
  return (
    <Svg {...props}>
      <path d="M6 3h12v18l-3-2-3 2-3-2-3 2z" />
      <path d="M9 8h6" />
      <path d="M9 12h6" />
    </Svg>
  );
}

/** Mã QR ngân hàng. */
export function IconQr(props: Props) {
  return (
    <Svg {...props}>
      <rect x="3" y="3" width="7" height="7" rx="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" />
      <path d="M14 14h3v3h-3z" />
      <path d="M20 14v7h-3" />
    </Svg>
  );
}

/** Ví điện tử. */
export function IconWallet(props: Props) {
  return (
    <Svg {...props}>
      <path d="M4 7h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a1 1 0 0 1-1-1V7z" />
      <path d="M4 7l11-3v3" />
      <path d="M16 13.5h.01" />
    </Svg>
  );
}

/** Thẻ quốc tế. */
export function IconCard(props: Props) {
  return (
    <Svg {...props}>
      <rect x="2.5" y="5" width="19" height="14" rx="2" />
      <path d="M2.5 10h19" />
      <path d="M6 15h4" />
    </Svg>
  );
}

/** Dấu tích của bước đã xong, nút "Đã sao chép", màn "Xong" (vẽ dần bằng class .tick). */
export function IconTick(props: Props) {
  return (
    <Svg strokeWidth={3} {...props}>
      <path d="M5 12l5 5 9-10" />
    </Svg>
  );
}
