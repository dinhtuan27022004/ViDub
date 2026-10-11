import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import {
  JOURNEY_STEPS,
  journeyStepState,
  type JourneyProgress,
  type JourneyStepKey,
  type JourneyStepState,
} from './journey';
import classes from './JourneyBar.module.css';

const SR_SUFFIX: Record<JourneyStepState, string> = {
  done: ' (đã xong)',
  current: ' (bước hiện tại)',
  todo: ' (chưa tới)',
  failed: ' (gặp sự cố)',
};

export interface JourneyBarProps {
  jobId: string;
  /** Bước của trang đang mở. */
  current: JourneyStepKey;
  /** Bước đã tới và bước gặp sự cố, thường lấy bằng journeyProgress(job). */
  progress?: JourneyProgress;
  /** Nút chính của trang ở cuối thanh (thường là "Tiếp tục" mở ProcessingDialog). */
  action?: ReactNode;
}

/**
 * Thanh hành trình 4 bước dạng mũi tên theo prototype: bước hiện tại nền xanh đậm, bước đã xong nền xanh nhạt,
 * bước chưa tới nền xám, bước gặp sự cố nền đỏ. Mọi bước là liên kết.
 */
export function JourneyBar({ jobId, current, progress, action }: JourneyBarProps) {
  const effective: JourneyProgress = progress ?? { reached: current, failed: null };
  return (
    <div className={classes.row}>
      <nav aria-label="Các trang của video" className={classes.nav}>
        <ol aria-label="Các bước của video" className={classes.steps}>
          {JOURNEY_STEPS.map((step, index) => {
            const state = journeyStepState(step.key, current, effective);
            const position = index === 0 ? 'first' : index === JOURNEY_STEPS.length - 1 ? 'last' : 'middle';
            return (
              <li
                key={step.key}
                className={classes.item}
                aria-current={state === 'current' || (state === 'failed' && step.key === current) ? 'step' : undefined}
              >
                <Link
                  to={step.path(jobId)}
                  title={step.hint}
                  className={classes.step}
                  data-state={state}
                  data-position={position}
                >
                  <span aria-hidden="true" className="vd-num">
                    {state === 'failed' ? '!' : `${index + 1}.`}
                  </span>
                  <span>
                    {step.label}
                    <span className="vd-sr-only">{SR_SUFFIX[state]}</span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ol>
      </nav>
      {action ? <div className={classes.action}>{action}</div> : null}
    </div>
  );
}
