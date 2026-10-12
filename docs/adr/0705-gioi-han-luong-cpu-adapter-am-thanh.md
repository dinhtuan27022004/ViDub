# 0705. Tham số cpu_threads cho demucs, faster_whisper, whisperx_align, pyannote khi chạy CPU

- Trạng thái: chấp nhận (12/10/2026)
- Phạm vi: dubcore/dubcore/adapters/separate/demucs.py, dubcore/dubcore/adapters/asr/{faster_whisper,
  whisperx_align}.py, dubcore/dubcore/adapters/diarize/pyannote.py, configs/pipeline.yaml
  (profiles.cpu_debug.stages.separate, profiles.cpu_debug.stages.asr và khối con align)

## Bối cảnh

ADR 0724 đã thêm `cpu_threads` cho qwen25_hf, nllb200, mms_tts_vie: torch mặc định mở số luồng bằng số lõi (20
trên máy dev), và khi nhiều tiến trình cùng chạy CPU thì các luồng OpenMP chờ nhau. Bốn adapter âm thanh gặp đúng
chuyện đó. Đo trên máy dev ngày 12/10/2026 (load average khoảng 45), htdemucs tách clip_30s_en trên CPU, shifts 0,
segment 7: 69,7 giây với 20 luồng mặc định, 11,1 giây với 4 luồng. faster-whisper chạy bằng CTranslate2,
mặc định 4 luồng (`cpu_threads=0` của WhisperModel), không theo torch; whisperx_align và pyannote dùng torch.

## Quyết định

- Thêm tham số tuỳ chọn `cpu_threads` (số nguyên ≥ 1, mặc định không đặt) cho bốn adapter, kiểm lúc tạo adapter
  (sai thì INVALID_ADAPTER_PARAMS).
  - demucs, whisperx_align, pyannote: khi `device: cpu` và có `cpu_threads`, `load()` gọi
    `torch.set_num_threads(cpu_threads)` trước khi nạp model. Mỗi khâu là một tiến trình riêng nên không ảnh
    hưởng khâu khác; asr và align chung một tiến trình nhưng whisper (CTranslate2) có luồng riêng.
  - faster_whisper: truyền thẳng `WhisperModel(cpu_threads=...)` (không đặt thì 0 = mặc định của CTranslate2).
  - Trên GPU tham số không có tác dụng.
- Profile cpu_debug đặt `cpu_threads: 4` cho separate (htdemucs), asr (faster-whisper-small) và align, cùng mức
  với translate và tts của profile này (ADR 0724). Khối gốc (gpu12, gpu24) và oom_fallback chạy CPU
  (`diarize` device cpu, `asr.align` device cpu) không đặt: máy GPU chạy mỗi lúc một khâu GPU, dùng hết lõi
  cho khâu đang hạ bậc là hợp lý.
- Test model thật của bốn adapter chạy với `cpu_threads: 4`.

## Hệ quả

- Máy CPU riêng, không chạy song song có thể bỏ tham số ở cpu_debug để torch dùng hết lõi.
- Không đổi kết quả tách, chép lời, căn mốc hay tách người nói (chỉ đổi số luồng tính toán).
