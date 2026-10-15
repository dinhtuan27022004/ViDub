import { Button, Switch } from '@mantine/core';
import { useMutation, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { useState } from 'react';

import { updatePack, type AdminPack, type AdminPacksResponse } from '@/api/adminBilling';
import { qk } from '@/api/queryKeys';
import { ConfirmDialog } from '@/shared/components/ConfirmDialog';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconPlus } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { formatMoney, formatNumber } from '@/shared/format';

import { KitBadge } from '../Dashboard/AdminKit';
import { delay } from '../Dashboard/kitStyle';
import { TechDetails } from '../TechDetails';

import classes from './Billing.module.css';
import { switchClassNames } from './switchStyle';
import { PACK_ERRORS, perCreditLabel, type MonthRange } from './billingModel';
import { PackEditor } from './PackEditor';


export interface PacksPanelProps {
  month: MonthRange;
  packsQuery: UseQueryResult<AdminPacksResponse>;
  /** Số đơn thành công trong tháng của từng gói (id → số); null khi chưa tính xong. */
  soldThisMonth: ReadonlyMap<string, number> | null;
}

/** Tab Gói credit: bảng gói (bật tắt Đang bán có xác nhận, sửa), thêm gói, xem trước thẻ gói. */
export function PacksPanel({ month, packsQuery, soldThisMonth }: PacksPanelProps) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<AdminPack | 'new' | null>(null);
  const [offAsk, setOffAsk] = useState<AdminPack | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [warn, setWarn] = useState<string | null>(null);

  const toggle = useMutation({
    mutationFn: ({ pack, active }: { pack: AdminPack; active: boolean }) => updatePack(pack.id, { is_active: active }),
    onSuccess: (next) => {
      queryClient.setQueryData<AdminPacksResponse>(qk.admin.billing.packs(), (old) =>
        old ? { packs: old.packs.map((p) => (p.id === next.id ? next : p)) } : old,
      );
      void queryClient.invalidateQueries({ queryKey: qk.billing.packs() });
      setOffAsk(null);
      setWarn(null);
      setNote(
        next.is_active
          ? `${next.name} được bán trở lại. Người dùng thấy gói này ở trang Credit.`
          : `Đã ngừng bán ${next.name}. Ai đã mua vẫn giữ nguyên credit.`,
      );
    },
  });

  if (!packsQuery.data) {
    return packsQuery.error ? (
      <ErrorState error={packsQuery.error} onRetry={() => void packsQuery.refetch()} />
    ) : (
      <LoadingState label="Đang tải các gói credit…" />
    );
  }
  const packs = packsQuery.data.packs;
  const onSale = packs.filter((p) => p.is_active).length;

  const askToggle = (pack: AdminPack) => {
    setNote(null);
    toggle.reset();
    if (pack.is_active) {
      if (onSale <= 1) {
        setOffAsk(null);
        setWarn('Cần ít nhất một gói đang bán để người dùng nạp được credit.');
        return;
      }
      setWarn(null);
      setOffAsk(pack);
      return;
    }
    setOffAsk(null);
    setWarn(null);
    toggle.mutate({ pack, active: true });
  };

  const toggleError = toggle.error ? friendlyError(toggle.error, PACK_ERRORS) : null;

  return (
    <section aria-labelledby="packs-title" className={`${classes.card} vd-fade-up`}>
      <div className={classes.cardHead}>
        <div>
          <h2 id="packs-title" className={classes.h2}>
            Gói credit
          </h2>
          <p className={classes.sub}>
            {onSale} trên {packs.length} gói đang bán. Người dùng thấy các gói đang bán ở trang Credit, theo thứ tự dưới
            đây.
          </p>
        </div>
        <Button
          leftSection={<IconPlus size={18} strokeWidth={2.2} />}
          onClick={() => {
            setNote(null);
            setWarn(null);
            setOffAsk(null);
            setEditing('new');
          }}
          disabled={editing !== null}
        >
          Thêm gói
        </Button>
      </div>

      {editing !== null ? (
        <PackEditor
          pack={editing === 'new' ? null : editing}
          packs={packs}
          onClose={() => setEditing(null)}
          onSaved={(message) => {
            setEditing(null);
            setNote(message);
          }}
        />
      ) : (
        <>
          <div className={classes.tableWrap}>
            <table className={classes.table} aria-label="Các gói credit">
              <thead>
                <tr>
                  <th scope="col">Gói</th>
                  <th scope="col">Số credit</th>
                  <th scope="col">Giá bán</th>
                  <th scope="col">Giá mỗi credit</th>
                  <th scope="col">Đã bán tháng {month.month}</th>
                  <th scope="col">Đang bán</th>
                  <th scope="col">
                    <span className="vd-sr-only">Sửa</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {packs.map((p, i) => (
                  <tr
                    key={p.id}
                    className="vd-fade-up"
                    style={delay(i * 50)}
                    data-selected={offAsk?.id === p.id ? '' : undefined}
                    data-off={p.is_active ? undefined : ''}
                  >
                    <td>
                      <span className={classes.packName}>
                        <span>{p.name}</span>
                        {p.badge ? (
                          <KitBadge tone="success" size="sm">
                            {p.badge}
                          </KitBadge>
                        ) : null}
                      </span>
                      {!p.is_active ? <span className={classes.packOff}>Người dùng không thấy gói này</span> : null}
                    </td>
                    <td className={classes.num}>{formatNumber(p.credits)}</td>
                    <td className={classes.num}>{formatMoney(p.price_vnd)}</td>
                    <td className={classes.num}>{perCreditLabel(p.price_vnd, p.credits)}</td>
                    <td className={classes.num}>
                      {soldThisMonth ? formatNumber(soldThisMonth.get(p.id) ?? 0) : '—'}
                    </td>
                    <td>
                      <Switch
                        classNames={switchClassNames}
                        withThumbIndicator={false}
                        checked={p.is_active}
                        aria-label={`Đang bán ${p.name}`}
                        label={
                          <span aria-hidden="true" className={classes.switchText}>
                            {p.is_active ? 'Đang bán' : 'Đã ngừng bán'}
                          </span>
                        }
                        disabled={toggle.isPending}
                        onChange={() => askToggle(p)}
                      />
                    </td>
                    <td>
                      <Button
                        variant="default"
                        size="sm"
                        aria-label={`Sửa ${p.name}`}
                        onClick={() => {
                          setNote(null);
                          setWarn(null);
                          setOffAsk(null);
                          setEditing(p);
                        }}
                      >
                        Sửa
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {packs.length === 0 ? <p className={classes.sub}>Chưa có gói nào. Bạn bấm “Thêm gói” để tạo gói đầu tiên.</p> : null}
          {note ? (
            <Notice tone="success">
              {note}
            </Notice>
          ) : null}
          {warn ? (
            <Notice tone="warning" role="alert">
              {warn}
            </Notice>
          ) : null}
          {toggleError ? (
            <Notice tone="danger" role="alert" title={toggleError.title}>
              {toggleError.text}
            </Notice>
          ) : null}
          <ConfirmDialog
            opened={offAsk !== null}
           
            icon="stop"
            title={offAsk ? `Ngừng bán ${offAsk.name}?` : ''}
            description="Người dùng sẽ không thấy gói này ở trang Credit nữa. Ai đã mua vẫn giữ nguyên credit. Bạn bật lại được bất cứ lúc nào."
            cancelLabel="Vẫn bán"
            confirmLabel="Ngừng bán"
            loading={toggle.isPending}
            onCancel={() => setOffAsk(null)}
            onConfirm={() => offAsk && toggle.mutate({ pack: offAsk, active: false })}
          />
        </>
      )}
      <TechDetails
        lines={packs.map(
          (p) =>
            `${p.id} · credits ${p.credits} · price_vnd ${p.price_vnd} · is_active ${p.is_active} · sort_order ${p.sort_order} · orders_succeeded ${p.orders_succeeded}${p.badge ? ` · badge "${p.badge}"` : ''}`,
        )}
      />
    </section>
  );
}
