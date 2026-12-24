import { Button, Loader } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useParams } from 'react-router-dom';

import { ApiError, hasErrorCode } from '@/api/client';
import { createMosSession, getMosSession, getMosSetStatus, type MosSession } from '@/api/mos';
import { qk } from '@/api/queryKeys';
import { IconAlertCircle, IconRefresh } from '@/shared/components/icons';
import { Logo } from '@/shared/components/Logo';
import { Notice } from '@/shared/components/Notice';
import { friendlyError, type FriendlyError } from '@/shared/errors';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import classes from './MosPage.module.css';
import { DoneStep } from './mos/DoneStep';
import { HeadphoneStep } from './mos/HeadphoneStep';
import { IconMonitor } from './mos/mosIcons';
import { firstUnratedIndex, questionsFor, ratedCount, readStoredSession, writeStoredSession } from './mos/mosLogic';
import { RateStep } from './mos/RateStep';
import { WelcomeStep, type ResumeInfo } from './mos/WelcomeStep';

type Step = 'welcome' | 'check' | 'rate' | 'done';

const STEP_LIST: readonly { key: Step; label: string }[] = [
  { key: 'welcome', label: 'Bắt đầu' },
  { key: 'check', label: 'Kiểm tra tai nghe' },
  { key: 'rate', label: 'Nghe và trả lời' },
  { key: 'done', label: 'Hoàn tất' },
];

const STEP_SR = { done: ' (đã xong)', current: ' (bước hiện tại)', todo: ' (chưa tới)' } as const;

/** Số câu mặc định của một phiên (bộ chính v1) khi chưa có phiên. */
const DEFAULT_TOTAL = 30;

function startErrorText(error: unknown): FriendlyError {
  if (hasErrorCode(error, 'MOS_SET_CLOSED')) {
    return { title: 'Khảo sát đã đóng', text: 'Khảo sát này không nhận thêm người nghe mới. Cảm ơn bạn đã quan tâm.' };
  }
  if (hasErrorCode(error, 'VALIDATION_ERROR')) {
    return {
      title: 'Không tìm thấy khảo sát này',
      text: 'Bạn kiểm tra lại link mà người chia sẻ đã gửi cho bạn nhé.',
    };
  }
  return friendlyError(error);
}

/** Link sai: bộ không tồn tại (400 VALIDATION_ERROR, ADR 0645), không thử lại. */
function isBadLink(error: unknown): boolean {
  return hasErrorCode(error, 'VALIDATION_ERROR');
}

function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

/**
 * /eval/:setId — Khảo sát giọng lồng tiếng (F37): trang công khai, ưu tiên điện thoại, không thuộc khung nào;
 * 4 bước Bắt đầu, Kiểm tra tai nghe, Nghe và trả lời 30 câu, Hoàn tất; làm dở thì làm tiếp được
 * (artboard MosGold.dc.html, luôn nền tối điện ảnh).
 */
export function MosPage() {
  usePageTitle('Khảo sát giọng lồng tiếng');
  const { setId = '' } = useParams();
  return <MosSurvey key={setId} setId={setId} />;
}

function MosSurvey({ setId }: { setId: string }) {
  const [stored, setStored] = useState(() => readStoredSession(setId));
  const [session, setSession] = useState<MosSession | null>(null);
  const [rated, setRated] = useState<ReadonlySet<string>>(new Set());
  const [step, setStep] = useState<Step>('welcome');
  const [startIndex, setStartIndex] = useState(0);
  const [restartFrom, setRestartFrom] = useState<number | null>(null);
  const [lostDismissed, setLostDismissed] = useState(false);
  const [lostForced, setLostForced] = useState(false);
  const [creating, setCreating] = useState(false);
  const [startError, setStartError] = useState<FriendlyError | null>(null);

  const remoteQ = useQuery({
    queryKey: qk.eval.session(stored?.sessionId ?? ''),
    queryFn: ({ signal }) => getMosSession(stored?.sessionId ?? '', signal),
    enabled: stored !== null && session === null,
    retry: (count, error) => !isNotFound(error) && count < 2,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  // Chưa có phiên trên máy này: kiểm tra link ngay khi mở để báo link sai hay bộ đã đóng trước khi bấm Bắt đầu
  // (docs/adr/1041). Lỗi mạng thì vẫn hiện màn chào, lỗi thật sẽ báo khi bấm Bắt đầu.
  const fresh = stored === null && session === null;
  const setQ = useQuery({
    queryKey: qk.eval.setStatus(setId),
    queryFn: ({ signal }) => getMosSetStatus(setId, signal),
    enabled: fresh,
    retry: (count, error) => !isBadLink(error) && count < 2,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  const checkingLink = fresh && setQ.isPending;
  let linkProblem: 'bad' | 'closed' | null = null;
  if (fresh && isBadLink(setQ.error)) linkProblem = 'bad';
  else if (fresh && setQ.data?.status === 'closed') linkProblem = 'closed';

  const remote = stored !== null ? remoteQ.data : undefined;
  const remoteRated = remote ? new Set(remote.rated_item_ids) : null;
  const remoteDone = remote && remoteRated ? ratedCount(remote.items, remoteRated) >= remote.items.length : false;

  const lost = !lostDismissed && (lostForced || (stored !== null && session === null && isNotFound(remoteQ.error)));
  const loadingStored = stored !== null && session === null && remoteQ.isPending;
  const loadFailed = stored !== null && session === null && remoteQ.isError && !isNotFound(remoteQ.error);

  // Phiên trên máy này đã làm xong: mở thẳng màn Hoàn tất.
  const shownStep: Step = step === 'welcome' && session === null && remoteDone && restartFrom === null ? 'done' : step;
  const active: MosSession | null = session ?? (shownStep === 'done' && remote ? remote : null);
  const activeRated: ReadonlySet<string> = session ? rated : (remoteRated ?? rated);
  const questions = questionsFor(active?.criteria ?? remote?.criteria);
  const total = active?.total ?? remote?.total ?? DEFAULT_TOTAL;

  const start = async (raterName: string) => {
    setCreating(true);
    setStartError(null);
    try {
      const created = await createMosSession(setId, raterName === '' ? null : raterName);
      const next = { sessionId: created.session_id };
      writeStoredSession(setId, next);
      setStored(next);
      setSession({ ...created, rater_name: raterName === '' ? null : raterName });
      setRated(new Set(created.rated_item_ids));
      setLostDismissed(false);
      setLostForced(false);
      setStep('check');
    } catch (error) {
      setStartError(startErrorText(error));
    } finally {
      setCreating(false);
    }
  };

  const continueResume = () => {
    if (!remote || !remoteRated) return;
    setSession(remote);
    setRated(remoteRated);
    setStartIndex(firstUnratedIndex(remote.items, remoteRated));
    setStep('rate');
  };

  const sessionLost = () => {
    writeStoredSession(setId, null);
    setStored(null);
    setSession(null);
    setRated(new Set());
    setRestartFrom(null);
    setLostForced(true);
    setLostDismissed(false);
    setStep('welcome');
  };

  let resume: ResumeInfo | null = null;
  if (shownStep === 'welcome' && session === null && remote && remoteRated && restartFrom === null && !remoteDone) {
    const count = ratedCount(remote.items, remoteRated);
    resume = {
      raterName: remote.rater_name,
      rated: count,
      total: remote.total,
      savedFlags: remote.items.map((it) => remoteRated.has(it.item_id)),
    };
  }

  const at = STEP_LIST.findIndex((s) => s.key === shownStep);
  let savedTail = 'Nếu bỏ dở, bạn mở lại link này trên cùng máy để làm tiếp từ câu chưa trả lời.';
  if (shownStep === 'welcome' && !resume) {
    savedTail = 'Sau khi bắt đầu, nếu bỏ dở, bạn chỉ cần mở lại link này trên cùng máy để làm tiếp.';
  }
  if (shownStep === 'done') savedTail = 'Bạn đã làm xong, không cần làm gì thêm.';

  let body;
  if (checkingLink) {
    body = (
      <div role="status" className={`${classes.card} ${classes.loading}`}>
        <span className={classes.loadingLabel}>
          <Loader size={22} />
          Đang mở khảo sát…
        </span>
        <span aria-hidden="true" className={classes.skel} style={{ height: 44, width: 360, maxWidth: '100%' }} />
        <span aria-hidden="true" className={classes.skel} style={{ height: 120 }} />
      </div>
    );
  } else if (linkProblem) {
    body = (
      <section role="alert" aria-labelledby="link-problem-title" className={`${classes.card} ${classes.linkProblem}`}>
        <span aria-hidden="true" className={classes.linkProblemIcon}>
          <IconAlertCircle size={26} />
        </span>
        {linkProblem === 'bad' ? (
          <>
            <h1 id="link-problem-title" className={classes.title}>
              Link khảo sát không đúng
            </h1>
            <p className={classes.lead}>
              Không tìm thấy khảo sát nào theo link này. Có thể link bị thiếu hoặc thừa ký tự khi sao chép, ví dụ
              dính thêm dấu chấm ở cuối. Bạn mở lại đúng link người chia sẻ đã gửi, hoặc nhờ họ gửi lại nhé.
            </p>
            <p className={classes.linkProblemCode}>
              Mã trong link bạn đang mở: <code>{setId || '(trống)'}</code>
            </p>
          </>
        ) : (
          <>
            <h1 id="link-problem-title" className={classes.title}>
              Khảo sát đã đóng
            </h1>
            <p className={classes.lead}>Khảo sát này không nhận thêm người nghe mới. Cảm ơn bạn đã quan tâm.</p>
          </>
        )}
      </section>
    );
  } else if (loadingStored) {
    body = (
      <div role="status" className={`${classes.card} ${classes.loading}`}>
        <span className={classes.loadingLabel}>
          <Loader size={22} />
          Đang mở phần bạn làm dở…
        </span>
        <span aria-hidden="true" className={classes.skel} style={{ height: 44, width: 360, maxWidth: '100%' }} />
        <span aria-hidden="true" className={classes.skel} style={{ height: 120 }} />
        <span aria-hidden="true" className={classes.skel} style={{ height: 60 }} />
      </div>
    );
  } else if (shownStep === 'welcome') {
    body = (
      <>
        {loadFailed ? (
          <Notice
            tone="danger"
            role="alert"
            title="Chưa mở được phần bạn làm dở"
            className={classes.mt12}
            actions={
              <Button variant="default" leftSection={<IconRefresh size={16} />} onClick={() => void remoteQ.refetch()}>
                Thử lại
              </Button>
            }
          >
            {friendlyError(remoteQ.error).text}
          </Notice>
        ) : null}
        <WelcomeStep
          total={total}
          questions={questions}
          resume={resume}
          onContinue={continueResume}
          onRestart={() => setRestartFrom(resume?.rated ?? 0)}
          leftOldCount={restartFrom}
          lost={lost}
          onDismissLost={() => setLostDismissed(true)}
          creating={creating}
          startError={startError}
          onStart={(name) => void start(name)}
        />
      </>
    );
  } else if (shownStep === 'check') {
    body = (
      <HeadphoneStep
        total={total}
        onContinue={() => {
          setStartIndex(session ? firstUnratedIndex(session.items, rated) : 0);
          setStep('rate');
        }}
      />
    );
  } else if (shownStep === 'rate' && session) {
    body = (
      <RateStep
        sessionId={session.session_id}
        raterName={session.rater_name}
        items={session.items}
        questions={questions}
        rated={rated}
        startIndex={startIndex}
        onSaved={(itemId) => setRated((old) => new Set(old).add(itemId))}
        onFinished={() => setStep('done')}
        onSessionLost={sessionLost}
      />
    );
  } else if (shownStep === 'done' && active) {
    body = (
      <DoneStep
        responseCode={active.response_code}
        raterName={active.rater_name}
        saved={ratedCount(active.items, activeRated)}
        total={active.total}
        flags={active.items.map((it) => activeRated.has(it.item_id))}
      />
    );
  }

  return (
    <div className={`${classes.page} vd-on-dark`}>
      <div aria-hidden="true" className={classes.bg} />
      <main className={classes.main} data-step={shownStep}>
        <div className={classes.top}>
          <Logo to={paths.login} onDark />
          <ol aria-label="Các bước khảo sát" className={classes.steps}>
            {STEP_LIST.map((s, i) => {
              const mark = i < at ? 'done' : i === at ? 'current' : 'todo';
              return (
                <li
                  key={s.key}
                  className={classes.stepItem}
                  data-mark={mark}
                  aria-current={mark === 'current' ? 'step' : undefined}
                >
                  <span aria-hidden="true" className={classes.stepBar} />
                  <span className={classes.stepLabel}>
                    {s.label}
                    <span className="vd-sr-only">{STEP_SR[mark]}</span>
                  </span>
                </li>
              );
            })}
          </ol>
        </div>

        {body}

        {linkProblem ? null : (
          <p className={classes.reassure}>
            <IconMonitor size={16} />
            <span>Tiến độ của bạn được lưu trên máy này. {savedTail}</span>
          </p>
        )}
      </main>
    </div>
  );
}
