/** Biểu tượng riêng của trang khảo sát (nét 1.75, chép từ MosRate.dc.html). */
import type { ReactNode, SVGProps } from 'react';

type Props = Omit<SVGProps<SVGSVGElement>, 'children'> & { size?: number };

function Svg({ size = 20, children, ...rest }: Props & { children: ReactNode }) {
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

export function IconVolume(props: Props) {
  return (
    <Svg {...props}>
      <path d="M11 5 6 9H3v6h3l5 4z" />
      <path d="M15.5 8.5a5 5 0 0 1 0 7" />
      <path d="M18.5 5.5a9 9 0 0 1 0 13" />
    </Svg>
  );
}

export function IconSliders(props: Props) {
  return (
    <Svg {...props}>
      <path d="M4 6h10" />
      <path d="M18 6h2" />
      <circle cx="16" cy="6" r="2" />
      <path d="M4 12h4" />
      <path d="M12 12h8" />
      <circle cx="10" cy="12" r="2" />
      <path d="M4 18h12" />
      <circle cx="18" cy="18" r="2" />
    </Svg>
  );
}

export function IconCopy(props: Props) {
  return (
    <Svg {...props}>
      <rect x="8" y="8" width="12" height="12" rx="2" />
      <path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3" />
    </Svg>
  );
}

export function IconMonitor(props: Props) {
  return (
    <Svg {...props}>
      <rect x="3" y="4" width="18" height="12" rx="2" />
      <path d="M8 20h8" />
      <path d="M12 16v4" />
    </Svg>
  );
}

export function IconNoVideo(props: Props) {
  return (
    <Svg {...props}>
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <path d="M7 4v16" />
      <path d="M17 4v16" />
      <path d="m3 3 18 18" />
    </Svg>
  );
}

/** Tai nghe vẽ lớn ở bước kiểm tra; bên đang phát tô xanh sau khi trả lời. */
export function HeadphonesArt({
  left,
  right,
  waves,
}: {
  left: 'off' | 'soft' | 'on';
  right: 'off' | 'soft' | 'on';
  waves: boolean;
}) {
  const fill = (s: 'off' | 'soft' | 'on') =>
    s === 'on' ? 'var(--vd-color-primary)' : s === 'soft' ? 'var(--vd-color-primary-soft)' : 'var(--vd-color-surface)';
  return (
    <svg viewBox="0 0 240 180" aria-hidden="true" focusable="false" style={{ display: 'block', width: '100%', maxWidth: 220, height: 'auto' }}>
      <path d="M52 108V86a68 68 0 0 1 136 0v22" fill="none" stroke="var(--vd-color-text)" strokeWidth="8" strokeLinecap="round" />
      <rect x="32" y="94" width="40" height="58" rx="12" fill={fill(left)} stroke="var(--vd-color-text)" strokeWidth="3" />
      <rect x="168" y="94" width="40" height="58" rx="12" fill={fill(right)} stroke="var(--vd-color-text)" strokeWidth="3" />
      <g opacity={waves ? 1 : 0} fill="none" stroke="var(--vd-color-primary)" strokeWidth="3" strokeLinecap="round">
        <path d="M22 106a24 24 0 0 0 0 34" />
        <path d="M12 98a36 36 0 0 0 0 50" />
        <path d="M218 106a24 24 0 0 1 0 34" />
        <path d="M228 98a36 36 0 0 1 0 50" />
      </g>
      <text x="52" y="174" textAnchor="middle" fontSize="15" fontWeight="600" fill="var(--vd-color-text)">
        Trái
      </text>
      <text x="188" y="174" textAnchor="middle" fontSize="15" fontWeight="600" fill="var(--vd-color-text)">
        Phải
      </text>
    </svg>
  );
}
