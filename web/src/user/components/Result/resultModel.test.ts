import { describe, expect, it } from 'vitest';

import type { OutputItem } from '@/api/outputs';

import { isRebuilding, resultView, staleBannerText } from './resultModel';

const video: OutputItem = {
  kind: 'video',
  run_no: 1,
  tts_adapter: 'indextts2_vi',
  filename: 'phim_mau_01_vi.mp4',
  content_type: 'video/mp4',
  size: 50331221,
  url: '/api/v1/jobs/job_7k2m9qxa/outputs/video?run_no=1',
  created_at: '2026-10-07T11:06:49Z',
};

describe('banner Video chưa có câu bạn vừa sửa', () => {
  it('nói rõ câu đã sửa và chi phí tạo lại', () => {
    expect(staleBannerText([{ start: 83.42 }], 'miễn phí')).toBe(
      'Bạn đã sửa câu lúc 1:23 sau khi video được tạo. Phụ đề trên trình phát đã có câu mới, còn video và giọng Việt vẫn là bản cũ. Tạo lại video miễn phí, chỉ câu đã sửa được đọc lại.',
    );
    expect(staleBannerText([{ start: 1 }, { start: 2 }], null)).toMatch(/^Bạn đã sửa 2 câu sau khi video được tạo\./);
    expect(staleBannerText([], 'tốn 6 credit')).toMatch(/Tạo lại video tốn 6 credit/);
  });
});

describe('trạng thái trang', () => {
  it('chưa có video thì chờ; đang chạy lại khi đã có video là đang tạo lại', () => {
    expect(resultView(null)).toBe('waiting');
    expect(resultView(video)).toBe('ready');
    expect(isRebuilding({ status: 'running', current_stage: 'tts' }, video)).toBe(true);
    expect(isRebuilding({ status: 'completed', current_stage: null }, video)).toBe(false);
    expect(isRebuilding({ status: 'running', current_stage: 'tts' }, null)).toBe(false);
  });
});
