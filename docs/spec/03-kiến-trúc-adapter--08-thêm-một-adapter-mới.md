## Kiến trúc adapter

### Thêm một adapter mới

1. **Kiểm chứng thư viện.** Đọc mã nguồn và model card ở đúng phiên bản sẽ ghim.▶Chi tiếtGhi tên hàm, tham số, sample rate, chỗ print ra stdout, chỗ tự tải model.Ghi giấy phép, gated hay không, danh sách file, cách chuẩn hoá văn bản lúc huấn luyện.Lưu vào docs/adapters.md kèm dòng mã nguồn; chưa chắc thì ghi "chưa kiểm chứng".
2. **Chọn venv.** Dùng lại venv sẵn có nếu phụ thuộc không xung đột.▶Chi tiếtThử bằng uv pip install --dry-run.Xung đột thì tạo requirements/<venv>.in có ghim phiên bản (ví dụ f5-tts==1.1.22), khoá bằng uv pip compile ra .lock.Thêm venv vào mục envs của YAML và vào scripts/make_env.sh.
3. **Viết adapter.** Tạo dubcore/adapters/<stage>/<name>.py theo khuôn AdapterBase.▶Chi tiếtGắn @register(stage, name, venv=...).__init__ chỉ lưu tham số và dựng capabilities; thư viện nặng chỉ import trong load(), gọi qua self.wrap_load để lỗi nạp thành MODEL_LOAD_FAILED.Hàm chính trả đúng dataclass chung; lỗi ném AdapterError có mã, mã mới thêm vào ADAPTER_TO_STAGE (cả nhóm duyệt).Chuẩn hoá văn bản đúng như lúc model được huấn luyện, cho cả văn bản mẫu và văn bản sinh.
4. **Đăng ký.** Thêm dòng "khâu.tên" -> module vào MANIFEST trong registry.py.▶Chi tiếtAdapter thử nghiệm ngoài cây thư mục thì khai báo khoá module trong YAML.
5. **Thêm preset và model.** Khai preset trong configs/pipeline.yaml và tải model về /data/models.▶Chi tiếtPreset gồm params, oom_fallback, timeout_s; thêm khối duration nếu tốc độ nói tự nhiên khác mặc định.Thêm model vào scripts/fetch_models.py, ghi repo, revision, sha256 vào configs/models.lock.yaml.params chỉ chứa đường dẫn cục bộ, không có repo_id (canon mục 18).
6. **Chạy kiểm thử.** Qua hết selfcheck và contract test trong đúng venv.▶Chi tiếtenvs/<venv>/bin/python -m dubcore.selfcheck <stage>.<name>envs/<venv>/bin/python -m pytest tests/contract -k "<stage> and <name>"Gồm cả phép thử kênh tiến độ (mọi dòng là JSON) và phép thử mã lỗi.
7. **Chạy benchmark.** Dùng CLI chung bench run, score, report (canon mục 18).▶Chi tiếtpython -m dubcore.bench run --suite tts --presets <name>, rồi score và report.Kết quả ở /data/eval/runs/{run_id}/: CER/WER, SECS, UTMOS, lệch thời lượng, tràn khe, total_speedup, RTF, thời gian nạp, đỉnh VRAM.Cập nhật vram_gb, đặt vram_measured=True, hiệu chỉnh duration.sec_per_syllable từ chiến lược none.
8. **Mở PR.** Kèm kết quả contract test, bảng benchmark và giấy phép.▶Chi tiếtKhoá hệ thống có dạng <preset>_m<mức>.Bộ MOS chính đã chốt 6 hệ thống; adapter mới chỉ vào bảng benchmark và so A/B, muốn thay thì cả nhóm duyệt.
9. **Bật trong pipeline.** Đổi model chỉ bằng cấu hình, không sửa code khâu.▶Chi tiếtDùng --preset <name>, options.tts.adapter hoặc options.translation.adapter (canon mục 19), hoặc sửa stages.<stage>.adapter.GET /system/capabilities tự cập nhật; venv chưa dựng thì adapter hiện available=false.

Cây thư mục dubcore

```
dubcore/                                   # repo lõi; cài -e vào MỌI venv
  pyproject.toml                          # lõi nhẹ: pyyaml, numpy, soundfile, jsonschema
  configs/
    pipeline.yaml                         # envs, stages, presets, profiles, bench
    presets.ckpt.yaml                     # preset checkpoint indextts25_vi_s<step>, do scripts/register_ckpt.py sinh (GĐ2)
    models.lock.yaml                      # repo HF, revision, sha256 của mọi model trong /data/models
    job.schema.json                       # hợp đồng job.json (chốt ở đầu GĐ1)
  requirements/                           # mỗi venv một cặp .in/.lock (uv pip compile)
    core.in/.lock  llm.in/.lock  gguf.in/.lock          (core.in có thêm nvidia-ml-py cho runner)
    demucs.in/.lock  speech.in/.lock
    f5tts.in/.lock  xtts.in/.lock                       (f5tts.in ghim f5-tts==1.1.22)
  third_party/
    index-tts/                            # submodule ghim d9e41aa; venv indextts dựng bằng uv sync
    vixtts-TTS/                           # submodule thinhlpg/TTS ghim commit của tag 0.1.1
  scripts/
    make_env.sh                           # uv venv + uv pip install + selfcheck
    fetch_models.py                       # tải trước mọi model vào /data/models, ghi sha256; cần HF_TOKEN cho pyannote
    register_ckpt.py                      # đăng ký checkpoint thành preset, chạy bench smoke rồi gate
  src/dubcore/
    types.py                              # dataclass, Protocol, AdapterBase, bảng mã lỗi và mã thoát (cả nhóm duyệt ở đầu GĐ1)
    registry.py                           # @register, MANIFEST, create, load_config, resolve_stage, stage_command, describe_stage
    run.py                                # python -m dubcore.run <khâu|synthesize|retranslate>: dup kênh tiến độ, gọi khâu, stage_error -> mã thoát
    runner.py                             # phía Celery: Popen, đọc kênh tiến độ, đo VRAM bằng NVML, timeout, OOM hạ bậc, huỷ
    jobio.py                              # đọc/ghi job.json nguyên tử, kiểm schema
    selfcheck.py                          # import, load, chạy 1 mẫu cho từng adapter
    audio.py                              # speech_span, trim_silence, estimate_speech_seconds; dùng chung với metric
    duration.py                           # DurationController, Stretcher, policy_from_options, duration_factor_range
    text/vi_normalize.py                  # NFC, đọc số/ngày/ký hiệu thành chữ; cùng hàm cho dữ liệu huấn luyện
    stages/
      extract.py  translate.py  mix.py
      separate.py  asr.py  diarize.py     (diarize cắt refs và ghi ref.text)
      tts.py                              (synthesize, gom tác vụ lẻ, ghi too_long và tts_adapter)
    adapters/
      extract/ffmpeg_extract.py
      separate/demucs.py
      asr/faster_whisper.py
      asr/whisperx_align.py
      diarize/pyannote.py
      diarize/single_speaker.py
      translate/qwen25_hf.py  qwen25_gguf.py  nllb200.py  prompts/
      tts/indextts.py                     (3 lớp: indextts2_vi, indextts25_base, indextts25_vi)
      tts/f5tts_vi.py  tts/vixtts.py  tts/mms_tts_vie.py
      mix/ffmpeg_mix.py
    bench/
      __main__.py                         # python -m dubcore.bench run|score|report --suite --presets
      run_bench.py  report.py             (xuất bảng baseline cuối GĐ1)
      tts_metrics.py                      # CER/WER (PhoWhisper), SECS, UTMOS, lệch thời lượng qua audio.speech_span
      asr_metrics.py                      # WER/CER, DER
      mt_metrics.py                       # BLEU/chrF, COMET, tỉ lệ vượt vi_max_chars
  tests/
    unit/test_registry.py  unit/test_errors.py  unit/test_duration.py  unit/test_audio.py   # không GPU, chạy CI
    contract/test_common.py  test_subprocess.py
    contract/test_extract.py  test_translate.py  test_mix.py
    contract/test_separate.py  test_asr.py  test_diarize.py
    contract/test_tts.py
    fixtures/en_5s.wav  zh_5s.wav  vi_ref_6s.wav  music_only.wav  fr_5s.wav  silence_pad.wav  job_min/job.json
  envs/                                   # KHÔNG commit; dựng bằng scripts/make_env.sh
    core/ demucs/ speech/ llm/ gguf/ f5tts/ indextts/ xtts/
```

Kiến trúc hệ thống dựng từ cây thư mụcdùng ở mọi lớp

Mũi tên chỉ chiều phụ thuộc: lớp trên gọi lớp dưới. Đường dẫn `web/` và `server/` lấy từ cây monorepo; mọi đường dẫn còn lại (`src/dubcore/`, `configs/`, `scripts/`, `requirements/`, `tests/`, `envs/`, `third_party/`) tính từ gốc repo dubcore, riêng `/data/models` là thư mục trên máy chạy.

1Giao diện webChạy trong trình duyệt của người dùng

`web/src/pages/`

Các trang người dùng, khu quản trị và trang chấm điểm công khai

`web/src/api/`

Client gọi API, kiểu dữ liệu sinh từ OpenAPI

`web/src/hooks/useJobEvents.ts`

Nhận tiến độ từng khâu qua SSE, hỏi lại mỗi 3 giây khi mất kết nối

Gửi video và lệnh sửa, nhận tiến độ và kết quả

2API FastAPIChạy trên CPU, không có torch, không nạp model

`server/app/main.py`

Điểm vào FastAPI, xác thực, định dạng lỗi chung

`server/app/routers/`

jobs, segments, speakers, voices, tts, eval, outputs, events, system, internal

`server/app/core/orchestrator.py`

Nơi duy nhất đổi trạng thái job, chọn khâu kế tiếp, xếp lượt

Đẩy một khâu vào hàng đợi, không chờ trong request

3Worker Celery và runnerWorker GPU chạy mỗi lúc một khâu; extract và mix chạy ở worker CPU, cùng một runner

`server/app/worker/celery_app.py`

Ba hàng đợi cpu, gpu, gpu_interactive

`server/app/worker/tasks.py`

Task run_stage nhận một khâu, kiểm khâu còn chờ và job chưa bị huỷ rồi giao cho runner

`src/dubcore/runner.py`

Chạy ở venv core: mở tiến trình con, đọc kênh tiến độ, đo VRAM bằng NVML, timeout, hết VRAM thì hạ bậc, huỷ job

`server/app/core/events.py`

Ghi sự kiện tiến độ vào Redis Stream để API đẩy qua SSE lên web

Gọi `python -m dubcore.run <khâu>` bằng python của venv mà adapter khai báo

4Lõi pipeline dubcoreChạy được không cần web, dùng chung cho notebook và bench

`src/dubcore/run.py`

Điểm vào dòng lệnh, chạy một khâu, đổi lỗi của khâu thành mã thoát

`src/dubcore/registry.py`

Tên adapter sang khâu, module, venv và khả năng của adapter

`configs/pipeline.yaml`

Chọn adapter mặc định cho từng khâu, trỏ tới python của từng venv, tham số dùng chung

`src/dubcore/jobio.py`

Đọc ghi `job.json` nguyên tử, kiểm theo schema; đây là dữ liệu chung của một job

Chạy đúng một khâu có tên trong lệnh, lấy tham số từ cấu hình

5Bảy khâuMỗi khâu đọc ghi cùng một `job.json`

`src/dubcore/stages/`

extract.pyseparate.pyasr.pydiarize.pytranslate.pytts.pymix.py

Khâu lo phần việc chung của bước đó, còn model nào chạy thì do adapter quyết.

Registry trả về một adapter cho khâu đang chạy

6Adapter của từng khâuThư mục `src/dubcore/adapters/`; mỗi adapter khai báo venv của nó, chạy bằng python của một venv trong `envs/` (8 venv gom theo xung đột thư viện)

Lấy âm thanh từ video, tách giọng khỏi nhạc nền

extract/ffmpeg_extract.pyseparate/demucs.py

Nghe ra chữ và mốc thời gian, chia câu theo nhân vật

asr/faster_whisper.pyasr/whisperx_align.pydiarize/pyannote.pydiarize/single_speaker.py

Dịch sang tiếng Việt

translate/qwen25_hf.pytranslate/qwen25_gguf.pytranslate/nllb200.py

Đọc câu tiếng Việt bằng giọng nhân vật, nơi đặt model fine-tune

tts/indextts.pytts/f5tts_vi.pytts/vixtts.pytts/mms_tts_vie.py

Ghép giọng mới với nhạc nền thành video

mix/ffmpeg_mix.py

Nạp trọng số đã tải sẵn, không gọi mạng khi chạy job

7Model trên đĩaTải trước một lần, ghim phiên bản

`/data/models`

Thư mục chứa mọi trọng số, chia sẻ cho mọi venv

`configs/models.lock.yaml`

Khoá nguồn, revision và sha256 của từng model

`scripts/fetch_models.py`

Tải trước vào `/data/models` và ghi sha256 trước khi chạy job đầu tiên

Cột phụ, dùng ở mọi lớp

Dùng chung cho mọi khâu `src/dubcore/`

- `types.py`
- `duration.py`
- `audio.py`
- `text/vi_normalize.py`

Kiểu dữ liệu và mã lỗi, lớp điều khiển thời lượng, đo khoảng có tiếng, chuẩn hoá chữ tiếng Việt

Đo đạc `src/dubcore/bench/`

- `__main__.py`
- `tts_metrics.py`
- `asr_metrics.py`
- `mt_metrics.py`

Cùng một lệnh chạy lại bộ mẫu cho mọi adapter, xuất bảng so sánh

Kiểm thử

- `tests/unit/`
- `tests/contract/`
- `tests/contract/test_tts.py`
- `tests/fixtures/`

Test không cần GPU chạy ở CI; test hợp đồng bắt mọi adapter cùng khâu qua một bộ kiểm giống nhau

Môi trường

- `requirements/core.in`
- `requirements/f5tts.in`
- `scripts/make_env.sh`
- `third_party/index-tts/`
- `third_party/vixtts-TTS/`

`envs/`

core/demucs/speech/llm/gguf/f5tts/indextts/xtts/

Mỗi venv một cặp tệp `.in` và `.lock` ghim phiên bản, submodule ghim đúng commit; 8 venv trong `envs/` dựng bằng `make_env.sh` nên không commit

**Một yêu cầu đi theo chiều mũi tên:** người dùng tải video lên ở lớp 1, API tạo job và orchestrator đẩy khâu đầu tiên vào hàng đợi; runner mở tiến trình con chạy đúng khâu đó qua lõi dubcore, khâu nhờ adapter chạy model, tiến độ đi ngược lên để web vẽ thanh tiến độ, và khâu xong thì orchestrator đẩy khâu kế tiếp. Adapter chạy trong venv riêng theo nhóm vì thư viện model ghim phiên bản torch, transformers và Python lệch nhau (index-tts ghim transformers 4.52.1, viXTTS cần Python 3.10), cài chung thì xung đột; adapter hợp nhau thì dùng chung venv, cả hệ thống có 8 venv.

