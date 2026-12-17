import { Button, Textarea, TextInput } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { adjustUserCredits, newIdempotencyKey, type AdminUserDetail } from '@/api/admin';
import { qk } from '@/api/queryKeys';
import { IconCheck, IconCheckCircle, IconMinus, IconPlus } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatNumber, formatTime } from '@/shared/format';

import { kit } from '../Dashboard/kitStyle';

import classes from './Users.module.css';
import {
  adjustPreview,
  amountHint,
  checkAdjust,
  confirmText,
  confirmTitle,
  doneText,
  readAdjustError,
  type AdjustOp,
} from './usersModel';

const QUICK_REASONS = [
  'Tặng thêm vì tham gia khảo sát giọng lồng tiếng',
  'Bù cho video gặp sự cố',
  'Sửa lại lần nạp bị lỗi',
] as const;

interface Done {
  text: string;
  at: string;
}

/**
 * Tab "Điều chỉnh credit" (F62): Cộng hoặc Trừ, số credit (1–500, không trừ quá số dư), lý do bắt buộc ít nhất
 * 10 ký tự, bước "Xem lại trước khi lưu" rồi mới gửi POST /admin/users/{id}/credits kèm Idempotency-Key. Khoá
 * được tạo khi mở bước xem lại và giữ nguyên khi bấm lưu lại sau lỗi mạng, nên không cộng hai lần.
 */
export function AdjustPanel({ detail }: { detail: AdminUserDetail }) {
  const queryClient = useQueryClient();
  const userId = detail.user.id;
  const name = detail.user.display_name;
  const balance = detail.credits.balance;
  const [op, setOp] = useState<AdjustOp>('add');
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const [tried, setTried] = useState(false);
  const [review, setReview] = useState<{ key: string } | null>(null);
  const [serverError, setServerError] = useState<{ amountError?: string; reasonError?: string; notice?: string }>({});
  const [done, setDone] = useState<Done | null>(null);
  /** Viên "+5 credit" bay lên trên khung số dư sau khi lưu (tự ẩn khi hết hiệu ứng). */
  const [gain, setGain] = useState<string | null>(null);

  const check = checkAdjust(op, amount, reason, balance);
  const preview = adjustPreview(op, check, balance);
  const after = balance + (op === 'subtract' ? -check.amount : check.amount);

  const mutation = useMutation({
    mutationFn: (vars: { key: string; amount: number; reason: string }) =>
      adjustUserCredits(userId, { amount: vars.amount, reason: vars.reason }, vars.key),
    onSuccess: async (res) => {
      setDone({ text: doneText(res.entry.amount, name, res.balance), at: formatTime(new Date()) });
      setGain(`${res.entry.amount > 0 ? '+' : '−'}${formatNumber(Math.abs(res.entry.amount))} credit`);
      setAmount('');
      setReason('');
      setTried(false);
      setReview(null);
      setServerError({});
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.admin.users.detail(userId) }),
        queryClient.invalidateQueries({ queryKey: qk.admin.users.lists() }),
        queryClient.invalidateQueries({ queryKey: ['admin', 'stats'] }),
      ]);
    },
    onError: (error) => {
      const read = readAdjustError(error, balance);
      setServerError(read);
      // Lỗi của ô thì quay về form để sửa; lỗi chung giữ bước xem lại để bấm lưu lại cùng khoá.
      if (read.amountError || read.reasonError) setReview(null);
    },
  });

  const reset = () => {
    setDone(null);
    setServerError({});
    setReview(null);
  };

  const showAmountError = !!check.amountError && (tried || amount.trim() !== '');
  const amountError = serverError.amountError ?? (showAmountError ? check.amountError : '');
  const reasonError = serverError.reasonError ?? (tried && check.reasonError ? check.reasonError : '');

  const startReview = () => {
    setTried(true);
    setDone(null);
    setServerError({});
    if (check.ok) setReview({ key: newIdempotencyKey() });
  };

  const save = () => {
    if (!review || !check.ok) return;
    mutation.mutate({
      key: review.key,
      amount: op === 'subtract' ? -check.amount : check.amount,
      reason: reason.trim(),
    });
  };

  if (detail.user.role === 'admin') {
    return (
      <section aria-labelledby="adjust-title" className={`${kit.card} ${kit.pad} vd-fade-up`}>
        <h3 id="adjust-title" className={kit.title}>
          Điều chỉnh credit
        </h3>
        <Notice tone="neutral">
          Đây là tài khoản quản trị viên nên không cộng hoặc trừ credit ở đây.
        </Notice>
      </section>
    );
  }

  return (
    <section aria-labelledby="adjust-title" className={`${kit.card} ${kit.pad} vd-fade-up`}>
      <h3 id="adjust-title" className={kit.title}>
        Điều chỉnh credit
      </h3>
      <p className={classes.muted}>
        Cộng hoặc trừ credit cho {name}. Người dùng sẽ thấy lý do trong lịch sử credit của họ.
      </p>
      {done ? (
        <Notice tone="success" icon={<IconCheckCircle size={20} />} title={done.text} onClose={() => setDone(null)}>
          Đã ghi vào lịch sử credit lúc {done.at}, kèm tên quản trị viên.
        </Notice>
      ) : null}
      <div className={classes.adjustGrid}>
        <div className={classes.adjustFields}>
          <div role="group" aria-label="Cộng hay trừ credit" className={classes.opGroup}>
            {(
              [
                { key: 'add', label: 'Cộng credit', icon: <IconPlus size={20} strokeWidth={2.2} /> },
                { key: 'subtract', label: 'Trừ credit', icon: <IconMinus size={20} strokeWidth={2.2} /> },
              ] as const
            ).map((o) => (
              <button
                key={o.key}
                type="button"
                className={classes.opButton}
                data-op={o.key}
                aria-pressed={op === o.key}
                onClick={() => {
                  setOp(o.key);
                  reset();
                }}
              >
                {o.icon}
                {o.label}
              </button>
            ))}
          </div>
          <TextInput
            id="adj-amount"
            label="Số credit"
            type="text"
            inputMode="numeric"
            placeholder="Ví dụ: 5"
            value={amount}
            onChange={(event) => {
              setAmount(event.currentTarget.value);
              reset();
            }}
            error={amountError || undefined}
            description={amountError ? undefined : amountHint(op, balance)}
            errorProps={{ role: 'alert' }}
            inputWrapperOrder={['label', 'input', 'description', 'error']}
          />
          <div>
            <Textarea
              id="adj-reason"
              label={
                <>
                  Lý do <span className={classes.optional}>(bắt buộc)</span>
                </>
              }
              placeholder="Ví dụ: Bù cho video gặp sự cố"
              rows={3}
              value={reason}
              onChange={(event) => {
                setReason(event.currentTarget.value);
                reset();
              }}
              error={reasonError || undefined}
              description={reasonError ? undefined : 'Người dùng đọc được lý do này, bạn viết ngắn gọn và lịch sự.'}
              errorProps={{ role: 'alert' }}
              inputWrapperOrder={['label', 'input', 'description', 'error']}
            />
            <div role="group" aria-label="Lý do gợi ý" className={classes.quick}>
              <span>Gợi ý:</span>
              {QUICK_REASONS.map((r) => {
                const on = reason.trim() === r;
                return (
                  <button
                    key={r}
                    type="button"
                    className={classes.chip}
                    aria-pressed={on}
                    onClick={() => {
                      setReason(r);
                      reset();
                    }}
                  >
                    {on ? <IconCheck size={16} strokeWidth={2.4} /> : null}
                    {r}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
        <div className={classes.adjustSide}>
          <div aria-live="polite" className={classes.preview}>
            <span className={classes.previewLabel}>Số dư sau điều chỉnh</span>
            <span
              className={classes.previewValue}
              data-changed={preview.changed ? (op === 'add' ? 'add' : 'subtract') : undefined}
            >
              {preview.text}
            </span>
            {gain ? (
              <span aria-hidden="true" className={classes.gain} onAnimationEnd={() => setGain(null)}>
                {gain}
              </span>
            ) : null}
          </div>
          {review && check.ok ? (
            <div
              role="alertdialog"
              aria-labelledby="adj-confirm-title"
              aria-describedby="adj-confirm-desc"
              className={classes.confirm}
            >
              <h4 id="adj-confirm-title" className={classes.confirmTitle}>
                {confirmTitle(op, check.amount, name)}
              </h4>
              <p id="adj-confirm-desc" className={classes.confirmText}>
                {confirmText(balance, after)}
              </p>
              <p className={classes.confirmReason}>Lý do: “{reason.trim()}”</p>
              {serverError.notice ? (
                <Notice tone="danger" role="alert">
                  {serverError.notice}
                </Notice>
              ) : null}
              <div className={classes.confirmActions}>
                <Button variant="default" disabled={mutation.isPending} onClick={() => setReview(null)}>
                  Sửa lại
                </Button>
                <Button loading={mutation.isPending} onClick={save}>
                  Lưu điều chỉnh
                </Button>
              </div>
            </div>
          ) : (
            <Button size="lg" onClick={startReview}>
              Xem lại trước khi lưu
            </Button>
          )}
        </div>
      </div>
    </section>
  );
}
