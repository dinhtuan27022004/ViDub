/**
 * Banner kết quả của Dự án của tôi (mục 5.15 của prototype): kết quả thao tác vừa làm (huỷ, xoá, lồng lại) và
 * thay đổi trạng thái của video khi danh sách được làm mới (xong, chờ bạn duyệt, gặp sự cố, đã huỷ kèm số credit
 * được hoàn). Hàm thuần để unit test.
 */
import { ApiError } from '@/api/client';
import type { ErrorBody, JobListItem } from '@/api/types';
import { friendlyError } from '@/shared/errors';
import { formatCredits } from '@/shared/format';
import type { NoticeTone } from '@/shared/components/Notice';
import { paths } from '@/shared/routes';

import { heldCredits, refundedCredits } from './jobPresentation';

export interface JobMessage {
  tone: NoticeTone;
  title: string;
  text: string;
  /** Liên kết đi tiếp (Xem và tải về, Duyệt phụ đề...). */
  link?: { label: string; to: string };
  /** Video mà banner nói tới (kết quả thao tác): banner đổi trạng thái của chính video đó không đè lên. */
  jobId?: string;
}

/** Câu dễ hiểu cho lỗi của khâu (jobs.error, error_code của danh sách); không bao giờ hiện mã lỗi. */
export function stageErrorText(error: ErrorBody | string | null | undefined): { title: string; text: string } {
  if (!error) {
    return {
      title: 'Hệ thống gặp sự cố khi xử lý video',
      text: 'Phần đã làm xong vẫn được giữ. Bạn thử lồng lại sau ít phút nhé.',
    };
  }
  const body: ErrorBody = typeof error === 'string' ? { code: error, message: '', details: {} } : error;
  return friendlyError(
    new ApiError({ status: 500, code: body.code, message: body.message, details: body.details }),
  );
}

/** Banner khi một video đổi trạng thái giữa hai lần tải danh sách; null khi không cần báo. */
export function transitionMessage(prev: JobListItem, next: JobListItem): JobMessage | null {
  if (prev.status === next.status) return null;
  const quoted = `“${next.title}”`;
  switch (next.status) {
    case 'completed': {
      const charged = next.billing?.status === 'charged' ? next.billing.credits : 0;
      return {
        tone: 'success',
        title: `${quoted} đã lồng tiếng xong`,
        text:
          charged > 0
            ? `Đã trừ ${formatCredits(charged)} giữ tạm cho video này.`
            : 'Video đã sẵn sàng để xem và tải về.',
        link: { label: 'Xem và tải về', to: paths.jobResult(next.id) },
      };
    }
    case 'awaiting_speakers':
      return {
        tone: 'warning',
        title: `${quoted} đã nhận ra các nhân vật, đang chờ bạn`,
        text: 'Bạn đặt tên và chọn giọng cho từng nhân vật, xong là hệ thống dịch phụ đề ngay.',
        link: { label: 'Chọn giọng nhân vật', to: paths.jobSpeakers(next.id) },
      };
    case 'awaiting_review':
      return {
        tone: 'warning',
        title: `${quoted} đã có phụ đề, đang chờ bạn duyệt`,
        text: 'Bạn xem và sửa phụ đề, duyệt xong là hệ thống lồng tiếng ngay.',
        link: { label: 'Duyệt phụ đề', to: paths.jobEditor(next.id) },
      };
    case 'failed': {
      const refunded = refundedCredits(next.billing);
      const problem = stageErrorText(next.error_code);
      return {
        tone: 'danger',
        title: `${quoted} gặp sự cố`,
        text:
          refunded > 0
            ? `${problem.title}. Bạn không mất credit: ${formatCredits(refunded)} đã được hoàn lại vào tài khoản.`
            : `${problem.title}.`,
        link: { label: 'Xem chuyện gì đã xảy ra', to: paths.job(next.id) },
      };
    }
    case 'cancelled': {
      const refunded = refundedCredits(next.billing);
      return {
        tone: 'success',
        title: `Đã huỷ lồng tiếng ${quoted}`,
        text:
          refunded > 0
            ? `Đã hoàn ${formatCredits(refunded)} vào tài khoản. Phần đã làm xong được giữ lại, bạn lồng lại lúc nào cũng được.`
            : 'Phần đã làm xong được giữ lại, bạn lồng lại lúc nào cũng được.',
      };
    }
    case 'queued':
    case 'running':
      return null;
  }
}

/** Kết quả nút "Huỷ lồng tiếng": 200 huỷ ngay (có billing), 202 đang dừng. */
export function cancelMessage(item: JobListItem, httpStatus: number, refunded: number | null): JobMessage {
  const quoted = `“${item.title}”`;
  if (httpStatus === 202) {
    const held = heldCredits(item.billing);
    return {
      tone: 'info',
      title: `Đang dừng ${quoted}`,
      text:
        held > 0
          ? `Hệ thống dừng trong vài giây rồi hoàn ${formatCredits(held)} cho bạn.`
          : 'Hệ thống dừng trong vài giây.',
    };
  }
  const atReview = item.status === 'awaiting_review' || item.status === 'awaiting_speakers';
  const back = refunded ?? heldCredits(item.billing);
  const tail = atReview
    ? 'Phụ đề và những câu bạn đã sửa vẫn được giữ để lồng lại sau.'
    : 'Bạn lồng lại lúc nào cũng được.';
  return {
    tone: 'success',
    title: `Đã huỷ lồng tiếng ${quoted}`,
    text: back > 0 ? `Đã hoàn ${formatCredits(back)} vào tài khoản. ${tail}` : tail,
  };
}

/** Kết quả nút "Xoá video". */
export function deleteMessage(item: JobListItem): JobMessage {
  const back = item.status === 'awaiting_review' || item.status === 'awaiting_speakers' ? heldCredits(item.billing) : 0;
  return {
    tone: 'success',
    title: `Đã xoá “${item.title}”`,
    text:
      back > 0
        ? `Đã hoàn ${formatCredits(back)} đang giữ tạm vào tài khoản của bạn.`
        : 'Video, phụ đề và các bản lồng tiếng của video này đã được xoá.',
  };
}
