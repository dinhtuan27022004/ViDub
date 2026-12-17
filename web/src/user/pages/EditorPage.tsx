import { Button } from '@mantine/core';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';

import { ApiError, conflictCurrent, hasErrorCode } from '@/api/client';
import { latestOutput, outputsQuery, playbackUrl } from '@/api/outputs';
import { jobQuery, segmentsQuery, speakersQuery } from '@/api/queries';
import { applySpeakerEditToCache, assignSegments, splitSegments } from '@/api/speakers';
import { qk } from '@/api/queryKeys';
import {
  approveReview,
  fetchSegment,
  patchSegmentKeepOriginal,
  readShortenResult,
  rerunChangedSegments,
  rerunEstimateQuery,
  retranslateSegment,
  segmentAudioUrl,
  shortenSegment,
  shortenSegments,
  storeSegment,
  synthesizeSegment,
} from '@/api/segments';
import type { ErrorBody, Job, PauseReason, Segment, Task } from '@/api/types';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconArrowRight, IconClose, IconRefresh, IconShrink, IconUsers, IconWarning } from '@/shared/components/icons';
import { LoadingState } from '@/shared/components/LoadingState';
import { Notice } from '@/shared/components/Notice';
import { friendlyError, type FriendlyError } from '@/shared/errors';
import { formatCredits } from '@/shared/format';
import { useJobEvents } from '@/shared/hooks/useJobEvents';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { EDITOR_ADDRESS_PARAM, paths } from '@/shared/routes';

import {
  clock,
  collectIssues,
  editorPhase,
  fitOf,
  flagView,
  isEditable,
  jumpNote,
  needsReview,
  segmentAt,
  segmentNear,
  segmentFlagKeys,
  segmentLabel,
  sourceLang as sourceLangOf,
  sourceLangLabel,
  speakerDirectory,
  speakerOf,
  timelineWindow,
  UNKNOWN_SPEAKER,
  viSyllables,
  type EditorMode,
  type EditorPhase,
  type SegmentIssue,
  type SpeakerInfo,
} from '../components/Editor/editorModel';
import classes from '../components/Editor/Editor.module.css';
import {
  AudioSwitch,
  MediaFrame,
  MuteButton,
  PlayButton,
  SpeakerTag,
  SubtitlesButton,
  TheaterButton,
  TimeCode,
  type AudioChoice,
  type SubtitleView,
} from '../components/Editor/MediaPanel';
import { neighborIndex } from '../components/Editor/editorLayout';
import { IconChevronLeft, IconChevronRight } from '../components/Editor/mediaIcons';
import { SegmentCard, type AutoPlay, type CardMessage, type PendingKind } from '../components/Editor/SegmentCard';
import { SegmentList, type ListVariant, type RowView } from '../components/Editor/SegmentList';
import { speakerEditMessage } from '../components/Editor/speakerEdit';
import type { MixerConfig, MixerSegment } from '../components/Editor/trackMixer';
import {
  dubbedClipKind,
  dubbedSegments,
  isKeptOriginal,
  reviewClipKind,
  subtitleVi,
} from '../components/Editor/keepOriginal';
import { BACKGROUND_TRACK, TrackTimeline } from '../components/Editor/TrackTimeline';
import { usePlayback } from '../components/Editor/usePlayback';
import { cachedSegment, useSegmentDrafts } from '../components/Editor/useSegmentDrafts';
import { useSegmentTasks, type PendingSegmentTask } from '../components/Editor/useSegmentTasks';
import { JobHeader } from '../components/JobHeader';
import { AddressChip } from '../components/Address/AddressChip';
import { affectedSegmentIds, applyAddressEdits, appliedText, type AddressApplied } from '../components/Address/addressApply';
import { AddressMatrixDrawer } from '../components/Address/AddressMatrixDrawer';
import type { PendingEdits } from '../components/Address/addressModel';
import { PageContainer } from '../components/PageContainer';
import { ProcessingDialog } from '../components/ProcessingDialog';
import { EDITOR_REVIEW_PARAM } from '../components/Result/VideoSettings';
import { VideoToolbar } from '../components/VideoToolbar';
import { dubProcessing } from '../components/processing';

/** Một lần Hoàn tác: các câu trả về lời cũ. */
interface UndoEntry {
  label: string;
  segmentId: string;
  changes: { segmentId: string; vi: string }[];
  /** Hoàn tác "Rút gọn giúp tôi cả … câu" thì bỏ luôn lời báo "Đã rút gọn". */
  tag?: 'shortenAll';
}

const UNDO_LIMIT = 20;
/** Lô rút gọn tối đa của API. */
const SHORTEN_BATCH_MAX = 200;

type Banner =
  | { kind: 'incomplete'; serverIds: readonly string[] }
  | { kind: 'shortened'; fixed: number }
  | { kind: 'sent'; warnAt: readonly string[] }
  | { kind: 'rerunSent'; stale: number; credits: number; free: boolean }
  /** Vừa đổi cách xưng hô: máy đang sửa (pending) hoặc đã sửa xong phụ đề các câu liên quan (ADR 1033). */
  | { kind: 'address'; pending: boolean; text: string };

/** Lỗi trong body (job.error, task.error) thành ApiError để dùng friendlyError. */
function errorOf(body: ErrorBody | null | undefined): ApiError | null {
  return body
    ? new ApiError({
        status: 0,
        code: body.code,
        message: body.message,
        details: body.details,
      })
    : null;
}

const CHECKED_KEY = (jobId: string) => `vidub:editor:checked:${jobId}`;

function loadChecked(jobId: string): Set<string> {
  try {
    const raw = window.localStorage.getItem(CHECKED_KEY(jobId));
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : []);
  } catch {
    return new Set();
  }
}

function saveChecked(jobId: string, ids: ReadonlySet<string>): void {
  try {
    window.localStorage.setItem(CHECKED_KEY(jobId), JSON.stringify([...ids]));
  } catch {
    // Trình duyệt chặn lưu trữ: nhãn chỉ ẩn trong lần xem này.
  }
}

/**
 * /jobs/:jobId/editor — Sửa phụ đề (F08, F09, F12, F13, F15, F21, F70, F76): video, dòng thời gian theo nhân vật,
 * danh sách câu ảo, một bố cục Kịch bản hai cột đều nhau (docs/adr/1034): video và dòng thời gian bên trái, kịch
 * bản bên phải; bấm dòng thời gian là mở câu ở thời điểm đó. Lồng tiếng trước, sửa sau (docs/adr/1010): trang là công cụ mở từ ngăn kéo Cài đặt của
 * trang video; nút chính là "Tạo lại video với các thay đổi" (rerun từ tts, chỉ câu đã đổi). ?can-xem-lai chỉ hiện
 * câu máy đánh dấu nên xem lại. Job dừng chờ sửa trước khi lồng giọng (pause_reason) thì nút chính là "Tiếp tục lồng
 * tiếng" (approve).
 */
export function EditorPage() {
  usePageTitle('Sửa phụ đề');
  const { jobId = '' } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const job = useQuery(jobQuery(jobId));
  const ready = job.isSuccess;
  const segmentsQ = useQuery({ ...segmentsQuery(jobId), enabled: ready });
  const speakersQ = useQuery({ ...speakersQuery(jobId), enabled: ready });
  const outputsQ = useQuery({ ...outputsQuery(jobId), enabled: ready });
  const { connection } = useJobEvents(jobId);

  const jobData = job.data;
  const segments = useMemo<readonly Segment[]>(() => segmentsQ.data?.items ?? [], [segmentsQ.data]);

  /* ---------------------------------------------------------------- trạng thái trang */
  const [banner, setBanner] = useState<Banner | null>(null);
  const [pageError, setPageError] = useState<FriendlyError | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [approving, setApproving] = useState(false);
  const [rerunning, setRerunning] = useState(false);
  /** run_no lúc bấm tạo lại video: tới khi job đổi lượt thì coi như đang tạo lại. */
  const [rerunFromRun, setRerunFromRun] = useState<number | null>(null);

  let phase: EditorPhase | null = jobData ? editorPhase(jobData) : null;
  if (jobData && phase === 'review' && banner?.kind === 'sent') phase = 'dubbing';
  if (jobData && phase === 'after' && rerunFromRun !== null && jobData.run_no === rerunFromRun) phase = 'rerendering';
  const mode: EditorMode = phase === 'after' || phase === 'rerendering' ? 'after' : 'review';
  const locked = phase === 'dubbing' || phase === 'rerendering';
  const editable = phase !== null && isEditable(phase);

  const estimate = useQuery({
    ...rerunEstimateQuery(jobId),
    enabled: phase === 'after' && jobData?.outputs_stale === true,
  });

  /* ---------------------------------------------------------------- nhân vật */
  const directory = useMemo(() => speakerDirectory(speakersQ.data?.items ?? []), [speakersQ.data]);
  const trackSpeakers = useMemo<SpeakerInfo[]>(() => {
    const list = [...directory.values()];
    if (segments.some((s) => s.speaker === null || !directory.has(s.speaker))) list.push(UNKNOWN_SPEAKER);
    return list;
  }, [directory, segments]);

  /* ---------------------------------------------------------------- lựa chọn, nghe, tắt track */
  const [userSelected, setUserSelected] = useState<string | null | undefined>(undefined);
  const [subsOn, setSubsOn] = useState(true);
  const [muted, setMuted] = useState(false);
  const [audio, setAudio] = useState<AudioChoice>('vi');
  const [mutedTracks, setMutedTracks] = useState<ReadonlySet<string>>(() => new Set());
  const [wide, setWide] = useState(false);
  /** Chế độ phóng to khung phim: lớp phủ tối toàn màn hình, vẫn sửa phụ đề ở cột phải. */
  const [theater, setTheater] = useState(false);
  /** Ngăn kéo Cách xưng hô (docs/adr/1009); ?xung-ho mở sẵn (liên kết cũ /jobs/:jobId/address chuyển về đây). */
  const [searchParams, setSearchParams] = useSearchParams();
  const [addressOpen, setAddressOpen] = useState(() => searchParams.has(EDITOR_ADDRESS_PARAM));
  /** Chỉ hiện câu máy đánh dấu nên xem lại (?can-xem-lai, mở từ trang video). */
  const reviewOnly = searchParams.has(EDITOR_REVIEW_PARAM);
  const setReviewOnly = useCallback(
    (on: boolean) => {
      const next = new URLSearchParams(searchParams);
      if (on) next.set(EDITOR_REVIEW_PARAM, '1');
      else next.delete(EDITOR_REVIEW_PARAM);
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams],
  );
  const closeAddress = useCallback(() => {
    setAddressOpen(false);
    if (searchParams.has(EDITOR_ADDRESS_PARAM)) {
      const next = new URLSearchParams(searchParams);
      next.delete(EDITOR_ADDRESS_PARAM);
      setSearchParams(next, { replace: true });
    }
  }, [searchParams, setSearchParams]);
  const [checked, setChecked] = useState<ReadonlySet<string>>(() => loadChecked(jobId));
  const [freshVoices, setFreshVoices] = useState<ReadonlySet<string>>(() => new Set());
  const [messages, setMessages] = useState<Readonly<Record<string, CardMessage>>>({});
  const [history, setHistory] = useState<readonly UndoEntry[]>([]);
  const lastBurstRef = useRef<string | null>(null);
  const [autoPlay, setAutoPlay] = useState<AutoPlay | null>(null);

  const drafts = useSegmentDrafts(jobId);
  const { viOf, hasDraft } = drafts;

  // Đang lọc câu nên xem lại: mặc định mở câu đầu trong danh sách đã lọc, không phải câu đầu của video.
  const firstListed = reviewOnly ? segments.find(needsReview) : segments[0];
  const selectedId = userSelected === undefined ? (firstListed?.id ?? null) : userSelected;
  const selected = selectedId ? (segments.find((s) => s.id === selectedId) ?? null) : null;

  const setMessage = useCallback((segmentId: string, message: CardMessage | null) => {
    setMessages((old) => {
      if (message) return { ...old, [segmentId]: message };
      return Object.fromEntries(Object.entries(old).filter(([id]) => id !== segmentId));
    });
  }, []);

  const pushHistory = useCallback((entry: UndoEntry) => {
    setHistory((old) => [...old, entry].slice(-UNDO_LIMIT));
  }, []);

  /* ---------------------------------------------------------------- trình phát */
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const latestVideo = latestOutput(outputsQ.data, 'video');
  const background = latestOutput(outputsQ.data, 'background');
  const useDubbed = mode === 'after' && audio === 'vi' && latestVideo !== null;
  // Trình phát dùng bản xem trước 480p khi đã có (preview, source_preview), không thì file đầy đủ.
  const videoSrc = !jobData
    ? null
    : useDubbed
      ? playbackUrl(outputsQ.data, jobId, 'video')
      : jobData.has_video || outputsQ.data
        ? playbackUrl(outputsQ.data, jobId, 'source')
        : null;

  const segmentsBySpeaker = useMemo(() => {
    const map = new Map<string, MixerSegment[]>();
    for (const segment of segments) {
      const key = segment.speaker && directory.has(segment.speaker) ? segment.speaker : UNKNOWN_SPEAKER.id;
      const list = map.get(key) ?? [];
      list.push(segment);
      map.set(key, list);
    }
    return map;
  }, [segments, directory]);

  const segmentById = useMemo(() => new Map(segments.map((s) => [s.id, s])), [segments]);
  // Lúc duyệt chưa có video lồng tiếng: nghe "Tiếng Việt" thì trình trộn phát giọng Việt từng câu (đã lồng sẵn,
  // ADR 1007) trên Âm thanh nền thay cho tiếng của video gốc.
  const previewVi = mode === 'review' && audio === 'vi';
  const mixerEnabled = mutedTracks.size > 0 || previewVi;
  const mixerConfig = useMemo<MixerConfig>(() => {
    const mutedSpeakers = new Set([...mutedTracks].filter((id) => id !== BACKGROUND_TRACK));
    return {
      enabled: mixerEnabled,
      backgroundUrl: background?.url ?? null,
      backgroundMuted: mutedTracks.has(BACKGROUND_TRACK),
      mutedSpeakers,
      segmentsBySpeaker,
      // Video lồng tiếng: câu giữ tiếng gốc (ADR 0997) phát stem giọng gốc theo thời điểm như video gốc. Giọng Việt
      // chỉ phát từ đầu câu.
      clipFollowsTimeline: useDubbed
        ? (item) => isKeptOriginal(segmentById.get(item.id))
        : previewVi
          ? (item) => reviewClipKind(segmentById.get(item.id)) !== 'tts'
          : true,
      clipUrl: (item) => {
        if (previewVi) {
          const segment = segmentById.get(item.id);
          const kind = reviewClipKind(segment);
          if (kind === 'tts' && segment) return segmentAudioUrl(jobId, item.id, 'tts', segment.version);
          return kind === 'vocals' ? segmentAudioUrl(jobId, item.id, 'vocals') : null;
        }
        if (!useDubbed) return segmentAudioUrl(jobId, item.id, 'vocals');
        const segment = segmentById.get(item.id);
        const kind = dubbedClipKind(segment);
        if (kind === 'vocals') return segmentAudioUrl(jobId, item.id, 'vocals');
        return kind === 'tts' && segment ? segmentAudioUrl(jobId, item.id, 'tts', segment.version) : null;
      },
      muted,
    };
  }, [mixerEnabled, mutedTracks, background, segmentsBySpeaker, useDubbed, previewVi, jobId, segmentById, muted]);

  const playback = usePlayback(videoRef, 0, mixerConfig);
  const { t, playing } = playback;
  const playingSegment = playing ? segmentAt(segments, t) : null;

  const pick = useCallback(
    (segment: Segment) => {
      setUserSelected(segment.id);
      lastBurstRef.current = null;
      playback.seek(segment.start);
    },
    [playback],
  );

  const studioRef = useRef<HTMLDivElement | null>(null);

  /**
   * Bấm trên dòng thời gian khi trang xếp một cột (màn hẹp, dòng thời gian mở rộng): danh sách nằm dưới màn hình nên
   * cuộn tới để thấy ngay câu vừa mở. Hai cột thì danh sách đã ở cạnh, không cuộn trang.
   */
  const revealList = useCallback(() => {
    const list = studioRef.current?.querySelector<HTMLElement>('section[aria-label="Phụ đề tiếng Việt"]');
    if (!list) return;
    const box = list.getBoundingClientRect();
    if (box.top > window.innerHeight - 160 || box.bottom < 80) list.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, []);

  /** Bấm một câu trên dòng thời gian. */
  const pickOnTimeline = useCallback(
    (segment: Segment) => {
      pick(segment);
      revealList();
    },
    [pick, revealList],
  );

  /** Bấm chỗ trống trên dòng thời gian: mở câu ở thời điểm đó (hoặc câu gần nhất) và tua video tới đúng chỗ bấm. */
  const pickAt = useCallback(
    (time: number) => {
      const segment = segmentNear(segments, time);
      if (!segment) {
        playback.seek(time);
        return;
      }
      setUserSelected(segment.id);
      lastBurstRef.current = null;
      playback.seek(time >= segment.start && time < segment.end ? time : segment.start);
      revealList();
    },
    [playback, revealList, segments],
  );

  /** Mở câu trước (-1) hoặc câu sau (1) câu đang chọn. */
  const stepSegment = useCallback(
    (step: -1 | 1) => {
      const current = selectedId ? segments.findIndex((s) => s.id === selectedId) : -1;
      const index = neighborIndex(segments.length, current, step);
      const target = index === null ? undefined : segments[index];
      if (target) pick(target);
    },
    [pick, segments, selectedId],
  );

  // Alt + ↑ / ↓: đổi sang câu trước / câu sau, kể cả khi đang gõ trong ô lời tiếng Việt.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!event.altKey || event.ctrlKey || event.metaKey || event.defaultPrevented) return;
      if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
      event.preventDefault();
      stepSegment(event.key === 'ArrowUp' ? -1 : 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [stepSegment]);

  /* ---------------------------------------------------------------- task lẻ */
  const finishTask = useCallback(
    (entry: PendingSegmentTask, task: Task) => {
      const ids = entry.segmentIds;
      // Đọc lại câu phòng khi luồng SSE bị gián đoạn (segment.updated chưa tới).
      if (entry.kind === 'readdress') {
        void client.invalidateQueries({
          queryKey: qk.jobs.segmentLists(jobId),
        });
        if (task.status === 'failed') {
          setBanner(null);
          setPageError({
            title: 'Chưa sửa được phụ đề theo cách xưng hô mới',
            text: friendlyError(errorOf(task.error)).text,
          });
        } else {
          setBanner({
            kind: 'address',
            pending: false,
            text: `Đã sửa ${ids.length} câu theo cách xưng hô mới. Câu nào máy chưa đổi được sẽ có nhãn “Cần kiểm tra”.`,
          });
        }
        return;
      }
      if (entry.kind === 'shorten_batch' && connection !== 'open') {
        void client.invalidateQueries({
          queryKey: qk.jobs.segmentLists(jobId),
        });
      } else if (entry.kind !== 'shorten_batch') {
        for (const id of ids) {
          fetchSegment(jobId, id)
            .then((segment) => storeSegment(client, jobId, segment))
            .catch(() => undefined);
        }
      }
      const segment = ids[0] ? segmentById.get(ids[0]) : undefined;
      const label = segment ? segmentLabel(segment) : 'câu này';
      const failure = friendlyError(errorOf(task.error));

      if (entry.kind === 'retranslate' && segment) {
        if (task.status === 'failed') {
          setMessage(segment.id, {
            tone: 'danger',
            text: `Chưa dịch được câu này. ${failure.text}`,
          });
          return;
        }
        const vi = typeof task.result?.vi === 'string' ? task.result.vi : '';
        pushHistory({ label: `dịch ${label}`, segmentId: segment.id, changes: [{ segmentId: segment.id, vi: entry.previous[segment.id] ?? '' }] });
        const fit = fitOf(viSyllables(vi), segment);
        setMessage(
          segment.id,
          fit.over
            ? { tone: 'warning', text: `Đã có bản dịch mới nhưng vẫn hơi dài (${fit.text}). Bạn bấm “Rút gọn giúp tôi” nhé.` }
            : fit.short
              ? { tone: 'success', text: `Đã có bản dịch mới (${fit.text}), hơi ngắn so với thời gian nhân vật nói. Bạn nghe thử, hoặc bấm “Hoàn tác” nếu chưa ưng.` }
              : { tone: 'success', text: `Đã có bản dịch mới, vừa khít ${fit.text}. Bạn nghe thử, hoặc bấm “Hoàn tác” nếu chưa ưng.` },
        );
        return;
      }

      if (entry.kind === 'shorten' && segment) {
        const item = readShortenResult(task.result).items.find((i) => i.segment_id === segment.id);
        if (task.status === 'failed' || !item || item.vi === item.previous_vi) {
          setMessage(segment.id, {
            tone: 'warning',
            text:
              task.status === 'failed'
                ? `Chưa rút gọn được câu này. ${failure.text}`
                : 'Chưa tìm được cách nói ngắn hơn cho câu này. Bạn thử bỏ bớt vài chữ trong lời tiếng Việt.',
          });
          return;
        }
        pushHistory({
          label: `rút gọn ${label}`,
          segmentId: segment.id,
          changes: [
            {
              segmentId: segment.id,
              vi: item.previous_vi || (entry.previous[segment.id] ?? ''),
            },
          ],
        });
        const fit = fitOf(viSyllables(item.vi), segment);
        setMessage(
          segment.id,
          item.still_too_long || fit.over
            ? {
                tone: 'warning',
                text: `Đã rút gọn nhưng vẫn hơi dài (${fit.text}). Bạn bỏ bớt vài chữ nhé.`,
              }
            : {
                tone: 'success',
                text: `Đã rút gọn: ${fit.text}, ${fit.short ? 'hơi ngắn so với thời gian nhân vật nói' : 'vừa khít'}. Bạn nghe thử, hoặc bấm “Hoàn tác” nếu chưa ưng.`,
              },
        );
        return;
      }

      if (entry.kind === 'shorten_batch') {
        if (task.status === 'failed') {
          setPageError({
            title: 'Chưa rút gọn được các câu hơi dài',
            text: failure.text,
          });
          return;
        }
        const result = readShortenResult(task.result);
        const changed = result.items.filter((i) => i.vi !== i.previous_vi);
        if (changed.length > 0) {
          const first = changed[0];
          pushHistory({
            label: `rút gọn ${changed.length} câu`,
            segmentId: first?.segment_id ?? ids[0] ?? '',
            changes: changed.map((i) => ({
              segmentId: i.segment_id,
              vi: i.previous_vi || (entry.previous[i.segment_id] ?? ''),
            })),
            tag: 'shortenAll',
          });
        }
        setBanner({
          kind: 'shortened',
          fixed: changed.filter((i) => !i.still_too_long).length,
        });
        return;
      }

      if (entry.kind === 'synthesize' && segment) {
        if (task.status === 'failed') {
          setMessage(segment.id, {
            tone: 'danger',
            text: `Chưa tạo được giọng Việt cho câu này. ${failure.text}`,
          });
          return;
        }
        if (mode === 'after') setFreshVoices((old) => new Set(old).add(segment.id));
        setAutoPlay({ segmentId: segment.id, token: Date.now() });
        setMessage(segment.id, {
          tone: 'success',
          text:
            mode === 'after'
              ? 'Đã có giọng mới · video đổi sau khi tạo lại.'
              : 'Đã tạo giọng nghe thử.',
        });
      }
    },
    [client, connection, jobId, mode, pushHistory, segmentById, setMessage],
  );

  const tasks = useSegmentTasks(finishTask);

  const runTask = useCallback(
    async (segment: Segment, kind: PendingKind) => {
      if (tasks.pendingFor(segment.id)) return;
      lastBurstRef.current = null;
      setMessage(segment.id, null);
      if (hasDraft(segment.id) && !(await drafts.saveNow(segment.id))) return;
      const previous = viOf(segment) ?? '';
      try {
        const accepted =
          kind === 'retranslate'
            ? await retranslateSegment(jobId, segment.id)
            : kind === 'shorten'
              ? await shortenSegment(jobId, segment.id)
              : await synthesizeSegment(jobId, segment.id);
        tasks.track(
          {
            taskId: accepted.task_id,
            kind,
            segmentIds: [segment.id],
            previous: { [segment.id]: previous },
          },
          accepted,
        );
      } catch (error) {
        setMessage(segment.id, {
          tone: 'danger',
          text: `${friendlyError(error).title}. ${friendlyError(error).text}`,
        });
      }
    },
    [drafts, hasDraft, jobId, setMessage, tasks, viOf],
  );

  /* ---------------------------------------------------------------- đổi người nói của câu (ADR 1005) */
  const [speakerBusy, setSpeakerBusy] = useState<ReadonlySet<string>>(() => new Set());

  /** target: id nhân vật có sẵn (assign) hoặc null để tách câu thành nhân vật mới (split). Lưu bản nháp lời Việt trước. */
  const changeSpeaker = useCallback(
    async (segment: Segment, target: string | null) => {
      if (speakerBusy.has(segment.id) || tasks.pendingFor(segment.id)) return;
      lastBurstRef.current = null;
      setMessage(segment.id, null);
      if (hasDraft(segment.id) && !(await drafts.saveNow(segment.id))) return;
      setSpeakerBusy((old) => new Set(old).add(segment.id));
      const names = new Map([...directory.values()].map((info) => [info.id, info.name]));
      try {
        const result = target
          ? await assignSegments(jobId, target, [segment.id])
          : await splitSegments(jobId, [segment.id]);
        applySpeakerEditToCache(client, jobId, result);
        const created = result.speaker;
        setMessage(segment.id, {
          tone: 'success',
          text: speakerEditMessage({
            kind: target ? 'assign' : 'split',
            name: created.name.trim() || created.label,
            removedNames: result.removed_ids.map((id) => names.get(id) ?? id),
            missingSample: (created.ref?.duration ?? 0) <= 0 && created.voice_mode !== 'voice',
            hadVi: (viOf(segment) ?? '').trim() !== '' && !isKeptOriginal(segment),
            after: mode === 'after',
          }),
        });
      } catch (error) {
        setMessage(segment.id, {
          tone: 'danger',
          text: `${friendlyError(error).title}. ${friendlyError(error).text}`,
        });
      } finally {
        setSpeakerBusy((old) => {
          const next = new Set(old);
          next.delete(segment.id);
          return next;
        });
      }
    },
    [client, directory, drafts, hasDraft, jobId, mode, setMessage, speakerBusy, tasks, viOf],
  );

  /* ---------------------------------------------------------------- giữ tiếng gốc (ADR 0997) */
  const [keepBusy, setKeepBusy] = useState<ReadonlySet<string>>(() => new Set());

  /** PATCH keep_original; lệch version thì gửi lại một lần với version trên máy chủ. Trả câu đã lưu hoặc null. */
  const setKeepOriginal = useCallback(
    async (segment: Segment, keep: boolean): Promise<Segment | null> => {
      if (keepBusy.has(segment.id) || tasks.pendingFor(segment.id)) return null;
      lastBurstRef.current = null;
      setMessage(segment.id, null);
      const previous = viOf(segment) ?? '';
      if (keep) drafts.discard(segment.id);
      else if (hasDraft(segment.id) && !(await drafts.saveNow(segment.id))) return null;
      setKeepBusy((old) => new Set(old).add(segment.id));
      try {
        const current = cachedSegment(client, jobId, segment.id) ?? segment;
        let saved: Segment;
        try {
          saved = await patchSegmentKeepOriginal(jobId, segment.id, keep, current.version);
        } catch (error) {
          const server = conflictCurrent<Segment>(error);
          if (!server) throw error;
          saved = await patchSegmentKeepOriginal(jobId, segment.id, keep, server.version);
        }
        storeSegment(client, jobId, saved);
        void client.invalidateQueries({
          queryKey: qk.jobs.detail(jobId),
          exact: true,
        });
        if (keep) {
          pushHistory({
            label: `giữ tiếng gốc ${segmentLabel(segment)}`,
            segmentId: segment.id,
            changes: [{ segmentId: segment.id, vi: previous }],
          });
          setMessage(segment.id, {
            tone: 'success',
            text:
              mode === 'after'
                ? 'Đã giữ tiếng gốc cho câu này. Video chỉ đổi sau khi bạn bấm “Tạo lại video với các thay đổi”.'
                : 'Đã giữ tiếng gốc cho câu này: câu không được lồng tiếng, video phát giọng gốc của diễn viên.',
          });
        }
        return saved;
      } catch (error) {
        setMessage(segment.id, {
          tone: 'danger',
          text: `${friendlyError(error).title}. ${friendlyError(error).text}`,
        });
        return null;
      } finally {
        setKeepBusy((old) => {
          const next = new Set(old);
          next.delete(segment.id);
          return next;
        });
      }
    },
    [client, drafts, hasDraft, jobId, keepBusy, mode, pushHistory, setMessage, tasks, viOf],
  );

  /** "Dịch câu này": bỏ giữ tiếng gốc rồi dịch lại câu như “Dịch giúp tôi”. */
  const translateLine = useCallback(
    async (segment: Segment) => {
      const saved = await setKeepOriginal(segment, false);
      if (saved) await runTask(saved, 'retranslate');
    },
    [runTask, setKeepOriginal],
  );

  /* ---------------------------------------------------------------- vấn đề của cả video */
  // Câu giữ tiếng gốc không cần lời tiếng Việt.
  const issues = useMemo(() => collectIssues(dubbedSegments(segments), viOf), [segments, viOf]);
  const batchPending = tasks.pending.find((p) => p.kind === 'shorten_batch');

  const shortenAll = useCallback(async () => {
    const targets = issues.tooLong.slice(0, SHORTEN_BATCH_MAX).map((i) => i.segment);
    if (targets.length === 0 || batchPending) return;
    lastBurstRef.current = null;
    if (!(await drafts.flushAll())) {
      setPageError({
        title: 'Chưa lưu được một số câu',
        text: 'Bạn kiểm tra kết nối mạng rồi thử lại nhé.',
      });
      return;
    }
    try {
      const accepted = await shortenSegments(
        jobId,
        targets.map((s) => s.id),
      );
      tasks.track(
        {
          taskId: accepted.task_id,
          kind: 'shorten_batch',
          segmentIds: accepted.segment_ids,
          previous: Object.fromEntries(targets.map((s) => [s.id, viOf(s) ?? ''])),
        },
        { ...accepted, segment_id: null },
      );
    } catch (error) {
      setPageError(friendlyError(error));
    }
  }, [batchPending, drafts, issues.tooLong, jobId, tasks, viOf]);

  /* ---------------------------------------------------------------- cách xưng hô (ADR 1033) */
  const [addressBusy, setAddressBusy] = useState(false);
  const addressPending = tasks.pending.some((p) => p.kind === 'readdress');
  /** Lưu và áp dụng ngay chỗ sửa xưng hô; máy sửa phụ đề các câu liên quan. Trả false khi chưa áp dụng được. */
  const applyAddress = useCallback(
    async (edits: PendingEdits, ids?: readonly string[]): Promise<AddressApplied | null> => {
      setPageError(null);
      if (!(await drafts.flushAll())) {
        setPageError({
          title: 'Chưa lưu được một số câu',
          text: 'Bạn kiểm tra kết nối mạng rồi thử lại nhé.',
        });
        return null;
      }
      const targets = ids ?? affectedSegmentIds(segments, edits);
      setAddressBusy(true);
      try {
        const applied = await applyAddressEdits(client, jobId, edits);
        if (applied.taskId) {
          tasks.track(
            {
              taskId: applied.taskId,
              kind: 'readdress',
              segmentIds: targets,
              previous: Object.fromEntries(
                targets.flatMap((id) => {
                  const segment = segmentById.get(id);
                  return segment ? [[id, viOf(segment) ?? '']] : [];
                }),
              ),
            },
            {
              task_id: applied.taskId,
              action: 'retranslate',
              status: 'queued',
            },
          );
        }
        setBanner({
          kind: 'address',
          pending: applied.taskId !== null,
          text: appliedText(applied),
        });
        return applied;
      } catch (error) {
        if (hasErrorCode(error, 'VERSION_CONFLICT')) {
          void client.invalidateQueries({
            queryKey: qk.jobs.addressMatrix(jobId),
          });
          setPageError({
            title: 'Cách xưng hô vừa được thay đổi ở nơi khác',
            text: 'Bảng đã được tải lại, bạn chọn lại rồi bấm “Đổi xưng hô” nhé.',
          });
        } else if (hasErrorCode(error, 'TASK_ALREADY_PENDING')) {
          setPageError({
            title: 'Máy đang sửa phụ đề theo lần đổi trước',
            text: 'Bạn đợi xong (thường dưới một phút) rồi đổi tiếp nhé.',
          });
        } else {
          setPageError(friendlyError(error));
        }
        return null;
      } finally {
        setAddressBusy(false);
      }
    },
    [client, drafts, jobId, segmentById, segments, tasks, viOf],
  );

  /* ---------------------------------------------------------------- sửa lời, hoàn tác */
  const changeVi = useCallback(
    (segment: Segment, text: string) => {
      if (lastBurstRef.current !== segment.id) {
        lastBurstRef.current = segment.id;
        pushHistory({
          label: `sửa lời ${segmentLabel(segment)}`,
          segmentId: segment.id,
          changes: [{ segmentId: segment.id, vi: viOf(segment) ?? '' }],
        });
      }
      setMessage(segment.id, null);
      drafts.setVi(segment.id, text);
    },
    [drafts, pushHistory, setMessage, viOf],
  );

  const undo = useCallback(() => {
    const entry = history[history.length - 1];
    if (!entry) return;
    lastBurstRef.current = null;
    setHistory((old) => old.slice(0, -1));
    for (const change of entry.changes) void drafts.saveNow(change.segmentId, change.vi);
    if (entry.tag === 'shortenAll' && banner?.kind === 'shortened') setBanner(null);
    const target = segmentById.get(entry.segmentId);
    if (target) {
      setUserSelected(target.id);
      playback.seek(target.start);
    }
    setMessage(entry.segmentId, {
      tone: 'info',
      text: `Đã hoàn tác: ${entry.label}.`,
    });
  }, [banner, drafts, history, playback, segmentById, setMessage]);

  const markChecked = useCallback(
    (segment: Segment) => {
      setChecked((old) => {
        const next = new Set(old).add(segment.id);
        saveChecked(jobId, next);
        return next;
      });
      setMessage(segment.id, {
        tone: 'success',
        text: 'Đã ghi nhận: bạn đã kiểm tra câu này.',
      });
    },
    [jobId, setMessage],
  );

  /* ---------------------------------------------------------------- Tiếp tục, Tạo lại video */
  const approve = useCallback(async () => {
    if (phase !== 'review' || approving) return;
    setPageError(null);
    setApproving(true);
    try {
      if (!(await drafts.flushAll())) {
        setPageError({
          title: 'Chưa lưu được một số câu',
          text: 'Bạn kiểm tra kết nối mạng rồi bấm Tiếp tục lần nữa nhé.',
        });
        return;
      }
      const res = await approveReview(jobId);
      const warnAt = res.warnings
        .filter((w) => w.code === 'VI_TOO_LONG' && typeof w.segment_id === 'string')
        .map((w) => segmentById.get(w.segment_id ?? ''))
        .filter((s): s is Segment => s !== undefined)
        .map((s) => clock(s.start));
      setBanner({ kind: 'sent', warnAt });
      client.setQueryData<Job>(qk.jobs.detail(jobId), (old) =>
        old
          ? {
              ...old,
              status: 'queued',
              current_stage: null,
              pause_reason: null,
            }
          : old,
      );
      void client.invalidateQueries({
        queryKey: qk.jobs.detail(jobId),
        exact: true,
      });
      setDialogOpen(true);
    } catch (error) {
      if (hasErrorCode(error, 'REVIEW_INCOMPLETE')) {
        const ids = error.details.segments_missing_vi;
        const serverIds = Array.isArray(ids) ? ids.filter((x): x is string => typeof x === 'string') : [];
        if (serverIds.length > 0) {
          setBanner({ kind: 'incomplete', serverIds });
          return;
        }
      }
      setPageError(friendlyError(error));
    } finally {
      setApproving(false);
    }
  }, [approving, client, drafts, jobId, phase, segmentById]);

  const staleCount = useMemo(() => segments.filter((s) => s.tts?.stale === true).length, [segments]);
  const canRerun = phase === 'after' && (jobData?.outputs_stale === true || staleCount > 0 || drafts.pendingCount > 0);

  const rerun = useCallback(async () => {
    if (!jobData || phase !== 'after' || rerunning) return;
    setPageError(null);
    setRerunning(true);
    try {
      if (!(await drafts.flushAll())) {
        setPageError({
          title: 'Chưa lưu được một số câu',
          text: 'Bạn kiểm tra kết nối mạng rồi thử lại nhé.',
        });
        return;
      }
      const expected = estimate.data?.credits ?? null;
      const res = await rerunChangedSegments(jobId, expected);
      const credits = res.billing?.credits ?? expected ?? 0;
      setRerunFromRun(jobData.run_no);
      setBanner({
        kind: 'rerunSent',
        stale: res.stale_segments,
        credits,
        free: credits === 0,
      });
      void client.invalidateQueries({
        queryKey: qk.jobs.detail(jobId),
        exact: true,
      });
      void client.invalidateQueries({ queryKey: qk.credits.balance() });
    } catch (error) {
      setPageError(friendlyError(error));
    } finally {
      setRerunning(false);
    }
  }, [client, drafts, estimate.data, jobData, jobId, phase, rerunning]);

  // Phóng to khung phim: Esc thoát, trang phía sau không cuộn theo.
  useEffect(() => {
    if (!theater) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.defaultPrevented) setTheater(false);
    };
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', onKey);
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener('keydown', onKey);
    };
  }, [theater]);

  /* ---------------------------------------------------------------- hiển thị */
  if (job.isError) {
    return (
      <PageContainer>
        <ErrorState error={job.error} onRetry={() => void job.refetch()} />
      </PageContainer>
    );
  }

  const action = jobData && phase ? headerAction(phase, jobData, {
    approving,
    rerunning,
    canRerun,
    cost: estimate.data ? (estimate.data.free || estimate.data.credits === 0 ? 'Miễn phí' : formatCredits(estimate.data.credits)) : null,
    onApprove: () => void approve(),
    onRerun: () => void rerun(),
  }) : null;

  const header = (
    <JobHeader
      title={jobData?.title ?? ''}
      journey={
        <VideoToolbar
          jobId={jobId}
          tool="Sửa phụ đề"
          hint="Sửa lời Việt, nghe thử giọng mới. Câu đã sửa được đọc lại khi bạn tạo lại video."
          action={action}
        />
      }
    />
  );

  if (!jobData || !phase) {
    return (
      <>
        {header}
        <PageContainer>
          <LoadingState />
        </PageContainer>
      </>
    );
  }

  const lang = sourceLangOf(jobData);
  const langLabel = sourceLangLabel(lang);
  const duration = jobData.input.duration ?? segments[segments.length - 1]?.end ?? 0;
  const view = timelineWindow(t, duration);

  const missingNow: SegmentIssue[] = issues.missing;
  const listSegments = reviewOnly ? segments.filter(needsReview) : segments;
  const jumpTo = (segment: Segment) => pick(segment);

  // Phụ đề trên khung: khi phát theo đầu đọc, khi dừng theo câu đang mở nếu câu đó phủ thời điểm hiện tại.
  const selCovers = selected !== null && selected.start <= t + 1e-6 && t < selected.end - 1e-6;
  const subRow = playing ? playingSegment : selCovers ? selected : segmentAt(segments, t);
  const viFirst = mode === 'review' || audio === 'vi';
  const subtitle: SubtitleView | null = subRow
    ? {
        who: speakerOf(directory, subRow.speaker).name,
        palette: speakerOf(directory, subRow.speaker).palette,
        start: subRow.start,
        orig: subRow.text,
        origLang: lang,
        vi: subtitleVi(subRow, viOf(subRow)),
        viFirst,
      }
    : null;

  const flagContext = (segment: Segment) => ({
    vi: viOf(segment),
    mode,
    checked: checked.has(segment.id),
    freshVoice: freshVoices.has(segment.id),
    dirty: hasDraft(segment.id),
    speakers: directory,
  });

  const rowView = (segment: Segment): RowView => {
    const ctx = flagContext(segment);
    const kept = isKeptOriginal(segment);
    return {
      who: speakerOf(directory, segment.speaker),
      vi: ctx.vi,
      chips: kept ? [] : segmentFlagKeys(segment, ctx).map((key) => flagView(key, segment, ctx)),
      kept,
    };
  };

  const lockText =
    phase === 'rerendering'
      ? 'Video đang được tạo lại nên tạm thời chưa sửa được. Khi xong, bạn vẫn sửa tiếp được.'
      : 'Video đang được lồng tiếng nên tạm thời chưa sửa được. Khi xong, bạn vẫn sửa được và tạo lại video miễn phí.';

  const renderOpen = (segment: Segment) => {
    const ctx = flagContext(segment);
    const who = speakerOf(directory, segment.speaker);
    const pending = tasks.pendingFor(segment.id);
    const pendingKind: PendingKind | null = pending
      ? pending.kind === 'shorten_batch'
        ? 'shorten'
        : pending.kind
      : null;
    const addressSlot = jobData.address_matrix ? (
      <AddressChip
        jobId={jobId}
        segment={segment}
        segments={segments}
        nameOf={(id) => speakerOf(directory, id).name}
        disabled={locked || !editable}
        busy={addressBusy || addressPending}
        onApply={async (edits) => (await applyAddress(edits)) !== null}
      />
    ) : null;
    const lastUndo = history[history.length - 1];
    const kept = isKeptOriginal(segment);
    return (
      <SegmentCard
        jobId={jobId}
        segment={segment}
        who={who}
        vi={ctx.vi ?? ''}
        sourceLang={lang}
        sourceLabel={langLabel}
        locked={locked || !editable}
        lockText={locked ? lockText : 'Phụ đề chưa sửa được lúc này.'}
        saveState={drafts.saveState(segment.id)}
        flags={kept ? [] : segmentFlagKeys(segment, ctx).map((key) => flagView(key, segment, ctx))}
        pending={pendingKind}
        message={messages[segment.id] ?? null}
        undoLabel={lastUndo ? lastUndo.label : null}
        autoPlay={autoPlay}
        playingNow={playingSegment?.id === segment.id}
        onChangeVi={(text) => changeVi(segment, text)}
        onCollapse={() => setUserSelected(null)}
        onUndo={undo}
        onRetranslate={() => void runTask(segment, 'retranslate')}
        onShorten={() => void runTask(segment, 'shorten')}
        onSynthesize={() => void runTask(segment, 'synthesize')}
        onMarkChecked={() => markChecked(segment)}
        onRetrySave={() => void drafts.saveNow(segment.id)}
        onKeepMine={() => void drafts.saveNow(segment.id)}
        onUseServer={() => drafts.discard(segment.id)}
        kept={kept}
        keepBusy={keepBusy.has(segment.id)}
        onKeepOriginal={() => void setKeepOriginal(segment, true)}
        onTranslateLine={() => void translateLine(segment)}
        speakers={[...directory.values()]}
        speakerBusy={speakerBusy.has(segment.id)}
        onAssignSpeaker={(speakerId) => void changeSpeaker(segment, speakerId)}
        onSplitSpeaker={() => void changeSpeaker(segment, null)}
        addressSlot={addressSlot}
      />
    );
  };

  const jumps = (list: readonly SegmentIssue[], prefix = '') => (
    <div className={classes.jumps}>
      {list.slice(0, 12).map((issue) => (
        <button key={issue.segment.id} type="button" className={classes.jump} onClick={() => jumpTo(issue.segment)}>
          {prefix}
          {clock(issue.segment.start)} · {speakerOf(directory, issue.segment.speaker).name}
          <span className={classes.jumpNote}>{jumpNote(issue)}</span>
        </button>
      ))}
    </div>
  );

  const closeButton = (onClick: () => void) => (
    <button type="button" aria-label="Đóng thông báo" className={classes.closeBtn} onClick={onClick}>
      <IconClose size={18} />
    </button>
  );

  const notices: ReactNode[] = [];
  if (pageError) {
    notices.push(
      <Notice key="error" tone="danger" role="alert" title={pageError.title} actions={closeButton(() => setPageError(null))}>
        {pageError.text}
        {pageError.title === 'Bạn chưa đủ credit' ? (
          <>
            {' '}
            <Link to={paths.credits}>Nạp thêm credit</Link>
          </>
        ) : null}
      </Notice>,
    );
  }
  if (banner?.kind === 'incomplete' && missingNow.length > 0 && !locked) {
    notices.push(
      <Notice
        key="incomplete"
        tone="danger"
        role="alert"
        title={`Còn ${missingNow.length} câu chưa có lời tiếng Việt`}
        actions={closeButton(() => setBanner(null))}
      >
        Ở các câu này video đang phát tiếng gốc. Bạn gõ lời, hoặc mở câu đó rồi bấm “Dịch giúp tôi”.
        {jumps(missingNow, 'Mở ')}
      </Notice>,
    );
  }
  if (banner?.kind === 'shortened') {
    const allFit = issues.tooLong.length === 0;
    notices.push(
      <Notice
        key="shortened"
        tone={allFit ? 'success' : 'warning'}
        title={banner.fixed > 0 ? `Đã rút gọn ${banner.fixed} câu` : 'Chưa rút gọn được câu nào'}
        actions={closeButton(() => setBanner(null))}
      >
        {allFit
          ? 'Giờ câu nào cũng vừa khít. Bạn nghe thử vài câu, rồi tạo lại video khi sẵn sàng. Lỡ tay thì bấm “Hoàn tác” ở câu đó.'
          : `Còn ${issues.tooLong.length} câu vẫn hơi dài. Bạn bỏ bớt vài chữ nhé.`}
        {allFit ? null : jumps(issues.tooLong)}
      </Notice>,
    );
  }
  if (banner?.kind === 'address') {
    notices.push(
      <Notice
        key="address"
        tone={banner.pending ? 'info' : 'success'}
        role="status"
        title={banner.pending ? 'Đang sửa phụ đề theo cách xưng hô mới' : 'Đã đổi cách xưng hô'}
        actions={closeButton(() => setBanner(null))}
      >
        {banner.text}
      </Notice>,
    );
  }
  if (phase === 'review' && jobData.pause_reason) {
    notices.push(
      <Notice key="paused" tone="warning" role="alert" title={PAUSE_TITLE[jobData.pause_reason]}>
        {PAUSE_TEXT[jobData.pause_reason]}
        {jobData.pause_reason === 'speakers_without_voice' ? (
          <span className={classes.noticeLink}>
            <Link to={paths.jobSpeakers(jobId)}>Mở Nhân vật và giọng</Link>
          </span>
        ) : null}
      </Notice>,
    );
  }
  if (reviewOnly) {
    notices.push(
      <Notice
        key="review-only"
        tone="info"
        title={`Đang hiện ${listSegments.length} câu máy đánh dấu nên xem lại`}
        actions={
          <Button variant="default" size="sm" onClick={() => setReviewOnly(false)}>
            Hiện tất cả câu
          </Button>
        }
      >
        Gồm câu chưa có lời Việt, xưng hô có thể chưa khớp, có thể nghe nhầm lời gốc, hoặc dài so với lúc nhân vật nói.
      </Notice>,
    );
  }
  if (phase === 'dubbing') {
    const warnAt = banner?.kind === 'sent' ? banner.warnAt : [];
    const first = banner?.kind !== 'sent';
    const held = jobData.billing?.status === 'held' ? jobData.billing.credits : null;
    notices.push(
      <Notice key="sent" tone={first ? 'info' : 'success'} title={first ? 'Đang lồng tiếng Việt' : 'Đã tiếp tục lồng tiếng'}>
        Hệ thống đang đọc lời tiếng Việt cho {segments.length} câu. Bạn xem trước phụ đề được, sửa được khi video lồng
        xong. Bạn có thể đóng trang, hệ thống vẫn chạy.
        {warnAt.length > 0 ? (
          <span className={classes.noticeLine}>
            {warnAt.length} câu hơi dài (lúc {warnAt.join(', ')}) sẽ được đọc nhanh hơn một chút.
          </span>
        ) : null}
        {held !== null && held > 0 ? (
          <span className={classes.noticeMuted}>
            Không tốn thêm credit: {formatCredits(held)} đã giữ tạm từ lúc bắt đầu, chỉ bị trừ khi video lồng xong.
          </span>
        ) : null}
        <span className={classes.noticeLink}>
          <Link to={paths.job(jobId)}>Xem tiến độ</Link>
        </span>
      </Notice>,
    );
  }
  if (phase === 'rerendering') {
    const sent = banner?.kind === 'rerunSent' ? banner : null;
    const billing = jobData.billing;
    const free = sent ? sent.free : !billing || billing.status === 'free' || billing.credits === 0;
    const credits = sent ? sent.credits : (billing?.credits ?? 0);
    notices.push(
      <Notice key="rerun" tone="success" title="Đang tạo lại video với các thay đổi">
        {sent && sent.stale > 0
          ? `Hệ thống chỉ đọc lại giọng cho ${sent.stale} câu đã sửa, giữ nguyên các câu khác, rồi ghép thành video mới.`
          : sent
            ? 'Giọng mới đã sẵn sàng nên hệ thống chỉ cần ghép lại video.'
            : 'Hệ thống đọc lại giọng cho các câu đã sửa, giữ nguyên các câu khác, rồi ghép thành video mới.'}
        <span className={classes.noticeMuted}>
          {free
            ? 'Miễn phí, không trừ credit. '
            : `${formatCredits(credits)} đang giữ tạm, chỉ bị trừ khi video mới tạo xong. `}
          Bản hiện tại vẫn xem được ở <Link to={paths.jobResult(jobId)}>trang video</Link>.
        </span>
        <span className={classes.noticeLink}>
          <Link to={paths.job(jobId)}>Xem tiến độ</Link>
        </span>
      </Notice>,
    );
  }
  if (phase === 'stopped') {
    notices.push(
      <Notice
        key="stopped"
        tone="warning"
        title={jobData.status === 'cancelled' ? 'Bạn đã huỷ lồng tiếng video này' : 'Video gặp sự cố khi lồng tiếng'}
      >
        {jobData.status === 'cancelled'
          ? 'Phụ đề vẫn được giữ và sửa được. Bạn lồng lại ở trang tiến độ khi sẵn sàng.'
          : 'Phụ đề của bạn vẫn được giữ và sửa được. Bạn xem cách lồng lại ở trang tiến độ nhé.'}
      </Notice>,
    );
  }

  const issuesHeader =
    editable && !locked && issues.tooLong.length > 0 ? (
      <div className={classes.listHeader}>
        <span className={classes.listHeaderTitle}>
          <IconWarning size={20} />
          Còn {issues.tooLong.length} câu hơi dài
        </span>
        <Button size="sm" variant="default" loading={Boolean(batchPending)} onClick={() => void shortenAll()}>
          {issues.tooLong.length <= SHORTEN_BATCH_MAX
            ? `Rút gọn giúp tôi cả ${issues.tooLong.length} câu`
            : `Rút gọn giúp tôi ${SHORTEN_BATCH_MAX} câu`}
        </Button>
      </div>
    ) : null;

  const timeline = (
    <TrackTimeline
      view={view}
      t={t}
      speakers={trackSpeakers}
      segments={segments}
      selectedId={selectedId}
      playingId={playingSegment?.id ?? null}
      viOf={viOf}
      mutedTracks={mutedTracks}
      onToggleTrack={(track) =>
        setMutedTracks((old) => {
          const next = new Set(old);
          if (next.has(track)) next.delete(track);
          else next.add(track);
          return next;
        })
      }
      onPick={pickOnTimeline}
      onSeek={pickAt}
      wide={wide}
      onToggleWide={() => setWide((w) => !w)}
      hasBackground={background !== null}
    />
  );

  const subWho = subRow ? speakerOf(directory, subRow.speaker) : null;

  // Kịch bản mở khung sửa ngay trong danh sách; phóng to khung phim có khung sửa riêng cạnh danh sách gọn.
  const inlineEdit = !theater;
  const listVariant: ListVariant = theater ? 'compact' : 'script';
  const selectedIndex = selected ? segments.indexOf(selected) : -1;

  // Đầu cột kịch bản: tên, số câu, nút Xưng hô; dưới là dòng câu hơi dài kèm Rút gọn (nếu có).
  const listHeader = (
    <>
      <div className={classes.listTop}>
        <h2 className={classes.toolbarTitle}>Phụ đề tiếng Việt</h2>
        <span className={classes.toolbarMeta}>
          {segments.length} câu
          {issues.missing.length > 0 ? <span data-tone="danger"> · {issues.missing.length} câu chưa có lời</span> : null}
          {issues.tooLong.length > 0 ? <span data-tone="warning"> · {issues.tooLong.length} câu hơi dài</span> : null}
        </span>
        <span className={classes.grow} />
        {jobData.address_matrix ? (
          <Button variant="default" size="sm" leftSection={<IconUsers size={16} />} onClick={() => setAddressOpen(true)}>
            Xưng hô
          </Button>
        ) : null}
      </div>
      {issuesHeader}
    </>
  );

  const focusNav = (
    <div className={classes.focusNav}>
      <button
        type="button"
        className={classes.navBtn}
        title="Alt + ↑"
        disabled={neighborIndex(segments.length, selectedIndex, -1) === null}
        onClick={() => stepSegment(-1)}
      >
        <IconChevronLeft size={18} />
        Câu trước
      </button>
      <span className={classes.navCount}>
        {selectedIndex >= 0 ? (
          <>
            Câu <strong className="vd-num">{selectedIndex + 1}</strong> / <span className="vd-num">{segments.length}</span>
          </>
        ) : (
          `${segments.length} câu`
        )}
      </span>
      <button
        type="button"
        className={classes.navBtn}
        data-next="true"
        title="Alt + ↓"
        disabled={neighborIndex(segments.length, selectedIndex, 1) === null}
        onClick={() => stepSegment(1)}
      >
        Câu sau
        <IconChevronRight size={18} />
      </button>
      <span className={classes.navHint}>
        <kbd>Alt</kbd> + <kbd>↑</kbd> / <kbd>↓</kbd> đổi câu
      </span>
    </div>
  );

  return (
    <>
      {header}
      <PageContainer className={classes.page}>
        {phase === 'preparing' ? (
          <Notice tone="info" title={preparingTitle(jobData)}>
            {preparingText(jobData)}
          </Notice>
        ) : (
          <>
            {notices.length > 0 ? <div className={classes.notices}>{notices}</div> : null}
            {segmentsQ.isError ? (
              <ErrorState error={segmentsQ.error} onRetry={() => void segmentsQ.refetch()} />
            ) : segmentsQ.isPending ? (
              <LoadingState />
            ) : (
              <>
                <div ref={studioRef} className={classes.studio} data-wide={wide} data-theater={theater}>
                  <section aria-label={mode === 'after' ? 'Video đã lồng tiếng' : 'Video gốc'} className={classes.player}>
                    <MediaFrame
                      videoRef={videoRef}
                      src={videoSrc}
                      unavailableText="Chưa phát được video này."
                      tag={subWho && subRow ? <SpeakerTag who={subWho.name} palette={subWho.palette} start={subRow.start} /> : null}
                      subtitle={subtitle}
                      subtitlesOn={subsOn}
                      muted={muted || mixerEnabled}
                      onPlayingChange={playback.setPlaying}
                      onTime={playback.onTime}
                      onLoaded={playback.onLoaded}
                    >
                      {theater ? (
                        <button type="button" className={classes.theaterExit} onClick={() => setTheater(false)}>
                          <IconShrink size={20} />
                          <span>Thoát phóng to</span>
                        </button>
                      ) : null}
                    </MediaFrame>
                    <div
                      role="progressbar"
                      aria-label="Vị trí trong video"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={duration > 0 ? Math.round((t / duration) * 100) : 0}
                      className={classes.scrub}
                    >
                      <div
                        style={{
                          width: `${duration > 0 ? Math.min(100, (t / duration) * 100).toFixed(1) : 0}%`,
                        }}
                      />
                    </div>
                    <div className={classes.transport}>
                      <PlayButton playing={playing} onToggle={playback.toggle} disabled={!videoSrc} />
                      <TimeCode t={t} duration={duration} />
                      <span className={classes.grow} />
                      <AudioSwitch value={audio} onChange={setAudio} />
                      <SubtitlesButton on={subsOn} onToggle={() => setSubsOn((v) => !v)} />
                      <MuteButton muted={muted} onToggle={() => setMuted((m) => !m)} />
                      <TheaterButton on={theater} onToggle={() => setTheater((v) => !v)} />
                    </div>
                  </section>
                  {inlineEdit ? null : (
                    <section aria-label="Sửa câu đang chọn" className={classes.editPanel}>
                      {focusNav}
                      {selected ? (
                        renderOpen(selected)
                      ) : (
                        <div className={classes.editEmpty}>
                          <IconPencil />
                          <span>Chọn một câu trong danh sách hoặc trên dòng thời gian để sửa.</span>
                        </div>
                      )}
                    </section>
                  )}
                  {timeline}
                  <SegmentList
                    segments={listSegments}
                    selectedId={selectedId}
                    playingId={playingSegment?.id ?? null}
                    sourceLang={lang}
                    sourceLabel={langLabel}
                    rowView={rowView}
                    onPick={pick}
                    variant={listVariant}
                    renderSelected={inlineEdit ? renderOpen : undefined}
                    header={listHeader}
                    layoutKey={theater ? 'theater' : wide ? 'wide' : 'normal'}
                  />
                </div>
              </>
            )}
          </>
        )}
      </PageContainer>
      <ProcessingDialog
        opened={dialogOpen}
        kind="dub"
        {...dubDialogState(jobData)}
        onContinue={() => {
          void client.invalidateQueries({
            queryKey: qk.jobs.outputs(jobId),
            exact: true,
          });
          navigate(paths.jobResult(jobId));
        }}
        onClose={() => setDialogOpen(false)}
        errorActions={
          <Button component={Link} to={paths.job(jobId)}>
            Xem tiến độ
          </Button>
        }
      />
      <AddressMatrixDrawer
        jobId={jobId}
        job={jobData}
        opened={addressOpen}
        onClose={closeAddress}
        busy={addressBusy || addressPending}
        onApply={(edits) => applyAddress(edits)}
      />
    </>
  );
}

/** Bút chì của khung sửa khi chưa chọn câu. */
function IconPencil() {
  return (
    <svg
      width={22}
      height={22}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 20h4L19 9l-4-4L4 16z" />
      <path d="M13 7l4 4" />
    </svg>
  );
}

function dubDialogState(job: Job) {
  const state = dubProcessing(job);
  const error = state.failed ? friendlyError(errorOf(job.error)) : null;
  return {
    percent: state.percent,
    activeStep: state.activeStep,
    done: state.done,
    error: state.failed
      ? {
          title: job.status === 'cancelled' ? 'Đã huỷ lồng tiếng' : 'Chưa lồng tiếng xong',
          text: job.status === 'cancelled' ? 'Video này đã dừng lồng tiếng.' : (error?.text ?? ''),
        }
      : null,
  };
}

function preparingTitle(job: Job): string {
  if (job.status === 'awaiting_speakers') return 'Video đang chờ bạn lồng tiếng tiếp';
  if (job.status === 'failed' || job.status === 'cancelled') return 'Video chưa có phụ đề';
  return 'Đang dịch phụ đề';
}

function preparingText(job: Job): ReactNode {
  if (job.status === 'awaiting_speakers') {
    return (
      <>
        Bấm “Lồng tiếng tiếp” ở trang tiến độ, hệ thống tự dịch phụ đề, lồng giọng và ghép video.{' '}
        <Link to={paths.job(job.id)}>Mở trang tiến độ</Link>
      </>
    );
  }
  if (job.status === 'failed' || job.status === 'cancelled') {
    return (
      <>
        Video dừng trước khi dịch xong phụ đề. <Link to={paths.job(job.id)}>Xem tiến độ</Link>
      </>
    );
  }
  return 'Khi dịch xong, các câu hiện ở đây để bạn xem. Bạn có thể đóng trang, hệ thống vẫn chạy.';
}

interface HeaderActionOptions {
  approving: boolean;
  rerunning: boolean;
  canRerun: boolean;
  /** "Miễn phí" hoặc "6 credit" của lần tạo lại video. */
  cost: string | null;
  onApprove: () => void;
  onRerun: () => void;
}

/** Lý do job dừng chờ sửa trước khi lồng giọng (docs/adr/1010). */
const PAUSE_TITLE: Record<PauseReason, string> = {
  tts_unavailable: 'Giọng đọc của video này đang tạm dừng',
  segments_bad_time: 'Có câu sai thời gian nên chưa lồng giọng được',
  speakers_without_voice: 'Có nhân vật chưa có giọng nên chưa lồng giọng được',
};

const PAUSE_TEXT: Record<PauseReason, string> = {
  tts_unavailable:
    'Máy chủ chưa sẵn sàng đọc bằng giọng đã chọn. Bạn thử bấm “Tiếp tục lồng tiếng” sau ít phút, phụ đề vẫn được giữ.',
  segments_bad_time: 'Bạn sửa thời gian của câu bị sai (bắt đầu phải trước kết thúc), rồi bấm “Tiếp tục lồng tiếng”.',
  speakers_without_voice:
    'Bạn chọn một giọng có sẵn hoặc chọn lại đoạn mẫu cho nhân vật đó, rồi quay lại bấm “Tiếp tục lồng tiếng”.',
};

/** Nút chính của thanh công cụ: Tiếp tục lồng tiếng, Tạo lại video với các thay đổi, hoặc Xem tiến độ. */
function headerAction(phase: EditorPhase, job: Job, o: HeaderActionOptions): ReactNode {
  switch (phase) {
    case 'review':
      return (
        <Button rightSection={<IconArrowRight size={18} />} loading={o.approving} onClick={o.onApprove}>
          Tiếp tục lồng tiếng
        </Button>
      );
    case 'after':
      return (
        <Button
          leftSection={<IconRefresh size={18} />}
          disabled={!o.canRerun}
          loading={o.rerunning}
          onClick={o.onRerun}
          title={o.cost ? `Chi phí: ${o.cost}` : undefined}
        >
          Tạo lại video với các thay đổi
          {o.canRerun && o.cost ? ` · ${o.cost}` : ''}
        </Button>
      );
    case 'dubbing':
    case 'rerendering':
    case 'stopped':
      return (
        <Button component={Link} to={paths.job(job.id)} rightSection={<IconArrowRight size={18} />}>
          Xem tiến độ
        </Button>
      );
    case 'preparing':
      return (
        <Button component={Link} to={paths.job(job.id)} rightSection={<IconArrowRight size={18} />}>
          Xem tiến độ
        </Button>
      );
  }
}
