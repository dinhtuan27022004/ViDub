# dubcore

Lõi pipeline lồng tiếng Việt của ViDub: bảy khâu `extract -> separate -> asr -> diarize -> translate -> tts ->
mix` trao đổi qua `job.json`; mỗi khâu gọi một adapter chọn bằng `configs/pipeline.yaml` và chạy trong một
tiến trình con `python -m dubcore.run` bằng python của venv thuộc adapter. Gói chỉ phụ thuộc numpy, soundfile,
pyyaml, jsonschema và không import torch, nên API (venv core) đọc được capabilities của mọi adapter.

Quy ước chung ở `docs/dev/conventions.md`; các quyết định lệch kế hoạch ở `docs/adr/0100`–`0108`.

## Cài đặt (máy dev)

```bash
source scripts/dev-env.sh
VIRTUAL_ENV=.venvs/core uv pip install -e dubcore      # mỗi venv adapter cũng cài -e dubcore
```

## Bố cục

| Module | Vai trò |
|---|---|
| `dubcore.core.interfaces` (bí danh `dubcore.types`) | Code khung: Stage, DurationControl, dataclass, Protocol adapter, AdapterBase/wrap_load, bảng mã lỗi và mã thoát, `stage_error()`; thêm `StageError`, `TaskProgress` |
| `dubcore.core.errors` | Re-export lỗi; `error_from_exit()` cho runner, `make_error()`, `exit_code_for()` |
| `dubcore.core.config` | `load_config()` (includes + `${VAR}`/`${VAR:-mặc định}`), `default_job_options()`, `default_paths()` |
| `dubcore.core.registry` (bí danh `dubcore.registry`) | `@register`, MANIFEST, `create`, `resolve_stage`, `stage_command`, `preview_command`, `describe_stage`, `caps_to_dict` |
| `dubcore.tts.duration` (bí danh `dubcore.duration`) | DurationController, DurationPolicy, Stretcher, `policy_from_options`, `duration_factor_range`, `supported_duration_modes` |
| `dubcore.core.audio_utils` (re-export ở `dubcore.audio`) | `speech_span`, `speech_bounds`, `trim_silence`, `estimate_speech_seconds`, `read_wav`, `write_wav`, `resample_wav`, `ensure_wav_format`, `cut_wav` |
| `dubcore.core.ffmpeg` | `run_ffmpeg`, `ffprobe_json`, `has_filter`, `atempo_filter` (lỗi -> FFMPEG_FAILED kèm stderr_tail) |
| `dubcore.core.jobfile` | job.json nguyên tử, khoá, id câu/nhân vật, đường dẫn chuẩn, kiểm schema |
| `dubcore.core.progress` | Kênh tiến độ JSON lines |
| `dubcore.core.stage_api` | Bảng điểm vào khâu/tác vụ/nghe thử, `run_segments`, `run_items`, `TaskOutcome` |
| `dubcore.core.run` (`python -m dubcore.run`) | CLI |
| `dubcore.core.selfcheck` | `python -m dubcore.run selfcheck` |

Thư mục `dubcore/audio`, `translate`, `tts`, `mix`, `adapters/*`, `bench` là của các khâu và adapter.

## Dòng lệnh

```bash
python -m dubcore.run <khâu> --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 [--preset f5tts_vi] [--adapter X] [--oom-level 1]
python -m dubcore.run synthesize|retranslate|shorten --job-dir ... --segments seg_00012,seg_00015 --profile gpu12
python -m dubcore.run address_suggest --job-dir ... --profile gpu12
python -m dubcore.run preview --task-file /data/voices/tmp/task_9w3c5h7e.json --profile gpu12 [--preset X]
python -m dubcore.run selfcheck --profile dev [tts.f5tts_vi ...] [--load] [--strict]
```

`--degrade` là tên khác của `--oom-level`. Profile mặc định: `--profile`, rồi `DUB_PROFILE`, rồi `gpu12`.
Runner dựng lệnh bằng `registry.stage_command(cfg, khâu_hoặc_tác_vụ, job_dir, profile, oom_level,
segments=..., job_options=job["options"])` hoặc `registry.preview_command(cfg, task_file, profile,
preset=task["adapter"])`.

Mã thoát: 0 xong; 10 GPU_OUT_OF_MEMORY (runner chạy lại một lần với `--oom-level 1`); 11 MODEL_LOAD_FAILED;
12 NO_SPEECH_DETECTED; 13 LANGUAGE_NOT_SUPPORTED; 14 FFMPEG_FAILED; 15 TTS_FAILED; 1 lỗi khác (STAGE_FAILED,
ADDRESS_MATRIX_NOT_APPROVED...); 2 sai cú pháp; 143 bị SIGTERM. Tiến trình chết không kịp ghi dòng error thì
runner gọi `errors.error_from_exit(stage, returncode)`.

Biến môi trường: `DUB_CONFIG`, `DUB_ROOT`, `DUB_DATA_DIR`, `DUB_VENVS_DIR`, `DUB_PROFILE`, `DUB_PROGRESS_FD`,
`DUB_LOG_LEVEL`, `DUB_JOB_SCHEMA`, `DUB_FFMPEG`, `DUB_VALIDATE_JOB=1` (kiểm job.json sau khâu),
`DUBCORE_FAKE_OOM=n` (giả lập OOM khi oom_level < n).

## Kênh tiến độ

Kênh là stdout gốc (dubcore.run làm `os.dup(1)` rồi `os.dup2(2, 1)`, nên mọi print của thư viện sang stderr),
hoặc fd kế thừa qua `--progress-fd N`. Mỗi dòng một JSON object có khoá `event`:

```json
{"event": "started", "stage": "tts", "command": "synthesize", "adapter": "f5tts_vi", "preset": "f5tts_vi", "profile": "gpu12", "oom_level": 0, "segments": ["seg_00012"], "pid": 123, "python": "..."}
{"event": "progress", "stage": "asr", "progress": 0.42, "message": "Đã nhận dạng 131/312 giây âm thanh"}
{"event": "metrics", "stage": "tts", "load_s": 12.3}
{"event": "segment_done", "segment_id": "seg_00012", "task_id": "task_k2p9x4mz", "duration": 2.61}
{"event": "segment_failed", "segment_id": "seg_00040", "task_id": "...", "error": {"code": "TTS_FAILED", "message": "...", "details": {"adapter_code": "REF_TEXT_REQUIRED", "segment_id": "seg_00040"}}}
{"event": "task_done", "task_id": "task_9w3c5h7e", "duration": 2.41}
{"event": "done", "stage": "asr", "command": "asr", "adapter": "faster_whisper", "preset": "faster_whisper", "elapsed_sec": 149.0, "torch_reserved_peak_mb": 5120}
{"event": "error", "stage": "tts", "command": "tts", "code": "TTS_FAILED", "message": "...", "details": {"adapter_code": "REF_TEXT_REQUIRED", "adapter": "f5tts_vi"}, "exit_code": 15}
```

Runner đọc bằng `progress.parse_event(line)` và `progress.event_error(event)`; tự gộp còn tối đa 2 sự kiện
mỗi giây. Thư viện trong khâu gửi số đo bằng `progress.emit_metrics(load_s=...)`.

## Viết một khâu, tác vụ lẻ, nghe thử

```python
# dubcore/audio/extract.py (tương tự separate, asr, diarize); dubcore/translate, tts, mix export hàm run
def run(job_dir: Path, cfg: dict, progress: ProgressFn) -> None: ...

# dubcore/translate/__init__.py
def run_task(task: str, job_dir: Path, cfg: dict, segment_ids: list[str], progress: TaskProgress): ...
#   task: retranslate | shorten | address_suggest (address_suggest: segment_ids rỗng)
# dubcore/tts/__init__.py
def run_task(task: str, job_dir: Path, cfg: dict, segment_ids: list[str], progress: TaskProgress): ...
#   task: synthesize
def run_preview(task_file: Path, cfg: dict, progress: TaskProgress): ...
```

- `cfg`: `stage`, `command`, `profile`, `device`, `degrade`/`oom_level`, `adapter`, `preset`, `job_dir`, `run`
  (run_no, from_stage, only_stale, keep_manual_edits), `options` (đã điền mặc định), `stages[<khâu>]` (khối
  đã gộp: adapter, params, seed, duration, timeout_s, bước con), `stages_default[<khâu>]`, `paths` (data_dir,
  jobs_dir, voices_dir, models_dir), `models_dir`, `config_path`; tác vụ lẻ thêm `task_params`, `segments`;
  nghe thử thêm `task_file`.
- Tạo adapter: `registry.create_from_config(stage, cfg["stages"][stage])`, rồi `load()` một lần (lỗi nạp qua
  `wrap_load` thành MODEL_LOAD_FAILED), `unload()` khi xong.
- Tác vụ lẻ dùng `stage_api.run_segments(task, segment_ids, fn, progress, cfg["task_params"])`: báo
  `segment_done`/`segment_failed` từng câu, câu lỗi không làm hỏng cả lô, OOM dừng cả lô. Nghe thử dùng
  `stage_api.run_items(items, fn, progress)`.
- Lỗi đã phân loại: `raise StageError("ADDRESS_MATRIX_NOT_APPROVED", "...", {"version": 3})`; lỗi của adapter:
  `raise AdapterError("REF_TEXT_REQUIRED", "...")` (mã phải có trong ADAPTER_TO_STAGE).

## job.json

```python
from dubcore.core import jobfile
job = jobfile.load(job_dir)                         # JobFileError nếu thiếu/hỏng; validate=True để kiểm schema
with jobfile.edit(job_dir) as job:                  # khoá + đọc + ghi nguyên tử khi khối with xong
    job["background"] = jobfile.BACKGROUND
jobfile.update_segments(job_dir, {"seg_00012": {"vi": "...", "flags": {"address_mismatch": False}}})
jobfile.seg_id(12) == "seg_00012"; jobfile.seg_idx("seg_00012") == 12
jobfile.speaker_label("spk_0") == "SPK_0"; jobfile.tts_rel(12) == "tts/12.wav"
jobfile.validation_errors(job)                      # [{"field": "segments[3].start", "issue": "..."}]
```

Trong file, câu dùng `"id": 12`, nhân vật khoá bằng `SPK_n`, cờ nằm trong khối `flags`, mọi đường dẫn tương
đối với thư mục job (`input/source.mp4`, `stems/bgm.wav`, `refs/SPK_0.wav`, `tts/12.wav`, `output/r1/...`).
Schema: `schemas/job.schema.json`; fixture: `schemas/fixtures/job_7k2m9qxa*.json`.

## Kiểm thử

```bash
source scripts/dev-env.sh && cd dubcore && pytest -q && ruff check .
```

Fixture dùng chung ở `tests/conftest.py`: `pipeline_cfg`, `live_cfg`, `load_fixture`, `make_job_dir`, `tone`,
`registry_sandbox`, `run_cli`, `fast_tmp_path`, `require_ffmpeg`, `require_venv`, `require_model`. Test cần
model thật đánh dấu `@pytest.mark.model` và bỏ qua khi thiếu venv hoặc model.
