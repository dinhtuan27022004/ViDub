/**
 * Mua gói credit bằng thanh toán thử (docs/spec/06-hợp-đồng-api--02-endpoint.md mục Thanh toán, ADR 0602):
 * GET /billing/packs, POST /billing/orders, GET /billing/orders/{order_id}, POST .../confirm, GET .../invoice.
 */
import { queryOptions } from '@tanstack/react-query';

import { api, apiPath, request } from './client';
import { qk } from './queryKeys';
import type { ApiSchemas } from './types';

export type PacksResponse = ApiSchemas['PacksResponse'];
export type Pack = ApiSchemas['PackPublic'];
export type PaymentMethod = PacksResponse['methods'][number];
export type Order = ApiSchemas['OrderResponse'];
export type OrderStatus = Order['status'];
export type Invoice = ApiSchemas['InvoiceResponse'];

/** Gói đang bán (công khai), sắp theo sort_order. */
export const packsQuery = () =>
  queryOptions({
    queryKey: qk.billing.packs(),
    queryFn: ({ signal }) => api.get<PacksResponse>('/billing/packs', { signal }),
    staleTime: 5 * 60_000,
  });

export interface CreateOrderInput {
  packId: string;
  method: PaymentMethod;
  /** Cùng khoá và cùng body thì máy chủ trả lại đơn cũ (bấm hai lần, mạng chập chờn). */
  idempotencyKey: string;
}

/** POST /api/v1/billing/orders: 201 đơn pending kèm next_action (mã QR minh hoạ, hạn 15 phút). */
export async function createOrder({ packId, method, idempotencyKey }: CreateOrderInput): Promise<Order> {
  const res = await request<Order>('/billing/orders', {
    method: 'POST',
    json: { pack_id: packId, method },
    idempotencyKey,
  });
  return res.data;
}

export function getOrder(orderId: string, signal?: AbortSignal): Promise<Order> {
  return api.get<Order>(apiPath`/billing/orders/${orderId}`, { signal });
}

/**
 * Nút "Tôi đã thanh toán" (succeeded) hoặc "Giả lập thanh toán thất bại" (failed) của thanh toán thử. Gọi lại cùng
 * outcome trả kết quả cũ; 409 ORDER_NOT_PENDING, 410 ORDER_EXPIRED.
 */
export function confirmOrder(orderId: string, outcome: 'succeeded' | 'failed'): Promise<Order> {
  return api.post<Order>(apiPath`/billing/orders/${orderId}/confirm`, { outcome });
}

/** Hoá đơn minh hoạ (JSON) của đơn thành công hoặc đã hoàn tiền; đơn khác trả 409 INVOICE_NOT_AVAILABLE. */
export function getInvoice(orderId: string, signal?: AbortSignal): Promise<Invoice> {
  return api.get<Invoice>(apiPath`/billing/orders/${orderId}/invoice`, { signal });
}

/** Trang hoá đơn in được (format=html) để lưu về máy; trình duyệt in ra PDF được. */
export function getInvoiceHtml(orderId: string, signal?: AbortSignal): Promise<string> {
  return api.get<string>(apiPath`/billing/orders/${orderId}/invoice`, {
    signal,
    query: { format: 'html' },
    responseType: 'text',
    headers: { Accept: 'text/html' },
  });
}

/** Khoá idempotency mới cho một lần tạo đơn. */
export function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}-${Math.random().toString(16).slice(2)}`;
}
