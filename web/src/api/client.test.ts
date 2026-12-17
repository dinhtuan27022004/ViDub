import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  api,
  ApiError,
  apiPath,
  apiUrl,
  CLIENT_ERROR,
  conflictCurrent,
  errorFromResponse,
  hasErrorCode,
  isVersionConflict,
  request,
  setUnauthorizedHandler,
  setXhrFactory,
  upload,
  type UploadProgress,
} from './client';
import { shouldRetryQuery } from './queryClient';

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...headers },
  });
}

function errorBody(code: string, details: Record<string, unknown> = {}, message = 'Câu của máy chủ') {
  return { error: { code, message, details } };
}

describe('apiUrl và apiPath', () => {
  it('thêm tiền tố /api/v1, giữ nguyên đường dẫn đã đầy đủ', () => {
    expect(apiUrl('/jobs')).toBe('/api/v1/jobs');
    expect(apiUrl('/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts')).toBe(
      '/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts',
    );
    expect(apiUrl('/internal/jobs/job_1/bundle')).toBe('/internal/jobs/job_1/bundle');
  });

  it('bỏ giá trị rỗng, nối mảng bằng dấu phẩy', () => {
    expect(
      apiUrl('/jobs', { status: ['queued', 'running'], q: undefined, page: 2, sort: null, stale: false, empty: [] }),
    ).toBe('/api/v1/jobs?status=queued%2Crunning&page=2&stale=false');
    expect(apiUrl('/api/v1/x?kind=tts', { a: 1 })).toBe('/api/v1/x?kind=tts&a=1');
  });

  it('mã hoá giá trị chèn vào đường dẫn', () => {
    expect(apiPath`/jobs/${'job_7k2m9qxa'}/segments/${'seg_00012'}`).toBe('/jobs/job_7k2m9qxa/segments/seg_00012');
    expect(apiPath`/voices/${'a/b?c'}`).toBe('/voices/a%2Fb%3Fc');
    expect(apiPath`/admin/eval/mos/responses/${'5Q8W-2E3R'}`).toBe('/admin/eval/mos/responses/5Q8W-2E3R');
  });
});

describe('errorFromResponse', () => {
  it('đọc lỗi đúng dạng hợp đồng', () => {
    const err = errorFromResponse(
      400,
      JSON.stringify(errorBody('VALIDATION_ERROR', { fields: [{ field: 'version', issue: 'bắt buộc phải có' }] })),
      null,
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(400);
    expect(err.code).toBe('VALIDATION_ERROR');
    expect(err.fields).toEqual([{ field: 'version', issue: 'bắt buộc phải có' }]);
    expect(err.field).toBe('version');
  });

  it('details.field được ưu tiên làm trường lỗi', () => {
    const err = errorFromResponse(422, JSON.stringify(errorBody('INVALID_OPTIONS', { field: 'tts.adapter' })), null);
    expect(err.field).toBe('tts.adapter');
  });

  it('429 lấy retry_after từ details hoặc header Retry-After', () => {
    expect(errorFromResponse(429, JSON.stringify(errorBody('RATE_LIMITED', { retry_after: 60 })), '30').retryAfter).toBe(60);
    expect(errorFromResponse(429, JSON.stringify(errorBody('RATE_LIMITED')), '45').retryAfter).toBe(45);
  });

  it('body không đúng dạng (proxy 502) thành mã HTTP_502', () => {
    const err = errorFromResponse(502, 'Bad Gateway', null);
    expect(err.code).toBe('HTTP_502');
    expect(err.details).toEqual({});
  });

  it('details không phải object thì thành {}', () => {
    const err = errorFromResponse(409, JSON.stringify({ error: { code: 'JOB_BUSY', message: 'x', details: null } }), null);
    expect(err.details).toEqual({});
  });
});

describe('request', () => {
  const fetchMock = vi.fn<typeof fetch>();
  const onUnauthorized = vi.fn<(error: ApiError) => void>();

  beforeEach(() => {
    fetchMock.mockReset();
    onUnauthorized.mockReset();
    vi.stubGlobal('fetch', fetchMock);
    setUnauthorizedHandler(onUnauthorized);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    setUnauthorizedHandler(null);
  });

  it('gửi JSON cùng origin và đọc kết quả, Location, warnings', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(202, { job_id: 'job_1', warnings: [{ code: 'VI_TOO_LONG', segment_id: 'seg_00031' }] }, {
        Location: '/api/v1/jobs/job_1',
      }),
    );
    const result = await request<{ job_id: string }>('/jobs/job_1/approve', { method: 'POST', json: {} });
    expect(result.status).toBe(202);
    expect(result.data.job_id).toBe('job_1');
    expect(result.location).toBe('/api/v1/jobs/job_1');
    expect(result.warnings).toEqual([{ code: 'VI_TOO_LONG', segment_id: 'seg_00031' }]);
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe('/api/v1/jobs/job_1/approve');
    expect(init?.credentials).toBe('same-origin');
    expect(init?.method).toBe('POST');
    const headers = new Headers(init?.headers);
    expect(headers.get('Content-Type')).toBe('application/json; charset=utf-8');
    expect(headers.get('Accept')).toBe('application/json');
    expect(init?.body).toBe('{}');
  });

  it('204 trả undefined', async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(api.delete('/jobs/job_1')).resolves.toBeUndefined();
  });

  it('gắn Idempotency-Key và đọc Idempotent-Replayed', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(201, { id: 'led_1' }, { 'Idempotent-Replayed': 'true' }));
    const result = await request('/admin/users/usr_1/credits', {
      method: 'POST',
      json: { amount: 5 },
      idempotencyKey: 'adjust-12345678',
    });
    expect(result.replayed).toBe(true);
    expect(new Headers(fetchMock.mock.calls[0]?.[1]?.headers).get('Idempotency-Key')).toBe('adjust-12345678');
  });

  it('lỗi API thành ApiError, 409 VERSION_CONFLICT giữ details.current', async () => {
    const current = { id: 'seg_00012', version: 3, vi: 'Sao giờ này anh mới tới?' };
    fetchMock.mockResolvedValueOnce(jsonResponse(409, errorBody('VERSION_CONFLICT', { current })));
    const error = await api.patch('/jobs/j/segments/seg_00012', { vi: 'x', version: 2 }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(isVersionConflict(error)).toBe(true);
    expect(conflictCurrent<typeof current>(error)).toEqual(current);
    expect(hasErrorCode(error, 'JOB_BUSY', 'VERSION_CONFLICT')).toBe(true);
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it('401 UNAUTHORIZED gọi handler chuyển trang đăng nhập', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(401, errorBody('UNAUTHORIZED')));
    await expect(api.get('/jobs')).rejects.toMatchObject({ status: 401, code: 'UNAUTHORIZED' });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it('401 của form đăng nhập hoặc khi đã yêu cầu bỏ qua thì không chuyển trang', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(401, errorBody('INVALID_CREDENTIALS')));
    await expect(api.post('/auth/login', {})).rejects.toMatchObject({ code: 'INVALID_CREDENTIALS' });
    fetchMock.mockResolvedValueOnce(jsonResponse(401, errorBody('UNAUTHORIZED')));
    await expect(api.get('/auth/me', { skipAuthRedirect: true })).rejects.toMatchObject({ code: 'UNAUTHORIZED' });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it('okStatuses: 503 của /health vẫn đọc body', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(503, { status: 'down', checks: { database: 'error' } }));
    const result = await request<{ status: string }>('/health', { okStatuses: [503] });
    expect(result.status).toBe(503);
    expect(result.data.status).toBe('down');
  });

  it('mất mạng thành NETWORK_ERROR, huỷ thành ABORTED', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await expect(api.get('/jobs')).rejects.toMatchObject({ status: 0, code: CLIENT_ERROR.NETWORK });

    const controller = new AbortController();
    controller.abort();
    fetchMock.mockRejectedValueOnce(new DOMException('aborted', 'AbortError'));
    const error = await api.get('/jobs', { signal: controller.signal }).catch((e: unknown) => e);
    expect(error).toMatchObject({ code: CLIENT_ERROR.ABORTED });
    expect((error as ApiError).isAborted).toBe(true);
  });

  it('JSON hỏng thành BAD_RESPONSE', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response('{nope', { status: 200, headers: { 'Content-Type': 'application/json' } }),
    );
    await expect(api.get('/jobs')).rejects.toMatchObject({ code: CLIENT_ERROR.BAD_RESPONSE });
  });
});

/** XMLHttpRequest giả đủ cho upload(). */
class FakeXhr {
  static last: FakeXhr | null = null;
  method = '';
  url = '';
  headers: Record<string, string> = {};
  body: unknown = null;
  status = 0;
  responseText = '';
  responseHeaders = '';
  aborted = false;
  upload: { onprogress: ((ev: ProgressEvent) => void) | null; onload: (() => void) | null } = {
    onprogress: null,
    onload: null,
  };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  onabort: (() => void) | null = null;

  constructor() {
    FakeXhr.last = this;
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value;
  }
  getAllResponseHeaders() {
    return this.responseHeaders;
  }
  send(body: unknown) {
    this.body = body;
  }
  abort() {
    this.aborted = true;
    this.onabort?.();
  }
  /** Giả lập trình duyệt gửi được `loaded` trên `total` byte. */
  progress(loaded: number, total: number) {
    this.upload.onprogress?.({ loaded, total, lengthComputable: true } as ProgressEvent);
  }
  respond(status: number, body: unknown, headers = '') {
    this.upload.onload?.();
    this.status = status;
    this.responseText = body === undefined ? '' : JSON.stringify(body);
    this.responseHeaders = headers;
    this.onload?.();
  }
}

describe('upload (XHR)', () => {
  beforeEach(() => {
    FakeXhr.last = null;
    setXhrFactory(() => new FakeXhr() as unknown as XMLHttpRequest);
  });

  afterEach(() => {
    setXhrFactory(null);
    setUnauthorizedHandler(null);
  });

  function lastXhr(): FakeXhr {
    if (!FakeXhr.last) throw new Error('chưa tạo XHR');
    return FakeXhr.last;
  }

  it('báo phần trăm, báo đã gửi xong rồi trả 201 kèm Location', async () => {
    const progress: UploadProgress[] = [];
    const onUploaded = vi.fn();
    const form = new FormData();
    form.append('options', JSON.stringify({ source_lang: 'auto' }));
    const promise = upload<{ id: string }>('/jobs', form, { onProgress: (p) => progress.push(p), onUploaded });
    const xhr = lastXhr();
    expect(xhr.method).toBe('POST');
    expect(xhr.url).toBe('/api/v1/jobs');
    expect(xhr.headers.Accept).toBe('application/json');
    expect(xhr.headers['Content-Type']).toBeUndefined();
    expect(xhr.body).toBe(form);
    xhr.progress(31, 100);
    xhr.progress(100, 100);
    xhr.respond(201, { id: 'job_7k2m9qxa' }, 'Location: /api/v1/jobs/job_7k2m9qxa\r\nContent-Type: application/json');
    const result = await promise;
    expect(progress.map((p) => p.fraction)).toEqual([0.31, 1]);
    expect(onUploaded).toHaveBeenCalledTimes(1);
    expect(result.status).toBe(201);
    expect(result.data.id).toBe('job_7k2m9qxa');
    expect(result.location).toBe('/api/v1/jobs/job_7k2m9qxa');
  });

  it('lỗi 402 thành ApiError có details', async () => {
    const promise = upload('/jobs', new FormData());
    lastXhr().respond(402, errorBody('INSUFFICIENT_CREDITS', { required: 6, balance: 2, shortfall: 4 }));
    await expect(promise).rejects.toMatchObject({
      status: 402,
      code: 'INSUFFICIENT_CREDITS',
      details: { required: 6, balance: 2, shortfall: 4 },
    });
  });

  it('mất mạng giữa chừng thành NETWORK_ERROR', async () => {
    const promise = upload('/jobs', new FormData());
    lastXhr().onerror?.();
    await expect(promise).rejects.toMatchObject({ code: CLIENT_ERROR.NETWORK, status: 0 });
  });

  it('nút "Huỷ tải lên": abort qua AbortSignal', async () => {
    const controller = new AbortController();
    const promise = upload('/jobs', new FormData(), { signal: controller.signal });
    const xhr = lastXhr();
    controller.abort();
    await expect(promise).rejects.toMatchObject({ code: CLIENT_ERROR.ABORTED });
    expect(xhr.aborted).toBe(true);
  });

  it('signal đã huỷ thì không gửi', async () => {
    const controller = new AbortController();
    controller.abort();
    await expect(upload('/jobs', new FormData(), { signal: controller.signal })).rejects.toMatchObject({
      code: CLIENT_ERROR.ABORTED,
    });
    expect(FakeXhr.last).toBeNull();
  });

  it('401 UNAUTHORIZED khi tải lên cũng chuyển trang đăng nhập', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    const promise = upload('/jobs', new FormData());
    lastXhr().respond(401, errorBody('UNAUTHORIZED'));
    await expect(promise).rejects.toMatchObject({ code: 'UNAUTHORIZED' });
    expect(handler).toHaveBeenCalledTimes(1);
  });
});

describe('shouldRetryQuery', () => {
  it('không thử lại lỗi 4xx và request bị huỷ; thử lại mất mạng và 5xx tối đa 2 lần', () => {
    const err = (status: number, code = `HTTP_${status}`) => new ApiError({ status, code, message: '' });
    expect(shouldRetryQuery(0, err(404, 'JOB_NOT_FOUND'))).toBe(false);
    expect(shouldRetryQuery(0, err(401, 'UNAUTHORIZED'))).toBe(false);
    expect(shouldRetryQuery(0, err(0, CLIENT_ERROR.ABORTED))).toBe(false);
    expect(shouldRetryQuery(0, err(0, CLIENT_ERROR.NETWORK))).toBe(true);
    expect(shouldRetryQuery(1, err(502))).toBe(true);
    expect(shouldRetryQuery(2, err(502))).toBe(false);
    expect(shouldRetryQuery(0, err(507, 'DISK_FULL'))).toBe(false);
  });
});
