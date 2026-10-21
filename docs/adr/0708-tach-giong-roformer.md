# 0708. Khâu separate mặc định dùng BS-RoFormer (adapter separate.roformer) thay Demucs htdemucs_ft

- Trạng thái: chấp nhận (15/10/2026; model mặc định đổi từ Mel-Band RoFormer sang BS-RoFormer theo quyết định của
  người dùng cùng ngày, xem mục Quyết định)
- Phạm vi: dubcore/dubcore/adapters/separate/roformer.py (mới), dubcore/dubcore/core/registry.py (MANIFEST),
  third_party/msst-roformer (mới), envs/demucs/requirements.in và requirements.txt, scripts/build_envs.sh,
  models.lock.yaml (roformer-mel-kim, roformer-bs-viperx), configs/pipeline.yaml (stages.separate,
  profiles.cpu_debug), docker/worker-gpu.Dockerfile.dockerignore, test trong dubcore/tests
- Liên quan: docs/adr/0700 (adapter separate.demucs, xử lý theo khối, bgm = gốc - vocals), 0705 (cpu_threads),
  0996 (làm sạch mẫu giọng), 0997 (giữ tiếng gốc cho câu không lời)

## Bối cảnh

Kế hoạch chọn Demucs 4 htdemucs_ft. Đây là model tách **nhạc** (huấn luyện trên bài hát MUSDB18), không phải
model tách **thoại phim** (thoại + nhạc + hiệu ứng). Stem vocals đi vào ASR, diarize, mẫu giọng clone và câu giữ
tiếng gốc; bgm = gốc - vocals đi vào mix, nên lời bị bỏ sót nằm lại dưới giọng Việt. README Demucs ghi thư viện
không còn bảo trì tích cực. Bảng của MSST (bộ Multisong) cho htdemucs_ft SDR vocals 8,38 dB, các model RoFormer
10,9-11,0 dB.

## Đo đạc

Bộ thử tổng hợp có đáp án: 40 câu FLEURS validation (20 en_us, 20 cmn_hans_cn, 3-9,5 s, 16 kHz đổi lên 44,1 kHz)
trộn vào nền thật lấy từ những đoạn phim không có lời thoại (48 cửa sổ 6 s của Tears of Steel, phim 21 phút
tiếng Anh của job_02b7hdb9 và trailer Avengers), mỗi mẫu 12 s, SNR lời/nền -5, 0, 5, 10 dB, một nửa có vang
phòng (RT60 0,25-0,7 s, tỉ lệ trực tiếp/vang 4-12 dB). WER/CER bằng faster-whisper large-v3 trên từng câu đã
tách; SECS là cosine ECAPA với câu sạch; UTMOS là utmos22_strong. Mọi model dùng bgm = gốc - lời. GPU dùng chung
với dịch vụ khác, nên RTF chỉ để so tương đối.

| Model | SDR lời (dB) | WER en (%) | CER zh (%) | SECS | UTMOS | RTF | VRAM đỉnh (GB) |
|---|---|---|---|---|---|---|---|
| Câu sạch (trần) | - | 2,7 | 4,2 | 1,000 | 2,70 | - | - |
| Không tách (bản trộn) | 0,2 | 12,5 | 13,6 | 0,834 | 1,48 | - | - |
| htdemucs_ft (cũ) | 12,31 | 10,4 | 13,8 | 0,815 | 2,16 | 0,17 | 1,0 |
| htdemucs | 11,75 | 13,4 | 12,7 | 0,825 | 2,13 | 0,06 | 0,5 |
| **Mel-Band RoFormer (Kim)** | **13,86** | **8,6** | **9,9** | 0,832 | 2,55 | **0,04** | 2,9-3,9 |
| BS-RoFormer (viperx 1297) | 14,87 | 9,8 | 11,1 | 0,838 | 2,52 | 0,08 | 2,8-3,5 |
| Trung bình BS + Mel | 14,63 | 9,1 | 11,2 | 0,845 | 2,56 | 0,12 | 3,9 |
| BandIt Plus (DnR v2) | 13,33 | 11,7 | 15,4 | 0,783 | 2,63 | 0,08 | 0,9-2,0 |
| Bandit v2 multi (DnR v3) | 13,24 | 12,8 | 13,2 | 0,773 | 2,54 | 0,07 | 2,4 |
| Bandit v2 eng (DnR v3) | 12,63 | 15,6 | 13,5 | 0,775 | 2,54 | 0,07 | 2,4 |

So với htdemucs_ft, theo cặp trên cùng 40 mẫu (khoảng tin cậy 95 % bằng bootstrap):

- Mel-Band RoFormer: SDR lời +1,55 dB [+0,97; +2,09], tốt hơn ở 36/40 mẫu; lỗi ASR -2,8 điểm [-5,5; -0,3];
  UTMOS +0,39. Ở mẫu khó nhất (SNR -5 dB) SDR 11,1 so với 8,4.
- BS-RoFormer: SDR lời +2,56 dB [+1,97; +3,15], 38/40 mẫu; lỗi ASR -1,6 điểm [-4,3; +0,9] (chưa chắc).
- Bandit v2 multi: +0,93 dB, lỗi ASR +0,9 điểm; BandIt Plus: +1,02 dB, lỗi ASR +1,5 điểm.
- htdemucs (bản hạ bậc OOM) cho WER tiếng Anh 13,4 %, kém cả chạy ASR thẳng trên bản trộn (12,5 %).

Clip phim thật (trailer Avengers, VisionQuest, 4 phút phim Spider-Man, Tears of Steel, 4 phút phim hoạt hình có
hát, 60 s phim tiếng Trung) không có đáp án. Whisper chạy trên bgm gần như không nhận ra từ nào của lời gốc với
mọi model chạy đúng (0-3,8 %), nên phép đo "lời lọt vào nhạc nền" không phân biệt được các model; UTMOS của stem
lời trên phim thật thấp và sát nhau (1,49-1,67). Stem của mọi model trên các clip này nằm ở
`.cache/sepbench/out/<model>/` (không commit) để nghe so sánh.

Ghi nhận thêm:

- Lần đo đầu với vang phòng tổng hợp quá ướt (tỉ lệ trực tiếp/vang khoảng -30 dB), BandIt Plus trả về gần như im
  lặng ở 13/40 mẫu, đúng các mẫu có vang: model CASS học trên giọng đọc khô coi thoại vang là hiệu ứng. Với vang
  thực tế (4-12 dB) lỗi này không còn. Bảng trên dùng bộ vang thực tế.
- Checkpoint Bandit v2 `cmn` trên Zenodo xếp stem khác `eng`/`multi`: lời nằm ở đầu ra thứ ba (nhãn `sfx` theo
  cấu hình DnR của MSST), đầu ra `speech` gần như im lặng (tương quan với lời gốc 0,005; đầu ra `sfx` 0,918).
  Lấy đúng đầu ra đó thì vẫn kém: SDR lời 7,46 dB (tiếng Trung 8,59 dB), CER tiếng Trung 26,5 %, thấp hơn
  htdemucs_ft 4,85 dB và chỉ hơn ở 6/40 mẫu; trên phim thật Whisper còn nhận ra 48-100 % từ của lời gốc trong
  bgm ở 5/6 clip. Checkpoint này không dùng được ở dạng phát hành.

## Quyết định

- Thêm adapter `separate.roformer` (venv `demucs`, nay là venv tách nguồn). Model mặc định
  `bs_roformer_viperx_1297`: SDR lời cao nhất (+2,56 dB so với htdemucs_ft, tốt hơn ở 38/40 mẫu, cả ở mẫu khó
  SNR -5 dB), RTF 0,08. Người dùng chọn model tốt nhất về độ sạch (15/10/2026) và để việc tinh chỉnh tự đánh giá
  sau. Lưu ý: trọng số không ghi giấy phép (bản phát hành công khai của UVR, TRvlvr/model_repo); cần làm rõ trước
  khi phát hành thương mại.
- `mel_band_roformer_kim` chọn được qua `params.model` (models.lock: `priority: optional`): lỗi ASR thấp nhất
  (chênh với BS-RoFormer nằm trong sai số của bộ thử), nhanh gấp đôi, trọng số MIT. Đây là phương án thay thế khi
  cần giấy phép rõ ràng hoặc cần tốc độ.
- Không gộp hai model: SDR không hơn BS-RoFormer một mình, thời gian gấp 1,5-2 lần.
- Không dùng model tách thoại phim (CASS) BandIt Plus / Bandit v2 lúc này: kém RoFormer ở mọi chỉ số trên bộ thử,
  lỗi ASR không tốt hơn htdemucs_ft; Bandit v2 có giấy phép CC BY-SA 4.0.
- Mã model: chép `models/bs_roformer/{attend,bs_roformer,mel_band_roformer}.py` của
  ZFTurbo/Music-Source-Separation-Training (MIT) commit 84b1eac vào `third_party/msst-roformer` thành gói
  `msst_roformer`, chỉ đổi import của Attend sang tương đối; `build_envs.sh demucs` cài không editable như ADR 0400.
  Venv thêm rotary-embedding-torch 0.3.5, beartype 0.14.1, einops 0.8.2, librosa 0.11.0 (librosa chỉ để dựng bộ
  lọc mel); khoá mới chỉ thêm gói, không đổi phiên bản gói cũ.
- Suy luận theo đúng `demix` (chế độ generic) của MSST: đoạn `audio.chunk_size` (8 s), bước
  chunk_size / num_overlap, cửa sổ dốc 1/10 đoạn, đệm phản xạ hai đầu, autocast float16 trên GPU; adapter chạy
  trên từng khối 120 s có ngữ cảnh 4 s và trộn chéo 1 s (dùng lại `block_plan`, `fade_weights` của
  separate.demucs) để RAM không tăng theo độ dài phim. Khác MSST: đoạn đầu và cuối không dốc vào/ra (MSST chỉ bỏ dốc
  khi cả lô là đoạn đầu hoặc cuối), có tác dụng khi audio ngắn hơn hai lần phần đệm. `num_overlap` nhận 2..8
  (1 làm tổng trọng số ở chỗ nối bằng 0).
- Kiểm khớp với MSST (cùng model): BS-RoFormer 64,6 dB trên mẫu 12 s và 31,4 dB trên trailer 146 s, Mel-Band
  RoFormer 64,7 và 34,8 dB (chênh ở chỗ nối khối, không nghe thấy); vocals + bgm dựng lại gốc trên 60 dB; VRAM đỉnh
  2,73 GB (BS) và 2,85 GB (Mel) với batch 4 trên GPU máy dev. Khai báo
  `vram_gb` 4,0.
- YAML cấu hình của MSST có thẻ `!!python/tuple`: đọc bằng `yaml.SafeLoader` thêm đúng thẻ đó, không dùng
  loader không an toàn. Checkpoint nạp bằng `torch.load(weights_only=True)`.
- `configs/pipeline.yaml`: `stages.separate` mặc định `roformer` model `bs_roformer_viperx_1297` (num_overlap 2,
  batch 2, fp16); `oom_fallback`
  đổi hẳn sang `demucs` htdemucs segment 5 shifts 0 (0,5 GB VRAM); profile `cpu_debug` dùng `demucs` htdemucs trên
  CPU vì RoFormer trên CPU chậm hơn thời gian thực khoảng 3-5 lần.

## Hệ quả

- Job mới tách bằng BS-RoFormer; job cũ giữ stem cũ tới khi chạy lại từ khâu separate. Mẫu giọng điều kiện
  hoá (ADR 0996) có khoá cache gồm cỡ và mtime của vocals nên tự làm lại.
- Trọng số mới 610 MB (`scripts/fetch_models.py` mục `roformer-bs-viperx`); Mel-Band RoFormer 871 MB chỉ tải khi
  chọn `--priority optional`.
- Giới hạn của phép đo: lời FLEURS là giọng đọc 16 kHz, vang tổng hợp, 40 câu (chênh dưới khoảng 2 điểm WER chưa
  chắc chắn); chưa đo tiếng không lời (hét, cười), giọng hát trong nhạc phim và lời chồng nhau.
- Chưa tinh chỉnh model; người dùng sẽ tự đánh giá việc này sau. Chỉ nên làm khi đo được một lỗi cụ thể còn
  lại (ví dụ tiếng hét bị đẩy vào nền), với dữ liệu trộn kiểu DnR v3 cộng nền phim thật; tinh chỉnh đầy đủ cần
  GPU 24-80 GB, máy dev chỉ đủ cho LoRA.
