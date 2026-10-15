import { Button, Modal } from '@mantine/core';
import { useEffect, useRef, type ReactNode } from 'react';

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

type StepState = 'done' | 'running' | 'waiting';

const STATE_LABEL: Record<StepState, string> = { done: 'Xong', running: 'Đang làm', waiting: 'Chờ' };

/** Dấu tick vẽ nét trong vòng tròn của bước đã xong. */
function DoneTick() {
  return (
    <svg
      className={classes.tick}
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="3.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M5 12l5 5 9-10" />
    </svg>
  );
}

/**
 * Hộp xử lý giữa các bước theo prototype "Đỏ nhung": câu bước đang làm và phần trăm lớn, thanh tiến độ sọc chạy,
 * danh sách bước Xong/Đang làm/Chờ (tick vẽ nét, vòng xoay, số thứ tự); xong thì tự sang bước kế. Không đóng được
 * khi đang chạy (không có nút đóng, Esc và bấm ra ngoài không có tác dụng).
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
      size={600}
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
            <div className={classes.meter}>
              <div className={classes.now}>
                <span className={classes.nowText} aria-live="polite">
                  {nowText}
                </span>
                <span className={`vd-num ${classes.pct}`}>{pct}%</span>
              </div>
              <div
                className={classes.track}
                role="progressbar"
                aria-label={heading}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={pct}
                aria-valuetext={`${pct}%`}
              >
                <div className={classes.fill} style={{ width: `${pct}%` }} data-done={done || undefined} />
              </div>
            </div>
            <ol className={classes.steps}>
              {list.map((label, index) => {
                const state: StepState = done || index < current ? 'done' : index === current ? 'running' : 'waiting';
                return (
                  <li key={label} className={classes.step} data-state={state}>
                    <span aria-hidden="true" className={classes.marker} data-state={state}>
                      {state === 'done' ? <DoneTick /> : state === 'running' ? <span className={classes.spin} /> : index + 1}
                    </span>
                    <span className={classes.label}>{label}</span>
                    <span className={classes.state} data-state={state}>
                      {state === 'running' ? <span aria-hidden="true" className={classes.liveDot} /> : null}
                      {STATE_LABEL[state]}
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
