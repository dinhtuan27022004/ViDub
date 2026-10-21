# 1008. Lời dịch và giọng Việt khớp độ dài, khớp mốc thời gian của câu gốc

- Trạng thái: chấp nhận (21/10/2026, theo yêu cầu người dùng: dịch sao cho lượng từ khớp câu gốc; giọng Việt dài
  ngang giọng gốc và đặt đúng mốc thời gian)
- Phạm vi: dubcore (translate, tts, mix, `core/timing.py`), server (synthesize, job_metrics), configs/pipeline.yaml;
  sửa đổi ADR 0156 (chỗ đặt câu, không làm chậm), 0993 (min_fill, số lần dịch lại đầy đủ hơn), 0998

## Bối cảnh

- Ngân sách âm tiết (ADR 0993, 0998) chỉ ghi khoảng "min–max" trong prompt. min_fill 0,7 cho phép câu Việt chỉ lấp
  70% thời gian nói, nên câu dịch thường ngắn hơn hẳn câu gốc. Câu quá ngắn chỉ được dịch lại đầy đủ hơn một lần.
- Khâu tts lấy độ dài mục tiêu là cả khe `end - start`. Khâu mix đặt giọng Việt tại `start`. asr lùi `start` trước từ
  đầu tiên tới 0,15 giây và cộng đệm sau từ cuối (`EDGE_PAD`). Vì vậy giọng Việt vào sớm hơn lúc diễn viên mở miệng
  và được nhắm dài hơn đoạn nói thật. Mốc từng từ có sẵn nhưng chỉ khâu dịch dùng.
- Câu Việt ngắn hơn khe không bao giờ được làm chậm: phần còn lại là lặng, nên giọng Việt dứt sớm hơn giọng gốc.

## Quyết định

1. **Cửa sổ nói thật** (`dubcore.core.timing.speech_window`): từ chỗ bắt đầu của từ đầu tiên tới chỗ kết thúc của
   từ cuối, cắt trong khe; các khoảng ngừng giữa câu nằm trong cửa sổ.
   - Không có mốc từ dùng được, hoặc cửa sổ dưới 0,2 giây, thì dùng cả khe như trước. Ví dụ: job import không có
     words, hoặc người dùng kéo thời gian ra khỏi các từ.
2. **Độ dài mục tiêu của giọng Việt là độ dài cửa sổ nói.** Khâu tts dùng `slot_seconds`. Tác vụ lẻ synthesize: server
   tính bằng cùng hàm.
   - `target_duration` có trong hash nên câu tạo giọng trước thay đổi này được sinh lại ở lần chạy sau.
3. **Đặt câu tại chỗ diễn viên bắt đầu nói.** `MixClip.start` là onset của cửa sổ; phần lặng đầu file tts vẫn được bỏ
   như ADR 0156.
4. **Câu Việt ngắn hơn đoạn nói thì đọc chậm lại cho vừa.**
   - Chậm nhất tới `stages.mix.params.min_atempo` (0,9; chặn trong [0,5; 1]).
   - Hệ số làm chậm làm tròn lên 4 chữ số để câu không dài quá khe.
   - Câu dài hơn vẫn tăng tốc trong ngân sách 1,3 như cũ; `min_atempo` 1 giữ cách cũ.
5. **Dịch nhắm một con số**:
   - Mỗi câu có số âm tiết mục tiêu (`compute_syllable_plan`): số âm tiết giọng Việt đọc vừa hết thời gian nói thật ở
     nhịp tự nhiên, kẹp trong [min, max].
   - Prompt ghi "Nhắm N âm tiết (được min–max, tối đa max)" và quy tắc yêu cầu viết đúng hoặc sát con số đó.
   - Lời nhắc dịch lại đầy đủ hơn nêu số mục tiêu.
6. **Chặt hơn với câu ngắn**:
   - `options.translation.min_fill` mặc định 0,85 (trước 0,7). Job đã tạo giữ giá trị lưu trong options.
   - Câu dưới tối thiểu được dịch lại đầy đủ hơn tối đa 2 lần (trước 1).
7. **Đo được độ khớp**:
   - Khâu mix ghi vào `tts` từng câu: `placed_start`, `placed_duration` (sau atempo) và `end_error_sec`
     (= placed_duration − target_duration; âm là dứt sớm).
   - `job_metrics.duration` thêm `atempo_slowed`, `end_error_mean`, `end_error_abs_mean`, `end_within_200ms`.
   - `mean_abs_error` và `within_10_percent` tính trên độ dài sau atempo khi có.

## Hệ quả

- Giọng Việt vào cùng lúc diễn viên mở miệng (trước đây sớm khoảng 0,15 giây) và dứt gần chỗ giọng gốc dứt. Câu ngắn
  không còn khoảng lặng dài ở cuối.
- Câu dịch dài sát câu gốc hơn, đổi lại số lần gọi LLM tăng chút ở các câu quá ngắn (tối đa thêm một lượt).
- Đọc chậm tới 0,9 nghe vẫn tự nhiên. Muốn tắt thì đặt `min_atempo: 1`.
- Câu dài hơn đoạn nói hơi nhiều hơn trước một chút, vì khe mục tiêu ngắn lại khoảng 0,15–0,3 giây. Phần vượt vẫn
  đi qua ngân sách tăng tốc 1,3 và nhãn "Hơi dài" như cũ.
