import { useComputedColorScheme, useMantineColorScheme } from '@mantine/core';

import { IconMoon, IconSun } from './icons';
import classes from './ThemeToggle.module.css';

/**
 * Nút chuyển giao diện sáng/tối (thanh trên khu người dùng, thanh bên khu quản trị). Lựa chọn lưu ở localStorage
 * (khoá `vidub-theme`, xem main.tsx); lần đầu theo cài đặt của máy.
 */
export function ThemeToggle({ className }: { className?: string }) {
  const { setColorScheme } = useMantineColorScheme();
  const scheme = useComputedColorScheme('light', { getInitialValueInEffect: true });
  const isDark = scheme === 'dark';
  const label = isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối';
  return (
    <button
      type="button"
      className={className ? `${classes.toggle} ${className}` : classes.toggle}
      aria-label={label}
      title={label}
      onClick={() => setColorScheme(isDark ? 'light' : 'dark')}
    >
      <span key={scheme} className={classes.icon}>
        {isDark ? <IconSun size={20} /> : <IconMoon size={20} />}
      </span>
    </button>
  );
}
