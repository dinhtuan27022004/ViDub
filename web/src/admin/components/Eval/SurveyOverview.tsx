import { Button } from '@mantine/core';

import type { MosSet } from '@/api/adminEval';
import { IconArrowRight, IconCheck, IconHeadphones, IconInfo, IconLock } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatDate, formatNumber } from '@/shared/format';

import { TechDetails } from '../TechDetails';

import { Badge } from './Badge';
import classes from './Eval.module.css';
import { clipsPerVoice, surveyDescription, surveyNote } from './evalModel';

/** Nhãn "Tối thiểu N" gần mép thanh thì neo theo mép, không tràn ra ngoài thẻ. */
function minEdge(fraction: number): 'start' | 'end' | undefined {
  if (fraction < 0.12) return 'start';
  if (fraction > 0.88) return 'end';
  return undefined;
}

export function SurveyStatus({ set }: { set: MosSet }) {
  return (
    <Badge tone={set.status === 'open' ? 'success' : 'neutral'} dot>
      {set.status === 'open' ? 'Đang mở' : 'Đã đóng'}
    </Badge>
  );
}

export interface SurveyOverviewProps {
  sets: readonly MosSet[];
  selected: MosSet;
  onSelect: (id: string) => void;
  onShare: () => void;
}

/** Tab Tổng quan: thẻ các khảo sát, thông tin khảo sát đang chọn, tiến độ người nghe và ba ô số liệu. */
export function SurveyOverview({ sets, selected, onSelect, onShare }: SurveyOverviewProps) {
  const set = selected;
  const open = set.status === 'open';
  const perVoice = clipsPerVoice(set);
  const versions = set.systems.length;
  const tiles = [
    {
      label: 'Lượt chấm',
      value: formatNumber(set.ratings),
      note: `${set.raters} người × ${set.items_per_session} đoạn nghe`,
    },
    {
      label: 'Lượt chấm cho mỗi giọng',
      value: formatNumber(versions ? Math.round(set.ratings / versions) : 0),
      note: perVoice ? `${set.raters} người × ${perVoice} đoạn của giọng đó` : `Chia đều cho ${versions} giọng`,
    },
    {
      label: 'Đoạn nghe trong khảo sát',
      value: formatNumber(set.items),
      note: `${set.sentences} câu thoại × ${versions} giọng`,
    },
  ];
  const goal = set.target_raters ?? set.min_raters;
  const need = set.min_raters === null ? 0 : Math.max(0, set.min_raters - set.raters);

  return (
    <div className={classes.erow}>
      <section aria-labelledby="surveys-title" className={`${classes.card} ${classes.fade}`}>
        <h2 id="surveys-title" className={classes.h2}>
          Các khảo sát
        </h2>
        <div role="group" aria-labelledby="surveys-title" className={classes.surveys}>
          {sets.map((s) => {
            const on = s.id === set.id;
            return (
              <button
                key={s.id}
                type="button"
                className={classes.survey}
                aria-pressed={on}
                onClick={() => onSelect(s.id)}
              >
                <span className={classes.titleRow}>
                  <span className={classes.surveyName}>{s.name}</span>
                  <SurveyStatus set={s} />
                </span>
                <span className={`${classes.muted} vd-num`}>
                  {s.sentences} câu thoại · {s.systems.length} giọng · Tạo ngày {formatDate(s.created_at)}
                </span>
                <span className={`${classes.surveyRaters} vd-num`}>{s.raters} người đã tham gia</span>
                <span className={`${classes.muted} ${classes.surveyNote}`}>{surveyNote(s)}</span>
                {on ? (
                  <span aria-hidden="true" className={`${classes.surveyCheck} ${classes.pop}`}>
                    <IconCheck size={16} />
                  </span>
                ) : null}
              </button>
            );
          })}
          <div className={classes.newSurvey}>
            <span className={classes.newSurveyTitle}>
              <IconInfo size={18} />
              Muốn có khảo sát mới?
            </span>
            <span className={classes.muted}>
              Bạn báo nhóm phát triển những giọng cần so sánh. Nhóm chuẩn bị khảo sát từ các đoạn lồng tiếng mẫu, khảo
              sát mới sẽ tự hiện ở đây.
            </span>
            <TechDetails
              lines={[
                'python -m app.eval.build_mos_set',
                'Audio chép sang /data/eval/mos/{set_id}/ · không có API tạo bộ',
              ]}
            />
          </div>
        </div>
      </section>

      <section
        aria-labelledby="survey-title"
        className={`${classes.card} ${classes.fade}`}
        style={{ animationDelay: 'calc(var(--vd-motion-k) * 90ms)' }}
      >
        <div className={classes.cardHead}>
          <div className={classes.cardHeadMain}>
            <div className={classes.titleRow}>
              <h2 id="survey-title" className={classes.h2Big}>
                {set.name}
              </h2>
              <SurveyStatus set={set} />
            </div>
            <p className={classes.sub}>{surveyDescription(set)}</p>
          </div>
          {open ? (
            <div className={classes.surveyActions}>
              <Button leftSection={<IconArrowRight size={18} />} aria-controls="panel-share" onClick={onShare}>
                Chia sẻ link khảo sát
              </Button>
              <Button
                component="a"
                href={set.link}
                target="_blank"
                rel="noopener"
                variant="default"
                className={classes.btnStrong}
                leftSection={<IconHeadphones size={18} />}
              >
                Mở trang khảo sát
              </Button>
            </div>
          ) : (
            <div className={classes.surveyActions} data-closed="">
              <Button disabled aria-describedby="closed-reason">
                Chia sẻ link khảo sát
              </Button>
              <Button variant="default" disabled aria-describedby="closed-reason">
                Mở trang khảo sát
              </Button>
              <span id="closed-reason" className={classes.muted}>
                Khảo sát đã đóng nên không nhận người nghe mới.
              </span>
            </div>
          )}
        </div>
        {open ? (
          <div className={classes.progress}>
            <div className={classes.progressHead}>
              <strong id="people-label" className="vd-num">
                {set.raters} người đã tham gia
              </strong>
              {goal ? <span className={`${classes.muted} vd-num`}>Mục tiêu {goal} người</span> : null}
            </div>
            {goal ? (
              <>
                <div
                  role="progressbar"
                  aria-labelledby="people-label"
                  aria-valuemin={0}
                  aria-valuemax={goal}
                  aria-valuenow={Math.min(set.raters, goal)}
                  aria-valuetext={`${set.raters} người đã tham gia${set.min_raters ? `, tối thiểu ${set.min_raters} người` : ''}, mục tiêu ${goal} người`}
                  className={classes.track}
                >
                  <div
                    className={classes.trackFill}
                    style={{ width: `${(Math.min(set.raters, goal) / goal) * 100}%` }}
                  />
                  {set.min_raters && set.min_raters < goal ? (
                    <span
                      aria-hidden="true"
                      className={classes.minMark}
                      style={{ left: `${(set.min_raters / goal) * 100}%` }}
                    />
                  ) : null}
                </div>
                {set.min_raters && set.min_raters < goal ? (
                  <div aria-hidden="true" className={classes.minLabel}>
                    <span
                      className="vd-num"
                      data-edge={minEdge(set.min_raters / goal)}
                      style={{ left: `${(set.min_raters / goal) * 100}%` }}
                    >
                      Tối thiểu {set.min_raters}
                    </span>
                  </div>
                ) : null}
              </>
            ) : null}
            <p className={`${classes.sub} ${classes.progressNote}`}>
              {set.min_raters === null
                ? 'Khảo sát không đặt số người tối thiểu.'
                : need > 0
                  ? `Cần thêm ${need} người nữa để đạt mức tối thiểu. Trước đó, kết quả chỉ nên xem để tham khảo.`
                  : 'Đã đủ số người tối thiểu, kết quả có thể đưa vào báo cáo.'}
            </p>
          </div>
        ) : (
          <Notice
            tone="neutral"
            icon={<IconLock size={20} />}
            className={classes.closedNote}
            title={`Khảo sát đã đóng với ${set.raters} người tham gia`}
          >
            {set.main
              ? `Đóng ngày ${set.closed_at ? formatDate(set.closed_at) : '—'}. Kết quả vẫn xem và tải được.`
              : 'Ít người nên kết quả chỉ để tham khảo. Khảo sát này dùng để thử trang khảo sát trước khi làm bộ chính.'}
          </Notice>
        )}
        <div className={classes.tiles}>
          {tiles.map((t, i) => (
            <div
              key={t.label}
              className={`${classes.tile} ${classes.fade}`}
              style={{ animationDelay: `calc(var(--vd-motion-k) * ${160 + i * 70}ms)` }}
            >
              <div className={classes.tileLabel}>{t.label}</div>
              <div className={classes.tileValue}>{t.value}</div>
              <div className={classes.tileNote}>{t.note}</div>
            </div>
          ))}
        </div>
        <TechDetails
          lines={[
            `${set.id} · ${set.link}`,
            `${set.sentences} câu × ${versions} hệ thống = ${set.items} bài · mỗi phiên ${set.items_per_session} bài`,
            'GET /api/v1/eval/mos/sets',
            `Audio: /data/eval/mos/${set.id}/ · chuẩn hoá −16 LUFS`,
          ]}
        />
      </section>
    </div>
  );
}
