# Nghiệm thu: Xem và tải kết quả

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F26. Xem video kết quả

Trang Xem và tải về (bước 4) có trình phát video lồng tiếng với phụ đề song ngữ, nút phát, tua và tắt tiếng; chỉ hiện bản mới nhất. Khi có câu sửa sau lúc tạo video, banner nhắc tạo lại video (F13).

**Endpoint:** GET /api/v1/jobs/{job_id}/outputs, GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=video\|vtt)

**Kịch bản:** Mở /jobs/job_7k2m9qxa/result: video lồng tiếng phát được; tua tới 83.42 thì khung hiện '你怎么现在才来？' và 'Sao giờ anh mới tới?' tới 86.10; bấm Lùi 5 giây thì về 78.42. Trang không có chip bản hay thẻ chất lượng. Sửa seg_00012 ở Duyệt phụ đề rồi quay lại: banner Video chưa có câu bạn vừa sửa hiện ra.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F27. Tải video MP4

Khối 'Tải về' có một mục 'Video lồng tiếng Việt' ghi tên file, dung lượng và nút 'Tải video MP4'. Web không có nút tải phụ đề, stem hay ZIP.

**Endpoint:** GET /api/v1/jobs/{job_id}/outputs, GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=video\|vtt)

**Kịch bản:** Ở job_7k2m9qxa completed, bấm Tải video MP4: nhận file phim_mau_01_vi.mp4 phát được. GET /api/v1/jobs/job_7k2m9qxa/outputs/vtt có dòng '00:01:23.420 --> 00:01:26.100' và 'Sao giờ anh mới tới?'. GET outputs/zip: 404 INVALID_OUTPUT_KIND.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F28. Tải stem audio qua API

Tải qua API stem giọng nói, nhạc nền và audio lồng tiếng hoàn chỉnh dạng WAV để kiểm tra chất lượng tách và trộn cho chương đánh giá. Trang Xem và tải về không có nút tải stem.

**Endpoint:** GET /api/v1/jobs/{job_id}/outputs, GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=vocals\|background\|dubbed_audio)

**Kịch bản:** Với job_4n8w2c5r đã xong, GET /api/v1/jobs/job_4n8w2c5r/outputs liệt kê vocals, background, dubbed_audio; tải từng kind: 200 audio/wav, tên file dạng phim_mau_01_vocals.wav, nghe được và dài bằng video. Trang Xem và tải về không có nút tải stem. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Âm nền tải về có đuôi _bgm.wav; cả ba file dài 312,48 giây, bằng video.
