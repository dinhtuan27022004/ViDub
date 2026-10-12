# 0734. IndexTTS: ép dừng không làm beam search ra NaN; số đo sau khi sửa

- Trạng thái: chấp nhận (12/10/2026)
- Phạm vi: dubcore/dubcore/adapters/tts/indextts.py (`_forced_stop_processor`), dubcore/tests/test_adapter_indextts.py
- Liên quan: docs/adr/0730 (ba mức thời lượng), docs/adr/0733 (chế độ nén, trần sinh)

## Bối cảnh

Bản đầu của LogitsProcessor ép dừng (ADR 0730) đặt điểm mọi token khác stop_mel_token bằng `finfo.min` khi tới
T (hoặc trần), và chặn stop trước T cũng bằng `finfo.min`. Khi chạy thật trên GPU với `num_beams=3`,
`do_sample=true`, job lồng tiếng sample_en_01 (indextts25_vi) dừng ở khâu tts với `CUDA error: device-side
assert triggered` ("probability tensor contains inf/nan"). Nguyên nhân:

- beam search cộng dồn điểm của beam qua các bước: `finfo.min` cộng thêm một số âm bị tràn thành `-inf`;
- xoá hết token trừ stop thì chỉ còn 1 ứng viên hữu hạn mỗi beam trong khi beam search cần 2 × num_beams ứng
  viên; các beam còn lại phải đi tiếp bằng token rác điểm `-inf`, bước sau lấy mẫu trên hàng toàn `-inf` ra NaN.

## Quyết định

- Trước T: chặn stop bằng một số âm lớn nhưng hữu hạn: `-1e9` cho float32, `-1e4` cho fp16/bf16 (không tràn
  khi cộng dồn nhiều bước).
- Khi ép dừng (bước ≥ trần, hoặc chế độ nén mà model đã muốn dừng): KHÔNG xoá các token khác; đặt điểm stop của
  từng beam bằng điểm hữu hạn lớn nhất của beam đó + 50. Stop thắng tuyệt đối nên câu dừng đúng bước này, các
  token khác vẫn hữu hạn nên beam search luôn đủ ứng viên. Đổi lại, stop không còn giữ log-prob gốc của từng
  beam (việc chọn beam lúc ép dừng dựa vào điểm cộng dồn trước đó), chấp nhận được vì mọi beam đều dừng cùng bước.
- Test đơn vị `test_forced_stop_scores_stay_finite` thay cho test cũ (giữ log-prob gốc, xoá token khác).

## Số đo sau khi sửa (12/10/2026, GPU RTX 5070 Ti, gpu12)

Khâu tts thật qua `python -m dubcore.run tts` trên bản sao job đã dịch (xah) của clip_30s_en (6 câu, giọng
SPK_0/SPK_1 nhân bản từ refs) và clip_30s_zh (7 câu, mẫu giọng tiếng Trung nên cross-lingual), rồi tác vụ
`synthesize` (2 câu, task_params mức 1 và mức 2 với đích 0,9 × khe) và `preview` (1 câu): mọi lệnh thoát 0.
CER đo bằng PhoWhisper-small (venv bench, CPU) so với câu đã qua normalize_vi.

| Preset | Mức | Clip | CER | Câu vượt khe > 5 % | Ghi chú |
|---|---|---|---|---|---|
| indextts25_vi | 1 (regenerate) | en | 3,8 % | 0/6 | |
| indextts25_vi | 2 (native, nén) | en | 4,9 % | 0/6 | |
| indextts25_vi | 1 (regenerate) | zh | 4,5 % | 2/7 | câu 4 cần nén 1,78× (ngoài ngân sách 1,3): too_long, dư 0,24 s |
| indextts25_vi | 2 (native, nén) | zh | 5,1 % | 0/7 | câu 4 vừa khe 1,10 s nhưng mất chữ cuối (chạm trần T × 1,3) |
| indextts2_vi | 1 (post_stretch) | en | 5,6 % | 0/6 | |
| indextts2_vi | 2 (native, nén) | en | 7,6 % | 0/6 | |
| indextts2_vi | 2 (native, nén) | zh | 1,4 % | 0/7 | |

- Câu cần khớp khe (tự nhiên dài hơn khe) ở mức 2 lệch thời lượng 0,3–1,3 %; câu ngắn hơn khe giữ tốc độ tự
  nhiên (mix đệm lặng), nên độ lệch tuyệt đối trung bình so với khe 10–27 % là do thiết kế, không phải lỗi.
- VRAM (đỉnh torch reserved trong khâu tts): indextts25_vi 7,57 GB fp32, indextts2_vi 5,82 GB fp16; bộ contract đo
  NVML 7,14 GB (indextts25_vi), 7,54 GB (indextts25_base), 6,16 GB (indextts2_vi): khớp khai báo 8,0 / 8,0 / 6,5 GB.
- Thời gian nạp 83–85 s (gpt.pth 3,2 GB trên HDD khi nhiều tiến trình đọc cùng lúc); khâu tts 6–7 câu 29–85 s
  kể cả nạp.

## Hệ quả

- Không còn NaN ở beam search khi ép dừng; job thật data/samples/sample_en_01 với indextts25_vi chạy hết (CER 4,6 %).
- indextts2_vi ở mức 2 còn nén câu không cần nén (s2m_speedup 1,1–1,3 với câu ngắn hơn khe) vì khối
  stages.tts dùng `sec_per_syllable: 0,22` chung cho mọi preset, trong khi tốc độ nói đo được của 2.0 là khoảng
  0,265–0,30 s/âm tiết (docs/adr/0733 mục 5). Cần nhóm tích hợp tách khối duration riêng cho indextts2_vi.
