import { Button } from '@mantine/core';
import { isRouteErrorResponse, useRouteError } from 'react-router-dom';

import { usePageTitle } from '../hooks/usePageTitle';

import { ErrorState } from './ErrorState';
import classes from './RouteErrorPage.module.css';

/**
 * Trang lỗi khi một trang không vẽ được (lỗi bất ngờ, không nạp được phần mã của trang sau khi cập nhật bản
 * mới). Chỉ báo bằng lời, không hiện chi tiết kỹ thuật.
 */
export function RouteErrorPage() {
  const error = useRouteError();
  usePageTitle('Có lỗi');
  const notFound = isRouteErrorResponse(error) && error.status === 404;
  return (
    <div className={classes.page}>
      <ErrorState
        title={notFound ? 'Không tìm thấy trang này' : 'Chưa mở được trang này'}
        description={
          notFound
            ? 'Đường dẫn có thể đã cũ. Bạn quay lại trang trước nhé.'
            : 'Có thể ứng dụng vừa được cập nhật. Bạn tải lại trang để dùng bản mới nhất nhé.'
        }
        actions={
          <Button onClick={() => window.location.reload()} variant={notFound ? 'default' : 'filled'}>
            Tải lại trang
          </Button>
        }
      />
    </div>
  );
}
