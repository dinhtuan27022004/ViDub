/**
 * Sự kiện SSE của GET /api/v1/jobs/{job_id}/events (docs/spec/06-hợp-đồng-api--03-sự-kiện-thời-gian-thực-sse.md).
 * Mỗi sự kiện có tên (dòng `event:`) và data là JSON trên một dòng; id lấy từ Redis Stream.
 */
import type {
  AddressCell,
  AddressMatrix,
  AddressMatrixStatus,
  BillingKind,
  ErrorBody,
  HoldStatus,
  IsoDateTime,
  JobStatus,
  Segment,
  Speaker,
  Stage,
  StageName,
  TaskAction,
  TaskStatus,
} from './types';

/** Trạng thái job đổi hoặc cancel_requested bật; mỗi lần kết nối có một ảnh chụp không id, previous null. */
export interface JobStatusEvent {
  job_id: string;
  status: JobStatus;
  previous: JobStatus | null;
  progress: number;
  current_stage: StageName | null;
  queue_position: number | null;
  cancel_requested: boolean;
  run_no: number;
  outputs_stale: boolean;
  error: ErrorBody | null;
  /** Ảnh chụp lúc kết nối có thể kèm đủ 7 khâu. */
  stages?: Stage[];
  at: IsoDateTime;
}

export interface StageStartedEvent {
  job_id: string;
  stage: StageName;
  run_no: number;
  adapter: string;
  message: string | null;
  at: IsoDateTime;
}

export interface StageProgressEvent {
  job_id: string;
  stage: StageName;
  progress: number;
  job_progress: number;
  message: string | null;
  at: IsoDateTime;
}

export interface StageCompletedEvent {
  job_id: string;
  stage: StageName;
  status: 'done' | 'skipped';
  elapsed_sec: number | null;
  job_progress: number;
  summary: Record<string, number> | null;
  at: IsoDateTime;
}

export interface StageFailedEvent {
  job_id: string;
  stage: StageName;
  error: ErrorBody;
  at: IsoDateTime;
}

/** segment là bản đầy đủ để áp thẳng vào cache. */
export interface SegmentUpdatedEvent {
  job_id: string;
  segment_id: string;
  fields: string[];
  task_id?: string | null;
  segment: Segment;
}

/** speaker null khi nhân vật bị gộp vào nhân vật khác. */
export interface SpeakerUpdatedEvent {
  job_id: string;
  speaker_id: string;
  fields: string[];
  affected_segments?: number;
  speaker: Speaker | null;
}

export interface TaskUpdatedEvent {
  job_id: string;
  task_id: string;
  action: TaskAction;
  status: TaskStatus;
  segment_id: string | null;
  speaker_id?: string | null;
  queue_position: number | null;
  eta_hint: string | null;
  progress?: number | null;
  result: Record<string, unknown> | null;
  error: ErrorBody | null;
  at: IsoDateTime;
}

/**
 * Ma trận xưng hô đổi (gợi ý xong, PUT, approve). Hợp đồng ghi hai dạng: bản đầy đủ trong `matrix`,
 * hoặc phần thay đổi (`changed_cells`, `stale_segments` là mảng id hoặc số câu). Web nhận cả hai.
 */
export interface AddressMatrixUpdatedEvent {
  job_id: string;
  reason?: string;
  version: number;
  status: AddressMatrixStatus;
  approved_version?: number | null;
  changed_cells?: AddressCell[];
  stale_segments?: string[] | number;
  matrix?: AddressMatrix;
  at: IsoDateTime;
}

/** Khoản giữ credit của job đổi trạng thái; balance và held là số dư mới của tài khoản. */
export interface CreditUpdatedEvent {
  job_id: string;
  run_no: number;
  kind: BillingKind;
  status: HoldStatus;
  credits: number;
  hold_id: string | null;
  balance: number;
  held: number;
  at: IsoDateTime;
}

export interface PingEvent {
  at: IsoDateTime;
}

export interface JobEventMap {
  'job.status': JobStatusEvent;
  'stage.started': StageStartedEvent;
  'stage.progress': StageProgressEvent;
  'stage.completed': StageCompletedEvent;
  'stage.failed': StageFailedEvent;
  'segment.updated': SegmentUpdatedEvent;
  'speaker.updated': SpeakerUpdatedEvent;
  'task.updated': TaskUpdatedEvent;
  'address_matrix.updated': AddressMatrixUpdatedEvent;
  'credit.updated': CreditUpdatedEvent;
  ping: PingEvent;
}

export type JobEventName = keyof JobEventMap;

export const JOB_EVENT_NAMES = [
  'job.status',
  'stage.started',
  'stage.progress',
  'stage.completed',
  'stage.failed',
  'segment.updated',
  'speaker.updated',
  'task.updated',
  'address_matrix.updated',
  'credit.updated',
  'ping',
] as const satisfies readonly JobEventName[];

/** Một sự kiện đã đọc: tên, data đã parse và id (null với ảnh chụp job.status và ping). */
export type JobEvent = {
  [K in JobEventName]: { type: K; data: JobEventMap[K]; id: string | null };
}[JobEventName];
