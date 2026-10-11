import { Button, Modal, Progress } from '@mantine/core';
import { useEffect, useRef, type ReactNode } from 'react';

import { IconCheck } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';

import { PROCESSING_PRESETS, type ProcessingKind } from './processing';
import classes from './ProcessingDialog.module.css';

/** Chờ một chút ở 100% rồi mới mở bước kế, như prototype. */
const CONTINUE_DELAY_MS = 400;

export interface ProcessingDialogProps {
  opened: boolean;
  /** Bộ chữ có sẵn: address, translate, dub. */
  kind?: ProcessingKind;
  /** Tự đặt chữ khi không dùng kind. */
  title?: string;
  description?: string;
  steps?: readonly string[];
  /** 0–100. */
  percent: number;
  /** Bước đang làm (từ 0); mặc định suy từ phần trăm. */
  activeStep?: number;
  /** Xong: hiện "Xong, đang mở bước tiếp theo…" rồi tự gọi onContinue. */
  done?: boolean;
  /** Mở bước kế (thường là navigate tới trang sau). Gọi một lần mỗi lần mở hộp. */
  onContinue?: () => void;
  /** Gặp sự cố: báo bằng lời trong hộp, kèm nút. */
  error?: { title: ReactNode; text?: ReactNode } | null;
  /** Nút khi gặp sự cố (ví dụ "Thử lại"); luôn có nút "Đóng" nếu có onClose. */
  errorActions?: ReactNode;
  onClose?: () => void;
}

/**
 * Hộp xử lý giữa các bước: thanh phần trăm, câu bước đang làm và danh sách bước Xong/Đang làm/Chờ; xong thì tự
 * sang bước kế. Không đóng được khi đang chạy (không có nút đóng, Esc và bấm ra ngoài không có tác dụng).
 */
export function ProcessingDialog({
  opened,
  kind,
  title,
  description,
  steps,
  percent,
  activeStep,
  done = false,
  onContinue,
  error = null,
  errorActions,
  onClose,
}: ProcessingDialogProps) {
  const preset = kind ? PROCESSING_PRESETS[kind] : undefined;
  const heading = title ?? preset?.title ?? '';
  const sub = description ?? preset?.description;
  const list = steps ?? preset?.steps ?? [];
  const pct = done ? 100 : Math.round(Math.min(100, Math.max(0, percent)));
  const count = Math.max(1, list.length);
  const current = done
    ? count
    : Math.min(count - 1, Math.max(0, activeStep ?? Math.floor(pct / (100 / count))));

  const continueRef = useRef(onContinue);
  useEffect(() => {
    continueRef.current = onContinue;
  });
  const continuedRef = useRef(false);
  useEffect(() => {
    if (!opened) {
      continuedRef.current = false;
      return undefined;
    }
    if (!done || error || continuedRef.current) return undefined;
    const timer = setTimeout(() => {
      continuedRef.current = true;
      continueRef.current?.();
    }, CONTINUE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [opened, done, error]);

  const nowText = done ? 'Xong, đang mở bước tiếp theo…' : `${list[current] ?? heading}…`;

  return (
    <Modal
      opened={opened}
      onClose={() => onClose?.()}
      title={heading}
      withCloseButton={false}
      closeOnEscape={Boolean(error)}
      closeOnClickOutside={false}
      trapFocus
      size={520}
      classNames={{ content: classes.content, header: classes.header, body: classes.modalBody }}
    >
      <div className={classes.body}>
        {sub ? <p className={classes.description}>{sub}</p> : null}
        {error ? (
          <>
            <Notice tone="danger" role="alert" title={error.title}>
              {error.text}
            </Notice>
            <div className={classes.buttons}>
              {onClose ? (
                <Button variant="default" onClick={onClose}>
                  Đóng
                </Button>
              ) : null}
              {errorActions}
            </div>
          </>
        ) : (
          <>
            <div>
              <div className={classes.now}>
                <span className={classes.nowText} aria-live="polite">
                  {nowText}
                </span>
                <span className={classes.pct}>{pct}%</span>
              </div>
              <Progress value={pct} aria-label={heading} aria-valuetext={`${pct}%`} />
            </div>
            <ol className={classes.steps}>
              {list.map((label, index) => {
                const state = done || index < current ? 'done' : index === current ? 'running' : 'waiting';
                return (
                  <li key={label} className={classes.step} data-state={state}>
                    <span aria-hidden="true" className={classes.marker} data-state={state}>
                      {state === 'done' ? <IconCheck size={14} strokeWidth={3} /> : index + 1}
                    </span>
                    <span className={classes.label}>{label}</span>
                    <span className={classes.state} data-state={state}>
                      {state === 'done' ? 'Xong' : state === 'running' ? 'Đang làm' : 'Chờ'}
                    </span>
                  </li>
                );
              })}
            </ol>
          </>
        )}
      </div>
    </Modal>
  );
}
