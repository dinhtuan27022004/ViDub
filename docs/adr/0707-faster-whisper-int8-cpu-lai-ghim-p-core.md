# 0707. Adapter asr.faster_whisper: ghim P-core khi chạy int8 trên CPU lai để chạy lại ra cùng kết quả

- Trạng thái: chấp nhận (12/10/2026)
- Phạm vi: dubcore/dubcore/adapters/asr/faster_whisper.py (profile cpu_debug: faster-whisper-small int8, CPU)

## Bối cảnh

Contract test `test_cli_runs_like_runner_and_is_idempotent[asr.faster_whisper]` (profile cpu_debug) lúc qua lúc
trượt trên máy dev: chạy khâu asr hai lần trên cùng job cho mốc câu lệch nhau 20–40 ms (ví dụ câu 6
25,52–28,66 rồi 25,50–28,62). Máy dev dùng Intel Core Ultra 7 265KF, CPU lai 8 P-core (CPU 0–7) + 12 E-core
(CPU 8–19). Đo ngày 12/10/2026, mỗi lần một tiến trình riêng, ghim bằng `taskset`, faster-whisper-small trên
vocals của clip_30s_en:

| Cấu hình | P-core (0–3 hoặc 4–7) | E-core (8–11 hoặc 12–15) |
|---|---|---|
| int8 (mặc định cpu_debug) | kết quả A | kết quả B (khác A) |
| int8 + `MKL_CBWR=AVX2` / `COMPATIBLE` | khác nhau | khác nhau |
| int8 + `CT2_FORCE_CPU_ISA=AVX2`, `MKL_ENABLE_INSTRUCTIONS=AVX2`, `CT2_USE_MKL=0` | khác nhau | khác nhau |
| float32 (có hay không `MKL_CBWR`) | giống hệt | giống hệt |
| căn mốc whisperx (torch fp32, có hay không oneDNN) | giống hệt | giống hệt |

Mỗi loại nhân tự nó cho kết quả tái lập được (P-core 0–3 và 4–7 giống nhau, hai lần chạy giống nhau). Không
ghim thì luồng CTranslate2 rơi lúc vào P-core lúc vào E-core tuỳ tải máy, nên kết quả int8 là hỗn hợp và đổi
theo lần chạy. Không biến môi trường nào của MKL/oneDNN/CTranslate2 làm int8 giống nhau giữa hai loại nhân.
float32 thì giống nhau nhưng chậm gấp đôi (5,0 s so với 2,7 s cho 30 s audio trên P-core) và trái quy ước
cpu_debug "faster-whisper-small int8".

## Quyết định

- Khi `device: cpu` và compute_type là kiểu nguyên (int8, int8_float32, int16, auto...), `load()` gọi
  `pin_to_performance_cores()` trước khi tạo WhisperModel: nếu có `/sys/devices/cpu_core/cpus` (Linux liệt kê
  P-core của CPU lai Intel ở đây), mọi luồng của tiến trình khâu chỉ còn chạy trên P-core nằm trong tập CPU
  đang được phép (giao với cpuset của container). Luồng tạo sau (CTranslate2, onnxruntime của VAD, OpenMP của
  torch khi căn mốc) kế thừa tập này. Ghi log INFO tập CPU đã ghim.
- Không đổi gì khi: không phải CPU lai (không có file), chạy GPU, compute_type số thực, tập được phép không
  có P-core nào, hoặc tiến trình vốn chỉ chạy trên P-core.
- Mỗi khâu là một tiến trình riêng (dubcore.run), nên việc ghim không ảnh hưởng khâu khác hay worker.

## Hệ quả

- Chạy lại khâu asr ở cpu_debug trên máy dev ra đúng job.json cũ (contract test idempotent qua ổn định).
- Trên CPU lai, khâu asr cpu_debug không dùng E-core: khi mọi P-core đều bận thì chạy chậm hơn một chút thay
  vì tràn sang E-core. Với cpu_threads 4 và 8 P-core thì không đáng kể.
- Máy không phải CPU lai (máy chủ, CI, Docker trên CPU thường) và profile GPU không bị ảnh hưởng.
