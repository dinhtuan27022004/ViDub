# 1016. Nói theo cụm: giọng Việt ngừng đúng chỗ diễn viên ngừng

- Trạng thái: chấp nhận (25/11/2026, theo kế hoạch sửa chất lượng ngày 24/11/2026)
- Phạm vi: dubcore (`core/timing.py`, `translate/phrasing.py`, `translate/llm.py`, `translate/stage.py`,
  `tts/pieces.py`, `tts/stage.py`, `mix/plan.py`, `mix/render.py`, `adapters/mix/ffmpeg_mix.py`),
  schemas/job.schema.json, server (cột segments.vi_phrases); sửa ADR 0996 (vừa khe), 1008 (đặt câu, khe)

## Bối cảnh

Người xem thấy "lời nói nhanh hơn hình". Đo trên job_jqnqddf3: 54,6 s diễn viên đang nói mà giọng Việt im, 28,5 s
giọng Việt phát lúc diễn viên im (22 % thời gian giọng Việt), 9/45 câu dứt sớm hơn 1 s. Nguyên nhân không phải tốc
độ đọc (0,225 s/âm tiết, sát mức dự tính 0,24) hay đổi tần số mẫu. Câu gốc có nhiều chỗ ngừng bên trong (trung vị
chỉ 67 % thời lượng câu là lời; câu 15 dài 19,1 s có 8 chỗ ngừng 0,8–1,5 s), còn TTS đọc cả câu một mạch, khâu mix
đặt cả câu tại chỗ diễn viên mở miệng và chỉ làm chậm tới 0,9.

## Quyết định

1. **Cụm lời** (`dubcore.core.timing.phrases`): chia câu tại khoảng ngừng từ 0,35 s giữa hai từ; cụm ngắn hơn
   0,3 s gộp vào cụm kề có khoảng ngừng nhỏ hơn; tối đa 12 cụm. Tính lại từ mốc từng từ mỗi khi cần, không lưu.
2. **Câu Việt theo cụm** (`segments[].vi_phrases`): cuối khâu translate (và sau retranslate, shorten), câu có từ
   hai cụm được LLM chèn dấu ｜ vào câu Việt cho khớp từng cụm gốc. Chỉ nhận khi bỏ dấu ra đúng bằng câu Việt và đủ
   số phần. LLM sai hoặc adapter không có LLM thì chia theo tỉ lệ thời lượng các cụm, ưu tiên cắt sau dấu câu
   (`split_by_weights`). Bản dịch vẫn dịch cả câu như trước, không đổi prompt dịch. Lệch so với kế hoạch: không
   đưa ngân sách âm tiết theo từng cụm vào prompt dịch, vì phần mảnh dài, ngắn đã có atempo theo mảnh lo.
3. **Khâu tts** đọc cả câu MỘT lần (ngữ điệu liền), ranh giới đoạn thành dấu phẩy. Khe là tổng thời gian nói của
   các cụm cộng 0,2 s mỗi ranh giới. Sau đó file được cắt (`tts/pieces.py`): điểm cắt là tâm khoảng lặng gần vị trí
   dự tính theo tỉ lệ âm tiết (`split_mode: silence`). Không có khoảng lặng thì lấy chỗ năng lượng nhỏ nhất trong
   ±0,25 s (`energy`). Ghi `tts.pieces` [{start, end, file_start, file_end, text}]. Lệch so với kế hoạch: không sinh
   riêng từng cụm khi cắt không sạch. Tiếng Việt đơn âm tiết nên chỗ năng lượng nhỏ nhất gần như luôn là ranh giới
   âm tiết, và một lần đọc giữ ngữ điệu tốt hơn.
4. **Khâu mix** đặt mỗi mảnh tại chỗ cụm gốc bắt đầu. Mảnh ngắn hơn cụm đọc chậm tới 0,85. Mảnh dài hơn được lấn
   tối đa 0,3 s vào chỗ ngừng sau (dừng trước cụm hay câu kế tiếp 50 ms) rồi mới tăng tốc, tới 1,25, trong ngân sách
   chung 1,3. Mảnh sau không bắt đầu trước khi mảnh trước dứt. Fade 10 ms ở mép cắt. Khâu mix ghi placed_start,
   placed_end, atempo vào từng mảnh. end_error của câu tính từ mảnh cuối so với chỗ câu gốc dứt.
5. Câu một cụm, câu không có mốc từ, câu cắt lỗi: như trước (ADR 1008). Mix lấy khe là max(target_duration,
   cửa sổ nói) cho câu không có mảnh.

## Hệ quả

- tts.hash đổi với câu nhiều cụm (lời đưa TTS có dấu phẩy, khe mới) nên các câu đó được sinh lại ở lần chạy sau.
- Người dùng sửa lời Việt thì server xoá vi_phrases; khâu tts tự chia lại theo tỉ lệ.
- Cụm tính từ mốc từ nên câu được chia lại ở khâu diarize (ADR 1017) vẫn dùng được.
- Cụm ngắn dưới 0,3 s mà cách mọi cụm kề từ 1 s ("那," rồi ngừng 1,9 s) được giữ riêng (`PHRASE_KEEP_GAP_S`).
- Số đo trên bản sao job_jqnqddf3, chạy lại diarize → translate → tts → mix (`bench sync`):
  - giọng Việt phát lúc diễn viên im: 22 % → 9 %;
  - trùng tiếng trong câu thoại: 72 % → 80 % (mục tiêu 85 %);
  - câu dứt sớm quá 1 s: 9 → 0;
  - câu dứt lệch trong ±0,3 s: 51 % → 67 % (câu từ 0,5 s: 77 %, mục tiêu 80 %).
  Phần còn lệch là câu một chữ ("Mở!", "Dạ.": TTS cần khoảng 0,7 s cho khe 0,14–0,36 s) và vài câu dịch ngắn hơn
  câu gốc nhiều.
- Thử mẫu giọng giữ nguyên khoảng ngừng (ref_conditioning max_gap_s 2,0, 35 câu từ 6 âm tiết):
  | | rút ngừng (mặc định) | giữ ngừng |
  |---|---|---|
  | tốc độ đọc | 0,217 s/âm tiết | 0,244 s/âm tiết |
  | CER nghe lại | 0,102 | 0,076 |
  | độ giống giọng (WavLM) | 0,908 | 0,912 |
  | trùng tiếng trong câu thoại | 80 % | 76 % |
  | dứt lệch trong ±0,3 s | 38/57 | 27/57 |

  Không tốt hơn ở mọi mặt nên giữ mặc định. Cần thử lại khi nhịp dịch được chỉnh theo tốc độ đọc chậm hơn.
- Giãn S2M cho câu đọc nhanh (25/11/2026, `max_expand` của adapter IndexTTS, cấu hình indextts25_vi 1,15). Ở chế độ
  vừa khe, đoạn sinh ra ngắn hơn 80 % khe được nhân ylens của length_regulator tới 80 % khe, tối đa 1,15 lần. Đây
  là cùng cơ chế dùng khi nén câu dài; mức giãn ghi ở `meta.s2m_expand`. Trên bản sao job_jqnqddf3: 6/57 câu được
  giãn (1,02–1,15), câu từ 0,5 s dứt lệch trong ±0,3 s tăng từ 36/47 lên 38/47 (81 %, đạt mục tiêu 80 %). CER nghe
  lại tăng từ 0,139 lên 0,149, trong giới hạn 1 điểm. Câu một chữ vẫn tràn vì TTS cần khoảng 0,35–0,7 s.
- Thử giãn S2M cho câu đọc nhanh hơn khe (`max_expand` của adapter IndexTTS: đoạn sinh ngắn hơn 80 % khe được nhân
  ylens tới 80 % khe, tối đa 1,15 lần). Trên 57 câu: chỗ dứt lệch trong ±0,3 s từ 38 lên 40, nhưng CER nghe lại của
  các câu được giãn tăng mạnh (0,10 → 0,28; 0,24 → 0,47; 0,05 → 0,32). Giữ tham số, mặc định 1 (tắt).
