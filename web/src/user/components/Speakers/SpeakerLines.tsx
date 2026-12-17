import { Button, Menu } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type RefObject } from 'react';

import { apiPath, apiUrl, hasErrorCode } from '@/api/client';
import { qk } from '@/api/queryKeys';
import {
  applySpeakerEditToCache,
  assignSegments,
  putSpeakerInCache,
  replaceRefAudioBySegments,
  splitSegments,
  type SpeakerEditResponse,
} from '@/api/speakers';
import type { Segment, Speaker } from '@/api/types';
import { Notice } from '@/shared/components/Notice';
import { ToneBadge } from '@/shared/components/ToneBadge';
import { friendlyError } from '@/shared/errors';
import { formatDuration, formatNumber } from '@/shared/format';

import { PlayToggle } from './AudioChannel';
import { useAudioChannel } from './audioChannel';
import { SpeakerAvatar } from './SpeakerAvatar';
import { pickState, secondsDecimal, secondsLabel, speakerInitials } from './speakerModel';
import classes from './Speakers.module.css';

/** Số câu hiện sẵn; còn lại mở bằng "Xem tất cả". */
export const LINES_PREVIEW = 6;

export interface MoveTarget {
  id: string;
  name: string;
  colorIndex: number;
}

export interface SpeakerLinesProps {
  jobId: string;
  speaker: Speaker;
  name: string;
  /** Câu của nhân vật, theo thời gian. */
  lines: readonly Segment[];
  /** Ngôn ngữ gốc của video cho thuộc tính lang (zh, en). */
  sourceLang: string | null;
  /** Các nhân vật khác (đích của "Chuyển sang"). */
  others: readonly MoveTarget[];
  disabled: boolean;
  /** Đổi đoạn mẫu xong. */
  onSampleReplaced: (message: string) => void;
  /** Chuyển hoặc tách câu xong: kết quả của máy chủ và câu thông báo. */
  onMoved: (result: SpeakerEditResponse, message: string) => void;
  headingRef?: RefObject<HTMLHeadingElement>;
}

function lineAudio(jobId: string, segmentId: string, kind: 'vocals' | 'source'): string {
  return apiUrl(apiPath`/jobs/${jobId}/segments/${segmentId}/audio`, { kind });
}

type MoveTo = { kind: 'assign'; target: MoveTarget } | { kind: 'split' };

/**
 * "Câu thoại" của một nhân vật (UC07: chọn lại đoạn mẫu, chuyển câu sang nhân vật khác, tách câu thành nhân vật mới).
 * Người dùng tích các câu rồi chọn một việc ở thanh dưới danh sách:
 * - "Dùng làm đoạn mẫu": PUT ref-audio với segment_ids (tổng 3 đến 15 giây, F22);
 * - "Chuyển sang": POST speakers/{id}/assign tới nhân vật có sẵn, hoặc POST speakers/split để tách thành nhân vật mới
 *   (ADR 1005). Chuyển hết câu thì nhân vật này bị bỏ khỏi danh sách.
 * Mỗi câu nghe được từ giọng đã tách nhạc (vocals), thiếu thì audio gốc.
 */
export function SpeakerLines({
  jobId,
  speaker,
  name,
  lines,
  sourceLang,
  others,
  disabled,
  onSampleReplaced,
  onMoved,
  headingRef,
}: SpeakerLinesProps) {
  const client = useQueryClient();
  const { stop } = useAudioChannel();
  const [picked, setPicked] = useState<readonly string[]>([]);
  const [showAll, setShowAll] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const pickedLines = lines.filter((c) => picked.includes(c.id));
  const state = pickState(pickedLines, speaker.ref);
  const visible = showAll ? lines : lines.slice(0, LINES_PREVIEW);
  const hiddenPicked = pickedLines.filter((c) => !visible.includes(c)).length;

  const replace = useMutation({
    mutationFn: () =>
      replaceRefAudioBySegments(
        jobId,
        speaker.id,
        pickedLines.map((c) => c.id),
      ),
    onSuccess: (updated) => {
      putSpeakerInCache(client, jobId, updated);
      if (updated.affected_segments > 0) {
        void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
        void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
      }
      stop([`goc:${speaker.id}`, `clip:${speaker.id}:`]);
      setPicked([]);
      setFailure(null);
      onSampleReplaced(
        speaker.voice_mode === 'voice'
          ? `Đã đổi đoạn mẫu. Đoạn này được dùng khi ${name} đọc bằng giọng gốc.`
          : `Đã đổi đoạn mẫu. Giọng Việt của ${name} sẽ theo đoạn mẫu mới khi tạo lại video.`,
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

  const move = useMutation({
    mutationFn: (to: MoveTo) => {
      const ids = pickedLines.map((c) => c.id);
      return to.kind === 'assign' ? assignSegments(jobId, to.target.id, ids) : splitSegments(jobId, ids);
    },
    onSuccess: (result, to) => {
      const count = pickedLines.length;
      applySpeakerEditToCache(client, jobId, result);
      stop([`clip:${speaker.id}:`]);
      setPicked([]);
      setFailure(null);
      const created = result.speaker;
      const createdName = created.name.trim() || created.label;
      const what = count === 1 ? 'câu này' : `${formatNumber(count)} câu`;
      const parts = [
        to.kind === 'assign'
          ? `Đã chuyển ${what} sang ${to.target.name}.`
          : `Đã tách ${what} thành ${createdName}. Bạn đặt tên và chọn giọng cho nhân vật này ở danh sách bên trái.`,
      ];
      if (to.kind === 'split' && (created.ref?.duration ?? 0) <= 0 && created.voice_mode !== 'voice') {
        parts.push(`${createdName} chưa có đoạn giọng mẫu vì lời quá ngắn, bạn hãy chọn một giọng có sẵn.`);
      }
      if (result.removed_ids.includes(speaker.id)) {
        parts.push(`${name} không còn câu nào nên đã được bỏ khỏi danh sách.`);
      }
      onMoved(result, parts.join(' '));
    },
    onError: (error) => setFailure(friendlyError(error).text),
  });

  const busy = disabled || replace.isPending || move.isPending;

  const toggle = (segmentId: string) => {
    setFailure(null);
    setPicked((list) => (list.includes(segmentId) ? list.filter((id) => id !== segmentId) : [...list, segmentId]));
  };

  return (
    <div className={classes.stack}>
      <div className={classes.linesHead}>
        <h3 className={classes.h3} ref={headingRef} tabIndex={-1}>
          Câu thoại <span className={`${classes.h3Count} vd-num`}>({formatNumber(lines.length)})</span>
        </h3>
        <p className={classes.caption}>
          Tích câu để làm đoạn mẫu giọng (câu rõ lời, tổng 3–15 giây), hoặc chuyển sang nhân vật khác khi máy nhận nhầm
          người nói.
        </p>
      </div>
      {lines.length === 0 ? (
        <p className={classes.plain}>Chưa có câu nào của {name}.</p>
      ) : (
        <ul aria-label={`Câu thoại của ${name}`} className={classes.lines}>
          {visible.map((line) => {
            const isPicked = picked.includes(line.id);
            const time = formatDuration(line.start);
            const boxId = `cau-${speaker.id}-${line.id}`;
            return (
              <li key={line.id} className={classes.line} data-picked={isPicked}>
                <input
                  id={boxId}
                  type="checkbox"
                  className={classes.lineCheck}
                  checked={isPicked}
                  disabled={busy}
                  onChange={() => toggle(line.id)}
                />
                <PlayToggle
                  sourceKey={`clip:${speaker.id}:${line.id}`}
                  url={lineAudio(jobId, line.id, 'vocals')}
                  fallbackUrl={lineAudio(jobId, line.id, 'source')}
                  durationHint={line.end - line.start}
                  playLabel={`Nghe câu lúc ${time}`}
                  pauseLabel={`Dừng câu lúc ${time}`}
                />
                <label htmlFor={boxId} className={classes.lineBody}>
                  <span className={classes.lineTime}>
                    <span className="vd-mono vd-num">{time}</span>
                    <span className={`${classes.lineLen} vd-num`}>{secondsLabel(line.end - line.start)}</span>
                  </span>
                  <span className={classes.lineText}>
                    <span lang={sourceLang ?? undefined}>{line.text}</span>
                    {line.vi?.trim() ? <span className={classes.lineVi}>{line.vi}</span> : null}
                    {line.flags.low_confidence || line.flags.overlap ? (
                      <span className={classes.lineFlags}>
                        {line.flags.low_confidence ? <ToneBadge tone="warning">Lời chưa rõ</ToneBadge> : null}
                        {line.flags.overlap ? <ToneBadge tone="violet">Hai người nói cùng lúc</ToneBadge> : null}
                      </span>
                    ) : null}
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
      )}
      {lines.length > LINES_PREVIEW ? (
        <div>
          <button type="button" className={classes.linkAction} onClick={() => setShowAll((v) => !v)}>
            {showAll ? 'Thu gọn' : `Xem tất cả ${formatNumber(lines.length)} câu`}
          </button>
        </div>
      ) : null}

      {picked.length > 0 ? (
        <div className={classes.pickBar} role="group" aria-label="Việc với các câu đã chọn">
          <span className={classes.pickSummary}>
            <strong className="vd-num">
              Đã chọn {formatNumber(picked.length)} câu · {secondsDecimal(state.total)}
              {hiddenPicked > 0 ? ` (${formatNumber(hiddenPicked)} câu đang thu gọn)` : ''}
            </strong>
            <span className={classes.pickNote} data-tone={state.tone}>
              Làm đoạn mẫu: {state.note.charAt(0).toLowerCase()}
              {state.note.slice(1)}
            </span>
          </span>
          <span className={classes.pickActions}>
            <Button
              size="sm"
              variant="default"
              disabled={!state.ok || busy}
              loading={replace.isPending}
              onClick={() => replace.mutate()}
            >
              Dùng làm đoạn mẫu
            </Button>
            <Menu position="top-end" withinPortal shadow="md">
              <Menu.Target>
                <Button size="sm" disabled={busy} loading={move.isPending}>
                  Chuyển sang…
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>Các câu này do ai nói?</Menu.Label>
                {others.map((o) => (
                  <Menu.Item
                    key={o.id}
                    leftSection={<SpeakerAvatar text={speakerInitials(o.name)} colorIndex={o.colorIndex} size={28} />}
                    onClick={() => move.mutate({ kind: 'assign', target: o })}
                  >
                    {o.name}
                  </Menu.Item>
                ))}
                {others.length > 0 ? <Menu.Divider /> : null}
                <Menu.Item onClick={() => move.mutate({ kind: 'split' })}>Tách thành nhân vật mới</Menu.Item>
              </Menu.Dropdown>
            </Menu>
            <button type="button" className={classes.linkAction} onClick={() => setPicked([])} disabled={busy}>
              Bỏ chọn
            </button>
          </span>
        </div>
      ) : null}
      {failure ? (
        <Notice tone="danger" role="alert" title="Chưa làm được">
          {failure}
        </Notice>
      ) : null}
    </div>
  );
}

