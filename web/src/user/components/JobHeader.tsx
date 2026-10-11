import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import { paths } from '@/shared/routes';

import classes from './JobHeader.module.css';

export interface JobHeaderProps {
  /** Tên video (đường dẫn "Dự án của tôi / Phim mẫu 01" và h1 cho trình đọc màn hình). */
  title: string;
  /** Thanh hành trình (trang của một video sau khi xử lý xong); trang Tải lên và xử lý không có. */
  journey?: ReactNode;
  /** Nút chính khi không có thanh hành trình (trang Tải lên và xử lý), căn phải. */
  actions?: ReactNode;
}

/**
 * Phần đầu trang của một video theo prototype: đường dẫn, h1 ẩn, rồi thanh hành trình kèm nút chính
 * (hoặc chỉ nút chính). Đặt ngay sau thanh trên cùng, trước <PageContainer>.
 */
export function JobHeader({ title, journey, actions }: JobHeaderProps) {
  return (
    <section aria-labelledby="video-title" className={classes.section}>
      <div className={classes.inner}>
        <nav aria-label="Vị trí" className={classes.crumbs}>
          <Link to={paths.jobs} className={classes.crumbLink}>
            Dự án của tôi
          </Link>
          <span aria-hidden="true">/</span>
          <span aria-current="page" className={classes.crumbCurrent}>
            {title}
          </span>
        </nav>
        <h1 id="video-title" className="vd-sr-only">
          {title}
        </h1>
        {journey}
        {!journey && actions ? <div className={classes.actions}>{actions}</div> : null}
      </div>
    </section>
  );
}
