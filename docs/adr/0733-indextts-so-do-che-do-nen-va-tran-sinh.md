# 0733. IndexTTS: số đo thật, chế độ nén ở mức 2, trần sinh của NONE/SPEED và tốc độ nói của preset

- Trạng thái: chấp nhận (12/10/2026); mục 2 không còn áp cho khâu tts: DurationController dùng chế độ
  "vừa khe" của docs/adr/0996 (gửi khe + ước lượng, không ép dừng sớm, trần 2,2 × ước lượng + 1 s, nén S2M
  tính vào ngân sách). Chế độ "đúng T" ở đây vẫn dùng khi gọi adapter trực tiếp (contract, bench).
- Phạm vi: dubcore/dubcore/adapters/tts/indextts.py (`_forced_stop_processor`, `_install_hooks`, `length_guard`,
  `DEFAULT_VRAM_GB`), configs/pipeline.yaml (stages.tts.params, presets.tts.indextts25_base,
  presets.tts.indextts25_vi), bổ sung docs/adr/0730

## Bối cảnh

Đo trên máy dev (RTX 5070 Ti 16 GB, gpu12), 12 câu tiếng Việt đã dịch thật (llm_api) của hai job dựng từ
`clip_30s_en.mp4` và `clip_30s_zh.mp4` (mẫu giọng refs/SPK_n.wav cắt từ clip, tiếng Anh và tiếng Trung, tức là
clone khác ngôn ngữ), seed 1234. CER, WER chấm bằng PhoWhisper-small (venv bench, CPU) sau `normalize_vi`, chữ
thường, bỏ dấu câu. Độ dài đo bằng `speech_span`.

1. "Ừ." với NONE: bộ contract đòi dưới 1,0 s. indextts2_vi ra 29,88 s: model không bao giờ ra stop_mel_token và
   chạy tới max_mel_tokens = 1500 (30 s âm vô nghĩa). indextts25_vi ra 1,00 s.
2. ADR 0730 để 2.0 mặc định `overflow: truncate`. Ép dừng cứng ở T = 0,8 × độ dài tự nhiên làm CER của
   indextts2_vi tăng từ 7,1 % lên 24,0 %; mức 2 qua DurationController (khe thật) cho CER 19,4 %, câu mất chữ
   cuối. Thực ra 2.0 nén được mà không cần bản vá tốc độ: hàm bọc length_regulator (lần gọi ngay sau
   `gpt_layer`) chỉ đổi độ dài đích của S2M.
3. Chế độ nén có một lỗi: khi câu tự nhiên ngắn hơn T, chặn stop đẩy model qua chỗ kết thúc; model thường không
   tự dừng lại nữa mà sinh âm vô nghĩa tới trần T × max_compress, rồi S2M nén cả câu theo T / số mã. Ví dụ
   indextts2_vi, câu zh4: model muốn dừng ở bước 153, T = 164, sinh tới 214, hệ số nén 0,766: lời nói nhanh hơn
   tự nhiên 30 % mà vẫn ngắn hơn đích.
4. DurationController (mức 2) đặt T = min(khe, ước lượng độ dài tự nhiên) với ước lượng = số âm tiết ×
   `duration.sec_per_syllable` (0,22) + nghỉ ở dấu câu. Tốc độ nói tự nhiên đo được (NONE, 12 câu, cùng
   normalize_vi như khâu tts): indextts2_vi 0,265 s/âm tiết, indextts25_vi 0,24, indextts25_base 0,17. Ước lượng
   thấp hơn thực tế thì mức 2 nén cả những câu vừa khe.
5. VRAM đỉnh (NVML toàn GPU trừ mức nền, lấy mẫu 0,25 s, như runner): indextts2_vi fp16 5,6–6,2 GB
   (torch reserved 5,7–5,9 GB); indextts25_vi và indextts25_base fp32 7,1–7,8 GB (torch reserved 7,2–7,5 GB).

## Quyết định

1. `overflow: compress` là mặc định của cả ba preset (cả 2.0); `truncate` vẫn chọn được. ADR 0730 sửa lại cho
   khớp.
2. Ép dừng sớm ở chế độ nén: model đã muốn dừng (stop là argmax của một beam) ở bất kỳ bước nào, kể cả trước T,
   thì ép dừng ngay ở bước đầu tiên ≥ T. Câu tự nhiên ngắn hơn T dài đúng T và không bị nén; câu dài hơn T
   dừng ngay khi model muốn dừng, hệ số nén = T / số mã thật. Model chưa muốn dừng tới trần thì ép dừng ở trần
   như cũ. Lúc ép dừng (ở T hay ở trần), mọi token khác bị chặn nhưng stop giữ log-prob gốc của từng beam để
   beam search chọn beam đang muốn dừng. Chỉ áp cho mức 2 chế độ nén; truncate và trần sinh dưới đây giữ cách
   model tự dừng. Trần của chế độ nén là floor(T × max_compress) (bản trước làm tròn lên nên với T = 75 nén
   tới 1,307 lần, T = 5 nén tới 1,4 lần): S2M không bao giờ nén quá max_compress. Mức nén lớn nhất đã áp ghi
   vào `meta.s2m_speedup` (số vô hướng nên khâu tts giữ trong seg.tts.meta; `s2m_scales` là danh sách nên
   chỉ có trong kết quả trả về).
3. Trần sinh cho NONE và SPEED (`length_guard`, mặc định bật): mỗi đoạn ép dừng ở (`guard_base_s` 0,4 +
   `guard_sec_per_syllable` 0,5 × số âm tiết) × tốc độ mã âm, chia theo số token văn bản của đoạn, không quá
   max_mel_tokens. Trần gấp khoảng hai lần tốc độ nói đo được nên câu thường không chạm; "Ừ." có trần 0,9 s.
   SPEED đổi độ dài ở S2M, không đổi số mã GPT, nên trần không phụ thuộc speed. Chạm trần thì
   `meta.guard_hit = true` và ghi cảnh báo. Không nén S2M ở chế độ này.
4. Khai VRAM theo số đo, làm tròn lên: indextts2_vi 6,5 GB (fp16), indextts25_* 8,0 GB (fp32).
   `vram_measured = true` chỉ khi chạy GPU với đúng kiểu số thực và vram_gb mặc định đã đo; đổi `use_fp16`,
   `use_bf16` hay tự đặt `vram_gb` thì là false; device cpu thì vram_gb = 0.
5. Preset 2.5 khai tốc độ nói đo được trong khối `duration` (gộp sâu vào stages.tts.duration):
   indextts25_vi 0,24, indextts25_base 0,17. Khối stages.tts (indextts2_vi) giữ 0,22 vì là giá trị chung mà các
   preset khác (f5tts_vi, vixtts, mms_tts_vie) thừa hưởng; tốc độ đo được của 2.0 (0,265) ghi ở đây để nhóm tích
   hợp chọn cách khai riêng cho từng preset.

## Số đo

Mức 2 trước và sau khi đổi sang nén (indextts2_vi, khe thật của job, DurationController):

| Cấu hình | CER | WER | Câu tràn khe > 5 % |
|---|---|---|---|
| NONE (độ dài tự nhiên) | 7,4 % | 12,5 % | – |
| Mức 1 (post_stretch) | 7,4 % | 12,5 % | 0/12 |
| Mức 2, truncate (ADR 0730) | 19,4 % | 23,8 % | 0/12 |
| Mức 2, compress, sec_per_syllable 0,22 | 8,5 % | 16,3 % | 0/12 |
| Mức 2, compress, sec_per_syllable 0,26 | 7,9 % | 13,1 % | 0/12 |

Khe chật (đích = 0,85 × độ dài tự nhiên, buộc phải nén): mức 1 CER 8,1 %, 12/12 câu vừa đích trong 5 %; mức 2
(compress) CER 8,5–9,0 %, 11–12/12 câu vừa đích.

indextts25_vi (compress): NONE CER 10,4 %; TOKENS đích 0,8 × và 1,2 × độ dài tự nhiên lệch thời lượng trung bình
1,1 % (tối đa 2,0 %), CER 13,5–14,3 %; SPEED 1,25 CER 14,6 %, SPEED 0,8 CER 10,6 %; mức 1 (regenerate) CER 10,4 %;
mức 2 CER 13,5 %.

## Hệ quả

- Câu rất ngắn không còn kéo dài 30 s ở 2.0; câu chạm trần có `meta.guard_hit` để tìm lại.
- Mức 2 của 2.0 giữ đủ chữ (CER gần bằng NONE). Phần nén ở S2M tính vào ngân sách 1,3 qua `max_compress`; chỉ
  số `implied_speed` của DurationController vẫn là ước lượng.
- Phát hiện "muốn dừng" bằng argmax có thể bỏ lỡ (model chỉ lấy mẫu ra stop mà stop chưa bao giờ là argmax);
  khi đó hành vi như trước (sinh tới trần rồi nén). `meta.natural_tokens` và `meta.s2m_scales` ghi lại để đo.
- Khi đổi checkpoint (preset indextts25_vi_s<step>), đo lại tốc độ nói (NONE) và khai `duration.sec_per_syllable`
  trong preset.
