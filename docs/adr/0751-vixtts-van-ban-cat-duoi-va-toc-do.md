# 0751. vixtts: nạp model, chuẩn hoá vinorm trong thư mục riêng, tách câu, cắt đuôi câu ngắn theo speed

- Trạng thái: chấp nhận (12/10/2026)
- Phạm vi: dubcore/dubcore/adapters/tts/vixtts.py, dubcore/tests/test_adapter_vixtts.py,
  configs/pipeline.yaml (presets.tts.vixtts)

## Bối cảnh

Kế hoạch (mục viXTTS của "Adapter dự kiến") chỉ ghi các tham số của `vixtts_demo.py`: `load_checkpoint`,
`get_conditioning_latents`, `inference(..., speed, enable_text_splitting=True)`, chuẩn hoá bằng vinorm 2.0.7, và
hạn chế "câu dưới 10 từ cho kết quả thất thường, có tiếng thừa ở cuối" mà demo xử lý bằng `calculate_keep_len`.
Đọc mã fork thinhlpg/TTS 0.1.1 và gói vinorm trong venv xtts:

1. `Xtts.eval()` của fork dựng lại GPT suy luận (`init_gpt_for_inference()` không truyền `kv_cache` của config)
   và trả `None` thay vì `self`; viết `model.to(dev).eval()` làm mất model (đã gặp khi chạy thật: nạp xong mà
   synthesize báo MODEL_NOT_LOADED).
2. `load_checkpoint` thiếu `vocab.json` thì lặng lẽ giữ tokenizer gốc của XTTS (không có tiếng Việt).
3. `vinorm.TTSnorm` ghi `input.txt`, `output.txt` vào chính thư mục gói trong venv (venv dùng chung, file là
   hardlink với cache uv); hai tiến trình chạy cùng lúc ghi đè nhau.
4. `normalize_vietnamese_text` của demo thay "AI" thành "Ây Ai" bằng `str.replace`, đổi cả chữ "HAI", "TRAI"...
5. Demo tách câu bằng `nltk.sent_tokenize` (cần tải dữ liệu punkt lúc chạy).

## Quyết định

- Nạp: kiểm đủ `config.json`, `model.pth`, `vocab.json` trong `checkpoint_dir` (thiếu thì MODEL_LOAD_FAILED);
  `load_checkpoint(config, checkpoint_dir, use_deepspeed=False, eval=True)` rồi `model.to(device)`, KHÔNG gọi
  `model.eval()`. `speakers_xtts.pth` có thì fork tự nạp.
- `device` nhận `auto` (mặc định: cuda nếu có, không thì cpu), `cuda`, `cuda:N`, `cpu`; giá trị khác báo
  INVALID_ADAPTER_PARAMS khi tạo adapter, `cuda` mà không có CUDA thì MODEL_LOAD_FAILED. `device: cpu` thì
  capabilities khai `needs_gpu=false`, `vram_gb=0`; tham số tuỳ chọn `cpu_threads` (≥ 1) giới hạn số luồng torch
  khi chạy CPU (docs/adr/0724). Tham số số sai kiểu báo INVALID_ADAPTER_PARAMS.
- vinorm: gọi chương trình `main -rule` của gói (đúng cờ của `TTSnorm(unknown=False, lower=False, rule=True)`
  như demo) trong thư mục tạm riêng có liên kết tới `Dict`, `Mapping`, `RegexRule` của gói, khoá bằng flock; ghép
  `#line#` thành câu kết thúc bằng dấu chấm như `TTSnorm`. Sau đó sửa dấu câu thừa như demo ("..", "!.", "?.",
  " .", " ,", bỏ nháy) nhưng không thay "AI". Trước vinorm vẫn qua `normalize_vi` dùng chung (luỹ đẳng).
  `use_vinorm: false` bỏ bước này (test không cần gói).
- Tách câu theo dấu `. ! ? …` (thay nltk), bỏ câu không có chữ; mỗi câu gọi `inference` riêng với
  `enable_text_splitting` theo YAML (fork tự chia tiếp câu quá dài).
- Câu dưới 10 từ cắt đuôi theo `calculate_keep_len` của demo (dưới 5 từ 15 000 mẫu/từ, 5–9 từ 13 000 mẫu/từ,
  cộng 2 000 mẫu mỗi dấu `. ! ? ,`), chia cho speed như kế hoạch yêu cầu; `trim_short_tail: false` tắt. Sau khi
  nối, lặng đầu và cuối dài hơn 0,2 s bị cắt.
- Latent giọng (`get_conditioning_latents` với `gpt_cond_len`, `gpt_cond_chunk_len`, `max_ref_len`,
  `sound_norm_refs` của config.json) nhớ theo (đường dẫn, cỡ, mtime) tối đa 64 mẫu; mẫu quá ngắn (mọi khung
  < 0,33 s bị bỏ) thì TTS_FAILED.
- Control: NONE và SPEED (speed_range 0,7–1,5 tự đặt; ngoài khoảng TTS_FAILED), TOTAL_DURATION/TOKENS báo
  DURATION_CONTROL_UNSUPPORTED. Không cần ref_text. seed đặt random, numpy, torch (cả CUDA) một lần đầu mỗi lần synthesize.

## Hệ quả

- Adapter dựa vào bố cục gói vinorm 2.0.7 (`main`, `lib/`, `Dict`, `Mapping`, `RegexRule`); đổi phiên bản phải
  chạy lại `test_real_vinorm_in_private_dir` trong venv xtts.
- Số đo thật: xem mục "Số đo" bên dưới.

## Số đo

Đo ngày 12/10/2026 trên RTX 5070 Ti (GPU dùng chung, chạy dưới `.cache/heavy.lock` và `.cache/gpu.lock`),
preset `vixtts` của configs/pipeline.yaml:

- Bộ kiểm thử chung trong venv xtts (`--adapter tts.vixtts`, profile gpu12): 86 passed, 2 skipped (không cần
  ref_text; không có tham số trỏ thẳng tới file checkpoint), 21 deselected. Nạp 17,3 s; đỉnh VRAM NVML 1602 MB,
  torch reserved 2050 MB (khai báo 4,0 GB). Toàn GPU khi chạy khâu tts thật: khoảng 2,4–2,5 GB.
- `test_real_vixtts_speed_and_seed` (GPU), `test_real_vinorm_in_private_dir` (venv xtts): đạt.
- Chạy khâu tts + mix thật trên cùng job đã dịch của f5tts_vi (profile gpu12, mức thời lượng 2 → regenerate với
  SPEED), CER bằng PhoWhisper-small:

| Clip | Số câu | Khâu tts (gồm nạp) | CER | Sai số thời lượng tương đối so với khe (trị tuyệt đối, trung bình) | Tràn khe (tổng) | Lần sinh |
|---|---|---|---|---|---|---|
| clip_30s_en (mẫu tiếng Anh) | 6 | 45,5 s | 9,2 % | 0,03 | 1 câu (0 s sau mix) | 9 |
| clip_30s_zh (mẫu tiếng Trung) | 9 | 40,2 s | 17,0 % | 0,18 | 3 câu, 1,76 s | 15 |
| 6 câu en, mẫu tiếng Việt vi_ref_6s, speed 1,0 | 6 | – | 16,1 % | 0,16 | – | 6 |

- Điểm yếu đo được: câu rất ngắn (3–5 từ, "Lợn mang bệnh này,", "Chiến sự nổ ra không lâu,") vẫn có tiếng thừa ở
  cuối dù đã cắt theo `calculate_keep_len` / speed (ngưỡng của demo là 0,54–0,63 s mỗi từ, dài gấp đôi tốc độ nói
  thật), làm câu tràn khe và tăng CER; giữ đúng quy tắc của kế hoạch, ghi lại để so ở benchmark.
