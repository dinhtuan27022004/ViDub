import { Button } from '@mantine/core';
import { Link } from 'react-router-dom';

import { EmptyState } from '@/shared/components/EmptyState';
import { IconSearch } from '@/shared/components/icons';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import classes from './NotFoundPage.module.css';

/** Đường dẫn không có trong app. */
export function NotFoundPage() {
  usePageTitle('Không tìm thấy trang');
  return (
    <main className={classes.main}>
      <EmptyState
        iconTone="neutral"
        icon={<IconSearch size={24} />}
        headingLevel={2}
        title="Không tìm thấy trang này"
        description="Đường dẫn có thể đã cũ hoặc gõ nhầm. Bạn về Trang chủ để tiếp tục nhé."
        actions={
          <Button component={Link} to={paths.home}>
            Về Trang chủ
          </Button>
        }
      />
    </main>
  );
}
