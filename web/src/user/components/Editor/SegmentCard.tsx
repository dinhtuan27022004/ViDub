import { Button, Textarea } from '@mantine/core';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { segmentAudioUrl } from '@/api/segments';
import type { Segment } from '@/api/types';
import { IconCheck, IconClose, IconPause, IconPlay } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { formatNumber } from '@/shared/format';
import type { Tone } from '@/shared/theme/tokens';

import {
  clock,
  fitOf,
  isMissingVi,
  rangeLabel,
  speechRates,
  viSyllables,
  type FlagKey,
  type FlagView,
  type SpeakerInfo,
} from './editorModel';
import classes from './Editor.module.css';
import {
  KEEP_ORIGINAL_ACTION,
  KEEP_ORIGINAL_ACTION_TIP,
  KEEP_ORIGINAL_CHIP,
  KEEP_ORIGINAL_HELP,
  TRANSLATE_LINE_ACTION,
} from './keepOriginal';
import { IconChevronUp, IconLockSmall, IconSpinner, IconUndo } from './mediaIcons';
import { SpeakerSwitch } from './SpeakerSwitch';

export type SaveState = 'saved' | 'dirty' | 'saving' | 'error' | 'conflict';
/** readdress: câu đang được đổi xưng hô sau khi sửa cách xưng hô (ADR 1033). */
export type PendingKind = 'retranslate' | 'shorten' | 'synthesize' | 'readdress';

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
  /** Video đang phát tới câu này. */
  playingNow?: boolean;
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
  /**
   * Câu giữ tiếng gốc (ADR 0997): hiện câu gốc và nhãn mờ thay ô lời tiếng Việt, kèm nút "Dịch câu này"; câu thường
   * có nút "Giữ tiếng gốc".
   */
  kept?: boolean;
  /** Đang lưu thay đổi giữ tiếng gốc. */
  keepBusy?: boolean;
  onKeepOriginal?: () => void;
  onTranslateLine?: () => void;
  /** Nhân vật để chọn lại người nói của câu (ADR 1005); không truyền thì tên chỉ để đọc. */
  speakers?: readonly SpeakerInfo[];
  speakerBusy?: boolean;
  onAssignSpeaker?: (speakerId: string) => void;
  onSplitSpeaker?: () => void;
  /** Cách xưng hô của câu ở đầu thẻ (AddressChip, ADR 1033). */
  addressSlot?: ReactNode;
}

const PENDING_TEXT = {
  retranslate: 'Đang dịch câu này',
  shorten: 'Đang rút gọn câu này',
  readdress: 'Đang đổi xưng hô câu này',
} as const;

type ListenKind = 'source' | 'tts';
type Listening = { kind: ListenKind; playing: boolean; time: number; total: number } | null;

const SAVE_TEXT: Record<SaveState, string> = {
  saved: 'Đã lưu',
  dirty: 'Đang lưu…',
  saving: 'Đang lưu…',
  error: 'Chưa lưu được',
  conflict: 'Chưa lưu được',
};

/** Lời gốc dài hơn mức này thì chỉ hiện 3 dòng kèm nút "Xem đủ" (ví dụ tiếng cười "ho-ho-ho…" kéo dài). */
const LONG_SOURCE_CHARS = 180;

function Spinner({ size = 16 }: { size?: number }) {
  return <IconSpinner size={size} className={classes.spin} />;
}

/** Nhãn tròn theo sắc thái (Vừa khít, Cần kiểm tra, Đang phát). */
function Badge({ tone, size, children }: { tone: Tone; size?: 'md'; children: ReactNode }) {
  return (
    <span className={classes.badge} data-tone={tone} data-size={size}>
      {children}
    </span>
  );
}

/**
 * Khung sửa câu đang chọn (cột phải, dưới video): đầu thẻ một hàng (tên, thời gian, trạng thái lưu, Giữ tiếng gốc,
 * Hoàn tác, thu gọn); hai dòng nghe cùng khuôn cho lời gốc và giọng Việt (nút phát tròn, nhãn, thanh âm thanh luôn
 * hiện); ô lời tiếng Việt tự lưu kèm thanh độ dài theo âm tiết; nhãn cần xử lý một hàng kèm nút gợi ý; trạng thái task.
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
    playingNow = false,
    kept = false,
    keepBusy = false,
  } = props;
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [listening, setListening] = useState<Listening>(null);
  const [src, setSrc] = useState<string | null>(null);
  /** Câu đang mở rộng lời gốc dài; đổi câu thì tự thu gọn lại. */
  const [sourceOpenFor, setSourceOpenFor] = useState<string | null>(null);
  const longSource = segment.text.length > LONG_SOURCE_CHARS;
  const sourceOpen = sourceOpenFor === segment.id;

  const missing = isMissingVi(vi);
  const length = viSyllables(vi);
  const fit = fitOf(length, segment);
  const rates = missing ? null : speechRates(segment, length);
  const dirty = saveState === 'dirty' || saveState === 'saving' || saveState === 'conflict' || saveState === 'error';
  const ttsReady = segment.tts?.status === 'done' && !segment.tts.stale && !dirty;
  const synthPending = pending === 'synthesize';
  const busy = pending !== null;
  const invalid = missing || fit.over;
  const range = rangeLabel(segment);

  const play = (kind: ListenKind) => {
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

  // Đã nghe giọng cũ rồi mới sửa lời thì giọng đó không còn khớp: đang phát thì tạm dừng, còn lại tạo giọng mới (F21).
  const onTtsButton = () => {
    if (listening?.kind === 'tts' && listening.playing) {
      audioRef.current?.pause();
      return;
    }
    if (ttsReady) {
      play('tts');
      return;
    }
    if (!locked) props.onSynthesize();
  };

  const flagAction = (key: FlagKey, which: 1 | 2) => {
    if ((key === 'check' || key === 'speaker') && which === 2) {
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
      case 'speaker':
      case 'overlap':
        play('source');
        return;
      case 'needs_voice':
      case 'new_voice':
        onTtsButton();
        return;
      case 'voice':
        if (!locked) props.onSynthesize();
        return;
      case 'machine_fixed': {
        const previous = props.segment.translation.review?.previous_vi;
        if (previous && !locked) props.onChangeVi(previous);
        return;
      }
      case 'machine_suggests': {
        const suggested = props.segment.translation.review?.suggested_vi;
        if (suggested && !locked) props.onChangeVi(suggested);
        return;
      }
      case 'edited':
        return;
    }
  };

  const ttsLabel = synthPending
    ? 'Đang tạo giọng Việt mới cho câu này'
    : listening?.kind === 'tts' && listening.playing
      ? 'Tạm dừng giọng Việt'
      : ttsReady
        ? 'Nghe thử giọng Việt'
        : 'Tạo giọng mới và nghe thử';
  const sourcePlaying = listening?.kind === 'source' && listening.playing;
  const ttsPlaying = listening?.kind === 'tts' && listening.playing;
  const sourceLabelBtn = sourcePlaying ? 'Tạm dừng lời gốc' : 'Nghe lời gốc';

  // Lời nhắc ngắn dưới ô sửa (prototype: help); câu vừa khít thì không có.
  let help = '';
  let helpDanger = false;
  if (missing) {
    help = 'Chưa có lời — gõ lời hoặc bấm “Dịch giúp tôi”.';
    helpDanger = true;
  } else if (fit.over) {
    help = `Dư ${length - segment.vi_max_syllables} âm tiết — bấm “Rút gọn giúp tôi” hoặc bỏ bớt vài chữ.`;
    helpDanger = true;
  } else if (fit.short) {
    help = `Hơi ngắn, nên có khoảng ${segment.vi_min_syllables}–${segment.vi_max_syllables} âm tiết.`;
  }

  const rateText = rates
    ? `Nhịp nói: gốc ${formatNumber(rates.source, 1)} · tiếng Việt ${formatNumber(rates.vi, 1)} âm tiết/giây`
    : undefined;

  // Thanh độ dài: thang 1,4 lần số âm tiết tối đa, vùng xanh là khoảng nên có.
  const scale = Math.max(1, segment.vi_max_syllables * 1.4);
  const zoneMin = Math.min(segment.vi_min_syllables, segment.vi_max_syllables);
  const meter = {
    zoneLeft: (zoneMin / scale) * 100,
    zoneWidth: ((segment.vi_max_syllables - zoneMin) / scale) * 100,
    fill: Math.min(100, (length / scale) * 100),
  };

  /** Dòng nghe: nút phát tròn, nhãn ngôn ngữ, thanh âm thanh luôn hiện (dài bằng nhau), nút đóng luôn giữ chỗ. */
  const listenRow = (kind: ListenKind, label: ReactNode, button: ReactNode) => {
    const on = listening?.kind === kind;
    const hasAudio = kind === 'source' || ttsReady || on;
    const total = on
      ? listening.total
      : kind === 'source'
        ? segment.duration
        : (segment.tts?.duration ?? segment.duration);
    const time = on ? listening.time : 0;
    const pct = on && total > 0 ? Math.min(100, (time / total) * 100) : 0;
    return (
      <div className={classes.fieldHead}>
        {button}
        {label}
        <span
          role="group"
          aria-label={`${kind === 'source' ? 'Đoạn gốc' : 'Giọng Việt'} · ${who.name} · ${range}`}
          className={classes.mini}
          data-on={on}
          data-empty={!hasAudio}
        >
          <span
            role="progressbar"
            aria-label="Đã nghe"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(pct)}
            className={classes.miniBar}
          >
            <span style={{ width: `${pct.toFixed(1)}%` }} />
          </span>
          <span className={classes.miniTime}>
            {clock(time)} / {hasAudio ? clock(Math.max(1, Math.round(total))) : '–:––'}
          </span>
          <button
            type="button"
            aria-label="Đóng trình nghe"
            className={classes.miniClose}
            data-hidden={!on}
            tabIndex={on ? 0 : -1}
            onClick={closePlayer}
          >
            <IconClose size={14} />
          </button>
        </span>
      </div>
    );
  };

  return (
    <div className={classes.card} id="cau-dang-sua" aria-labelledby="ed-title" data-playing={playingNow}>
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
        <div className={classes.cardHeadMain}>
          <SpeakerSwitch
            who={who}
            speakers={props.speakers ?? []}
            disabled={locked || !props.onAssignSpeaker || !props.onSplitSpeaker || busy}
            busy={props.speakerBusy ?? false}
            onAssign={(speakerId) => props.onAssignSpeaker?.(speakerId)}
            onSplit={() => props.onSplitSpeaker?.()}
          />
          <span className={classes.cardRange}>{range}</span>
          {playingNow ? (
            <Badge tone="success">
              <span aria-hidden="true" className={classes.badgeDot} data-live="true" />
              Đang phát
            </Badge>
          ) : null}
        </div>
        <div className={classes.cardHeadActions}>
          {!locked ? (
            <>
              <span role="status" className={classes.saveText} data-state={saveState}>
                {saveState === 'saved' ? <IconCheck size={16} strokeWidth={2.8} /> : null}
                {saveState === 'dirty' || saveState === 'saving' ? <Spinner size={15} /> : null}
                {SAVE_TEXT[saveState]}
              </span>
              {!kept && props.onKeepOriginal ? (
                <button
                  type="button"
                  className={classes.headBtn}
                  title={KEEP_ORIGINAL_ACTION_TIP}
                  disabled={busy || keepBusy}
                  aria-busy={keepBusy}
                  onClick={props.onKeepOriginal}
                >
                  {keepBusy ? <Spinner /> : null}
                  {KEEP_ORIGINAL_ACTION}
                </button>
              ) : null}
              <button
                type="button"
                className={classes.headBtn}
                data-icon="true"
                title="Hoàn tác"
                disabled={!undoLabel}
                aria-label={undoLabel ? `Hoàn tác: ${undoLabel}` : 'Hoàn tác (chưa có thay đổi)'}
                onClick={props.onUndo}
              >
                <IconUndo size={18} />
              </button>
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
      </div>
      {props.addressSlot ? (
        <div className={classes.addressRow}>
          <span className={classes.addressLabel}>Xưng hô</span>
          {props.addressSlot}
        </div>
      ) : null}

      {locked ? (
        <div className={classes.cardBody}>
          <div role="status" className={classes.lockLine}>
            <IconLockSmall size={20} />
            <span>{lockText}</span>
          </div>
          <div className={classes.lockedText}>
            <span lang={sourceLang} className={classes.lockedSrc}>
              {segment.text}
            </span>
            {kept ? (
              <span className={classes.badge} data-tone="neutral" data-size="md" style={{ alignSelf: 'flex-start' }}>
                {KEEP_ORIGINAL_CHIP}
              </span>
            ) : (
              <>
                <span className={classes.lockedVi} data-missing={missing}>
                  {missing ? 'Chưa có lời tiếng Việt' : vi}
                </span>
                <span className={`${classes.lockedFit} vd-num`}>{fit.text}</span>
              </>
            )}
          </div>
        </div>
      ) : (
        <div className={classes.cardBody}>
          <div className={classes.field}>
            {listenRow(
              'source',
              <span id="ed-src-label" className={classes.fieldLabel}>
                {sourceLabel}
              </span>,
              <button
                type="button"
                className={classes.listenBtn}
                data-on={sourcePlaying}
                aria-label={sourceLabelBtn}
                title={sourceLabelBtn}
                onClick={() => play('source')}
              >
                <span className={classes.listenIcon}>{sourcePlaying ? <IconPause size={15} /> : <IconPlay size={15} />}</span>
              </button>,
            )}
            <div
              id="ed-src-text"
              lang={sourceLang}
              aria-labelledby="ed-src-label"
              className={classes.sourceText}
              data-clamp={longSource && !sourceOpen}
            >
              {segment.text}
            </div>
            {longSource ? (
              <button
                type="button"
                className={classes.linkBtn}
                aria-expanded={sourceOpen}
                aria-controls="ed-src-text"
                onClick={() => setSourceOpenFor(sourceOpen ? null : segment.id)}
              >
                {sourceOpen ? 'Thu gọn' : 'Xem đủ'}
              </button>
            ) : null}
          </div>

          {kept ? (
            <div className={classes.field}>
              <div className={classes.fieldHead}>
                <span className={classes.fieldLabel}>Tiếng Việt</span>
              </div>
              <div role="note" className={classes.keepBox}>
                <span className={classes.badge} data-tone="neutral" data-size="md">
                  {KEEP_ORIGINAL_CHIP}
                </span>
                <span className={classes.keepHelp}>{KEEP_ORIGINAL_HELP}</span>
                {props.onTranslateLine ? (
                  <button
                    type="button"
                    className={classes.smallBtn}
                    disabled={busy || keepBusy}
                    aria-busy={keepBusy}
                    onClick={props.onTranslateLine}
                  >
                    {keepBusy ? <Spinner /> : null}
                    {TRANSLATE_LINE_ACTION}
                  </button>
                ) : null}
              </div>
            </div>
          ) : (
            <div className={classes.field}>
              {listenRow(
                'tts',
                <label htmlFor="ed-vi" className={classes.fieldLabel}>
                  Tiếng Việt
                </label>,
                <button
                  type="button"
                  className={classes.listenBtn}
                  data-on={ttsPlaying}
                  data-busy={synthPending}
                  aria-label={ttsLabel}
                  title={ttsLabel}
                  aria-busy={synthPending}
                  disabled={synthPending || missing || (busy && !ttsReady)}
                  onClick={onTtsButton}
                >
                  <span className={classes.listenIcon}>
                    {synthPending ? <Spinner /> : ttsPlaying ? <IconPause size={15} /> : <IconPlay size={15} />}
                  </span>
                </button>,
              )}
              <Textarea
                id="ed-vi"
                autosize
                minRows={2}
                value={vi}
                placeholder="Gõ lời tiếng Việt cho câu này"
                error={invalid}
                aria-describedby={rates ? 'ed-vi-fit ed-vi-rate ed-vi-help' : 'ed-vi-fit ed-vi-help'}
                classNames={{ input: classes.viInput }}
                disabled={pending === 'retranslate' || pending === 'shorten' || pending === 'readdress'}
                onChange={(event) => props.onChangeVi(event.currentTarget.value)}
              />
              <div className={classes.meter} aria-hidden="true">
                <span
                  className={classes.meterZone}
                  style={{ left: `${meter.zoneLeft.toFixed(1)}%`, width: `${meter.zoneWidth.toFixed(1)}%` }}
                />
                <span
                  className={classes.meterFill}
                  data-level={missing ? 'missing' : fit.level}
                  style={{ width: `${meter.fill.toFixed(1)}%` }}
                />
              </div>
              <div className={classes.fitLine}>
                <span
                  id="ed-vi-fit"
                  className={classes.badge}
                  data-size="md"
                  data-tone={invalid ? 'danger' : fit.short ? 'warning' : 'success'}
                  title={rateText}
                >
                  <span>
                    {missing ? 'Chưa có lời' : fit.label} · <span className="vd-num">{fit.text}</span>
                  </span>
                </span>
                {rates ? (
                  <span id="ed-vi-rate" className={classes.rate} data-over={fit.over}>
                    Nhịp nói: gốc <span className="vd-num">{formatNumber(rates.source, 1)}</span> · tiếng Việt{' '}
                    <span className="vd-num">{formatNumber(rates.vi, 1)}</span> âm tiết/giây
                  </span>
                ) : null}
                <span id="ed-vi-help" className={classes.help} data-danger={helpDanger}>
                  {help}
                </span>
              </div>
            </div>
          )}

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
                <div key={flag.key} className={classes.flagBox} data-tone={flag.tone}>
                  <div className={classes.flagMain}>
                    <Badge tone={flag.tone}>{flag.label}</Badge>
                    <span className={classes.flagTip}>{flag.tip}</span>
                  </div>
                  {flag.action || flag.action2 ? (
                    <span className={classes.flagActions}>
                      {flag.action ? (
                        <button
                          type="button"
                          className={classes.smallBtn}
                          disabled={
                            (busy && (flag.key === 'missing' || flag.key === 'too_long')) ||
                            (synthPending && (flag.key === 'needs_voice' || flag.key === 'new_voice'))
                          }
                          onClick={() => flagAction(flag.key, 1)}
                        >
                          {flag.action}
                        </button>
                      ) : null}
                      {flag.action2 ? (
                        <button type="button" className={classes.linkBtn} onClick={() => flagAction(flag.key, 2)}>
                          {flag.action2}
                        </button>
                      ) : null}
                    </span>
                  ) : null}
                </div>
              ))}
            </div>
          ) : null}

          {pending === 'retranslate' || pending === 'shorten' || pending === 'readdress' ? (
            <div role="status" className={classes.pendingNote}>
              <Spinner size={18} />
              <span>
                <strong>{PENDING_TEXT[pending]}</strong> · Thường mất dưới 30 giây.
              </span>
            </div>
          ) : null}
          {synthPending ? (
            <div role="status" className={classes.pendingNote}>
              <Spinner size={18} />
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
