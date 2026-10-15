import { TextInput } from '@mantine/core';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import {
  PREVIEW_MAX_CHARS,
  requestTtsPreview,
  taskAudioResult,
  taskErrorAsApiError,
  taskPollingQuery,
  type TtsPreviewRequest,
} from '@/api/tasks';
import type { VoiceMode } from '@/api/types';
import { IconPlay } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';

import { MiniPlayer } from './AudioChannel';
import { useAudioChannel } from './audioChannel';
import { previewBlockReason, previewHelp, type VoiceUse } from './speakerModel';
import classes from './Speakers.module.css';

export interface TryListenProps {
  jobId: string;
  speakerId: string;
  mode: VoiceMode;
  /** Giọng thư viện đang chọn (chế độ voice). */
  voiceId: string | null;
  use: VoiceUse;
  /** Câu gợi sẵn trong ô (lời Việt của một câu của nhân vật, nếu đã dịch). */
  initialText: string;
}

interface PreviewRun {
  taskId: string;
  who: string;
  text: string;
}

/**
 * "Thử nghe câu" (F24): đọc một câu tiếng Việt tự gõ bằng giọng đang chọn của nhân vật qua POST /tts/preview,
 * hỏi task mỗi 2 giây rồi phát GET /tasks/{task_id}/audio. Chỉ để nghe thử, không ảnh hưởng tới video. Hộp nền đỏ
 * nhạt, nút phát màu than cạnh ô nhập, lời gợi ý một dòng ngắn như artboard.
 */
export function TryListen({ jobId, speakerId, mode, voiceId, use, initialText }: TryListenProps) {
  const { toggle, stop } = useAudioChannel();
  const [text, setText] = useState(initialText);
  const [run, setRun] = useState<PreviewRun | null>(null);
  const sourceKey = `thu:${speakerId}`;

  // Đổi giọng hoặc chế độ thì câu nghe thử cũ không còn đúng giọng.
  const voiceSignature = `${mode}|${voiceId ?? ''}`;
  const lastSignature = useRef(voiceSignature);
  useEffect(() => {
    if (lastSignature.current === voiceSignature) return;
    lastSignature.current = voiceSignature;
    setRun(null);
    stop([sourceKey]);
  }, [voiceSignature, sourceKey, stop]);

  const start = useMutation({
    mutationFn: (body: TtsPreviewRequest) => requestTtsPreview(body),
    onSuccess: (accepted, body) => setRun({ taskId: accepted.task_id, who: use.who, text: body.text }),
  });

  const task = useQuery({ ...taskPollingQuery(run?.taskId ?? ''), enabled: Boolean(run) });
  const status = task.data?.status;
  const pending = start.isPending || (Boolean(run) && status !== 'done' && status !== 'failed' && !task.isError);
  const done = Boolean(run) && status === 'done';
  const audio = done && task.data ? taskAudioResult(task.data) : null;

  // Có giọng thì phát luôn như prototype.
  const autoPlayed = useRef<string | null>(null);
  useEffect(() => {
    if (!run || !audio || autoPlayed.current === run.taskId) return;
    autoPlayed.current = run.taskId;
    toggle(sourceKey, audio.url, audio.duration);
  }, [run, audio, toggle, sourceKey]);

  const reason = previewBlockReason(text, use);
  const tooLong = text.length > PREVIEW_MAX_CHARS;
  const help = reason?.bad ? reason.text : previewHelp(use, mode);

  const submit = () => {
    if (reason || pending) return;
    stop([sourceKey]);
    setRun(null);
    const trimmed = text.trim();
    const body: TtsPreviewRequest =
      mode === 'voice' && voiceId
        ? { text: trimmed, voice_id: voiceId }
        : { text: trimmed, job_id: jobId, speaker_id: speakerId };
    start.mutate(body);
  };

  const failure =
    start.error ??
    (status === 'failed' && task.data?.error ? taskErrorAsApiError(task.data.error) : null) ??
    (task.isError ? task.error : null);
  const failureText = failure
    ? friendlyError(failure, { TTS_FAILED: { title: '', text: 'Bạn thử lại hoặc chọn giọng khác nhé.' } }).text
    : '';

  const inputId = `thu-${speakerId}`;
  const helpId = `thu-help-${speakerId}`;
  return (
    <section aria-label="Thử nghe câu" className={classes.tryBox}>
      <div className={classes.tryHead}>
        <label htmlFor={inputId} className={classes.h3}>
          Nghe Thử
        </label>
        <span className={`${classes.tryCount} vd-num`} data-bad={tooLong}>
          {text.length} / {PREVIEW_MAX_CHARS} ký tự
        </span>
      </div>
      <form
        className={classes.tryRow}
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <TextInput
          id={inputId}
          size="lg"
          className={classes.tryInput}
          value={text}
          onChange={(e) => {
            setText(e.currentTarget.value);
            if (run) {
              setRun(null);
              stop([sourceKey]);
            }
          }}
          placeholder="Gõ một câu tiếng Việt"
          aria-invalid={tooLong}
          aria-describedby={helpId}
        />
        <button
          type="submit"
          className={classes.tryButton}
          disabled={Boolean(reason) || pending}
          aria-label="Nghe thử câu này"
          title="Nghe thử"
        >
          {pending ? <span className={classes.spin} aria-hidden="true" /> : <IconPlay size={22} />}
        </button>
      </form>
      <span
        id={helpId}
        role={reason?.bad ? 'alert' : undefined}
        className={classes.tryHelp}
        data-bad={Boolean(reason?.bad)}
      >
        {help}
      </span>
      {pending ? (
        <div role="status" className={classes.pending}>
          <span className={classes.spin} aria-hidden="true" />
          <span>Đang tạo giọng nghe thử, chờ khoảng 2 giây.</span>
        </div>
      ) : null}
      {done && run && audio ? (
        <MiniPlayer
          sourceKey={sourceKey}
          url={audio.url}
          durationHint={audio.duration}
          title={`${run.who}: “${run.text}”`}
          playLabel="Phát câu nghe thử"
          pauseLabel="Dừng câu nghe thử"
          onSurface
        />
      ) : null}
      {failure && !pending ? (
        <Notice tone="danger" role="alert" title="Chưa tạo được giọng nghe thử">
          {failureText}
        </Notice>
      ) : null}
    </section>
  );
}
