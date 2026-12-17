/**
 * Kiểu dữ liệu của Hợp đồng API (docs/spec/06-hợp-đồng-api--*) mà phần nền của web dùng tới.
 *
 * Viết tay theo đúng tên trường snake_case của hợp đồng vì schema.d.ts (sinh bằng `npm run gen:api` từ
 * OpenAPI của server) hiện còn là bản giữ chỗ. Khi OpenAPI có đủ, có thể đổi từng kiểu ở đây thành alias
 * `components['schemas']['...']` mà không phải sửa nơi dùng. Trang nào cần thêm kiểu thì thêm vào cuối file
 * theo cùng cách đặt tên.
 *
 * Toàn bộ kiểu sinh từ OpenAPI có ở `ApiSchemas` (ví dụ `ApiSchemas['SegmentTaskAccepted']`); trang mới nên
 * dùng thẳng các kiểu đó. Các kiểu viết tay dưới đây đã được đối chiếu với OpenAPI (ADR 0620, 0601, 0660).
 */

import type { components } from './schema';

/** Mọi schema của OpenAPI server (sinh bằng `npm run gen:api`). */
export type ApiSchemas = components['schemas'];

/* ------------------------------------------------------------------ chung */

/** Thời điểm ISO 8601 UTC, ví dụ "2026-10-07T10:35:02Z". */
export type IsoDateTime = string;

/** Ngày dạng 2026-10-01 (lọc from/to, usage_by_day). */
export type IsoDate = string;

/** Lỗi trong body: `{"error": {"code", "message", "details"}}`. */
export interface ErrorBody {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface ErrorEnvelope {
  error: ErrorBody;
}

/** Danh sách có phân trang: items, page, page_size, total. */
export interface Paginated<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}

/** Danh sách nhỏ không phân trang (speakers): chỉ có items. */
export interface ItemList<T> {
  items: T[];
}

/** Cảnh báo trả kèm response thành công (hiện có VI_TOO_LONG). */
export interface ApiWarning {
  code: string;
  segment_id?: string;
  [key: string]: unknown;
}

/* ------------------------------------------------------------------ tài khoản */

export type UserRole = 'user' | 'admin';
export type UserStatus = 'active' | 'locked';

export interface CreditsSummary {
  balance: number;
  held: number;
  low_balance: boolean;
}

/** GET /api/v1/auth/me */
export interface Me {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  status: UserStatus;
  email_verified: boolean;
  credits: CreditsSummary;
  created_at: IsoDateTime;
}

/** POST /api/v1/auth/login (200) */
export interface LoginResponse {
  user: Pick<Me, 'id' | 'email' | 'display_name' | 'role' | 'status'>;
  credits: CreditsSummary;
}

/** GET /api/v1/admin/auth/me; POST /api/v1/admin/auth/login trả thêm email. */
export interface AdminMe {
  user: {
    id: string;
    display_name: string;
    role: 'admin';
    email?: string;
  };
  expires_at: IsoDateTime;
}

/** GET /api/v1/credits/balance */
export interface CreditsBalance {
  balance: number;
  held: number;
  minutes_available: number;
  credits_per_minute: number;
  low_balance: boolean;
  low_balance_threshold: number;
}

/* ------------------------------------------------------------------ job */

export const JOB_STATUSES = [
  'queued',
  'running',
  'awaiting_speakers',
  'awaiting_review',
  'completed',
  'failed',
  'cancelled',
] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];

/** Bảy khâu theo thứ tự cố định. */
export const STAGE_NAMES = ['extract', 'separate', 'asr', 'diarize', 'translate', 'tts', 'mix'] as const;
export type StageName = (typeof STAGE_NAMES)[number];

export type StageStatus = 'pending' | 'running' | 'done' | 'failed' | 'skipped';

export interface Stage {
  name: StageName;
  status: StageStatus;
  progress: number;
  started_at: IsoDateTime | null;
  finished_at: IsoDateTime | null;
  elapsed_sec: number | null;
  message: string | null;
  error: ErrorBody | null;
}

export type SourceLang = 'auto' | 'en' | 'zh';

export interface JobOptions {
  source_lang: SourceLang;
  diarize: { enabled: boolean; min_speakers: number | null; max_speakers: number | null };
  translation: {
    adapter: string;
    max_chars_per_second: number;
    /** vi_min_syllables = ceil(min_fill × vi_max_syllables), mặc định 0,7 (ADR 0993). */
    min_fill?: number;
    glossary: { src: string; vi: string }[];
  };
  tts: { adapter: string; duration_mode: 1 | 2 | 3; default_voice: string };
  mix: { ducking_db: number; max_atempo: number; burn_subtitles: boolean };
}

export type BillingKind = 'dub' | 'new_version' | 'rerender' | 'exempt';
export type BillingStatus = 'held' | 'charged' | 'released' | 'free' | 'exempt';

export interface JobBilling {
  kind: BillingKind;
  status: BillingStatus;
  credits: number;
  run_no: number;
  hold_id: string | null;
}

export type AddressMatrixStatus = 'suggesting' | 'ready';

export interface JobAddressMatrixSummary {
  status: AddressMatrixStatus;
  version: number;
  approved_version: number | null;
}

/** Một nhân vật máy hiểu được từ kịch bản (ADR 1011). */
export interface StoryCharacter {
  name: string | null;
  gender: string | null;
  age_group: string | null;
  role: string | null;
  description: string | null;
}

/** Quan hệ và vai vế giữa hai nhân vật (ADR 1011); a, b, senior là speaker_id. */
export interface StoryRelation {
  a: string;
  b: string;
  type: string | null;
  detail: string | null;
  senior: string | null;
  formality: string | null;
  a_calls_b: string | null;
  b_calls_a: string | null;
  a_self: string | null;
  b_self: string | null;
}

export interface JobStory {
  summary: string | null;
  setting: string | null;
  genre: string | null;
  era: string | null;
  tone: string | null;
  address_style: string | null;
  characters: Record<string, StoryCharacter>;
  relations: StoryRelation[];
}

/** Lý do job dừng chờ sửa trước khi lồng giọng (ADR 1010). */
export type PauseReason = 'tts_unavailable' | 'segments_bad_time' | 'speakers_without_voice';

/** GET /api/v1/jobs/{job_id} */
export interface Job {
  id: string;
  title: string;
  owner_id: string;
  status: JobStatus;
  current_stage: StageName | null;
  progress: number;
  queue_position: number | null;
  cancel_requested: boolean;
  detected_lang: string | null;
  detected_lang_prob: number | null;
  run_no: number;
  outputs_stale: boolean;
  /**
   * Job dừng ở awaiting_review vì chưa lồng tiếng tiếp được (ADR 1010): adapter giọng đọc chưa sẵn sàng, có câu sai
   * thời gian, hoặc nhân vật chưa có giọng. null khi job không dừng vì lý do này.
   */
  pause_reason: PauseReason | null;
  has_video: boolean;
  is_sample: boolean;
  archived: boolean;
  options: JobOptions;
  /** duration null khi chưa đọc được độ dài (cột jobs.duration cho phép NULL). */
  input: { filename: string; size_bytes: number; duration: number | null };
  counts: { segments: number; speakers: number };
  address_matrix: JobAddressMatrixSummary | null;
  /** Máy đọc hiểu kịch bản và vai vế (ADR 1011); null khi chưa đọc. */
  story?: JobStory | null;
  /** Đoạn có tiếng người mà máy chưa nhận ra lời; video phát tiếng gốc ở đó (ADR 1013). */
  uncovered_speech?: { start: number; end: number }[];
  stages: Stage[];
  billing: JobBilling | null;
  credits_spent: number;
  error: ErrorBody | null;
  thumbnail_url: string | null;
  created_at: IsoDateTime;
  started_at: IsoDateTime | null;
  finished_at: IsoDateTime | null;
  updated_at: IsoDateTime;
}

/** Mục của GET /api/v1/jobs: bản rút gọn, không có stages và options. */
export interface JobListItem {
  id: string;
  title: string;
  status: JobStatus;
  current_stage: StageName | null;
  progress: number;
  queue_position: number | null;
  source_lang: SourceLang;
  detected_lang: string | null;
  duration: number | null;
  has_video: boolean;
  is_sample: boolean;
  archived: boolean;
  outputs_stale: boolean;
  error_code: string | null;
  billing: JobBilling | null;
  credits_spent: number;
  thumbnail_url: string | null;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
}

export type JobStatusCounts = Record<JobStatus, number>;

export interface JobListResponse extends Paginated<JobListItem> {
  status_counts: JobStatusCounts;
}

export type JobSort = 'newest' | 'oldest' | 'title' | 'longest';

/** Tham số của GET /api/v1/jobs. status nhiều giá trị ngăn bằng dấu phẩy. */
export interface JobListParams {
  page?: number;
  page_size?: number;
  status?: readonly JobStatus[];
  q?: string;
  sort?: JobSort;
}

/** GET /api/v1/me/dashboard */
export interface Dashboard {
  balance: number;
  held: { credits: number; jobs: number };
  usage_by_day: { date: IsoDate; credits: number }[];
  usage_total: number;
  status_counts: JobStatusCounts;
  total_jobs: number;
  recent_jobs: {
    id: string;
    title: string;
    status: JobStatus;
    duration: number | null;
    current_stage: StageName | null;
    error_code?: string | null;
    thumbnail_url: string | null;
    created_at: IsoDateTime;
  }[];
}

/* ------------------------------------------------------------------ câu thoại, nhân vật, xưng hô */

export interface SegmentFlags {
  /** Lời Việt nhiều âm tiết hơn vi_max_syllables, hoặc giọng vẫn dài hơn khe (ADR 0993). */
  too_long: boolean;
  /** Lời Việt ít âm tiết hơn vi_min_syllables: ngắn hơn nhiều so với câu gốc. */
  too_short: boolean;
  overlap: boolean;
  low_confidence: boolean;
  address_mismatch: boolean;
  /** Máy nghe lại giọng Việt thấy vẫn đọc chưa khớp lời sau khi đọc lại (ADR 1014). */
  voice_mismatch?: boolean;
  /**
   * Model âm học chắc nhưng LLM đọc kịch bản cho là người khác: giữ người nói của âm học, cần người dùng duyệt
   * (ADR 1017). false khi người dùng đã chọn người nói hoặc câu giữ tiếng gốc.
   */
  speaker_conflict?: boolean;
}

/** Ai quyết người nói của câu (ADR 1017): model âm học, LLM đọc kịch bản hay người dùng. */
export type SpeakerSource = 'acoustic' | 'llm' | 'user';

/** Kết quả máy nghe lại giọng Việt của lần sinh được giữ (ADR 1014). */
export interface SegmentTtsVerify {
  ok: boolean;
  /** Tỉ lệ ký tự sai so với lời Việt. */
  cer: number;
  /** Câu máy nghe được. */
  asr_text: string | null;
  attempts: number;
}

/** Lý do LLM đề nghị sửa câu khi soát bản dịch (ADR 1012). */
export type ReviewCategory = 'meaning' | 'address' | 'omission' | 'terminology' | 'naturalness';

/** Đề nghị sửa của lượt LLM soát bản dịch: applied là máy đã thay lời, không thì chỉ gợi ý. */
export interface SegmentReview {
  category: ReviewCategory;
  applied: boolean;
  previous_vi: string | null;
  suggested_vi: string | null;
  reject_reason: 'too_long' | 'too_short' | 'address' | 'glossary' | null;
  note: string | null;
}

export interface SegmentTts {
  status: 'pending' | 'running' | 'done' | 'failed';
  stale: boolean;
  audio_url: string | null;
  duration: number | null;
  target_duration: number | null;
  duration_mode: number | null;
  speed: number | null;
  verify?: SegmentTtsVerify | null;
}

export interface Segment {
  id: string;
  idx: number;
  start: number;
  end: number;
  duration: number;
  speaker: string | null;
  /** Ai quyết người nói (ADR 1017); null khi chưa biết (job cũ, diarize không có bước LLM). */
  speaker_source?: SpeakerSource | null;
  /** Độ tin 0..1 của người nói máy gán; null khi chưa biết hoặc người dùng đã chọn. */
  speaker_confidence?: number | null;
  /** Lý do ngắn của LLM khi đổi người nói hoặc khi mâu thuẫn với âm học. */
  speaker_reason?: string | null;
  addressee: string | null;
  text: string;
  words: { w: string; start: number; end: number }[];
  vi: string | null;
  vi_max_chars: number;
  /**
   * Số âm tiết tối đa: giọng TTS đọc hết trong thời gian nhân vật nói thật, theo nhịp câu gốc khi diễn viên nói
   * nhanh hơn giọng; không vượt floor(độ dài khe / tốc độ nói của giọng) (ADR 0993, 0998).
   */
  vi_max_syllables: number;
  /** Số âm tiết nên có tối thiểu: ceil(min_fill × số âm tiết đọc hết thời gian nói thật). */
  vi_min_syllables: number;
  asr_confidence: number | null;
  flags: SegmentFlags;
  vi_edited: boolean;
  timing_edited: boolean;
  translation: { stale: boolean; reviewed?: boolean; review?: SegmentReview | null };
  version: number;
  tts: SegmentTts | null;
  /**
   * Câu không lời (tiếng hét, tiếng cười, cảm thán): không dịch, không lồng tiếng, video giữ giọng gốc ở khoảng này;
   * vi là null (ADR 0997). Máy chủ luôn gửi; thiếu (dữ liệu cũ trong cache) coi như false.
   */
  keep_original?: boolean;
  /** Ai quyết định giữ tiếng gốc: luật, mô hình dịch hay người dùng; null khi chưa ai quyết định. */
  keep_original_by?: 'rule' | 'llm' | 'user' | null;
}

export type SegmentList = Paginated<Segment>;

/** Bộ lọc tuỳ chọn của GET /api/v1/jobs/{job_id}/segments. */
export interface SegmentListParams {
  speaker?: string;
  /** Cờ của câu, hoặc keep_original: câu giữ tiếng gốc. */
  flag?: keyof SegmentFlags | 'keep_original';
  stale?: boolean;
}

/** "peer" là ngang hàng (ADR 0620). */
export interface SpeakerRelation {
  age_group: 'older' | 'younger' | 'peer' | null;
  gender: 'male' | 'female' | null;
  role: 'superior' | 'subordinate' | 'peer' | null;
}

export type VoiceMode = 'clone' | 'clone_per_line' | 'voice';

export interface Speaker {
  id: string;
  label: string;
  name: string;
  relation: SpeakerRelation | null;
  segment_count: number;
  total_speech: number;
  voice_mode: VoiceMode;
  voice_id: string | null;
  ref: {
    audio_url: string | null;
    spans: { start: number; end: number }[];
    duration: number | null;
    source: 'auto' | 'manual' | 'upload';
  } | null;
}

export type SpeakerList = ItemList<Speaker>;

export interface AddressCell {
  from: string;
  /** speaker_id hoặc "all" (cột Cả nhóm). */
  to: string;
  /** null khi cặp có 0 câu (ADR 0620); PUT gửi null để trả về gợi ý. */
  term: string | null;
  suggested_term: string | null;
  edited: boolean;
  line_count: number;
}

/** GET /api/v1/jobs/{job_id}/address-matrix */
export interface AddressMatrix {
  job_id: string;
  version: number;
  status: AddressMatrixStatus;
  approved_version: number | null;
  speakers: { id: string; name: string; relation: SpeakerRelation | null }[];
  self_terms: Record<string, string>;
  suggested_self_terms: Record<string, string>;
  cells: AddressCell[];
}

/* ------------------------------------------------------------------ task lẻ */

export type TaskAction = 'retranslate' | 'shorten' | 'synthesize' | 'preview' | 'address_suggest';
export type TaskStatus = 'queued' | 'running' | 'done' | 'failed';

/** GET /api/v1/tasks/{task_id} */
export interface Task {
  task_id: string;
  action: TaskAction;
  status: TaskStatus;
  job_id: string | null;
  segment_id: string | null;
  result: Record<string, unknown> | null;
  error: ErrorBody | null;
  eta_hint: string | null;
  queue_position?: number | null;
  /** Tiến độ 0–1 khi máy chủ có gửi (hộp "Đang chuẩn bị ma trận xưng hô"). */
  progress?: number | null;
  created_at: IsoDateTime;
  finished_at: IsoDateTime | null;
}

/* ------------------------------------------------------------------ credit */

export type LedgerCategory = 'topup' | 'usage' | 'refund' | 'adjustment';
/** 'expire' thuộc nhóm adjustment (ADR 0601). */
export type LedgerType =
  | 'signup_bonus'
  | 'purchase'
  | 'hold'
  | 'release'
  | 'adjust'
  | 'purchase_reversal'
  | 'expire';
export type HoldStatus = 'held' | 'charged' | 'released';

/** Một dòng của GET /api/v1/credits/ledger và GET /api/v1/admin/users/{user_id}/ledger. */
export interface LedgerItem {
  id: string;
  category: LedgerCategory;
  type: LedgerType;
  amount: number;
  balance_after: number;
  hold_status: HoldStatus | null;
  description: string;
  job: { id: string; title: string; run_no: number } | null;
  order_id: string | null;
  reason: string | null;
  /** Chỉ có ở khu quản trị, dòng adjust và purchase_reversal. */
  actor?: { id: string; display_name: string } | null;
  created_at: IsoDateTime;
}

export type LedgerPage = Paginated<LedgerItem>;

export interface LedgerParams {
  category?: LedgerCategory;
  from?: IsoDate;
  to?: IsoDate;
  page?: number;
  page_size?: number;
}

/* ------------------------------------------------------------------ hệ thống */

export type HealthStatus = 'ok' | 'degraded' | 'down';

/** GET /api/v1/health (200 ok|degraded, 503 down cùng dạng body). */
export interface Health {
  status: HealthStatus;
  checks: Record<string, string>;
  gpu_last_heartbeat: IsoDateTime | null;
  time: IsoDateTime;
}
