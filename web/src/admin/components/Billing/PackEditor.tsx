import { Button, Switch, TextInput } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { createPack, pricingSettingsQuery, updatePack, type AdminPack } from '@/api/adminBilling';
import { qk } from '@/api/queryKeys';
import { IconCheck, IconClose } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { formatMoney, formatNumber } from '@/shared/format';

import { KitBadge } from '../Dashboard/AdminKit';

import classes from './Billing.module.css';
import { switchClassNames } from './switchStyle';
import {
  BLANK_PACK,
  comparePack,
  draftFromPack,
  moneyHint,
  PACK_ERRORS,
  packErrorCount,
  packErrors,
  packValues,
  parseWholeNumber,
  perCreditLabel,
  type PackDraft,
} from './billingModel';

export interface PackEditorProps {
  /** Gói đang sửa; null khi thêm gói mới. */
  pack: AdminPack | null;
  packs: readonly AdminPack[];
  onClose: () => void;
  onSaved: (message: string) => void;
}

/** Form thêm hoặc sửa gói, kèm so giá mỗi credit với gói mốc và thẻ "Người dùng sẽ thấy". */
export function PackEditor({ pack, packs, onClose, onSaved }: PackEditorProps) {
  const queryClient = useQueryClient();
  const settings = useQuery(pricingSettingsQuery());
  const perMinute = settings.data?.credits_per_minute ?? null;
  const [draft, setDraft] = useState<PackDraft>(() => (pack ? draftFromPack(pack) : BLANK_PACK));
  const [tried, setTried] = useState(false);
  const [warn, setWarn] = useState<string | null>(null);
  const isNew = pack === null;
  const editingId = pack?.id ?? null;

  const save = useMutation({
    mutationFn: (values: ReturnType<typeof packValues>) =>
      pack ? updatePack(pack.id, values) : createPack(values),
    onSuccess: async (saved) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.admin.billing.packs() }),
        queryClient.invalidateQueries({ queryKey: qk.billing.packs() }),
      ]);
      onSaved(
        isNew
          ? `Đã thêm ${saved.name}. ${saved.is_active ? 'Người dùng thấy gói này ở cuối danh sách trên trang Credit.' : 'Gói đang tắt, người dùng chưa thấy.'}`
          : `Đã lưu ${saved.name}. Giá mới áp dụng cho lần mua sau.`,
      );
    },
  });

  const errors = packErrors(draft, packs, editingId);
  const errorCount = tried ? packErrorCount(errors) : 0;
  const base = packs[0] ?? null;
  const comparison = comparePack(draft, base, editingId);
  const credits = parseWholeNumber(draft.credits);
  const price = parseWholeNumber(draft.price);
  const validNumbers = !errors.credits && !errors.price;
  const minutes = validNumbers && perMinute ? Math.floor(credits / perMinute) : null;
  const name = draft.name.trim();
  const badge = draft.badge.trim();

  const set = (change: Partial<PackDraft>) => setDraft((d) => ({ ...d, ...change }));
  const submit = () => {
    if (packErrorCount(errors) > 0) {
      setTried(true);
      return;
    }
    const othersOnSale = packs.some((p) => p.id !== editingId && p.is_active);
    if (!draft.isActive && !othersOnSale) {
      setTried(true);
      setWarn('Cần ít nhất một gói đang bán để người dùng nạp được credit. Bạn bật “Đang bán” rồi lưu lại.');
      return;
    }
    setWarn(null);
    save.mutate(packValues(draft));
  };
  const saveError = save.error ? friendlyError(save.error, PACK_ERRORS) : null;
  const fieldError = (key: keyof typeof errors) => (tried && errors[key] ? errors[key] : undefined);

  return (
    <section aria-labelledby="pack-edit-title" className={classes.stack}>
      <div className={classes.cardHead}>
        <div>
          <h3 id="pack-edit-title" className={classes.h2}>
            {isNew ? 'Thêm gói mới' : `Sửa ${pack.name}`}
          </h3>
          <p className={classes.sub}>
            {isNew
              ? 'Gói mới hiện ở cuối danh sách trên trang Credit.'
              : 'Giá mới chỉ áp dụng cho lần mua sau. Người đã mua giữ nguyên credit.'}
          </p>
        </div>
        <button type="button" aria-label="Đóng phần sửa gói" className={classes.iconButton} onClick={onClose}>
          <IconClose size={18} />
        </button>
      </div>
      <div className={classes.packEditor}>
        <div className={classes.packForm}>
          <div className={classes.packFields}>
            <TextInput
              inputWrapperOrder={['label', 'input', 'description', 'error']}
              label="Tên gói"
              placeholder="Ví dụ: Gói Sinh viên"
              value={draft.name}
              onChange={(e) => set({ name: e.currentTarget.value })}
              error={fieldError('name')}
              description={fieldError('name') ? undefined : 'Tên hiện trên thẻ gói ở trang Credit.'}
            />
            <TextInput
              inputWrapperOrder={['label', 'input', 'description', 'error']}
              label="Số credit"
              inputMode="numeric"
              placeholder="Ví dụ: 50"
              value={draft.credits}
              onChange={(e) => set({ credits: e.currentTarget.value })}
              error={fieldError('credits')}
              description={
                fieldError('credits')
                  ? undefined
                  : minutes !== null
                    ? `Khoảng ${formatNumber(minutes)} phút video với bảng giá hiện tại.`
                    : 'Số credit người dùng nhận khi mua gói.'
              }
            />
            <TextInput
              inputWrapperOrder={['label', 'input', 'description', 'error']}
              label="Giá bán (đồng)"
              inputMode="numeric"
              placeholder="Ví dụ: 149000"
              value={draft.price}
              onChange={(e) => set({ price: e.currentTarget.value })}
              error={fieldError('price')}
              description={
                fieldError('price') ? undefined : (moneyHint(draft.price) ?? 'Nhập số tiền, ví dụ 149000 hoặc 149.000.')
              }
            />
            <TextInput
              inputWrapperOrder={['label', 'input', 'description', 'error']}
              label="Nhãn trên gói"
              placeholder="Ví dụ: Tiết kiệm 15%"
              value={draft.badge}
              onChange={(e) => set({ badge: e.currentTarget.value })}
              error={fieldError('badge')}
              description={fieldError('badge') ? undefined : 'Không bắt buộc. Hiện ở góc thẻ gói.'}
            />
          </div>
          <Switch
            classNames={switchClassNames}
            withThumbIndicator={false}
            checked={draft.isActive}
            onChange={(e) => set({ isActive: e.currentTarget.checked })}
            label="Đang bán"
            description="Tắt để ẩn gói khỏi trang Credit mà không mất dữ liệu."
          />
          <div className={classes.compare} data-tone={comparison.tone}>
            <span>{comparison.text}</span>
            {comparison.suggestBadge ? (
              <Button
                className="vd-pop"
                variant="default"
                size="sm"
                leftSection={<IconCheck size={14} />}
                onClick={() => set({ badge: comparison.suggestBadge ?? '' })}
              >
                Dùng nhãn “{comparison.suggestBadge}”
              </Button>
            ) : null}
          </div>
          {errorCount > 0 ? (
            <p role="alert" className={classes.errorText}>
              Có {errorCount} ô cần sửa trước khi lưu.
            </p>
          ) : null}
          {warn ? (
            <Notice tone="warning" role="alert">
              {warn}
            </Notice>
          ) : null}
          {saveError ? (
            <Notice tone="danger" role="alert" title={saveError.title}>
              {saveError.text}
            </Notice>
          ) : null}
          <div className={classes.actions}>
            <Button leftSection={<IconCheck size={16} />} loading={save.isPending} onClick={submit}>
              {isNew ? 'Lưu gói mới' : 'Lưu gói'}
            </Button>
            <Button variant="default" onClick={onClose} disabled={save.isPending}>
              Huỷ
            </Button>
          </div>
        </div>
        <div className={classes.preview}>
          <div className={classes.previewLabel}>Người dùng sẽ thấy</div>
          <div className={classes.previewCard} data-off={draft.isActive ? undefined : ''}>
            <div className={classes.previewTitle}>
              <h4 className={classes.previewName} data-placeholder={name ? undefined : ''}>
                {name || 'Tên gói'}
              </h4>
              {badge ? (
                <KitBadge tone="success" className="vd-pop">
                  {badge}
                </KitBadge>
              ) : null}
            </div>
            <div className={classes.previewCredits}>
              <span>{Number.isInteger(credits) ? formatNumber(credits) : '0'}</span>
              <span>credit</span>
            </div>
            <div className={classes.previewPrice}>{Number.isInteger(price) ? formatMoney(price) : '0đ'}</div>
            <div className={classes.hint}>
              {validNumbers
                ? `${perCreditLabel(price, credits)}${minutes !== null ? ` · Khoảng ${formatNumber(minutes)} phút video` : ''}`
                : 'Giá mỗi credit sẽ hiện khi bạn nhập đủ số credit và giá bán'}
            </div>
            <span aria-hidden="true" className={classes.previewButton}>
              Chọn gói này
            </span>
          </div>
          <p className={classes.previewNote} data-tone={draft.isActive ? undefined : 'warning'}>
            {draft.isActive
              ? 'Bản xem trước, giống thẻ gói trên trang Credit.'
              : 'Gói đang tắt: người dùng không thấy thẻ này.'}
          </p>
        </div>
      </div>
    </section>
  );
}
