/**
 * Luồng nạp credit bằng thanh toán thử (Luồng 6 của kế hoạch): chọn gói → chọn cách thanh toán → tạo đơn
 * (POST /billing/orders) → "Tôi đã thanh toán" (POST /billing/orders/{id}/confirm) → xong. Trạng thái nằm ở trang
 * để banner đầu trang biết kết quả.
 *
 * Chuyển khoản thật qua SePay (docs/adr/1029): không có nút xác nhận; ngân hàng báo về qua webhook nên trang hỏi
 * lại đơn (GET /billing/orders/{id}) mỗi POLL_MS tới khi đơn có kết quả.
 */
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import { confirmOrder, createOrder, getOrder, newIdempotencyKey, type Order, type Pack, type PaymentMethod } from '@/api/billing';
import { ApiError, hasErrorCode } from '@/api/client';
import { qk } from '@/api/queryKeys';
import type { CreditsBalance } from '@/api/types';
import { friendlyError, type FriendlyError } from '@/shared/errors';

import type { CheckoutStep } from './creditsLogic';

/** Thời gian tối thiểu của màn "Đang chờ xác nhận thanh toán" để người dùng kịp thấy. */
const MIN_CHECKING_MS = 900;
/** Chu kỳ hỏi lại đơn khi chờ ngân hàng báo tiền về (thanh toán thật). */
const POLL_MS = 3000;

export interface CheckoutState {
  step: CheckoutStep;
  pack: Pack | null;
  method: PaymentMethod;
  /** Đơn đang thanh toán (pending), hoặc đơn vừa có kết quả. */
  order: Order | null;
  /** Đơn thành công gần nhất trên trang (màn "Xong", banner thành công). */
  succeeded: Order | null;
  /** Mốc bắt đầu chờ xác nhận (vẽ thanh tiến độ). */
  checkingSince: number | null;
  /** Đang gọi API (tạo đơn). */
  working: boolean;
  /** Lỗi của thao tác vừa rồi, bằng lời. */
  error: FriendlyError | null;
  /** Mã ledger của các lần nạp trên trang (nhãn "Vừa nạp"). */
  freshLedgerIds: ReadonlySet<string>;
}

export interface Checkout extends CheckoutState {
  pickPack: (pack: Pack) => void;
  changePack: () => void;
  pickMethod: (method: PaymentMethod) => void;
  toPay: () => Promise<void>;
  backToMethod: () => void;
  confirm: (outcome: 'succeeded' | 'failed') => Promise<void>;
  retry: () => Promise<void>;
  newOrder: () => void;
  clearError: () => void;
}

const INITIAL: CheckoutState = {
  step: 'pick',
  pack: null,
  method: 'bank_qr',
  order: null,
  succeeded: null,
  checkingSince: null,
  working: false,
  error: null,
  freshLedgerIds: new Set(),
};

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export function useCheckout(): Checkout {
  const queryClient = useQueryClient();
  const [state, setState] = useState<CheckoutState>(INITIAL);
  /** Khoá idempotency của lần tạo đơn hiện tại (cùng gói, cùng cách thanh toán). */
  const keyRef = useRef<{ packId: string; method: PaymentMethod; key: string } | null>(null);

  const patch = (change: Partial<CheckoutState>) => setState((old) => ({ ...old, ...change }));

  const refreshCredits = (order: Order) => {
    if (order.balance_after !== null && order.balance_after !== undefined) {
      const balanceAfter = order.balance_after;
      queryClient.setQueryData<CreditsBalance>(qk.credits.balance(), (old) =>
        old ? { ...old, balance: balanceAfter } : old,
      );
    }
    void queryClient.invalidateQueries({ queryKey: qk.credits.all() });
    void queryClient.invalidateQueries({ queryKey: qk.auth.me() });
    void queryClient.invalidateQueries({ queryKey: qk.dashboard() });
  };

  const applyResult = (order: Order) => {
    if (order.status === 'succeeded') {
      refreshCredits(order);
      keyRef.current = null;
      setState((old) => ({
        ...old,
        step: 'done',
        order,
        succeeded: order,
        checkingSince: null,
        error: null,
        freshLedgerIds: order.ledger_entry_id ? new Set(old.freshLedgerIds).add(order.ledger_entry_id) : old.freshLedgerIds,
      }));
    } else if (order.status === 'failed') {
      keyRef.current = null;
      patch({ step: 'failed', order, checkingSince: null, error: null });
    } else if (order.status === 'expired') {
      keyRef.current = null;
      patch({ step: 'pick', order: null, pack: null, checkingSince: null, error: friendlyError(expiredError()) });
    } else {
      patch({ step: 'pay', order, checkingSince: null });
    }
  };

  const applyRef = useRef(applyResult);
  useEffect(() => {
    applyRef.current = applyResult;
  });

  const waitingId = state.step === 'pay' && state.order && state.order.provider !== 'simulated' ? state.order.id : null;
  useEffect(() => {
    if (!waitingId) return undefined;
    const controller = new AbortController();
    let busy = false;
    const timer = setInterval(() => {
      if (busy) return;
      busy = true;
      getOrder(waitingId, controller.signal)
        .then((order) => {
          if (order.status !== 'pending') applyRef.current(order);
        })
        .catch(() => undefined) // mạng chập chờn: lần sau hỏi lại
        .finally(() => {
          busy = false;
        });
    }, POLL_MS);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [waitingId]);

  const createFor = async (pack: Pack, method: PaymentMethod) => {
    const current = keyRef.current;
    const key =
      current?.packId === pack.id && current.method === method ? current.key : newIdempotencyKey();
    keyRef.current = { packId: pack.id, method, key };
    patch({ working: true, error: null });
    try {
      const order = await createOrder({ packId: pack.id, method, idempotencyKey: key });
      patch({ working: false, step: 'pay', order, error: null });
    } catch (error) {
      keyRef.current = null;
      if (hasErrorCode(error, 'PACK_INACTIVE', 'PACK_NOT_FOUND')) {
        void queryClient.invalidateQueries({ queryKey: qk.billing.packs() });
        patch({ working: false, step: 'pick', pack: null, order: null, error: friendlyError(error) });
        return;
      }
      patch({ working: false, error: friendlyError(error) });
    }
  };

  return {
    ...state,
    pickPack: (pack) => {
      if (state.step === 'checking') return;
      patch({ pack, step: 'method', order: null, error: null });
    },
    changePack: () => {
      if (state.step === 'checking') return;
      patch({ pack: null, step: 'pick', order: null, error: null });
    },
    pickMethod: (method) => {
      if (state.step !== 'method') return;
      patch({ method });
    },
    toPay: async () => {
      if (state.step !== 'method' || !state.pack || state.working) return;
      await createFor(state.pack, state.method);
    },
    backToMethod: () => {
      if ((state.step !== 'pay' && state.step !== 'failed') || !state.pack) return;
      patch({ step: 'method', order: null, error: null });
    },
    confirm: async (outcome) => {
      const order = state.order;
      if (state.step !== 'pay' || !order) return;
      patch({ step: 'checking', checkingSince: Date.now(), error: null });
      const started = Date.now();
      try {
        const result = await confirmOrder(order.id, outcome);
        const left = MIN_CHECKING_MS - (Date.now() - started);
        if (left > 0) await wait(left);
        applyResult(result);
      } catch (error) {
        if (hasErrorCode(error, 'ORDER_NOT_PENDING')) {
          // Đơn đã có kết quả (bấm ở tab khác, webhook về trước): đọc lại đơn.
          try {
            applyResult(await getOrder(order.id));
            return;
          } catch (inner) {
            patch({ step: 'pay', checkingSince: null, error: friendlyError(inner) });
            return;
          }
        }
        if (hasErrorCode(error, 'ORDER_EXPIRED')) {
          keyRef.current = null;
          patch({ step: 'pick', pack: null, order: null, checkingSince: null, error: friendlyError(error) });
          return;
        }
        patch({ step: 'pay', checkingSince: null, error: friendlyError(error) });
      }
    },
    retry: async () => {
      if (state.step !== 'failed' || !state.pack) return;
      // Đơn cũ đã thất bại: tạo đơn mới cùng gói và cùng cách thanh toán.
      keyRef.current = null;
      await createFor(state.pack, state.method);
    },
    newOrder: () => {
      if (state.step === 'checking') return;
      keyRef.current = null;
      patch({ pack: null, step: 'pick', order: null, error: null });
    },
    clearError: () => patch({ error: null }),
  };
}

function expiredError(): ApiError {
  return new ApiError({ status: 410, code: 'ORDER_EXPIRED', message: 'Đơn đã hết hạn' });
}
