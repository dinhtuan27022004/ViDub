# Kịch bản nghiệm thu

Mỗi chức năng của trang web có một kịch bản nghiệm thu ngắn (Yêu cầu phi chức năng: Kiểm thử). Kịch bản lấy
nguyên văn cột **Nghiệm thu** của bảng chức năng trong kế hoạch; 13 chức năng kế hoạch không ghi kịch bản được viết
từ mô tả và Hợp đồng API, có ghi chú ở cuối kịch bản (ADR 0963). Chạy lại toàn bộ trước bốn mốc ở dưới; PR đổi
một chức năng thì chạy kịch bản của chức năng đó và ghi kết quả vào mẫu PR (`.github/pull_request_template.md`).

| Nhóm | Chức năng |
|---|---|
| [Tải lên và tạo job](01-tai-len-va-tao-job.md) | F01, F02, F03, F46, F44 |
| [Theo dõi tiến độ](02-theo-doi-tien-do.md) | F05, F06 |
| [Biên tập phụ đề](03-bien-tap-phu-de.md) | F08, F70, F09, F12, F13, F15, F76 |
| [Nhân vật, xưng hô và giọng nói](04-nhan-vat-xung-ho-giong-noi.md) | F18, F19, F20, F75, F21, F22, F23, F24, F25, F73, F74 |
| [Xem và tải kết quả](05-xem-va-tai-ket-qua.md) | F26, F27, F28 |
| [Quản lý job](06-quan-ly-job.md) | F30, F72, F77, F31, F32, F45, F33 |
| [Đánh giá](07-danh-gia.md) | F35, F36, F37, F38 |
| [Hệ thống và đăng nhập](08-he-thong-va-dang-nhap.md) | F39, F40, F41, F42, F71 |
| [Tài khoản và credit](09-tai-khoan-va-credit.md) | F48, F49, F50, F51, F52, F53, F54, F55, F57, F58, F59 |
| [Khu quản trị](10-khu-quan-tri.md) | F60, F61, F62, F63, F64, F65, F66, F67, F68 |

F41, F48, F49, F50–F54, F60–F64 không bao giờ bị cắt khỏi phạm vi (Hợp đồng API: Ưu tiên và lịch làm).

## Chuẩn bị

Kịch bản dùng đúng dữ liệu ví dụ của kế hoạch (Minh Anh có 12 credit, job_7k2m9qxa, job_4n8w2c5r, phim_mau_01...).
`scripts/seed_samples.py` dựng sẵn các dữ liệu đó trên CSDL trống:

```bash
# Máy dev, chạy trực tiếp (profile dev: adapter mock, extract và mix là ffmpeg thật)
source scripts/dev-env.sh
make seed SEED_ARGS="--reset-db --yes"       # in mật khẩu và secret TOTP của quantri@example.com ở cuối
make dev-host                                 # api, worker, Vite: http://localhost:15173

# Stack Docker (máy demo GPU: STACK=gpu, chạy model thật với --profile gpu12)
make up STACK=gpu && make seed-docker STACK=gpu SEED_ARGS="--profile gpu12"
```

Tài khoản: `minhanh@example.com` / `matkhau-cua-minh-anh`; `quantri@example.com` (mật khẩu và mã TOTP in ra lúc
seed, thêm vào ứng dụng xác thực bằng secret hoặc mã QR). Lệnh gọi API thẳng dùng `X-API-Key: $API_KEY` (khoá
trong `.env`) hoặc cookie phiên của trình duyệt. Mã lỗi trong kịch bản xem ở tab Network hoặc bằng `curl -i`; giao
diện người dùng không bao giờ hiện mã lỗi.

Chạy xong một kịch bản thì đánh dấu `- [x] Đạt (ngày, người chạy, commit, máy)`; chưa đạt thì để trống và ghi lý
do cùng issue liên quan ngay dưới kịch bản.

## Lần chạy 16/12/2026

Cả 64 kịch bản được chạy tự động (gọi API bằng script và điều khiển trình duyệt thật) trên một CSDL và thư mục dữ
liệu riêng, dựng bằng `scripts/seed_samples.py`. Kết quả từng kịch bản nằm ngay dưới kịch bản đó.

| Nhóm | Số kịch bản | Đạt | Không đạt | Chưa làm |
|---|---|---|---|---|
| Tải lên và tạo job | 5 | 5 | 0 | 0 |
| Theo dõi tiến độ | 2 | 2 | 0 | 0 |
| Biên tập phụ đề | 7 | 7 | 0 | 0 |
| Nhân vật, xưng hô và giọng nói | 11 | 10 | 1 | 0 |
| Xem và tải kết quả | 3 | 3 | 0 | 0 |
| Quản lý job | 7 | 7 | 0 | 0 |
| Đánh giá | 4 | 4 | 0 | 0 |
| Hệ thống và đăng nhập | 5 | 5 | 0 | 0 |
| Tài khoản và credit | 11 | 10 | 0 | 1 |
| Khu quản trị | 9 | 9 | 0 | 0 |
| Tổng | 64 | 62 | 1 | 1 |

- Trong 62 kịch bản đạt, 27 kịch bản có điểm khác lời kịch bản (hành vi đã đổi theo ADR, hoặc số liệu mẫu khác); mỗi
  điểm khác được ghi ở dòng "Khác lời kịch bản".
- Không đạt: F74. Chưa làm: F57. F21, F30 và F76 không đạt ở lần chạy đầu, đã sửa và chạy lại đạt trong cùng ngày.
- Profile dev dùng mô hình giả cho mọi khâu AI, chỉ tách âm thanh và ghép video là ffmpeg thật. Lần chạy này kiểm
  luồng thao tác, quyền truy cập và credit; không nói lên chất lượng dịch hay chất lượng giọng.
- Chưa có thành viên nhóm nào chạy lại bằng tay, và chưa chạy trên máy demo GPU với mô hình thật (mốc 4).

## Bốn mốc chạy lại

### 1. CLI đầu-cuối (trong GĐ1)

Hệ thống chạy được một đoạn phim không cần web.

- [ ] `make test` xanh (dubcore, server, web; profile dev, CPU).
- [ ] `make dub VIDEO=data/samples/sample_en_01/source.mp4 PROFILE=dev`: 7 khâu chạy xong, ra
      `data/jobs/<job_id>/output/r1/dubbed.mp4` và `vi_audio.wav`; 7 khâu profile dev trên clip 30 giây xong dưới
      3 phút.
- [ ] `make dub VIDEO=... PROFILE=cpu_debug`: model thật nhỏ trên CPU, video nghe được tiếng Việt.
- [ ] Máy GPU: `make dub VIDEO=... PROFILE=gpu12` với từng adapter TTS (`TTS=indextts2_vi`, `f5tts_vi`, `vixtts`),
      clip tiếng Anh và clip tiếng Trung nhiều nhân vật (`LANG_SRC=zh`).
- [ ] `python -m dubcore.run selfcheck --profile gpu12 --strict` (máy GPU; máy dev: `--profile dev`) báo đủ venv và model.

### 2. Web MVP (cuối GĐ1)

Tải một video lên web, qua Thông tin nhân vật và Ma trận xưng hô, ra video tiếng Việt.

- [ ] Kịch bản của F01, F02, F03, F05, F06, F08, F09, F12, F13, F18, F19, F20, F26, F27, F30, F39, F41, F46 (nhóm
      web MVP: auth, tạo job, theo dõi, nhân vật mức clone, ma trận xưng hô, duyệt phụ đề, xem và tải).
- [ ] Thanh cảnh báo khi `GET /api/v1/health` khác ok (dừng worker-gpu để thử).
- [ ] Bảng baseline mọi adapter TTS: `make bench SUITE=tts_v1 PRESETS=indextts2_vi,f5tts_vi,vixtts`.

### 3. Cổng kiểm tra sau bản fine-tune thử (trong GĐ2)

```bash
python -m dubcore.bench run --suite smoke --presets indextts25_vi
python -m dubcore.bench run --suite gate --presets indextts25_vi --strategies none
```

- [ ] WER tiếng Việt (PhoWhisper-large, đã chuẩn hoá) của `indextts25_vi` trên gate_v1 không quá khoảng 15%
      (Bộ metric: cổng kiểm tra). Trượt cổng: giữ `indextts2_vi`, chuyển sang fine-tune IndexTTS2 (nhánh B), hợp
      đồng API không đổi.
- [ ] Kịch bản của các chức năng đã xong trong GĐ2 (sổ credit, thanh toán thử, khu quản trị: F48–F68).
- [ ] `python -m app.billing.reconcile --check` sạch trên CSDL đã seed.

### 4. Đóng băng (cuối GĐ3)

- [ ] Toàn bộ kịch bản trong thư mục này (65 chức năng), trên máy demo GPU dựng bằng `scripts/restore.sh` hoặc
      `scripts/seed_samples.py`.
- [ ] 3 đến 5 job mẫu completed (is_sample): tiếng Trung nhiều nhân vật có ma trận xưng hô đã duyệt, tiếng Anh,
      một job có nhiều lượt r{n} bằng các adapter TTS khác nhau.
- [ ] `GET /api/v1/system/capabilities` thấy mọi adapter TTS `available: true`; clip 10 giây chạy qua mọi khâu.
- [ ] Sao lưu và khôi phục thử (`make backup`, `scripts/restore.sh <ngày> --db dub_restore_test --data-dir ...`)
      xong dưới 1 giờ; `/api/v1/health` trả 200.
