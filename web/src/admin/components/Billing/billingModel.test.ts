import { describe, expect, it } from 'vitest';

import type { AdminPack, PricingSettings } from '@/api/adminBilling';
import { filenameFromDisposition } from '@/api/adminBilling';

import {
  comparePack,
  currentMonth,
  draftFromSettings,
  extraCredits,
  packErrors,
  packValues,
  parseWholeNumber,
  perCreditLabel,
  pricingBody,
  pricingChanges,
  pricingErrors,
  pricingExamples,
  pricingRows,
} from './billingModel';

const SETTINGS: PricingSettings = {
  version: 3,
  credits_per_minute: 1,
  signup_bonus: 10,
  extra_version: 'same_as_new',
  rerun_edited: 'free',
  credit_expiry: 'none',
  auto_refund_failed: true,
  auto_refund_cancelled: true,
  low_balance_threshold: 5,
  order_expiry_minutes: 15,
  updated_at: '2026-10-01T00:00:00Z',
};

function pack(over: Partial<AdminPack>): AdminPack {
  return {
    id: 'pack_2d4f6h8k',
    name: 'Gói Dùng thử',
    credits: 30,
    price_vnd: 99000,
    badge: null,
    is_active: true,
    sort_order: 1,
    orders_succeeded: 14,
    ...over,
  };
}

const TRIAL = pack({});
const POPULAR = pack({ id: 'pack_3p5r7t9v', name: 'Gói Phổ biến', credits: 100, price_vnd: 279000, badge: 'Tiết kiệm 15%', sort_order: 2 });

describe('parseWholeNumber', () => {
  it('nhận số nguyên, dấu chấm nghìn, khoảng trắng và chữ đ', () => {
    expect(parseWholeNumber('149000')).toBe(149000);
    expect(parseWholeNumber('149.000')).toBe(149000);
    expect(parseWholeNumber(' 149 000đ ')).toBe(149000);
  });
  it('từ chối số thập phân, số âm và chữ', () => {
    expect(parseWholeNumber('1.5')).toBeNaN();
    expect(parseWholeNumber('1,5')).toBeNaN();
    expect(parseWholeNumber('-3')).toBeNaN();
    expect(parseWholeNumber('mười')).toBeNaN();
    expect(parseWholeNumber('')).toBeNaN();
  });
});

describe('giá mỗi credit', () => {
  it('ghi đúng hoặc làm tròn tới 100đ', () => {
    expect(perCreditLabel(99000, 30)).toBe('3.300đ / credit');
    expect(perCreditLabel(279000, 100)).toBe('2.790đ / credit');
    expect(perCreditLabel(749000, 300)).toBe('Khoảng 2.500đ / credit');
  });
  it('bản giọng khác theo extra_version', () => {
    expect(extraCredits('same_as_new', 7)).toBe(7);
    expect(extraCredits('half_price', 7)).toBe(4);
    expect(extraCredits('free', 7)).toBe(0);
  });
});

describe('tháng hiện tại theo giờ Việt Nam', () => {
  it('17:30 UTC ngày 31/10 đã là 01/11 ở Việt Nam', () => {
    expect(currentMonth(new Date('2026-10-31T17:30:00Z'))).toEqual({ from: '2026-11-01', to: '2026-11-01', month: 11 });
    expect(currentMonth(new Date('2026-10-08T07:32:00Z'))).toEqual({ from: '2026-10-01', to: '2026-10-08', month: 10 });
  });
});

describe('bảng giá', () => {
  it('kiểm tra khoảng của hợp đồng', () => {
    const d = draftFromSettings(SETTINGS);
    expect(pricingErrors(d)).toEqual({ perMinute: '', bonus: '' });
    expect(pricingErrors({ ...d, perMinute: '21', bonus: '501' })).toEqual({
      perMinute: 'Bạn nhập một số nguyên từ 1 đến 20.',
      bonus: 'Bạn nhập một số nguyên từ 0 đến 500.',
    });
    expect(pricingErrors({ ...d, perMinute: '0' }).perMinute).not.toBe('');
  });

  it('liệt kê thay đổi bằng lời, bỏ qua cách viết số khác nhau', () => {
    const from = draftFromSettings(SETTINGS);
    expect(pricingChanges(from, { ...from, perMinute: '01' })).toEqual([]);
    expect(pricingChanges(from, { ...from, perMinute: '2', extra: 'half_price', refundCancelled: false })).toEqual([
      'Credit cho mỗi phút video: 1 credit / phút → 2 credit / phút',
      'Tạo thêm một bản giọng khác: Tính như lồng mới → Giảm một nửa',
      'Tự hoàn khi người dùng huỷ: Bật → Tắt',
    ]);
  });

  it('body PUT giữ version và hai trường trang không sửa', () => {
    const body = pricingBody(SETTINGS, { ...draftFromSettings(SETTINGS), perMinute: '2', bonus: '1.000' });
    expect(body).toEqual({
      version: 3,
      credits_per_minute: 2,
      signup_bonus: 1000,
      extra_version: 'same_as_new',
      rerun_edited: 'free',
      credit_expiry: 'none',
      auto_refund_failed: true,
      auto_refund_cancelled: true,
      low_balance_threshold: 5,
      order_expiry_minutes: 15,
    });
  });

  it('dòng xem và ví dụ "Người dùng sẽ trả bao nhiêu"', () => {
    const rows = pricingRows(SETTINGS);
    expect(rows[0]).toEqual({
      label: 'Credit cho mỗi phút video',
      value: '1 credit / phút, làm tròn lên',
      note: 'Video 5:12 tính là 6 phút, cần 6 credit.',
    });
    expect(rows[1]?.note).toBe('Đủ lồng khoảng 10 phút video.');
    const draft = { ...draftFromSettings(SETTINGS), perMinute: '2', extra: 'free' as const, refundFailed: false };
    const examples = pricingExamples(SETTINGS, draft, POPULAR);
    expect(examples.map((x) => x.value)).toEqual([
      '12 credit',
      'Miễn phí',
      'Miễn phí',
      'Không tự hoàn',
      'Tự hoàn 12 credit',
      '10 credit, khoảng 5 phút video',
      'Khoảng 50 phút video',
    ]);
    expect(examples[6]?.label).toBe('Gói Phổ biến 100 credit');
    // Ô chưa hợp lệ thì ví dụ dùng số đang áp dụng.
    expect(pricingExamples(SETTINGS, { ...draft, perMinute: 'x' }, null)[0]?.value).toBe('6 credit');
  });
});

describe('gói credit', () => {
  it('báo tên trống, trùng tên (không phân biệt hoa thường), số ngoài khoảng, nhãn dài', () => {
    const packs = [TRIAL, POPULAR];
    expect(packErrors({ name: ' ', credits: '0', price: '999', badge: 'x'.repeat(25), isActive: true }, packs, null)).toEqual({
      name: 'Bạn đặt tên cho gói, ví dụ: Gói Sinh viên.',
      credits: 'Số credit là số nguyên từ 1 đến 10.000.',
      price: 'Giá bán từ 1.000đ trở lên.',
      badge: 'Nhãn tối đa 24 ký tự để hiện gọn trên thẻ gói.',
    });
    expect(packErrors({ name: 'gói phổ biến', credits: '50', price: '129.000', badge: '', isActive: true }, packs, null).name).toBe(
      'Đã có gói tên này, bạn chọn tên khác nhé.',
    );
    // Sửa chính gói đó thì không báo trùng.
    expect(packErrors({ name: 'Gói Phổ biến', credits: '100', price: '279000', badge: '', isActive: true }, packs, POPULAR.id).name).toBe('');
  });

  it('so giá mỗi credit với gói mốc và gợi ý nhãn', () => {
    const cheaper = comparePack({ name: 'Gói Lớn', credits: '300', price: '749000', badge: '', isActive: true }, TRIAL, null);
    expect(cheaper).toEqual({
      text: 'Khoảng 2.500đ / credit, rẻ hơn 24% mỗi credit so với Gói Dùng thử.',
      tone: 'success',
      suggestBadge: 'Tiết kiệm 24%',
    });
    expect(comparePack({ name: 'A', credits: '300', price: '749000', badge: 'Tiết kiệm 24%', isActive: true }, TRIAL, null).suggestBadge).toBeNull();
    expect(comparePack({ name: 'A', credits: '10', price: '50000', badge: '', isActive: true }, TRIAL, null).tone).toBe('warning');
    expect(comparePack({ name: 'A', credits: '30', price: '99000', badge: '', isActive: true }, TRIAL, TRIAL.id).text).toBe(
      '3.300đ / credit. Giá mỗi credit của gói này là mốc để so sánh các gói khác.',
    );
    expect(comparePack({ name: 'A', credits: '', price: '', badge: '', isActive: true }, TRIAL, null).tone).toBe('neutral');
  });

  it('giá trị gửi API: cắt khoảng trắng, nhãn rỗng thành null', () => {
    expect(packValues({ name: ' Gói Sinh viên ', credits: '50', price: '129.000', badge: '  ', isActive: false })).toEqual({
      name: 'Gói Sinh viên',
      credits: 50,
      price_vnd: 129000,
      badge: null,
      is_active: false,
    });
  });
});

describe('tên file tải về', () => {
  it('đọc filename và filename*', () => {
    expect(filenameFromDisposition('attachment; filename=giao-dich-2026-10.csv', 'x.csv')).toBe('giao-dich-2026-10.csv');
    expect(filenameFromDisposition('attachment; filename="mos_set_4m8q2x7c.csv"', 'x.csv')).toBe('mos_set_4m8q2x7c.csv');
    expect(filenameFromDisposition("attachment; filename*=UTF-8''giao%20d%E1%BB%8Bch.csv", 'x.csv')).toBe('giao dịch.csv');
    expect(filenameFromDisposition(null, 'x.csv')).toBe('x.csv');
  });
});
