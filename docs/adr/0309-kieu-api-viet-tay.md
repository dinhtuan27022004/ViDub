# 0309. Kiểu API viết tay trong lúc chờ OpenAPI đầy đủ

- Trạng thái: chấp nhận
- Phạm vi: web/src/api/{types.ts, events.ts, schema.d.ts}, web/scripts/gen-api.mjs

## Bối cảnh

Frontend sinh kiểu từ OpenAPI bằng openapi-typescript (`npm run gen:api` gọi `python -m app.openapi` của server).
Khi dựng phần nền, OpenAPI của server mới có endpoint health, trong khi hook SSE và cache cần kiểu Job, Segment,
Speaker, AddressMatrix, Task, sổ credit.

## Quyết định

- `src/api/types.ts` và `src/api/events.ts` viết tay đúng tên trường của Hợp đồng API; đây là nguồn kiểu cho code.
- `src/api/schema.d.ts` là bản giữ chỗ; `npm run gen:api` dump OpenAPI ra `src/api/openapi.json` (ghi .part rồi
  đổi tên) và sinh lại schema.d.ts; chưa dump được thì dùng openapi.json có sẵn, không có thì giữ bản giữ chỗ
  (`--strict` để coi là lỗi).
- Khi OpenAPI đủ, từng kiểu trong types.ts đổi thành alias `components['schemas'][...]` mà không phải sửa nơi dùng.

## Hệ quả

Contract test (OpenAPI khớp kiểu TypeScript) sẽ so types.ts với schema.d.ts sau khi server có đủ endpoint.
