/**
 * Theo dõi task lẻ của trang Duyệt phụ đề (retranslate, shorten một câu hay cả lô, synthesize). Kết quả về qua SSE
 * task.updated (hook useJobEvents vá vào cache qk.tasks.detail); phòng khi luồng SSE gián đoạn, trang hỏi
 * GET /tasks/{task_id} mỗi 2,5 giây. Task xong hoặc lỗi thì gọi `onFinished` đúng một lần.
 */
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState } from 'react';

import { isApiError } from '@/api/client';
import { taskQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { Task } from '@/api/types';

/** readdress: lô retranslate của approve ma trận xưng hô (ADR 1033). */
export type SegmentTaskKind = 'retranslate' | 'shorten' | 'shorten_batch' | 'synthesize' | 'readdress';

export interface PendingSegmentTask {
  taskId: string;
  kind: SegmentTaskKind;
  segmentIds: readonly string[];
  /** Lời trước khi chạy task, để Hoàn tác (retranslate không trả previous_vi). */
  previous: Readonly<Record<string, string>>;
}

export const TASK_POLL_MS = 2500;

function isFinished(task: Task | undefined): task is Task {
  return task?.status === 'done' || task?.status === 'failed';
}

export interface SegmentTasks {
  pending: readonly PendingSegmentTask[];
  /** Task đang chạy của một câu (nếu có). */
  pendingFor: (segmentId: string) => PendingSegmentTask | undefined;
  /** Ghi nhận task vừa được nhận (202). */
  track: (entry: PendingSegmentTask, accepted: Pick<Task, 'task_id' | 'action' | 'status'> & Partial<Task>) => void;
}

export function useSegmentTasks(
  onFinished: (entry: PendingSegmentTask, task: Task) => void,
): SegmentTasks {
  const client = useQueryClient();
  const [pending, setPending] = useState<readonly PendingSegmentTask[]>([]);
  const pendingRef = useRef(pending);
  const handledRef = useRef(new Set<string>());
  const onFinishedRef = useRef(onFinished);
  useEffect(() => {
    onFinishedRef.current = onFinished;
  });
  useEffect(() => {
    pendingRef.current = pending;
  }, [pending]);

  const check = useCallback(() => {
    for (const entry of pendingRef.current) {
      if (handledRef.current.has(entry.taskId)) continue;
      const task = client.getQueryData<Task>(qk.tasks.detail(entry.taskId));
      if (!isFinished(task)) continue;
      handledRef.current.add(entry.taskId);
      pendingRef.current = pendingRef.current.filter((p) => p.taskId !== entry.taskId);
      setPending((old) => old.filter((p) => p.taskId !== entry.taskId));
      onFinishedRef.current(entry, task);
    }
  }, [client]);

  // Cache đổi (SSE hoặc lần hỏi) thì xem task nào đã xong.
  useEffect(() => {
    const unsubscribe = client.getQueryCache().subscribe((event) => {
      if (event.type !== 'updated' && event.type !== 'added') return;
      const key = event.query.queryKey as readonly unknown[];
      if (key[0] === 'tasks') queueMicrotask(check);
    });
    return unsubscribe;
  }, [client, check]);

  // Hỏi máy chủ định kỳ phòng khi SSE gián đoạn; task không còn (404) coi như lỗi.
  useEffect(() => {
    const timer = setInterval(() => {
      for (const entry of pendingRef.current) {
        if (handledRef.current.has(entry.taskId)) continue;
        client.query({ ...taskQuery(entry.taskId), staleTime: 0, retry: false }).catch((error: unknown) => {
          if (isApiError(error) && error.status === 404) {
            const old = client.getQueryData<Task>(qk.tasks.detail(entry.taskId));
            client.setQueryData<Task>(qk.tasks.detail(entry.taskId), {
              task_id: entry.taskId,
              action: old?.action ?? (entry.kind === 'shorten_batch' ? 'shorten' : entry.kind === 'readdress' ? 'retranslate' : entry.kind),
              job_id: old?.job_id ?? null,
              segment_id: old?.segment_id ?? null,
              result: null,
              eta_hint: null,
              created_at: old?.created_at ?? new Date().toISOString(),
              finished_at: new Date().toISOString(),
              status: 'failed',
              error: { code: error.code, message: error.message, details: {} },
            });
          }
        });
      }
    }, TASK_POLL_MS);
    return () => clearInterval(timer);
  }, [client]);

  const track = useCallback<SegmentTasks['track']>(
    (entry, accepted) => {
      const existing = client.getQueryData<Task>(qk.tasks.detail(entry.taskId));
      if (!existing) {
        client.setQueryData<Task>(qk.tasks.detail(entry.taskId), {
          task_id: accepted.task_id,
          action: accepted.action,
          status: accepted.status,
          job_id: accepted.job_id ?? null,
          segment_id: accepted.segment_id ?? null,
          result: null,
          error: null,
          eta_hint: accepted.eta_hint ?? null,
          queue_position: accepted.queue_position ?? null,
          created_at: new Date().toISOString(),
          finished_at: null,
        });
      }
      pendingRef.current = [...pendingRef.current, entry];
      setPending((old) => [...old, entry]);
      queueMicrotask(check);
    },
    [client, check],
  );

  const pendingFor = useCallback(
    (segmentId: string) => pending.find((p) => p.segmentIds.includes(segmentId)),
    [pending],
  );

  return { pending, pendingFor, track };
}
