import { describe, expect, it } from 'vitest';

import type { AdminUserDetail } from '@/api/admin';
import { ApiError } from '@/api/client';

import {
  adjustPreview,
  adminVoice,
  checkAdjust,
  confirmText,
  confirmTitle,
  creditFacts,
  doneText,
  heldNote,
  jobCreditText,
  listFoot,
  lockReasonError,
  noResult,
  parseAmount,
  readAdjustError,
} from './usersModel';

const DETAIL: AdminUserDetail = {
  user: {
    id: 'usr_4k8m2q7x',
    display_name: 'Minh Anh',
    email: 'minhanh@example.com',
    role: 'user',
    status: 'active',
    lock: null,
    created_at: '2026-10-01T02:14:09Z',
  },
  credits: { balance: 12, held: 5, bonus: 10, purchased: 30, adjusted: 0, charged: 23 },
  jobs: { total: 9, completed: 4, failed: 1, cancelled: 2, in_progress: 2 },
  recent_jobs: [],
};

describe('checkAdjust', () => {
  it('chặn ô trống, số không hợp lệ, quá 500 và trừ quá số dư', () => {
    expect(checkAdjust('add', '', 'Bù cho video gặp sự cố', 12).amountError).toBe('Nhập số credit cần cộng hoặc trừ.');
    expect(checkAdjust('add', '0', 'Bù cho video gặp sự cố', 12).amountError).toBe('Số credit là số nguyên lớn hơn 0.');
    expect(checkAdjust('add', '1.5', 'Bù cho video gặp sự cố', 12).amountError).toBe('Số credit là số nguyên lớn hơn 0.');
    expect(checkAdjust('add', '501', 'Bù cho video gặp sự cố', 12).amountError).toBe(
      'Mỗi lần chỉ điều chỉnh tối đa 500 credit.',
    );
    expect(checkAdjust('subtract', '13', 'Bù cho video gặp sự cố', 12).amountError).toBe(
      'Chỉ trừ được tối đa 12 credit, bằng số dư hiện có.',
    );
    expect(checkAdjust('subtract', '1', 'Bù cho video gặp sự cố', 0).amountError).toBe(
      'Số dư đang là 0 credit nên chưa trừ được.',
    );
  });

  it('lý do ít nhất 10 ký tự', () => {
    expect(checkAdjust('add', '5', '', 12).reasonError).toContain('Ghi lý do');
    expect(checkAdjust('add', '5', 'Bù lỗi', 12).reasonError).toContain('ít nhất 10 ký tự');
    const ok = checkAdjust('add', '5', 'Bù cho video gặp sự cố', 12);
    expect(ok.ok).toBe(true);
    expect(ok.amount).toBe(5);
  });

  it('xem trước, câu xác nhận và câu đã lưu', () => {
    const c = checkAdjust('add', '5', 'Bù cho video gặp sự cố', 12);
    expect(adjustPreview('add', c, 12)).toEqual({ text: '12 → 17 credit', changed: true });
    expect(adjustPreview('add', checkAdjust('add', '', '', 12), 12)).toEqual({
      text: '12 credit, chưa đổi',
      changed: false,
    });
    expect(confirmTitle('add', 5, 'Minh Anh')).toBe('Cộng 5 credit cho Minh Anh?');
    expect(confirmTitle('subtract', 5, 'Minh Anh')).toBe('Trừ 5 credit của Minh Anh?');
    expect(confirmText(12, 17)).toContain('Số dư sẽ đổi từ 12 thành 17 credit.');
    expect(doneText(5, 'Minh Anh', 17)).toBe('Đã cộng 5 credit cho Minh Anh. Số dư mới: 17 credit.');
    expect(doneText(-3, 'Minh Anh', 9)).toBe('Đã trừ 3 credit của Minh Anh. Số dư mới: 9 credit.');
    expect(parseAmount(' 12 ')).toBe(12);
  });
});

describe('readAdjustError', () => {
  it('đổi mã lỗi thành lỗi của ô', () => {
    const exceeds = new ApiError({ status: 422, code: 'ADJUSTMENT_EXCEEDS_BALANCE', message: 'x', details: { balance: 4 } });
    expect(readAdjustError(exceeds, 12)).toEqual({ amountError: 'Chỉ trừ được tối đa 4 credit, bằng số dư hiện có.' });
    const reason = new ApiError({
      status: 400,
      code: 'VALIDATION_ERROR',
      message: 'x',
      details: { fields: [{ field: 'reason', issue: 'too_short' }] },
    });
    expect(readAdjustError(reason, 12).reasonError).toContain('ít nhất 10 ký tự');
    expect(readAdjustError(new ApiError({ status: 0, code: 'NETWORK_ERROR', message: 'x' }), 12).notice).toContain(
      'không bị cộng hai lần',
    );
  });
});

describe('lockReasonError', () => {
  it('bắt buộc và đủ dài', () => {
    expect(lockReasonError('  ')).toBe('Ghi lý do khoá để cả nhóm biết vì sao.');
    expect(lockReasonError('Nghi ngờ')).toContain('ít nhất 10 ký tự');
    expect(lockReasonError('Nghi dùng chung tài khoản')).toBe('');
  });
});

describe('danh sách', () => {
  it('câu chân bảng và khung trống', () => {
    expect(listFoot({ query: '', shown: 20, total: 248, filter: 'all', sort: 'last_active_at' })).toBe(
      'Đang hiện 20 trong 248 người dùng, sắp xếp theo hoạt động gần đây. Gõ tên hoặc email để tìm người khác.',
    );
    expect(listFoot({ query: 'minh', shown: 1, total: 1, filter: 'all', sort: 'balance' })).toBe(
      'Tìm thấy 1 người khớp với “minh”, sắp xếp theo số dư nhiều nhất.',
    );
    expect(noResult('xyz', 'locked')).toEqual({
      title: 'Không tìm thấy ai khớp với “xyz”',
      text: 'Bạn thử gõ một phần tên hoặc email. Bộ lọc “Đã khoá” cũng có thể đang ẩn người bạn tìm.',
      button: 'Xoá tìm kiếm và bộ lọc',
    });
    expect(noResult('', 'locked').button).toBe('Xem tất cả người dùng');
  });
});

describe('số dư và video', () => {
  it('tóm tắt credit khớp công thức', () => {
    const facts = creditFacts(DETAIL, { revenue: 99000, succeeded: 1, refunded: 0 });
    expect(facts.map((f) => [f.label, f.value])).toEqual([
      ['Đã nhận', '40 credit'],
      ['Đã dùng', '23 credit'],
      ['Đang giữ tạm', '5 credit'],
      ['Đã thanh toán', '99.000đ'],
    ]);
    expect(facts[0]?.note).toBe('10 tặng khi đăng ký, 30 mua');
    const adjusted = creditFacts({ ...DETAIL, credits: { ...DETAIL.credits, adjusted: -3 } }, null);
    expect(adjusted.at(-1)).toMatchObject({ label: 'Quản trị viên điều chỉnh', value: '−3 credit' });
    expect(heldNote(DETAIL)).toBe('Đang giữ tạm 5 credit cho 2 video chưa xong.');
  });

  it('chữ credit của video và giọng văn quản trị', () => {
    const billing = { kind: 'dub' as const, credits: 5, run_no: 1, hold_id: null };
    expect(jobCreditText({ billing: { ...billing, status: 'held' }, credits_spent: 0, status: 'running' })).toBe(
      'Đang giữ tạm 5 credit',
    );
    expect(jobCreditText({ billing: { ...billing, status: 'released' }, credits_spent: 0, status: 'failed' })).toBe(
      'Đã hoàn 5 credit',
    );
    expect(jobCreditText({ billing: { ...billing, status: 'charged' }, credits_spent: 18, status: 'completed' })).toBe(
      '18 credit',
    );
    expect(jobCreditText({ billing: null, credits_spent: 0, status: 'completed' })).toBe('Miễn phí');
    expect(adminVoice('Bạn đã huỷ video')).toBe('Người dùng đã huỷ video');
  });
});
