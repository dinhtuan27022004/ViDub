import { describe, expect, it } from 'vitest';

import type { LedgerItem } from '@/api/types';

import {
  balanceFormula,
  checkoutMarks,
  creditsForDuration,
  heldLine,
  illustrativeQr,
  ledgerNote,
  lowBalanceText,
  packMinutesLabel,
  payHowto,
  perCreditLabel,
  pricingRulesText,
  summarizeLedger,
} from './creditsLogic';
import { invoiceFileName } from './useInvoiceDownload';

let seq = 0;
function row(patch: Partial<LedgerItem>): LedgerItem {
  seq += 1;
  return {
    id: `led_${seq}`,
    category: 'topup',
    type: 'purchase',
    amount: 0,
    balance_after: 0,
    hold_status: null,
    description: 'Dòng',
    job: null,
    order_id: null,
    reason: null,
    created_at: '2026-10-08T07:05:00Z',
    ...patch,
  };
}

/** Lịch sử của Minh Anh theo kế hoạch: nạp 40, đã trừ 23, giữ 5, hoàn 9, số dư 12. */
const LEDGER: LedgerItem[] = [
  row({ category: 'topup', type: 'signup_bonus', amount: 10 }),
  row({ category: 'topup', type: 'purchase', amount: 30, order_id: 'ord_8c4v6b2n' }),
  row({ category: 'usage', type: 'hold', amount: -2, hold_status: 'released' }),
  row({ category: 'refund', type: 'release', amount: 2 }),
  row({ category: 'usage', type: 'hold', amount: -2, hold_status: 'released' }),
  row({ category: 'refund', type: 'release', amount: 2 }),
  row({ category: 'usage', type: 'hold', amount: -5, hold_status: 'charged' }),
  row({ category: 'usage', type: 'hold', amount: -5, hold_status: 'released' }),
  row({ category: 'refund', type: 'release', amount: 5 }),
  row({ category: 'usage', type: 'hold', amount: -3, hold_status: 'held' }),
  row({ category: 'usage', type: 'hold', amount: -6, hold_status: 'charged' }),
  row({ category: 'usage', type: 'hold', amount: -6, hold_status: 'charged' }),
  row({ category: 'usage', type: 'hold', amount: -6, hold_status: 'charged' }),
  row({ category: 'usage', type: 'hold', amount: -2, hold_status: 'held' }),
];

describe('tóm tắt lịch sử', () => {
  const s = summarizeLedger(LEDGER);

  it('cộng đúng các nhóm', () => {
    expect(s.totalIn).toBe(40);
    expect(s.signupBonus).toBe(10);
    expect(s.charged).toBe(23);
    expect(s.chargedCount).toBe(4);
    expect(s.heldFromLedger).toBe(5);
    expect(s.heldRows).toHaveLength(2);
    expect(s.refunded).toBe(9);
    expect(s.refundCount).toBe(3);
    expect(s.counts).toEqual({ all: 14, topup: 2, usage: 9, refund: 3, adjustment: 0 });
  });

  it('ghi phép tính số dư khi khớp, bỏ khi lệch', () => {
    expect(balanceFormula(s, 12, 5)).toBe('40 đã nạp − 23 đã dùng − 5 đang giữ tạm = 12 credit bạn dùng được.');
    expect(balanceFormula(s, 13, 5)).toBeNull();
    const adjusted = summarizeLedger([...LEDGER, row({ category: 'adjustment', type: 'adjust', amount: 5 })]);
    expect(balanceFormula(adjusted, 17, 5)).toBe(
      '40 đã nạp − 23 đã dùng − 5 đang giữ tạm + 5 điều chỉnh = 17 credit bạn dùng được.',
    );
  });

  it('câu tóm tắt theo bộ lọc', () => {
    expect(ledgerNote('all', s, 12, 5)).toBe('14 lần nạp, sử dụng và hoàn credit. Số dư hiện tại: 12 credit.');
    expect(ledgerNote('topup', s, 12, 5)).toBe('2 lần nạp, tổng cộng +40 credit (gồm 10 credit tặng khi đăng ký).');
    expect(ledgerNote('usage', s, 12, 5)).toBe(
      '9 lần sử dụng: 23 credit đã trừ, 5 credit đang giữ tạm, 9 credit đã hoàn lại.',
    );
    expect(ledgerNote('refund', s, 12, 5)).toBe(
      '3 lần hoàn, tổng cộng +9 credit. Credit được hoàn tự động khi video gặp sự cố hoặc bị huỷ.',
    );
  });
});

describe('giá và gói', () => {
  it('làm tròn lên theo phút', () => {
    expect(creditsForDuration(312.48, 1)).toBe(6);
    expect(creditsForDuration(95, 1)).toBe(2);
    expect(creditsForDuration(60, 1)).toBe(1);
    expect(creditsForDuration(288, 2)).toBe(10);
  });

  it('giá mỗi credit', () => {
    expect(perCreditLabel(99000, 30)).toBe('3.300đ / credit');
    expect(perCreditLabel(279000, 100)).toBe('2.790đ / credit');
    expect(perCreditLabel(749000, 300)).toBe('Khoảng 2.500đ / credit');
    expect(packMinutesLabel(100, 1)).toBe('Khoảng 100 phút video');
  });

  it('hướng dẫn thanh toán theo cách thanh toán', () => {
    expect(payHowto('bank_qr', '279.000đ', 'GD10567')[1]).toBe(
      'Kiểm tra số tiền 279.000đ và nội dung chuyển khoản GD10567.',
    );
    expect(payHowto('e_wallet', '279.000đ', null)[0]).toBe('Mở ví điện tử trên điện thoại và chọn quét mã.');
    const auto = payHowto('bank_qr', '279.000đ', 'GD10567', true);
    expect(auto[1]).toBe('Giữ nguyên số tiền 279.000đ và nội dung GD10567, đừng sửa nội dung.');
    expect(auto.join(' ')).not.toContain('Tôi đã thanh toán');
  });

  it('4 bước nạp theo trạng thái', () => {
    expect(checkoutMarks('pick')).toEqual(['current', 'todo', 'todo', 'todo']);
    expect(checkoutMarks('pay')).toEqual(['done', 'done', 'current', 'todo']);
    expect(checkoutMarks('failed')).toEqual(['done', 'done', 'failed', 'todo']);
    expect(checkoutMarks('done')).toEqual(['done', 'done', 'done', 'done']);
  });

  it('mã QR minh hoạ 21 × 21 cố định theo nội dung, có ô định vị', () => {
    const a = illustrativeQr('LTV-DEMO|GD-10567|279000');
    expect(a).toHaveLength(441);
    expect(a).toEqual(illustrativeQr('LTV-DEMO|GD-10567|279000'));
    expect(a).not.toEqual(illustrativeQr('LTV-DEMO|GD-10568|99000'));
    expect(a.slice(0, 7).every(Boolean)).toBe(true);
  });
});

describe('chữ của tab Số dư', () => {
  it('cách tính theo cài đặt giá', () => {
    expect(pricingRulesText(undefined)).toEqual({
      title: 'Sửa phụ đề miễn phí, credit không hết hạn',
      text: 'Sửa phụ đề rồi tạo lại video: miễn phí. Tạo thêm một bản với giọng khác: tính như lồng mới. Credit không hết hạn.',
    });
    expect(
      pricingRulesText({
        credits_per_minute: 1,
        signup_bonus: 10,
        rounding: 'ceil_minute',
        extra_version: 'half_price',
        rerun_edited: 'full_price',
        credit_expiry: '12_months',
      }).text,
    ).toBe('Sửa phụ đề rồi tạo lại video: tính như lồng mới. Tạo thêm một bản với giọng khác: tính nửa giá. Credit có hạn dùng 12 tháng.');
  });

  it('dòng giữ tạm và banner số dư thấp', () => {
    expect(heldLine(5, 2)).toBe('Đang giữ tạm 5 credit cho 2 video chưa xong. Credit không hết hạn.');
    expect(heldLine(0, 0)).toBe('Credit không hết hạn.');
    expect(lowBalanceText(2, 2)).toBe(
      'Bạn còn 2 credit, chỉ đủ lồng khoảng 2 phút video. Bạn nạp thêm để lồng video tiếp theo nhé.',
    );
  });

  it('tên file hoá đơn không dấu', () => {
    expect(invoiceFileName('HĐ-10567')).toBe('hoa-don-HD-10567.html');
  });
});
