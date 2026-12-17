# 1030. Bỏ vai chọn người nói của LLM; người nói theo nhãn âm học

- Trạng thái: chấp nhận (09/12/2026, theo yêu cầu của người dùng: "không cải tiến nhiều thì bỏ đi")
- Phạm vi: dubcore (`audio/attribution.py`), configs (`stages.diarize.attribute.llm_speaker`); sửa ADR 1017 mục 4
- Sửa bởi: ADR 1039 (LLM chọn người nói được xét lại ở vùng hai người nói cùng lúc)
- Nối tiếp: ADR 1017 (gán người nói có LLM đọc kịch bản), ADR 1028 (giới tính theo model giọng)

## Bối cảnh

ADR 1017 cho LLM đọc kịch bản quyết người nói ở chỗ âm học yếu (đơn vị ngắn, biên embedding nhỏ). Phần "Hệ quả"
của chính ADR đó ghi: phần lớn cải thiện đến từ việc chia theo đơn vị lời mà không gộp lượt ngắn, vì nhãn từng từ
của MOSS vốn đúng ở các chỗ đó. Sau khi lấy nhãn diarizer làm nhãn âm học và chặn LLM dưới 0,6 độ tin, trên
job_jqnqddf3 LLM chỉ đổi 1/124 đơn vị và không có mâu thuẫn nào. Các ngưỡng mới chỉnh trên một job, chưa có nhãn tay
để chứng minh đơn vị đó đổi đúng.

Vai chọn người nói đem lại ít, nhưng thêm rủi ro (LLM không nghe được giọng), thêm nhãn NEW và gộp nhãn khó soát,
và làm luận văn phải trình bày một luật hợp nhất mà số liệu không đỡ được.

## Quyết định

1. `AttributionPolicy.llm_speaker` (cấu hình `stages.diarize.attribute.llm_speaker`), mặc định `false`.
2. Khi tắt, `fuse` bỏ qua người nói, độ tin, lý do và cặp gộp của LLM:
   - người nói mỗi đơn vị luôn là nhãn diarizer (`speaker_source` = acoustic);
   - không tạo nhãn NEW, không gộp nhãn, không gắn `speaker_conflict`.
3. Vẫn giữ lượt gọi LLM ở khâu diarize cho các việc khác, vì chúng có lợi đã thấy trên job_jqnqddf3:
   - đánh dấu đơn vị không lời (cười, hét, khóc) để giữ tiếng gốc, một trong ba lớp của ADR 1017 mục 6;
   - dấu kết câu để chia lại câu, lời có dấu câu cho tiếng Trung;
   - lỗi chép đồng âm (`attribution.corrections`) và mô tả nhân vật (`cast`).
4. Prompt không đổi, để không làm lệch phần không lời và dấu câu đã soát. LLM vẫn trả người nói; giá trị đó chỉ ghi
   vào `diarize/evidence.json` để đối chiếu, không dùng.
5. Đặt `llm_speaker: true` thì quay lại luật hợp nhất của ADR 1017 mục 4, không cần sửa code.

## Hệ quả

- Người nói chỉ còn một nguồn (âm học), dễ giải thích và dễ soát. Người dùng sửa người nói ở Duyệt phụ đề như cũ.
- Cờ "Người nói chưa chắc" không còn được bật trên job mới. Cột, bộ lọc và giao diện vẫn giữ cho job cũ và cho khi
  bật lại `llm_speaker`.
- Chi phí gọi LLM không đổi (vẫn một lượt theo cửa sổ 80 đơn vị).
- Muốn bật lại cần số liệu: nhãn tay theo từ (`bench sync --write-label-template`) trên ít nhất hai clip khác thể
  loại, so có và không có `llm_speaker`.
