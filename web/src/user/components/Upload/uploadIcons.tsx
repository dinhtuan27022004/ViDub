/**
 * Biểu tượng riêng của trang Tải lên và xử lý, vẽ đúng nét của artboard UploadGold.dc.html (icons.tsx dùng chung
 * không có các nét này). Mọi biểu tượng chỉ để trang trí: aria-hidden, màu theo currentColor.
 */
import type { ReactNode, SVGProps } from 'react';

interface UploadIconProps extends Omit<SVGProps<SVGSVGElement>, 'children'> {
  size?: number;
  strokeWidth?: number;
}

function Svg({ size = 20, strokeWidth = 2, children, ...rest }: UploadIconProps & { children: ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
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

/** Mũi tên tải lên trong vòng tròn của vùng kéo thả. */
export function IconUploadTray(props: UploadIconProps) {
  return (
    <Svg {...props}>
      <path d="M12 15V4M7 9l5-5 5 5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
    </Svg>
  );
}

/** Khung video có nút phát (nút "Chọn video"). */
export function IconVideoFile(props: UploadIconProps) {
  return (
    <Svg strokeWidth={2.4} {...props}>
      <rect x="3" y="5" width="18" height="14" rx="3" />
      <path d="M10 9.5v5l4-2.5z" />
    </Svg>
  );
}

/** Tam giác phát đặc giữa khung xem trước. */
export function IconPlaySolid({ size = 26, ...rest }: UploadIconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false" {...rest}>
      <path d="M7 4l13 8-13 8z" />
    </svg>
  );
}

export function IconX(props: UploadIconProps) {
  return (
    <Svg strokeWidth={2.4} {...props}>
      <path d="M6 6l12 12M18 6L6 18" />
    </Svg>
  );
}

export function IconChevron(props: UploadIconProps) {
  return (
    <Svg strokeWidth={2.6} {...props}>
      <path d="M9 6l6 6-6 6" />
    </Svg>
  );
}

/** Mũi tên vòng (Lồng lại, Tải lên lại, Thử lại). */
export function IconRetry(props: UploadIconProps) {
  return (
    <Svg strokeWidth={2.4} {...props}>
      <path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7" />
    </Svg>
  );
}

/** Ô vuông dừng (Huỷ lồng tiếng). */
export function IconStop(props: UploadIconProps) {
  return (
    <Svg strokeWidth={2.4} {...props}>
      <rect x="6" y="6" width="12" height="12" rx="2" />
    </Svg>
  );
}

/** Vòng tròn có dấu tick (banner thành công), nét tick tự vẽ ra khi hiện. */
export function IconCheckRound({ className, ...props }: UploadIconProps) {
  return (
    <Svg size={24} strokeWidth={2.6} className={className} {...props}>
      <circle cx="12" cy="12" r="10" strokeWidth={2} />
      <path d="M7.5 12.5l3 3 6-6.5" data-draw="true" />
    </Svg>
  );
}

export function IconWarnTriangle(props: UploadIconProps) {
  return (
    <Svg size={24} strokeWidth={2.2} {...props}>
      <path d="M10.3 3.9L2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />
      <path d="M12 9v4M12 17h.01" />
    </Svg>
  );
}

export function IconErrorRound(props: UploadIconProps) {
  return (
    <Svg size={24} strokeWidth={2.2} {...props}>
      <circle cx="12" cy="12" r="10" />
      <path d="M15 9l-6 6M9 9l6 6" />
    </Svg>
  );
}

export function IconInfoRound(props: UploadIconProps) {
  return (
    <Svg size={24} strokeWidth={2.2} {...props}>
      <circle cx="12" cy="12" r="10" />
      <path d="M12 16v-5M12 8h.01" />
    </Svg>
  );
}

/** Chấm than trong vòng tròn (không tải được trang video). */
export function IconAlertRound(props: UploadIconProps) {
  return (
    <Svg size={30} strokeWidth={2.2} {...props}>
      <circle cx="12" cy="12" r="10" />
      <path d="M12 7v6M12 17h.01" />
    </Svg>
  );
}

/** Dấu tick của bước đã xong trên tracker, nét tự vẽ ra khi hiện. */
export function IconStepTick(props: UploadIconProps) {
  return (
    <Svg size={22} strokeWidth={3} {...props}>
      <path d="M5 12l5 5 9-10" data-draw="true" />
    </Svg>
  );
}

/** Micro (Chọn đoạn mẫu khác). */
export function IconMic(props: UploadIconProps) {
  return (
    <Svg size={18} strokeWidth={2.2} {...props}>
      <path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
    </Svg>
  );
}

/** Ký hiệu credit trong đồng xu đỏ. */
export function IconCoinGlyph(props: UploadIconProps) {
  return (
    <Svg size={12} strokeWidth={3} {...props}>
      <path d="M12 6v12M8 10h6a2 2 0 0 1 0 4H9" />
    </Svg>
  );
}
