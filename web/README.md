# web — giao diện Lồng Tiếng Việt

React 18 + Vite 8 + TypeScript strict + Mantine 8 + TanStack Query 5 + react-router 6 (data router).
Một bản build, hai cây route tách nhau: ứng dụng người dùng (`src/user`) và khu quản trị (`src/admin`, chunk nạp
lười riêng), cộng trang chấm MOS công khai (`src/public`). Nguồn sự thật: `docs/spec/05-*`, `06-*`, `07-*-01-*` và
prototype `docs/prototype/project/*.dc.html`. Quyết định lệch kế hoạch: `docs/adr/0300`–`0309`.

## Lệnh

Luôn `source ../scripts/dev-env.sh` trước (cache, cổng, `PLAYWRIGHT_BROWSERS_PATH` nằm trong repo).

| Lệnh | Việc |
|---|---|
| `npm install` | Cài gói (đã ghim phiên bản, có package-lock.json). |
| `npm run dev` | Dev server http://127.0.0.1:15173 (strictPort), proxy `/api`, `/internal` → API 127.0.0.1:18000 (giữ Host, không cắt SSE). |
| `npm run build` | `tsc -b` + `vite build` + `scripts/check-bundle.mjs` (chunk `admin` chỉ nạp lười, bundle người dùng không có mã quản trị). |
| `npm run preview` | Chạy bản build ở cổng 15173. |
| `npm run typecheck` / `npm run lint` | TypeScript strict; ESLint flat config (typed + hooks + boundaries), `--max-warnings=0`. |
| `npm test` | Unit test (Vitest, chạy trên Node) cho phần logic: `src/**/*.test.ts`. |
| `npm run test:e2e` | Playwright (Chromium) ở `e2e/`; tự chạy Vite ở cổng `E2E_PORT` (mặc định 15183), mọi request `/api` phải được giả lập. Lần đầu: `npx playwright install chromium`. |
| `npm run gen:api` | `../.venvs/core/bin/python -m app.openapi` → `src/api/openapi.json` → openapi-typescript → `src/api/schema.d.ts`. Chưa có server thì giữ bản giữ chỗ (`--strict` để báo lỗi). |

Nghiệm thu của phần web: `npm run typecheck && npm run lint && npm test && npm run build && npm run test:e2e`.

## Cấu trúc và ranh giới

```
src/
  main.tsx, router.tsx, RootLayout.tsx   # ghép app: provider, bảng route, xử lý 401 toàn cục
  api/      client.ts (fetch, ApiError, upload XHR), queryClient.ts, queryKeys.ts (qk), queries.ts,
            auth.ts, admin.ts (chỉ khu quản trị), types.ts + events.ts (kiểu theo hợp đồng), schema.d.ts (sinh)
  shared/   dùng chung cho mọi khu: theme/, styles/, components/, hooks/, format.ts, errors.ts,
            routes.ts (đường dẫn), jobStatus.ts, ledger.ts
  user/     routes.tsx, auth/ (useMe, RequireUser), components/ (AppShell, TopBar, PageContainer, JobHeader,
            JourneyBar, ProcessingDialog...), pages/*.tsx
  admin/    AdminApp.tsx (route /admin/*), auth/ (useAdminMe, RequireAdmin), components/ (AdminShell,
            AdminPageHeader, TechDetails), pages/*.tsx
  public/   MosPage.tsx (/eval/:setId)
e2e/        Playwright; mockApi.ts giả lập API bằng page.route
```

ESLint (`eslint-plugin-boundaries`) chặn: `src/user` ↔ `src/admin` import lẫn nhau; `src/shared` chỉ import
`src/api`; `src/api` không import gì khác. Thứ gì cả hai khu cần thì đặt ở `src/shared` (component, hook) hoặc
`src/api` (gọi API, kiểu). Import bằng alias `@/` (`@/shared/format`), file cùng khu dùng đường dẫn tương đối.

## Route

| Đường dẫn | Trang (file) | Khung |
|---|---|---|
| `/` | Trang giới thiệu — `user/pages/HomePage.tsx` | công khai |
| `/login` | Đăng nhập và tạo tài khoản — `user/pages/LoginPage.tsx` | công khai |
| `/home` | Trang chủ — `user/pages/DashboardPage.tsx` | AppShell |
| `/jobs` | Dự án của tôi — `user/pages/JobsPage.tsx` | AppShell |
| `/jobs/new`, `/jobs/:jobId` | Tải lên và xử lý — `user/pages/JobUploadPage.tsx` | AppShell, không có thanh hành trình |
| `/jobs/:jobId/speakers` | Thông tin nhân vật (bước 1) — `SpeakersPage.tsx` | AppShell + JobHeader + JourneyBar |
| `/jobs/:jobId/address` | Ma trận xưng hô (bước 2) — `AddressPage.tsx` | như trên |
| `/jobs/:jobId/editor` | Duyệt phụ đề (bước 3) — `EditorPage.tsx` | như trên |
| `/jobs/:jobId/result` | Xem và tải về (bước 4 Hoàn thành) — `ResultPage.tsx` | như trên |
| `/voices` | Giọng đọc — `VoicesPage.tsx` | AppShell |
| `/credits` | Credit và thanh toán — `CreditsPage.tsx` | AppShell |
| `/admin/login` | Đăng nhập quản trị — `admin/pages/AdminLoginPage.tsx` | công khai (khu quản trị) |
| `/admin` | Tổng quan — `AdminDashboardPage.tsx` | AdminShell |
| `/admin/users` | Người dùng — `AdminUsersPage.tsx` | AdminShell |
| `/admin/billing` | Credit và giao dịch — `AdminBillingPage.tsx` | AdminShell |
| `/admin/eval` | Khảo sát chất lượng — `MosResultsPage.tsx` | AdminShell |
| `/admin/system` | Hệ thống — `SystemPage.tsx` | AdminShell |
| `/eval/:setId` | Khảo sát giọng lồng tiếng — `public/MosPage.tsx` | không khung |
| `/system`, `/eval` | đường cũ, tự chuyển sang `/admin/system`, `/admin/eval` | |

Liên kết luôn dựng bằng `paths` trong `src/shared/routes.ts` (`paths.jobEditor(jobId)`, `jobEntryPath(id, status)`),
không viết chuỗi tay.

**Thêm route khu người dùng**: thêm mẫu vào `routePatterns`/`paths` (`shared/routes.ts`), rồi thêm mục vào
`userAppRoute.children` (cần đăng nhập) hoặc `userPublicRoutes` trong `src/user/routes.tsx`:
`{ path: routePatterns.x, lazy: async () => ({ Component: (await import('./pages/XPage')).XPage }) }`.
**Thêm route khu quản trị**: thêm `<Route path="..." element={<XPage />} />` trong `src/admin/AdminApp.tsx`
(đường tương đối với `/admin`). Kế hoạch không có route con cho hồ sơ người dùng; dùng tham số query trên
`/admin/users` nếu cần mở thẳng một người.

Mỗi trang gọi `usePageTitle('Tên màn hình')` (tab trình duyệt ghi "Tên · Lồng Tiếng Việt").

## Lấy dữ liệu

- Mọi khoá cache lấy từ `qk` (`src/api/queryKeys.ts`). Khoá xếp theo cây: `invalidateQueries({ queryKey:
  qk.jobs.detail(id) })` làm mới job cùng câu thoại, nhân vật, ma trận; thêm `exact: true` nếu chỉ cần job.
- Query dùng chung đã có trong `src/api/queries.ts`: `meQuery`, `balanceQuery`, `dashboardQuery`, `jobsListQuery`,
  `jobQuery`, `segmentsQuery` (lấy hết 1000 câu), `speakersQuery`, `addressMatrixQuery`, `taskQuery`, `ledgerQuery`,
  `fetchHealth`. Cache lưu đúng body của API (hook SSE vá thẳng vào đó), nên trang mới cũng dùng các query này.
  Query riêng của một trang viết cùng kiểu, đặt trong file của trang hoặc thêm vào queries.ts:

```ts
const voicesQuery = (params: VoiceListParams) =>
  queryOptions({
    queryKey: qk.voices.list(params),
    queryFn: ({ signal }) => api.get<Paginated<Voice>>('/voices', { signal, query: { ...params } }),
  });
const voices = useQuery(voicesQuery({ page: 1 }));
```

- Gọi API: `api.get/post/put/patch/delete<T>(path, ...)` với path tương đối `/api/v1` (`'/jobs'`), id chèn bằng
  `apiPath\`/jobs/${jobId}/segments/${segId}\`` (tự mã hoá). Cần status, `Location`, `warnings`, `Idempotency-Key`
  thì dùng `request<T>(path, { method, json, idempotencyKey })`. Lấy dữ liệu ngoài React: `await queryClient.query(...)`
  (`fetchQuery`, `ensureQueryData` đã deprecated ở bản TanStack này).
- Lỗi luôn là `ApiError { status, code, message, details, field, fields, retryAfter }`; rẽ nhánh theo `code`
  (`hasErrorCode(e, 'QUEUE_FULL')`). 409 VERSION_CONFLICT: `conflictCurrent<Segment>(e)` trả bản trên máy chủ để
  người dùng chọn. 401 UNAUTHORIZED tự chuyển sang /login hoặc /admin/login kèm `?next=` (đọc lại bằng
  `safeNextPath`); form đăng nhập gọi với `skipAuthRedirect`.
- Mutation: khoá nút ngay khi bấm (`loading={mutation.isPending}`) vì endpoint không có Idempotency-Key; xong thì
  `setQueryData` bằng response hoặc `invalidateQueries` theo `qk`.
- Tải file lên (video, mẫu giọng): `upload<T>(path, formData, { onProgress, onUploaded, signal })` (XHR, có phần trăm,
  huỷ bằng `AbortController` cho nút "Huỷ tải lên").
- Thời gian thực: `useJobEvents(jobId, { handlers })` mở SSE, vá cache cho job.status, stage.*, segment.updated,
  speaker.updated, address_matrix.updated, task.updated, credit.updated; tự nối lại (Last-Event-ID), lỗi liên tục thì
  hỏi job mỗi 3 giây. Handler chạy sau khi cache đã vá, dùng để điều hướng
  (`'job.status': (e) => e.status === 'awaiting_speakers' && navigate(paths.jobSpeakers(id))`). Mỗi trang chỉ gọi
  một lần cho một job.
- Sức khoẻ hệ thống: `<HealthBanner hasActiveJobs />` (F39, đặt ở Dự án của tôi) tự hỏi /health mỗi 15 giây.

## Giao diện

- Theme Mantine (`src/shared/theme/theme.ts`) đã chỉnh theo prototype: dùng component Mantine như bình thường là ra
  đúng kiểu. Nút: mặc định là nút chính xanh 44px; `variant="default"` nút phụ viền xám; `color="red"` nút xoá;
  `variant="outline" color="red"` "Huỷ lồng tiếng"; `variant="light"` nền nhạt có viền; `variant="subtle"` dạng
  liên kết; `size="sm"` 36px, `size="lg"` 48px (nút chính của form). Ô nhập 44px, nhãn 14px, lỗi 13px đỏ.
  `SegmentedControl` = nhóm nút Lưới/Danh sách; `Tabs` = tab gạch chân của khu quản trị; `Progress` thanh 8px.
- Token (`src/shared/theme/tokens.ts`) là nguồn duy nhất, có sẵn thành biến CSS:
  `--vd-color-primary` #2348C9, `--vd-color-primary-dark` #1A3699, `--vd-color-primary-soft` #E8EDFC,
  `--vd-color-text` #14171C, `--vd-color-muted` #5A6170, `--vd-color-subtle` #7A808C, `--vd-color-border` #DDE1E7,
  `--vd-color-border-strong` #B9C0CA, `--vd-color-divider` #EEF0F3, `--vd-color-bg` #F5F6F8, `--vd-color-surface`,
  `--vd-color-danger`/`-soft`, `--vd-color-success`/`-soft`, `--vd-color-warning`/`-soft`, `--vd-tone-{neutral,info,
  success,warning,danger,violet}-{color,bg,border,dot}`, `--vd-radius-{xs..xl,dialog,pill}`,
  `--vd-shadow-{card,raised,hover,menu,popover,dialog,focus-ring}`, `--vd-gutter`, `--vd-user-max-width`.
  Trong TS dùng `color.primary`, `tone.warning`...
- Kiểu riêng của trang viết bằng CSS Modules (`XPage.module.css`) dùng biến `--vd-*`; không viết mã màu hex trong
  JSX. Cỡ chữ của prototype viết bằng số (`fz={14}`, `font-size: 14px`): theme có xs 12, sm 13, md 15 (thân trang),
  lg 16, xl 18. Số liệu dùng lớp `vd-num` (chữ số cùng độ rộng), mã và thời lượng dùng `vd-mono`, chữ chỉ cho trình
  đọc màn hình dùng `vd-sr-only`.
- Bố cục theo prototype: trang người dùng `<PageContainer>` (rộng tối đa 1320px) với `<PageHeader title actions>`;
  trang của một video đặt `<JobHeader title journey={<JourneyBar jobId current progress={journeyProgress(job)}
  action={<Button>Tiếp tục</Button>} />} />` trước `<PageContainer>`. Khu quản trị: `<AdminPageHeader>`; khung do
  AdminShell lo. Xuống dòng bằng `flex-wrap` như prototype, không cuộn ngang trang.
- Biểu tượng: `src/shared/components/icons.tsx` (nét 1.75, chép từ prototype). Thêm biểu tượng mới vào đây.

### Component dùng chung (`src/shared/components`)

| Component | Dùng cho |
|---|---|
| `Notice` | Banner theo sắc thái (success/info/warning/danger/neutral): tiêu đề + một câu + nút. |
| `EmptyState` | Khung trống nét đứt ("3 bước để có video lồng tiếng Việt", lọc không ra kết quả). |
| `ErrorState` | Báo lỗi bằng lời từ `ApiError` (không lộ mã), nút "Thử lại"; `variant="inline"` là banner. |
| `LoadingState` | "Đang tải…" giữa trang hoặc một dòng. |
| `ConfirmDialog` | Hộp xác nhận ngay dưới nút (5.17 của prototype), `variant="floating"` nổi dưới nút đầu trang. |
| `StatusBadge` | Trạng thái video bằng lời và màu (`variant="dot"` cho thẻ dự án, `audience="admin"`). |
| `ToneBadge` | Nhãn nhỏ: "Ví dụ có sẵn", "Khuyên dùng", "Đang giữ tạm". |
| `Money`, `Credits` | 279.000đ; "6 credit", "+10", "Miễn phí". |
| `CreditLedgerTable` | Bảng lịch sử credit dùng chung cho /credits (`audience="user"`, có Hoá đơn) và hồ sơ người dùng ở khu quản trị (`audience="admin"`). |
| `Pager` | "Trang trước · Trang 1/3 · Trang sau". |
| `HealthBanner` | Banner "Hệ thống đang chậm…" theo /health. |
| `AuthLayout` | Bố cục hai cột của trang đăng nhập. |
| `Logo`, `LogoMark` | Logo Lồng Tiếng Việt. |

Khu người dùng có thêm: `AppShell`/`TopBar`, `PageContainer`/`PageHeader`, `JobHeader`, `JourneyBar` +
`journeyProgress`, `ProcessingDialog` (`kind="address" | "translate" | "dub"`, tiến độ tính bằng `addressProcessing`,
`translateProcessing`, `dubProcessing`, xong thì tự gọi `onContinue` sau 0,4 giây). Khu quản trị có `TechDetails`
(khối "Chi tiết kỹ thuật", chỉ ở khu quản trị).

## Chữ trên giao diện

- Tiếng Việt có dấu, gọi người dùng là "bạn", lấy nguyên văn từ prototype; mỗi màn hình một nút chính.
- Trang người dùng không bao giờ hiện chuỗi kỹ thuật: mã lỗi, `message`/`details` của API, id nội bộ, tên adapter,
  đường dẫn API, `eta_hint`. Dùng `friendlyError(error, overrides)` hoặc `<ErrorState error={...} />`.
- Định dạng bằng `src/shared/format.ts` (giờ Asia/Ho_Chi_Minh): `formatMoney`, `formatCredits`, `formatCreditDelta`,
  `formatNumber`, `formatDuration` (5:12), `formatRemaining`, `formatDate`, `formatDayTime` ("Hôm nay, 14:05"),
  `formatRelativeTime`, `formatFileSize`, `foldText` (tìm không dấu), `initials`.
- Trạng thái job: `jobStatusLabel`, `JOB_STATUS_GROUPS`, `groupCount` (`src/shared/jobStatus.ts`).

## Kiểm thử

- Logic thuần (định dạng, gọi API, vá cache theo SSE, tính tiến độ) viết unit test cạnh file: `x.test.ts`.
- e2e: `mockApi(page, { 'GET /api/v1/auth/me': { body: ME } })` trong `e2e/mockApi.ts`; request `/api` không khai sẽ
  trả 404 và nằm trong `mock.unexpected`. Khẳng định bằng role và chữ tiếng Việt như người dùng thấy.
