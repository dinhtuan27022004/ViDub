import { Button, Checkbox, Select } from '@mantine/core';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import { runCleanup, type CleanupReport, type SystemStatus } from '@/api/adminSystem';
import { qk } from '@/api/queryKeys';
import { ErrorState } from '@/shared/components/ErrorState';
import {
  IconArrowRight,
  IconCheck,
  IconCheckCircle,
  IconClose,
  IconTrash,
  IconWarning,
} from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatFileSize, formatNumber } from '@/shared/format';

import { TechDetails } from '../TechDetails';

import { Pill } from './StatusParts';
import classes from './System.module.css';
import {
  CLEAN_DAY_OPTIONS,
  CLEAN_DEEP,
  CLEAN_NORMAL,
  cleanupEmptyText,
  cleanupKeep,
  DISK_LOW_GB,
  formatClock,
} from './systemModel';

type Phase = 'idle' | 'scanning' | 'preview' | 'running';

interface Preview {
  days: string;
  normal: CleanupReport;
  deep: CleanupReport;
}

interface LastClean {
  jobs: number;
  freedBytes: number;
  deep: boolean;
  days: string;
}

export interface StoragePanelProps {
  status: SystemStatus;
  low: boolean;
}

function sizeLabel(bytes: number): string {
  return bytes <= 0 ? '0 GB' : formatFileSize(bytes);
}

/** Tab Lưu trữ: chỗ trống của ổ, phiên bản phần mềm, Dọn video cũ (xem trước bằng dry_run rồi xác nhận). */
export function StoragePanel({ status, low }: StoragePanelProps) {
  const queryClient = useQueryClient();
  const [days, setDays] = useState<string>('30');
  const [phase, setPhase] = useState<Phase>('idle');
  const [preview, setPreview] = useState<Preview | null>(null);
  const [deep, setDeep] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [toast, setToast] = useState<LastClean | null>(null);
  const [freed, setFreed] = useState<{
    bytes: number;
    count: number;
    at: string;
  } | null>(null);
  const [copied, setCopied] = useState(false);
  const copyTimer = useRef<number | null>(null);
  const scanId = useRef(0);

  useEffect(
    () => () => {
      if (copyTimer.current !== null) window.clearTimeout(copyTimer.current);
    },
    [],
  );

  const scan = async (forDays: string) => {
    const id = ++scanId.current;
    setPhase('scanning');
    setError(null);
    setDeep(false);
    setToast(null);
    try {
      const older = Number(forDays);
      const [normal, deepReport] = await Promise.all([
        runCleanup({ older_than_days: older, dry_run: true, archive: false }),
        runCleanup({ older_than_days: older, dry_run: true, archive: true }),
      ]);
      if (id !== scanId.current) return;
      setPreview({ days: forDays, normal, deep: deepReport });
      setPhase('preview');
    } catch (e) {
      if (id !== scanId.current) return;
      setError(e);
      setPhase('idle');
    }
  };

  const confirm = async () => {
    if (!preview) return;
    const report = deep ? preview.deep : preview.normal;
    if (report.jobs <= 0) return;
    setPhase('running');
    setError(null);
    try {
      const done = await runCleanup({
        older_than_days: Number(preview.days),
        dry_run: false,
        archive: deep,
      });
      setToast({
        jobs: done.jobs,
        freedBytes: done.freed_bytes,
        deep,
        days: preview.days,
      });
      setFreed((f) => ({
        bytes: (f?.bytes ?? 0) + done.freed_bytes,
        count: (f?.count ?? 0) + 1,
        at: formatClock(new Date()),
      }));
      setPreview(null);
      setDeep(false);
      setPhase('idle');
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.admin.system.status() }),
        queryClient.invalidateQueries({ queryKey: qk.system.health() }),
      ]);
    } catch (e) {
      setError(e);
      setPhase('preview');
    }
  };

  const cancel = () => {
    scanId.current += 1;
    setPreview(null);
    setDeep(false);
    setPhase('idle');
  };

  const versions = `API ${status.version} · cấu hình ${status.profile}`;
  const copyVersions = () => {
    void navigator.clipboard.writeText(versions).catch(() => undefined);
    setCopied(true);
    if (copyTimer.current !== null) window.clearTimeout(copyTimer.current);
    copyTimer.current = window.setTimeout(() => setCopied(false), 2000);
  };

  const busy = phase === 'scanning' || phase === 'running';
  const showPreview = (phase === 'preview' || phase === 'running') && preview !== null;
  const free = status.storage.free_gb;
  const freeText = `${formatNumber(free, Number.isInteger(free) ? 0 : 1)} GB`;

  return (
    <div className={classes.stack}>
      {!showPreview ? (
        <div className={classes.row2}>
          <section
            aria-labelledby="storage-title"
            className={`${classes.card} ${classes.fade}`}
            data-tone={low ? 'warn' : undefined}
          >
            <div className={classes.cardHead}>
              <h2 id="storage-title" className={classes.h2}>
                Ổ lưu trữ
              </h2>
              <Pill tone={low ? 'warn' : 'ok'} label={low ? 'Sắp đầy' : 'Còn nhiều chỗ'} />
            </div>
            <div className={classes.diskValue}>
              <b>{freeText}</b>
              <span>còn trống</span>
            </div>
            <dl className={classes.dl}>
              <dt>Cảnh báo khi</dt>
              <dd>còn dưới {DISK_LOW_GB} GB trống</dd>
            </dl>
            {freed ? (
              <p className={classes.freed}>
                <IconCheckCircle size={18} />
                <span>
                  {freed.count > 1
                    ? `Đã giải phóng tổng ${sizeLabel(freed.bytes)} qua ${freed.count} lần dọn, lần cuối lúc ${freed.at}`
                    : `Vừa giải phóng ${sizeLabel(freed.bytes)} lúc ${freed.at}`}
                </span>
              </p>
            ) : null}
            <a href="#don-video" className={classes.link}>
              Dọn video cũ để lấy thêm chỗ
              <IconArrowRight size={16} />
            </a>
            <TechDetails
              lines={[
                `${status.storage.data_dir} · free_gb ${status.storage.free_gb}`,
                `checks.disk: ${low ? 'low' : 'ok'} · low khi free_gb < ${DISK_LOW_GB}`,
              ]}
            />
          </section>
          <section
            aria-labelledby="version-title"
            className={`${classes.card} ${classes.fade}`}
            style={{ animationDelay: 'calc(var(--vd-motion-k) * 80ms)' }}
          >
            <h2 id="version-title" className={classes.h2}>
              Phiên bản phần mềm
            </h2>
            <p className={classes.sub}>
              Phiên bản {status.version}, cấu hình {status.profile}. Gửi thông tin này cho nhóm kỹ thuật khi cần hỗ trợ.
            </p>
            <Button
              variant="default"
              className={`${classes.copyBtn} ${classes.btnStrong}${copied ? ` ${classes.btnOn}` : ''}`}
              leftSection={copied ? <IconCheck size={16} /> : null}
              aria-label={copied ? 'Đã chép thông tin phiên bản' : 'Sao chép thông tin phiên bản'}
              onClick={copyVersions}
            >
              {copied ? 'Đã chép' : 'Sao chép thông tin phiên bản'}
            </Button>
            <TechDetails lines={[versions, 'configs/pipeline.yaml']} />
          </section>
        </div>
      ) : null}

      <section
        id="don-video"
        aria-labelledby="clean-title"
        className={`${classes.card} ${classes.fade}`}
        style={{ animationDelay: 'calc(var(--vd-motion-k) * 140ms)' }}
      >
        <h2 id="clean-title" className={classes.h2}>
          Dọn video cũ
        </h2>
        {toast ? (
          <Notice
            tone="success"
            className={classes.engineNote}
            title={`${toast.deep ? 'Đã dọn sâu và lưu trữ' : 'Đã dọn'} ${toast.jobs} video, giải phóng ${sizeLabel(toast.freedBytes)}`}
            actions={
              <Button variant="subtle" size="xs" aria-label="Đóng thông báo" onClick={() => setToast(null)}>
                <IconClose size={16} />
              </Button>
            }
          >
            Ổ lưu trữ còn trống {freeText}.{' '}
            {toast.deep
              ? 'Các video này giờ chỉ còn xem và tải được.'
              : 'Bản mới nhất của mỗi video vẫn còn, người dùng vẫn sửa và tạo lại được.'}
          </Notice>
        ) : null}
        <div className={classes.cleanControls}>
          <Select
            className={classes.cleanSelect}
            size="lg"
            label="Dọn video cũ hơn"
            data={CLEAN_DAY_OPTIONS.map((o) => ({
              value: o.value,
              label: o.label,
            }))}
            value={days}
            disabled={busy}
            onChange={(v) => {
              if (!v) return;
              setDays(v);
              if (phase === 'preview') void scan(v);
            }}
          />
          <Button
            variant="default"
            size="lg"
            className={classes.btnStrong}
            leftSection={<IconTrash size={18} />}
            loading={phase === 'scanning'}
            disabled={busy}
            onClick={() => void scan(days)}
          >
            {phase === 'scanning' ? 'Đang kiểm tra…' : 'Xem trước sẽ dọn gì'}
          </Button>
        </div>
        {error ? (
          <div className={classes.cleanError}>
            <ErrorState variant="inline" error={error} />
          </div>
        ) : null}
        {showPreview ? (
          <CleanupPreview
            preview={preview}
            deep={deep}
            running={phase === 'running'}
            onDeep={setDeep}
            onCancel={cancel}
            onConfirm={() => void confirm()}
          />
        ) : null}
        <details className={classes.how}>
          <summary>Hệ thống dọn những gì?</summary>
          <div className={classes.howCols}>
            <div>
              <strong>Dọn thường xoá</strong>
              <ul>
                {CLEAN_NORMAL.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
              <span className={classes.muted}>Người dùng vẫn sửa phụ đề và tạo lại video được.</span>
            </div>
            <div>
              <strong>Dọn sâu xoá thêm</strong>
              <ul>
                {CLEAN_DEEP.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
              <span className={classes.muted}>
                Video chuyển sang lưu trữ: người dùng chỉ còn xem và tải video đã xong.
              </span>
            </div>
          </div>
        </details>
        <TechDetails
          lines={[
            `POST /api/v1/system/cleanup · older_than_days ${preview?.days ?? days} · dry_run true · archive ${deep ? 'true' : 'false'}`,
            'archive false: xoá audio/source_44k.wav, tts/tmp/, mix/, output/r{n} cũ',
            'archive true: xoá thêm stems/, tts/, refs/, đặt archived=true; sửa hoặc chạy lại trả 409 JOB_ARCHIVED',
            'chỉ xét completed, failed, cancelled; bỏ qua job mẫu, /data/voices, /data/eval',
            toast
              ? `lần cuối: jobs ${toast.jobs} · archived ${toast.deep ? 'true' : 'false'} · freed_bytes ${toast.freedBytes} · older_than_days ${toast.days}`
              : 'chưa dọn lần nào trong phiên này',
          ]}
        />
      </section>
    </div>
  );
}

interface CleanupPreviewProps {
  preview: Preview;
  deep: boolean;
  running: boolean;
  onDeep: (deep: boolean) => void;
  onCancel: () => void;
  onConfirm: () => void;
}

function CleanupPreview({ preview, deep, running, onDeep, onCancel, onConfirm }: CleanupPreviewProps) {
  const report = deep ? preview.deep : preview.normal;
  const hasJobs = report.jobs > 0;
  const extra = Math.max(0, preview.deep.freed_bytes - preview.normal.freed_bytes);
  const canDeep = preview.deep.jobs > 0;
  const action = `${deep ? 'Dọn sâu' : 'Dọn'} ${report.jobs} video`;
  const items = deep ? [...CLEAN_NORMAL, ...CLEAN_DEEP] : [...CLEAN_NORMAL];

  return (
    <div role="region" aria-labelledby="dry-title" aria-live="polite" className={classes.preview}>
      <h3 id="dry-title" className={`${classes.h2} vd-num`}>
        {hasJobs
          ? `${report.jobs} video cũ hơn ${preview.days} ngày, tổng ${sizeLabel(report.freed_bytes)}`
          : 'Không có gì cần dọn'}
      </h3>
      <p className={classes.sub}>
        {hasJobs
          ? `Những phần dưới đây sẽ bị xoá. Bạn kiểm tra lại rồi bấm “${action}” để xoá thật.`
          : cleanupEmptyText(preview.days, deep, canDeep)}
      </p>
      <div className={classes.previewCols}>
        {hasJobs ? (
          <div className={classes.previewCol}>
            <ul aria-label="Những phần sẽ xoá" className={`${classes.list} ${classes.cleanList}`}>
              {items.map((label, index) => (
                <li
                  key={label}
                  className={classes.cleanItem}
                  style={{
                    animationDelay: `calc(var(--vd-motion-k) * ${index * 40}ms)`,
                  }}
                >
                  <span>{label}</span>
                  {(CLEAN_DEEP as readonly string[]).includes(label) ? (
                    <span className={classes.pill} data-tone="warn">
                      Dọn sâu
                    </span>
                  ) : null}
                </li>
              ))}
              <li className={`${classes.cleanItem} ${classes.cleanTotal}`}>
                <span>Tổng sẽ giải phóng</span>
                <span className="vd-num">{sizeLabel(report.freed_bytes)}</span>
              </li>
            </ul>
          </div>
        ) : null}
        <div className={classes.previewCol}>
          {hasJobs ? (
            <Notice tone="warning" icon={<IconWarning size={18} />}>
              Các bản cũ bị xoá nên người dùng không còn nghe và so sánh giọng đọc giữa các bản của những video này. Bản
              mới nhất vẫn giữ nguyên.
            </Notice>
          ) : null}
          {canDeep || deep ? (
            <div className={classes.deepBox}>
              <Checkbox
                checked={deep}
                disabled={running}
                onChange={(e) => onDeep(e.currentTarget.checked)}
                label="Dọn sâu: xoá luôn các file âm thanh tách riêng và các bản lồng cũ"
                description={
                  deep
                    ? `Đã tính thêm ${sizeLabel(extra)} vào tổng ở trên.`
                    : `Lấy thêm khoảng ${sizeLabel(extra)}, nhưng các video này sẽ chuyển sang lưu trữ và không sửa được nữa.`
                }
              />
            </div>
          ) : null}
          {deep && hasJobs ? (
            <Notice tone="danger" role="alert" title={`${report.jobs} video sẽ chuyển sang lưu trữ`}>
              Người dùng vẫn xem và tải được video đã xong, nhưng không sửa phụ đề, đổi giọng hay tạo lại video được
              nữa. Không thể hoàn tác.
            </Notice>
          ) : null}
        </div>
      </div>
      {hasJobs ? (
        <div className={classes.keepBlock}>
          <strong id="keep-title">Luôn giữ lại</strong>
          <ul aria-labelledby="keep-title" className={classes.keep}>
            {cleanupKeep(deep).map((k) => (
              <li key={k} className={classes.keepItem}>
                <span aria-hidden="true" className={classes.keepIcon}>
                  <IconCheck size={14} />
                </span>
                <span>{k}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className={classes.cleanActions}>
        <Button variant="default" className={classes.btnStrong} onClick={onCancel} disabled={running}>
          {hasJobs ? 'Huỷ' : 'Đóng'}
        </Button>
        {hasJobs ? (
          <Button color="red" leftSection={<IconTrash size={16} />} loading={running} onClick={onConfirm}>
            {running ? 'Đang dọn…' : action}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
