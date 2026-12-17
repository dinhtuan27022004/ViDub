import { Outlet } from 'react-router-dom';

import classes from './AppShell.module.css';
import { TopBar } from './TopBar';

/**
 * Khung khu người dùng: thanh trên cùng rồi tới nội dung trang. Trang tự đặt <PageContainer> (hoặc
 * <JobHeader> + <PageContainer> với trang của một video).
 */
export function AppShell() {
  return (
    <div className={classes.shell}>
      <TopBar />
      <Outlet />
    </div>
  );
}
