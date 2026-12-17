/**
 * Giả lập API cho e2e bằng page.route: mọi request tới /api/ phải khớp một handler; request lạ trả 404 theo đúng
 * dạng lỗi của hợp đồng và được ghi lại để test khẳng định không có request ngoài dự kiến.
 */
import type { Page, Request, Route } from '@playwright/test';

export interface MockResponse {
  status?: number;
  body?: unknown;
  headers?: Record<string, string>;
  /** Body thô (ví dụ luồng text/event-stream). */
  raw?: string;
}

export type MockHandler = (request: Request) => MockResponse | Promise<MockResponse>;

/** Khoá dạng "GET /api/v1/auth/me" (không gồm query). */
export type MockRoutes = Record<string, MockHandler | MockResponse>;

export interface ApiMock {
  /** Các request đã gửi tới /api, dạng "GET /api/v1/...". */
  calls: string[];
  /** Request không có handler. */
  unexpected: string[];
}

export function errorBody(code: string, message = 'Lỗi giả lập', details: Record<string, unknown> = {}) {
  return { error: { code, message, details } };
}

export async function mockApi(page: Page, routes: MockRoutes): Promise<ApiMock> {
  const mock: ApiMock = { calls: [], unexpected: [] };
  // Chỉ chặn đường dẫn bắt đầu bằng /api/ (dev server còn phục vụ mã nguồn ở /src/api/...).
  await page.route((url) => url.pathname.startsWith('/api/'), async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const key = `${request.method()} ${url.pathname}`;
    mock.calls.push(key);
    const entry = routes[key];
    if (!entry) {
      mock.unexpected.push(key);
      await route.fulfill({
        status: 404,
        contentType: 'application/json; charset=utf-8',
        body: JSON.stringify(errorBody('NOT_MOCKED', `Chưa giả lập ${key}`)),
      });
      return;
    }
    const response = typeof entry === 'function' ? await entry(request) : entry;
    await route.fulfill({
      status: response.status ?? 200,
      headers: { 'Content-Type': 'application/json; charset=utf-8', ...response.headers },
      body: response.raw ?? (response.body === undefined ? '' : JSON.stringify(response.body)),
    });
  });
  return mock;
}

export const ME = {
  id: 'usr_4k8m2q7x',
  email: 'minhanh@example.com',
  display_name: 'Minh Anh',
  role: 'user',
  status: 'active',
  email_verified: false,
  credits: { balance: 12, held: 5, low_balance: false },
  created_at: '2026-10-01T02:14:09Z',
};

export const BALANCE = {
  balance: 12,
  held: 5,
  minutes_available: 12,
  credits_per_minute: 1,
  low_balance: false,
  low_balance_threshold: 5,
};

export const UNAUTHORIZED: MockResponse = { status: 401, body: errorBody('UNAUTHORIZED', 'Bạn cần đăng nhập.') };

/** GET /api/v1/billing/packs (công khai): trang /login đọc pricing.signup_bonus. */
export const PACKS = {
  packs: [
    { id: 'pack_2d4f6h8k', name: 'Gói Dùng thử', credits: 30, price_vnd: 99000, badge: null },
    { id: 'pack_3p5r7t9v', name: 'Gói Phổ biến', credits: 100, price_vnd: 279000, badge: 'Tiết kiệm 15%' },
    { id: 'pack_4w6x8y0z', name: 'Gói Lớn', credits: 300, price_vnd: 749000, badge: null },
  ],
  pricing: { credits_per_minute: 1, signup_bonus: 10 },
  methods: ['bank_qr', 'e_wallet', 'card'],
  simulated: true,
};
