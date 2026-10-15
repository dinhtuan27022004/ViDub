import { Button, Textarea } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { lockUser, unlockUser, type AdminUserDetail, type UserLockState } from '@/api/admin';
import { qk } from '@/api/queryKeys';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconCheckCircle, IconLock, IconUnlock } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatDateTime } from '@/shared/format';

import { KitBadge } from '../Dashboard/AdminKit';
import { kit } from '../Dashboard/kitStyle';
import { TechDetails } from '../TechDetails';

import classes from './Users.module.css';
import { lockReasonError, USER_STATUS_META } from './usersModel';

const FRIENDLY_LOCK_ERRORS = {
  FORBIDDEN: {
    title: 'Không khoá được tài khoản này',
    text: 'Tài khoản quản trị viên và tài khoản hệ thống không khoá được ở đây.',
  },
} as const;

/**
 * Tab "Trạng thái tài khoản" (F63): khoá (lý do bắt buộc, ít nhất 10 ký tự) hoặc mở khoá, mỗi việc có bước xác
 * nhận ngay dưới nút. POST /admin/users/{id}/lock | unlock; xong thì làm mới hồ sơ và danh sách.
 */
export function StatusPanel({ detail }: { detail: AdminUserDetail }) {
  const queryClient = useQueryClient();
  const user = detail.user;
  const name = user.display_name;
  const [lockOpen, setLockOpen] = useState(false);
  const [unlockOpen, setUnlockOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [tried, setTried] = useState(false);
  const [notice, setNotice] = useState('');

  const applyState = async (state: UserLockState) => {
    queryClient.setQueryData<AdminUserDetail>(qk.admin.users.detail(user.id), (prev) =>
      prev ? { ...prev, user: { ...prev.user, status: state.status, lock: state.lock ?? null } } : prev,
    );
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: qk.admin.users.detail(user.id) }),
      queryClient.invalidateQueries({ queryKey: qk.admin.users.lists() }),
    ]);
  };

  const lock = useMutation({
    mutationFn: (text: string) => lockUser(user.id, text),
    onSuccess: async (state) => {
      setLockOpen(false);
      setReason('');
      setTried(false);
      setNotice(`Đã khoá tài khoản của ${name}. Người này không đăng nhập được cho tới khi bạn mở khoá.`);
      await applyState(state);
    },
  });
  const unlock = useMutation({
    mutationFn: () => unlockUser(user.id),
    onSuccess: async (state) => {
      setUnlockOpen(false);
      setNotice(`Đã mở khoá tài khoản của ${name}. Người này đăng nhập và lồng tiếng lại được như bình thường.`);
      await applyState(state);
    },
  });

  const status = USER_STATUS_META[user.status];
  const reasonErr = tried ? lockReasonError(reason) : '';
  const isAdmin = user.role === 'admin';

  const confirmLock = () => {
    setTried(true);
    if (lockReasonError(reason)) return;
    lock.mutate(reason.trim());
  };

  return (
    <section aria-labelledby="status-title" className={`${kit.card} ${kit.pad} vd-fade-up`}>
      <div className={kit.headRow}>
        <h3 id="status-title" className={kit.title}>
          Trạng thái tài khoản
        </h3>
        <KitBadge tone={status.tone} dot>
          {status.label}
        </KitBadge>
      </div>
      {notice ? (
        <Notice tone="success" icon={<IconCheckCircle size={20} />}>
          {notice}
        </Notice>
      ) : null}

      {user.status === 'active' ? (
        <div className={classes.statusBlock}>
          <p className={classes.statusText}>{name} đăng nhập và lồng tiếng bình thường.</p>
          <p className={classes.muted}>
            Khi bị khoá, người này không đăng nhập được nữa. Số dư và video vẫn được giữ nguyên, bạn mở khoá lại được
            bất cứ lúc nào.
          </p>
          {isAdmin ? (
            <Notice tone="neutral">
              Đây là tài khoản quản trị viên nên không khoá được ở đây.
            </Notice>
          ) : !lockOpen ? (
            <Button
              className={classes.actionRow}
              variant="outline"
              color="red"
              leftSection={<IconLock size={18} />}
              onClick={() => {
                setLockOpen(true);
                setNotice('');
                setReason('');
                setTried(false);
                lock.reset();
              }}
            >
              Khoá tài khoản
            </Button>
          ) : (
            <div
              role="alertdialog"
              aria-labelledby="lock-title"
              aria-describedby="lock-desc"
              className={`${classes.confirm} ${classes.actionRow}`}
              data-tone="danger"
            >
              <h4 id="lock-title" className={classes.confirmTitle}>
                Khoá tài khoản của {name}?
              </h4>
              <p id="lock-desc" className={classes.confirmText}>
                Người này sẽ không đăng nhập và lồng tiếng được nữa. Video đang xử lý vẫn chạy xong, số dư được giữ
                nguyên.
              </p>
              <Textarea
                id="lock-reason"
                label={
                  <>
                    Lý do khoá <span className={classes.optional}>(bắt buộc)</span>
                  </>
                }
                placeholder="Ví dụ: Nghi dùng chung tài khoản"
                rows={2}
                value={reason}
                onChange={(event) => setReason(event.currentTarget.value)}
                error={reasonErr || undefined}
                description={reasonErr ? undefined : 'Chỉ nhóm quản trị thấy lý do này.'}
                errorProps={{ role: 'alert' }}
                inputWrapperOrder={['label', 'input', 'description', 'error']}
              />
              {lock.isError ? (
                <ErrorState variant="inline" error={lock.error} overrides={FRIENDLY_LOCK_ERRORS} />
              ) : null}
              <div className={classes.confirmActions}>
                <Button variant="default" disabled={lock.isPending} onClick={() => setLockOpen(false)}>
                  Giữ nguyên
                </Button>
                <Button color="red" loading={lock.isPending} onClick={confirmLock}>
                  Khoá tài khoản
                </Button>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className={classes.statusBlock}>
          <dl className={classes.lockFacts}>
            <dt>Lý do khoá</dt>
            <dd>{user.lock?.reason ?? 'Không ghi lý do'}</dd>
            <dt>Khoá lúc</dt>
            <dd>{user.lock ? formatDateTime(user.lock.locked_at) : '—'}</dd>
            <dt>Người khoá</dt>
            <dd>{user.lock?.locked_by?.display_name ?? '—'}</dd>
          </dl>
          {!unlockOpen ? (
            <Button
              className={classes.actionRow}
              leftSection={<IconUnlock size={18} />}
              onClick={() => {
                setUnlockOpen(true);
                setNotice('');
                unlock.reset();
              }}
            >
              Mở khoá tài khoản
            </Button>
          ) : (
            <div
              role="alertdialog"
              aria-labelledby="unlock-title"
              aria-describedby="unlock-desc"
              className={classes.confirm}
              data-tone="primary"
            >
              <h4 id="unlock-title" className={classes.confirmTitle}>
                Mở khoá tài khoản của {name}?
              </h4>
              <p id="unlock-desc" className={classes.confirmText}>
                Người này sẽ đăng nhập và lồng tiếng lại được như bình thường. Lý do khoá cũ vẫn được lưu lại.
              </p>
              {unlock.isError ? <ErrorState variant="inline" error={unlock.error} /> : null}
              <div className={classes.confirmActions}>
                <Button variant="default" disabled={unlock.isPending} onClick={() => setUnlockOpen(false)}>
                  Giữ khoá
                </Button>
                <Button loading={unlock.isPending} onClick={() => unlock.mutate()}>
                  Mở khoá
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
      <TechDetails
        lines={[
          `user_id ${user.id} · role ${user.role} · tạo lúc ${formatDateTime(user.created_at)}`,
          `status ${user.status}${user.lock ? ` · locked_at ${user.lock.locked_at}` : ''}${user.last_active_at ? ` · last_active_at ${user.last_active_at}` : ''}`,
        ]}
      />
    </section>
  );
}
