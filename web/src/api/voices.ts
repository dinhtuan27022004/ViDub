/**
 * Thư viện giọng và nghe thử (docs/spec/06-hợp-đồng-api--02-endpoint.md: POST/GET /voices, PATCH/DELETE
 * /voices/{voice_id}, GET /voices/{voice_id}/audio, POST /tts/preview, GET /tasks/{task_id}, GET /system/capabilities).
 * Dữ liệu trong cache đúng bằng body của API.
 */
import { queryOptions } from '@tanstack/react-query';

import { api, apiPath, apiUrl, request, upload, type UploadProgress } from './client';
import { qk, type VoiceListParams } from './queryKeys';
import type { ApiSchemas, Paginated, Task } from './types';

/** Một giọng (ADR 0640: một dạng cho POST, GET, PATCH). */
export type Voice = ApiSchemas['VoiceOut'];
export type VoiceGender = NonNullable<Voice['gender']>;
export type VoiceList = Paginated<Voice>;

/** Response 202 của mọi endpoint tạo task lẻ (ADR 0641). */
export type TaskAccepted = ApiSchemas['TaskAccepted'];
export type TtsPreviewBody = ApiSchemas['TtsPreviewRequest'];

/** GET /api/v1/system/capabilities */
export type Capabilities = ApiSchemas['CapabilitiesResponse'];
export type TtsAdapterCapability = ApiSchemas['TtsAdapterCapability'];

/** Thư viện nhỏ nên trang gọi một lần với page_size=200 (tối đa của API). */
export const VOICE_LIBRARY_PAGE_SIZE = 200;

/** Tham số mặc định của trang Giọng đọc: lấy hết, mới thêm trước. */
export const VOICE_LIBRARY_PARAMS: VoiceListParams = { page: 1, page_size: VOICE_LIBRARY_PAGE_SIZE, sort: '-created_at' };

export const voicesQuery = (params: VoiceListParams = VOICE_LIBRARY_PARAMS) =>
  queryOptions({
    queryKey: qk.voices.list(params),
    queryFn: ({ signal }) =>
      api.get<VoiceList>('/voices', {
        signal,
        query: {
          q: params.q?.trim() ? params.q.trim() : undefined,
          gender: params.gender,
          sort: params.sort,
          page: params.page,
          page_size: params.page_size,
        },
      }),
  });

/** Cấu hình hệ thống: adapter TTS đang có, giới hạn mẫu giọng và độ dài câu nghe thử. */
export const capabilitiesQuery = () =>
  queryOptions({
    queryKey: qk.system.capabilities(),
    queryFn: ({ signal }) => api.get<Capabilities>('/system/capabilities', { signal }),
    staleTime: 5 * 60_000,
  });

/** Đường dẫn audio của một giọng (thẻ <audio> cùng origin tự gửi cookie phiên). */
export function voiceAudioUrl(voiceId: string): string {
  return apiUrl(apiPath`/voices/${voiceId}/audio`);
}

export interface VoiceUpdateBody {
  name?: string;
  gender?: VoiceGender | null;
}

/** Đổi tên hoặc loại giọng (chỉ giọng của mình; không đánh dấu tts_stale ở job nào). */
export function updateVoice(voiceId: string, body: VoiceUpdateBody): Promise<Voice> {
  return api.patch<Voice>(apiPath`/voices/${voiceId}`, body);
}

/**
 * Xoá giọng. force=false mà còn nhân vật dùng giọng thì 409 VOICE_IN_USE (details.speakers); force=true đưa các
 * nhân vật đó về clone rồi xoá (409 JOB_NOT_REVIEWABLE khi có job đang chạy dùng giọng).
 */
export async function deleteVoice(voiceId: string, force = false): Promise<void> {
  await api.delete(apiPath`/voices/${voiceId}`, { query: { force } });
}

/** Nhân vật đang dùng giọng, lấy từ details.speakers của 409 VOICE_IN_USE. */
export interface VoiceUsage {
  job_id: string;
  speaker_id: string;
}

export function voiceUsageFromDetails(details: Record<string, unknown>): VoiceUsage[] {
  const raw = details.speakers;
  if (!Array.isArray(raw)) return [];
  const out: VoiceUsage[] = [];
  for (const item of raw as unknown[]) {
    if (item && typeof item === 'object' && 'job_id' in item && 'speaker_id' in item) {
      const { job_id: jobId, speaker_id: speakerId } = item;
      if (typeof jobId === 'string' && typeof speakerId === 'string') out.push({ job_id: jobId, speaker_id: speakerId });
    }
  }
  return out;
}

export interface VoiceUploadFields {
  file: File;
  name: string;
  gender: VoiceGender | null;
  /** "Lời của đoạn mẫu", cần cho adapter có needs_ref_text. */
  refText: string;
  /** Câu xác nhận quyền dùng giọng cùng ghi chú. */
  consentNote: string;
}

export interface VoiceUploadOptions {
  signal?: AbortSignal;
  onProgress?: (progress: UploadProgress) => void;
  onUploaded?: () => void;
}

/** POST /api/v1/voices (multipart): 201 trả giọng mới. Trường tuỳ chọn để trống thì không gửi. */
export async function uploadVoice(fields: VoiceUploadFields, options: VoiceUploadOptions = {}): Promise<Voice> {
  const form = new FormData();
  form.append('file', fields.file, fields.file.name);
  form.append('name', fields.name.trim());
  if (fields.gender) form.append('gender', fields.gender);
  if (fields.refText.trim()) form.append('ref_text', fields.refText.trim());
  form.append('consent_note', fields.consentNote);
  const result = await upload<Voice>('/voices', form, options);
  return result.data;
}

/** POST /api/v1/tts/preview: 202, task vào hàng đợi gpu_interactive. Miễn phí. */
export async function startTtsPreview(body: TtsPreviewBody): Promise<TaskAccepted> {
  const res = await request<TaskAccepted>('/tts/preview', { method: 'POST', json: body });
  return res.data;
}

/** Task đang chờ hoặc đang chạy thì hỏi lại mỗi 2 giây (preview theo voice_id không có luồng SSE). */
export const TASK_POLL_MS = 2000;

export function isTaskFinished(task: Pick<Task, 'status'> | undefined): boolean {
  return task?.status === 'done' || task?.status === 'failed';
}

/** Kết quả của task preview/synthesize (ADR 0641). */
export interface AudioTaskResult {
  audio_url: string;
  duration: number;
  adapter: string;
}

export function audioTaskResult(task: Task | undefined): AudioTaskResult | null {
  const result = task?.result;
  if (!result) return null;
  const { audio_url: audioUrl, duration, adapter } = result;
  if (typeof audioUrl !== 'string') return null;
  return {
    audio_url: audioUrl,
    duration: typeof duration === 'number' ? duration : 0,
    adapter: typeof adapter === 'string' ? adapter : '',
  };
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Đã huỷ', 'AbortError'));
      return;
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException('Đã huỷ', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

export interface WaitTaskOptions {
  signal?: AbortSignal;
  /** Gọi mỗi lần hỏi được trạng thái (queued → running → done/failed). */
  onUpdate?: (task: Task) => void;
  intervalMs?: number;
}

/**
 * Hỏi GET /tasks/{task_id} mỗi 2 giây tới khi task done hoặc failed rồi trả task đó. Huỷ bằng `signal` thì ném
 * lỗi AbortError (ApiError ABORTED khi đang gọi API).
 */
export async function waitForTask(taskId: string, options: WaitTaskOptions = {}): Promise<Task> {
  const interval = options.intervalMs ?? TASK_POLL_MS;
  for (;;) {
    await sleep(interval, options.signal);
    const task = await api.get<Task>(apiPath`/tasks/${taskId}`, { signal: options.signal });
    options.onUpdate?.(task);
    if (isTaskFinished(task)) return task;
  }
}
