/**
 * Đổi lỗi thành lời dễ hiểu cho trang người dùng: tiêu đề nói chuyện gì xảy ra, một câu lý do; không bao giờ
 * hiện mã lỗi, message hay details của API (docs/spec/06-hợp-đồng-api--04-mã-lỗi.md). Trang có thể truyền
 * `overrides` để dùng câu riêng của màn hình (ví dụ "Chưa đọc được file này" ở trang tải lên).
 */
import { ApiError, CLIENT_ERROR } from '@/api/client';

import { formatCredits } from './format';

export interface FriendlyError {
  title: string;
  text: string;
}

type FriendlyResolver = FriendlyError | ((error: ApiError) => FriendlyError);

const TRY_LATER = 'Bạn thử lại sau ít phút nhé.';

/** Thời gian chờ bằng lời: dưới 1 phút ghi giây, từ 1 phút ghi số phút làm tròn lên (không ghi "3326 giây"). */
function waitInWords(seconds: number): string {
  const total = Math.ceil(seconds);
  return total < 60 ? `${total} giây` : `${Math.ceil(total / 60)} phút`;
}

/** Tên ngôn ngữ cho LANGUAGE_NOT_SUPPORTED (details.detected_lang là mã whisper). */
const LANGUAGE_NAMES: Record<string, string> = {
  ja: 'tiếng Nhật',
  ko: 'tiếng Hàn',
  vi: 'tiếng Việt',
  fr: 'tiếng Pháp',
  de: 'tiếng Đức',
  es: 'tiếng Tây Ban Nha',
  pt: 'tiếng Bồ Đào Nha',
  it: 'tiếng Ý',
  ru: 'tiếng Nga',
  th: 'tiếng Thái',
  id: 'tiếng Indonesia',
  ms: 'tiếng Mã Lai',
  hi: 'tiếng Hindi',
  ar: 'tiếng Ả Rập',
  yue: 'tiếng Quảng Đông',
};

function num(details: Record<string, unknown>, key: string): number | null {
  const value = details[key];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

const STAGE_FAILURE: FriendlyError = {
  title: 'Hệ thống gặp sự cố khi xử lý video',
  text: 'Phần đã làm xong vẫn được giữ. Bạn thử lồng lại sau ít phút nhé.',
};

const MESSAGES: Record<string, FriendlyResolver> = {
  [CLIENT_ERROR.NETWORK]: { title: 'Mất kết nối', text: 'Bạn kiểm tra kết nối mạng rồi thử lại nhé.' },
  [CLIENT_ERROR.ABORTED]: { title: 'Đã huỷ', text: 'Yêu cầu đã được huỷ.' },
  [CLIENT_ERROR.BAD_RESPONSE]: { title: 'Hệ thống đang gặp trục trặc', text: TRY_LATER },
  UNAUTHORIZED: { title: 'Phiên đăng nhập đã hết hạn', text: 'Bạn đăng nhập lại để tiếp tục nhé.' },
  FORBIDDEN: { title: 'Bạn chưa có quyền làm việc này', text: 'Nếu cần, bạn liên hệ quản trị viên nhé.' },
  VALIDATION_ERROR: { title: 'Thông tin chưa hợp lệ', text: 'Bạn kiểm tra lại các ô vừa nhập nhé.' },
  INVALID_OPTIONS: { title: 'Lựa chọn chưa hợp lệ', text: 'Bạn chọn lại rồi thử lần nữa nhé.' },
  JOB_NOT_FOUND: {
    title: 'Không tìm thấy video này',
    text: 'Video có thể đã bị xoá. Bạn xem lại danh sách trong Dự án của tôi nhé.',
  },
  SEGMENT_NOT_FOUND: {
    title: 'Không tìm thấy câu này',
    text: 'Bạn tải lại trang để xem danh sách câu mới nhất nhé.',
  },
  SPEAKER_NOT_FOUND: {
    title: 'Không tìm thấy nhân vật này',
    text: 'Bạn tải lại trang để xem danh sách nhân vật mới nhất nhé.',
  },
  VOICE_NOT_FOUND: { title: 'Không tìm thấy giọng này', text: 'Giọng có thể đã bị xoá. Bạn chọn giọng khác nhé.' },
  TASK_NOT_FOUND: { title: 'Không tìm thấy yêu cầu này', text: 'Bạn thử lại thao tác nhé.' },
  ORDER_NOT_FOUND: { title: 'Không tìm thấy đơn này', text: 'Bạn xem lại lịch sử credit nhé.' },
  PACK_NOT_FOUND: { title: 'Không tìm thấy gói này', text: 'Bạn chọn gói khác nhé.' },
  OUTPUT_NOT_FOUND: { title: 'File này chưa sẵn sàng', text: 'Video cần lồng tiếng xong thì mới xem và tải được.' },
  ADDRESS_MATRIX_NOT_FOUND: {
    title: 'Ma trận xưng hô chưa sẵn sàng',
    text: 'Hệ thống chọn cách xưng hô khi dịch phụ đề. Bạn đợi video dịch xong rồi thử lại nhé.',
  },
  ADDRESS_MATRIX_NOT_APPROVED: {
    title: 'Cách xưng hô chưa sẵn sàng',
    text: 'Hệ thống đang chọn cách xưng hô cho các nhân vật. Bạn đợi ít phút rồi thử lại nhé.',
  },
  MOS_SESSION_NOT_FOUND: { title: 'Không tìm thấy phần bạn làm dở', text: 'Bạn bắt đầu lại từ đầu nhé.' },
  MOS_SET_CLOSED: { title: 'Khảo sát đã đóng', text: 'Cảm ơn bạn đã quan tâm.' },
  VERSION_CONFLICT: {
    title: 'Nội dung vừa được thay đổi',
    text: 'Bản trên máy chủ mới hơn bản bạn đang sửa. Bạn xem bản mới rồi sửa lại nhé.',
  },
  JOB_BUSY: { title: 'Video đang được xử lý', text: 'Bạn đợi xử lý xong rồi thử lại nhé.' },
  JOB_NOT_REVIEWABLE: { title: 'Video đang được xử lý', text: 'Bạn đợi xử lý xong rồi sửa tiếp nhé.' },
  JOB_NOT_AWAITING_SPEAKERS: {
    title: 'Video đã qua bước này',
    text: 'Bạn vẫn đổi được tên và giọng nhân vật, thay đổi được lưu ngay.',
  },
  JOB_NOT_CANCELLABLE: { title: 'Video đã dừng xử lý', text: 'Video này đã xong hoặc đã dừng nên không cần huỷ nữa.' },
  TASK_ALREADY_PENDING: { title: 'Yêu cầu trước vẫn đang chạy', text: 'Bạn đợi một chút rồi thử lại nhé.' },
  JOB_ARCHIVED: {
    title: 'Video này đã được lưu trữ',
    text: 'Bạn vẫn xem và tải được video nhưng không sửa hay lồng lại được nữa.',
  },
  SAMPLE_JOB_PROTECTED: {
    title: 'Không xoá được video mẫu',
    text: 'Video ví dụ có sẵn luôn được giữ lại để bạn xem thử.',
  },
  VOICE_IN_USE: { title: 'Giọng này đang được dùng', text: 'Bạn đổi giọng cho các nhân vật đang dùng giọng này trước nhé.' },
  QUEUE_FULL: (error) => {
    const limit = num(error.details, 'limit');
    if (error.details.scope === 'user') {
      return {
        title: `Bạn đang có ${limit ?? 2} video đang xử lý`,
        text: 'Bạn đợi một video xong rồi thử lại nhé, bạn chưa bị trừ credit nào.',
      };
    }
    return {
      title: 'Hệ thống đang bận, chưa nhận thêm video',
      text: 'Bạn thử lại sau ít phút nhé, bạn chưa bị trừ credit nào.',
    };
  },
  INSUFFICIENT_CREDITS: (error) => {
    const required = num(error.details, 'required');
    const balance = num(error.details, 'balance');
    return {
      title: 'Bạn chưa đủ credit',
      text:
        required !== null && balance !== null
          ? `Thao tác này cần ${formatCredits(required)}, bạn đang có ${formatCredits(balance)}. Nạp thêm để tiếp tục nhé.`
          : 'Bạn nạp thêm credit để tiếp tục nhé.',
    };
  },
  PRICE_CHANGED: (error) => {
    const actual = num(error.details, 'actual');
    return {
      title: 'Giá vừa thay đổi',
      text:
        actual !== null
          ? `Thao tác này giờ cần ${formatCredits(actual)}. Bạn xem lại rồi bấm lần nữa nhé.`
          : 'Bạn xem lại chi phí rồi bấm lần nữa nhé.',
    };
  },
  FILE_TOO_LARGE: { title: 'File lớn hơn mức cho phép', text: 'Bạn chọn file nhỏ hơn nhé.' },
  UNSUPPORTED_MEDIA_TYPE: { title: 'Chưa đọc được file này', text: 'Bạn chọn file đúng định dạng nhé.' },
  MEDIA_TOO_LONG: { title: 'Video dài quá 30 phút', text: 'Bạn cắt video ngắn hơn rồi tải lên lại nhé.' },
  MEDIA_PROBE_FAILED: (error) => ({
    title: 'Hệ thống không đọc được video này',
    text:
      error.details.reason === 'no_audio_stream'
        ? 'Video không có tiếng nên chưa lồng tiếng được.'
        : 'File có thể bị hỏng. Bạn thử xuất lại video rồi tải lên nhé.',
  }),
  VOICE_SAMPLE_INVALID: {
    title: 'Đoạn ghi âm chưa dùng được',
    text: 'Bạn chọn đoạn rõ lời của một người nói, dài 5 đến 15 giây nhé.',
  },
  CONSENT_REQUIRED: { title: 'Bạn cần xác nhận quyền dùng giọng', text: 'Bạn đánh dấu ô xác nhận rồi lưu lại nhé.' },
  SPEAKER_VOICE_MISSING: {
    title: 'Còn nhân vật chưa có giọng',
    text: 'Bạn chọn giọng cho nhân vật đó rồi lưu lại nhé.',
  },
  REVIEW_INCOMPLETE: {
    title: 'Còn câu chưa sẵn sàng để lồng tiếng',
    text: 'Bạn điền lời tiếng Việt cho mọi câu và chọn giọng cho mọi nhân vật rồi thử lại nhé.',
  },
  GPU_UNAVAILABLE: { title: 'Hệ thống đang chậm', text: 'Bạn thử lại sau ít phút nhé, video của bạn vẫn an toàn.' },
  DISK_FULL: { title: 'Hệ thống tạm hết chỗ lưu', text: 'Bạn thử lại sau nhé, bạn chưa bị trừ credit nào.' },
  RATE_LIMITED: (error) => ({
    title: 'Bạn đợi một chút rồi thử lại nhé',
    text:
      error.retryAfter !== null && error.retryAfter > 0
        ? `Bạn thử lại sau ${waitInWords(error.retryAfter)}.`
        : 'Bạn vừa thử nhiều lần liên tiếp.',
  }),
  INVALID_CREDENTIALS: { title: 'Email hoặc mật khẩu chưa đúng', text: 'Bạn kiểm tra lại rồi thử lần nữa nhé.' },
  ACCOUNT_LOCKED: { title: 'Tài khoản đang tạm khoá', text: 'Bạn liên hệ quản trị viên để được hỗ trợ nhé.' },
  EMAIL_TAKEN: { title: 'Email này đã có tài khoản.', text: 'Bạn đăng nhập bằng email này nhé.' },
  WEAK_PASSWORD: { title: 'Mật khẩu cần ít nhất 8 ký tự.', text: 'Bạn đặt mật khẩu dài hơn và khác email nhé.' },
  TOKEN_INVALID: { title: 'Liên kết đã hết hạn', text: 'Bạn gửi lại liên kết mới nhé.' },
  TOTP_REQUIRED: { title: 'Bạn nhập mã xác thực 6 số nhé', text: 'Mã nằm trong ứng dụng xác thực trên điện thoại của bạn.' },
  TOTP_INVALID: { title: 'Mã xác thực chưa đúng hoặc đã hết hạn', text: 'Bạn nhập mã mới nhất trong ứng dụng xác thực nhé.' },
  ORDER_EXPIRED: { title: 'Đơn đã hết hạn thanh toán', text: 'Bạn chọn gói lại nhé.' },
  ORDER_NOT_PENDING: { title: 'Đơn đã có kết quả', text: 'Bạn xem lại lịch sử credit nhé.' },
  PACK_INACTIVE: { title: 'Gói này đã ngừng bán', text: 'Bạn chọn gói khác nhé.' },
  INVOICE_NOT_AVAILABLE: { title: 'Hoá đơn chưa có', text: 'Hoá đơn có sau khi thanh toán thành công.' },
  RECEIPT_NOT_AVAILABLE: { title: 'Hoá đơn chưa có', text: 'Hoá đơn có sau khi thanh toán thành công.' },
  SIMULATION_DISABLED: { title: 'Thanh toán thử đang tắt', text: TRY_LATER },
  // Mã lỗi của khâu (job.error, task.error).
  NO_SPEECH_DETECTED: {
    title: 'Video không có lời thoại',
    text: 'Hệ thống không nghe thấy lời nói nào trong video này nên chưa lồng tiếng được.',
  },
  LANGUAGE_NOT_SUPPORTED: (error) => {
    const code = typeof error.details.detected_lang === 'string' ? error.details.detected_lang : '';
    const name = LANGUAGE_NAMES[code];
    return {
      title: name
        ? `Video nói ${name}, hiện hệ thống mới nhận tiếng Anh và tiếng Trung`
        : 'Video nói ngôn ngữ chưa hỗ trợ',
      text: 'Nếu video thật ra nói tiếng Anh hoặc tiếng Trung, bạn chọn đúng ngôn ngữ rồi lồng lại.',
    };
  },
  TTS_FAILED: { title: 'Chưa lồng được giọng', text: 'Bạn thử lồng lại hoặc chọn giọng khác nhé.' },
  GPU_OUT_OF_MEMORY: STAGE_FAILURE,
  MODEL_LOAD_FAILED: STAGE_FAILURE,
  WORKER_LOST: STAGE_FAILURE,
  STAGE_TIMEOUT: STAGE_FAILURE,
  FFMPEG_FAILED: STAGE_FAILURE,
};

const SERVER_TROUBLE: FriendlyError = { title: 'Hệ thống đang gặp trục trặc', text: TRY_LATER };
const NOT_FOUND: FriendlyError = { title: 'Không tìm thấy nội dung này', text: 'Bạn quay lại trang trước nhé.' };
const GENERIC: FriendlyError = { title: 'Chưa thực hiện được', text: TRY_LATER };

/**
 * Câu dễ hiểu cho một lỗi bất kỳ. Lỗi không phải ApiError (lỗi lập trình) cũng chỉ hiện câu chung.
 * `overrides` theo mã lỗi để trang dùng câu riêng.
 */
export function friendlyError(
  error: unknown,
  overrides?: Readonly<Record<string, FriendlyResolver>>,
): FriendlyError {
  if (!(error instanceof ApiError)) return GENERIC;
  const resolver = overrides?.[error.code] ?? MESSAGES[error.code];
  if (resolver) return typeof resolver === 'function' ? resolver(error) : resolver;
  if (error.status >= 500) return SERVER_TROUBLE;
  if (error.status === 404) return NOT_FOUND;
  return GENERIC;
}

/** Lỗi "không tìm thấy" (404) của API. */
export function isNotFoundError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}
