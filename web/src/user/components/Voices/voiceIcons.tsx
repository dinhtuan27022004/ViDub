/** Biểu tượng riêng của trang Giọng đọc (nét 1.75, chép từ Voices.dc.html). */
import type { SVGProps } from 'react';

type Props = Omit<SVGProps<SVGSVGElement>, 'children'> & { size?: number };

function base(size: number): SVGProps<SVGSVGElement> {
  return {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.75,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': true,
    focusable: false,
  };
}

/** Loa phát (giọng chưa có chữ viết tắt). */
export function IconVolume({ size = 20, ...rest }: Props) {
  return (
    <svg {...base(size)} {...rest}>
      <path d="M11 5 6 9H3v6h3l5 4z" />
      <path d="M15.5 8.5a5 5 0 0 1 0 7" />
      <path d="M18.5 5.5a9 9 0 0 1 0 13" />
    </svg>
  );
}

/** Tải lên (khung kéo thả file ghi âm). */
export function IconUpload({ size = 22, ...rest }: Props) {
  return (
    <svg {...base(size)} {...rest}>
      <path d="M12 15V4" />
      <path d="m7 9 5-5 5 5" />
      <path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
    </svg>
  );
}

/** Người (giọng đang dùng cho một nhân vật). */
export function IconPerson({ size = 16, ...rest }: Props) {
  return (
    <svg {...base(size)} {...rest}>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6" />
    </svg>
  );
}
