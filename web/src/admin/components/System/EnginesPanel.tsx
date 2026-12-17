import { useState } from 'react';

import { Notice } from '@/shared/components/Notice';
import { Pager } from '@/shared/components/Pager';

import { TechDetails } from '../TechDetails';

import { Dot, Pill } from './StatusParts';
import classes from './System.module.css';
import type { EngineGroup, EngineRow, WorkerState } from './systemModel';

/** Số dòng mỗi trang (prototype ENGINE_PAGE). */
const PAGE_SIZE = 5;

const FILTERS: { key: EngineGroup | 'all'; label: string }[] = [
  { key: 'voice', label: 'Giọng lồng tiếng' },
  { key: 'translate', label: 'Dịch' },
  { key: 'other', label: 'Các bước khác' },
  { key: 'all', label: 'Tất cả' },
];

export interface EnginesPanelProps {
  rows: EngineRow[];
  /** false khi không đọc được capabilities: chỉ có bộ mặc định của từng bước. */
  complete: boolean;
  gpu: WorkerState;
}

/** Tab Bộ giọng và công cụ: bộ giọng, cách dịch và công cụ của các bước khác, có lọc theo nhóm và phân trang. */
export function EnginesPanel({ rows, complete, gpu }: EnginesPanelProps) {
  const [filter, setFilter] = useState<EngineGroup | 'all'>('voice');
  const [page, setPage] = useState(1);
  const shown = rows.filter((r) => filter === 'all' || r.group === filter);
  const pages = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
  const current = Math.min(page, pages);
  const pageRows = shown.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);
  const installed = rows.filter((r) => r.tone !== 'off').length;
  const missing = rows.length - installed;
  const listLabel = FILTERS.find((f) => f.key === filter)?.label ?? '';
  const gpuOff = gpu === 'down' || gpu === 'never';

  return (
    <section aria-labelledby="engines-title" className={`${classes.card} ${classes.fade}`}>
      <div className={classes.cardHead}>
        <h2 id="engines-title" className={classes.h2}>
          Bộ giọng và công cụ xử lý
        </h2>
        <Pill tone={missing ? 'warn' : 'ok'} dot={false} label={`${installed} trên ${rows.length} bộ đã cài`} />
      </div>
      {!complete ? (
        <Notice tone="info" className={classes.engineNote}>
          Chưa đọc được danh sách đầy đủ các bộ giọng và cách dịch đang cài. Dưới đây là bộ mặc định của từng bước.
        </Notice>
      ) : null}
      {gpu === 'slow' ? (
        <Notice tone="warning" className={classes.engineNote}>
          Các bộ chạy trên máy xử lý chính đang chậm hơn bình thường.
        </Notice>
      ) : gpuOff ? (
        <Notice tone="danger" className={classes.engineNote}>
          Các bộ chạy trên máy xử lý chính tạm thời chưa dùng được cho tới khi máy kết nối lại.
        </Notice>
      ) : null}
      <div role="group" aria-label="Lọc theo nhóm" className={classes.segments}>
        {FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            className={classes.segment}
            aria-pressed={filter === f.key}
            onClick={() => {
              setFilter(f.key);
              setPage(1);
            }}
          >
            {f.label}
            <span className={classes.segmentCount}>
              {f.key === 'all' ? rows.length : rows.filter((r) => r.group === f.key).length}
            </span>
          </button>
        ))}
      </div>
      <ul aria-label={listLabel} className={`${classes.list} ${classes.engines}`}>
        {pageRows.map((e, index) => (
          <li
            key={`${filter}-${current}-${e.key}`}
            className={`${classes.engine} ${classes.fade}`}
            data-tone={e.tone}
            style={{
              animationDelay: `calc(var(--vd-motion-k) * ${index * 50}ms)`,
            }}
          >
            <div className={classes.engineMain}>
              <div className={classes.engineName}>
                <span>{e.name}</span>
                {e.isDefault ? <Pill tone="info" label="Mặc định" /> : null}
                {e.isRunning && !gpuOff ? <Pill tone="ok" label="Đang chạy" /> : null}
              </div>
              <div className={classes.where}>
                {e.whereLabel}: {e.where}
              </div>
              {e.caps.length ? (
                <div className={classes.caps}>
                  {e.caps.map((c) => (
                    <span key={c.label} className={classes.cap} data-warn={c.warn ? '' : undefined}>
                      {c.label}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
            <span className={`${classes.status} ${classes.word}`} data-tone={e.tone}>
              <Dot tone={e.tone} />
              {e.status}
            </span>
          </li>
        ))}
      </ul>
      <div className={classes.foot}>
        <span className="vd-num">
          Đang hiện {shown.length} trên {rows.length} bộ. {installed} bộ đã cài
          {missing ? `, ${missing} bộ chưa cài.` : '.'}
        </span>
        <Pager page={current} pageCount={pages} onChange={setPage} label="Trang danh sách bộ giọng và công cụ" />
      </div>
      <TechDetails lines={shown.map((e) => `${e.name}: ${e.tech}`)} />
    </section>
  );
}
