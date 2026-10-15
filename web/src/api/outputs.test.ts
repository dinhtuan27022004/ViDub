import { describe, expect, it } from 'vitest';

import { playbackUrl, type OutputItem, type OutputKind, type OutputList } from './outputs';

const JOB = 'job_1';

function item(kind: OutputKind, runNo: number | null = null): OutputItem {
  const query = runNo === null ? '' : `?run_no=${runNo}`;
  return {
    kind,
    run_no: runNo,
    tts_adapter: runNo === null ? null : 'indextts25_vi',
    filename: `${kind}.mp4`,
    content_type: 'video/mp4',
    size: 1,
    url: `/api/v1/jobs/${JOB}/outputs/${kind}${query}`,
    created_at: null,
  };
}

function list(...items: OutputItem[]): OutputList {
  return { job_id: JOB, run_no: 2, outputs_stale: false, items };
}

describe('playbackUrl: trình phát dùng bản xem trước 480p khi đã có', () => {
  it('video lồng tiếng: preview cùng lượt với video mới nhất', () => {
    const outputs = list(item('video', 2), item('video', 1), item('preview', 2), item('preview', 1), item('source'));
    expect(playbackUrl(outputs, JOB, 'video')).toBe(`/api/v1/jobs/${JOB}/outputs/preview?run_no=2`);
  });

  it('video lồng tiếng: chưa có preview của lượt mới nhất thì dùng video đầy đủ', () => {
    expect(playbackUrl(list(item('video', 2), item('preview', 1)), JOB, 'video')).toBe(
      `/api/v1/jobs/${JOB}/outputs/video?run_no=2`,
    );
    expect(playbackUrl(list(item('video', 1)), JOB, 'video')).toBe(`/api/v1/jobs/${JOB}/outputs/video?run_no=1`);
    expect(playbackUrl(list(item('source')), JOB, 'video')).toBeNull();
    expect(playbackUrl(undefined, JOB, 'video')).toBeNull();
  });

  it('video gốc: source_preview khi có, không thì video gốc đầy đủ', () => {
    expect(playbackUrl(list(item('source'), item('source_preview')), JOB, 'source')).toBe(
      `/api/v1/jobs/${JOB}/outputs/source_preview`,
    );
    expect(playbackUrl(list(item('source')), JOB, 'source')).toBe(`/api/v1/jobs/${JOB}/outputs/source`);
    expect(playbackUrl(list(), JOB, 'source')).toBe(`/api/v1/jobs/${JOB}/outputs/source`);
  });

  it('video gốc: danh sách chưa về thì hỏi thẳng source_preview (máy chủ tự trả video gốc khi chưa có)', () => {
    expect(playbackUrl(null, JOB, 'source')).toBe(`/api/v1/jobs/${JOB}/outputs/source_preview`);
  });
});
