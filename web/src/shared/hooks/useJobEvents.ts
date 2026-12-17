/**
 * Nghe luồng SSE GET /api/v1/jobs/{job_id}/events của một job và áp mọi sự kiện vào cache TanStack Query
 * (job.status, stage.*, segment.updated, speaker.updated, address_matrix.updated, task.updated,
 * credit.updated). Trang chỉ cần dùng query như thường (jobQuery, segmentsQuery...) là tự cập nhật.
 *
 * Cách dùng:
 * ```tsx
 * const { connection } = useJobEvents(jobId, {
 *   handlers: {
 *     'job.status': (e) => { if (e.status === 'awaiting_speakers') navigate(paths.jobSpeakers(jobId)); },
 *     'task.updated': (e) => { if (e.task_id === pendingTask) setProgress(e.progress ?? 0); },
 *   },
 * });
 * ```
 * Handler luôn chạy sau khi cache đã được vá. Kết nối mở khi `jobId` có giá trị và `enabled` khác false,
 * tự đóng khi rời trang.
 */
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import { apiPath, apiUrl, isApiError } from '@/api/client';
import type { JobEvent, JobEventMap, JobEventName } from '@/api/events';
import { jobQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { Job } from '@/api/types';

import { applyJobEvent, resyncJob } from './jobEventCache';
import { JobEventStream, type EventSourceFactory, type JobEventConnection } from './jobEventStream';

export type { JobEventConnection } from './jobEventStream';

export type JobEventHandlers = {
  [K in JobEventName]?: (data: JobEventMap[K], meta: { id: string | null }) => void;
} & {
  /** Dữ liệu của job vừa được tải lại sau khi nối lại bằng kết nối mới. */
  onResync?: () => void;
};

export interface UseJobEventsOptions {
  enabled?: boolean;
  handlers?: JobEventHandlers;
  /** Chỉ dùng trong test. */
  eventSourceFactory?: EventSourceFactory;
}

export interface UseJobEventsResult {
  connection: JobEventConnection;
}

function dispatch(handlers: JobEventHandlers | undefined, event: JobEvent): void {
  const handler = handlers?.[event.type] as ((data: unknown, meta: { id: string | null }) => void) | undefined;
  handler?.(event.data, { id: event.id });
}

/**
 * Hỏi GET /api/v1/jobs/{job_id} khi SSE lỗi: cập nhật cache; trạng thái hoặc khâu đổi thì tải lại dữ liệu con.
 * Job không còn (404), hết phiên (401) hay không có quyền (403) thì dừng.
 */
async function pollJob(client: QueryClient, jobId: string): Promise<'continue' | 'stop'> {
  const before = client.getQueryData<Job>(qk.jobs.detail(jobId));
  try {
    const job = await client.query({ ...jobQuery(jobId), staleTime: 0, retry: false });
    if (before && (before.status !== job.status || before.current_stage !== job.current_stage)) {
      void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
      void client.invalidateQueries({ queryKey: qk.jobs.speakers(jobId), exact: true });
      void client.invalidateQueries({ queryKey: qk.jobs.addressMatrix(jobId), exact: true });
      void client.invalidateQueries({ queryKey: qk.jobs.outputs(jobId), exact: true });
    }
    return 'continue';
  } catch (error) {
    if (isApiError(error) && [401, 403, 404].includes(error.status)) return 'stop';
    return 'continue';
  }
}

export function useJobEvents(jobId: string | null | undefined, options: UseJobEventsOptions = {}): UseJobEventsResult {
  const client = useQueryClient();
  const enabled = options.enabled ?? true;
  const factory = options.eventSourceFactory;
  const handlersRef = useRef<JobEventHandlers | undefined>(options.handlers);
  const [connection, setConnection] = useState<JobEventConnection>('closed');

  useEffect(() => {
    handlersRef.current = options.handlers;
  });

  useEffect(() => {
    if (!jobId || !enabled) return undefined;
    const stream = new JobEventStream({
      url: apiUrl(apiPath`/jobs/${jobId}/events`),
      ...(factory ? { eventSourceFactory: factory } : {}),
      onEvent: (event) => {
        applyJobEvent(client, event);
        dispatch(handlersRef.current, event);
      },
      onStateChange: setConnection,
      onResync: () => {
        resyncJob(client, jobId);
        handlersRef.current?.onResync?.();
      },
      poll: () => pollJob(client, jobId),
    });
    stream.start();
    return () => stream.stop();
  }, [client, jobId, enabled, factory]);

  return { connection: jobId && enabled ? connection : 'closed' };
}
