/**
 * API Credit và giao dịch của khu quản trị (docs/spec/06-hợp-đồng-api--02-endpoint.md, mục Quản trị và Thanh toán;
 * ADR 0605): gói credit, cài đặt giá, danh sách đơn mua (lọc, tóm tắt, CSV) và hoàn tiền. Chỉ src/admin import
 * file này nên nó nằm trong chunk "admin".
 */
import { keepPreviousData, queryOptions } from '@tanstack/react-query';

import { api, apiPath, request, type QueryParams } from './client';
import { qk, type AdminTransactionParams } from './queryKeys';
import type { ApiSchemas } from './types';

export type AdminPack = ApiSchemas['AdminPack'];
export type AdminPacksResponse = ApiSchemas['AdminPacksResponse'];
export type PackCreateBody = ApiSchemas['PackCreateRequest'];
export type PackUpdateBody = ApiSchemas['PackUpdateRequest'];
export type PricingSettings = ApiSchemas['PricingSettingsResponse'];
export type PricingSettingsBody = ApiSchemas['PricingSettingsUpdate'];
export type ExtraVersion = PricingSettings['extra_version'];
export type RerunEdited = PricingSettings['rerun_edited'];
export type CreditExpiry = PricingSettings['credit_expiry'];
export type TransactionItem = ApiSchemas['TransactionItem'];
export type TransactionsResponse = ApiSchemas['TransactionsResponse'];
export type TransactionsSummary = ApiSchemas['TransactionsSummary'];
export type OrderStatus = TransactionItem['status'];
export type PaymentMethod = TransactionItem['method'];
export type RefundResult = ApiSchemas['RefundResponse'];
export type PublicPacksResponse = ApiSchemas['PacksResponse'];
export type PaymentProvider = TransactionItem['provider'];
export type BankTransfer = ApiSchemas['BankTransferItem'];
export type BankTransfersResponse = ApiSchemas['BankTransfersResponse'];
export type BankTransfersSummary = ApiSchemas['BankTransfersSummary'];
export type BankTransferResult = BankTransfer['result'];

/** Bộ lọc của GET /admin/billing/bank-transfers. */
export interface BankTransferFilters {
  unmatched?: boolean;
  from?: string;
  to?: string;
  page?: number;
  page_size?: number;
}

/**
 * GET /api/v1/admin/billing/bank-transfers: tiền vào ngân hàng SePay báo về, kể cả khoản chưa cộng được credit
 * (docs/adr/1029). summary tính trên khoảng ngày, không theo `unmatched`.
 */
export const bankTransfersQuery = (params: BankTransferFilters) =>
  queryOptions({
    queryKey: qk.admin.billing.bankTransfers({
      unmatched: params.unmatched,
      page: params.page,
      from: params.from,
      to: params.to,
    }),
    queryFn: ({ signal }) =>
      api.get<BankTransfersResponse>('/admin/billing/bank-transfers', {
        signal,
        query: {
          unmatched: params.unmatched ? 'true' : undefined,
          from: params.from,
          to: params.to,
          page: params.page,
          page_size: params.page_size,
        },
      }),
    placeholderData: keepPreviousData,
  });

/** POST /api/v1/admin/billing/bank-transfers/{id}/resolve: đánh dấu đã xử lý tay. 404 NOT_FOUND. */
export function resolveBankTransfer(eventId: string): Promise<BankTransfer> {
  return api.post<BankTransfer>(apiPath`/admin/billing/bank-transfers/${eventId}/resolve`);
}

/** Bộ lọc của GET /admin/billing/transactions (khoá cache dùng thêm from, to, pack_id). */
export interface TransactionFilters extends AdminTransactionParams {
  pack_id?: string;
  from?: string;
  to?: string;
  user_id?: string;
}

function transactionQuery(params: TransactionFilters): QueryParams {
  return {
    status: params.status,
    method: params.method,
    pack_id: params.pack_id,
    from: params.from,
    to: params.to,
    user_id: params.user_id,
    q: params.q,
    page: params.page,
    page_size: params.page_size,
  };
}

/** Khoá cache: dùng chung khoá của queryKeys (status, method, pack, q, page...) cộng ngày và gói. */
function transactionKey(params: TransactionFilters) {
  const { pack_id, from, to, user_id, ...rest } = params;
  return [...qk.admin.billing.transactions(rest), { pack_id, from, to, user_id }] as const;
}

/** GET /api/v1/admin/billing/packs: mọi gói kể cả gói ngừng bán, kèm orders_succeeded. */
export const adminPacksQuery = () =>
  queryOptions({
    queryKey: qk.admin.billing.packs(),
    queryFn: ({ signal }) => api.get<AdminPacksResponse>('/admin/billing/packs', { signal }),
  });

/** GET /api/v1/admin/billing/settings: cài đặt giá hiện hành (version để PUT). */
export const pricingSettingsQuery = () =>
  queryOptions({
    queryKey: qk.admin.billing.settings(),
    queryFn: ({ signal }) => api.get<PricingSettings>('/admin/billing/settings', { signal }),
  });

/** GET /api/v1/admin/billing/transactions (format=json). summary tính theo mọi bộ lọc trừ status. */
export const transactionsQuery = (params: TransactionFilters) =>
  queryOptions({
    queryKey: transactionKey(params),
    queryFn: ({ signal }) =>
      api.get<TransactionsResponse>('/admin/billing/transactions', { signal, query: transactionQuery(params) }),
    placeholderData: keepPreviousData,
  });

/**
 * GET /api/v1/billing/packs (công khai): khu quản trị chỉ đọc `simulated` để hiện banner "Thanh toán đang ở chế
 * độ thử". Cùng khoá với trang Credit của người dùng vì cùng một body.
 */
export const publicPacksQuery = () =>
  queryOptions({
    queryKey: qk.billing.packs(),
    queryFn: ({ signal }) => api.get<PublicPacksResponse>('/billing/packs', { signal, skipAuthRedirect: true }),
    staleTime: 5 * 60_000,
  });

/** POST /api/v1/admin/billing/packs: 201 gói mới (sort_order lớn nhất + 1). 400 khi tên trùng hoặc số sai. */
export function createPack(body: PackCreateBody): Promise<AdminPack> {
  return api.post<AdminPack>('/admin/billing/packs', body);
}

/** PATCH /api/v1/admin/billing/packs/{pack_id}: sửa gói hoặc bật tắt Đang bán. 404 PACK_NOT_FOUND. */
export function updatePack(packId: string, body: PackUpdateBody): Promise<AdminPack> {
  return api.patch<AdminPack>(apiPath`/admin/billing/packs/${packId}`, body);
}

/** PUT /api/v1/admin/billing/settings: thêm một dòng pricing_settings; 409 VERSION_CONFLICT khi version cũ. */
export function savePricingSettings(body: PricingSettingsBody): Promise<PricingSettings> {
  return api.put<PricingSettings>('/admin/billing/settings', body);
}

/**
 * POST /api/v1/admin/billing/transactions/{order_id}/refund: 404 ORDER_NOT_FOUND, 409 ORDER_NOT_REFUNDABLE,
 * 422 ADJUSTMENT_EXCEEDS_BALANCE. Gọi lặp không trừ hai lần.
 */
export function refundOrder(orderId: string): Promise<RefundResult> {
  return api.post<RefundResult>(apiPath`/admin/billing/transactions/${orderId}/refund`);
}

/** File tải về từ API: nội dung và tên file theo Content-Disposition. */
export interface DownloadedFile {
  blob: Blob;
  filename: string;
}

/** Tên file trong header Content-Disposition (filename*=UTF-8''... hoặc filename="..."). */
export function filenameFromDisposition(header: string | null, fallback: string): string {
  if (!header) return fallback;
  const star = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/.exec(header);
  if (star?.[1]) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ''));
    } catch {
      // Tên mã hoá sai: dùng tên thường bên dưới.
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/.exec(header)?.[1]?.trim() ?? '';
  return plain.length > 0 ? plain : fallback;
}

/** Gọi một endpoint trả file (CSV) và đọc thành Blob, giữ cookie phiên quản trị. */
export async function downloadFile(path: string, query: QueryParams, fallbackName: string): Promise<DownloadedFile> {
  const res = await request<Blob>(path, {
    query,
    responseType: 'blob',
    headers: { Accept: 'text/csv, application/json' },
  });
  return { blob: res.data, filename: filenameFromDisposition(res.headers.get('Content-Disposition'), fallbackName) };
}

/** GET /api/v1/admin/billing/transactions?format=csv: toàn bộ đơn theo bộ lọc (không phân trang). */
export function downloadTransactionsCsv(params: TransactionFilters): Promise<DownloadedFile> {
  const { page: _page, page_size: _size, ...filters } = params;
  return downloadFile(
    '/admin/billing/transactions',
    { ...transactionQuery(filters), format: 'csv' },
    'giao-dich.csv',
  );
}

/**
 * Đọc lại trạng thái mới nhất của một đơn (nút "Kiểm tra lại thanh toán"): tìm theo mã giao dịch rồi khớp id.
 * Không còn thấy đơn thì null.
 */
export async function findTransaction(item: Pick<TransactionItem, 'id' | 'code'>): Promise<TransactionItem | null> {
  const res = await api.get<TransactionsResponse>('/admin/billing/transactions', {
    query: { q: item.code, page: 1, page_size: 20 },
  });
  return res.items.find((t) => t.id === item.id) ?? null;
}
