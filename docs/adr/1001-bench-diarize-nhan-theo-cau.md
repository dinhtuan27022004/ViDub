# 1001. Suite bench diarize: bộ test nhãn theo câu, DER theo câu, preset `input`, nhập RTTM ngoài

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/bench/ (asr_metrics, common, diarize, diarize_gen, __main__), scripts/build_diar_testset.py,
  scripts/make_diar_label_pages.py, khối presets.diarize và bench.suites.diarize của configs/pipeline.yaml

## Bối cảnh

- Mục Bộ metric định DER thô và DER theo câu (pyannote.metrics, collar 0,5 và 0, skip_overlap=False), sai số số
  người nói (N_ref chỉ đếm người có >= 3 s thoại), quy tắc chọn "DER theo câu giảm >= 2 điểm, CI 95% không chứa 0"
  và bộ `diar_v1` "RTTM gán tay". `dubcore.bench` mới chỉ có `__init__.py`.
- Kế hoạch cải tiến định danh người nói cần so nhiều model (Nemotron-3, DiariZen, 3D-Speaker, Sortformer...) trước
  khi viết adapter cho model nào. Các model đó chạy trong venv thử nghiệm riêng, chưa có adapter.
- Gán RTTM tay theo mốc từ rất tốn công; thứ khâu lồng tiếng dùng là người nói của từng câu ASR.
- Câu trong job.json sau khâu diarize đã bị chính bộ tách người nói cắt (câu hai người tách đôi, nhận id mới),
  dùng làm câu chuẩn thì thiên vị bộ tách đã cắt nó.

## Quyết định

- **Bộ test** `$DUB_DATA_DIR/eval/bench/diar_v{n}/`: `manifest.jsonl` mỗi dòng một item {item, lang, duration,
  files {mix, vocals, segments, ref}, sha256 từng file, ref_status draft|verified, characters, source}. `mix` là
  `audio/source_16k.wav`, `vocals` là `stems/vocals.wav` của job đã chạy extract, separate, asr; `segments.json` là
  câu ASR nguyên bản (chưa diarize), `ref.json` là nhãn theo câu. Dựng bằng `scripts/build_diar_testset.py`; bộ đã
  có thì không ghi đè (chỉ `--replace-draft` với bộ draft). Phim có bản quyền: chỉ trong data/, không commit.
- **Nhãn theo câu** thay RTTM gán tay: mỗi câu ASR một nhân vật, hoặc `?` (không rõ), `multi` (câu có lời nhiều
  người), `none` (không phải thoại). Câu nhãn đặc biệt không chấm và bị loại khỏi UEM. Nhãn gán trên câu khác
  (ví dụ câu đã bị diarize tách) chuyển sang câu ASR theo thời gian; câu chứa mảnh khác nhãn thành `multi`.
  Gán và nghe kiểm bằng trang `scripts/make_diar_label_pages.py` (có `--blank` để không gợi ý). Bộ có nhãn chưa
  nghe kiểm mang ref_status draft; report in cảnh báo, không dùng để chốt mặc định.
- **Metric** (`dubcore.bench.asr_metrics`, tên module theo mục Bộ metric):
  - DER theo câu (chính): giả thuyết là câu sau `assign_speakers` (đúng hàm của khâu diarize, có tách câu hai
    người); tham chiếu là chính câu ASR đã gán nhãn. Mọi hệ thống dùng chung mốc câu nên chỉ số này đo phần nhầm
    người và tách câu sai.
  - DER thô: lượt nói của hệ thống so với lượt tham chiếu dựng từ mốc từ (cắt ở khoảng lặng > 0,5 s).
  - UEM của cả hai: hợp các câu đã gán nhãn nới 0,5 s mỗi bên, trừ câu nhãn đặc biệt. Không chấm ngoài vùng có
    nhãn vì ASR có thể sót lời, lời sót không có nhãn.
  - Độ đúng theo câu: tỉ lệ thời lượng (và số) câu đúng người sau khi ghép nhãn 1-1 tối ưu theo thời lượng
    (Hungarian viết bằng numpy để chạy được ở venv core); purity, coverage; |N_hyp − N_ref| với cùng ngưỡng 3 s.
  - CI 95% bootstrap ghép cặp theo câu, 10.000 lần, trên độ đúng gộp mọi câu (trọng số thời lượng).
- **Preset** `presets.diarize.<tên>` chỉ dùng cho bench; `default` là `stages.diarize`. Khoá `input: mix|vocals`
  (mặc định vocals, như khâu hiện tại) chọn file đầu vào, vì số đo cho thấy model khác nhau hợp đầu vào khác nhau
  (community-1 tốt hơn trên vocals, Nemotron-3 tốt hơn trên mix). Khâu diarize của job chưa đọc khoá này.
- **Nhập RTTM ngoài**: `run --import-rttm DIR --name KEY [--input] [--license]` chép `{item}.rttm` của hệ thống
  chưa có adapter vào run và chấm đúng như preset; meta.json đi kèm được chuẩn hoá (input, load_s, VRAM, giấy phép).
- Lượt gen chạy `dubcore.bench.diarize_gen` bằng python của venv adapter (registry), không truyền số người nói.
  `--min-gpu-free-mb` để không chạy khi GPU dùng chung còn ít bộ nhớ. score/report chạy ở venv bench
  (pyannote.metrics); report từ chối ghép các run có sha256 manifest bộ test khác nhau.

## Hệ quả

- `diar_v0` (5 clip, 191 câu, nhãn nháp do Claude đoán từ lời thoại) dùng thử bench; `diar_v1` dựng lại từ nhãn đã
  nghe kiểm (`bench.suites.diarize.testset` trỏ tới diar_v1).
- DER theo câu không phạt lỗi mốc câu của ASR (thuộc suite asr); DER thô vẫn đo ranh giới lượt nói.
- Test: dubcore/tests/test_bench_diarize.py (phần DER bỏ qua ở venv core vì không có pyannote.metrics).
