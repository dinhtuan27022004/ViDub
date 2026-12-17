## Thay đổi

<!-- Một hai câu: làm gì, vì sao. Ghi mã chức năng (F01...) và giai đoạn (GĐ1, GĐ2, GĐ3) nếu có. -->

- Chức năng:
- Khu vực: dubcore / server / web / hạ tầng / training / tài liệu

## Checklist nghiệm thu

Kịch bản nghiệm thu của từng chức năng ở `docs/acceptance/` (lấy nguyên văn mục **Nghiệm thu** của kế hoạch).

- [ ] Đã chạy kịch bản nghiệm thu của các chức năng bị ảnh hưởng (ghi mã F và kết quả bên dưới)
- [ ] CI xanh: ruff, eslint, tsc, pytest (profile dev, 7 khâu mock trên clip 30 giây), contract test, build
- [ ] Đổi API: đã cập nhật `docs/spec` hoặc ghi ADR; đã `make gen-api` và commit `web/src/api/schema.d.ts`
- [ ] Đổi `job.json`: `schemas/job.schema.json` và `schemas/fixtures/` khớp nhau
- [ ] Adapter mới: qua contract test (`dubcore/tests/contract`) trước khi vào registry; có mục trong
      `models.lock.yaml` và `envs/<env>/requirements.txt` ghim phiên bản
- [ ] Đổi CSDL: có migration alembic, `alembic upgrade head` chạy được trên bản sao lưu cũ
- [ ] Đổi credit: test credit và `python -m app.billing.reconcile --check` sạch
- [ ] Route mới có dependency quyền (`tests/test_routes_have_auth.py`)
- [ ] Giao diện: chữ lấy nguyên văn từ prototype, không có chuỗi kỹ thuật (mã lỗi, id, tên adapter) ở khu người
      dùng, thử ở bề rộng điện thoại
- [ ] Quyết định lệch kế hoạch đã ghi vào `docs/adr/`
- [ ] Đổi API hoặc cấu trúc lớn: đã `make diagrams` và commit `docs/diagrams/`

## Kết quả nghiệm thu

| Mã | Kịch bản | Kết quả |
|---|---|---|
| F | | đạt / chưa đạt (ghi lý do) |

## Ghi chú cho người duyệt

<!-- Rủi ro, phần chưa làm, cách thử nhanh (lệnh make, tài khoản demo, video mẫu). -->
