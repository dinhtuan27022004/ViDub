# 1003. diarize.nemotron3 chạy theo cửa sổ, nối nhãn bằng vùng chồng và TitaNet-L; đổi mặc định sang nemotron3

- Trạng thái: chấp nhận; phần đổi mặc định bị thay bởi docs/adr/1005 (moss là mặc định, nemotron3 thành preset)
- Phạm vi: dubcore/dubcore/audio/speaker_link.py, dubcore/dubcore/adapters/diarize/nemotron3.py, khối stages.diarize,
  presets.diarize, profiles dev/cpu_debug và bench.suites.diarize của configs/pipeline.yaml, models.lock.yaml,
  docker/worker-gpu.Dockerfile

## Bối cảnh

- Nemotron-3 có tối đa 8 kênh người nói mỗi lần chạy (ADR 1002); video tới 30 phút (ADR 0999) dễ quá 8 nhân vật.
- Bộ test dài diar_v0_long (nối các clip cùng ngôn ngữ của diar_v0, 1 s lặng giữa; LONG_EN 586 s, 18 nhân vật có
  >= 3 s; LONG_ZH 242 s; nhân vật mỗi phim tách riêng, nhãn nháp): chạy một lượt, Nemotron-3 dùng hết 8 kênh,
  DER theo câu LONG_EN 0,42 so với 0,33 của community-1; độ đúng gộp kém community-1 7,2 điểm, CI 95%
  [−14,5; −0,2].

## Quyết định

- File dài hơn `window_s + overlap_s` chạy theo `plan_windows`: n cửa sổ dài bằng nhau (<= window_s), hai cửa sổ kề
  nhau chồng `overlap_s`. Cửa sổ nào vẫn dùng hết 8 kênh thì chia đôi (hai nửa chồng overlap_s), không dưới
  `min_window_s`; vẫn đầy thì ghi cảnh báo. File ngắn chạy một lượt như ADR 1002, không nạp model embedding.
- Nối nhãn cục bộ thành nhân vật của cả file (`dubcore.audio.speaker_link`, numpy thuần):
  1. vùng chồng của hai cửa sổ kề nhau: ghép tham lam 1-1 theo thời gian cùng nói (>= 1 s và >= nửa thời gian nói
     ngắn hơn) thành ràng buộc "là một người";
  2. embedding mỗi nhãn cục bộ: TitaNet-L (nvidia/speakerverification_en_titanet_large, CC-BY-4.0, cùng venv nemo)
     trên đoạn không chồng người khác dài >= 1 s (cắt còn 10 s, tổng <= 60 s), trung bình theo thời lượng, chuẩn
     hoá L2, trên cùng audio đưa vào model (tiếng gốc);
  3. gom cụm phân cấp: gộp theo ràng buộc 1 trước, rồi gộp cặp cụm có cosine tâm lớn nhất khi còn
     >= `link_threshold`; hai nhãn cùng cửa sổ không bao giờ chung một cụm (model đã tách họ);
  4. ghép lượt: cửa sổ i giữ phần giữa hai điểm giữa vùng chồng; max_speakers = k thì giữ k cụm nói nhiều nhất,
     cụm khác về cụm có tâm giống nhất.
- Tham số chọn trên diar_v0_long (lưới window_s 120/180/300 × link_threshold 0,3–0,7): ngưỡng 0,4–0,7 cho cùng
  kết quả, 0,3 gộp nhầm; 180 và 300 gần bằng nhau. Chọn window_s 300, overlap_s 30, min_window_s 60,
  link_threshold 0,5 (giữa vùng ổn định; clip <= 330 s chạy một lượt, không đổi kết quả diar_v0).
- **Đổi mặc định**: `stages.diarize` = nemotron3, `input: mix`, oom_fallback device cpu. community-1 trên vocals
  thành preset `pyannote` (mốc so sánh, chạy được bằng `--presets pyannote`), giữ `pyannote_mix`; bỏ preset
  nemotron3 (trùng khối gốc). Chế độ tắt (single_speaker) và profile dev (mock), cpu_debug (single_speaker) ghi rõ
  `input: vocals` để không thừa hưởng `mix`. bench.suites.diarize.presets = [default, pyannote].
- models.lock.yaml: nemotron-3-diarization và titanet-large priority now; venv nemo thêm vào DUB_ENVS mặc định của
  image worker-gpu (image dựng sẵn có git để cài NeMo từ git).

## Hệ quả

- Bench (nhãn nháp): diar_v0_long DER theo câu trung bình 0,184 so với 0,226 (community-1) và 0,268 (một lượt);
  LONG_EN 0,25. Độ đúng gộp hơn community-1 6,2 điểm, CI 95% [+0,1; +12,7]. diar_v0 không đổi (0,169; +4,3
  điểm, CI [−0,9; +9,9]).
- Mỗi cửa sổ thêm một lượt Nemotron (khoảng 0,1 s/phút audio trên GPU) và mỗi nhãn cục bộ vài lượt TitaNet; với
  video 30 phút vẫn dưới vài giây trên RTX 5070 Ti.
- Bộ test dài là phim khác nhau nối lại: chưa đo trường hợp một nhân vật quay lại sau nhiều cửa sổ không chồng
  nhau (chỉ nối được bằng embedding). Cần clip phim dài thật có nhãn để đo.
- Test: dubcore/tests/test_audio_speaker_link.py; test_adapters_audio_models.py::
  test_nemotron3_windows_link_same_speakers (venv nemo, clip hai người lặp ba lần, cửa sổ 40 s).
