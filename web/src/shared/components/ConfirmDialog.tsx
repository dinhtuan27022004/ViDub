import { Button } from '@mantine/core';
import { useEffect, useId, useRef, type ReactElement, type ReactNode } from 'react';

import classes from './ConfirmDialog.module.css';
import { IconClose, IconInfo, IconRefresh, IconTrash } from './icons';

export type ConfirmIcon = 'trash' | 'stop' | 'rerun' | 'info';

export interface ConfirmDialogProps {
  opened: boolean;
  /** Điều sẽ xảy ra, ví dụ "Huỷ lồng tiếng “Trailer mới”?". */
  title: ReactNode;
  /** Một câu giải thích hệ quả. */
  description?: ReactNode;
  /** Câu phụ về phần được giữ lại (chữ xám). */
  kept?: ReactNode;
  /** Biểu tượng trong vòng tròn bên trái: tên có sẵn hoặc một biểu tượng từ icons.tsx. */
  icon?: ConfirmIcon | ReactElement;
  /** danger: vòng đỏ, nút xác nhận đỏ đậm; primary: vòng đỏ nhạt, nút chính; neutral: vòng xám, nút chính. */
  tone?: 'danger' | 'primary' | 'neutral';
  confirmLabel: ReactNode;
  cancelLabel?: ReactNode;
  onConfirm: () => void;
  onCancel: () => void;
  /** Khoá nút xác nhận (ví dụ chưa chọn ngôn ngữ, thiếu credit). */
  confirmDisabled?: boolean;
  /** Đang gửi: nút xác nhận quay và bị khoá để không gửi trùng. */
  loading?: boolean;
  /** Ẩn nút xác nhận (hộp chỉ báo tin, ví dụ thiếu credit hay hệ thống đang bận); chỉ còn nút đóng. */
  hideConfirm?: boolean;
  /** Nội dung thêm giữa mô tả và nút: ghi chú chi phí, lựa chọn ngôn ngữ, cảnh báo thiếu credit. */
  children?: ReactNode;
  /** Nút phụ thứ ba đặt giữa (ví dụ liên kết "Chọn đoạn mẫu khác"). */
  extraAction?: ReactNode;
  /** Chữ nhỏ dưới hàng nút (lý do nút bị khoá). */
  footnote?: ReactNode;
  /** inline: nằm ngay dưới nút bấm (mặc định); floating: nổi dưới nút ở đầu trang (cha cần position: relative). */
  variant?: 'inline' | 'floating';
  headingLevel?: 3 | 4;
  className?: string;
}

function renderIcon(icon: ConfirmDialogProps['icon']): ReactNode {
  switch (icon) {
    case 'trash':
      return <IconTrash />;
    case 'stop':
      return <IconClose />;
    case 'rerun':
      return <IconRefresh />;
    case 'info':
      return <IconInfo />;
    default:
      return icon;
  }
}

/**
 * Hộp xác nhận ngay dưới nút bấm (mục 5.17 của prototype), không che trang; hiện ra bằng hiệu ứng nảy từ phía nút.
 * Mở ra thì focus nút "không", Esc để đóng. Nút xác nhận khoá khi đang gửi.
 */
export function ConfirmDialog({
  opened,
  title,
  description,
  kept,
  icon,
  tone = 'danger',
  confirmLabel,
  cancelLabel = 'Đóng',
  onConfirm,
  onCancel,
  confirmDisabled = false,
  loading = false,
  hideConfirm = false,
  children,
  extraAction,
  footnote,
  variant = 'inline',
  headingLevel = 3,
  className,
}: ConfirmDialogProps) {
  const titleId = useId();
  const descId = useId();
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (opened) cancelRef.current?.focus();
  }, [opened]);

  if (!opened) return null;
  const Heading = headingLevel === 4 ? 'h4' : 'h3';
  const iconNode = renderIcon(icon);

  return (
    <div
      role="alertdialog"
      aria-labelledby={titleId}
      aria-describedby={description ? descId : undefined}
      className={className ? `${classes.dialog} ${className}` : classes.dialog}
      data-variant={variant}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && !loading) {
          event.stopPropagation();
          onCancel();
        }
      }}
    >
      <div className={classes.head}>
        {iconNode ? (
          <span aria-hidden="true" className={classes.icon} data-tone={tone}>
            {iconNode}
          </span>
        ) : null}
        <div className={classes.texts}>
          <Heading id={titleId} className={classes.title}>
            {title}
          </Heading>
          {description ? (
            <p id={descId} className={classes.description}>
              {description}
            </p>
          ) : null}
          {kept ? <p className={classes.kept}>{kept}</p> : null}
        </div>
      </div>
      {children ? <div className={classes.extra}>{children}</div> : null}
      <div className={classes.buttons}>
        <Button ref={cancelRef} variant="default" onClick={onCancel} disabled={loading}>
          {cancelLabel}
        </Button>
        {extraAction}
        {hideConfirm ? null : (
          <Button
            color={tone === 'danger' ? 'red' : 'brand'}
            onClick={onConfirm}
            disabled={confirmDisabled}
            loading={loading}
          >
            {confirmLabel}
          </Button>
        )}
      </div>
      {footnote ? <p className={classes.footnote}>{footnote}</p> : null}
    </div>
  );
}
