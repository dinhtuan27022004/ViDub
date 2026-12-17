import { Button, Loader, Select } from '@mantine/core';
import { useState } from 'react';

import { downloadMosCsv, type MosResults, type MosSet } from '@/api/adminEval';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconCheck, IconCheckCircle, IconClose, IconDownload } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { formatNumber } from '@/shared/format';

import { saveFile } from '../Billing/saveFile';
import { TechDetails } from '../TechDetails';

import { Badge } from './Badge';
import classes from './Eval.module.css';
import {
  BADGE_LABEL,
  bestSystem,
  CRITERIA,
  nullInfo,
  scaleWord,
  SCALE_TONE,
  score2,
  scoreOf,
  sortResults,
  voiceInfo,
  type CriterionKey,
} from './evalModel';

export interface ResultsPanelProps {
  set: MosSet;
  results: MosResults | undefined;
  error: unknown;
  onRetry: () => void;
}

type ExportState = { kind: 'idle' } | { kind: 'working' } | { kind: 'done' } | { kind: 'error'; text: string };

/** Tab Kết quả: điểm từng giọng theo câu hỏi dạng thanh 1–5 kèm khoảng tin cậy 95%, bảng 3 câu hỏi, tải CSV. */
export function ResultsPanel({ set, results, error, onRetry }: ResultsPanelProps) {
  const [criterion, setCriterion] = useState<CriterionKey>('naturalness');
  const [sort, setSort] = useState<'order' | 'score'>('order');
  const [exp, setExp] = useState<ExportState>({ kind: 'idle' });

  if (!results) {
    return error ? <ErrorState error={error} onRetry={onRetry} /> : <ResultsLoading />;
  }

  const systems = results.systems;
  const crit = CRITERIA.find((c) => c.key === criterion) ?? CRITERIA[0];
  const best = bestSystem(systems, criterion);
  const ordered = sortResults(systems, criterion, sort);
  const hasRef = systems.some((r) => voiceInfo(r.system).ref);
  const bests = Object.fromEntries(CRITERIA.map((c) => [c.key, bestSystem(systems, c.key)])) as Record<
    CriterionKey,
    string | null
  >;
  const open = results.status === 'open';
  const sub =
    `Điểm trung bình của ${results.raters} người nghe cho ${set.name}, thang 1 (Rất kém) đến 5 (Rất tốt).` +
    (!results.enough_raters && results.min_raters !== null
      ? ` Chưa đủ ${results.min_raters} người tối thiểu nên điểm ${open ? 'còn có thể thay đổi' : 'chỉ để tham khảo'}.`
      : '');

  const exportCsv = async () => {
    setExp({ kind: 'working' });
    try {
      saveFile(await downloadMosCsv(set.id));
      setExp({ kind: 'done' });
    } catch (e) {
      setExp({ kind: 'error', text: friendlyError(e).text });
    }
  };

  return (
    <section aria-labelledby="res-title" className={`${classes.card} ${classes.fade}`}>
      <div className={classes.cardHead}>
        <div className={classes.cardHeadMain}>
          <div className={classes.titleRow}>
            <h2 id="res-title" className={classes.h2Big}>
              Kết quả
            </h2>
            {!results.enough_raters ? <Badge tone="warning">Chỉ để tham khảo</Badge> : null}
          </div>
          <p className={`${classes.sub} vd-num`}>{sub}</p>
        </div>
        <Button
          variant="default"
          size="lg"
          className={classes.btnStrong}
          leftSection={<IconDownload size={18} />}
          loading={exp.kind === 'working'}
          onClick={() => void exportCsv()}
        >
          {exp.kind === 'working' ? 'Đang chuẩn bị…' : 'Tải kết quả (CSV)'}
        </Button>
      </div>
      <div role="status">
        {exp.kind === 'done' ? (
          <Notice
            tone="success"
            role="none"
            className={`${classes.gapTop} ${classes.pop}`}
            icon={<IconCheckCircle size={20} />}
            title="Đã tạo file kết quả"
            actions={
              <Button
                variant="subtle"
                size="xs"
                aria-label="Đóng thông báo tải file"
                onClick={() => setExp({ kind: 'idle' })}
              >
                <IconClose size={16} />
              </Button>
            }
          >
            File CSV của {set.name} có điểm trung bình và số lượt chấm của {systems.length} giọng theo 3 câu hỏi, mở
            được bằng phần mềm bảng tính để vẽ biểu đồ cho báo cáo.
          </Notice>
        ) : exp.kind === 'error' ? (
          <Notice tone="danger" role="none" className={classes.gapTop} title="Chưa tạo được file kết quả">
            {exp.text}
          </Notice>
        ) : null}
      </div>
      <div className={classes.resultControls}>
        <div role="group" aria-label="Chọn câu hỏi để xem điểm" className={classes.segments}>
          {CRITERIA.map((c) => (
            <button
              key={c.key}
              type="button"
              className={classes.segment}
              aria-pressed={criterion === c.key}
              onClick={() => setCriterion(c.key)}
            >
              {c.label}
            </button>
          ))}
        </div>
        <Select
          className={`${classes.sortSelect} ${classes.field}`}
          size="lg"
          label="Sắp xếp"
          value={sort}
          data={[
            { value: 'order', label: 'Theo thứ tự trong khảo sát' },
            { value: 'score', label: 'Điểm cao đến thấp' },
          ]}
          onChange={(v) => setSort(v === 'score' ? 'score' : 'order')}
        />
      </div>
      <p className={classes.question}>
        Người nghe trả lời: <span className={classes.questionText}>“{crit?.question}”</span>
      </p>
      {systems.length === 0 ? (
        <p className={classes.sub}>Chưa có lượt chấm nào. Kết quả hiện ở đây khi có người làm khảo sát.</p>
      ) : (
        <ul
          aria-label={`${crit?.label ?? ''}: điểm của ${systems.length} giọng`}
          className={`${classes.list} ${classes.bars}`}
        >
          {ordered.map((r, index) => {
            const v = voiceInfo(r.system);
            const s = scoreOf(r, criterion);
            const word = s ? scaleWord(s.mean) : null;
            const low = s ? Math.max(1, s.mean - s.ci95) : 0;
            const high = s ? Math.min(5, s.mean + s.ci95) : 0;
            return (
              <li
                key={`${criterion}-${sort}-${r.system}`}
                className={`${classes.barRow} ${classes.fade}`}
                style={{ animationDelay: `calc(var(--vd-motion-k) * ${index * 50}ms)` }}
              >
                <span className={classes.barName}>
                  <span className={classes.barTitle}>{v.name}</span>
                  <span className={classes.badges}>
                    {v.badges.map((b) => (
                      <Badge key={b} tone={BADGE_LABEL[b].tone}>
                        {BADGE_LABEL[b].label}
                      </Badge>
                    ))}
                    {s && best === r.system ? (
                      <Badge tone="success" className={classes.pop}>
                        <IconCheck size={13} />
                        Cao nhất
                      </Badge>
                    ) : null}
                  </span>
                </span>
                {s && word ? (
                  <span className={classes.barValue}>
                    <span
                      role="img"
                      aria-label={`${v.name}: ${score2(s.mean)} trên 5 điểm, ${word}; khoảng tin cậy 95% từ ${score2(low)} đến ${score2(high)}`}
                      className={classes.scale}
                      data-tip={`${score2(s.mean)} điểm · khoảng tin cậy ${score2(low)} đến ${score2(high)}`}
                    >
                      <span
                        className={classes.scaleFill}
                        data-ref={v.ref ? '' : undefined}
                        style={{ width: `${(s.mean / 5) * 100}%` }}
                      />
                      {[1, 2, 3, 4].map((t) => (
                        <span
                          key={t}
                          aria-hidden="true"
                          className={classes.tick}
                          style={{ left: `${(t / 5) * 100}%` }}
                        />
                      ))}
                      <span
                        aria-hidden="true"
                        className={classes.ci}
                        style={{ left: `${(low / 5) * 100}%`, width: `${((high - low) / 5) * 100}%` }}
                      />
                    </span>
                    <span aria-hidden="true" className={classes.score}>
                      {score2(s.mean)}
                    </span>
                    <Badge tone={SCALE_TONE[word]} className={classes.word}>
                      {word}
                    </Badge>
                    <span aria-hidden="true" className={classes.ciText}>
                      ± {score2(s.ci95)}
                    </span>
                  </span>
                ) : (
                  <span className={classes.nullValue}>
                    <span className={classes.nullLabel}>{nullInfo(criterion).label}</span>
                    <span className={classes.muted}>{nullInfo(criterion).why}</span>
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <p className={classes.legend}>
        Thanh đầy là 5 điểm, mỗi khúc là 1 điểm: 1 Rất kém · 2 Kém · 3 Tạm được · 4 Tốt · 5 Rất tốt. Vạch đen là khoảng
        tin cậy 95%: hai vạch chồng nhau thì chưa đủ chắc để xếp hơn kém.
        {hasRef ? ' Thanh xám là giọng người thật, dùng làm mốc so sánh.' : ''}
      </p>
      <details className={classes.how}>
        <summary>Xem cả 3 câu hỏi dạng bảng</summary>
        <div className={classes.tableWrap}>
          <table className={classes.table} aria-label={`Điểm của ${systems.length} giọng theo 3 câu hỏi, ${set.name}`}>
            <thead>
              <tr>
                <th scope="col">Giọng</th>
                {CRITERIA.map((c) => (
                  <th key={c.key} scope="col">
                    {c.label}
                  </th>
                ))}
                <th scope="col">Lượt chấm</th>
              </tr>
            </thead>
            <tbody>
              {systems.map((r) => (
                <tr key={r.system}>
                  <th scope="row">{voiceInfo(r.system).name}</th>
                  {CRITERIA.map((c) => {
                    const s = scoreOf(r, c.key);
                    return (
                      <td
                        key={c.key}
                        className={!s ? classes.cellNull : bests[c.key] === r.system ? classes.cellBest : undefined}
                      >
                        {s ? `${score2(s.mean)} · ${scaleWord(s.mean)}` : nullInfo(c.key).label}
                      </td>
                    );
                  })}
                  <td>{formatNumber(r.n)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className={`${classes.muted} ${classes.tableNote}`}>
          Số in đậm là điểm cao nhất của mỗi câu hỏi, không tính giọng người thật.
        </p>
      </details>
      <TechDetails
        lines={[
          ...systems.map((r) =>
            [
              r.system,
              ...CRITERIA.flatMap((c) => {
                const s = scoreOf(r, c.key);
                return s ? [`${c.tech} ${s.mean.toFixed(2)} ± ${s.ci95.toFixed(2)}`] : [];
              }),
              `${r.n} phiếu`,
            ].join(' · '),
          ),
          'CI95 = 1.96 × sd / √n (n = số phiếu của hệ thống); hai khoảng chồng nhau thì chưa kết luận hơn kém',
          `GET /api/v1/eval/mos/results?set_id=${set.id}&format=json|csv · raters ${results.raters} · ratings ${results.ratings} · enough_raters ${results.enough_raters}`,
          `CSV mos_${set.id}.csv (ghép với python -m dubcore.bench report theo khoá <adapter>_m<mức>)`,
        ]}
      />
    </section>
  );
}

export function ResultsLoading() {
  return (
    <div role="status" className={`${classes.card} ${classes.loading}`}>
      <span className={classes.loadingLabel}>
        <Loader size={22} />
        Đang tính kết quả khảo sát…
      </span>
      <span aria-hidden="true" className="vd-skeleton" style={{ height: 26, width: 320, maxWidth: '100%' }} />
      {[0, 1, 2, 3].map((i) => (
        <span key={i} aria-hidden="true" className="vd-skeleton" style={{ height: 40 }} />
      ))}
    </div>
  );
}
