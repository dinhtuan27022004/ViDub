# ViDub — hệ thống lồng tiếng Việt cho phim Anh và Trung

Đọc `docs/dev/conventions.md` trước khi làm bất cứ việc gì: bố cục repo, tên module, venv, profile, cổng,
quy tắc GPU và ổ đĩa của máy dev. Kế hoạch gốc: `docs/Kế hoạch Lồng tiếng Việt.html`, bản markdown tách mục ở
`docs/spec/`, prototype giao diện ở `docs/prototype/project/`.

- Luôn `source scripts/dev-env.sh` trước khi chạy lệnh (nạp `.env`: dữ liệu, venv, cache nằm ở ổ `/data2t/ViDub`, không ghi gì lớn lên `/`).
- Test: `cd dubcore && pytest`, `cd server && pytest`, `cd web && npm run typecheck && npm run lint && npm run build`.
- Không commit/push nếu người dùng không yêu cầu. Thư mục ngoài repo chỉ đọc.
