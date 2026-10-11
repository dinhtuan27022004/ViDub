import { Button } from '@mantine/core';
import type { ReactNode } from 'react';

import { friendlyError, type FriendlyError } from '../errors';

import { EmptyState } from './EmptyState';
import { IconAlertCircle, IconRefresh } from './icons';
import { Notice } from './Notice';

export interface ErrorStateProps {
  /** Lỗi gốc; chỉ dùng để chọn câu dễ hiểu, không bao giờ hiện mã hay message kỹ thuật. */
  error?: unknown;
  /** Thay tiêu đề hoặc câu giải thích mặc định. */
  title?: ReactNode;
  description?: ReactNode;
  /** Câu riêng theo mã lỗi cho trang này. */
  overrides?: Readonly<Record<string, FriendlyError>>;
  /** Nút "Thử lại". */
  onRetry?: () => void;
  retryLabel?: string;
  /** Nút thứ hai (ví dụ "Về Dự án của tôi"). */
  actions?: ReactNode;
  /** page: khung lớn giữa trang; inline: banner đỏ trong luồng nội dung. */
  variant?: 'page' | 'inline';
  className?: string;
}

/** Báo lỗi thân thiện: tiêu đề nói chuyện gì xảy ra, một câu lý do, một hoặc hai nút để sửa. */
export function ErrorState({
  error,
  title,
  description,
  overrides,
  onRetry,
  retryLabel = 'Thử lại',
  actions,
  variant = 'page',
  className,
}: ErrorStateProps) {
  const friendly = friendlyError(error, overrides);
  const retry = onRetry ? (
    <Button
      variant={variant === 'inline' ? 'default' : 'filled'}
      size={variant === 'inline' ? 'sm' : 'md'}
      leftSection={<IconRefresh size={16} />}
      onClick={onRetry}
    >
      {retryLabel}
    </Button>
  ) : null;

  if (variant === 'inline') {
    return (
      <Notice
        tone="danger"
        role="alert"
        title={title ?? friendly.title}
        actions={retry || actions ? <>{retry}{actions}</> : undefined}
        className={className}
      >
        {description ?? friendly.text}
      </Notice>
    );
  }
  return (
    <EmptyState
      role="alert"
      iconTone="danger"
      icon={<IconAlertCircle size={24} />}
      title={title ?? friendly.title}
      description={description ?? friendly.text}
      actions={retry || actions ? <>{retry}{actions}</> : undefined}
      className={className}
    />
  );
}
