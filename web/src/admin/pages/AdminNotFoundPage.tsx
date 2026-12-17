import { Button } from '@mantine/core';
import { Link } from 'react-router-dom';

import { EmptyState } from '@/shared/components/EmptyState';
import { IconSearch } from '@/shared/components/icons';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

/** Đường dẫn không có trong khu quản trị. */
export function AdminNotFoundPage() {
  usePageTitle('Không tìm thấy trang');
  return (
    <EmptyState
      iconTone="neutral"
      icon={<IconSearch size={24} />}
      title="Không tìm thấy trang này"
      description="Đường dẫn có thể đã cũ hoặc gõ nhầm."
      actions={
        <Button component={Link} to={paths.admin.dashboard}>
          Về Tổng quan
        </Button>
      }
    />
  );
}
