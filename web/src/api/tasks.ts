/**
 * Task lẻ (retranslate, shorten, synthesize, preview, address_suggest) và nghe thử giọng
 * (docs/spec/06-hợp-đồng-api--02-endpoint.md, mục "TTS và task lẻ").
 *
 * - POST /api/v1/tts/preview trả 202 kèm task_id; frontend hỏi GET /api/v1/tasks/{task_id} mỗi 2 giây vì preview
 *   theo voice_id không gắn job nên không có luồng SSE. Task gắn job thì sự kiện task.updated cũng vá cùng cache.
 * - Audio của preview phát qua GET /api/v1/tasks/{task_id}/audio (thẻ <audio> cùng origin tự gửi cookie).
 */
import { queryOptions } from '@tanstack/react-query';

import { api, ApiError, apiPath, apiUrl } from './client';
import { qk } from './queryKeys';
import type { ApiSchemas, ErrorBody, Task, TaskStatus } from './types';

/** Khoảng hỏi lại trạng thái task theo hợp đồng (2 giây). */
export const TASK_POLL_MS = 2_000;

/** Câu nghe thử tối đa 200 ký tự. */
export const PREVIEW_MAX_CHARS = 200;

/** 202 của POST /tts/preview. */
export type TaskAccepted = ApiSchemas['TaskAccepted'];

/** Body của POST /tts/preview: đúng một trong hai dạng voice_id hoặc job_id + speaker_id. */
export type TtsPreviewRequest =
  | { text: string; voice_id: string; seed?: number; adapter?: string }
  | { text: string; job_id: string; speaker_id: string; seed?: number; adapter?: string };

/** Task đã kết thúc (done hoặc failed): thôi hỏi lại. */
export function isTaskFinished(status: TaskStatus | null | undefined): boolean {
  return status === 'done' || status === 'failed';
}

/** POST /api/v1/tts/preview. */
export function requestTtsPreview(body: TtsPreviewRequest): Promise<TaskAccepted> {
  return api.post<TaskAccepted>('/tts/preview', body);
}

/**
 * GET /api/v1/tasks/{task_id}, tự hỏi lại mỗi 2 giây tới khi task xong hoặc lỗi. Dùng chung khoá với
 * `taskQuery` nên sự kiện task.updated (task gắn job) cập nhật cùng chỗ.
 */
export const taskPollingQuery = (taskId: string) =>
  queryOptions({
    queryKey: qk.tasks.detail(taskId),
    queryFn: ({ signal }) => api.get<Task>(apiPath`/tasks/${taskId}`, { signal }),
    refetchInterval: (query) => (isTaskFinished(query.state.data?.status) ? false : TASK_POLL_MS),
    refetchIntervalInBackground: true,
    staleTime: 0,
  });

/** URL phát audio của task preview. */
export function taskAudioUrl(taskId: string): string {
  return apiUrl(apiPath`/tasks/${taskId}/audio`);
}

/** Đọc `result.audio_url` và `result.duration` của task preview hoặc synthesize. */
export function taskAudioResult(task: Pick<Task, 'task_id' | 'result'>): { url: string; duration: number | null } {
  const result = task.result ?? {};
  const url = typeof result.audio_url === 'string' && result.audio_url ? result.audio_url : taskAudioUrl(task.task_id);
  const duration = typeof result.duration === 'number' && Number.isFinite(result.duration) ? result.duration : null;
  return { url, duration };
}

/** Lỗi của task (mã lỗi khâu) dưới dạng ApiError để trang đổi thành câu dễ hiểu bằng friendlyError. */
export function taskErrorAsApiError(error: ErrorBody): ApiError {
  return new ApiError({ status: 0, code: error.code, message: error.message, details: error.details });
}
