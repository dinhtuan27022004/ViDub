import { Button } from '@mantine/core';
import type { ReactNode } from 'react';

import { IconChevronLeft, IconChevronRight } from './icons';
import classes from './Pager.module.css';

export interface PagerProps {
  /** Trang hiện tại, đánh số từ 1 như tham số page của API. */
  page: number;
  /** Tổng số trang (ceil(total / page_size)). */
  pageCount: number;
  onChange: (page: number) => void;
  /** aria-label của vùng phân trang. */
  label?: string;
  /** Chữ bên trái, ví dụ "1–5 trong 14 dòng"; có thì hai nút dồn sang phải. */
  summary?: ReactNode;
  /** Khoá khi đang tải trang mới. */
  disabled?: boolean;
  /** Ẩn khi chỉ có một trang (mặc định). */
  hideWhenSingle?: boolean;
}

/** Phân trang "Trang trước · Trang 1/3 · Trang sau" theo prototype. */
export function Pager({
  page,
  pageCount,
  onChange,
  label = 'Phân trang',
  summary,
  disabled = false,
  hideWhenSingle = true,
}: PagerProps) {
  const pages = Math.max(1, pageCount);
  const current = Math.min(Math.max(1, page), pages);
  if (hideWhenSingle && pages <= 1) return null;
  return (
    <nav aria-label={label} className={classes.pager} data-layout={summary ? 'between' : 'center'}>
      {summary ? (
        <span aria-live="polite" className={classes.summary}>
          {summary}
        </span>
      ) : null}
      <span className={classes.controls}>
        <Button
          variant="default"
          size="sm"
          leftSection={<IconChevronLeft size={16} strokeWidth={2.4} />}
          disabled={disabled || current <= 1}
          onClick={() => onChange(current - 1)}
        >
          Trang trước
        </Button>
        <span aria-live={summary ? undefined : 'polite'} className={classes.label}>
          Trang {current}/{pages}
        </span>
        <Button
          variant="default"
          size="sm"
          rightSection={<IconChevronRight size={16} strokeWidth={2.4} />}
          disabled={disabled || current >= pages}
          onClick={() => onChange(current + 1)}
        >
          Trang sau
        </Button>
      </span>
    </nav>
  );
}
