/**
 * Khảo sát MOS công khai (docs/spec/06-hợp-đồng-api--02-endpoint.md, ADR 0645): tạo phiên, mở lại phiên, nộp điểm.
 * Người nghe không đăng nhập nên mọi lần gọi bỏ qua việc tự chuyển trang khi 401.
 */
import { api, apiPath } from './client';
import type { ApiSchemas } from './types';

export type MosSession = ApiSchemas['MosSession'];
export type MosSessionCreated = ApiSchemas['MosSessionCreated'];
export type MosCriterion = ApiSchemas['MosCriterion'];
export type MosCriterionKey = MosCriterion['key'];
export type MosItem = ApiSchemas['MosSessionItem'];
export type MosRating = ApiSchemas['MosRatingIn'];
export type MosRatingsResult = ApiSchemas['MosRatingsResponse'];
export type MosSetStatus = ApiSchemas['MosSetPublicStatus'];

/** Biệt danh tối đa 40 ký tự; nhận xét tối đa 500 ký tự. */
export const MOS_RATER_NAME_MAX = 40;
export const MOS_COMMENT_MAX = 500;

/** GET /api/v1/eval/mos/sets/{set_id}/status: kiểm tra link ngay khi mở trang. 400 VALIDATION_ERROR khi không có bộ. */
export function getMosSetStatus(setId: string, signal?: AbortSignal): Promise<MosSetStatus> {
  return api.get<MosSetStatus>(apiPath`/eval/mos/sets/${setId}/status`, { signal, skipAuthRedirect: true });
}

/** POST /api/v1/eval/mos/sessions: 201 phiên mới với 30 bài đã xáo. 409 MOS_SET_CLOSED, 400 bộ không tồn tại. */
export function createMosSession(setId: string, raterName: string | null): Promise<MosSessionCreated> {
  return api.post<MosSessionCreated>(
    '/eval/mos/sessions',
    { set_id: setId, rater_name: raterName },
    { skipAuthRedirect: true },
  );
}

/** GET /api/v1/eval/mos/sessions/{session_id}: không trả lại điểm đã chấm. 404 MOS_SESSION_NOT_FOUND. */
export function getMosSession(sessionId: string, signal?: AbortSignal): Promise<MosSession> {
  return api.get<MosSession>(apiPath`/eval/mos/sessions/${sessionId}`, { signal, skipAuthRedirect: true });
}

/** Nộp điểm; ghi theo (session_id, item_id) nên gửi lại sẽ ghi đè. */
export function submitMosRatings(sessionId: string, ratings: MosRating[]): Promise<MosRatingsResult> {
  return api.post<MosRatingsResult>(
    apiPath`/eval/mos/sessions/${sessionId}/ratings`,
    { ratings },
    { skipAuthRedirect: true },
  );
}
