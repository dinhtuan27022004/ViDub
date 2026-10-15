import { Button, CloseButton, Progress, Textarea, TextInput } from '@mantine/core';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { ApiError, hasErrorCode } from '@/api/client';
import { qk } from '@/api/queryKeys';
import { uploadVoice, type Voice, type VoiceGender } from '@/api/voices';
import { IconAlertCircle, IconCheck, IconCheckCircle, IconClose, IconWarning } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { formatDuration, formatFileSize } from '@/shared/format';

import { useAudioPlayer } from './audioPlayer';
import { ListenedBar, PlayButton } from './Player';
import { SlideTabs } from './SlideTabs';
import { IconUpload } from './voiceIcons';
import classes from './Voices.module.css';
import {
  buildConsentNote,
  checkSampleFile,
  CONSENT_SENTENCE,
  DEFAULT_SAMPLE_SECONDS,
  GENDER_OPTIONS,
  SAMPLE_ACCEPT,
  sampleNote,
  uploadDoneText,
  uploadReadiness,
  type SampleProblem,
} from './voiceLogic';

interface ChosenFile {
  file: File;
  url: string;
  /** null khi trình duyệt chưa đọc được (hoặc không đọc được) độ dài. */
  duration: number | null;
  /** Đang đọc độ dài. */
  probing: boolean;
  problem: SampleProblem | null;
}

interface DoneState {
  voiceId: string;
  name: string;
  text: string;
}

export interface AddVoicePanelProps {
  /** [min, max] giây của mẫu (GET /system/capabilities limits.voice_sample_seconds). */
  sampleRange?: readonly [number, number];
  /** Giọng vừa lưu: trang đánh dấu "Mới" và mở nhóm Giọng của bạn. */
  onAdded: (voice: Voice) => void;
  onOpenOwnList: () => void;
  onTryVoice: (voiceId: string) => void;
}

function StepHead({ num, done, title }: { num: number; done: boolean; title: string }) {
  return (
    <div className={classes.stepHead}>
      <span aria-hidden="true" className={classes.stepNum} data-done={done || undefined}>
        {done ? <IconCheck size={20} strokeWidth={3.2} className={classes.tickDraw} /> : num}
      </span>
      <h3 className={classes.stepTitle}>
        {title}
        <span className="vd-sr-only">{done ? ' (đã xong)' : ''}</span>
      </h3>
    </div>
  );
}

/** Tab "Thêm giọng": 3 bước chọn đoạn ghi âm, đặt tên, xác nhận quyền dùng giọng rồi "Lưu giọng". */
export function AddVoicePanel({
  sampleRange = DEFAULT_SAMPLE_SECONDS,
  onAdded,
  onOpenOwnList,
  onTryVoice,
}: AddVoicePanelProps) {
  const queryClient = useQueryClient();
  const player = useAudioPlayer();
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const urlRef = useRef<string | null>(null);
  const [chosen, setChosen] = useState<ChosenFile | null>(null);
  const [refText, setRefText] = useState('');
  const [name, setName] = useState('');
  const [gender, setGender] = useState<VoiceGender | ''>('');
  const [consent, setConsent] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [pct, setPct] = useState(0);
  const [done, setDone] = useState<DoneState | null>(null);
  const [serverError, setServerError] = useState<unknown>(null);
  const [dragOver, setDragOver] = useState(false);

  // Rời trang: huỷ lần tải đang chạy và giải phóng file đã đọc.
  useEffect(
    () => () => {
      abortRef.current?.abort();
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    },
    [],
  );

  const releaseFile = () => {
    player.stop('file');
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null;
  };

  const pickFile = (file: File) => {
    releaseFile();
    const url = URL.createObjectURL(file);
    urlRef.current = url;
    setDone(null);
    setServerError(null);
    setChosen({ file, url, duration: null, probing: true, problem: checkSampleFile(file, null, sampleRange) });
    // Đọc độ dài bằng trình duyệt để báo ngay khi đoạn quá ngắn hoặc quá dài; máy chủ vẫn kiểm lại.
    const probe = new Audio();
    probe.preload = 'metadata';
    const finish = (duration: number | null) => {
      setChosen((old) =>
        old?.url === url
          ? { ...old, duration, probing: false, problem: checkSampleFile(file, duration, sampleRange) }
          : old,
      );
      probe.removeAttribute('src');
    };
    probe.addEventListener('loadedmetadata', () => finish(Number.isFinite(probe.duration) ? probe.duration : null), {
      once: true,
    });
    probe.addEventListener('error', () => finish(null), { once: true });
    probe.src = url;
  };

  const removeFile = () => {
    releaseFile();
    setChosen(null);
  };

  const readiness = uploadReadiness({
    hasFile: chosen !== null,
    fileProblem: chosen !== null && chosen.problem !== null,
    name,
    consent,
    busy,
    range: sampleRange,
  });

  const submit = async () => {
    if (!readiness.can || !chosen) return;
    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    setPct(0);
    setServerError(null);
    setDone(null);
    try {
      const voice = await uploadVoice(
        { file: chosen.file, name, gender: gender === '' ? null : gender, refText, consentNote: buildConsentNote(note) },
        {
          signal: controller.signal,
          onProgress: (p) => setPct(Math.min(99, Math.round(p.fraction * 100))),
          onUploaded: () => setPct(100),
        },
      );
      queryClient.setQueriesData<{ items: Voice[]; total: number }>({ queryKey: qk.voices.all() }, (old) =>
        old ? { ...old, items: [voice, ...old.items.filter((v) => v.id !== voice.id)], total: old.total + 1 } : old,
      );
      void queryClient.invalidateQueries({ queryKey: qk.voices.all() });
      setDone({ voiceId: voice.id, name: voice.name, text: uploadDoneText(chosen.duration, voice.duration) });
      releaseFile();
      setChosen(null);
      setRefText('');
      setName('');
      setGender('');
      setConsent(false);
      setNote('');
      onAdded(voice);
    } catch (err) {
      if (err instanceof ApiError && err.isAborted) return;
      if (hasErrorCode(err, 'VOICE_SAMPLE_INVALID', 'UNSUPPORTED_MEDIA_TYPE', 'FILE_TOO_LARGE')) {
        const f = friendlyError(err);
        setChosen((old) => (old ? { ...old, problem: { title: f.title, text: f.text } } : old));
      } else {
        setServerError(err);
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setBusy(false);
    }
  };

  const fileOk = chosen !== null && chosen.problem === null;
  const serverFriendly = serverError ? friendlyError(serverError) : null;

  let fileBlock: ReactNode;
  if (!chosen) {
    fileBlock = (
      <div
        className={classes.drop}
        data-over={dragOver || undefined}
        onDragOver={(event) => {
          event.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragOver(false);
          const file = event.dataTransfer.files[0];
          if (file) pickFile(file);
        }}
      >
        <span aria-hidden="true" className={classes.dropIcon}>
          <IconUpload />
        </span>
        <div className={classes.dropRow}>
          <span>Kéo thả file ghi âm vào đây hoặc</span>
          <Button variant="default" onClick={() => inputRef.current?.click()}>
            Chọn file ghi âm
          </Button>
        </div>
        <span className={classes.help}>
          File WAV hoặc MP3, dài {sampleRange[0]} đến {sampleRange[1]} giây, chỉ một người nói, không có nhạc nền.
        </span>
      </div>
    );
  } else {
    fileBlock = (
      <div className={classes.fileBox} data-error={chosen.problem ? true : undefined}>
        <div className={classes.fileRow}>
          <PlayButton
            trackKey="file"
            src={chosen.url}
            playLabel={`Nghe ${chosen.file.name}`}
            pauseLabel={`Tạm dừng ${chosen.file.name}`}
          />
          <span className={classes.grow}>
            <span className={classes.fileName}>{chosen.file.name}</span>
            <span className={classes.fileMeta}>
              {chosen.duration !== null ? `${formatDuration(chosen.duration)} · ` : ''}
              {formatFileSize(chosen.file.size)}
            </span>
          </span>
          <Button
            variant="default"
            size="sm"
            px={0}
            w={44}
            h={44}
            aria-label={`Bỏ file ${chosen.file.name}`}
            onClick={removeFile}
            disabled={busy}
          >
            <IconClose size={18} />
          </Button>
        </div>
        <ListenedBar trackKey="file" label="Đã nghe đoạn ghi âm" />
        {fileOk && !chosen.probing ? (
          <p className={classes.lineNote} data-tone="success">
            <IconCheckCircle size={16} />
            <span>{sampleNote(chosen.duration, refText.trim() !== '')}</span>
          </p>
        ) : null}
        {chosen.problem ? (
          <Notice tone="danger" role="alert" icon={<IconWarning size={18} />} title={chosen.problem.title}>
            {chosen.problem.text}
          </Notice>
        ) : null}
        <Button variant="default" size="sm" className={classes.segmented} onClick={() => inputRef.current?.click()} disabled={busy}>
          Chọn file khác
        </Button>
      </div>
    );
  }

  return (
    <section aria-labelledby="them-giong-title" className={`${classes.card} ${classes.addCard} vd-fade-up`}>
      <h2 id="them-giong-title" className={classes.bigTitle}>
        Thêm giọng của bạn
      </h2>

      {done ? (
        <Notice
          tone="success"
          title={`Đã thêm giọng “${done.name}”`}
          className={`${classes.notice} ${classes.dlg}`}
          actions={
            <>
              <Button variant="subtle" size="sm" onClick={onOpenOwnList}>
                Xem trong danh sách
              </Button>
              <Button variant="default" size="sm" onClick={() => onTryVoice(done.voiceId)}>
                Nghe thử giọng này
              </Button>
              <CloseButton aria-label="Đóng thông báo" size="lg" onClick={() => setDone(null)} />
            </>
          }
        >
          {done.text}
        </Notice>
      ) : null}

      {serverFriendly ? (
        <Notice
          tone="danger"
          role="alert"
          icon={<IconAlertCircle size={20} />}
          title={serverFriendly.title}
          className={`${classes.notice} ${classes.mt12}`}
        >
          {serverFriendly.text}
        </Notice>
      ) : null}

      <input
        ref={inputRef}
        type="file"
        accept={SAMPLE_ACCEPT}
        className="vd-sr-only"
        tabIndex={-1}
        aria-hidden="true"
        data-testid="voice-file-input"
        onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          if (file) pickFile(file);
          event.currentTarget.value = '';
        }}
      />

      <ol className={classes.steps}>
        <li className={classes.step} data-done={fileOk || undefined}>
          <StepHead num={1} done={fileOk} title="Chọn đoạn ghi âm" />
          {fileBlock}
          <Textarea
            label="Lời của đoạn mẫu (không bắt buộc, cần cho bản nhanh)"
            placeholder="Gõ lại đúng những gì người trong đoạn ghi âm nói"
            description="Có lời này, giọng dùng được cả với “Giữ giọng nhân vật · bản nhanh”."
            inputWrapperOrder={['label', 'input', 'description', 'error']}
            autosize
            minRows={2}
            maxLength={500}
            value={refText}
            disabled={busy}
            onChange={(event) => setRefText(event.currentTarget.value)}
          />
        </li>

        <li className={classes.step} data-done={name.trim() !== '' || undefined}>
          <StepHead num={2} done={name.trim() !== ''} title="Đặt tên giọng" />
          <TextInput
            className={classes.nameField}
            label="Tên giọng"
            placeholder="Ví dụ: Giọng của tôi"
            description="Tên này hiện khi bạn chọn giọng cho nhân vật."
            inputWrapperOrder={['label', 'input', 'description', 'error']}
            maxLength={80}
            value={name}
            disabled={busy}
            onChange={(event) => setName(event.currentTarget.value)}
          />
          <div className={classes.fieldGroup}>
            <span id="loai-giong" className={classes.fieldLabel}>
              Loại giọng
            </span>
            <SlideTabs
              kind="radio"
              aria-labelledby="loai-giong"
              value={gender === '' ? 'none' : gender}
              disabled={busy}
              onChange={(value) => setGender(value === 'none' ? '' : value)}
              options={GENDER_OPTIONS.map((o) => ({ value: o.value === '' ? ('none' as const) : o.value, label: o.label }))}
            />
            <span className={classes.help}>Giúp bạn lọc giọng nhanh hơn. Không bắt buộc.</span>
          </div>
        </li>

        <li className={classes.step} data-done={consent || undefined}>
          <StepHead num={3} done={consent} title="Xác nhận quyền dùng giọng" />
          <label className={classes.consent} data-checked={consent || undefined}>
            <input
              type="checkbox"
              checked={consent}
              disabled={busy}
              onChange={(event) => setConsent(event.currentTarget.checked)}
            />
            <span>{CONSENT_SENTENCE}</span>
          </label>
          <Textarea
            label="Ghi chú (không bắt buộc)"
            placeholder="Ví dụ: Anh Minh đồng ý cho tôi dùng giọng để lồng tiếng, có văn bản ký ngày 30/09/2026."
            description="Ghi lại ai đã đồng ý và đồng ý thế nào. Bạn xoá giọng được bất cứ lúc nào trong mục Giọng của bạn."
            inputWrapperOrder={['label', 'input', 'description', 'error']}
            autosize
            minRows={3}
            maxLength={500}
            value={note}
            disabled={busy}
            onChange={(event) => setNote(event.currentTarget.value)}
          />
        </li>
      </ol>

      <div className={classes.saveRow}>
        {busy ? (
          <div role="status" className={classes.busy}>
            <div className={classes.busyHead}>
              <span className={classes.strong}>Đang tải lên và kiểm tra đoạn ghi âm</span>
              <span className={`${classes.reason} vd-num`}>{pct}%</span>
            </div>
            <Progress size={10} value={pct} aria-label="Tiến độ tải lên" />
          </div>
        ) : (
          <p className={classes.saveReason} data-error={readiness.isError || undefined}>
            {readiness.reason}
          </p>
        )}
        <Button size="lg" onClick={() => void submit()} disabled={!readiness.can} loading={busy}>
          Lưu giọng
        </Button>
      </div>
    </section>
  );
}
