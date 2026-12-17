/**
 * Lớp gọi API dùng chung cho cả hai khu.
 *
 * - Cùng origin với API (Nginx hoặc proxy của Vite) nên cookie phiên tự đi kèm; không bật CORS.
 * - Lỗi theo hợp đồng `{"error": {"code", "message", "details"}}` được đổi thành {@link ApiError}.
 * - 401 UNAUTHORIZED gọi handler do app đăng ký (chuyển sang /login hoặc /admin/login, giữ đường dẫn quay lại).
 * - 409 VERSION_CONFLICT giữ nguyên `details.current` để trang cho người dùng chọn bản ({@link conflictCurrent}).
 * - Upload video dùng XHR ({@link upload}) để có phần trăm và huỷ được trước khi gửi xong.
 */
import type { ApiWarning, ErrorBody } from './types';

/** Tiền tố của mọi endpoint. */
export const API_PREFIX = '/api/v1';

/** Mã lỗi do web tự đặt cho lỗi không đến từ API (không có trong bảng mã lỗi của hợp đồng). */
export const CLIENT_ERROR = {
  /** Không tới được máy chủ: mất mạng, máy chủ tắt. */
  NETWORK: 'NETWORK_ERROR',
  /** Request bị huỷ bằng AbortSignal (ví dụ nút "Huỷ tải lên"). */
  ABORTED: 'ABORTED',
  /** Máy chủ trả body không đọc được. */
  BAD_RESPONSE: 'BAD_RESPONSE',
} as const;

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

type QueryScalar = string | number | boolean;
export type QueryValue = QueryScalar | null | undefined | readonly QueryScalar[];
export type QueryParams = Readonly<Record<string, QueryValue>>;

export interface FieldIssue {
  field: string;
  issue: string;
}

interface ApiErrorInit {
  status: number;
  code: string;
  message: string;
  details?: Record<string, unknown>;
  retryAfter?: number | null;
  cause?: unknown;
}

/**
 * Lỗi của một lần gọi API. `code` ổn định để rẽ nhánh; `message` là câu của máy chủ, chỉ dùng ở khu quản trị
 * (trang người dùng đổi mã thành câu dễ hiểu bằng `friendlyError` trong src/shared/errors.ts).
 */
export class ApiError extends Error {
  override readonly name = 'ApiError';
  /** HTTP status; 0 khi không có response (mất mạng, bị huỷ). */
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  /** Trường gây lỗi: `details.field` hoặc trường đầu tiên của `details.fields`. */
  readonly field: string | null;
  /** `details.fields` của 400 VALIDATION_ERROR. */
  readonly fields: FieldIssue[];
  /** Số giây phải chờ (429 RATE_LIMITED: details.retry_after hoặc header Retry-After). */
  readonly retryAfter: number | null;

  constructor(init: ApiErrorInit) {
    super(init.message, init.cause === undefined ? undefined : { cause: init.cause });
    this.status = init.status;
    this.code = init.code;
    this.details = init.details ?? {};
    this.fields = readFieldIssues(this.details);
    this.field = typeof this.details.field === 'string' ? this.details.field : (this.fields[0]?.field ?? null);
    this.retryAfter = init.retryAfter ?? null;
  }

  /** So mã lỗi, ví dụ `error.is('QUEUE_FULL')`. */
  is(code: string): boolean {
    return this.code === code;
  }

  get isNetworkError(): boolean {
    return this.code === CLIENT_ERROR.NETWORK;
  }

  get isAborted(): boolean {
    return this.code === CLIENT_ERROR.ABORTED;
  }

  get isVersionConflict(): boolean {
    return this.status === 409 && this.code === 'VERSION_CONFLICT';
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

/** Lỗi có mã `code` (hoặc một trong các mã). */
export function hasErrorCode(error: unknown, ...codes: string[]): error is ApiError {
  return error instanceof ApiError && codes.includes(error.code);
}

/** 409 VERSION_CONFLICT: bản hiện tại trên máy chủ nằm ở `details.current`. */
export function isVersionConflict(error: unknown): error is ApiError & { details: { current: unknown } } {
  return error instanceof ApiError && error.isVersionConflict && 'current' in error.details;
}

/**
 * Bản hiện tại trên máy chủ khi gặp 409 VERSION_CONFLICT (segment, ma trận xưng hô, cài đặt giá), ngược lại null.
 * Người gọi chỉ định kiểu theo endpoint vừa gọi: `conflictCurrent<Segment>(error)`.
 */
// eslint-disable-next-line @typescript-eslint/no-unnecessary-type-parameters -- kiểu do endpoint quyết định
export function conflictCurrent<T>(error: unknown): T | null {
  return isVersionConflict(error) ? (error.details.current as T) : null;
}

function readFieldIssues(details: Record<string, unknown>): FieldIssue[] {
  const raw = details.fields;
  if (!Array.isArray(raw)) return [];
  const issues: FieldIssue[] = [];
  for (const item of raw as unknown[]) {
    if (item && typeof item === 'object' && 'field' in item && typeof item.field === 'string') {
      const issue = 'issue' in item && typeof item.issue === 'string' ? item.issue : '';
      issues.push({ field: item.field, issue });
    }
  }
  return issues;
}

/** Body lỗi như máy chủ gửi (chưa tin các trường ngoài code). */
interface RawErrorEnvelope {
  error: { code: string; message?: unknown; details?: unknown };
}

function isErrorEnvelope(body: unknown): body is RawErrorEnvelope {
  if (!body || typeof body !== 'object' || !('error' in body)) return false;
  const err = body.error;
  return Boolean(err) && typeof err === 'object' && typeof (err as Partial<ErrorBody>).code === 'string';
}

function parseRetryAfter(details: Record<string, unknown>, header: string | null): number | null {
  const fromDetails = details.retry_after;
  if (typeof fromDetails === 'number' && Number.isFinite(fromDetails)) return fromDetails;
  if (header) {
    const seconds = Number(header);
    if (Number.isFinite(seconds)) return seconds;
    const date = Date.parse(header);
    if (!Number.isNaN(date)) return Math.max(0, Math.ceil((date - Date.now()) / 1000));
  }
  return null;
}

/** Câu dự phòng khi máy chủ không trả lỗi đúng dạng hợp đồng (ví dụ proxy trả 502). */
function fallbackMessage(status: number): string {
  if (status >= 500) return 'Máy chủ đang gặp sự cố, bạn thử lại sau ít phút.';
  if (status === 404) return 'Không tìm thấy dữ liệu.';
  return 'Yêu cầu chưa thực hiện được.';
}

/** Tạo ApiError từ status, header Retry-After và body đã đọc (chuỗi). */
export function errorFromResponse(status: number, bodyText: string, retryAfterHeader: string | null): ApiError {
  let body: unknown = null;
  if (bodyText) {
    try {
      body = JSON.parse(bodyText);
    } catch {
      body = null;
    }
  }
  if (isErrorEnvelope(body)) {
    const rawDetails = body.error.details;
    const details =
      rawDetails && typeof rawDetails === 'object' && !Array.isArray(rawDetails)
        ? (rawDetails as Record<string, unknown>)
        : {};
    return new ApiError({
      status,
      code: body.error.code,
      message: typeof body.error.message === 'string' ? body.error.message : fallbackMessage(status),
      details,
      retryAfter: parseRetryAfter(details, retryAfterHeader),
    });
  }
  return new ApiError({
    status,
    code: `HTTP_${status}`,
    message: fallbackMessage(status),
    retryAfter: parseRetryAfter({}, retryAfterHeader),
  });
}

/* ------------------------------------------------------------------ 401: chuyển trang đăng nhập */

export type UnauthorizedHandler = (error: ApiError) => void;

let unauthorizedHandler: UnauthorizedHandler | null = null;

/** App đăng ký một lần (src/main.tsx): quyết định chuyển sang /login hay /admin/login theo trang đang mở. */
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

function notifyUnauthorized(error: ApiError, skip: boolean | undefined): void {
  // Chỉ phiên thiếu hoặc hết hạn mới chuyển trang; INVALID_CREDENTIALS, TOTP_REQUIRED... là lỗi của form.
  if (skip || error.status !== 401 || error.code !== 'UNAUTHORIZED') return;
  unauthorizedHandler?.(error);
}

/* ------------------------------------------------------------------ URL */

/**
 * Ghép đường dẫn API: đường dẫn bắt đầu bằng `/api/` hoặc `/internal/` giữ nguyên (ví dụ audio_url do API
 * trả về), còn lại được thêm tiền tố {@link API_PREFIX}. Giá trị query null/undefined bị bỏ, mảng nối bằng dấu phẩy
 * (ví dụ `status=queued,running`).
 */
export function apiUrl(path: string, query?: QueryParams): string {
  const base = path.startsWith('/api/') || path.startsWith('/internal/') ? path : `${API_PREFIX}${path}`;
  if (!query) return base;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined) continue;
    if (Array.isArray(value)) {
      if (value.length === 0) continue;
      params.set(key, value.map(String).join(','));
    } else {
      params.set(key, String(value));
    }
  }
  const qs = params.toString();
  if (!qs) return base;
  return `${base}${base.includes('?') ? '&' : '?'}${qs}`;
}

/**
 * Template tag mã hoá từng giá trị chèn vào đường dẫn:
 * `apiPath\`/jobs/${jobId}/segments/${segId}\`` → `/jobs/job_7k2m9qxa/segments/seg_00012`.
 */
export function apiPath(strings: TemplateStringsArray, ...values: (string | number)[]): string {
  return strings.reduce(
    (acc, part, i) => acc + part + (i < values.length ? encodeURIComponent(String(values[i])) : ''),
    '',
  );
}

/* ------------------------------------------------------------------ fetch */

export type ResponseKind = 'json' | 'text' | 'blob';

export interface RequestOptions {
  method?: HttpMethod;
  query?: QueryParams;
  /** Body JSON (đặt Content-Type application/json; charset=utf-8). */
  json?: unknown;
  /** Body thô (FormData, Blob...) khi không dùng `json`. */
  body?: BodyInit;
  headers?: Readonly<Record<string, string>>;
  signal?: AbortSignal;
  /** Bỏ qua việc tự chuyển trang đăng nhập khi gặp 401 (form đăng nhập, guard tự xử lý). */
  skipAuthRedirect?: boolean;
  /** Header Idempotency-Key (POST /billing/orders, POST /admin/users/{user_id}/credits). */
  idempotencyKey?: string;
  /** Status không phải 2xx vẫn đọc như thành công, ví dụ 503 của GET /health (body cùng dạng). */
  okStatuses?: readonly number[];
  /** Cách đọc body; mặc định `json` (body không phải JSON thì trả chuỗi). */
  responseType?: ResponseKind;
}

export interface ApiResult<T> {
  data: T;
  status: number;
  headers: Headers;
  /** Header Location của 201. */
  location: string | null;
  /** Idempotent-Replayed: true khi máy chủ trả lại response cũ. */
  replayed: boolean;
  /** Mảng warnings của response thành công (ví dụ VI_TOO_LONG khi approve). */
  warnings: ApiWarning[];
}

function readWarnings(data: unknown): ApiWarning[] {
  if (data && typeof data === 'object' && 'warnings' in data) {
    const warnings = data.warnings;
    if (Array.isArray(warnings)) return warnings as ApiWarning[];
  }
  return [];
}

async function readBody(res: Response, kind: ResponseKind): Promise<unknown> {
  if (res.status === 204 || res.status === 205) return undefined;
  if (kind === 'blob') return res.blob();
  const text = await res.text();
  if (kind === 'text') return text;
  if (!text) return undefined;
  const type = res.headers.get('content-type') ?? '';
  if (!type.includes('json')) return text;
  try {
    return JSON.parse(text) as unknown;
  } catch (cause) {
    throw new ApiError({
      status: res.status,
      code: CLIENT_ERROR.BAD_RESPONSE,
      message: 'Máy chủ trả dữ liệu không đọc được.',
      cause,
    });
  }
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException
    ? error.name === 'AbortError'
    : Boolean(error) && typeof error === 'object' && (error as { name?: unknown }).name === 'AbortError';
}

/** Gọi API và trả kèm status, header. Lỗi luôn là {@link ApiError}. */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<ApiResult<T>> {
  const headers = new Headers({ Accept: 'application/json' });
  let body = options.body;
  if (options.json !== undefined) {
    headers.set('Content-Type', 'application/json; charset=utf-8');
    body = JSON.stringify(options.json);
  }
  if (options.idempotencyKey) headers.set('Idempotency-Key', options.idempotencyKey);
  for (const [key, value] of Object.entries(options.headers ?? {})) headers.set(key, value);

  let res: Response;
  try {
    res = await fetch(apiUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body: body ?? null,
      credentials: 'same-origin',
      signal: options.signal ?? null,
    });
  } catch (cause) {
    if (isAbortError(cause) || options.signal?.aborted) {
      throw new ApiError({ status: 0, code: CLIENT_ERROR.ABORTED, message: 'Yêu cầu đã bị huỷ.', cause });
    }
    throw new ApiError({
      status: 0,
      code: CLIENT_ERROR.NETWORK,
      message: 'Không kết nối được tới máy chủ.',
      cause,
    });
  }

  if (!res.ok && !options.okStatuses?.includes(res.status)) {
    let text: string;
    try {
      text = await res.text();
    } catch {
      text = '';
    }
    const error = errorFromResponse(res.status, text, res.headers.get('Retry-After'));
    notifyUnauthorized(error, options.skipAuthRedirect);
    throw error;
  }

  let data: unknown;
  try {
    data = await readBody(res, options.responseType ?? 'json');
  } catch (cause) {
    if (cause instanceof ApiError) throw cause;
    if (isAbortError(cause) || options.signal?.aborted) {
      throw new ApiError({ status: 0, code: CLIENT_ERROR.ABORTED, message: 'Yêu cầu đã bị huỷ.', cause });
    }
    throw new ApiError({
      status: 0,
      code: CLIENT_ERROR.NETWORK,
      message: 'Mất kết nối khi đang nhận dữ liệu.',
      cause,
    });
  }
  return {
    data: data as T,
    status: res.status,
    headers: res.headers,
    location: res.headers.get('Location'),
    replayed: res.headers.get('Idempotent-Replayed') === 'true',
    warnings: readWarnings(data),
  };
}

type BodylessOptions = Omit<RequestOptions, 'method' | 'json' | 'body'>;

/** Rút gọn cho các lần gọi chỉ cần data. */
export const api = {
  get<T>(path: string, options?: BodylessOptions): Promise<T> {
    return request<T>(path, { ...options, method: 'GET' }).then((r) => r.data);
  },
  post<T>(path: string, json?: unknown, options?: BodylessOptions): Promise<T> {
    return request<T>(path, { ...options, method: 'POST', json }).then((r) => r.data);
  },
  put<T>(path: string, json?: unknown, options?: BodylessOptions): Promise<T> {
    return request<T>(path, { ...options, method: 'PUT', json }).then((r) => r.data);
  },
  patch<T>(path: string, json?: unknown, options?: BodylessOptions): Promise<T> {
    return request<T>(path, { ...options, method: 'PATCH', json }).then((r) => r.data);
  },
  delete<T = void>(path: string, options?: BodylessOptions): Promise<T> {
    return request<T>(path, { ...options, method: 'DELETE' }).then((r) => r.data);
  },
};

/* ------------------------------------------------------------------ upload bằng XHR */

export interface UploadProgress {
  loaded: number;
  total: number;
  /** 0–1; 0 khi trình duyệt chưa biết tổng dung lượng. */
  fraction: number;
}

export interface UploadOptions {
  method?: 'POST' | 'PUT';
  query?: QueryParams;
  headers?: Readonly<Record<string, string>>;
  /** Huỷ request (nút "Huỷ tải lên"): máy chủ bỏ phần file đã nhận, không tạo job. */
  signal?: AbortSignal;
  onProgress?: (progress: UploadProgress) => void;
  /** Trình duyệt đã gửi xong file, máy chủ đang kiểm tra (ffprobe): mục "Đang kiểm tra video". */
  onUploaded?: () => void;
  skipAuthRedirect?: boolean;
}

/** Tạo XMLHttpRequest; tách riêng để unit test thay bằng bản giả. */
export type XhrFactory = () => XMLHttpRequest;

let xhrFactory: XhrFactory = () => new XMLHttpRequest();

/** Chỉ dùng trong test. */
export function setXhrFactory(factory: XhrFactory | null): void {
  xhrFactory = factory ?? (() => new XMLHttpRequest());
}

function parseXhrHeaders(raw: string): Headers {
  const headers = new Headers();
  for (const line of raw.trim().split(/[\r\n]+/)) {
    const idx = line.indexOf(':');
    if (idx <= 0) continue;
    const name = line.slice(0, idx).trim();
    const value = line.slice(idx + 1).trim();
    try {
      headers.append(name, value);
    } catch {
      // Bỏ header có tên không hợp lệ.
    }
  }
  return headers;
}

/**
 * Gửi multipart/form-data bằng XHR để có phần trăm tải lên và huỷ được trước khi gửi xong
 * (POST /api/v1/jobs, POST /api/v1/voices, PUT ref-audio). Không đặt Content-Type để trình duyệt tự thêm boundary.
 */
export function upload<T>(path: string, form: FormData, options: UploadOptions = {}): Promise<ApiResult<T>> {
  return new Promise<ApiResult<T>>((resolve, reject) => {
    const { signal } = options;
    if (signal?.aborted) {
      reject(new ApiError({ status: 0, code: CLIENT_ERROR.ABORTED, message: 'Đã huỷ tải lên.' }));
      return;
    }
    const xhr = xhrFactory();
    let settled = false;
    const onAbortSignal = () => xhr.abort();
    const finish = (fn: () => void) => {
      if (settled) return;
      settled = true;
      signal?.removeEventListener('abort', onAbortSignal);
      fn();
    };

    xhr.open(options.method ?? 'POST', apiUrl(path, options.query));
    xhr.setRequestHeader('Accept', 'application/json');
    for (const [key, value] of Object.entries(options.headers ?? {})) xhr.setRequestHeader(key, value);

    xhr.upload.onprogress = (event: ProgressEvent) => {
      const total = event.lengthComputable ? event.total : 0;
      options.onProgress?.({ loaded: event.loaded, total, fraction: total > 0 ? event.loaded / total : 0 });
    };
    xhr.upload.onload = () => {
      options.onUploaded?.();
    };

    xhr.onload = () => {
      const headers = parseXhrHeaders(xhr.getAllResponseHeaders());
      const text = typeof xhr.responseText === 'string' ? xhr.responseText : '';
      if (xhr.status < 200 || xhr.status >= 300) {
        const error =
          xhr.status === 0
            ? new ApiError({ status: 0, code: CLIENT_ERROR.NETWORK, message: 'Mất kết nối khi đang tải lên.' })
            : errorFromResponse(xhr.status, text, headers.get('Retry-After'));
        notifyUnauthorized(error, options.skipAuthRedirect);
        finish(() => reject(error));
        return;
      }
      let data: unknown = undefined;
      if (text && xhr.status !== 204) {
        try {
          data = JSON.parse(text) as unknown;
        } catch (cause) {
          finish(() =>
            reject(
              new ApiError({
                status: xhr.status,
                code: CLIENT_ERROR.BAD_RESPONSE,
                message: 'Máy chủ trả dữ liệu không đọc được.',
                cause,
              }),
            ),
          );
          return;
        }
      }
      finish(() =>
        resolve({
          data: data as T,
          status: xhr.status,
          headers,
          location: headers.get('Location'),
          replayed: headers.get('Idempotent-Replayed') === 'true',
          warnings: readWarnings(data),
        }),
      );
    };
    xhr.onerror = () => {
      finish(() =>
        reject(new ApiError({ status: 0, code: CLIENT_ERROR.NETWORK, message: 'Mất kết nối khi đang tải lên.' })),
      );
    };
    xhr.ontimeout = xhr.onerror;
    xhr.onabort = () => {
      finish(() => reject(new ApiError({ status: 0, code: CLIENT_ERROR.ABORTED, message: 'Đã huỷ tải lên.' })));
    };

    signal?.addEventListener('abort', onAbortSignal, { once: true });
    xhr.send(form);
  });
}
