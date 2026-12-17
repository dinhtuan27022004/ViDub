# 1005. Adapter diarize.moss (MOSS-Transcribe-Diarize), venv moss, đổi mặc định khâu diarize sang moss

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/adapters/diarize/moss.py, registry MANIFEST, envs/moss/, scripts/build_envs.sh,
  khối stages.diarize, presets.diarize, bench.suites.diarize của configs/pipeline.yaml, models.lock.yaml,
  docker/worker-gpu.Dockerfile (DUB_ENVS)
- Thay thế: phần "đổi mặc định" của ADR 1003 (nemotron3 thành preset)

## Bối cảnh

- Người dùng tự gán nhãn người nói cho cả tập LEGO Ninjago 21 phút (job_a57zmw8d, 17/10/2026): 159 đoạn,
  20 nhân vật, 492 s lời. Đây là bộ nhãn đã người nghe đầu tiên (diar_v0 vẫn là nhãn nháp). Dữ liệu và script ở
  data/eval/ninjago_cmp/ (score_labels.py, report.md).
- OpenMOSS-Team/MOSS-Transcribe-Diarize (0,9B, Apache-2.0, ra 01/2026) chép lời + gán người nói + mốc thời gian
  trong một lượt cho cả file tới khoảng 90 phút, không giới hạn số người nói.
- Số đo, độ đúng người nói theo câu (thời lượng):

| Bộ | moss (vocals) | nemotron3 (mix, mặc định cũ) | pyannote community-1 |
|---|---|---|---|
| Ninjago nhãn tay, lượt thô so với đoạn tay (bỏ đồng thanh) | **76,5%** | 53,6% | 41,5% (vocals) |
| Ninjago nhãn tay, chạy khâu diarize thật rồi chấm câu | **61,9%** | 43,4% | 40,5% (pipeline cũ) |
| bench diar_v0, 5 clip (nhãn nháp) | **0,833** | 0,812 | 0,778 |
| bench diar_v0_long, 2 clip 10 phút (nhãn nháp) | **0,829** | 0,791 | 0,747 |

  Khâu diarize thật trên Ninjago: moss − nemotron3 = +18,5 điểm, CI 95% bootstrap theo câu [+6,0; +30,8]. Trên
  diar_v0 hiệu +0,019 [−0,025; +0,063] và diar_v0_long +0,030 [−0,040; +0,098]: cùng chiều, chưa có ý nghĩa
  (bộ nhỏ). moss tìm 13–15 người trên Ninjago (nemotron3 11, community-1 5); mix kém vocals khoảng 6 điểm.
- VibeVoice-ASR (Microsoft, 8B) cũng chép lời + gán người nói một lượt, nhưng bản 4-bit (GPU máy dev chỉ còn
  khoảng 10 GB) đạt 64,2% và mốc thời gian thô (thừa lời 159%), nên không chọn.

## Quyết định

- Venv mới `moss` (Python 3.12): torch 2.8.0+cu128, transformers 5.20.1, accelerate 1.15.0 và
  `moss-transcribe-diarize @ git+https://github.com/OpenMOSS/MOSS-Transcribe-Diarize@e3bdd93f...` (gói chỉ có
  trên GitHub; ghim commit đã kiểm 10/10/2026). Khoá bằng `scripts/build_envs.sh --lock moss`; thêm vào ALL_ENVS,
  phần kiểm import và DUB_ENVS của worker GPU.
- Model `moss-transcribe-diarize` trong models.lock.yaml (revision 704aa4a9, 1,8 GB, layout local_dir, không
  gated). Mã model nằm cùng thư mục trọng số, nạp bằng `trust_remote_code=True` với `HF_HUB_OFFLINE=1`.
- Adapter `diarize.moss` giữ giao diện Diarizer: prompt mặc định của model, `do_sample=False`,
  `max_new_tokens` 32768, bf16 trên GPU. Kết quả `[đầu][Sxx]lời[cuối]` đọc bằng parse_turns của adapter (tuần tự:
  đoạn thiếu mốc kết thúc thì đóng tại mốc bắt đầu kế tiếp), không phụ thuộc gói moss nên test chạy trong venv core.
  **Chỉ dùng lượt nói và nhãn người nói; lời model chép không thay lời của khâu asr** (chưa đo độ đúng chép lời).
  exclusive như pyannote (make_exclusive + merge_turns). min_speakers bị bỏ qua; max_speakers = k thì giữ k người
  nói nhiều nhất, lượt của người khác chuyển sang người được giữ có lượt gần nhất theo thời gian (model không trả
  xác suất từng người). OOM để dubcore.run trả mã 10; oom_fallback là device cpu.
- `stages.diarize` = moss, `input: vocals`. Mặc định cũ thành preset `nemotron3` (input mix, giữ nguyên tham số
  ADR 1003); `pyannote` giữ như cũ. bench.suites.diarize.presets = [default, nemotron3, pyannote].

## Hệ quả

- Khâu diarize chậm hơn: khoảng 80 s cho 21 phút (nemotron3 28 s), đỉnh 4,2 GB VRAM (nemotron3 0,7 GB). Vẫn
  vừa GPU 12 GB vì các khâu chạy lần lượt.
- Trên Ninjago, khâu diarize mất khoảng 15 điểm so với lượt thô của moss: một nửa số câu bị mất là chỗ khâu asr
  (faster-whisper trên vocals) bỏ sót lời (93/458 s lời trong nhãn tay không có câu ASR nào phủ, nên cũng không
  được lồng tiếng), nửa còn lại là câu ASR kéo qua hai người. Bước sau: đo độ đúng chép lời của moss; nếu đạt thì
  dùng lời và mốc câu của moss cho khâu asr (thay faster-whisper), cần ADR riêng.
- Giới tính đoán theo cao độ (refs.guess_gender) vẫn sai nhiều với giọng hoạt hình (38,8% câu đúng giới tính trên
  Ninjago với moss), độc lập với model diarize: cần sửa riêng.
- Test model thật: `.venvs/moss/bin/python -m pytest dubcore/tests/test_adapters_audio_models.py -k moss`
  (pytest cài tay như các venv khác); test không cần model: dubcore/tests/test_adapter_moss.py.
- Ghi chú khi kiểm: bench.suites.diarize.testset trỏ diar_v1 nhưng thư mục chưa có, nên đã chạy
  `--suite diar_v0` và `--suite diar_v0_long` (brun_cwvg2n3a, brun_qpgze44t). Contract test của
  translate.llm_api đang lỗi vì model mặc định trên xah (dungcsnd113/gemini-flash-3.8) đã bị gỡ (HTTP 404),
  không liên quan quyết định này.
