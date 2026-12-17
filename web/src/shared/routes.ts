/**
 * Đường dẫn trang theo docs/spec/05-chức-năng-trang-web--02-màn-hình.md. Mọi liên kết trong app dựng từ đây,
 * không viết chuỗi đường dẫn tay.
 */
import type { JobStatus } from '@/api/types';

const seg = (value: string): string => encodeURIComponent(value);

/** Tham số URL của Duyệt phụ đề mở sẵn ngăn kéo Cách xưng hô. */
export const EDITOR_ADDRESS_PARAM = 'xung-ho';

/** Mẫu route cho react-router. */
export const routePatterns = {
  landing: '/',
  login: '/login',
  home: '/home',
  jobs: '/jobs',
  jobNew: '/jobs/new',
  job: '/jobs/:jobId',
  jobSpeakers: '/jobs/:jobId/speakers',
  /** Đường cũ của bước Ma trận xưng hô; chuyển sang Duyệt phụ đề và mở ngăn kéo Cách xưng hô (docs/adr/1009). */
  jobAddress: '/jobs/:jobId/address',
  jobEditor: '/jobs/:jobId/editor',
  jobResult: '/jobs/:jobId/result',
  voices: '/voices',
  credits: '/credits',
  adminRoot: '/admin',
  adminLogin: '/admin/login',
  adminUsers: '/admin/users',
  adminBilling: '/admin/billing',
  adminEval: '/admin/eval',
  adminSystem: '/admin/system',
  mos: '/eval/:setId',
  /** Đường cũ của trang Hệ thống và Khảo sát chất lượng trước F64; tự chuyển sang khu quản trị. */
  legacySystem: '/system',
  legacyEval: '/eval',
} as const;

/** Dựng đường dẫn cụ thể. */
export const paths = {
  landing: '/',
  login: '/login',
  home: '/home',
  jobs: '/jobs',
  jobNew: '/jobs/new',
  /** Tải lên và xử lý (trang tiến độ) của một video. */
  job: (jobId: string) => `/jobs/${seg(jobId)}`,
  jobSpeakers: (jobId: string) => `/jobs/${seg(jobId)}/speakers`,
  jobEditor: (jobId: string) => `/jobs/${seg(jobId)}/editor`,
  /** Duyệt phụ đề mở sẵn ngăn kéo Cách xưng hô. */
  jobEditorAddress: (jobId: string) => `/jobs/${seg(jobId)}/editor?${EDITOR_ADDRESS_PARAM}=1`,
  jobResult: (jobId: string) => `/jobs/${seg(jobId)}/result`,
  voices: '/voices',
  credits: '/credits',
  admin: {
    login: '/admin/login',
    dashboard: '/admin',
    users: '/admin/users',
    billing: '/admin/billing',
    eval: '/admin/eval',
    system: '/admin/system',
  },
  /** Trang chấm MOS công khai. */
  mos: (setId: string) => `/eval/${seg(setId)}`,
} as const;

/**
 * Trang mở khi bấm vào một video theo trạng thái (Trang chủ, Dự án của tôi): xong mở trang video (có ngăn kéo Cài đặt
 * gom các chức năng chỉnh sửa, docs/adr/1010), dừng chờ sửa trước khi lồng giọng mở Duyệt phụ đề, còn lại mở trang tiến
 * độ.
 */
export function jobEntryPath(jobId: string, status: JobStatus): string {
  switch (status) {
    case 'awaiting_review':
      return paths.jobEditor(jobId);
    case 'completed':
      return paths.jobResult(jobId);
    case 'awaiting_speakers': // job cũ: trang tiến độ có nút lồng tiếng tiếp (docs/adr/1010)
    case 'queued':
    case 'running':
    case 'failed':
    case 'cancelled':
      return paths.job(jobId);
  }
}

/** Khu của một đường dẫn: quyết định 401 thì chuyển về trang đăng nhập nào. */
export type RouteArea = 'public' | 'user' | 'admin' | 'admin-login';

export function routeArea(pathname: string): RouteArea {
  if (pathname === paths.admin.login || pathname.startsWith(`${paths.admin.login}/`)) return 'admin-login';
  if (pathname === paths.admin.dashboard || pathname.startsWith('/admin/')) return 'admin';
  if (
    pathname === paths.landing ||
    pathname === paths.login ||
    pathname.startsWith('/eval/') ||
    pathname === routePatterns.legacyEval ||
    pathname === routePatterns.legacySystem
  ) {
    return 'public';
  }
  return 'user';
}

/** Tên tham số giữ đường quay lại sau khi đăng nhập: /login?next=%2Fjobs. */
export const NEXT_PARAM = 'next';

/** Đường dẫn trang đăng nhập (người dùng hoặc quản trị) kèm đường quay lại. */
export function loginPathFor(area: 'user' | 'admin', returnTo: string | null): string {
  const base = area === 'admin' ? paths.admin.login : paths.login;
  if (!returnTo) return base;
  return `${base}?${NEXT_PARAM}=${encodeURIComponent(returnTo)}`;
}

/**
 * Đường quay lại an toàn từ ?next=: chỉ nhận đường dẫn tương đối cùng origin, đúng khu, không quay lại chính
 * trang đăng nhập. Sai thì dùng `fallback` (/home hoặc /admin).
 */
export function safeNextPath(raw: string | null | undefined, area: 'user' | 'admin', fallback?: string): string {
  const defaultPath = fallback ?? (area === 'admin' ? paths.admin.dashboard : paths.home);
  if (!raw) return defaultPath;
  const hasControlChar = Array.from(raw).some((ch) => ch.charCodeAt(0) < 0x20);
  if (!raw.startsWith('/') || raw.startsWith('//') || raw.startsWith('/\\') || hasControlChar) {
    return defaultPath;
  }
  let pathname: string;
  try {
    pathname = new URL(raw, 'http://vidub.local').pathname;
  } catch {
    return defaultPath;
  }
  const target = routeArea(pathname);
  if (area === 'admin' ? target !== 'admin' : target !== 'user') return defaultPath;
  return raw;
}
