/**
 * Đổi lỗi của POST /api/v1/jobs thành lời cho trang Tải lên (prototype UP_BANNER, docs/spec/06-…-02 POST /jobs):
 * tiêu đề tracker, banner và nút chính. Không hiện mã lỗi.
 */
import { CLIENT_ERROR, isApiError } from '@/api/client';
import { friendlyError } from '@/shared/errors';
import type { NoticeTone } from '@/shared/components/Notice';

/** Nút chính của đầu trang sau lỗi. */
export type UploadErrorAction = 'reupload' | 'retry' | 'topup' | 'toJobs';

export interface UploadErrorView {
  /** Tiêu đề khung tracker. */
  head: string;
  tone: NoticeTone;
  title: string;
  text: string;
  action: UploadErrorAction;
  /** Lỗi do chính file (không thử lại được với file này). */
  badFile: boolean;
}

/** `fraction`: phần đã gửi (0–1) lúc lỗi. */
export function uploadErrorView(error: unknown, fraction: number): UploadErrorView {
  const pct = Math.floor(fraction * 100);
  const code = isApiError(error) ? error.code : CLIENT_ERROR.NETWORK;
  switch (code) {
    case CLIENT_ERROR.NETWORK:
      return {
        head: `Tải lên dừng ở ${pct}%`,
        tone: 'warning',
        title: 'Mất kết nối khi đang tải lên',
        text: `Video mới tải được ${pct}% thì mạng bị ngắt. Bạn kiểm tra mạng rồi bấm “Tải lên lại”, video sẽ được tải lại từ đầu.`,
        action: 'reupload',
        badFile: false,
      };
    case 'QUEUE_FULL': {
      const friendly = friendlyError(error);
      const user = isApiError(error) && error.details.scope === 'user';
      return {
        head: 'Chưa gửi được video',
        tone: 'warning',
        title: friendly.title,
        text: user
          ? 'Bạn đợi một video xong rồi bấm “Thử lại” nhé. Video chưa được gửi lên và bạn chưa mất credit nào.'
          : 'Đang có nhiều video được xử lý nên hệ thống chưa nhận video của bạn. Video chưa được gửi lên và bạn chưa mất credit nào. Bạn đợi ít phút rồi bấm “Thử lại” nhé.',
        action: 'retry',
        badFile: false,
      };
    }
    case 'INSUFFICIENT_CREDITS': {
      const friendly = friendlyError(error);
      return {
        head: 'Chưa gửi được video',
        tone: 'warning',
        title: friendly.title,
        text: `${friendly.text} Video chưa được lưu và bạn chưa mất credit nào.`,
        action: 'topup',
        badFile: false,
      };
    }
    case 'PRICE_CHANGED': {
      const friendly = friendlyError(error);
      return { head: 'Chưa gửi được video', tone: 'warning', ...friendly, action: 'retry', badFile: false };
    }
    case 'MEDIA_PROBE_FAILED':
    case 'MEDIA_TOO_LONG':
    case 'UNSUPPORTED_MEDIA_TYPE':
    case 'FILE_TOO_LARGE': {
      const friendly = friendlyError(error);
      return {
        head: 'Video này chưa dùng được',
        tone: 'danger',
        title: code === 'MEDIA_PROBE_FAILED' ? 'Hệ thống không đọc được video này' : friendly.title,
        text:
          code === 'MEDIA_PROBE_FAILED' && isApiError(error) && error.details.reason !== 'no_audio_stream'
            ? 'Hệ thống đã nhận file nhưng không đọc được nội dung, có thể file bị hỏng hoặc chưa chép xong. Bạn xuất lại video hoặc chọn video khác nhé.'
            : `${friendly.text} Bạn chưa mất credit nào.`,
        action: 'toJobs',
        badFile: true,
      };
    }
    default: {
      const friendly = friendlyError(error);
      return {
        head: 'Chưa gửi được video',
        tone: 'warning',
        title: friendly.title,
        text: `${friendly.text} Video chưa được lưu và bạn chưa mất credit nào.`,
        action: 'retry',
        badFile: false,
      };
    }
  }
}
