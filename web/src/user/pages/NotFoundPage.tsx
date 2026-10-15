import { Link } from 'react-router-dom';

import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import classes from './NotFoundPage.module.css';

/** Số khung phim nét đứt trên mỗi dải trượt (nhân đôi để trượt liền mạch). */
const FRAMES = Array.from({ length: 24 }, (_, i) => i);

/**
 * Đường dẫn không có trong app (prototype NotFoundGold.dc.html): trang điện ảnh luôn nền tối, khung hình phim mờ
 * trôi chậm, vệt đèn chiếu quét qua lại, hai dải khung phim trống, hộp thông báo viền sáng chạy quanh.
 */
export function NotFoundPage() {
  usePageTitle('Không tìm thấy trang');
  return (
    <div className={classes.page}>
      <div aria-hidden="true" className={classes.backdrop}>
        <div className={classes.shot} />
        <div className={classes.beam} />
        <div className={classes.strip} data-side="top">
          {FRAMES.map((i) => (
            <span key={i} className={classes.frame} />
          ))}
        </div>
        <div className={classes.strip} data-side="bottom">
          {FRAMES.map((i) => (
            <span key={i} className={classes.frame} />
          ))}
        </div>
        <div className={classes.vignette} />
      </div>

      <main className={classes.main}>
        <section aria-labelledby="not-found-title" className={classes.box}>
          <span aria-hidden="true" className={classes.icon}>
            <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-4-4" />
            </svg>
          </span>
          <h2 id="not-found-title" className={classes.title}>
            Không tìm thấy trang này
          </h2>
          <p className={classes.text}>Đường dẫn có thể đã cũ hoặc gõ nhầm. Bạn về Trang chủ để tiếp tục nhé.</p>
          <div className={classes.actions}>
            <Link to={paths.home} className={classes.button}>
              <svg className={classes.chev} width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M15 6l-6 6 6 6" />
              </svg>
              Về Trang chủ
            </Link>
          </div>
        </section>
      </main>
    </div>
  );
}
