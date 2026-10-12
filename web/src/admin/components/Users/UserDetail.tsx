import { ActionIcon, Button, Tabs } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';

import { adminUserQuery } from '@/api/admin';
import { isApiError } from '@/api/client';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconChevronLeft, IconClose, IconLock, IconMail, IconSearch } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { formatDate, formatDateTime, formatDayTime, initials } from '@/shared/format';

import { AdjustPanel } from './AdjustPanel';
import { BalancePanel } from './BalancePanel';
import { LedgerPanel } from './LedgerPanel';
import { StatusPanel } from './StatusPanel';
import classes from './Users.module.css';
import { DETAIL_TABS, isDetailTab, USER_STATUS_META, type DetailTab } from './usersModel';
import { VideosPanel } from './VideosPanel';

interface UserDetailProps {
  userId: string;
  tab: DetailTab;
  onTab: (tab: DetailTab) => void;
  onBack: () => void;
}

/**
 * Chi tiết một người dùng (F61–F63): hồ sơ, banner khi đang bị khoá, năm tab Số dư · Điều chỉnh credit ·
 * Lịch sử credit · Video · Trạng thái tài khoản (GET /admin/users/{id}).
 */
export function UserDetail({ userId, tab, onTab, onBack }: UserDetailProps) {
  const query = useQuery(adminUserQuery(userId));
  const detail = query.data;

  if (!detail) {
    if (query.isError) {
      if (isApiError(query.error) && query.error.status === 404) {
        return (
          <EmptyState
            iconTone="neutral"
            icon={<IconSearch size={24} />}
            title="Không tìm thấy người dùng này"
            description="Tài khoản có thể đã bị xoá hoặc đường dẫn đã cũ."
            actions={<Button onClick={onBack}>Về danh sách</Button>}
          />
        );
      }
      return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
    }
    return <LoadingState />;
  }

  const user = detail.user;
  const status = USER_STATUS_META[user.status];
  return (
    <section id="chi-tiet" aria-label="Chi tiết người dùng" className={classes.detail}>
      <section aria-labelledby="detail-name" className={classes.card}>
        <div className={classes.profile}>
          <div className={classes.profileMain}>
            <span aria-hidden="true" className={`${classes.avatar} ${classes.avatarLarge}`}>
              {initials(user.display_name)}
            </span>
            <div>
              <div className={classes.profileName}>
                <h2 id="detail-name" className={classes.profileTitle}>
                  {user.display_name}
                </h2>
                <span className={classes.pill} data-tone={status.tone}>
                  {status.label}
                </span>
                {user.role === 'admin' ? (
                  <span className={classes.pill} data-tone="warning">
                    Quản trị viên
                  </span>
                ) : null}
              </div>
              <div className={classes.email}>{user.email}</div>
              <p className={classes.profileMeta}>
                <span>Tham gia {formatDate(user.created_at)}</span>
                <span aria-hidden="true">·</span>
                <span>
                  Hoạt động gần nhất: {user.last_active_at ? formatDayTime(user.last_active_at) : 'chưa có'}
                </span>
              </p>
            </div>
          </div>
          <div className={classes.profileActions}>
            <Button
              component="a"
              href={`mailto:${user.email}`}
              variant="default"
              size="sm"
              leftSection={<IconMail size={16} />}
            >
              Gửi email
            </Button>
            <Button variant="default" size="sm" leftSection={<IconChevronLeft size={16} />} onClick={onBack}>
              Về danh sách
            </Button>
            <ActionIcon
              variant="subtle"
              color="gray"
              size={36}
              aria-label={`Đóng chi tiết ${user.display_name}`}
              onClick={onBack}
            >
              <IconClose size={18} />
            </ActionIcon>
          </div>
        </div>
        {user.status === 'locked' ? (
          <Notice
            tone="danger"
            icon={<IconLock size={20} />}
            title="Tài khoản này đang bị khoá"
            className={classes.lockBanner}
          >
            Lý do: {user.lock?.reason ?? 'Không ghi lý do'}.
            {user.lock ? (
              <>
                {' '}
                Khoá lúc {formatDateTime(user.lock.locked_at)}
                {user.lock.locked_by ? `, bởi ${user.lock.locked_by.display_name}` : ''}.
              </>
            ) : null}{' '}
            Người này không đăng nhập và lồng tiếng được cho tới khi bạn mở khoá ở thẻ “Trạng thái tài khoản”.
          </Notice>
        ) : null}
      </section>

      <Tabs value={tab} onChange={(value) => isDetailTab(value) && onTab(value)} keepMounted={false}>
        <Tabs.List aria-label="Chi tiết người dùng">
          {DETAIL_TABS.map((t) => (
            <Tabs.Tab
              key={t.value}
              value={t.value}
              rightSection={
                t.value === 'trang_thai' && user.status === 'locked' ? (
                  <span className={classes.pill} data-tone="danger">
                    Đã khoá
                  </span>
                ) : undefined
              }
            >
              {t.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
        <Tabs.Panel value="so_du" className={classes.panel}>
          <BalancePanel detail={detail} />
        </Tabs.Panel>
        <Tabs.Panel value="dieu_chinh" className={classes.panel}>
          <AdjustPanel detail={detail} />
        </Tabs.Panel>
        <Tabs.Panel value="lich_su" className={classes.panel}>
          <LedgerPanel detail={detail} />
        </Tabs.Panel>
        <Tabs.Panel value="video" className={classes.panel}>
          <VideosPanel detail={detail} />
        </Tabs.Panel>
        <Tabs.Panel value="trang_thai" className={classes.panel}>
          <StatusPanel detail={detail} />
        </Tabs.Panel>
      </Tabs>
    </section>
  );
}
