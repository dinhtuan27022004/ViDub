/**
 * Nhóm nút có vạch trượt (VoicesGold.dc.html, lớp .tabs): nền xám, ô trắng trượt tới lựa chọn đang chọn. Dùng cho
 * tab của trang (role tablist/tab) và các bộ chọn một (role radiogroup/radio). Phím mũi tên, Home, End chuyển lựa
 * chọn như tab và radio chuẩn. Điện thoại: nhóm giãn hết chiều ngang, chữ co và xuống dòng thay vì tràn.
 */
import { useRef, type KeyboardEvent, type ReactNode } from 'react';

import classes from './SlideTabs.module.css';

export interface SlideOption<T extends string> {
  value: T;
  label: ReactNode;
  /** Số đếm trong viên tròn cạnh nhãn. */
  count?: number;
  /** id của nút (tab cần id để tabpanel trỏ aria-labelledby). */
  id?: string;
  /** id của tabpanel tab này điều khiển. */
  controls?: string;
}

export interface SlideTabsProps<T extends string> {
  kind: 'tab' | 'radio';
  options: readonly SlideOption<T>[];
  value: T;
  onChange: (value: T) => void;
  'aria-label'?: string;
  'aria-labelledby'?: string;
  /** big: tab chính của trang (nút cao 52px). */
  size?: 'big' | 'md' | 'sm';
  disabled?: boolean;
  className?: string;
}

export function SlideTabs<T extends string>({
  kind,
  options,
  value,
  onChange,
  size = 'md',
  disabled,
  className,
  ...aria
}: SlideTabsProps<T>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const index = Math.max(
    0,
    options.findIndex((o) => o.value === value),
  );

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, at: number) => {
    let next = -1;
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (at + 1) % options.length;
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = (at - 1 + options.length) % options.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = options.length - 1;
    if (next < 0) return;
    event.preventDefault();
    const option = options[next];
    if (!option) return;
    onChange(option.value);
    refs.current[next]?.focus();
  };

  return (
    <div
      role={kind === 'tab' ? 'tablist' : 'radiogroup'}
      {...aria}
      className={className ? `${classes.tabs} ${className}` : classes.tabs}
      data-size={size}
      style={{ ['--n' as string]: options.length, ['--i' as string]: index }}
    >
      <span aria-hidden="true" className={classes.ind} />
      {options.map((option, i) => {
        const on = option.value === value;
        return (
          <button
            key={option.value}
            ref={(el) => {
              refs.current[i] = el;
            }}
            id={option.id}
            type="button"
            role={kind}
            aria-selected={kind === 'tab' ? on : undefined}
            aria-checked={kind === 'radio' ? on : undefined}
            aria-controls={option.controls}
            tabIndex={on ? 0 : -1}
            disabled={disabled}
            data-on={on}
            onClick={() => onChange(option.value)}
            onKeyDown={(event) => onKeyDown(event, i)}
          >
            <span className={classes.label}>{option.label}</span>
            {option.count !== undefined ? <span className={`${classes.count} vd-num`}>{option.count}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
