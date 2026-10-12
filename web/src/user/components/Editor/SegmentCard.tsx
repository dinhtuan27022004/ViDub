import { Button, Textarea } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';

import { segmentAudioUrl } from '@/api/segments';
import type { Segment } from '@/api/types';
import { IconPause, IconPlay, IconClose } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import type { Tone } from '@/shared/theme/tokens';

import {
  clock,
  fitOf,
  isMissingVi,
  rangeLabel,
  viLength,
  type FlagKey,
  type FlagView,
  type SpeakerInfo,
} from './editorModel';
import classes from './Editor.module.css';
import { IconChevronUp, IconLockSmall, IconSpinner, IconUndo } from './mediaIcons';

export type SaveState = 'saved' | 'dirty' | 'saving' | 'error' | 'conflict';
export type PendingKind = 'retranslate' | 'shorten' | 'synthesize';

export interface CardMessage {
  tone: Extract<Tone, 'success' | 'warning' | 'info' | 'danger'>;
  text: string;
}

/** Yêu cầu tự phát giọng Việt (sau khi tạo giọng xong); đổi `token` để phát lại. */
export interface AutoPlay {
  segmentId: string;
  token: number;
}

export interface SegmentCardProps {
  jobId: string;
  segment: Segment;
  who: SpeakerInfo;
  /** Lời đang hiện (bản nháp khi đang gõ). */
  vi: string;
  sourceLang: string;
  sourceLabel: string;
  /** Đang lồng tiếng hoặc tạo lại video: chỉ đọc. */
  locked: boolean;
  lockText: string;
  saveState: SaveState;
  flags: readonly FlagView[];
  pending: PendingKind | null;
  message: CardMessage | null;
  undoLabel: string | null;
  autoPlay: AutoPlay | null;
  onChangeVi: (text: string) => void;
  onCollapse: () => void;
  onUndo: () => void;
  onRetranslate: () => void;
  onShorten: () => void;
  onSynthesize: () => void;
  onMarkChecked: () => void;
  onRetrySave: () => void;
  onKeepMine: () => void;
  onUseServer: () => void;
}

type Listening = { kind: 'source' | 'tts'; playing: boolean; time: number; total: number } | null;

const SAVE_TEXT: Record<SaveState, string> = {
  saved: 'Đã lưu',
  dirty: 'Đang lưu…',
  saving: 'Đang lưu…',
  error: 'Chưa lưu được',
  conflict: 'Chưa lưu được',
};

/**
 * Câu đang mở tại chỗ trong danh sách: lời gốc chỉ đọc kèm nút nghe, ô lời tiếng Việt tự lưu, thanh độ dài, nhãn
 * thân thiện kèm nút gợi ý, trình nghe nhỏ cho lời gốc và giọng Việt (SynthesizePanel), trạng thái task.
 */
export function SegmentCard(props: SegmentCardProps) {
  const {
    jobId,
    segment,
    who,
    vi,
    sourceLang,
    sourceLabel,
    locked,
    lockText,
    saveState,
    flags,
    pending,
    message,
    undoLabel,
    autoPlay,
  } = props;
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [listening, setListening] = useState<Listening>(null);
  const [src, setSrc] = useState<string | null>(null);

  const missing = isMissingVi(vi);
  const length = viLength(vi);
  const fit = fitOf(length, segment.vi_max_chars);
  const dirty = saveState === 'dirty' || saveState === 'saving' || saveState === 'conflict' || saveState === 'error';
  const ttsReady = segment.tts?.status === 'done' && !segment.tts.stale && !dirty;
  const synthPending = pending === 'synthesize';
  const busy = pending !== null;
  const invalid = missing || fit.over;
  const range = rangeLabel(segment);

  const play = (kind: 'source' | 'tts') => {
    const audio = audioRef.current;
    if (!audio) return;
    const url =
      kind === 'source'
        ? segmentAudioUrl(jobId, segment.id, 'source')
        : segmentAudioUrl(jobId, segment.id, 'tts', segment.version);
    if (listening?.kind === kind && src === url) {
      if (audio.paused) {
        if (audio.ended) audio.currentTime = 0;
        void audio.play().catch(() => setListening(null));
      } else {
        audio.pause();
      }
      return;
    }
    setSrc(url);
    audio.src = url;
    audio.currentTime = 0;
    setListening({ kind, playing: true, time: 0, total: kind === 'source' ? segment.duration : (segment.tts?.duration ?? segment.duration) });
    void audio.play().catch(() => setListening(null));
  };

  const closePlayer = () => {
    audioRef.current?.pause();
    setListening(null);
  };

  // Tạo giọng xong thì tự phát giọng mới.
  const playRef = useRef(play);
  useEffect(() => {
    playRef.current = play;
  });
  useEffect(() => {
    if (autoPlay?.segmentId === segment.id) playRef.current('tts');
  }, [autoPlay, segment.id]);

  const onTtsButton = () => {
    if (listening?.kind === 'tts' || ttsReady) {
      play('tts');
      return;
    }
    if (!locked) props.onSynthesize();
  };

  const flagAction = (key: FlagKey, which: 1 | 2) => {
    if (key === 'check' && which === 2) {
      props.onMarkChecked();
      return;
    }
    switch (key) {
      case 'missing':
        props.onRetranslate();
        return;
      case 'too_long':
        props.onShorten();
        return;
      case 'check':
      case 'overlap':
        play('source');
        return;
      case 'needs_voice':
      case 'new_voice':
        onTtsButton();
        return;
      case 'edited':
        return;
    }
  };

  const ttsLabel = synthPending
    ? 'Đang tạo giọng Việt mới cho câu này'
    : ttsReady || listening?.kind === 'tts'
      ? listening?.kind === 'tts' && listening.playing
        ? 'Tạm dừng giọng Việt'
        : 'Nghe thử giọng Việt'
      : 'Tạo giọng mới và nghe thử';
  const sourcePlaying = listening?.kind === 'source' && listening.playing;
  const ttsPlaying = listening?.kind === 'tts' && listening.playing;

  let help = 'Mọi thay đổi được lưu tự động.';
  let helpDanger = false;
  if (missing) {
    help = 'Câu này chưa có lời tiếng Việt. Bạn gõ lời, hoặc bấm “Dịch giúp tôi”.';
    helpDanger = true;
  } else if (fit.over) {
    help = `Dư ${length - segment.vi_max_chars} ký tự so với thời gian nhân vật nói. Bạn bấm “Rút gọn giúp tôi”, hoặc bỏ bớt vài chữ.`;
    helpDanger = true;
  }

  const miniPlayer = (kind: 'source' | 'tts') =>
    listening?.kind === kind ? (
      <span
        role="group"
        aria-label={`${kind === 'source' ? 'Đoạn gốc' : 'Giọng Việt'} · ${who.name} · ${range}`}
        className={classes.mini}
      >
        <span
          role="progressbar"
          aria-label="Đã nghe"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={listening.total > 0 ? Math.round((listening.time / listening.total) * 100) : 0}
          className={classes.miniBar}
        >
          <span
            style={{ width: `${listening.total > 0 ? Math.min(100, (listening.time / listening.total) * 100) : 0}%` }}
          />
        </span>
        <span className={classes.miniTime}>
          {clock(listening.time)} / {clock(Math.round(listening.total))}
        </span>
        <button type="button" aria-label="Đóng trình nghe" className={classes.miniClose} onClick={closePlayer}>
          <IconClose size={16} />
        </button>
      </span>
    ) : null;

  return (
    <div className={classes.card} id="cau-dang-sua" aria-labelledby="ed-title">
      <audio
        ref={audioRef}
        preload="none"
        className={classes.hiddenAudio}
        onPlay={() => setListening((cur) => (cur ? { ...cur, playing: true } : cur))}
        onPause={() => setListening((cur) => (cur ? { ...cur, playing: false } : cur))}
        onLoadedMetadata={(event) => {
          const d = event.currentTarget.duration;
          if (Number.isFinite(d) && d > 0) setListening((cur) => (cur ? { ...cur, total: d } : cur));
        }}
        onTimeUpdate={(event) => {
          const time = event.currentTarget.currentTime;
          setListening((cur) => (cur ? { ...cur, time } : cur));
        }}
        onEnded={() => setListening((cur) => (cur ? { ...cur, playing: false, time: cur.total } : cur))}
        onError={() => setListening(null)}
      />
      <div className={classes.cardHead}>
        <h3 id="ed-title" className={classes.cardWho} data-spk={who.palette}>
          {who.name}
        </h3>
        <span className={classes.cardRange}>{range}</span>
        <span className={classes.spacer} />
        {!locked ? (
          <>
            <span role="status" className={classes.saveText} data-state={saveState}>
              {SAVE_TEXT[saveState]}
            </span>
            <Button
              variant="subtle"
              size="compact-sm"
              leftSection={<IconUndo size={16} />}
              disabled={!undoLabel}
              aria-label={undoLabel ? `Hoàn tác: ${undoLabel}` : 'Hoàn tác (chưa có thay đổi)'}
              onClick={props.onUndo}
            >
              Hoàn tác
            </Button>
          </>
        ) : null}
        <button
          type="button"
          aria-expanded="true"
          aria-label={`Thu gọn câu ${range}`}
          className={classes.collapseBtn}
          onClick={props.onCollapse}
        >
          <IconChevronUp size={18} />
        </button>
      </div>

      {locked ? (
        <div className={classes.cardBody}>
          <div role="status" className={classes.lockLine}>
            <IconLockSmall size={18} />
            <span>{lockText}</span>
          </div>
          <div className={classes.lockedText}>
            <span lang={sourceLang} className={classes.lockedSrc}>
              {segment.text}
            </span>
            <span className={classes.lockedVi}>{missing ? 'Chưa có lời tiếng Việt' : vi}</span>
            <span className={classes.lockedFit}>{fit.text}</span>
          </div>
        </div>
      ) : (
        <div className={classes.cardBody}>
          <div className={classes.field}>
            <div className={classes.fieldHead}>
              <span id="ed-src-label" className={classes.fieldLabel}>
                {sourceLabel}
              </span>
              {miniPlayer('source')}
              <button
                type="button"
                className={classes.listenBtn}
                aria-label={sourcePlaying ? 'Tạm dừng lời gốc' : 'Nghe lời gốc'}
                title={sourcePlaying ? 'Tạm dừng lời gốc' : 'Nghe lời gốc'}
                onClick={() => play('source')}
              >
                {sourcePlaying ? <IconPause size={14} /> : <IconPlay size={14} />}
              </button>
            </div>
            <div lang={sourceLang} aria-labelledby="ed-src-label" className={classes.sourceText}>
              {segment.text}
            </div>
          </div>

          <div className={classes.field}>
            <div className={classes.fieldHead}>
              <label htmlFor="ed-vi" className={classes.fieldLabel}>
                Tiếng Việt
              </label>
              {miniPlayer('tts')}
              <button
                type="button"
                className={classes.listenBtn}
                data-busy={synthPending}
                aria-label={ttsLabel}
                title={ttsLabel}
                aria-busy={synthPending}
                disabled={synthPending || missing || (busy && !ttsReady)}
                onClick={onTtsButton}
              >
                {synthPending ? (
                  <IconSpinner size={16} className={classes.spin} />
                ) : ttsPlaying ? (
                  <IconPause size={14} />
                ) : (
                  <IconPlay size={14} />
                )}
              </button>
            </div>
            <Textarea
              id="ed-vi"
              autosize
              minRows={1}
              value={vi}
              placeholder="Gõ lời tiếng Việt cho câu này"
              error={invalid}
              aria-describedby="ed-vi-fit ed-vi-help"
              classNames={{ input: classes.viInput }}
              disabled={pending === 'retranslate' || pending === 'shorten'}
              onChange={(event) => props.onChangeVi(event.currentTarget.value)}
            />
            <div className={classes.fitLine}>
              <span id="ed-vi-fit" className={classes.fitLabel} data-level={missing ? 'missing' : fit.level}>
                {missing ? 'Chưa có lời' : fit.label} · <span className="vd-num">{fit.text}</span>
              </span>
              <span id="ed-vi-help" className={classes.help} data-danger={helpDanger}>
                {help}
              </span>
            </div>
          </div>

          {saveState === 'conflict' ? (
            <Notice
              tone="warning"
              role="alert"
              title="Câu này vừa được thay đổi ở nơi khác"
              actions={
                <>
                  <Button size="sm" variant="default" onClick={props.onUseServer}>
                    Dùng lời mới
                  </Button>
                  <Button size="sm" onClick={props.onKeepMine}>
                    Giữ lời của tôi
                  </Button>
                </>
              }
            >
              Bản trên máy chủ mới hơn lời bạn đang gõ. Bạn chọn giữ lời của bạn hoặc dùng lời mới.
            </Notice>
          ) : null}
          {saveState === 'error' ? (
            <Notice
              tone="danger"
              role="alert"
              title="Chưa lưu được câu này"
              actions={
                <Button size="sm" variant="default" onClick={props.onRetrySave}>
                  Thử lại
                </Button>
              }
            >
              Bạn kiểm tra kết nối mạng rồi bấm Thử lại nhé, lời bạn gõ vẫn còn đây.
            </Notice>
          ) : null}

          {flags.length > 0 ? (
            <div className={classes.flagList}>
              {flags.map((flag) => (
                <div key={flag.key} className={classes.flagCard} data-tone={flag.tone}>
                  <span className={classes.flagLabel} data-tone={flag.tone}>
                    {flag.label}
                  </span>
                  <span className={classes.flagTip}>{flag.tip}</span>
                  <span className={classes.flagActions}>
                    {flag.action ? (
                      <Button
                        size="sm"
                        variant="default"
                        disabled={
                          (busy && (flag.key === 'missing' || flag.key === 'too_long')) ||
                          (synthPending && (flag.key === 'needs_voice' || flag.key === 'new_voice'))
                        }
                        onClick={() => flagAction(flag.key, 1)}
                      >
                        {flag.action}
                      </Button>
                    ) : null}
                    {flag.action2 ? (
                      <Button size="sm" variant="subtle" onClick={() => flagAction(flag.key, 2)}>
                        {flag.action2}
                      </Button>
                    ) : null}
                  </span>
                </div>
              ))}
            </div>
          ) : null}

          {pending === 'retranslate' || pending === 'shorten' ? (
            <div role="status" className={classes.pendingNote}>
              <IconSpinner size={16} className={classes.spin} />
              <span>
                <strong>{pending === 'retranslate' ? 'Đang dịch câu này' : 'Đang rút gọn câu này'}</strong> · Thường
                mất dưới 30 giây.
              </span>
            </div>
          ) : null}
          {synthPending ? (
            <div role="status" className={classes.pendingNote}>
              <IconSpinner size={16} className={classes.spin} />
              <span>
                <strong>Đang tạo giọng Việt cho câu này</strong> · Thường mất dưới 30 giây.
              </span>
            </div>
          ) : null}
          {message ? (
            <div role="status" className={classes.actMsg} data-tone={message.tone}>
              {message.text}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
