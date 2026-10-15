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
 * Phần đầu trang của một video theo prototype "Đỏ nhung":
 * - có thanh hành trình (SpeakersGold, EditorGold): đường dẫn, h1 ẩn, rồi thanh hành trình kèm nút chính, nằm trên
 *   nền trang;
 * - không có (UploadGold, trang Tải lên và xử lý): dải nền mặt thẻ có viền dưới, đường dẫn bên trái và nút chính bên
 *   phải cùng hàng (điện thoại xuống dòng).
 * Đặt ngay sau thanh trên cùng, trước <PageContainer> (data-job-header để PageContainer ngay sau thu lề trên lại).
 */
export function JobHeader({ title, journey, actions }: JobHeaderProps) {
  const showActions = !journey && Boolean(actions);
  return (
    <section
      aria-labelledby="video-title"
      className={classes.section}
      data-job-header=""
      data-variant={journey ? 'journey' : 'strip'}
    >
      <div className={classes.inner}>
        <div className={classes.lead}>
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
        </div>
        {showActions ? <div className={classes.actions}>{actions}</div> : null}
        {journey ? <div className={classes.journey}>{journey}</div> : null}
      </div>
    </section>
  );
}
