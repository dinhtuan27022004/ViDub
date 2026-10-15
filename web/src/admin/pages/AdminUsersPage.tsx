import { useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';

import { usePageTitle } from '@/shared/hooks/usePageTitle';

import { AdminPageHeader } from '../components/AdminPageHeader';
import { UserDetail } from '../components/Users/UserDetail';
import { UserList, type UserListState } from '../components/Users/UserList';
import { isDetailTab, isSort, isStatusFilter, type DetailTab } from '../components/Users/usersModel';

/** Tham số trên URL: ?user=<id>&tab=<tab> mở chi tiết; ?q=&status=&sort=&page= giữ bộ lọc của danh sách. */
const P = { user: 'user', tab: 'tab', q: 'q', status: 'status', sort: 'sort', page: 'page' } as const;

/**
 * /admin/users — Người dùng (F61–F63; prototype AdminUsersGold.dc.html): danh sách có tìm, lọc, sắp xếp; chi tiết một
 * người mở ngay trên trang (kế hoạch không có route con, dùng ?user=) với số dư, điều chỉnh credit có lý do và
 * bước xem lại, lịch sử credit dùng chung, video chỉ đọc, khoá và mở khoá.
 */
export function AdminUsersPage() {
  usePageTitle('Người dùng');
  const [params, setParams] = useSearchParams();
  const userId = params.get(P.user);
  const tabParam = params.get(P.tab);
  const tab: DetailTab = isDetailTab(tabParam) ? tabParam : 'so_du';
  const statusParam = params.get(P.status);
  const sortParam = params.get(P.sort);
  const pageParam = Number(params.get(P.page) ?? '1');
  const listState: UserListState = {
    q: params.get(P.q) ?? '',
    status: isStatusFilter(statusParam) ? statusParam : 'all',
    sort: isSort(sortParam) ? sortParam : 'last_active_at',
    page: Number.isInteger(pageParam) && pageParam > 0 ? pageParam : 1,
  };

  const update = useCallback(
    (patch: Record<string, string | null>, replace = true) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const [key, value] of Object.entries(patch)) {
            if (value === null || value === '') next.delete(key);
            else next.set(key, value);
          }
          return next;
        },
        { replace },
      );
    },
    [setParams],
  );

  const onListChange = useCallback(
    (patch: Partial<UserListState>) => {
      const out: Record<string, string | null> = {};
      if (patch.q !== undefined) out[P.q] = patch.q;
      if (patch.status !== undefined) out[P.status] = patch.status === 'all' ? null : patch.status;
      if (patch.sort !== undefined) out[P.sort] = patch.sort === 'last_active_at' ? null : patch.sort;
      if (patch.page !== undefined) out[P.page] = patch.page === 1 ? null : String(patch.page);
      update(out);
    },
    [update],
  );

  return (
    <>
      <AdminPageHeader title="Người dùng" />
      {userId ? (
        <UserDetail
          key={userId}
          userId={userId}
          tab={tab}
          onTab={(next) => update({ [P.tab]: next === 'so_du' ? null : next })}
          onBack={() => update({ [P.user]: null, [P.tab]: null }, false)}
        />
      ) : (
        <UserList
          state={listState}
          onChange={onListChange}
          selectedId={null}
          onOpen={(id) => update({ [P.user]: id, [P.tab]: null }, false)}
        />
      )}
    </>
  );
}
