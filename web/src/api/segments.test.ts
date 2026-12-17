import { QueryClient } from '@tanstack/react-query';
import { describe, expect, it } from 'vitest';

import { latestOutput, outputUrl, type OutputList } from './outputs';
import { qk } from './queryKeys';
import { readShortenResult, segmentAudioUrl, storeSegment } from './segments';
import type { Segment, SegmentList } from './types';

function seg(id: string, version: number, vi: string): Segment {
  return {
    id,
    idx: 12,
    start: 83.42,
    end: 86.1,
    duration: 2.68,
    speaker: 'spk_0',
    addressee: 'spk_1',
    text: '你怎么现在才来？',
    words: [],
    vi,
    vi_max_chars: 46,
    vi_max_syllables: 11,
    vi_min_syllables: 8,
    asr_confidence: 0.87,
    flags: { too_long: false, too_short: false, overlap: false, low_confidence: false, address_mismatch: false },
    vi_edited: false,
    timing_edited: false,
    translation: { stale: false },
    version,
    tts: null,
  };
}

describe('storeSegment', () => {
  it('thay câu trong danh sách, bỏ qua bản cũ hơn, làm mới danh sách có lọc', async () => {
    const client = new QueryClient();
    const list: SegmentList = { items: [seg('seg_00012', 3, 'Sao giờ anh mới tới?')], page: 1, page_size: 1000, total: 1 };
    client.setQueryData(qk.jobs.segments('job_1'), list);
    client.setQueryData(qk.jobs.segments('job_1', { flag: 'too_long' }), list);
    storeSegment(client, 'job_1', seg('seg_00012', 4, 'Sao giờ này anh mới tới?'));
    expect(client.getQueryData<SegmentList>(qk.jobs.segments('job_1'))?.items[0]?.vi).toBe('Sao giờ này anh mới tới?');
    expect(client.getQueryData<Segment>(qk.jobs.segment('job_1', 'seg_00012'))?.version).toBe(4);
    storeSegment(client, 'job_1', seg('seg_00012', 3, 'cũ'));
    expect(client.getQueryData<SegmentList>(qk.jobs.segments('job_1'))?.items[0]?.version).toBe(4);
    await Promise.resolve();
    expect(client.getQueryState(qk.jobs.segments('job_1', { flag: 'too_long' }))?.isInvalidated).toBe(true);
  });
});

describe('kết quả task shorten', () => {
  it('đọc items và failed, bỏ mục lạ', () => {
    expect(
      readShortenResult({
        items: [
          { segment_id: 'seg_00031', vi: 'Sao giờ mới tới?', previous_vi: 'Sao giờ này anh mới chịu tới đây vậy hả?', still_too_long: false },
          { segment_id: 3 },
        ],
        failed: ['seg_00058', { segment_id: 'seg_00104' }],
      }),
    ).toEqual({
      items: [
        { segment_id: 'seg_00031', vi: 'Sao giờ mới tới?', previous_vi: 'Sao giờ này anh mới chịu tới đây vậy hả?', still_too_long: false },
      ],
      failed: ['seg_00058', 'seg_00104'],
    });
    expect(readShortenResult(null)).toEqual({ items: [], failed: [] });
  });
});

describe('đường dẫn file', () => {
  it('audio câu và file kết quả', () => {
    expect(segmentAudioUrl('job_1', 'seg_00012', 'tts', 4)).toBe('/api/v1/jobs/job_1/segments/seg_00012/audio?kind=tts&v=4');
    expect(segmentAudioUrl('job_1', 'seg_00012', 'source')).toBe('/api/v1/jobs/job_1/segments/seg_00012/audio?kind=source');
    expect(outputUrl('job_1', 'vtt', { subtitle: 'both' })).toBe('/api/v1/jobs/job_1/outputs/vtt?subtitle=both');
  });

  it('bản video mới nhất', () => {
    const item = (run: number) => ({
      kind: 'video' as const,
      run_no: run,
      tts_adapter: 'indextts2_vi',
      filename: `v${run}.mp4`,
      content_type: 'video/mp4',
      size: 1,
      url: `/api/v1/jobs/job_1/outputs/video?run_no=${run}`,
      created_at: null,
    });
    const list: OutputList = { job_id: 'job_1', run_no: 2, outputs_stale: false, items: [item(1), item(2)] };
    expect(latestOutput(list, 'video')?.run_no).toBe(2);
    expect(latestOutput(list, 'background')).toBeNull();
    expect(latestOutput(undefined, 'video')).toBeNull();
  });
});
