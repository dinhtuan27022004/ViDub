import { Button, Tabs } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';

import { adminUserQuery } from '@/api/admin';
import { isApiError } from '@/api/client';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconChevronLeft, IconClose, IconLock, IconMail, IconSearch } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatDate, formatDateTime, formatDayTime, initials } from '@/shared/format';

import { Avatar, Bone, KitBadge, KitTabsList, SkeletonBlocks } from '../Dashboard/AdminKit';
import { avatarColor } from '../Dashboard/dashboardModel';
import { kit } from '../Dashboard/kitStyle';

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
          <section role="alert" className={`${kit.card} vd-fade-up`}>
            <EmptyState
              iconTone="neutral"
              icon={<IconSearch size={24} />}
              title="Không tìm thấy người dùng này"
              description="Tài khoản có thể đã bị xoá hoặc đường dẫn đã cũ."
              actions={<Button onClick={onBack}>Về danh sách</Button>}
            />
          </section>
        );
      }
      return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
    }
    return (
      <SkeletonBlocks
        rows={
          <>
            <Bone height={150} />
            <Bone height={56} width="min(760px, 100%)" radius={14} />
            <Bone height={420} />
          </>
        }
      />
    );
  }

  const user = detail.user;
  const status = USER_STATUS_META[user.status];
  return (
    <section id="chi-tiet" aria-label="Chi tiết người dùng" className={classes.detail}>
      <section aria-labelledby="detail-name" className={`${kit.card} ${kit.pad} vd-fade-up`}>
        <div className={classes.profile}>
          <div className={classes.profileMain}>
            <Avatar
              text={initials(user.display_name)}
              color={avatarColor(user.display_name)}
              className={classes.avatarLarge}
            />
            <div>
              <div className={classes.profileName}>
                <h2 id="detail-name" className={classes.profileTitle}>
                  {user.display_name}
                </h2>
                <KitBadge tone={status.tone} dot>
                  {status.label}
                </KitBadge>
                {user.role === 'admin' ? <KitBadge tone="warning">Quản trị viên</KitBadge> : null}
              </div>
              <div className={classes.profileEmail}>{user.email}</div>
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
            <button
              type="button"
              className={classes.iconButton}
              aria-label={`Đóng chi tiết ${user.display_name}`}
              onClick={onBack}
            >
              <IconClose size={18} />
            </button>
          </div>
        </div>
        {user.status === 'locked' ? (
          <Notice tone="danger" icon={<IconLock size={20} />} title="Tài khoản này đang bị khoá">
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
        <KitTabsList
          label="Chi tiết người dùng"
          variant="line"
          className="vd-fade-up"
          items={DETAIL_TABS.map((t) => ({
            value: t.value,
            label: t.label,
            extra:
              t.value === 'trang_thai' && user.status === 'locked' ? (
                <KitBadge tone="danger" size="sm">
                  Đã khoá
                </KitBadge>
              ) : undefined,
          }))}
        />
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
