import { usePageTitle } from '@/shared/hooks/usePageTitle';

import classes from './HomePage.module.css';

/**
 * / — Trang giới thiệu công khai (F71): giới thiệu lồng tiếng Việt cho phim tiếng Anh và tiếng Trung, nút Dùng thử,
 * 6 thẻ chức năng, video demo 3 phim mẫu. Trang tĩnh, không gọi API (prototype Home.dc.html).
 */
export function HomePage() {
  usePageTitle(null);
  return (
    <main className={classes.main}>
      <h1 className={classes.title}>Lồng tiếng Việt cho phim tiếng Anh và tiếng Trung</h1>
    </main>
  );
}
