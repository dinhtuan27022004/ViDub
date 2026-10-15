import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import classes from './AuthLayout.module.css';

export interface AuthLayoutProps {
  /** Cột trái: logo và một câu giới thiệu. */
  aside: ReactNode;
  /** Nội dung thẻ bên phải (tiêu đề h1 + form). */
  children: ReactNode;
  /** id của tiêu đề trong thẻ (aria-labelledby). */
  labelledBy?: string;
  /**
   * `user` (mặc định): tường poster phim nghiêng trượt dọc phủ cả trang, thẻ kính mờ viền ánh đỏ.
   * `admin`: dải sọc cảnh báo "khu hạn chế" trên cùng, ảnh nền mờ ở cột trái, thẻ có vạch đỏ trên đầu.
   */
  variant?: 'user' | 'admin';
}

/** Poster phim mở của Blender Foundation (web/public/films/, ghi nguồn ở chân trang giới thiệu). */
const POSTER = {
  tos: '/films/poster-tears-of-steel.jpg',
  sintel: '/films/poster-sintel.jpg',
  charge: '/films/poster-charge.jpg',
  cosmos: '/films/poster-cosmos.jpg',
  sprite: '/films/poster-sprite-fright.jpg',
  spring: '/films/poster-spring.jpg',
  bunny: '/films/poster-bunny.jpg',
  victor: '/films/poster-cosmos-victor.jpg',
} as const;

/** 5 cột của tường poster, cột chẵn trượt xuống; cột 4 và 5 ẩn khi màn hình hẹp. */
const WALL: readonly { posters: readonly string[]; down: boolean }[] = [
  { posters: [POSTER.sintel, POSTER.bunny, POSTER.cosmos, POSTER.sprite], down: false },
  { posters: [POSTER.tos, POSTER.spring, POSTER.victor, POSTER.charge], down: true },
  { posters: [POSTER.charge, POSTER.sprite, POSTER.sintel, POSTER.spring], down: false },
  { posters: [POSTER.sintel, POSTER.bunny, POSTER.cosmos, POSTER.sprite], down: true },
  { posters: [POSTER.tos, POSTER.spring, POSTER.victor, POSTER.charge], down: false },
];

/**
 * Bố cục trang đăng nhập (người dùng và quản trị) theo prototype LoginGold / AdminLoginGold: logo và câu giới
 * thiệu bên trái, thẻ form bên phải. Luôn nền tối, bất kể giao diện sáng/tối (bảng màu tối cố định trong
 * AuthLayout.module.css, phủ cả biến --vd-color-* cho ô nhập Mantine bên trong).
 */
export function AuthLayout({ aside, children, labelledBy, variant = 'user' }: AuthLayoutProps) {
  if (variant === 'admin') {
    return (
      <div className={classes.page} data-variant="admin">
        <div aria-hidden="true" className={classes.tape} />
        <main className={classes.main}>
          <div className={classes.side}>
            <div aria-hidden="true" className={classes.sideFrame} />
            <div aria-hidden="true" className={classes.sideGrid} />
            <div aria-hidden="true" className={classes.sideShade} />
            <div aria-hidden="true" className={classes.sideScan} />
            <svg aria-hidden="true" className={classes.emblem} viewBox="0 0 200 200" fill="none" stroke="currentColor">
              <circle className={classes.ring} cx="100" cy="100" r="92" strokeWidth="2" strokeDasharray="6 10" />
              <circle className={classes.ring2} cx="100" cy="100" r="78" strokeWidth="1.5" strokeDasharray="40 14" />
              <path d="M100 44l40 15v30c0 23-17 42-40 47-23-5-40-24-40-47V59z" strokeWidth="4" strokeLinejoin="round" />
              <path d="M82 96l12 12 24-26" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <div className={classes.sideInner}>{aside}</div>
          </div>
          <section aria-labelledby={labelledBy} className={classes.panel}>
            <div className={classes.card}>{children}</div>
          </section>
        </main>
      </div>
    );
  }
  return (
    <div className={classes.page} data-variant="user">
      <div aria-hidden="true" className={classes.wallMask}>
        <div className={classes.wall}>
          {WALL.map((column, index) => (
            <div key={index} className={classes.column} data-down={column.down || undefined} data-extra={index >= 3 || undefined}>
              {[...column.posters, ...column.posters].map((src, i) => (
                <img key={i} src={src} alt="" decoding="async" />
              ))}
            </div>
          ))}
        </div>
      </div>
      <div aria-hidden="true" className={classes.wallShade} />
      <main className={classes.main}>
        <div className={classes.hero}>
          <div className={classes.heroInner}>{aside}</div>
        </div>
        <section aria-labelledby={labelledBy} className={classes.panel}>
          <span aria-hidden="true" className={classes.halo} />
          <div className={classes.card}>{children}</div>
        </section>
      </main>
    </div>
  );
}

/** Biểu tượng Lồng Tiếng Việt của các trang điện ảnh: hai bóng thoại, bóng sau màu đỏ nhung. */
export function BrandMark({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false" className={classes.brandMark}>
      <rect x="2" y="4" width="20" height="15" rx="4" className={classes.brandBack} />
      <path d="M7 19l-2 5 6-5" className={classes.brandBack} />
      <rect x="12" y="11" width="18" height="14" rx="4" fill="#0B0B0F" stroke="#fff" strokeWidth="1.8" />
      <path d="M17 15v6M20 13.5v9M23 16v4M26 17v2" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

/** Logo kèm tên app trên nền tối; có `to` thì là liên kết. */
export function BrandLogo({ to, className }: { to?: string; className?: string }) {
  const content = (
    <>
      <BrandMark />
      <span className={classes.brandName}>Lồng Tiếng Việt</span>
    </>
  );
  const cls = className ? `${classes.brand} ${className}` : classes.brand;
  return to ? (
    <Link to={to} className={cls}>
      {content}
    </Link>
  ) : (
    <span className={cls}>{content}</span>
  );
}

/** Câu giới thiệu lớn ở cột trái. */
export function AuthLead({ children }: { children: ReactNode }) {
  return <p className={classes.lead}>{children}</p>;
}

/** Cụm chữ tô nổi trong câu giới thiệu (chữ chuyển sắc đỏ). */
export function AuthLeadMark({ children }: { children: ReactNode }) {
  return <mark className={classes.mark}>{children}</mark>;
}

/** Dòng phụ dưới câu giới thiệu; điện thoại ẩn đi để thẻ đăng nhập lên gần màn hình đầu. */
export function AuthSub({ children }: { children: ReactNode }) {
  return <p className={classes.sub}>{children}</p>;
}

/** Tiêu đề h1 trong thẻ đăng nhập. */
export function AuthTitle({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <h1 id={id} className={classes.title}>
      {children}
    </h1>
  );
}

/** Vòng xoay nhỏ trong nút đang chờ máy chủ ("Đang kiểm tra…"). */
export function AuthSpinner({ small = false }: { small?: boolean }) {
  return <span aria-hidden="true" className={classes.spinner} data-small={small || undefined} />;
}

export interface AuthNoticeProps {
  tone: 'warning' | 'success' | 'danger';
  title: ReactNode;
  children?: ReactNode;
  /** Biểu tượng bên trái (22px); mặc định theo sắc thái. */
  icon?: ReactNode;
  role?: 'alert' | 'status';
  /** Rung nhẹ khi hiện (lỗi sau khi bấm gửi). */
  shake?: boolean;
}

/** Hộp thông báo trên thẻ kính tối: nền trong mờ theo sắc thái, tiêu đề đậm, một câu giải thích. */
export function AuthNotice({ tone, title, children, icon, role, shake = false }: AuthNoticeProps) {
  return (
    <div role={role} className={classes.notice} data-tone={tone} data-shake={shake || undefined}>
      <span className={classes.noticeIcon}>{icon ?? <NoticeIcon tone={tone} />}</span>
      <div className={classes.noticeBody}>
        <b className={classes.noticeTitle}>{title}</b>
        {children ? <div className={classes.noticeText}>{children}</div> : null}
      </div>
    </div>
  );
}

function NoticeIcon({ tone }: { tone: AuthNoticeProps['tone'] }) {
  if (tone === 'success') {
    return (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={classes.tick}>
        <circle cx="12" cy="12" r="9" />
        <path d="M8 12.5l3 3 5-6" />
      </svg>
    );
  }
  if (tone === 'warning') return <AuthClockIcon />;
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v6M12 16.5v.5" />
    </svg>
  );
}

/** Đồng hồ có kim quay (tạm dừng đăng nhập). */
export function AuthClockIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path className={classes.clockHand} d="M12 12V7" />
      <path d="M12 12l3 2" />
    </svg>
  );
}

/** Thanh đếm ngược trong hộp "Bạn đợi một chút rồi thử lại nhé". */
export function AuthLockBar({ left, total }: { left: number; total: number }) {
  return (
    <span aria-hidden="true" className={classes.lockRow}>
      <span className={classes.lockTrack}>
        <span className={classes.lockFill} style={{ width: `${Math.round((left / Math.max(total, 1)) * 100)}%` }} />
      </span>
      <span className={`${classes.lockText} vd-num`}>Còn {left} giây</span>
    </span>
  );
}
