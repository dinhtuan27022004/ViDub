/**
 * Logic thuần của trang Xem và tải về (prototype Result.dc.html): lời banner "Video chưa có câu bạn vừa sửa" và
 * trạng thái hiển thị của trang theo job và danh sách file kết quả.
 */
import type { OutputItem } from '@/api/outputs';
import type { Job, Segment } from '@/api/types';

import { clock } from '../Editor/editorModel';

/** Câu đã đổi sau lần tạo video gần nhất (giọng cũ). */
export function staleSegments(segments: readonly Segment[]): Segment[] {
  return segments.filter((s) => s.tts?.stale === true);
}

/**
 * Câu đầu của banner: nói rõ câu nào đã sửa. `cost` là "miễn phí" hoặc "tốn 6 credit" theo báo giá; null khi chưa
 * có báo giá thì không nói chi phí.
 */
export function staleBannerText(stale: readonly Pick<Segment, 'start'>[], cost: string | null): string {
  const first = stale[0];
  const what =
    stale.length === 1 && first
      ? `Bạn đã sửa câu lúc ${clock(first.start)} sau khi video được tạo.`
      : stale.length > 1
        ? `Bạn đã sửa ${stale.length} câu sau khi video được tạo.`
        : 'Bạn đã thay đổi phụ đề hoặc giọng sau khi video được tạo.';
  const rest = 'Phụ đề trên trình phát đã có câu mới, còn video và giọng Việt vẫn là bản cũ.';
  const redo = cost ? ` Tạo lại video ${cost}, chỉ câu đã sửa được đọc lại.` : ' Khi tạo lại video, chỉ câu đã sửa được đọc lại.';
  return `${what} ${rest}${redo}`;
}

/**
 * - ready: có video để xem (kể cả khi đang tạo lại, bản cũ vẫn xem được);
 * - waiting: chưa có video (chưa lồng tiếng xong lần nào).
 */
export type ResultView = 'ready' | 'waiting';

export function resultView(video: OutputItem | null): ResultView {
  return video ? 'ready' : 'waiting';
}

/** Đang tạo lại video (job chạy lại khâu tts hoặc mix sau khi đã có video). */
export function isRebuilding(job: Pick<Job, 'status' | 'current_stage'>, video: OutputItem | null): boolean {
  return video !== null && (job.status === 'queued' || job.status === 'running');
}
