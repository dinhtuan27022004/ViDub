import { Button, Textarea } from '@mantine/core';
import { useState } from 'react';

import { hasErrorCode } from '@/api/client';
import { MOS_COMMENT_MAX, submitMosRatings, type MosItem } from '@/api/mos';
import {
  IconAlertCircle,
  IconCheck,
  IconCheckCircle,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconInfo,
  IconRefresh,
  IconWarning,
} from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';

import classes from '../MosPage.module.css';

import { ItemMedia } from './ItemMedia';
import {
  charLength,
  firstUnratedIndex,
  hasAnyScore,
  joinVi,
  minutesLeft,
  missingQuestions,
  questionsForItem,
  SCALE,
  toRating,
  type Answer,
  type QuestionDef,
} from './mosLogic';
import { ProgressTicks } from './ProgressTicks';

function withoutKey<T>(record: Readonly<Record<string, T>>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([k]) => k !== key));
}

export interface RateStepProps {
  sessionId: string;
  raterName: string | null;
  items: readonly MosItem[];
  questions: readonly QuestionDef[];
  /** Bài đã lưu trên máy chủ (rated_item_ids và các bài vừa nộp). */
  rated: ReadonlySet<string>;
  /** Bài mở đầu tiên (bài đầu chưa chấm). */
  startIndex: number;
  onSaved: (itemId: string) => void;
  /** Đã lưu bài cuối. */
  onFinished: () => void;
  /** Phiên không còn trên hệ thống (404 khi nộp). */
  onSessionLost: () => void;
}

/** Bước 3 "Nghe và trả lời": một câu thoại mỗi lần, một câu hỏi mỗi trang, nộp ngay khi bấm Câu tiếp. */
export function RateStep({
  sessionId,
  raterName,
  items,
  questions,
  rated,
  startIndex,
  onSaved,
  onFinished,
  onSessionLost,
}: RateStepProps) {
  const total = items.length;
  const [idx, setIdx] = useState(() => Math.min(Math.max(0, startIndex), Math.max(0, total - 1)));
  const [qi, setQi] = useState(0);
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const [saving, setSaving] = useState(false);
  const [saveErr, setSaveErr] = useState(false);
  const [lastSaved, setLastSaved] = useState<number | null>(null);
  const [commentOpen, setCommentOpen] = useState(false);

  const item = items[idx];
  if (!item) return null;
  const no = idx + 1;
  const itemQuestions = questionsForItem(questions, item);
  const need = itemQuestions.length;
  const answer = answers[item.item_id] ?? {};
  const missing = missingQuestions(itemQuestions, answer);
  const comment = answer.comment ?? '';
  const commentCount = charLength(comment);
  const commentTooLong = commentCount > MOS_COMMENT_MAX;
  const isLast = idx === total - 1;
  const savedHere = rated.has(item.item_id);
  const savedCount = items.filter((it) => rated.has(it.item_id)).length;
  const remaining = total - savedCount;
  const q = Math.min(qi, need - 1);
  const onLastQ = q === need - 1;
  const curQ = itemQuestions[q];
  const curAnswered = curQ ? Boolean(answer[curQ.key]) : false;
  const hasLocal = hasAnyScore(answer);

  const goItem = (next: number) => {
    setIdx(next);
    setQi(0);
    setSaveErr(false);
    setCommentOpen(false);
  };

  const pick = (key: QuestionDef['key'], value: number) => {
    if (saving) return;
    setAnswers((old) => ({ ...old, [item.item_id]: { ...old[item.item_id], [key]: value } }));
  };

  const submit = async () => {
    if (saving || missing.length > 0 || commentTooLong) return;
    setSaving(true);
    try {
      await submitMosRatings(sessionId, [toRating(item, answer)]);
      onSaved(item.item_id);
      setLastSaved(no);
      setAnswers((old) => withoutKey(old, item.item_id));
      setSaving(false);
      const nowRated = new Set(rated).add(item.item_id);
      const nextUnrated = firstUnratedIndex(items, nowRated);
      if (nextUnrated >= total) {
        onFinished();
        return;
      }
      // Câu cuối mà còn câu chưa trả lời (đã quay lại hoặc bỏ qua): mở câu chưa trả lời đầu tiên.
      goItem(isLast ? nextUnrated : idx + 1);
    } catch (error) {
      setSaving(false);
      if (hasErrorCode(error, 'MOS_SESSION_NOT_FOUND')) {
        onSessionLost();
        return;
      }
      setSaveErr(true);
    }
  };

  const back = () => {
    if (saving) return;
    if (q > 0) {
      setQi(q - 1);
      return;
    }
    if (idx > 0) goItem(idx - 1);
  };

  const keepSaved = () => {
    if (saving || !savedHere || isLast) return;
    setAnswers((old) => withoutKey(old, item.item_id));
    goItem(idx + 1);
  };

  // Chữ dưới nút chính.
  let nextReason = isLast ? 'Bấm để lưu câu cuối và hoàn tất.' : 'Câu trả lời được lưu ngay khi bạn bấm Câu tiếp.';
  let nextLabel = isLast ? 'Lưu và hoàn tất' : 'Câu tiếp';
  let primaryOk = !saving && missing.length === 0 && !commentTooLong;
  if (saving) {
    nextReason = `Đang lưu câu trả lời của câu ${no}.`;
    nextLabel = 'Đang lưu…';
  } else if (!onLastQ) {
    primaryOk = curAnswered;
    nextLabel = 'Câu hỏi tiếp';
    if (savedHere && !hasLocal) {
      nextReason = `Câu này đã lưu. Bấm “Giữ câu trả lời cũ” để sang câu ${no + 1}, hoặc trả lời lại từng câu hỏi.`;
    } else {
      nextReason = curAnswered
        ? `Còn ${need - q - 1} câu hỏi nữa cho câu thoại này.`
        : 'Bạn chọn một mức từ 1 đến 5 để sang câu hỏi tiếp nhé.';
    }
  } else if (missing.length === need && savedHere && !isLast) {
    nextReason = `Câu này đã lưu. Bấm “Giữ câu trả lời cũ” để sang câu ${no + 1}, hoặc trả lời lại đủ ${need} câu hỏi.`;
  } else if (missing.length > 0) {
    nextReason = `Bạn trả lời đủ ${need} câu hỏi để ${savedHere ? 'thay câu trả lời cũ' : isLast ? 'hoàn tất' : 'sang câu tiếp'} nhé. Còn thiếu câu hỏi ${joinVi(missing.map(String))}.`;
  } else if (commentTooLong) {
    nextReason = 'Nhận xét hơi dài, bạn rút gọn còn tối đa 500 ký tự nhé.';
  } else if (saveErr) {
    nextReason = `Bấm Thử lại ở trên hoặc bấm ${isLast ? 'Lưu và hoàn tất' : 'Câu tiếp'} để gửi lại câu trả lời.`;
  } else if (savedHere) {
    nextReason = `Bấm ${isLast ? 'Lưu và hoàn tất' : 'Câu tiếp'} để thay câu trả lời cũ của câu này.`;
  }

  let saveStatus = savedCount > 0 ? `Đã lưu ${savedCount} câu` : 'Chưa lưu câu nào';
  let statusTone: 'ok' | 'error' | undefined;
  if (saving) saveStatus = `Đang lưu câu ${no}…`;
  else if (saveErr) {
    saveStatus = `Chưa lưu được câu ${no}`;
    statusTone = 'error';
  } else if (lastSaved !== null) {
    saveStatus = `Đã tự lưu câu ${lastSaved}`;
    statusTone = 'ok';
  }

  let prevNote = '';
  if (savedHere && !hasLocal) {
    prevNote =
      'Câu này bạn đã trả lời rồi. Câu trả lời cũ không hiện lại để bạn nghe khách quan; nếu trả lời lại, câu trả lời mới sẽ thay câu trả lời cũ.';
  } else if (savedHere) {
    prevNote = 'Bạn đang trả lời lại một câu đã lưu. Bấm Câu tiếp để thay câu trả lời cũ.';
  }

  const flags = items.map((it) => rated.has(it.item_id));

  return (
    <div className={classes.stack}>
      <section aria-labelledby="rate-title" className={classes.card}>
        <div className={classes.rateHead}>
          <div className={classes.rateTitleRow}>
            <h1 id="rate-title" className={`${classes.title} vd-num`}>
              Câu {no}/{total}
            </h1>
            <div className={classes.muted13}>
              {raterName ? `Khảo sát giọng lồng tiếng · ${raterName}` : 'Khảo sát giọng lồng tiếng'}
            </div>
          </div>
          <div role="status" className={classes.saveStatus} data-tone={statusTone}>
            {saving ? (
              <IconClock size={16} />
            ) : saveErr ? (
              <IconWarning size={16} />
            ) : lastSaved !== null ? (
              <IconCheckCircle size={16} />
            ) : null}
            <span>{saveStatus}</span>
          </div>
        </div>
        <ProgressTicks
          flags={flags}
          current={idx}
          label="Tiến độ khảo sát"
          valueText={`Đã trả lời ${savedCount} trên ${total} câu`}
        />
        <div className={classes.progressFoot}>
          <span>
            Đã trả lời {savedCount}/{total} câu
          </span>
          <span>{remaining > 0 ? `Còn khoảng ${minutesLeft(remaining)} phút` : 'Đã trả lời đủ'}</span>
        </div>
      </section>

      {saveErr ? (
        <Notice
          tone="danger"
          role="alert"
          icon={<IconAlertCircle size={20} />}
          title={`Chưa lưu được câu trả lời của câu ${no}`}
          actions={
            <Button size="lg" leftSection={<IconRefresh size={18} />} disabled={saving} onClick={() => void submit()}>
              {saving ? 'Đang gửi lại…' : 'Thử lại'}
            </Button>
          }
        >
          Mạng đang chập chờn nên hệ thống chưa nhận được. Lựa chọn của bạn vẫn còn nguyên. Bạn bấm Thử lại để gửi lần
          nữa. Câu trả lời chỉ được tính một lần, dù bạn gửi lại bao nhiêu lần.
        </Notice>
      ) : null}

      <div className={classes.rateCols}>
        <section aria-labelledby="listen-title" className={`${classes.card} ${classes.rateCol}`}>
          <h2 id="listen-title" className={classes.h2}>
            Nghe đoạn lồng tiếng
          </h2>
          <p className={classes.muted14}>
            Nghe đoạn này rồi trả lời lần lượt {need} câu hỏi. Nghe bao nhiêu lần cũng được, mỗi lúc chỉ phát một đoạn.
          </p>
          <p className={classes.line15}>
            <span className={classes.muted14}>Lời thoại:</span> <strong>“{item.text_vi}”</strong>
          </p>
          <ItemMedia key={item.item_id} item={item} no={no} questionIndex={q} asksSync={need === 3} paused={saving} />
          {prevNote ? (
            <Notice
              tone="info"
              icon={<IconInfo size={18} />}
              className={classes.mt16}
              actions={
                savedHere && !isLast && !saving ? (
                  <Button variant="outline" size="lg" rightSection={<IconChevronRight size={16} />} onClick={keepSaved}>
                    Giữ câu trả lời cũ, sang câu {no + 1}
                  </Button>
                ) : undefined
              }
            >
              {prevNote}
            </Notice>
          ) : null}
        </section>

        <section aria-labelledby="qs-title" className={`${classes.card} ${classes.rateCol}`}>
          <h2 id="qs-title" className="vd-sr-only">
            Câu hỏi {q + 1}/{need}
          </h2>
          <ol aria-label={`Các câu hỏi của câu ${no}`} className={classes.qTabs}>
            {itemQuestions.map((question, i) => {
              const done = Boolean(answer[question.key]);
              return (
                <li key={question.key}>
                  <button
                    type="button"
                    className={classes.qTab}
                    aria-current={i === q ? 'step' : undefined}
                    onClick={() => {
                      if (!saving) setQi(i);
                    }}
                  >
                    <span aria-hidden="true" className={classes.qDot} data-done={done || undefined}>
                      {done ? <IconCheck size={14} strokeWidth={2.5} /> : question.n}
                    </span>
                    <span>
                      {question.short}
                      <span className="vd-sr-only">
                        {` · câu hỏi ${question.n}`}
                        {done ? ' (đã chọn)' : ' (chưa chọn)'}
                        {i === q ? ' (đang xem)' : ''}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>

          {curQ ? (
            <div className={classes.qBlock}>
              <div className={classes.qHead}>
                <span aria-hidden="true" className={classes.num}>
                  {curQ.n}
                </span>
                <div className={classes.grow}>
                  <h3 id={`q-${curQ.key}-title`} className={classes.qTitle}>
                    {curQ.question}
                  </h3>
                  <p id={`q-${curQ.key}-tip`} className={classes.qTip}>
                    {curQ.tip}
                  </p>
                </div>
              </div>
              <div
                role="group"
                aria-labelledby={`q-${curQ.key}-title`}
                aria-describedby={`q-${curQ.key}-tip`}
                className={classes.scale}
              >
                {SCALE.map((word, i) => {
                  const v = i + 1;
                  return (
                    <button
                      key={word}
                      type="button"
                      className={classes.scaleBtn}
                      aria-pressed={answer[curQ.key] === v}
                      disabled={saving}
                      onClick={() => pick(curQ.key, v)}
                    >
                      <span className={classes.scaleNum}>{v}</span>
                      <span className={classes.scaleWord}>{word}</span>
                    </button>
                  );
                })}
              </div>
              <div className={classes.scaleEnds}>
                <span>1: {curQ.lo}</span>
                <span>5: {curQ.hi}</span>
              </div>
              <div className={classes.qStatus} data-chosen={answer[curQ.key] ? true : undefined}>
                {answer[curQ.key]
                  ? `Bạn chọn: ${answer[curQ.key] ?? ''} · ${SCALE[(answer[curQ.key] ?? 1) - 1] ?? ''}`
                  : 'Chưa chọn'}
              </div>
            </div>
          ) : null}

          <div className={classes.comment}>
            <button
              type="button"
              className={classes.commentToggle}
              aria-expanded={commentOpen}
              aria-controls="comment-panel"
              onClick={() => setCommentOpen((o) => !o)}
            >
              <IconChevronRight size={18} />
              <span>Thêm nhận xét</span>
              <span className={classes.commentHint}>
                {comment !== '' ? `đã viết ${commentCount} ký tự` : 'không bắt buộc'}
              </span>
            </button>
            {commentOpen ? (
              <div id="comment-panel" className={classes.commentPanel}>
                <Textarea
                  label={`Nhận xét cho câu ${no}`}
                  placeholder="Ví dụ: Cuối câu đọc hơi nhanh"
                  autosize
                  minRows={3}
                  size="md"
                  value={comment}
                  disabled={saving}
                  error={commentTooLong ? true : undefined}
                  aria-describedby="comment-help"
                  onChange={(event) => {
                    const text = event.currentTarget.value;
                    setAnswers((old) => ({ ...old, [item.item_id]: { ...old[item.item_id], comment: text } }));
                  }}
                />
                <div id="comment-help" className={classes.counterRow} data-error={commentTooLong || undefined}>
                  <span>
                    {commentTooLong
                      ? 'Nhận xét hơi dài, bạn rút gọn còn tối đa 500 ký tự nhé.'
                      : 'Gửi kèm câu trả lời, giúp nhóm hiểu vì sao bạn chọn như vậy.'}
                  </span>
                  <span className="vd-num">
                    {commentCount}/{MOS_COMMENT_MAX}
                  </span>
                </div>
              </div>
            ) : null}
          </div>

          <div className={classes.navRow}>
            <Button
              size="lg"
              variant="default"
              className={classes.navBack}
              leftSection={<IconChevronLeft size={18} />}
              disabled={(idx === 0 && q === 0) || saving}
              onClick={back}
            >
              Quay lại
            </Button>
            <Button
              size="lg"
              className={classes.navNext}
              variant={saveErr && onLastQ && primaryOk ? 'outline' : 'filled'}
              disabled={!primaryOk}
              leftSection={saving ? <IconClock size={18} /> : undefined}
              rightSection={saving ? undefined : <IconChevronRight size={18} />}
              aria-describedby="next-reason"
              onClick={() => {
                if (onLastQ) void submit();
                else setQi(q + 1);
              }}
            >
              {nextLabel}
            </Button>
          </div>
          <p
            id="next-reason"
            className={`${classes.note13} ${classes.center} ${commentTooLong && !saving ? classes.errorText : ''}`}
          >
            {nextReason}
          </p>
        </section>
      </div>
    </div>
  );
}
