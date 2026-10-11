import type { ReactNode } from 'react';

import classes from './AuthLayout.module.css';

export interface AuthLayoutProps {
  /** Cột trái: logo và một câu giới thiệu. */
  aside: ReactNode;
  /** Nội dung thẻ bên phải (tiêu đề h1 + form). */
  children: ReactNode;
  /** id của tiêu đề trong thẻ (aria-labelledby). */
  labelledBy?: string;
}

/** Bố cục trang đăng nhập (người dùng và quản trị) theo prototype: logo và câu giới thiệu bên trái, thẻ bên phải. */
export function AuthLayout({ aside, children, labelledBy }: AuthLayoutProps) {
  return (
    <div className={classes.page}>
      <main className={classes.main}>
        <div className={classes.aside}>{aside}</div>
        <section aria-labelledby={labelledBy} className={classes.card}>
          {children}
        </section>
      </main>
    </div>
  );
}

/** Câu giới thiệu lớn ở cột trái. */
export function AuthLead({ children }: { children: ReactNode }) {
  return <p className={classes.lead}>{children}</p>;
}

/** Tiêu đề h1 trong thẻ đăng nhập. */
export function AuthTitle({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <h1 id={id} className={classes.title}>
      {children}
    </h1>
  );
}
