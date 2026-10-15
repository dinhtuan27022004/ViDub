import { Button } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type RefObject } from 'react';

import { apiPath, apiUrl, hasErrorCode } from '@/api/client';
import { qk } from '@/api/queryKeys';
import { putSpeakerInCache, replaceRefAudioBySegments } from '@/api/speakers';
import type { Segment, Speaker } from '@/api/types';
import { IconCheck } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { ToneBadge } from '@/shared/components/ToneBadge';
import { friendlyError } from '@/shared/errors';
import { formatDuration } from '@/shared/format';

import { PlayToggle } from './AudioChannel';
import { useAudioChannel } from './audioChannel';
import { pickState, secondsLabel } from './speakerModel';
import classes from './Speakers.module.css';

export interface SamplePickerProps {
  jobId: string;
  speaker: Speaker;
  name: string;
  /** Câu của nhân vật, theo thời gian. */
  clips: readonly Segment[];
  /** Ngôn ngữ gốc của video cho thuộc tính lang (zh, en). */
  sourceLang: string | null;
  disabled: boolean;
  /** Đổi đoạn mẫu xong: thẻ báo "Đã đổi đoạn mẫu…". */
  onReplaced: (message: string) => void;
  headingRef?: RefObject<HTMLHeadingElement>;
}

function clipAudio(jobId: string, segmentId: string, kind: 'vocals' | 'source'): string {
  return apiUrl(apiPath`/jobs/${jobId}/segments/${segmentId}/audio`, { kind });
}

/**
 * "Chọn giọng mẫu" (F22): chọn các câu rõ lời của chính nhân vật, tổng 3 đến 15 giây, rồi dùng làm đoạn mẫu
 * mới (PUT ref-audio với segment_ids). Mỗi câu nghe được từ giọng đã tách nhạc (vocals), thiếu thì audio gốc.
 */
export function SamplePicker({
  jobId,
  speaker,
  name,
  clips,
  sourceLang,
  disabled,
  onReplaced,
  headingRef,
}: SamplePickerProps) {
  const client = useQueryClient();
  const { stop } = useAudioChannel();
  const [picked, setPicked] = useState<readonly string[]>([]);
  const [failure, setFailure] = useState<string | null>(null);

  const pickedClips = clips.filter((c) => picked.includes(c.id));
  const state = pickState(pickedClips, speaker.ref);

  const replace = useMutation({
    mutationFn: () =>
      replaceRefAudioBySegments(
        jobId,
        speaker.id,
        pickedClips.map((c) => c.id),
      ),
    onSuccess: (updated) => {
      putSpeakerInCache(client, jobId, updated);
      if (updated.affected_segments > 0) {
        void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
      }
      stop([`goc:${speaker.id}`, `clip:${speaker.id}:`]);
      setPicked([]);
      setFailure(null);
      onReplaced(
        speaker.voice_mode === 'clone' || speaker.voice_mode === 'clone_per_line'
          ? `Đã đổi đoạn mẫu. Giọng Việt của ${name} sẽ theo đoạn mẫu mới khi lồng tiếng.`
          : `Đã đổi đoạn mẫu. Đoạn mẫu này được dùng khi ${name} giữ giọng gốc của nhân vật.`,
      );
    },
    onError: (error) => {
      if (hasErrorCode(error, 'VOICE_SAMPLE_INVALID')) {
        setFailure(
          state.overlap
            ? `Ở câu lúc ${formatDuration(state.overlap.start)}, có người khác nói chen vào nên đoạn mẫu sẽ lẫn giọng người khác. Bạn bỏ câu này rồi thử lại nhé. Đoạn mẫu cũ vẫn được giữ nguyên.`
            : 'Các câu này chưa dùng được làm đoạn mẫu (lẫn tiếng ồn, giọng người khác hoặc quá ngắn). Bạn chọn câu khác rồi thử lại nhé. Đoạn mẫu cũ vẫn được giữ nguyên.',
        );
        return;
      }
      setFailure(`${friendlyError(error).text} Đoạn mẫu cũ vẫn được giữ nguyên.`);
    },
  });

  const toggle = (segmentId: string) => {
    setFailure(null);
    setPicked((list) => (list.includes(segmentId) ? list.filter((id) => id !== segmentId) : [...list, segmentId]));
  };

  return (
    <div className={classes.stack}>
      <h3 className={classes.h3} ref={headingRef} tabIndex={-1}>
        Chọn giọng mẫu
      </h3>
      <p className={classes.caption}>Chọn câu nói rõ, không lẫn nhạc · tổng 3–15 giây.</p>
      {clips.length === 0 ? (
        <p className={classes.plain}>Chưa có câu nào của {name} để chọn.</p>
      ) : (
        <ul aria-label="Chọn đoạn mẫu" className={classes.clips}>
          {clips.map((clip) => {
            const isPicked = picked.includes(clip.id);
            const time = formatDuration(clip.start);
            return (
              <li key={clip.id} className={classes.clip} data-picked={isPicked}>
                <PlayToggle
                  sourceKey={`clip:${speaker.id}:${clip.id}`}
                  url={clipAudio(jobId, clip.id, 'vocals')}
                  fallbackUrl={clipAudio(jobId, clip.id, 'source')}
                  durationHint={clip.end - clip.start}
                  playLabel={`Nghe câu lúc ${time}`}
                  pauseLabel={`Dừng câu lúc ${time}`}
                />
                <span className={classes.clipTime}>
                  <span className={`${classes.clipStart} vd-mono vd-num`}>{time}</span>
                  <span className={`${classes.clipLen} vd-num`}>{secondsLabel(clip.end - clip.start)}</span>
                </span>
                <span className={classes.clipText}>
                  <span lang={sourceLang ?? undefined}>{clip.text}</span>
                  {clip.flags.low_confidence ? <ToneBadge tone="warning">Lời chưa rõ</ToneBadge> : null}
                  {clip.flags.overlap ? <ToneBadge tone="violet">Hai người nói cùng lúc</ToneBadge> : null}
                </span>
                <button
                  type="button"
                  role="checkbox"
                  aria-checked={isPicked}
                  aria-label={isPicked ? `Đã chọn câu lúc ${time} làm đoạn mẫu` : `Chọn câu lúc ${time} làm đoạn mẫu`}
                  className={classes.pickButton}
                  disabled={disabled || replace.isPending}
                  onClick={() => toggle(clip.id)}
                >
                  {isPicked ? <IconCheck size={16} strokeWidth={3} /> : null}
                  {isPicked ? 'Đã chọn' : 'Chọn'}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {picked.length > 0 ? (
        <div className={classes.pickFooter}>
          <span className={classes.pickSummary}>
            <strong className="vd-num">{state.summary}</strong>
            <span className={classes.pickNote} data-tone={state.tone}>
              {state.note}
            </span>
          </span>
          <Button
            size="sm"
            disabled={!state.ok || disabled}
            loading={replace.isPending}
            onClick={() => replace.mutate()}
          >
            Dùng làm đoạn mẫu
          </Button>
        </div>
      ) : null}
      {failure ? (
        <Notice tone="danger" role="alert" title="Chưa tạo được đoạn mẫu mới">
          {failure}
        </Notice>
      ) : null}
    </div>
  );
}
