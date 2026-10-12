/**
 * Tự lưu lời tiếng Việt (F09): người dùng ngừng gõ 1 giây thì PATCH câu kèm version. Bản nháp giữ trong bộ nhớ tới
 * khi máy chủ nhận; lệch version (409 VERSION_CONFLICT) thì đưa bản trên máy chủ vào cache và để người dùng chọn
 * giữ lời của mình hay dùng lời mới.
 */
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState } from 'react';

import { conflictCurrent, isVersionConflict } from '@/api/client';
import { qk } from '@/api/queryKeys';
import { patchSegmentVi, storeSegment } from '@/api/segments';
import type { Segment, SegmentList } from '@/api/types';

import type { SaveState } from './SegmentCard';

export const AUTOSAVE_DELAY_MS = 1000;

/** Bản mới nhất của một câu trong cache (mục riêng hoặc danh sách đầy đủ, lấy version lớn hơn). */
export function cachedSegment(client: QueryClient, jobId: string, segmentId: string): Segment | undefined {
  const item = client.getQueryData<Segment>(qk.jobs.segment(jobId, segmentId));
  const list = client.getQueryData<SegmentList>(qk.jobs.segments(jobId));
  const fromList = list?.items.find((s) => s.id === segmentId);
  if (item && fromList) return item.version >= fromList.version ? item : fromList;
  return item ?? fromList;
}

type Status = Exclude<SaveState, 'dirty'>;

export interface SegmentDrafts {
  /** Lời đang hiện của câu: bản nháp nếu có, không thì lời đã lưu. */
  viOf: (segment: Segment) => string | null;
  hasDraft: (segmentId: string) => boolean;
  saveState: (segmentId: string) => SaveState;
  /** Gõ lời mới: hẹn lưu sau 1 giây. */
  setVi: (segmentId: string, text: string) => void;
  /** Lưu ngay một câu (Hoàn tác, trước khi gọi task). Trả false nếu chưa lưu được. */
  saveNow: (segmentId: string, text?: string) => Promise<boolean>;
  /** Lưu mọi bản nháp (trước khi duyệt hoặc tạo lại video). */
  flushAll: () => Promise<boolean>;
  /** Bỏ bản nháp, dùng lời trên máy chủ. */
  discard: (segmentId: string) => void;
  /** Số câu đang chờ lưu. */
  pendingCount: number;
}

export function useSegmentDrafts(jobId: string, onSaved?: (segment: Segment) => void): SegmentDrafts {
  const client = useQueryClient();
  const draftsRef = useRef(new Map<string, string>());
  const timersRef = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const inflightRef = useRef(new Map<string, Promise<boolean>>());
  const [drafts, setDrafts] = useState<ReadonlyMap<string, string>>(() => new Map());
  const [statuses, setStatuses] = useState<ReadonlyMap<string, Status>>(() => new Map());
  const onSavedRef = useRef(onSaved);
  useEffect(() => {
    onSavedRef.current = onSaved;
  });

  const publish = useCallback(() => setDrafts(new Map(draftsRef.current)), []);
  const setStatus = useCallback((segmentId: string, status: Status) => {
    setStatuses((old) => {
      if (old.get(segmentId) === status) return old;
      const next = new Map(old);
      next.set(segmentId, status);
      return next;
    });
  }, []);

  const clearTimer = useCallback((segmentId: string) => {
    const timer = timersRef.current.get(segmentId);
    if (timer !== undefined) clearTimeout(timer);
    timersRef.current.delete(segmentId);
  }, []);

  const saveRef = useRef<(segmentId: string) => Promise<boolean>>(() => Promise.resolve(true));

  const schedule = useCallback(
    (segmentId: string) => {
      clearTimer(segmentId);
      timersRef.current.set(
        segmentId,
        setTimeout(() => {
          timersRef.current.delete(segmentId);
          void saveRef.current(segmentId);
        }, AUTOSAVE_DELAY_MS),
      );
    },
    [clearTimer],
  );

  const save = useCallback(
    async (segmentId: string): Promise<boolean> => {
      clearTimer(segmentId);
      const running = inflightRef.current.get(segmentId);
      if (running) await running;
      const text = draftsRef.current.get(segmentId);
      if (text === undefined) return true;
      const segment = cachedSegment(client, jobId, segmentId);
      if (!segment) return false;
      if ((segment.vi ?? '') === text) {
        draftsRef.current.delete(segmentId);
        publish();
        setStatus(segmentId, 'saved');
        return true;
      }
      setStatus(segmentId, 'saving');
      const task = (async () => {
        try {
          const saved = await patchSegmentVi(jobId, segmentId, text, segment.version);
          storeSegment(client, jobId, saved);
          if (draftsRef.current.get(segmentId) === text) {
            draftsRef.current.delete(segmentId);
            publish();
          }
          setStatus(segmentId, 'saved');
          onSavedRef.current?.(saved);
          return true;
        } catch (error) {
          if (isVersionConflict(error)) {
            const current = conflictCurrent<Segment>(error);
            if (current) storeSegment(client, jobId, current);
            setStatus(segmentId, 'conflict');
          } else {
            setStatus(segmentId, 'error');
          }
          return false;
        } finally {
          inflightRef.current.delete(segmentId);
        }
      })();
      inflightRef.current.set(segmentId, task);
      const ok = await task;
      // Người dùng gõ tiếp trong lúc đang lưu: lưu tiếp bản mới.
      if (ok && draftsRef.current.has(segmentId) && !timersRef.current.has(segmentId)) schedule(segmentId);
      return ok;
    },
    [client, jobId, clearTimer, publish, setStatus, schedule],
  );

  useEffect(() => {
    saveRef.current = save;
  }, [save]);

  const statusesRef = useRef(statuses);
  useEffect(() => {
    statusesRef.current = statuses;
  }, [statuses]);

  const setVi = useCallback(
    (segmentId: string, text: string) => {
      draftsRef.current.set(segmentId, text);
      publish();
      setStatuses((old) => {
        const status = old.get(segmentId);
        if (status !== 'error' && status !== 'saved') return old;
        const next = new Map(old);
        next.delete(segmentId);
        return next;
      });
      // Đang chờ người dùng chọn khi lệch version thì không tự lưu đè.
      if (statusesRef.current.get(segmentId) !== 'conflict') schedule(segmentId);
    },
    [publish, schedule],
  );

  const saveNow = useCallback(
    (segmentId: string, text?: string) => {
      if (text !== undefined) {
        draftsRef.current.set(segmentId, text);
        publish();
      }
      return save(segmentId);
    },
    [publish, save],
  );

  const flushAll = useCallback(async () => {
    const ids = [...new Set([...draftsRef.current.keys(), ...inflightRef.current.keys()])];
    const results = await Promise.all(ids.map((id) => save(id)));
    return results.every(Boolean);
  }, [save]);

  const discard = useCallback(
    (segmentId: string) => {
      clearTimer(segmentId);
      draftsRef.current.delete(segmentId);
      publish();
      setStatus(segmentId, 'saved');
    },
    [clearTimer, publish, setStatus],
  );

  // Rời trang khi còn bản nháp: lưu ngay (không chờ) để không mất chữ.
  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const [id, timer] of timers) {
        clearTimeout(timer);
        void saveRef.current(id);
      }
      timers.clear();
    };
  }, []);

  // Đóng tab khi còn chữ chưa lưu: trình duyệt hỏi lại.
  const pendingCount = drafts.size;
  useEffect(() => {
    if (pendingCount === 0) return undefined;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [pendingCount]);

  const viOf = useCallback(
    (segment: Segment) => (drafts.has(segment.id) ? (drafts.get(segment.id) ?? '') : segment.vi),
    [drafts],
  );
  const hasDraft = useCallback((segmentId: string) => drafts.has(segmentId), [drafts]);
  const saveState = useCallback(
    (segmentId: string): SaveState => {
      const status = statuses.get(segmentId);
      if (status === 'conflict' || status === 'error' || status === 'saving') return status;
      return drafts.has(segmentId) ? 'dirty' : 'saved';
    },
    [drafts, statuses],
  );

  return { viOf, hasDraft, saveState, setVi, saveNow, flushAll, discard, pendingCount };
}
