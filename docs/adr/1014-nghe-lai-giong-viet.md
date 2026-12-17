# 1014. Nghe lại giọng Việt sau khi sinh

- Trạng thái: chấp nhận (24/11/2026, một phần của "máy tự kiểm" khi lồng tiếng trước, sửa sau, ADR 1010)
- Phạm vi: dubcore (`dubcore/tts/verify.py` mới, `dubcore/tts/stage.py`, `dubcore/adapters/judge/phowhisper.py`
  mới, `dubcore/adapters/mock/judge.py` mới, thêm `voice_mismatch` vào `FLAG_NAMES` của
  `dubcore/core/jobfile.py`), `configs/pipeline.yaml` (`stages.tts.verify`, profile gpu24, cpu_debug, dev),
  `schemas/job.schema.json` (`segmentTts.verify`, `$defs.ttsVerify`, `flags.voice_mismatch`)
- Liên quan: ADR 0175 (tts.hash, bỏ qua câu không đổi), 0407, 0734, 0992 (CER đo ngoài pipeline bằng
  PhoWhisper), 0996 (câu BAD "không có cách phát hiện không cần ASR"), 1010

## Bối cảnh

Job giờ chạy một mạch tới video lồng tiếng, không có người nghe duyệt trước (ADR 1010). Khâu tts chỉ kiểm thời
lượng (DurationController) và một trường hợp hỏng: model không tự dừng (`meta.capped`, ADR 0996). Câu đọc sai
chữ, nuốt chữ, lảm nhảm hay đọc sang thứ tiếng khác thì độ dài vẫn bình thường nên lọt thẳng vào video. CER đo
ngoài pipeline trên câu phim là 17–29 % trung bình (ADR 0407), nhưng không có số nào theo từng câu lúc chạy.

## Quyết định

1. **Giám khảo ASR trong tiến trình tts.** Sau khi nạp model TTS, khâu `tts` và tác vụ `synthesize` nạp một
   lần một "giám khảo" (`stages.tts.verify.judge`): `phowhisper_small` | `phowhisper_large` (vinai/PhoWhisper
   qua transformers, `dubcore.adapters.judge.phowhisper`) hoặc `mock`. Mọi venv TTS đã có transformers và
   torch (indextts 4.52.1, f5tts 4.57.6, xtts 4.49.0, llm 4.57.6): không thêm phụ thuộc. Giải mã tham lam,
   ép `language="vi"`, bỏ `forced_decoder_ids` sẵn có của PhoWhisper; bản chép giống hệt nhau ở cả bốn venv.
   Giám khảo không phải adapter của registry (không có khâu riêng); `dubcore.tts.verify.create_judge` dựng theo
   tên. Giám khảo thật không bao giờ nhận lời đúng làm mồi (mồi sẽ che lỗi đọc); chỉ giám khảo giả dùng lời
   Việt để dựng bản chép.
2. **Chuẩn hoá và CER.** `cer_text` áp cho cả lời Việt lẫn bản chép: `normalize_vi` (số, ngày, viết tắt, ký
   hiệu thành chữ, đúng front-end của TTS), chữ thường NFC, bỏ dấu câu, một kiểu đặt dấu thanh cho "oa, oe, uy"
   cuối âm tiết (hoà = hòa, thuỷ = thủy) và "y" đứng một mình sau phụ âm đầu thành "i" (lý = lí, kỹ = kĩ, quý
   = quí). CER = Levenshtein theo ký tự (kể cả dấu cách) / số ký tự của lời đã chuẩn hoá; ảo giác làm CER vượt 1.
   Câu "đọc chưa khớp lời" khi CER > `max_cer` **và** sai ít nhất `min_errors` ký tự (câu một hai chữ như "Gì?"
   nghe thành "dị" không đáng sinh lại).
3. **Sinh lại và giữ lần tốt nhất.** Khâu tts xử lý từng nhóm 10 câu (đúng nhịp ghi job.json của ADR 0175):
   sinh lần đầu từng câu, chép cả nhóm theo lô, câu chưa khớp lời được sinh lại rồi chép lại theo lô, tới tổng
   `max_attempts` lần (mặc định 3, tức tối đa 2 lần sinh lại). Lần sinh lại thứ k dùng seed + 1000 × k (khác
   seed + 1 của lần sinh lại câu chạm trần); câu dùng mẫu theo câu có mẫu dự phòng (mẫu nhân vật đã làm sạch)
   thì lần 2 dùng mẫu dự phòng, lần 3 quay lại mẫu theo câu. Mỗi lần sinh vẫn đi qua DurationController nên vẫn
   khớp khe và ngân sách tăng tốc. Giữ lần CER thấp nhất (làm tròn 2 chữ số); hoà thì lần không tràn khe, rồi
   lần lệch thời lượng ít hơn, rồi lần trước. Lần chưa có file được cất ở `tts/tmp/{idx}.take{n}.wav` và bị xoá
   khi chốt câu. Vẫn chưa khớp sau mọi lần: `flags.voice_mismatch = true`.
4. **Seed và hash theo lần được giữ.** `seg.tts.seed` và `tts.hash` tính bằng seed của lần được giữ, nên "Tạo lại
   video" (hạt giống "dính" theo câu, ADR 0175) bỏ qua câu đó và giữ nguyên `seg.tts.verify`; câu bỏ qua theo
   hash không bị chấm lại. Cấu hình nghe lại không vào hash (đổi ngưỡng không sinh lại cả phim). Tác vụ
   `synthesize` cũng nghe lại và có thể đổi seed người dùng chọn khi lần đó đọc sai; `segment_done` báo `seed`,
   `voice_mismatch`, `verify {ok, cer, attempts}`.
5. **Ghi kết quả.** `seg.tts.verify = {ok, cer, errors, asr_text (≤ 300 ký tự), attempts, judge, max_cer}`, thêm
   `tries [{seed, cer, fallback_ref}]` và `kept` (1-based) khi có sinh lại. Không có khối này nghĩa là câu chưa
   được nghe lại (tắt, giám khảo lỗi). `flags.voice_mismatch` luôn được ghi khi câu được sinh (false khi không
   chấm) để xoá cờ của audio cũ. Cuối khâu gửi một dòng metrics: `verify_enabled`, `verify_judge`,
   `verify_device`, `verify_lines`, `verify_regenerated`, `verify_retakes`, `verify_mismatch`,
   `verify_cer_mean`, `verify_asr_s`, `verify_regen_s`, `verify_load_s`, `verify_s`, và `verify_error` nếu có.
6. **Không làm hỏng khâu.** Giám khảo không nạp được (thiếu transformers trong venv, thiếu model, lỗi GPU) hoặc
   lỗi khi chép: cảnh báo, tắt nghe lại cho phần còn lại của lượt chạy, khâu chạy tiếp như cũ. Lần sinh lại lỗi
   thì giữ các lần đã có; hết VRAM khi sinh lại thì chốt nhóm bằng các lần đã có, ghi job.json rồi mới báo lỗi
   (runner hạ bậc OOM như cũ). Một câu lỗi giữa nhóm: các câu đã sinh trong nhóm được chấm (không sinh lại) và
   ghi trước khi báo lỗi. Cấu hình sai (khoá lạ, giá trị ngoài khoảng) vẫn là `INVALID_ADAPTER_PARAMS` như các
   khối khác của `stages.tts`.
7. **VRAM và thiết bị.** `device: auto` (mặc định): giám khảo lên GPU khi `torch.cuda.mem_get_info()` còn trống
   ít nhất `gpu_min_free_gb` **sau khi** model TTS đã nạp (3 GB cho small: chừa phần kích hoạt của TTS), không
   thì chạy CPU; hết VRAM khi nạp hay khi chép thì chuyển hẳn sang CPU. PhoWhisper-small fp16 thêm khoảng
   0,5 GB; trên GPU dùng chung của máy dev (vài GB trống) giám khảo tự xuống CPU, chậm hơn khoảng 15–20 lần.
8. **Theo profile.** gpu12 (mặc định): small, auto, `max_cer 0.35`, `min_errors 3`, `max_attempts 3`. gpu24:
   large (`gpu_min_free_gb 6`). cpu_debug: small trên CPU, `cpu_threads 4`, `max_attempts 2`. dev: giám khảo giả
   `mock` (`fail_rate 0`: mọi câu khớp, vẫn chạy đủ bước chép, đo, ghi; test đặt `fail_rate` hoặc giám khảo
   theo kịch bản để chạy vòng sinh lại). Preset TTS thừa hưởng khối `verify` của khâu.
9. **Chấm lại job có sẵn.** `python -m dubcore.tts.verify <job_dir>... --judge phowhisper_small --device cpu
   [--json out.json]` chép lại `tts/*.wav` (chỉ đọc job.json), in phân bố CER và các câu CER cao nhất, để hiệu
   chỉnh lại ngưỡng khi đổi model TTS hoặc giám khảo.

## Hiệu chỉnh (24/11/2026)

Dữ liệu: mọi câu indextts25_vi thật có trên máy (59 câu của job_2vvtd5nk, job_821f067v, job_esp8dvq5; câu phim
ngắn, trung bình 1,6 s, 16/59 câu không quá 10 ký tự). Không có câu hỏng đã gắn nhãn nên thêm ba loại hỏng tổng
hợp từ chính các câu đó: chấm với lời của câu khác (đọc sai hẳn nội dung), nửa đầu câu (nuốt nửa câu), đảo ngược
(âm vô nghĩa, giống lảm nhảm).

| | small: TB / trung vị / p90 | large: TB / trung vị / p90 |
|---|---|---|
| câu thật | 0,19 / 0,14 / 0,37 | 0,19 / 0,11 / 0,42 |
| lời câu khác | 1,52 / 0,93 / 2,9 | 1,50 / 0,92 / 2,9 |
| nửa đầu câu | 0,65 / 0,61 / 0,90 | 0,65 / 0,65 / 0,91 |
| đảo ngược | 0,89 / 0,86 / 1,00 | 0,86 / 0,83 / 1,00 |

Ngưỡng (kèm `min_errors 3`), giám khảo small:

| max_cer | câu thật bị sinh lại | bắt "lời câu khác" | bắt "nửa câu" | bắt "đảo ngược" |
|---|---|---|---|---|
| 0,30 | 9/59 (15 %) | 59/59 | 58/59 | 59/59 |
| **0,35** | **4/59 (7 %)** | **59/59** | **58/59** | **59/59** |
| 0,40 | 2/59 (3 %) | 59/59 | 55/59 | 59/59 |

- Chọn 0,35: bắt hết lỗi nặng tổng hợp, chỉ sinh lại 7 % câu thật; mọi câu small gắn ở 0,35 cũng bị large gắn
  (CER hai giám khảo tương quan r = 0,79). 0,30 bắt thêm vài câu đọc lệch thanh điệu ("Quên đậy bồn cầu." nghe
  thành "quên lại bồn cộc", cả hai giám khảo cùng nghe vậy) với chi phí sinh lại gấp đôi.
- Câu CER cao của dữ liệu thật phần lớn là lỗi thật (cả hai giám khảo cùng nghe): "Để tôi yên!" → "để tôi."
  (nuốt chữ cuối, 0,40), "Chào cậu." → "giao tụ." (0,75), "Cậu ấy an toàn!" → "cói an toàn" (0,36). Còn lại
  là câu một hai chữ ("Gì?" → "dị", được `min_errors` bỏ qua) và từ viết tắt tiếng Anh ("DEFCON 2!" → "nếp còn
  hai", 0,50: sinh lại không giúp, câu sẽ bị gắn cờ cho người dùng xem).
- Chạy thật khâu tts (gpu12, indextts25_vi, bản sao job_821f067v, 5 câu): giám khảo tự chọn GPU, "Chào cậu."
  lần đầu (seed 1234) nghe thành "giao tụ." (CER 0,75), lần sinh lại (seed 2234) "chào tậu." (0,125) được giữ;
  không câu nào còn lệch; chạy lại (only_stale) không sinh lại câu nào; đỉnh torch reserved 7,74 GB (ADR 0734
  đo 7,57 GB khi chưa có giám khảo).
- Thời gian chép mỗi câu (lô 8, câu 1,6 s): small GPU fp16 0,11 s, large GPU fp16 0,21 s; small CPU 1,5–2,2 s,
  large CPU 15,6 s (máy dev đang tải 12–24 trên 16 lõi). Nạp: small 2–4 s, large 6–8 s khi đã có trong page
  cache, lần đầu từ ổ đĩa 11–16 s. GPU fp16 và CPU fp32 cho cùng bản chép ở 58/59 câu. Với khâu tts khoảng 3–6 s
  mỗi câu trên GPU, nghe lại thêm khoảng 3 % thời gian khi chép trên GPU, cộng thời gian sinh lại của khoảng 7 %
  số câu (tối đa 2 lần mỗi câu); khi giám khảo phải chạy CPU thì thêm khoảng 35–55 %.

## Hệ quả

- Câu đọc hỏng nặng (sai nội dung, nuốt nửa câu, lảm nhảm, đọc sang thứ tiếng khác) được sinh lại tự động; câu
  vẫn hỏng có `flags.voice_mismatch` để server và web hiện "Giọng đọc chưa khớp lời" ở ngăn kéo Cài đặt và Duyệt
  phụ đề, kèm `tts.verify.asr_text` (máy nghe được gì) và `cer`.
- Giám khảo có lỗi riêng (CER nền 0,1–0,2 trên câu phim ngắn, cảm xúc mạnh): câu ngắn, tên riêng, từ viết tắt
  tiếng Anh dễ bị gắn cờ dù người nghe thấy ổn. Ngưỡng là đánh đổi; đổi model TTS hay giám khảo thì chấm lại
  bằng `python -m dubcore.tts.verify` và chỉnh `max_cer`.
- Hiệu chỉnh mới dựa trên 59 câu của 3 job, không có nhãn nghe tay; cần làm lại khi có thêm job thật và nhãn
  OK/CUT/BAD như ADR 0996.
- Giám khảo chỉ nghe 30 giây đầu của mỗi file (giới hạn của Whisper); câu lồng tiếng thực tế ngắn hơn nhiều.
- Tác vụ `synthesize` có thể trả seed khác seed người dùng chọn (khi lần đó đọc sai); seed thật nằm ở
  `seg.tts.seed` và `segment_done.seed`.
- Server, web không cần đổi để khâu chạy; muốn hiện cờ thì thêm `voice_mismatch` vào danh sách cờ đọc từ job.json.
