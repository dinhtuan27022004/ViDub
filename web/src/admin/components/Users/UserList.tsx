import { Button, NativeSelect, SegmentedControl, TextInput } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import { adminStatsQuery, adminUsersQuery, type AdminUserSort } from '@/api/admin';
import { EmptyState } from '@/shared/components/EmptyState';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconChevronRight, IconSearch } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Pager } from '@/shared/components/Pager';
import { formatDate, formatDayTime, formatNumber, initials } from '@/shared/format';

import classes from './Users.module.css';
import { listFoot, noResult, SORT_OPTIONS, USER_STATUS_META, type StatusFilter } from './usersModel';

export const USERS_PAGE_SIZE = 20;

export interface UserListState {
  q: string;
  status: StatusFilter;
  sort: AdminUserSort;
  page: number;
}

interface UserListProps {
  state: UserListState;
  onChange: (patch: Partial<UserListState>) => void;
  selectedId: string | null;
  onOpen: (userId: string) => void;
}

/**
 * Danh sách người dùng (F61): ô số liệu, tìm theo tên hoặc email, lọc Hoạt động / Đã khoá, sắp xếp, bảng có phân
 * trang. Tìm, lọc và sắp xếp chạy ở máy chủ (GET /admin/users); số của từng bộ lọc là total của danh sách đó.
 */
export function UserList({ state, onChange, selectedId, onOpen }: UserListProps) {
  const [text, setText] = useState(state.q);
  const debounced = useDebounced(text.trim(), 300);
  const lastSent = useRef(debounced);
  // Gõ xong 0,3 giây mới tìm, và về trang 1. Chỉ gửi khi chữ trong ô đổi (nút "Xoá tìm kiếm" tự đặt q).
  useEffect(() => {
    // Chỉ khi chữ đã đứng yên (giá trị trễ bằng chữ đang có) và khác lần gửi trước.
    if (debounced !== text.trim() || debounced === lastSent.current) return;
    lastSent.current = debounced;
    if (debounced !== state.q) onChange({ q: debounced, page: 1 });
  }, [debounced, text, state.q, onChange]);

  const list = useQuery(
    adminUsersQuery({
      q: state.q || undefined,
      status: state.status === 'all' ? undefined : state.status,
      sort: state.sort,
      page: state.page,
      page_size: USERS_PAGE_SIZE,
    }),
  );
  // Số của ba bộ lọc (toàn hệ thống, không tính ô tìm).
  const all = useQuery(adminUsersQuery({ page_size: 1 }));
  const active = useQuery(adminUsersQuery({ status: 'active', page_size: 1 }));
  const locked = useQuery(adminUsersQuery({ status: 'locked', page_size: 1 }));
  const stats = useQuery(adminStatsQuery('14d'));

  const count = (n: number | undefined) => (n === undefined ? '…' : formatNumber(n));
  const totalUsers = stats.data?.tiles.users_total ?? all.data?.total;
  const rows = list.data?.items ?? [];
  const pageCount = list.data ? Math.max(1, Math.ceil(list.data.total / USERS_PAGE_SIZE)) : 1;
  const empty = noResult(state.q, state.status);

  return (
    <>
      <div className={classes.tiles}>
        <div className={classes.tile}>
          <div className={classes.tileLabel}>Người dùng</div>
          <div className={classes.tileValue}>{count(totalUsers)}</div>
          {stats.data ? (
            <div className={classes.tileNote} data-tone="success">
              +{formatNumber(stats.data.tiles.users_new_this_week)} người mới tuần này
            </div>
          ) : null}
        </div>
        <div className={classes.tile}>
          <div className={classes.tileLabel}>Đang hoạt động</div>
          <div className={classes.tileValue}>{count(active.data?.total)}</div>
          <div className={classes.tileNote}>Đăng nhập và lồng tiếng bình thường</div>
        </div>
        <div className={classes.tile}>
          <div className={classes.tileLabel}>Đã khoá</div>
          <div className={classes.tileValue}>{count(locked.data?.total)}</div>
          <div className={classes.tileNote}>Không đăng nhập được cho tới khi mở khoá</div>
        </div>
      </div>

      <section aria-labelledby="users-title" className={classes.card}>
        <div className={classes.sectionHead}>
          <h2 id="users-title" className={classes.cardTitle}>
            Danh sách người dùng
          </h2>
        </div>
        <div className={classes.filters}>
          <TextInput
            className={classes.search}
            type="search"
            label="Tìm theo tên hoặc email"
            placeholder="Tìm tên hoặc email"
            leftSection={<IconSearch size={18} />}
            value={text}
            onChange={(event) => setText(event.currentTarget.value)}
          />
          <div className={classes.segScroll}>
            <SegmentedControl
              aria-label="Lọc theo trạng thái tài khoản"
              value={state.status}
              onChange={(value) => onChange({ status: value as StatusFilter, page: 1 })}
              data={[
                { value: 'all', label: <FilterLabel label="Tất cả" count={count(all.data?.total)} /> },
                { value: 'active', label: <FilterLabel label="Hoạt động" count={count(active.data?.total)} /> },
                { value: 'locked', label: <FilterLabel label="Đã khoá" count={count(locked.data?.total)} /> },
              ]}
            />
          </div>
          <NativeSelect
            className={classes.sort}
            label="Sắp xếp"
            value={state.sort}
            onChange={(event) => onChange({ sort: event.currentTarget.value as AdminUserSort, page: 1 })}
            data={SORT_OPTIONS.map((o) => ({ value: o.value, label: o.label }))}
          />
        </div>

        {list.isError && !list.data ? (
          <ErrorState variant="inline" error={list.error} onRetry={() => void list.refetch()} />
        ) : !list.data ? (
          <LoadingState variant="inline" />
        ) : rows.length === 0 ? (
          <EmptyState
            headingLevel={3}
            iconTone="neutral"
            icon={<IconSearch size={22} />}
            title={empty.title}
            description={empty.text}
            actions={
              <Button
                variant="default"
                onClick={() => {
                  setText('');
                  lastSent.current = '';
                  onChange({ q: '', status: 'all', page: 1 });
                }}
              >
                {empty.button}
              </Button>
            }
          />
        ) : (
          <div className={classes.tableFrame}>
            <div role="table" aria-label="Người dùng" aria-busy={list.isFetching || undefined} className={classes.table}>
              <div role="rowgroup">
                <div role="row" className={`${classes.row} ${classes.headRow}`}>
                  <span role="columnheader">Tên và email</span>
                  <span role="columnheader" className={classes.right}>
                    Số dư credit
                  </span>
                  <span role="columnheader" className={classes.right}>
                    Video
                  </span>
                  <span role="columnheader">Ngày tham gia</span>
                  <span role="columnheader">Hoạt động gần nhất</span>
                  <span role="columnheader">Trạng thái</span>
                  <span role="columnheader" className={classes.right}>
                    Chi tiết
                  </span>
                </div>
              </div>
              <div role="rowgroup">
                {rows.map((u) => {
                  const current = u.id === selectedId;
                  const status = USER_STATUS_META[u.status];
                  return (
                    <div role="row" key={u.id} className={classes.row} data-current={current || undefined}>
                      <span role="cell" className={classes.person}>
                        <span aria-hidden="true" className={classes.avatar}>
                          {initials(u.display_name)}
                        </span>
                        <span className={classes.names}>
                          <span className={classes.name}>
                            {u.display_name}
                            {u.role === 'admin' ? ' · Quản trị viên' : ''}
                          </span>
                          <span className={classes.email}>{u.email}</span>
                        </span>
                      </span>
                      <span role="cell" className={`${classes.right} ${classes.balanceCell}`}>
                        <span className={classes.num}>{formatNumber(u.balance)}</span>
                        {u.held > 0 ? (
                          <span className={classes.heldShort}>Giữ tạm {formatNumber(u.held)} credit</span>
                        ) : null}
                      </span>
                      <span role="cell" className={`${classes.right} ${classes.num}`}>
                        {formatNumber(u.jobs)}
                      </span>
                      <span role="cell">{formatDate(u.created_at)}</span>
                      <span role="cell">{u.last_active_at ? formatDayTime(u.last_active_at) : 'Chưa hoạt động'}</span>
                      <span role="cell">
                        <span className={classes.pill} data-tone={status.tone}>
                          {status.label}
                        </span>
                      </span>
                      <span role="cell" className={classes.right}>
                        <Button
                          variant="default"
                          size="sm"
                          aria-current={current || undefined}
                          aria-label={`Xem chi tiết ${u.display_name}`}
                          rightSection={<IconChevronRight size={16} />}
                          onClick={() => onOpen(u.id)}
                        >
                          Xem
                        </Button>
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}
        {list.data && rows.length > 0 ? (
          <>
            <p aria-live="polite" className={classes.foot}>
              {listFoot({
                query: state.q,
                shown: rows.length,
                total: list.data.total,
                filter: state.status,
                sort: state.sort,
              })}
            </p>
            <div className={classes.pagerWrap}>
              <Pager
                page={state.page}
                pageCount={pageCount}
                onChange={(page) => onChange({ page })}
                label="Trang danh sách người dùng"
                disabled={list.isFetching}
              />
            </div>
          </>
        ) : null}
      </section>
    </>
  );
}

function FilterLabel({ label, count }: { label: string; count: string }) {
  return (
    <span>
      {label}
      <span className={classes.segmentCount}>{count}</span>
    </span>
  );
}

/** Giá trị trễ `delay` ms sau lần đổi cuối (gõ tìm kiếm). */
function useDebounced(value: string, delay: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}
