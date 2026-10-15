import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { applyMergeToCache, mergeSpeakers, type SpeakerMergeResponse } from '@/api/speakers';
import type { Speaker } from '@/api/types';
import { ConfirmDialog } from '@/shared/components/ConfirmDialog';
import { IconArrowRight } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { friendlyError } from '@/shared/errors';
import { formatNumber } from '@/shared/format';

import { SpeakerAvatar } from './SpeakerAvatar';
import { speakerInitials } from './speakerModel';
import classes from './Speakers.module.css';

export interface MergeCandidate {
  speaker: Speaker;
  name: string;
  colorIndex: number;
}

export interface MergeToolProps {
  jobId: string;
  speaker: Speaker;
  name: string;
  /** Vị trí của nhân vật này trên trang (màu vòng tròn trong hộp xác nhận). */
  colorIndex: number;
  /** Nhân vật này đang có thay đổi chưa lưu (sẽ bị bỏ khi gộp). */
  dirty: boolean;
  /** Các nhân vật khác còn trên trang. */
  others: readonly MergeCandidate[];
  disabled: boolean;
  onMerged: (result: SpeakerMergeResponse, info: { source: string; target: string; moved: number }) => void;
}

/** Biểu tượng gộp (hai nhánh nhập về một) của nút "Gộp nhân vật". */
function IconMerge() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M7 4v5a5 5 0 0 0 5 5h0a5 5 0 0 0 5-5V4" />
      <path d="M12 14v6M9 17l3 3 3-3" />
    </svg>
  );
}

/**
 * "Gộp nhân vật" (F25): khi hệ thống tách nhầm một người thành hai nhân vật, chuyển mọi câu của nhân vật này
 * sang nhân vật được chọn (POST speakers/merge). Nhân vật giữ lại giữ nguyên tên, đoạn mẫu và giọng.
 */
export function MergeTool({ jobId, speaker, name, colorIndex, dirty, others, disabled, onMerged }: MergeToolProps) {
  const client = useQueryClient();
  const [targetId, setTargetId] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const target = others.find((o) => o.speaker.id === targetId) ?? null;

  const merge = useMutation({
    mutationFn: (tid: string) => mergeSpeakers(jobId, [speaker.id], tid),
    onSuccess: (result) => {
      setConfirming(false);
      applyMergeToCache(client, jobId, result);
      onMerged(result, { source: name, target: target?.name ?? result.target.name, moved: result.affected_segments });
    },
  });

  return (
    <div className={classes.stack}>
      <h3 className={classes.h3}>Gộp nhân vật</h3>
      {others.length === 0 ? (
        <p className={classes.plain}>Chỉ còn một nhân vật nên không có ai để gộp.</p>
      ) : (
        <>
          <p className={classes.caption}>Khi một người bị tách thành hai nhân vật.</p>
          <div role="group" aria-label={`Gộp ${name} vào nhân vật nào?`} className={classes.mergeOptions}>
            {others.map((o) => (
              <button
                key={o.speaker.id}
                type="button"
                className={classes.mergeOption}
                aria-pressed={o.speaker.id === targetId}
                disabled={disabled}
                onClick={() => {
                  setTargetId(o.speaker.id);
                  setConfirming(false);
                }}
              >
                <span aria-hidden="true" className={classes.radio} />
                <SpeakerAvatar text={speakerInitials(o.name)} colorIndex={o.colorIndex} size={34} />
                <span className={classes.mergeName}>
                  <strong>{o.name}</strong>
                  <span className={`${classes.mergeLines} vd-num`}>
                    {formatNumber(o.speaker.segment_count)} câu thoại
                  </span>
                </span>
              </button>
            ))}
          </div>
          <div>
            <button
              type="button"
              className={classes.dangerOutline}
              disabled={!target || disabled}
              onClick={() => setConfirming(true)}
            >
              <IconMerge />
              Gộp nhân vật
            </button>
          </div>
          {target ? (
            <ConfirmDialog
              opened={confirming}
              tone="danger"
              icon="info"
              title={`Gộp ${name} vào ${target.name}?`}
              description={`${formatNumber(speaker.segment_count)} câu thoại của ${name} sẽ chuyển sang ${target.name}, nên ${target.name} có ${formatNumber(speaker.segment_count + target.speaker.segment_count)} câu. ${target.name} giữ nguyên tên, đoạn mẫu và giọng.${dirty ? ` Thay đổi chưa lưu của ${name} sẽ bị bỏ.` : ''} Sau khi gộp, bạn không tách lại được.`}
              confirmLabel="Gộp nhân vật"
              cancelLabel="Giữ riêng"
              loading={merge.isPending}
              onConfirm={() => merge.mutate(target.speaker.id)}
              onCancel={() => setConfirming(false)}
            >
              <div className={classes.mergePreview}>
                <SpeakerAvatar text={speakerInitials(name)} colorIndex={colorIndex} size={44} />
                <IconArrowRight size={28} className={classes.mergeArrow} />
                <SpeakerAvatar text={speakerInitials(target.name)} colorIndex={target.colorIndex} size={44} />
                <strong className="vd-num">
                  {target.name} · {formatNumber(speaker.segment_count + target.speaker.segment_count)} câu
                </strong>
              </div>
            </ConfirmDialog>
          ) : null}
          {merge.error ? (
            <Notice tone="danger" role="alert" title="Chưa gộp được nhân vật">
              {friendlyError(merge.error).text}
            </Notice>
          ) : null}
        </>
      )}
    </div>
  );
}
