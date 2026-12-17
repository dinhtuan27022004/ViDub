import { Button } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import {
  findTransaction,
  refundOrder,
  type AdminPack,
  type TransactionItem,
} from '@/api/adminBilling';
import { qk } from '@/api/queryKeys';
import { ConfirmDialog } from '@/shared/components/ConfirmDialog';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconChevronLeft, IconClose, IconRefresh, IconUsers } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError, type FriendlyError } from '@/shared/errors';
import { formatDate, formatMoney, formatNumber, formatTime } from '@/shared/format';
import { paths } from '@/shared/routes';

import { KitBadge } from '../Dashboard/AdminKit';
import { kit } from '../Dashboard/kitStyle';
import { TechDetails } from '../TechDetails';

import classes from './Billing.module.css';
import { METHOD_LABEL, ORDER_STATUS_LABEL, ORDER_STATUS_TONE, PROVIDER_LABEL, monthOf, type MonthRange } from './billingModel';

const REFUND_ERRORS: Record<string, FriendlyError> = {
  ORDER_NOT_REFUNDABLE: {
    title: 'Giao dịch này không hoàn tiền được',
    text: 'Chỉ giao dịch thành công mới hoàn tiền được. Bạn về danh sách để xem trạng thái mới nhất.',
  },
  ADJUSTMENT_EXCEEDS_BALANCE: {
    title: 'Số dư của người dùng không đủ để thu lại credit',
    text: 'Người dùng đã dùng bớt credit của gói này. Bạn điều chỉnh credit ở trang Người dùng trước rồi hoàn tiền.',
  },
  ORDER_NOT_FOUND: {
    title: 'Không tìm thấy giao dịch này',
    text: 'Giao dịch có thể đã bị xoá. Bạn về danh sách giao dịch để xem lại.',
  },
};

export interface TransactionDetailProps {
  transaction: TransactionItem;
  packs: readonly AdminPack[];
  month: MonthRange;
  simulated: boolean;
  onBack: () => void;
  onChange: (next: TransactionItem) => void;
}

/** Chi tiết một giao dịch: câu tóm tắt, các trường, "Hoàn tiền" (hộp xác nhận) hoặc "Kiểm tra lại thanh toán". */
export function TransactionDetail({ transaction: t, packs, month, simulated, onBack, onChange }: TransactionDetailProps) {
  const queryClient = useQueryClient();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [checkError, setCheckError] = useState<unknown>(null);
  const [checking, setChecking] = useState(false);
  const pack = packs.find((p) => p.name === t.pack_name) ?? null;
  const credits = pack?.credits ?? null;
  const creditText = credits === null ? 'credit của gói' : `${formatNumber(credits)} credit`;
  const amount = formatMoney(t.amount_vnd);
  const user = t.user.display_name;
  const inMonth = monthOf(t.created_at) === month.month;

  const invalidate = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: qk.admin.billing.transactions().slice(0, 3) }),
      queryClient.invalidateQueries({ queryKey: qk.admin.billing.packs() }),
      queryClient.invalidateQueries({ queryKey: qk.admin.users.lists() }),
      queryClient.invalidateQueries({ queryKey: qk.admin.stats('14d').slice(0, 2) }),
    ]);

  const refund = useMutation({
    mutationFn: () => refundOrder(t.id),
    onSuccess: async (result) => {
      setConfirmOpen(false);
      const taken = Math.abs(result.reversal_entry.amount);
      onChange({ ...t, status: 'refunded' });
      setMessage(
        `Đã hoàn ${amount} cho ${user} và thu lại ${formatNumber(taken)} credit. ` +
          (inMonth
            ? `Số liệu tháng ${month.month} ở đầu trang đã cập nhật.`
            : `Giao dịch này thuộc tháng ${monthOf(t.created_at)} nên số liệu tháng ${month.month} không đổi.`),
      );
      await invalidate();
    },
  });

  const recheck = async () => {
    setChecking(true);
    setCheckError(null);
    setMessage(null);
    try {
      const fresh = await findTransaction(t);
      if (fresh) onChange(fresh);
      const status = fresh?.status ?? t.status;
      setMessage(
        status === 'succeeded'
          ? `Đã có xác nhận thanh toán. Hệ thống đã cộng ${creditText} cho ${user}.`
          : status === 'pending'
            ? 'Chưa có xác nhận thanh toán. Hệ thống sẽ tự kiểm tra lại.'
            : `Giao dịch đã chuyển sang “${ORDER_STATUS_LABEL[status]}”.`,
      );
      if (fresh && fresh.status !== t.status) await invalidate();
    } catch (error) {
      setCheckError(error);
    } finally {
      setChecking(false);
    }
  };

  const story = (() => {
    switch (t.status) {
      case 'succeeded':
        return `Đã cộng ${creditText} vào tài khoản của ${user}.`;
      case 'pending':
        return `Đang chờ xác nhận thanh toán nên chưa cộng credit. Khi có xác nhận, hệ thống tự cộng ${creditText}.`;
      case 'failed':
        return 'Thanh toán không thành công. Người dùng chưa bị trừ tiền và chưa được cộng credit.';
      case 'expired':
        return 'Người dùng không thanh toán trong thời hạn nên đơn đã hết hạn. Không có credit nào được cộng.';
      case 'refunded':
        return `Đã hoàn ${amount} cho ${user} và thu lại ${creditText} của gói này.`;
    }
  })();
  const creditLine = (() => {
    switch (t.status) {
      case 'succeeded':
        return `Đã cộng ${creditText}`;
      case 'pending':
        return 'Chưa cộng, chờ xác nhận';
      case 'refunded':
        return `Đã thu lại ${creditText}`;
      case 'failed':
      case 'expired':
        return 'Không cộng';
    }
  })();
  const hint =
    t.status === 'failed'
      ? 'Không cần làm gì thêm. Người dùng có thể thử lại ở trang Credit.'
      : t.status === 'refunded' || t.status === 'expired'
        ? 'Giao dịch đã xong, không cần làm gì thêm.'
        : t.status === 'pending'
          ? 'Hệ thống tự kiểm tra lại. Bạn cũng có thể kiểm tra ngay.'
          : '';
  const refundError = refund.error ? friendlyError(refund.error, REFUND_ERRORS) : null;

  return (
    <div className={classes.stack}>
      <button type="button" className={kit.link} onClick={onBack}>
        <IconChevronLeft size={16} strokeWidth={2} />
        Về danh sách giao dịch
      </button>
      <section aria-labelledby="tx-detail-title" className={`${classes.card} vd-fade-up`}>
        <div className={classes.cardHead} data-align="center">
          <div className={classes.detailHead}>
            <h3 id="tx-detail-title" className={`${classes.h2} ${classes.detailTitle}`}>
              Giao dịch <span className={classes.detailCode}>{t.code}</span>
            </h3>
            <KitBadge key={t.status} tone={ORDER_STATUS_TONE[t.status]} className="vd-pop">
              {ORDER_STATUS_LABEL[t.status]}
            </KitBadge>
          </div>
          <button type="button" aria-label="Đóng chi tiết giao dịch" className={classes.iconButton} onClick={onBack}>
            <IconClose size={18} />
          </button>
        </div>
        <p className={classes.story}>{story}</p>
        <dl className={classes.fields}>
          <Field label="Người dùng" value={user} />
          <Field label="Gói" value={credits === null ? t.pack_name : `${t.pack_name} · ${formatNumber(credits)} credit`} />
          <Field label="Số tiền" value={amount} />
          <Field label="Cách thanh toán" value={`${METHOD_LABEL[t.method]} · ${PROVIDER_LABEL[t.provider]}`} />
          {t.provider_ref ? <Field label="Mã giao dịch phía cổng" value={t.provider_ref} /> : null}
          {t.paid_at ? (
            <Field label="Thanh toán lúc" value={`${formatDate(t.paid_at)} lúc ${formatTime(t.paid_at)}`} />
          ) : null}
          <Field label="Thời gian" value={`${formatDate(t.created_at)} lúc ${formatTime(t.created_at)}`} />
          <Field label="Credit" value={creditLine} />
          {t.invoice_no ? <Field label="Hoá đơn" value={t.invoice_no} /> : null}
        </dl>
        <div className={classes.actions}>
          {t.status === 'succeeded' ? (
            <Button
              variant="outline"
              color="red"
              leftSection={<IconRefresh size={18} />}
              onClick={() => {
                refund.reset();
                setMessage(null);
                setConfirmOpen(true);
              }}
              disabled={confirmOpen}
            >
              Hoàn tiền
            </Button>
          ) : null}
          {t.status === 'pending' ? (
            <Button
              variant="default"
              leftSection={<IconRefresh size={16} />}
              loading={checking}
              onClick={() => void recheck()}
            >
              Kiểm tra lại thanh toán
            </Button>
          ) : null}
          <Button
            component={Link}
            to={`${paths.admin.users}?user=${encodeURIComponent(t.user.id)}`}
            variant="subtle"
            leftSection={<IconUsers size={16} />}
          >
            Xem ở trang Người dùng<span className="vd-sr-only">: {user}</span>
          </Button>
          {hint ? <span className={classes.hint}>{hint}</span> : null}
        </div>
        <ConfirmDialog
          opened={confirmOpen && t.status === 'succeeded'}
          title={`Hoàn ${amount} cho ${user}?`}
          description={`Hệ thống thu lại ${creditText} của gói này khỏi tài khoản người dùng. Bạn không thể hoàn tác.`}
          kept={
            <>
              {inMonth
                ? `Doanh thu tháng ${month.month} sẽ giảm ${amount}.`
                : `Giao dịch này thuộc tháng ${monthOf(t.created_at)}, số liệu tháng ${month.month} không đổi.`}
              {simulated || t.provider === 'simulated'
                ? ' Thanh toán thử: không có tiền thật được chuyển.'
                : ' Hệ thống chỉ thu lại credit: bạn tự chuyển trả tiền cho người dùng qua ngân hàng.'}
            </>
          }
          icon="rerun"
          headingLevel={4}
          cancelLabel="Giữ nguyên"
          confirmLabel="Hoàn tiền"
          loading={refund.isPending}
          onCancel={() => setConfirmOpen(false)}
          onConfirm={() => refund.mutate()}
        >
          {refundError ? (
            <Notice tone="danger" role="alert" title={refundError.title}>
              {refundError.text}
            </Notice>
          ) : null}
        </ConfirmDialog>
        {message ? <Notice tone="success">{message}</Notice> : null}
        {checkError ? <ErrorState variant="inline" error={checkError} onRetry={() => void recheck()} /> : null}
        <TechDetails
          lines={[
            `${t.id} · ${t.status}${t.invoice_no ? ` · invoice ${t.invoice_no}` : ''}`,
            `method ${t.method} · amount_vnd ${t.amount_vnd}${pack ? ` · pack ${pack.id}` : ''}`,
            `user ${t.user.id} · created_at ${t.created_at}`,
          ]}
        />
      </section>
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className={classes.fieldLabel}>{label}</dt>
      <dd className={classes.fieldValue}>{value}</dd>
    </div>
  );
}
