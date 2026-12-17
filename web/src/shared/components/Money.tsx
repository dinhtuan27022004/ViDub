import { formatCreditDelta, formatCredits, formatMoney } from '../format';

/** Số tiền dạng 99.000đ (trường *_vnd của API). */
export function Money({ vnd, className }: { vnd: number; className?: string }) {
  return <span className={className ? `vd-num ${className}` : 'vd-num'}>{formatMoney(vnd)}</span>;
}

export interface CreditsProps {
  value: number;
  /** "+10" / "−6" thay cho "10 credit". */
  signed?: boolean;
  /** 0 ghi "Miễn phí". */
  freeWhenZero?: boolean;
  className?: string;
}

/** Số credit: "6 credit", "+10", "Miễn phí". */
export function Credits({ value, signed = false, freeWhenZero = false, className }: CreditsProps) {
  const text = signed ? formatCreditDelta(value) : formatCredits(value, { freeWhenZero });
  return <span className={className ? `vd-num ${className}` : 'vd-num'}>{text}</span>;
}
