/**
 * Áp sự kiện SSE của một job thẳng vào cache TanStack Query (docs/spec/06-hợp-đồng-api--03-…).
 * Hàm thuần, không phụ thuộc React, để unit test và để useJobEvents gọi.
 *
 * - job.status, stage.*: vá job đang lưu (trạng thái, tiến độ, 7 khâu) và mục tương ứng trong các danh sách.
 * - stage.completed của asr, diarize, translate, tts: tải lại câu thoại và nhân vật; mix: tải lại outputs.
 * - segment.updated, speaker.updated: thay bản đầy đủ vào danh sách (bỏ qua bản cũ hơn theo version).
 * - task.updated: cập nhật task; address_suggest xong thì tải lại ma trận và nhân vật.
 * - address_matrix.updated: áp ma trận (bản đầy đủ hoặc phần thay đổi rồi lấy lại bản đầy đủ).
 * - credit.updated: cập nhật số dư (chip), khoản giữ của job, làm mới lịch sử credit và Trang chủ.
 */
import type { QueryClient, QueryKey } from '@tanstack/react-query';

import type {
  AddressMatrixUpdatedEvent,
  CreditUpdatedEvent,
  JobEvent,
  JobStatusEvent,
  SegmentUpdatedEvent,
  SpeakerUpdatedEvent,
  StageCompletedEvent,
  StageFailedEvent,
  StageProgressEvent,
  StageStartedEvent,
  TaskUpdatedEvent,
} from '@/api/events';
import { qk } from '@/api/queryKeys';
import type {
  AddressCell,
  AddressMatrix,
  CreditsBalance,
  Job,
  JobListItem,
  JobListResponse,
  Me,
  Segment,
  SegmentList,
  SpeakerList,
  Stage,
  StageName,
  Task,
} from '@/api/types';

/** Khâu mà khi xong thì danh sách câu và nhân vật đổi. */
const STAGES_CHANGING_SEGMENTS: ReadonlySet<StageName> = new Set(['asr', 'diarize', 'translate', 'tts']);
/** Khâu làm đổi số câu, số nhân vật của job (counts). */
const STAGES_CHANGING_COUNTS: ReadonlySet<StageName> = new Set(['asr', 'diarize']);

function invalidate(client: QueryClient, queryKey: QueryKey, exact = false): void {
  void client.invalidateQueries({ queryKey, exact });
}

/** Vá một job trong mọi danh sách GET /jobs đang lưu. */
function patchJobInLists(client: QueryClient, jobId: string, patch: Partial<JobListItem>): void {
  client.setQueriesData<JobListResponse>({ queryKey: qk.jobs.lists() }, (old) => {
    if (!old) return old;
    const index = old.items.findIndex((item) => item.id === jobId);
    const current = old.items[index];
    if (!current) return old;
    const items = old.items.slice();
    items[index] = { ...current, ...patch };
    return { ...old, items };
  });
}

function patchJob(client: QueryClient, jobId: string, update: (job: Job) => Job): boolean {
  const key = qk.jobs.detail(jobId);
  const old = client.getQueryData<Job>(key);
  if (!old) return false;
  client.setQueryData<Job>(key, update(old));
  return true;
}

function patchStage(
  client: QueryClient,
  jobId: string,
  stage: StageName,
  stagePatch: (current: Stage) => Partial<Stage>,
  jobPatch: Partial<Job> = {},
): void {
  patchJob(client, jobId, (job) => ({
    ...job,
    ...jobPatch,
    stages: job.stages.map((s) => (s.name === stage ? { ...s, ...stagePatch(s) } : s)),
  }));
}

/** Tải lại toàn bộ dữ liệu của job (job, câu, nhân vật, ma trận, outputs) đang được trang dùng. */
export function resyncJob(client: QueryClient, jobId: string): void {
  invalidate(client, qk.jobs.detail(jobId));
}

function applyJobStatus(client: QueryClient, e: JobStatusEvent): void {
  const key = qk.jobs.detail(e.job_id);
  const prev = client.getQueryData<Job>(key);
  if (prev) {
    client.setQueryData<Job>(key, {
      ...prev,
      status: e.status,
      progress: e.progress,
      current_stage: e.current_stage,
      queue_position: e.queue_position,
      cancel_requested: e.cancel_requested,
      run_no: e.run_no,
      outputs_stale: e.outputs_stale,
      error: e.error,
      stages: e.stages ?? prev.stages,
    });
  } else {
    invalidate(client, key, true);
  }
  patchJobInLists(client, e.job_id, {
    status: e.status,
    progress: e.progress,
    current_stage: e.current_stage,
    queue_position: e.queue_position,
    outputs_stale: e.outputs_stale,
    error_code: e.error?.code ?? null,
  });
  if (prev?.status !== e.status) {
    // Trường sự kiện không mang (pause_reason đổi khi dừng chờ sửa hoặc chạy tiếp) đọc lại từ chi tiết job.
    if (prev) invalidate(client, key, true);
    // status_counts của danh sách và Trang chủ đổi theo.
    invalidate(client, qk.jobs.lists());
    invalidate(client, qk.dashboard());
    if (e.status === 'completed') invalidate(client, qk.jobs.outputs(e.job_id), true);
  }
}

function applyStageStarted(client: QueryClient, e: StageStartedEvent): void {
  patchStage(
    client,
    e.job_id,
    e.stage,
    () => ({ status: 'running', progress: 0, started_at: e.at, finished_at: null, message: e.message, error: null }),
    { current_stage: e.stage, run_no: e.run_no },
  );
  patchJobInLists(client, e.job_id, { current_stage: e.stage });
}

function applyStageProgress(client: QueryClient, e: StageProgressEvent): void {
  patchStage(
    client,
    e.job_id,
    e.stage,
    (s) => ({ status: 'running', progress: e.progress, message: e.message ?? s.message }),
    { progress: e.job_progress },
  );
  patchJobInLists(client, e.job_id, { progress: e.job_progress });
}

function applyStageCompleted(client: QueryClient, e: StageCompletedEvent): void {
  patchStage(
    client,
    e.job_id,
    e.stage,
    () => ({ status: e.status, progress: 1, elapsed_sec: e.elapsed_sec, finished_at: e.at, error: null }),
    { progress: e.job_progress },
  );
  patchJobInLists(client, e.job_id, { progress: e.job_progress });
  if (STAGES_CHANGING_SEGMENTS.has(e.stage)) {
    invalidate(client, qk.jobs.segmentLists(e.job_id));
    invalidate(client, qk.jobs.speakers(e.job_id), true);
  }
  if (STAGES_CHANGING_COUNTS.has(e.stage)) invalidate(client, qk.jobs.detail(e.job_id), true);
  if (e.stage === 'mix') invalidate(client, qk.jobs.outputs(e.job_id), true);
}

function applyStageFailed(client: QueryClient, e: StageFailedEvent): void {
  patchStage(client, e.job_id, e.stage, () => ({ status: 'failed', error: e.error, finished_at: e.at }));
}

function applySegmentUpdated(client: QueryClient, e: SegmentUpdatedEvent): void {
  const segment = e.segment;
  const itemKey = qk.jobs.segment(e.job_id, segment.id);
  const cached = client.getQueryData<Segment>(itemKey);
  if (!cached || cached.version <= segment.version) client.setQueryData<Segment>(itemKey, segment);

  for (const [key, data] of client.getQueriesData<SegmentList>({ queryKey: qk.jobs.segmentLists(e.job_id) })) {
    const params = key[5];
    const filtered = typeof params === 'object' && params !== null && Object.keys(params).length > 0;
    if (filtered) {
      // Danh sách có lọc (theo nhân vật, cờ, stale) có thể không còn chứa câu này: lấy lại từ máy chủ.
      invalidate(client, key, true);
      continue;
    }
    if (!data) continue;
    const index = data.items.findIndex((item) => item.id === segment.id);
    if (index < 0) {
      invalidate(client, key, true);
      continue;
    }
    const current = data.items[index];
    if (current && current.version > segment.version) continue;
    const items = data.items.slice();
    items[index] = segment;
    client.setQueryData<SegmentList>(key, { ...data, items });
  }

  // Sửa câu sau khi video đã xong làm outputs_stale đổi: lấy lại job.
  const job = client.getQueryData<Job>(qk.jobs.detail(e.job_id));
  if (job?.status === 'completed') invalidate(client, qk.jobs.detail(e.job_id), true);
}

function applySpeakerUpdated(client: QueryClient, e: SpeakerUpdatedEvent): void {
  const speaker = e.speaker;
  client.setQueryData<SpeakerList>(qk.jobs.speakers(e.job_id), (old) => {
    if (!old) return old;
    if (speaker === null) return { ...old, items: old.items.filter((s) => s.id !== e.speaker_id) };
    const exists = old.items.some((s) => s.id === speaker.id);
    return {
      ...old,
      items: exists ? old.items.map((s) => (s.id === speaker.id ? speaker : s)) : [...old.items, speaker],
    };
  });
  const merged = speaker === null;
  if (merged || (e.affected_segments ?? 0) > 0 || e.fields.includes('segment_count')) {
    invalidate(client, qk.jobs.segmentLists(e.job_id));
  }
  if (merged) invalidate(client, qk.jobs.detail(e.job_id), true);
  if (merged || e.fields.includes('name') || e.fields.includes('relation')) {
    invalidate(client, qk.jobs.addressMatrix(e.job_id), true);
  }
}

function applyTaskUpdated(client: QueryClient, e: TaskUpdatedEvent): void {
  const finished = e.status === 'done' || e.status === 'failed';
  client.setQueryData<Task>(qk.tasks.detail(e.task_id), (old) => ({
    task_id: e.task_id,
    action: e.action,
    job_id: e.job_id,
    segment_id: e.segment_id,
    created_at: old?.created_at ?? e.at,
    ...old,
    status: e.status,
    result: e.result ?? old?.result ?? null,
    error: e.error,
    eta_hint: e.eta_hint,
    queue_position: e.queue_position,
    progress: e.progress ?? (e.status === 'done' ? 1 : (old?.progress ?? null)),
    finished_at: finished ? (old?.finished_at ?? e.at) : null,
  }));
  if (e.action === 'address_suggest' && e.status === 'done') {
    invalidate(client, qk.jobs.addressMatrix(e.job_id), true);
    invalidate(client, qk.jobs.speakers(e.job_id), true);
    invalidate(client, qk.jobs.detail(e.job_id), true);
  }
}

function mergeCells(cells: AddressCell[], changed: AddressCell[]): AddressCell[] {
  const byPair = new Map(changed.map((c) => [`${c.from}\u0000${c.to}`, c]));
  const out = cells.map((cell) => {
    const next = byPair.get(`${cell.from}\u0000${cell.to}`);
    if (!next) return cell;
    byPair.delete(`${cell.from}\u0000${cell.to}`);
    return { ...cell, ...next };
  });
  return [...out, ...byPair.values()];
}

function applyAddressMatrixUpdated(client: QueryClient, e: AddressMatrixUpdatedEvent): void {
  const key = qk.jobs.addressMatrix(e.job_id);
  const old = client.getQueryData<AddressMatrix>(key);
  const approvedVersion = e.approved_version !== undefined ? e.approved_version : (old?.approved_version ?? null);

  if (e.matrix) {
    if (!old || old.version <= e.matrix.version) client.setQueryData<AddressMatrix>(key, e.matrix);
  } else if (old) {
    const newer = old.version < e.version;
    const sameButChanged =
      old.version === e.version && (old.status !== e.status || old.approved_version !== approvedVersion);
    if (newer || sameButChanged) {
      client.setQueryData<AddressMatrix>(key, {
        ...old,
        version: e.version,
        status: e.status,
        approved_version: approvedVersion,
        cells: e.changed_cells?.length ? mergeCells(old.cells, e.changed_cells) : old.cells,
      });
      // Bản vá thiếu tự xưng và số câu: lấy lại bản đầy đủ.
      invalidate(client, key, true);
    }
  } else {
    invalidate(client, key, true);
  }

  patchJob(client, e.job_id, (job) => ({
    ...job,
    address_matrix: { status: e.status, version: e.version, approved_version: approvedVersion },
  }));
}

function applyCreditUpdated(client: QueryClient, e: CreditUpdatedEvent): void {
  client.setQueryData<CreditsBalance>(qk.credits.balance(), (old) =>
    old ? { ...old, balance: e.balance, held: e.held } : old,
  );
  client.setQueryData<Me>(qk.auth.me(), (old) =>
    old ? { ...old, credits: { ...old.credits, balance: e.balance, held: e.held } } : old,
  );
  const billing = { kind: e.kind, status: e.status, credits: e.credits, run_no: e.run_no, hold_id: e.hold_id };
  patchJob(client, e.job_id, (job) => (job.run_no <= e.run_no ? { ...job, billing } : job));
  patchJobInLists(client, e.job_id, { billing });
  // low_balance, credits_spent, lịch sử và biểu đồ Trang chủ do máy chủ tính: lấy lại.
  invalidate(client, qk.credits.balance(), true);
  invalidate(client, qk.credits.ledgers());
  invalidate(client, qk.dashboard());
  invalidate(client, qk.jobs.detail(e.job_id), true);
}

/** Áp một sự kiện vào cache. ping không làm gì. */
export function applyJobEvent(client: QueryClient, event: JobEvent): void {
  switch (event.type) {
    case 'job.status':
      applyJobStatus(client, event.data);
      return;
    case 'stage.started':
      applyStageStarted(client, event.data);
      return;
    case 'stage.progress':
      applyStageProgress(client, event.data);
      return;
    case 'stage.completed':
      applyStageCompleted(client, event.data);
      return;
    case 'stage.failed':
      applyStageFailed(client, event.data);
      return;
    case 'segment.updated':
      applySegmentUpdated(client, event.data);
      return;
    case 'speaker.updated':
      applySpeakerUpdated(client, event.data);
      return;
    case 'task.updated':
      applyTaskUpdated(client, event.data);
      return;
    case 'address_matrix.updated':
      applyAddressMatrixUpdated(client, event.data);
      return;
    case 'credit.updated':
      applyCreditUpdated(client, event.data);
      return;
    case 'ping':
      return;
  }
}
