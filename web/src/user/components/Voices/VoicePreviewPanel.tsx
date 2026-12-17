import { Button, NativeSelect, Progress, Textarea } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import { ApiError } from '@/api/client';
import { jobQuery } from '@/api/queries';
import {
  audioTaskResult,
  startTtsPreview,
  waitForTask,
  type Capabilities,
  type Voice,
} from '@/api/voices';
import { IconAlertCircle, IconChevronRight, IconPlay, IconWarning } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { formatDate, formatDuration, initials } from '@/shared/format';
import { useNow } from '@/shared/hooks/useNow';
import { paths } from '@/shared/routes';

import { useAudioPlayer } from './audioPlayer';
import { ListenedBar, PlayButton } from './Player';
import classes from './Voices.module.css';
import {
  charCount,
  genderLabel,
  PREVIEW_DEFAULT_TEXT,
  PREVIEW_MAX_CHARS,
  previewCheck,
  readerAdapter,
  readerClones,
  readerDef,
  readerNeedsRefText,
  readerOptions,
  sortVoices,
  type ReaderKey,
} from './voiceLogic';

interface PreviewResult {
  taskId: string;
  text: string;
  voiceName: string;
  reader: ReaderKey;
  audioUrl: string;
  duration: number;
}

/** Câu đang chờ đọc. */
interface PendingPreview {
  text: string;
  voiceName: string;
  reader: ReaderKey;
  status: 'queued' | 'running';
  /** Lúc task bắt đầu chạy (ms), để vẽ thanh tiến độ ước lượng. */
  runningSince: number | null;
}

export interface VoicePreviewPanelProps {
  voices: readonly Voice[];
  /** Giọng đang chọn (bấm "Nghe thử với câu của bạn" ở một thẻ giọng). */
  voiceId: string | null;
  onVoiceChange: (voiceId: string) => void;
  capabilities: Capabilities | undefined;
}

/** Số kết quả "Bạn vừa nghe" giữ lại. */
const MAX_RESULTS = 3;

/** Lỗi khiến phần nghe thử tạm gián đoạn (hộp "Chưa nghe thử được lúc này"). */
function isServiceDown(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false;
  return error.code === 'GPU_UNAVAILABLE' || error.status >= 500 || error.isNetworkError;
}

function isAbort(error: unknown): boolean {
  if (error instanceof ApiError) return error.isAborted;
  return error instanceof DOMException && error.name === 'AbortError';
}

/** Tab "Nghe thử": chọn giọng, gõ câu, nghe kết quả; bên phải là kết quả vừa nghe và cách lưu giọng nhân vật. */
export function VoicePreviewPanel({ voices, voiceId, onVoiceChange, capabilities }: VoicePreviewPanelProps) {
  const player = useAudioPlayer();
  const [text, setText] = useState(PREVIEW_DEFAULT_TEXT);
  const [readerKey, setReaderKey] = useState<ReaderKey>('giu_giong');
  const [advOpen, setAdvOpen] = useState(false);
  const [pending, setPending] = useState<PendingPreview | null>(null);
  const [results, setResults] = useState<PreviewResult[]>([]);
  const [down, setDown] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Rời trang thì thôi hỏi trạng thái task.
  useEffect(() => () => abortRef.current?.abort(), []);

  const ordered = [
    ...sortVoices(voices.filter((v) => v.is_builtin), 'name'),
    ...sortVoices(voices.filter((v) => !v.is_builtin), 'new'),
  ];
  const voice = ordered.find((v) => v.id === voiceId) ?? ordered[0] ?? null;
  const reader = readerDef(readerKey);
  const maxChars = capabilities?.limits.preview_max_chars ?? PREVIEW_MAX_CHARS;
  const clones = readerClones(reader, capabilities);
  const now = useNow(250, pending?.status === 'running');

  const busy = pending !== null;
  const check = previewCheck({
    hasVoice: voice !== null,
    text,
    maxChars,
    needsRefText: readerNeedsRefText(reader, capabilities),
    voiceHasRefText: voice?.ref_text !== null && voice?.ref_text !== undefined,
    busy,
  });

  const run = async () => {
    if (!check.can || !voice) return;
    const sentence = text.trim();
    const adapter = readerAdapter(reader, capabilities);
    const controller = new AbortController();
    abortRef.current?.abort();
    abortRef.current = controller;
    setError(null);
    setDown(false);
    setPending({ text: sentence, voiceName: voice.name, reader: readerKey, status: 'queued', runningSince: null });
    try {
      const accepted = await startTtsPreview({
        text: sentence,
        voice_id: voice.id,
        adapter: reader.adapter === null ? null : (adapter?.name ?? reader.adapter),
      });
      const task = await waitForTask(accepted.task_id, {
        signal: controller.signal,
        onUpdate: (t) => {
          if (t.status === 'running') {
            setPending((old) => (old && old.status !== 'running' ? { ...old, status: 'running', runningSince: Date.now() } : old));
          }
        },
      });
      const result = task.status === 'done' ? audioTaskResult(task) : null;
      if (!result) {
        setDown(true);
        return;
      }
      const entry: PreviewResult = {
        taskId: task.task_id,
        text: sentence,
        voiceName: voice.name,
        reader: readerKey,
        audioUrl: result.audio_url,
        duration: result.duration,
      };
      setResults((old) => [entry, ...old.filter((r) => r.taskId !== entry.taskId)].slice(0, MAX_RESULTS));
      player.play(`result:${entry.taskId}`, entry.audioUrl);
    } catch (err) {
      if (isAbort(err)) return;
      if (isServiceDown(err)) setDown(true);
      else setError(err);
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setPending(null);
      }
    }
  };

  let taskLabel = '';
  let taskPct = 0;
  if (pending) {
    if (pending.status === 'queued') {
      taskLabel = 'Đang chờ tới lượt đọc';
      taskPct = 6;
    } else {
      taskLabel = 'Đang đọc câu của bạn';
      const since = pending.runningSince ?? now;
      taskPct = Math.min(92, 12 + Math.round(((now - since) / 1000) * 12));
    }
  }

  const len = charCount(text.trim());
  const options = readerOptions(capabilities);
  const errorText = error ? friendlyError(error) : null;

  return (
    <div className={classes.testLayout}>
      <section aria-labelledby="nghe-thu-title" className={`${classes.card} ${classes.testMain} vd-fade-up`}>
        <h2 id="nghe-thu-title" className={classes.bigTitle}>
          Nghe thử với câu của bạn
        </h2>

        {down ? (
          <Notice
            tone="danger"
            role="alert"
            icon={<IconWarning size={20} />}
            title="Chưa nghe thử được lúc này"
            className={classes.dlg}
            actions={
              <Button onClick={() => void run()} disabled={!voice || busy}>
                Thử lại
              </Button>
            }
          >
            Phần nghe thử đang tạm gián đoạn. Bạn thử lại sau ít phút nhé, câu và giọng bạn chọn vẫn được giữ nguyên.
          </Notice>
        ) : null}

        <div className={classes.fieldGroup}>
          <span id="pv-giong" className={classes.fieldLabel}>
            Giọng
          </span>
          {ordered.length ? (
            <div role="group" aria-labelledby="pv-giong" className={classes.voiceChoices}>
              {ordered.map((v) => (
                <button
                  key={v.id}
                  type="button"
                  className={classes.choice}
                  aria-pressed={voice?.id === v.id}
                  onClick={() => onVoiceChange(v.id)}
                >
                  <span aria-hidden="true" className={classes.radioDot} />
                  <span className={classes.choiceName}>{v.name}</span>
                  <span className={classes.choiceMeta}>{genderLabel(v.gender)}</span>
                </button>
              ))}
            </div>
          ) : (
            <p className={classes.dashedNote}>Chưa có giọng nào để nghe thử.</p>
          )}
        </div>

        <div className={classes.fieldGroup}>
          <Textarea
            id="cau-thu"
            label="Câu để nghe thử"
            placeholder="Gõ một câu tiếng Việt"
            autosize
            minRows={2}
            value={text}
            onChange={(event) => setText(event.currentTarget.value)}
            error={check.tooLong ? true : undefined}
            aria-describedby="cau-thu-dem"
          />
          <div className={classes.counter} data-error={check.tooLong || undefined}>
            <span id="cau-thu-dem">
              {len} / {maxChars} ký tự
            </span>
            {text !== PREVIEW_DEFAULT_TEXT ? (
              <Button variant="subtle" size="sm" onClick={() => setText(PREVIEW_DEFAULT_TEXT)}>
                Dùng lại câu mẫu
              </Button>
            ) : null}
          </div>
        </div>

        <div className={classes.advanced}>
          <button
            type="button"
            className={classes.advToggle}
            aria-expanded={advOpen}
            aria-controls="pv-nang-cao"
            onClick={() => setAdvOpen((o) => !o)}
          >
            <IconChevronRight size={20} strokeWidth={2.6} className={classes.chev} />
            Tuỳ chọn nâng cao
            <span className={classes.advHint}>
              {readerKey !== 'giu_giong' ? `Đang đọc bằng: ${reader.title}` : 'Không bắt buộc, mặc định đã phù hợp'}
            </span>
          </button>
          {advOpen ? (
            <div id="pv-nang-cao" className={classes.advPanel}>
              <NativeSelect
                label="Đọc bằng"
                value={readerKey}
                onChange={(event) => setReaderKey(event.currentTarget.value as ReaderKey)}
                data={options.map((o) => ({ value: o.key, label: o.label, disabled: o.disabled }))}
                description={reader.help}
                inputWrapperOrder={['label', 'input', 'description', 'error']}
              />
            </div>
          ) : null}
        </div>

        {!clones && voice ? (
          <Notice tone="warning" className={classes.dlg}>
            Giọng đọc chuẩn dùng một giọng chung, nên câu sẽ không đọc bằng giọng “{voice.name}”.
          </Notice>
        ) : null}
        {check.needsFix && voice ? (
          <Notice
            tone="warning"
            className={classes.dlg}
            actions={
              <Button variant="default" size="sm" onClick={() => setReaderKey('giu_giong')}>
                Đọc bằng Giữ giọng nhân vật
              </Button>
            }
          >
            Giọng “{voice.name}” chưa có lời của đoạn mẫu nên chưa đọc được bằng bản nhanh.
          </Notice>
        ) : null}
        {errorText ? (
          <Notice tone="danger" role="alert" icon={<IconAlertCircle size={20} />} title={errorText.title} className={classes.dlg}>
            {errorText.text}
          </Notice>
        ) : null}

        <div className={classes.runRow}>
          <Button
            size="lg"
            fullWidth
            leftSection={<IconPlay size={18} />}
            disabled={!check.can}
            onClick={() => void run()}
            aria-describedby="pv-ly-do"
          >
            Nghe thử
          </Button>
          <span id="pv-ly-do" className={classes.reason} data-error={check.tooLong || undefined}>
            {check.can && down ? 'Phần nghe thử đang tạm gián đoạn, bạn thử lại sau ít phút nhé.' : check.reason}
          </span>
        </div>

        {pending ? (
          <div role="status" className={`${classes.taskBox} ${classes.dlg}`}>
            <div className={classes.taskHead}>
              <span className={classes.taskLabel}>
                <span aria-hidden="true" className={classes.liveDot} />
                {taskLabel}
              </span>
              <span className={classes.reason}>Còn vài giây</span>
            </div>
            <Progress value={taskPct} size={10} striped animated aria-label="Tiến độ nghe thử" />
            <div className={classes.taskSub}>
              “{pending.text}” · {pending.voiceName}
            </div>
          </div>
        ) : null}
      </section>

      <div className={classes.testSide}>
        {results.length ? (
          <section aria-labelledby="vua-nghe-title" className={`${classes.card} ${classes.results} ${classes.dlg}`}>
            <h2 id="vua-nghe-title" className={classes.sideTitle}>
              Bạn vừa nghe
            </h2>
            {results.map((r) => (
              <ResultRow key={r.taskId} result={r} capabilities={capabilities} />
            ))}
          </section>
        ) : null}
        <SavedSpeakerSection voices={voices} />
      </div>
    </div>
  );
}

function ResultRow({ result, capabilities }: { result: PreviewResult; capabilities: Capabilities | undefined }) {
  const reader = readerDef(result.reader);
  const key = `result:${result.taskId}`;
  const sub = readerClones(reader, capabilities)
    ? `${result.voiceName} · đọc bằng ${reader.title}`
    : `Đọc bằng ${reader.title}, giọng chung cho mọi nhân vật`;
  return (
    <div className={classes.result}>
      <PlayButton
        trackKey={key}
        src={result.audioUrl}
        playLabel={`Nghe lại câu “${result.text}”`}
        pauseLabel={`Tạm dừng câu “${result.text}”`}
      />
      <div className={classes.resultBody}>
        <div className={classes.resultTop}>
          <span className={classes.resultTitle}>“{result.text}”</span>
          <ResultTime trackKey={key} duration={result.duration} />
        </div>
        <ListenedBar trackKey={key} label="Đã nghe" />
        <div className={classes.taskSub}>{sub}</div>
      </div>
    </div>
  );
}

function ResultTime({ trackKey, duration }: { trackKey: string; duration: number }) {
  const { state } = useAudioPlayer();
  const on = state.key === trackKey;
  const total = on && state.duration > 0 ? state.duration : duration;
  const current = on ? (state.ended ? total : state.current) : 0;
  return (
    <span className={classes.time}>
      {formatDuration(current)} / {formatDuration(total)}
    </span>
  );
}

/** "Lưu giọng nhân vật từ video": giọng nhân vật lưu gần nhất và lối sang trang Nhân vật và giọng. */
function SavedSpeakerSection({ voices }: { voices: readonly Voice[] }) {
  const latest = sortVoices(
    voices.filter((v) => !v.is_builtin && v.source.type === 'speaker'),
    'new',
  )[0];
  const jobId = latest?.source.type === 'speaker' ? latest.source.job_id : null;
  const job = useQuery({ ...jobQuery(jobId ?? ''), enabled: jobId !== null, retry: false });
  const jobTitle = jobId !== null ? job.data?.title : undefined;

  return (
    <section aria-labelledby="tu-nhan-vat" className={`${classes.card} ${classes.sideCard} vd-fade-up`}>
      <h2 id="tu-nhan-vat" className={classes.sideTitle}>
        Lưu giọng nhân vật từ video
      </h2>
      <p className={classes.lead}>
        Thích giọng của một nhân vật trong phim? Ở trang Nhân vật và giọng của video, mở menu “Thêm” của nhân vật rồi
        chọn “Lưu giọng vào Giọng đọc”. Giọng vẫn còn khi bạn xoá video, nên dùng lại được cho các tập sau của cùng phim.
      </p>
      {latest ? (
        <div className={classes.savedSpeaker}>
          <span aria-hidden="true" className={classes.smallAvatar}>
            {initials(latest.name)}
          </span>
          <span className={classes.grow}>
            <span className={`${classes.block} ${classes.strong}`}>{latest.name}</span>
            <span className={`${classes.block} ${classes.voiceMeta}`}>
              {jobTitle ? `Lưu từ ${jobTitle} ngày ${formatDate(latest.created_at)}` : `Lưu ngày ${formatDate(latest.created_at)}`}
            </span>
          </span>
        </div>
      ) : (
        <p className={classes.dashedNote}>Bạn chưa lưu giọng nhân vật nào.</p>
      )}
      {jobId && jobTitle ? (
        <Button component={Link} to={paths.jobSpeakers(jobId)} variant="default" rightSection={<IconChevronRight size={16} />}>
          Mở Nhân vật và giọng của {jobTitle}
        </Button>
      ) : (
        <Button component={Link} to={paths.jobs} variant="default" rightSection={<IconChevronRight size={16} />}>
          Mở Dự án của tôi
        </Button>
      )}
    </section>
  );
}
