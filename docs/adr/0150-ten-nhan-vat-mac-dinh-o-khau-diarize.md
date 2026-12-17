# 0150. Tên nhân vật khâu diarize ghi vào job.json

- Trạng thái: chấp nhận
- Phạm vi: dubcore.audio.diarize (khối speakers), dubcore.mix.subtitles

## Bối cảnh

Kế hoạch tự mâu thuẫn về tên ban đầu của nhân vật. Mục Giao diện nội bộ (extract_ref_samples, khâu diarize)
và Thiết kế hệ thống (bước 11) ghi "name ban đầu bằng label"; mục Quy ước chung của Hợp đồng API ghi khâu
diarize đặt name mặc định "Nhân vật n+1" (SPK_2 là Nhân vật 3), và prototype hiện "Nhân vật 1", "Nhân vật 2".

## Quyết định

- Khâu diarize ghi `speakers.SPK_n.name = "SPK_n"` theo hợp đồng của chính module (mục Giao diện nội bộ), cùng
  fixture `job_7k2m9qxa_after_diarize` của contract test.
- Tên hiển thị mặc định "Nhân vật n+1" là việc của API: khi nhập job.json vào CSDL (hoặc khi trả GET speakers)
  thì name trống hoặc bằng nhãn được hiển thị thành "Nhân vật n+1". `render_subtitles` cũng dùng quy tắc này
  khi `speaker_names` thiếu tên một nhân vật (`default_speaker_name`).

## Hệ quả

- Server (runner/jobfile_sync) cần đổi name == label thành "Nhân vật n+1" lúc nhập; nếu không, trang Thông tin
  nhân vật sẽ hiện "SPK_0". Đã ghi ở phần issues của workstream.
