## Thiết kế hệ thống

### Ngoài phạm vi phiên bản 1

- Worker GPU trực tuyến qua Tailscale (cùng STORAGE_MODE=http và WORKER_TOKEN): chỉ làm nếu dư thời gian, ghi lại trong ADR.
- X-Accel-Redirect; file trả qua FileResponse có Range.
- Idempotency-Key cho endpoint không liên quan tiền và bảng idempotency_keys chung; các endpoint đó dựa vào việc web khoá nút ngay sau khi bấm.
- Watchdog, hết hạn đơn và đối soát credit chạy theo Celery beat; thay bằng reconcile khi worker khởi động, xử lý theo sự kiện và script. Không dùng Celery beat.
- Nhân bản job và POST /jobs/{job_id}/clone; so sánh cấu hình và adapter TTS bằng rerun và output/r{n}.
- GpuSlot giữ model trong tiến trình worker và check_cancel kiểu hợp tác.
- Hạ cấu hình nhiều bậc khi OOM; chỉ hạ 1 bậc rồi chạy lại một lần.
- Tuỳ chọn options.separate; mix luôn cần stems/bgm.wav.
- Chọn adapter cho extract, separate, asr, diarize và mix trên web; các khâu này chọn adapter bằng cấu hình máy chủ.
- Các endpoint /system/queue, /outputs/{output_id}/download, /voices/{id}/preview, /retry, /resume.
- Tham số ?api_key, basic auth ở Nginx, AUTH_ENABLED.
- Đầu vào audio thuần (wav, mp3), video dài hơn 30 phút hoặc lớn hơn 2048 MB, ngôn ngữ nguồn ngoài Anh và Trung.
- Chạy nhiều job song song trên GPU, nhiều GPU, Kubernetes, MinIO hoặc S3.
- Tạo bộ MOS trên web; bộ MOS chỉ tạo bằng script. Lượt trả lời xoá theo mã người nghe đưa.
- Snapshot job.json sau từng khâu, Flower, ELK, Grafana.
- Mở dịch vụ ra Internet, HTTPS công khai, công bố video kết quả. Thư đặt lại mật khẩu đã gửi được qua SMTP thật khi cấu hình SMTP_HOST (ADR 1031); chưa cấu hình thì ghi vào hộp thư thử cục bộ.
- Lip-sync, chỉnh khẩu hình, lồng tiếng thời gian thực.
- Thu tiền thật, cổng thanh toán production, lưu hay xử lý số thẻ; sandbox chỉ là could (F59).
- Hoá đơn giá trị gia tăng, hoá đơn điện tử, kế toán; hoá đơn chỉ là hoá đơn minh hoạ của thanh toán thử.
- Hoàn tiền thật về thẻ hoặc ví, chargeback; 'Đã hoàn tiền' chỉ là trạng thái ghi sổ.
- Nhiều loại tiền, thuế, mã giảm giá, thuê bao, chuyển credit giữa tài khoản.
- Đăng nhập Google hoặc Facebook, SSO, đổi email trên web, tự xoá tài khoản trên web.
- Trang Tài khoản: đổi tên và đổi mật khẩu trên web; đổi mật khẩu bằng script set_password hoặc quên mật khẩu qua email.
- Chọn nhiều bản giọng (chip Bản theo run_no) trên web; các lượt r{n} chỉ so sánh từ CLI và benchmark.
- Tải phụ đề (SRT, VTT) và ZIP trên web; web chỉ tải video MP4.
- Thẻ chất lượng trên web; GET /jobs/{job_id}/metrics và run_no nội bộ chỉ phục vụ chương đánh giá.
- Tab Xem trước, Thông tin video và Làm lại một bước trên web; rerun vẫn có ở API cho Lồng lại.
- Công tắc xưng hô Tự động hay Tự chỉnh; ma trận luôn được duyệt.
- Tự xưng đổi theo người nghe; mỗi nhân vật chỉ một từ tự xưng.
- Bảng sessions và thu hồi từng phiên; chỉ thu hồi tất cả bằng session_version.
- Vai trò chi tiết hơn user và admin, nhóm dùng chung credit; quản trị viên sửa video hay đăng nhập thay người dùng.

WEB-END
