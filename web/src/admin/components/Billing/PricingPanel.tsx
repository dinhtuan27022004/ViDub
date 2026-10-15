import { Button, Select, Switch, TextInput } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import {
  pricingSettingsQuery,
  savePricingSettings,
  type AdminPack,
  type CreditExpiry,
  type ExtraVersion,
  type PricingSettings,
  type RerunEdited,
} from '@/api/adminBilling';
import { conflictCurrent, isVersionConflict } from '@/api/client';
import { qk } from '@/api/queryKeys';
import { ConfirmDialog } from '@/shared/components/ConfirmDialog';
import { ErrorState } from '@/shared/components/ErrorState';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { formatTime } from '@/shared/format';

import { KitBadge } from '../Dashboard/AdminKit';
import { delay, kit } from '../Dashboard/kitStyle';
import { TechDetails } from '../TechDetails';

import classes from './Billing.module.css';
import { switchClassNames } from './switchStyle';
import {
  draftFromSettings,
  EXPIRY_LABEL,
  EXTRA_LABEL,
  pricingBody,
  pricingChanges,
  pricingErrorCount,
  pricingErrors,
  pricingExamples,
  pricingRows,
  RERUN_OPTION_LABEL,
  SAMPLE_DURATION_LABEL,
  SAMPLE_MINUTES,
  type PricingDraft,
} from './billingModel';

type Mode = 'view' | 'edit' | 'confirm';

/** Bút chì (nút "Sửa bảng giá"), nét như icons.tsx. */
function IconPencil() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M12 20h9" />
      <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
    </svg>
  );
}

const EXTRA_OPTIONS = (Object.keys(EXTRA_LABEL) as ExtraVersion[]).map((v) => ({ value: v, label: EXTRA_LABEL[v] }));
const RERUN_OPTIONS = (Object.keys(RERUN_OPTION_LABEL) as RerunEdited[]).map((v) => ({
  value: v,
  label: RERUN_OPTION_LABEL[v],
}));
const EXPIRY_OPTIONS = (Object.keys(EXPIRY_LABEL) as CreditExpiry[]).map((v) => ({ value: v, label: EXPIRY_LABEL[v] }));

/** Gói dùng cho dòng ví dụ cuối: gói đang bán có nhãn, không có thì gói đang bán thứ hai. */
function popularPack(packs: readonly AdminPack[]): AdminPack | null {
  const active = packs.filter((p) => p.is_active);
  return active.find((p) => p.badge) ?? active[1] ?? active[0] ?? null;
}

export interface PricingPanelProps {
  packs: readonly AdminPack[];
}

/** Tab Bảng giá: xem cài đặt đang áp dụng; sửa, xem lại thay đổi, xác nhận "Áp dụng bảng giá mới?" rồi lưu. */
export function PricingPanel({ packs }: PricingPanelProps) {
  const settings = useQuery(pricingSettingsQuery());
  if (!settings.data) {
    return settings.error ? (
      <ErrorState error={settings.error} onRetry={() => void settings.refetch()} />
    ) : (
      <LoadingState label="Đang tải bảng giá…" />
    );
  }
  return <PricingEditor saved={settings.data} packs={packs} />;
}

interface SavedNote {
  at: string;
  changes: string[];
}

function PricingEditor({ saved, packs }: { saved: PricingSettings; packs: readonly AdminPack[] }) {
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<Mode>('view');
  const [draft, setDraft] = useState<PricingDraft>(() => draftFromSettings(saved));
  const [tried, setTried] = useState(false);
  const [savedNote, setSavedNote] = useState<SavedNote | null>(null);
  const [conflict, setConflict] = useState(false);

  const save = useMutation({
    mutationFn: (body: ReturnType<typeof pricingBody>) => savePricingSettings(body),
    onSuccess: (next, _body) => {
      const changes = pricingChanges(draftFromSettings(saved), draftFromSettings(next));
      queryClient.setQueryData(qk.admin.billing.settings(), next);
      // Trang Credit và báo giá của người dùng đọc bảng giá công khai: làm mới.
      void queryClient.invalidateQueries({ queryKey: qk.billing.packs() });
      setSavedNote({ at: formatTime(next.updated_at), changes });
      setDraft(draftFromSettings(next));
      setTried(false);
      setConflict(false);
      setMode('view');
    },
    onError: (error) => {
      if (isVersionConflict(error)) {
        const current = conflictCurrent<PricingSettings>(error);
        if (current) queryClient.setQueryData(qk.admin.billing.settings(), current);
        else void queryClient.invalidateQueries({ queryKey: qk.admin.billing.settings() });
        setConflict(true);
        setMode('edit');
      }
    },
  });

  const editing = mode !== 'view';
  const errors = pricingErrors(draft);
  const errorCount = pricingErrorCount(errors);
  const changes = pricingChanges(draftFromSettings(saved), draft);
  const examples = pricingExamples(saved, draft, popularPack(packs));
  const savedTech = [
    `credits_per_minute ${saved.credits_per_minute} · rounding ceil_minute · version ${saved.version}`,
    `signup_bonus ${saved.signup_bonus} · extra_version ${saved.extra_version} · rerun_edited ${saved.rerun_edited}`,
    `hold_on_start true · auto_refund ${[saved.auto_refund_failed ? 'failed' : '', saved.auto_refund_cancelled ? 'cancelled' : ''].filter(Boolean).join(', ') || 'none'}`,
    `credit_expiry ${saved.credit_expiry} · low_balance_threshold ${saved.low_balance_threshold} · order_expiry_minutes ${saved.order_expiry_minutes}`,
  ];

  const update = (change: Partial<PricingDraft>) => {
    setDraft((d) => ({ ...d, ...change }));
    // Đổi một ô khi hộp xác nhận đang mở thì quay lại sửa để hộp không hiện thay đổi cũ.
    if (mode === 'confirm') setMode('edit');
  };
  const askSave = () => {
    if (errorCount > 0) {
      setTried(true);
      return;
    }
    if (changes.length === 0) return;
    save.reset();
    setMode('confirm');
  };
  const cancel = () => {
    setDraft(draftFromSettings(saved));
    setTried(false);
    setConflict(false);
    save.reset();
    setMode('view');
  };
  const saveError = save.error && !isVersionConflict(save.error) ? save.error : null;

  return (
    <section aria-labelledby="pricing-title" className={`${classes.card} vd-fade-up`}>
      <div className={classes.cardHead} data-align="center">
        <h2 id="pricing-title" className={classes.h2}>
          Bảng giá
        </h2>
        {editing ? (
          <span className={classes.editingBadge}>
            <span aria-hidden="true" className={`${classes.editingDot} ${kit.live}`} />
            Đang sửa, chưa lưu
          </span>
        ) : (
          <Button
            variant="default"
            size="sm"
            leftSection={<IconPencil />}
            onClick={() => {
              setDraft(draftFromSettings(saved));
              setSavedNote(null);
              setTried(false);
              setMode('edit');
            }}
          >
            Sửa bảng giá
          </Button>
        )}
      </div>

      {!editing && savedNote ? (
        <Notice tone="success" title={`Đã lưu bảng giá lúc ${savedNote.at}`} onClose={() => setSavedNote(null)}>
          Áp dụng cho video bắt đầu từ bây giờ. Trang Credit của người dùng đã cập nhật.
          {savedNote.changes.length ? (
            <ul className={classes.changeList}>
              {savedNote.changes.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          ) : null}
        </Notice>
      ) : null}

      {!editing ? (
        <div className={classes.rows}>
          {pricingRows(saved).map((r, i) => (
            <div key={r.label} className={`${classes.row} vd-fade-up`} style={delay(i * 50)}>
              <span className={classes.rowLabel}>
                <span className={classes.rowName}>{r.label}</span>
                <span className={classes.rowNote}>{r.note}</span>
              </span>
              <span className={classes.rowValue}>{r.value}</span>
            </div>
          ))}
        </div>
      ) : (
        <>
          {conflict ? (
            <Notice tone="warning" role="alert" title="Bảng giá vừa được lưu ở nơi khác">
              Danh sách thay đổi bên dưới đã so với bảng giá mới nhất. Bạn xem lại rồi lưu lần nữa nhé.
            </Notice>
          ) : null}
          <div className={classes.editGrid}>
            <div className={classes.editCol}>
              <TextInput
                inputWrapperOrder={['label', 'input', 'description', 'error']}
                label="Số credit cho mỗi phút video"
                inputMode="numeric"
                value={draft.perMinute}
                onChange={(e) => update({ perMinute: e.currentTarget.value })}
                error={tried && errors.perMinute ? errors.perMinute : undefined}
                description={
                  tried && errors.perMinute
                    ? undefined
                    : `Làm tròn lên theo phút: video ${SAMPLE_DURATION_LABEL} tính là ${SAMPLE_MINUTES} phút.`
                }
              />
              <TextInput
                inputWrapperOrder={['label', 'input', 'description', 'error']}
                label="Tặng khi đăng ký (credit)"
                inputMode="numeric"
                value={draft.bonus}
                onChange={(e) => update({ bonus: e.currentTarget.value })}
                error={tried && errors.bonus ? errors.bonus : undefined}
                description={tried && errors.bonus ? undefined : 'Cộng một lần cho mỗi tài khoản mới.'}
              />
              <Select
                label="Lồng lại bằng giọng khác"
                data={EXTRA_OPTIONS}
                value={draft.extra}
                onChange={(v) => v && update({ extra: v as ExtraVersion })}
                description="Khi người dùng lồng lại một video bằng giọng khác."
                inputWrapperOrder={['label', 'input', 'description', 'error']}
              />
              <Select
                label="Sửa phụ đề rồi tạo lại video"
                data={RERUN_OPTIONS}
                value={draft.rerun}
                onChange={(v) => v && update({ rerun: v as RerunEdited })}
                description="Chỉ những câu đã sửa được đọc lại giọng."
                inputWrapperOrder={['label', 'input', 'description', 'error']}
              />
              <Select
                label="Hạn dùng credit"
                data={EXPIRY_OPTIONS}
                value={draft.expiry}
                onChange={(v) => v && update({ expiry: v as CreditExpiry })}
                description="Chỉ áp dụng cho credit được cộng sau khi lưu."
                inputWrapperOrder={['label', 'input', 'description', 'error']}
              />
            </div>
            <div className={classes.editCol}>
              <div className={classes.switches}>
                <h3 className={classes.h3}>Hoàn credit tự động</h3>
                <Switch
                  classNames={switchClassNames}
                  withThumbIndicator={false}
                  checked={draft.refundFailed}
                  onChange={(e) => update({ refundFailed: e.currentTarget.checked })}
                  label={
                    <>
                      Tự hoàn credit khi video gặp sự cố
                      <KitBadge tone="success" size="sm" className={classes.recommend}>
                        Khuyên dùng
                      </KitBadge>
                    </>
                  }
                  description="Người dùng không mất credit khi hệ thống chưa lồng xong được video của họ."
                />
                <Switch
                  classNames={switchClassNames}
                  withThumbIndicator={false}
                  checked={draft.refundCancelled}
                  onChange={(e) => update({ refundCancelled: e.currentTarget.checked })}
                  label="Tự hoàn credit khi người dùng huỷ video"
                  description="Áp dụng khi người dùng huỷ trước lúc video lồng xong."
                />
              </div>
              {mode === 'edit' ? (
                <div className={classes.changes}>
                  <h3 className={classes.h3}>
                    {changes.length ? `Bạn đã đổi ${changes.length} mục` : 'Chưa có thay đổi'}
                  </h3>
                  {changes.length ? (
                    <ul className={classes.changeList}>
                      {changes.map((c) => (
                        <li key={c}>{c}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className={classes.sub}>
                      Bạn đổi một ô bất kỳ, thay đổi sẽ hiện ở đây để bạn xem lại trước khi lưu.
                    </p>
                  )}
                </div>
              ) : null}
              <ConfirmDialog
                opened={mode === 'confirm'}
                tone="primary"
                icon="info"
                title="Áp dụng bảng giá mới?"
                description="Bảng giá mới áp dụng cho video bắt đầu từ bây giờ. Video đang xử lý và credit đang giữ tạm vẫn tính theo cách cũ."
                cancelLabel="Xem lại"
                confirmLabel="Lưu và áp dụng"
                loading={save.isPending}
                onCancel={() => setMode('edit')}
                onConfirm={() => save.mutate(pricingBody(saved, draft))}
              >
                <ul className={classes.changeList}>
                  {changes.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </ul>
                {saveError ? <ErrorState variant="inline" error={saveError} /> : null}
              </ConfirmDialog>
            </div>
            <div className={classes.examples}>
              <h3 className={classes.h3}>Người dùng sẽ trả bao nhiêu</h3>
              {examples.map((x) => (
                <div key={x.label} className={classes.example}>
                  <span>{x.label}</span>
                  <span className={classes.exampleValue}>{x.value}</span>
                </div>
              ))}
            </div>
          </div>
          {mode === 'edit' ? (
            <div className={classes.formFoot}>
              <Button size="lg" onClick={askSave} disabled={changes.length === 0}>
                Lưu bảng giá
              </Button>
              <Button variant="default" onClick={cancel}>
                Huỷ thay đổi
              </Button>
              {changes.length === 0 ? <span className={classes.hint}>Bạn chưa đổi mục nào.</span> : null}
              {tried && errorCount > 0 ? (
                <span role="alert" className={classes.errorText}>
                  {errorCount > 1 ? `Có ${errorCount} ô cần sửa trước khi lưu.` : 'Có 1 ô cần sửa trước khi lưu.'}
                </span>
              ) : null}
            </div>
          ) : null}
        </>
      )}
      <TechDetails lines={savedTech} />
    </section>
  );
}
