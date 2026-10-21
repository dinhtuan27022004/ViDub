/**
 * Nhân vật của một job (trang Thông tin nhân vật) theo docs/spec/06-hợp-đồng-api--02-endpoint.md, mục Speakers:
 * PATCH speaker, PUT ref-audio, merge, assign và split (sửa người nói từng câu, ADR 1005), confirm, save-as-voice; cùng danh sách giọng cho ô "Chọn một giọng có sẵn"
 * (GET /voices, page_size 200 như hợp đồng gợi ý) và capabilities (adapter TTS của job có clone hay không).
 *
 * GET /jobs/{job_id}/speakers dùng `speakersQuery` có sẵn trong queries.ts; các hàm ở đây vá đúng cache đó.
 */
import { queryOptions, type QueryClient } from '@tanstack/react-query';

import { api, apiPath, request } from './client';
import { qk } from './queryKeys';
import type { ApiSchemas, Paginated, Speaker, SpeakerList, VoiceMode } from './types';

/** Response của PATCH speaker và PUT ref-audio: nhân vật sau khi lưu kèm số câu bị tts.stale. */
export type SpeakerUpdated = Speaker & { affected_segments: number };

export interface SpeakerMergeResponse {
  target: Speaker;
  removed_ids: string[];
  affected_segments: number;
}

/** Response của assign và split: nhân vật nhận câu (hoặc nhân vật mới), nhân vật bị xoá vì hết câu. */
export interface SpeakerEditResponse {
  speaker: Speaker;
  removed_ids: string[];
  affected_segments: number;
}

export type SpeakerConfirmResponse = ApiSchemas['SpeakerConfirmResponse'];

/** Một giọng trong thư viện (GET /voices, POST save-as-voice). */
export type Voice = ApiSchemas['VoiceOut'];

export type Capabilities = ApiSchemas['CapabilitiesResponse'];
export type TtsAdapterCapability = ApiSchemas['TtsAdapterCapability'];

/** Body của PATCH speaker: chỉ name, voice_mode, voice_id. */
export interface SpeakerPatch {
  name?: string;
  voice_mode?: VoiceMode;
  voice_id?: string | null;
}

/** Một mục trong body của speakers/confirm. */
export interface SpeakerConfirmItem {
  id: string;
  name: string;
  voice_mode: VoiceMode;
  voice_id: string | null;
}

/** Thư viện giọng nhỏ: lấy một lần 200 giọng. */
export const VOICE_PICKER_PAGE_SIZE = 200;

const VOICE_PICKER_PARAMS = { page: 1, page_size: VOICE_PICKER_PAGE_SIZE } as const;

/** GET /api/v1/voices?page=1&page_size=200: giọng có sẵn và giọng của chính người dùng. */
export const voicePickerQuery = () =>
  queryOptions({
    queryKey: qk.voices.list(VOICE_PICKER_PARAMS),
    queryFn: ({ signal }) => api.get<Paginated<Voice>>('/voices', { signal, query: { ...VOICE_PICKER_PARAMS } }),
    staleTime: 60_000,
  });

/** GET /api/v1/system/capabilities. */
export const capabilitiesQuery = () =>
  queryOptions({
    queryKey: qk.system.capabilities(),
    queryFn: ({ signal }) => api.get<Capabilities>('/system/capabilities', { signal }),
    staleTime: 5 * 60_000,
  });

/** Thay một nhân vật trong cache danh sách (bỏ affected_segments). */
export function putSpeakerInCache(client: QueryClient, jobId: string, speaker: Speaker): void {
  const clean: Speaker = {
    id: speaker.id,
    label: speaker.label,
    name: speaker.name,
    relation: speaker.relation,
    segment_count: speaker.segment_count,
    total_speech: speaker.total_speech,
    voice_mode: speaker.voice_mode,
    voice_id: speaker.voice_id,
    ref: speaker.ref,
  };
  client.setQueryData<SpeakerList>(qk.jobs.speakers(jobId), (old) => {
    if (!old) return old;
    const exists = old.items.some((s) => s.id === clean.id);
    return { ...old, items: exists ? old.items.map((s) => (s.id === clean.id ? clean : s)) : [...old.items, clean] };
  });
}

/** PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id}. */
export function patchSpeaker(jobId: string, speakerId: string, body: SpeakerPatch): Promise<SpeakerUpdated> {
  return api.patch<SpeakerUpdated>(apiPath`/jobs/${jobId}/speakers/${speakerId}`, body);
}

/** PUT /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio, cách 2: chọn câu của nhân vật. */
export function replaceRefAudioBySegments(
  jobId: string,
  speakerId: string,
  segmentIds: readonly string[],
): Promise<SpeakerUpdated> {
  return api.put<SpeakerUpdated>(apiPath`/jobs/${jobId}/speakers/${speakerId}/ref-audio`, {
    segment_ids: segmentIds,
  });
}

/** POST /api/v1/jobs/{job_id}/speakers/merge. */
export function mergeSpeakers(jobId: string, sourceIds: readonly string[], targetId: string): Promise<SpeakerMergeResponse> {
  return api.post<SpeakerMergeResponse>(apiPath`/jobs/${jobId}/speakers/merge`, {
    source_ids: sourceIds,
    target_id: targetId,
  });
}

/** POST /api/v1/jobs/{job_id}/speakers/{speaker_id}/assign: chuyển câu sang nhân vật có sẵn. */
export function assignSegments(jobId: string, speakerId: string, segmentIds: readonly string[]): Promise<SpeakerEditResponse> {
  return api.post<SpeakerEditResponse>(apiPath`/jobs/${jobId}/speakers/${speakerId}/assign`, {
    segment_ids: segmentIds,
  });
}

/** POST /api/v1/jobs/{job_id}/speakers/split (201): tách câu thành nhân vật mới. */
export function splitSegments(jobId: string, segmentIds: readonly string[], name?: string): Promise<SpeakerEditResponse> {
  return api.post<SpeakerEditResponse>(apiPath`/jobs/${jobId}/speakers/split`, {
    segment_ids: segmentIds,
    ...(name ? { name } : {}),
  });
}

/** POST /api/v1/jobs/{job_id}/speakers/confirm (202 kèm task address_suggest). */
export async function confirmSpeakers(
  jobId: string,
  speakers: readonly SpeakerConfirmItem[],
): Promise<SpeakerConfirmResponse> {
  const res = await request<SpeakerConfirmResponse>(apiPath`/jobs/${jobId}/speakers/confirm`, {
    method: 'POST',
    json: { speakers },
  });
  return res.data;
}

/** POST /api/v1/jobs/{job_id}/speakers/{speaker_id}/save-as-voice (201). */
export function saveSpeakerAsVoice(jobId: string, speakerId: string, name: string): Promise<Voice> {
  return api.post<Voice>(apiPath`/jobs/${jobId}/speakers/${speakerId}/save-as-voice`, { name });
}

/** Ghi kết quả gộp vào cache: bỏ nhân vật nguồn, thay nhân vật giữ lại. */
export function applyMergeToCache(client: QueryClient, jobId: string, result: SpeakerMergeResponse): void {
  client.setQueryData<SpeakerList>(qk.jobs.speakers(jobId), (old) => {
    if (!old) return old;
    const removed = new Set(result.removed_ids);
    return {
      ...old,
      items: old.items.filter((s) => !removed.has(s.id)).map((s) => (s.id === result.target.id ? result.target : s)),
    };
  });
  // Câu đổi người nói, số nhân vật của job đổi, ma trận bỏ ô của nhân vật nguồn.
  void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
  void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
  void client.invalidateQueries({ queryKey: qk.jobs.addressMatrix(jobId), exact: true });
}

/**
 * Ghi kết quả assign, split vào cache: thay (hoặc thêm) nhân vật nhận câu, bỏ nhân vật hết câu, rồi tải lại danh sách
 * nhân vật (số câu và đoạn mẫu của nhân vật cũ cũng đổi), câu, job và ma trận xưng hô.
 */
export function applySpeakerEditToCache(client: QueryClient, jobId: string, result: SpeakerEditResponse): void {
  client.setQueryData<SpeakerList>(qk.jobs.speakers(jobId), (old) => {
    if (!old) return old;
    const removed = new Set(result.removed_ids);
    const kept = old.items.filter((s) => !removed.has(s.id));
    const exists = kept.some((s) => s.id === result.speaker.id);
    return {
      ...old,
      items: exists ? kept.map((s) => (s.id === result.speaker.id ? result.speaker : s)) : [...kept, result.speaker],
    };
  });
  void client.invalidateQueries({ queryKey: qk.jobs.speakers(jobId), exact: true });
  void client.invalidateQueries({ queryKey: qk.jobs.segmentLists(jobId) });
  void client.invalidateQueries({ queryKey: qk.jobs.detail(jobId), exact: true });
  void client.invalidateQueries({ queryKey: qk.jobs.addressMatrix(jobId), exact: true });
}
