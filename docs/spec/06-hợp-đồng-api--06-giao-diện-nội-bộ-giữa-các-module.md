## Hợp đồng API

### Giao diện nội bộ giữa các module

Mỗi khâu chạy trong một tiến trình con bằng python của venv thuộc adapter. Ba người chỉ cần giữ đúng các hàm và lệnh dưới đây là ghép được với nhau.

##### ▸ <venv>/bin/python -m dubcore.run <stage> --job-dir /data/jobs/{job_id} --profile gpu12 [--preset <tên>] [--degrade 1]

Đầu vào

```
<stage> là extract, separate, asr, diarize, translate, tts hoặc mix. Runner chọn adapter cho khâu theo thứ tự sau. Khâu tts lấy options.tts.adapter, khâu translate lấy options.translation.adapter của job. Không có thì lấy stages.<stage>.adapter trong configs/pipeline.yaml sau khi áp profile. diarize.enabled=false thì dùng adapter single_speaker. Adapter khác mặc định được truyền bằng --preset <tên adapter> (khối presets.<stage>.<tên> trong configs/pipeline.yaml). Runner gọi dubcore.core.registry.get_spec(stage, name) để biết venv của adapter, rồi chạy lệnh bằng python của venv đó (venv dựng bằng uv, khai báo ở mục envs của cấu hình). Ví dụ:
envs/speech/bin/python -m dubcore.run asr --job-dir /data/jobs/job_7k2m9qxa --profile gpu12
envs/f5tts/bin/python -m dubcore.run tts --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 --preset f5tts_vi
envs/gguf/bin/python -m dubcore.run translate --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 --preset qwen25_gguf
Worker gpu (-Q gpu_interactive,gpu) chạy separate, asr, diarize, translate, tts. Worker cpu chạy extract và mix bằng python của venv core, cùng một lệnh để huỷ bằng kill như nhau. Trước khi gọi, runner xuất CSDL ra job.json (áp các sửa đổi của người dùng) và ghi khối run:
{
  "run": {
    "run_no": 2,
    "from_stage": "tts",
    "only_stale": true,
    "keep_manual_edits": true
  }
}
Profile: gpu12 (mặc định), gpu24, dev (adapter mock chạy CPU). --degrade 1 do runner thêm khi chạy lại sau OOM, áp khối oom_fallback của adapter.
```

Đầu ra

```
Tiến trình con nạp model của adapter, gọi run() của khâu, ghi file và job.json rồi thoát, nên VRAM được giải phóng chắc chắn. Kênh tiến độ: lúc khởi động, run.py giữ pipe stdout bằng os.dup(1) làm kênh tiến độ, rồi gọi os.dup2(2, 1) để mọi print của thư viện (kể cả ở mức C) sang stderr. stderr ghi vào logs/{stage}.log. Kênh tiến độ chỉ chứa JSON lines, mỗi sự kiện một dòng, ví dụ:
{"event": "progress", "stage": "asr", "progress": 0.42, "message": "Đã nhận dạng 131/312 giây âm thanh"}
Dòng cuối là done hoặc error, ví dụ:
{"event": "done", "adapter": "faster_whisper", "elapsed_sec": 149.0, "torch_reserved_peak_mb": 5120}
{"event": "error", "code": "TTS_FAILED", "message": "Nhân vật SPK_2 không có văn bản mẫu", "details": {"adapter": "f5tts_vi", "adapter_code": "REF_TEXT_REQUIRED", "segment_id": "seg_00040"}}
Đo VRAM: runner lấy mẫu pynvml mỗi 0,5 giây, ghi job_stages.gpu_peak_mb = mức dùng toàn GPU lớn nhất trừ mức nền đo ngay trước khi khởi tiến trình con (mỗi lúc chỉ một khâu GPU chạy). torch_reserved_peak_mb (torch.cuda.max_memory_reserved()) do tiến trình con báo là số dự phòng.
Ánh xạ lỗi: adapter ném AdapterError với mã riêng; run.py đổi về mã lỗi khâu canon và giữ mã gốc ở error.details.adapter_code. ADAPTER_NOT_FOUND, INVALID_ADAPTER_PARAMS và lỗi trong load() thành MODEL_LOAD_FAILED. REF_TEXT_REQUIRED, EMPTY_AUDIO và lỗi sinh giọng khác ở khâu tts, synthesize, preview thành TTS_FAILED. Mã trùng tên canon (FFMPEG_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED) giữ nguyên.
Mã thoát: 0 xong; 1 lỗi khâu (code lấy từ dòng error); 75 hết VRAM, runner chạy lại một lần với --degrade 1, vẫn 75 thì khâu failed với GPU_OUT_OF_MEMORY. Huỷ: runner kiểm cờ cancel:{job_id} mỗi giây, gửi SIGTERM cho nhóm tiến trình, sau 3 giây gửi SIGKILL, khâu về pending; tổng thời gian dừng không quá 5 giây. Runner báo STAGE_TIMEOUT khi quá thời gian của khâu. WORKER_LOST được gán khi reconcile lúc worker khởi động thấy khâu running mà heartbeat đã quá 30 giây.
```

##### ▸ run(job_dir: Path, cfg: dict, progress: ProgressFn) -> None, với ProgressFn = Callable[[float, str | None], None]

Đầu vào

```
Giao diện chung trong dubcore.core.stage_api mà mọi khâu tuân theo. job_dir = Path("/data/jobs/job_7k2m9qxa"). run.py dựng cfg theo thứ tự: configs/pipeline.yaml, rồi profile, rồi preset (--preset), rồi oom_fallback khi --degrade 1, cộng khối run của job.json. cfg["stages"] chỉ chứa khối của khâu đang chạy. Ví dụ cfg của khâu tts khi job chạy lại từ tts với options.tts.adapter = "f5tts_vi":
{
  "profile": "gpu12",
  "device": "cuda",
  "degrade": 0,
  "run": {
    "run_no": 3,
    "from_stage": "tts",
    "only_stale": true,
    "keep_manual_edits": true
  },
  "stages": {
    "tts": {
      "adapter": "f5tts_vi",
      "params": {
        "ckpt_file": "/data/models/F5-TTS-Vietnamese-ViVoice/model_last.pt",
        "vocab_file": "/data/models/F5-TTS-Vietnamese-ViVoice/config.json",
        "nfe_step": 32,
        "cfg_strength": 2.0
      },
      "seed": 1234,
      "duration": {
        "tolerance": 0.05,
        "max_attempts": 2,
        "max_total_speedup": 1.3,
        "speech_top_db": 40,
        "stretch_engine": "atempo"
      }
    }
  },
  "paths": {
    "voices_dir": "/data/voices",
    "models_dir": "/data/models"
  }
}
Cộng thêm cfg["options"] là nguyên khối tuỳ chọn job (source_lang, diarize, translation, tts, mix). Không có review_before_tts: mọi job dừng ở awaiting_speakers và awaiting_review. Khâu translate đọc thêm khối address_matrix của job.json. Khâu lấy st = cfg["stages"][stage] rồi tạo adapter bằng dubcore.core.registry.create(stage, st["adapter"], st["params"]). Code khâu không viết if theo tên model, chỉ đọc adapter.capabilities. progress(0.42, "Đã sinh 50/142 câu") nhận tiến độ 0 đến 1 của riêng khâu; run.py ghi ra kênh tiến độ, runner gộp còn tối đa 2 lần mỗi giây.
```

Đầu ra

```
Không trả giá trị. Hàm gọi adapter.load() một lần và adapter.unload() khi xong. Hàm đọc job.json bằng dubcore.core.jobfile.load(job_dir), chỉ sửa phần của khâu mình, ghi lại bằng dubcore.core.jobfile.save(job_dir, job) (file tạm rồi os.replace), giữ nguyên trường lạ. Đường dẫn trong job.json luôn tương đối so với job_dir. Lỗi có phân loại ném StageError(code, message, details) với code là MODEL_LOAD_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, FFMPEG_FAILED hoặc TTS_FAILED. Adapter ném AdapterError với mã riêng, run.py ánh xạ như mô tả ở lệnh dubcore.run. Hàm không tự bắt OOM; run.py nhận lỗi OOM theo tên lớp (torch.cuda.OutOfMemoryError, lỗi CUDA out of memory của CTranslate2) rồi thoát mã 75. Hàm không dùng PostgreSQL, Redis hay mạng. Adapter chỉ nhận đường dẫn cục bộ dưới /data/models; model tải trước bằng scripts/fetch_models.py, sha256 ghi ở models.lock.yaml. Nhờ vậy khâu chạy được trong notebook Colab và trong test với fixture.
```

##### ▸ dubcore.core.registry.create(stage: str, name: str, params: dict | None = None) -> Adapter

Đầu vào

```
Adapter tự đăng ký bằng decorator @register(stage, name, venv=..., owner=...). Bảng MANIFEST ánh xạ "khâu.tên" sang module để import lười, ví dụ "tts.f5tts_vi" sang dubcore.adapters.tts.f5tts_vi. Ví dụ gọi: create("tts", "f5tts_vi", {"nfe_step": 32}). Hàm phụ: get_spec(stage, name) trả venv và owner của adapter (runner dùng để chọn python); list_specs(stage) trả mọi adapter kèm capabilities cho GET /system/capabilities và dubcore.bench. Module adapter không import torch ở mức module, nên API ở venv core vẫn liệt kê được adapter.
```

Đầu ra

```
Đối tượng adapter chưa nạp model; load() được gọi trong tiến trình con của đúng venv. Lỗi: ADAPTER_NOT_FOUND khi tên không có trong registry, INVALID_ADAPTER_PARAMS khi params sai tên tham số. run.py ánh xạ cả hai sang MODEL_LOAD_FAILED và giữ mã gốc ở error.details.adapter_code. Đổi model chỉ cần đổi adapter và params trong configs/pipeline.yaml hoặc thêm preset, không sửa code khâu. Mỗi checkpoint indextts25_vi được đăng ký thành một preset và chạy benchmark tự động.
```

##### ▸ dubcore.audio.extract.run(job_dir, cfg, progress) -> None

Đầu vào

```
job.json có "video": "input/source.mp4" (API ghi khi tạo job). Khâu không có model nên không qua registry. Chạy trên worker cpu bằng python của venv core, chỉ dùng ffmpeg và ffprobe.
```

Đầu ra

```
Ghi audio/source_16k.wav (16 kHz mono), audio/source_44k.wav (44.1 kHz stereo) và audio/thumbnail.jpg (khung hình ở giây 5, video ngắn hơn thì giây 0). job.json thêm:
{
  "duration": 312.48,
  "has_video": true,
  "audio": {
    "source_16k": "audio/source_16k.wav",
    "source_44k": "audio/source_44k.wav",
    "thumbnail": "audio/thumbnail.jpg"
  }
}
ffmpeg lỗi thì StageError FFMPEG_FAILED.
```

##### ▸ dubcore.audio.separate.run(job_dir, cfg, progress) -> None

Đầu vào

```
audio/source_44k.wav và cfg["stages"]["separate"]. Adapter mặc định demucs (venv demucs), params model htdemucs, two_stems vocals. --degrade 1 áp oom_fallback: giảm độ dài đoạn xử lý (segment) và đặt shifts=0.
```

Đầu ra

```
Ghi stems/vocals.wav và stems/bgm.wav (44.1 kHz stereo). job.json thêm:
{
  "vocals": "stems/vocals.wav",
  "background": "stems/bgm.wav"
}
Khâu luôn chạy vì mix luôn cần stem bgm.
```

##### ▸ dubcore.audio.asr.run(job_dir, cfg, progress) -> None

Đầu vào

```
stems/vocals.wav, cfg["options"]["source_lang"] (auto, en, zh) và cfg["stages"]["asr"]: adapter faster_whisper (venv speech) cùng bước con align dùng adapter whisperx_align trong cùng venv để chạy chung một tiến trình. Gọi run_asr.
```

Đầu ra

```
job.json thêm:
{
  "source_lang": "zh",
  "detected_lang": "zh",
  "detected_lang_prob": 0.97
}
cùng segments (id từ 1 theo start, có start, end, text, words, asr_confidence, chưa có speaker và vi); chạy lại asr thì thay toàn bộ segments. Không ra câu nào thì StageError NO_SPEECH_DETECTED. source_lang=auto mà detected_lang không phải en hoặc zh thì StageError LANGUAGE_NOT_SUPPORTED, details:
{
  "detected_lang": "ja",
  "detected_lang_prob": 0.91
}
Giao diện gợi ý chọn ngôn ngữ thủ công rồi chạy lại.
```

##### ▸ dubcore.audio.diarize.run(job_dir, cfg, progress) -> None

Đầu vào

```
stems/vocals.wav, segments từ asr, cfg["options"]["diarize"] = {"enabled": true, "min_speakers": null, "max_speakers": null}, cfg["options"]["tts"]["default_voice"] và cfg["stages"]["diarize"]. enabled=true: adapter pyannote (venv speech, mặc định pyannote/speaker-diarization-3.1), gọi run_diarization rồi extract_ref_samples. enabled=false: runner chọn adapter single_speaker (venv core, không cần GPU), gán SPK_0 cho mọi câu rồi vẫn gọi extract_ref_samples, khâu vẫn done.
```

Đầu ra

```
job.json thêm segments[].speaker và speakers, kèm file refs/SPK_n.wav. Ví dụ:
{
  "speakers": {
    "SPK_0": {
      "name": "SPK_0",
      "gender": "male",
      "voice_mode": "clone",
      "voice_id": null,
      "ref_audio": "refs/SPK_0.wav",
      "ref_spans": [
        {
          "start": 83.42,
          "end": 86.10
        },
        {
          "start": 95.20,
          "end": 100.90
        }
      ],
      "ref_duration": 8.38,
      "ref_text": "你怎么现在才来？我在这儿等了你一个多小时。",
      "ref_lang": "zh",
      "ref_source": "auto"
    }
  }
}
name ban đầu bằng label. voice_mode là clone khi options.tts.default_voice là "clone"; ngược lại voice_mode là voice và voice_id = default_voice. ref_text ghép từ words của ASR nằm trong các span, ref_lang là ngôn ngữ nguồn. Hai trường này dùng cho adapter TTS có needs_ref_text=true (f5tts_vi). gender là đoán theo cao độ, chỉ làm gợi ý cho address_suggest (trang Thông tin nhân vật không có ô giới tính). Khâu xong thì orchestrator đặt job awaiting_speakers và dừng; translate chỉ chạy sau khi ma trận xưng hô được duyệt.
```

##### ▸ dubcore.translate.run(job_dir, cfg, progress) -> None

Đầu vào

```
segments (id, start, end, text, speaker, addressee, vi_edited), address_matrix (phải có approved_version bằng version, nếu không khâu ném StageError ADDRESS_MATRIX_NOT_APPROVED và runner trả job về awaiting_speakers), source_lang, cfg["run"]["keep_manual_edits"], cfg["stages"]["translate"] và cfg["options"]["translation"], ví dụ:
{
  "adapter": "qwen25_hf",
  "max_chars_per_second": 17,
  "glossary": [
    {
      "src": "老张",
      "vi": "Lão Trương"
    }
  ]
}
Tạo adapter bằng dubcore.core.registry.create("translate", st["adapter"], st["params"]). Mặc định qwen25_hf (Qwen2.5-7B-Instruct bitsandbytes NF4, venv llm); dự phòng qwen25_gguf (llama.cpp GGUF Q4_K_M, venv gguf); nllb200 làm mốc so sánh. Gọi translate_segments với keep_ids là các câu vi_edited=true khi keep_manual_edits=true và address = build_address_ctx(job) để mỗi câu có ngữ cảnh xưng hô.
```

Đầu ra

```
job.json: segments[].vi và segments[].vi_max_chars, ví dụ câu id 12 có vi "Sao giờ anh mới tới?" và vi_max_chars 46. vi_edited và vi_max_chars là trường của job.json (có trong job.schema.json), không chỉ có ở API. Ghi job.json sau mỗi lô (8 câu với gpu12, 4 câu khi --degrade 1), nên khi chạy lại sau OOM hay WORKER_LOST thì bỏ qua câu đã có vi. Rerun từ translate thì runner đã xoá vi cũ trước, trừ câu được giữ. Mỗi câu còn được ghi flags.address_mismatch (kết quả check_address) và translation = {"stale": false, "matrix_version": 3}. Câu giữ nguyên (keep_ids) vẫn được hậu kiểm, lệch thì chỉ gắn cờ, không dịch lại. Tiến độ có ba chặng theo hộp "Đang dịch phụ đề": dịch (0 đến 0,8), áp xưng hô (0,8 đến 0,9), kiểm độ dài (0,9 đến 1). Xong thì job sang awaiting_review.
```

##### ▸ dubcore.tts.run(job_dir, cfg, progress) -> None

Đầu vào

```
segments (id, vi, start, end, speaker, tts_stale, tts), speakers (ref_audio, ref_text, ref_lang, voice_mode, voice_id), cfg["stages"]["tts"] (adapter, params, seed, duration), cfg["options"]["tts"]["duration_mode"] (1, 2, 3), cfg["options"]["mix"]["max_atempo"], cfg["run"]["only_stale"]. Adapter là options.tts.adapter của job, mặc định indextts2_vi (configs/pipeline.yaml); runner đã chạy lệnh bằng python của venv adapter đó. Nguồn giọng: voice_mode clone dùng refs/SPK_0.wav kèm ref_text của nhân vật; clone_per_line dùng chính đoạn gốc của câu (line_ref ở dưới), lùi về refs/SPK_n.wav khi đoạn quá ngắn hoặc ồn; voice dùng {voices_dir}/{voice_id}.wav, ví dụ /data/voices/voice_3h8d1x7k.wav, đọc thẳng qua cfg["paths"]["voices_dir"], không chép sang refs/.
```

Đầu ra

```
Tạo adapter bằng dubcore.core.registry.create("tts", st["adapter"], st["params"]), gọi load() một lần, rồi tạo DurationController(adapter, policy) dùng chung cho mọi adapter. Gom câu theo giọng, chuẩn hoá văn bản tiếng Việt (số, ngày, ký hiệu thành chữ) rồi gọi DurationController.synthesize với target = end - start. Câu được sinh khi chưa có tts, có tts_stale=true hoặc tts.hash khác hash mới. Hash = hash(vi, voice_mode, đường dẫn và mtime của file giọng tham chiếu (với clone_per_line là file của từng câu), target_duration, duration_mode, adapter, checkpoint, seed). Đổi options.tts.adapter thì hash của mọi câu đổi, nên mọi câu được sinh lại kể cả khi only_stale=true. only_stale=false thì sinh lại mọi câu.
Ghi tts/{idx}.wav (WAV mono 24 kHz, đã cắt lặng đầu cuối; adapter ra tần số khác như mms_tts_vie 16 kHz thì chuyển mẫu) và segments[].tts, ví dụ:
{
  "audio": "tts/12.wav",
  "adapter": "indextts2_vi",
  "duration": 2.61,
  "target_duration": 2.68,
  "duration_mode": 2,
  "strategy": "native",
  "pre_speed": 1.0,
  "speed": 1.0,
  "overflow_sec": 0.0,
  "attempts": 1,
  "seed": 1234,
  "hash": "9f2c41ab"
}
Với clone_per_line, segments[].tts có thêm "ref": {"source": "line", "audio": "refs/lines/12.wav"} hoặc {"source": "speaker", "fallback": "too_short"} để benchmark so độ giống giọng. Đặt tts_stale=false, ghi job.json sau mỗi 10 câu. tts_stale, tts.target_duration, tts.duration_mode và tts.hash là trường của job.json (có trong job.schema.json). duration đo bằng speech_span. pre_speed là hệ số đã tăng tốc ở khâu tts (speed đưa vào adapter nhân hệ số post_stretch). speed là atempo dự kiến cho mix: speed = min(max_atempo, max_total_speedup / pre_speed, max(1.0, duration / target_duration)), với max_total_speedup = 1.3. Câu vẫn dài hơn khe khi đã dùng hết ngân sách thì overflow_sec > 0, API gắn flags.too_long để khâu dịch rút gọn. Không xoá tts/*.wav cũ; file tạm của mức 1 nằm trong tts/tmp/. Một câu lỗi thì khâu failed TTS_FAILED, details gồm adapter_code và segment_id; câu đã sinh xong được giữ nên lần chạy lại bỏ qua chúng.
```

##### ▸ dubcore.mix.run(job_dir, cfg, progress) -> None

Đầu vào

```
job.json: video, background (stems/bgm.wav), segments[].tts (audio, adapter, duration, target_duration, pre_speed), speakers; cfg["options"]["mix"]:
{
  "ducking_db": -12,
  "max_atempo": 1.3,
  "burn_subtitles": false
}
cfg["stages"]["mix"] dùng adapter ffmpeg_mix (venv core) với params loudnorm_i = -16; cfg["run"]["run_no"] = 2. Chạy trên worker cpu, tạo adapter bằng dubcore.core.registry.create("mix", "ffmpeg_mix", params) rồi gọi mix_and_render.
```

Đầu ra

```
Ghi output/r2/dubbed.mp4 và output/r2/vi_audio.wav (kind dubbed_audio: giọng Việt đã trộn nhạc nền, chuẩn hoá -16 LUFS); file tạm nằm trong mix/. job.json thêm:
{
  "outputs": {
    "run_no": 2,
    "tts_adapter": "indextts2_vi",
    "video": "output/r2/dubbed.mp4",
    "dubbed_audio": "output/r2/vi_audio.wav",
    "loudness_lufs": -16.0
  }
}
và cập nhật segments[].tts.speed theo atempo thực dùng. tts_adapter lấy từ segments[].tts.adapter; adapter nằm trong tts_hash nên mọi câu của một lần mix cùng một adapter. Runner ghi dòng outputs kèm tts_adapter, đặt outputs_stale=false, rồi orchestrator chuyển job sang completed.
```

##### ▸ run_asr(asr: ASR, aligner: Aligner | None, audio_path: str, lang: str = "auto", progress: ProgressFn | None = None) -> dict

Đầu vào

```
asr = dubcore.core.registry.create("asr", "faster_whisper", {"model": "large-v3", "batch_size": 8, "compute_type": "int8_float16"}); aligner = dubcore.core.registry.create("align", "whisperx_align", {}). audio_path = /data/jobs/job_7k2m9qxa/stems/vocals.wav, hàm tự đổi về 16 kHz mono trong bộ nhớ; lang là auto, en hoặc zh. Adapter faster_whisper dùng BatchedInferencePipeline. Profile gpu12 gọi asr.unload() rồi mới aligner.load() (model căn mốc của WhisperX); gpu24 dùng batch 16 float16.
```

Đầu ra

```
Ví dụ chỉ trích câu id 12:
{
  "language": "zh",
  "language_prob": 0.97,
  "segments": [
    {
      "id": 12,
      "start": 83.42,
      "end": 86.10,
      "text": "你怎么现在才来？",
      "words": [
        {
          "w": "你",
          "start": 83.42,
          "end": 83.66
        },
        {
          "w": "怎么",
          "start": 83.66,
          "end": 84.18
        },
        {
          "w": "现在",
          "start": 84.18,
          "end": 84.80
        },
        {
          "w": "才",
          "start": 84.80,
          "end": 85.12
        },
        {
          "w": "来",
          "start": 85.12,
          "end": 86.10
        }
      ],
      "asr_confidence": 0.87
    }
  ]
}
id đánh từ 1 theo start. Tiếng Trung tách theo từ, không tách được thì theo ký tự. Mảng words trùng với GET segments.
```

##### ▸ run_diarization(diarizer: Diarizer, audio_path: str, segments: list[dict], min_speakers: int | None = None, max_speakers: int | None = None, progress: ProgressFn | None = None) -> list[dict]

Đầu vào

```
diarizer = dubcore.core.registry.create("diarize", "pyannote", {"model": "pyannote/speaker-diarization-3.1"}), chạy trên GPU; audio_path = stems/vocals.wav; segments là kết quả run_asr; min_speakers, max_speakers lấy từ options.diarize.
```

Đầu ra

```
Danh sách segments như đầu vào, thêm trường speaker. Ví dụ (rút gọn trường):
[
  {
    "id": 12,
    "start": 83.42,
    "end": 86.10,
    "speaker": "SPK_0"
  },
  {
    "id": 13,
    "start": 86.40,
    "end": 88.95,
    "speaker": "SPK_1"
  }
]
Gán theo độ chồng thời gian lớn nhất. Câu chứa lời hai người được tách theo words, câu mới nhận id lớn nhất cộng 1. Nhãn SPK_0, SPK_1 đánh theo tổng thời lượng nói giảm dần.
```

##### ▸ extract_ref_samples(vocals_path: str, segments: list[dict], out_dir: str, min_len: float = 5.0, max_len: float = 10.0, spans: dict[str, list[dict]] | None = None) -> dict[str, dict]

Đầu vào

```
vocals_path = stems/vocals.wav; segments đã có speaker và words; out_dir = refs/. spans=None thì tự chọn đoạn. Truyền spans, ví dụ {"SPK_0": [{"start": 120.50, "end": 128.10}]}, thì chỉ cắt và ghép đúng các đoạn đó bằng ffmpeg. Hàm không cần GPU và không qua adapter, nên API gọi được cho PUT ref-audio (timeout 15 giây; segment_ids được API đổi thành spans trước).
```

Đầu ra

```
Ví dụ:
{
  "SPK_0": {
    "ref_audio": "refs/SPK_0.wav",
    "spans": [
      {
        "start": 83.42,
        "end": 86.10
      },
      {
        "start": 95.20,
        "end": 100.90
      }
    ],
    "duration": 8.38,
    "ref_text": "你怎么现在才来？我在这儿等了你一个多小时。",
    "gender": "male"
  },
  "SPK_1": {
    "ref_audio": "refs/SPK_1.wav",
    "spans": [
      {
        "start": 86.40,
        "end": 88.95
      },
      {
        "start": 112.10,
        "end": 118.30
      }
    ],
    "duration": 8.75,
    "ref_text": "路上堵车了，对不起。下次我一定早点出门，你别生气了好不好？",
    "gender": "male"
  }
}
Spans chỉ nằm trong câu của chính nhân vật và bỏ phần chồng với câu người khác; ưu tiên câu dài, năng lượng ổn định, ghép nhiều câu khi một câu chưa đủ 5 giây. ref_text ghép từ words nằm trong spans, dùng cho adapter TTS cần văn bản mẫu. File WAV mono 24 kHz; gender đoán theo cao độ trung bình, có thể null.
```

##### ▸ class Translator(Protocol) và AddressCtx (dubcore.translate.api)

Đầu vào

```
Hợp đồng chung cho adapter dịch (qwen25_hf, qwen25_gguf, nllb200), đăng ký bằng @register("translate", tên, venv=...). Mỗi câu gửi vào kèm ngữ cảnh xưng hô lấy từ ma trận đã duyệt:

class AddressCtx(TypedDict):
    speaker: str            # "spk_0"
    addressee: str          # "spk_1" hoặc "all" (Cả nhóm)
    term: str | None        # từ người nói gọi người nghe, ví dụ "anh"; None khi ô "—"
    self_term: str          # từ tự xưng của người nói, mặc định "tôi"

class TranslateItem(TypedDict):
    id: str
    text: str
    max_chars: int | None
    address: AddressCtx | None

class Translator(Protocol):
    capabilities: dict      # respects_max_chars, uses_address, languages
    def load(self) -> None: ...
    def unload(self) -> None: ...
    def translate(self, items: list[TranslateItem], context: list[dict], source_lang: str,
                  glossary: list[dict], names: dict[str, str]) -> list[str]: ...
    def generate(self, prompt: str, max_new_tokens: int = 512) -> str: ...

def build_address_ctx(job: dict) -> dict[str, AddressCtx]:
    m = job["address_matrix"]
    cell = {(c["from"], c["to"]): c["term"] for c in m["cells"]}
    return {
        seg["id"]: AddressCtx(
            speaker=seg["speaker"],
            addressee=seg["addressee"],
            term=cell.get((seg["speaker"], seg["addressee"])),
            self_term=m["self_terms"].get(seg["speaker"], "tôi"),
        )
        for seg in job["segments"] if seg.get("addressee")
    }

Ví dụ câu id seg_00012 gửi cho qwen25_hf:
{"id": "seg_00012", "text": "你怎么现在才来？", "max_chars": 46,
 "address": {"speaker": "spk_0", "addressee": "spk_1", "term": "anh", "self_term": "tôi"}}
names là tên nhân vật đã đặt, ví dụ {"spk_0": "Lão Trương", "spk_1": "Nhân vật 2"}.
```

Đầu ra

```
translate trả list[str] cùng thứ tự items. Prompt của qwen25_hf và qwen25_gguf ghi cho từng câu: "Người nói: Lão Trương (tự xưng: tôi). Người nghe: Nhân vật 2 (gọi là: anh)", bên cạnh glossary, tên nhân vật và vi_max_chars. addressee "all" thì ghi "Người nghe: cả nhóm (gọi là: mọi người)". Adapter có capabilities.uses_address=false (nllb200) bỏ qua address; hậu kiểm vẫn chạy nên câu lệch vẫn được gắn cờ. generate là lời gọi tự do cho address_suggest và shorten, chỉ có ở adapter LLM; adapter không có generate thì address_suggest dùng adapter qwen25_hf mặc định. Tự xưng chỉ một giá trị mỗi nhân vật, chưa đổi theo người nghe.
```

##### ▸ suggest_address(llm: Translator, segments: list[dict], speakers: dict[str, dict], source_lang: str, window: int = 8, progress: ProgressFn | None = None) -> AddressSuggestion

Đầu vào

```
Chạy trong lệnh dubcore.run address_suggest (task lẻ, hàng đợi gpu_interactive) khi POST /jobs/{job_id}/speakers/confirm. llm là adapter dịch hiện hành của job (Qwen2.5-7B, qwen25_hf). segments là lời gốc đã có speaker; speakers có name, gender đoán theo cao độ. Ba bước ứng với hộp "Đang chuẩn bị ma trận xưng hô": lưu tên và giọng (runner làm trước), phân tích quan hệ, gợi ý cách xưng hô.

class AddressSuggestion(TypedDict):
    addressee: dict[str, str]          # seg_id -> speaker_id hoặc "all"
    relation: dict[str, dict]          # speaker_id -> {age_group, gender, role}
    cells: list[dict]                  # {from, to, term, line_count}
    self_terms: dict[str, str]         # speaker_id -> "tôi"

def suggest_address(llm, segments, speakers, source_lang, window=8, progress=None):
    addressee = {}
    for chunk in sliding(segments, window, overlap=2):       # cửa sổ 8 câu
        addressee |= ask_addressee(llm, chunk, speakers)      # JSON {seg_id: spk|"all"}
    relation = ask_relation(llm, segments, speakers)         # một lượt cho cả phim
    pairs = Counter((s["speaker"], addressee[s["id"]]) for s in segments)
    cells = [{"from": a, "to": b, "line_count": n,
              "term": ask_term(llm, a, b, relation, sample_lines(segments, a, b))
                      or default_term(relation[a], relation.get(b))}
             for (a, b), n in pairs.items()]
    self_terms = {spk: "tôi" for spk in speakers}
    return AddressSuggestion(addressee=addressee, relation=relation,
                             cells=cells, self_terms=self_terms)
```

Đầu ra

```
age_group là older, younger, peer hoặc null; gender là male, female hoặc null; role là superior, subordinate, peer hoặc null. Web hiện thành meta như "Nam · lớn tuổi", "Nam · trẻ hơn", "Chưa rõ · cấp trên". LLM trả JSON sai dạng thì hỏi lại một lần rồi lùi về luật: addressee là người nói câu ngay trước hoặc ngay sau (khác người nói hiện tại), không xác định thì "all"; term lấy từ bảng default_term theo relation (ví dụ người nghe older và male thì "ông"). Lệnh ghi vào job.json:
segments[].addressee, speakers[].relation, address_matrix = {"version": 1, "status": "ready", "self_terms": {...}, "cells": [mỗi ô có suggested_term = term, edited = false], "approved_version": null, "approved_at": null}. Cặp có 0 câu vẫn có ô với line_count 0, term null (web hiện "—"). Runner nhập vào CSDL rồi phát address_matrix.updated và task.updated. Ví dụ ô: {"from": "spk_0", "to": "spk_1", "term": "anh", "suggested_term": "anh", "edited": false, "line_count": 31}. Gọi lại address_suggest (speakers/confirm lần nữa ở awaiting_speakers) giữ các ô edited=true.
```

##### ▸ check_address(src: str, vi: str, ctx: AddressCtx, other_terms: set[str], source_lang: str) -> bool

Đầu vào

```
Bước "áp xưng hô" sau dịch (dubcore.translate.address), thuần Python, không cần GPU. other_terms là mọi từ gọi và từ tự xưng khác trong ma trận cộng bảng từ xưng hô thông dụng (anh, em, chị, ông, bà, cậu, tớ, tao, mày, sếp...).

def check_address(src, vi, ctx, other_terms, source_lang):
    found = {t for t in other_terms | {ctx["term"], ctx["self_term"]}
             if t and has_phrase(vi.lower(), t)}          # khớp theo cụm từ
    if ctx["term"] and has_second_person(src, source_lang):   # 你/您/you
        if ctx["term"] not in found:
            return True                                    # thiếu từ gọi của ô
    wrong = found - {ctx["term"], ctx["self_term"]}
    return bool(wrong)                                     # dùng từ của cặp khác
```

Đầu ra

```
True là lệch. Khâu translate và retranslate gắn flags.address_mismatch=true; trang Duyệt phụ đề hiện nhãn "Cần kiểm tra". Hàm cũng dùng cho metric "Tỉ lệ câu dùng đúng xưng hô theo ma trận" (term adherence) trong dubcore.bench và job_metrics. Luật này có thể bắt nhầm khi câu nhắc tới người thứ ba ("ông ấy"), nên chỉ gắn cờ để người dùng xem, không tự sửa câu. Ví dụ: src "你怎么现在才来？", vi "Sao giờ cậu mới tới?", term "anh" thì True; vi "Sao giờ anh mới tới?" thì False.
```

##### ▸ translate_segments(translator: Translator, segments: list[dict], source_lang: str, address: dict[str, AddressCtx], glossary: list[dict] | None = None, max_cps: float = 17.0, context: int = 3, batch_size: int = 8, keep_ids: set[int] | None = None, progress: ProgressFn | None = None) -> list[dict]

Đầu vào

```
translator là adapter dịch tạo qua dubcore.core.registry.create("translate", ...), ví dụ qwen25_hf. segments có id, start, end, text, speaker; source_lang là en hoặc zh; glossary [{"src": "老张", "vi": "Lão Trương"}]; keep_ids là id các câu giữ nguyên vi, vẫn đưa vào ngữ cảnh. address ánh xạ id câu sang AddressCtx (xem Translator), ví dụ address["seg_00012"] = {speaker: "spk_0", addressee: "spk_1", term: "anh", self_term: "tôi"}. context=3 là số câu ngữ cảnh trước và sau khi dịch theo lô. Khi --degrade 1 thì lô còn 4 câu.
```

Đầu ra

```
Ví dụ:
[
  {
    "id": 12,
    "vi": "Sao giờ anh mới tới?",
    "vi_max_chars": 46
  },
  {
    "id": 13,
    "vi": "Đường kẹt xe quá, xin lỗi nhé.",
    "vi_max_chars": 43
  }
]
vi_max_chars = round((end - start) × max_cps), ví dụ round(2.68 × 17) = 46. Dịch theo lô kèm context câu trước và sau. Câu dài hơn vi_max_chars được yêu cầu rút gọn tối đa 2 lần, vẫn dài thì giữ bản ngắn nhất để frontend báo đỏ. Adapter không làm theo vi_max_chars (capabilities.respects_max_chars=false, ví dụ nllb200) thì bỏ bước rút gọn. Sau dịch, mỗi câu qua check_address; lệch thì dịch lại một lần với nhắc rõ từ gọi và từ tự xưng, vẫn lệch thì trả thêm "address_mismatch": true cho câu đó.
```

##### ▸ translate_one(translator: Translator, segment: dict, neighbors: list[dict], source_lang: str, address: AddressCtx | None, hint: str | None = None, max_chars: int | None = None, glossary: list[dict] | None = None) -> str

Đầu vào

```
segment là câu id 12 ("你怎么现在才来？"); neighbors là tối đa 2 câu trước và 2 câu sau kèm vi hiện có; hint là gợi ý tuỳ chọn của POST .../retranslate, mặc định None vì nút "Dịch giúp tôi" không gửi gợi ý; max_chars mặc định là vi_max_chars của câu (46). translator là adapter options.translation.adapter của job, được nạp một lần cho cả lô task trong tiến trình con retranslate.
```

Đầu ra

```
Chuỗi tiếng Việt, ví dụ "Sao giờ này anh mới tới?". address là ngữ cảnh xưng hô của câu lấy từ ma trận hiện tại, nên "Dịch giúp tôi" cũng theo ma trận. Lệnh retranslate ghi chuỗi này vào segments[].vi trong job.json, đặt vi_edited=false, tts_stale=true, translation.stale=false và flags.address_mismatch theo check_address (các trường này đều thuộc job.json). Runner chỉ nhập lại trường vi của các câu trong --segments.
```

##### ▸ shorten_one(translator: Translator, segment: dict, neighbors: list[dict], address: AddressCtx | None, max_chars: int, glossary: list[dict] | None = None) -> str

Đầu vào

```
Chạy trong lệnh dubcore.run shorten (task lẻ, nút "Rút gọn giúp tôi" cho một câu hoặc "Rút gọn giúp tôi cả 3 câu"). segment có text và vi hiện tại; max_chars là vi_max_chars của câu. Prompt yêu cầu viết lại lời Việt ngắn hơn, giữ nghĩa, giữ đúng từ gọi và từ tự xưng của address.

def shorten_one(translator, segment, neighbors, address, max_chars, glossary=None):
    best = segment["vi"]
    for _ in range(2):
        out = translator.generate(shorten_prompt(segment, neighbors, address,
                                                 max_chars, glossary))
        if len(out) < len(best):
            best = out
        if len(best) <= max_chars:
            break
    return best
```

Đầu ra

```
Chuỗi tiếng Việt không dài hơn bản cũ. Lệnh ghi segments[].vi, giữ nguyên vi_edited, đặt tts_stale=true, tính lại flags.too_long và flags.address_mismatch. Vẫn dài hơn max_chars thì giữ nhãn "Hơi dài". Miễn phí. Adapter không có generate (nllb200) thì task dùng adapter qwen25_hf mặc định.
```

##### ▸ TTSAdapter.synthesize(req: TTSRequest) -> TTSResult

Đầu vào

```
Hợp đồng chung cho mọi adapter TTS, đăng ký bằng @register("tts", tên, venv=...). Các adapter: indextts2_vi (venv indextts, baseline chính); indextts25_base và indextts25_vi (venv indextts); f5tts_vi (venv f5tts, f5-tts==1.1.22); vixtts (venv xtts, fork thinhlpg/TTS tag 0.1.1); mms_tts_vie (could, không clone). indextts25_base và indextts25_vi dùng tokenizer tiktoken của IndexTTS 2.5 (commit d9e41aa). Bảng LANGUAGES đã có 'vi' ở chỉ số 19 và lang_embedding đã có hàng cho tiếng Việt, nên không thêm token mới. Mỗi adapter khai báo capabilities: clone, needs_ref_text, duration_controls (none, speed, total_duration, tokens), speed_range, duration_embedding, languages, sample_rate. TTSRequest gồm text, out_path, lang, ref (wav_path, text, lang; với clone_per_line là đoạn gốc của chính câu do line_ref chọn), control, speed, target_duration, use_duration_embedding, seed. Ví dụ request mà DurationController gửi cho f5tts_vi ở mức 2:
{
  "text": "Sao giờ anh mới tới?",
  "out_path": "/data/jobs/job_7k2m9qxa/tts/12.wav",
  "lang": "vi",
  "ref": {
    "wav_path": "/data/jobs/job_7k2m9qxa/refs/SPK_0.wav",
    "text": "你怎么现在才来？我在这儿等了你一个多小时。",
    "lang": "zh"
  },
  "control": "total_duration",
  "speed": 1.0,
  "target_duration": 2.68,
  "use_duration_embedding": false,
  "seed": 1234
}
```

Đầu ra

```
TTSResult gồm wav_path, duration, sample_rate, control, speed, attempts, meta. Adapter chỉ cung cấp núm (speed, total_duration hoặc tokens), không tự quyết chính sách thời lượng. IndexTTS mức 2 đổi giây sang token: T = round(target_duration × 25), ở đây 67. F5-TTS đặt fix_duration bằng thời lượng mẫu cộng target_duration. IndexTTS 2.5 nhận speed qua tham số duration_factor = 1 / speed. Lỗi ném AdapterError có mã: REF_TEXT_REQUIRED (needs_ref_text=true mà ref.text rỗng; adapter không tự gọi Whisper), EMPTY_AUDIO, INVALID_ADAPTER_PARAMS. Thư viện nặng chỉ import trong load(), unload() trả lại VRAM. Adapter không cần biết voice_mode: clone và clone_per_line chỉ khác ref của từng request. Adapter có cache embedding giọng thì khoá cache theo đường dẫn và mtime của ref.wav_path.
```

##### ▸ line_ref(job_dir: Path, seg: dict, speaker: dict, source_lang: str, min_sec: float = 2.0, max_sec: float = 15.0, min_snr_db: float = 15.0) -> tuple[TTSRef, str | None]

Đầu vào

```
Chọn mẫu giọng cho câu khi nhân vật có voice_mode clone_per_line (dubcore.tts.refs). Đoạn gốc lấy từ stems/vocals.wav theo start, end của câu. Dùng trong khâu tts và task synthesize; preview theo nhân vật vẫn dùng mẫu của nhân vật.

def line_ref(job_dir, seg, speaker, source_lang, min_sec=2.0, max_sec=15.0, min_snr_db=15.0):
    fallback = TTSRef(wav_path=job_dir / speaker["ref_audio"],
                      text=speaker["ref_text"], lang=speaker["ref_lang"])
    dur = seg["end"] - seg["start"]
    if dur < min_sec:
        return fallback, "too_short"
    if seg["flags"].get("overlap"):
        return fallback, "overlap"
    out = job_dir / "refs" / "lines" / f"{seg['idx']}.wav"
    cut_wav(job_dir / "stems" / "vocals.wav", seg["start"],
            min(seg["end"], seg["start"] + max_sec), out, sr=24000)
    if estimate_snr(out) < min_snr_db:
        return fallback, "noisy"
    return TTSRef(wav_path=out, text=seg["text"], lang=source_lang), None
```

Đầu ra

```
(ref, fallback_reason). fallback_reason là None khi dùng đoạn của câu, hoặc too_short, overlap, noisy khi lùi về mẫu nhân vật. ref.text là lời gốc của câu nên adapter needs_ref_text=true (f5tts_vi) vẫn chạy được. Chỉ adapter có capabilities.clone=true nhận clone_per_line. File refs/lines/{idx}.wav được dùng lại nếu đã có và start, end không đổi. Mỗi câu một mẫu nên adapter không dùng lại được embedding giọng giữa các câu, khâu tts chậm hơn clone khoảng 10 đến 20%.
```

##### ▸ DurationController(adapter: TTSAdapter, policy: DurationPolicy).synthesize(req: TTSRequest, target: float | None, duration_mode: Literal[1, 2, 3] = 2, duration_factor: float | None = None) -> TTSResult

Đầu vào

```
Lớp thời lượng dùng chung cho mọi adapter (dubcore.tts.duration). Chọn chiến lược theo capabilities của adapter, không theo tên model. policy lấy từ cfg["stages"]["tts"]["duration"], max_atempo từ options.mix, max_cps từ options.translation. target = end - start, ví dụ 2.68; target=None khi nghe thử thì dùng none (sinh tự do). Bốn chiến lược:
- none: sinh tự nhiên.
- regenerate (mức 1, cần núm speed). Không có duration_factor: sinh với speed 1.0, đo bằng speech_span, lệch quá tolerance 5% thì sinh lại với speed = speed × duration / target, kẹp trong speed_range của adapter, không làm chậm (speed ≥ 1.0), tối đa max_attempts = 2 lần, giữ bản gần đích nhất. Có duration_factor (chỉ khi gọi API POST .../synthesize có tham số này, trang Duyệt phụ đề luôn gửi tham số mặc định; 0.5 đến 2.0, lớn hơn 1 là dài hơn, theo quy ước IndexTTS, phải nằm trong duration_factor_range của adapter): sinh một lần với speed = 1 / duration_factor, ví dụ 1.1 thì speed ≈ 0.91.
- native (mức 2: IndexTTS ép dừng theo token, F5-TTS đặt tổng thời lượng; mức 3: thêm embedding thời lượng, chỉ indextts25_vi). Đích native tối thiểu là len(vi) / max_cps giây, không ép câu quá dài vào khe quá ngắn. Mức 3 trên adapter không có embedding tự hạ về mức 2.
- post_stretch: co phần còn dư bằng ffmpeg atempo (hoặc rubberband), dự phòng cuối sau mọi chiến lược trừ none.
```

Đầu ra

```
TTSResult với duration đo lại từ file bằng speech_span (không tin số adapter báo), kèm strategy, attempts, meta.stretch. Ví dụ kết quả với indextts2_vi ở mức 2:
{
  "wav_path": "/data/jobs/job_7k2m9qxa/tts/12.wav",
  "duration": 2.61,
  "sample_rate": 24000,
  "control": "tokens",
  "speed": 1.0,
  "target_duration": 2.68,
  "strategy": "native",
  "attempts": 1,
  "seed": 1234,
  "meta": {
    "target_tokens": 67,
    "stretch": 1.0,
    "fit_error": -0.0261
  }
}
Ngân sách tăng tốc chung: speed đưa vào adapter × hệ số post_stretch × atempo ở mix không vượt max_total_speedup = 1.3. post_stretch chỉ dùng phần còn lại của ngân sách. Câu ngắn hơn khe thì để nguyên, mix đệm lặng chứ không làm chậm. Khâu tts ghi pre_speed = speed × meta.stretch vào segments[].tts. File tạm của regenerate nằm trong tts/tmp/.
```

##### ▸ speech_span(path: str | Path, top_db: float = 40) -> float

Đầu vào

```
Hàm chung đo độ dài câu (dubcore.core.audio). Cắt lặng đầu và cuối với ngưỡng top_db = 40 dB dưới đỉnh. Ví dụ path = /data/jobs/job_7k2m9qxa/tts/12.wav.
```

Đầu ra

```
Số giây của phần có tiếng, ví dụ 2.61. DurationController, khâu tts, khâu mix và dubcore.bench đều đo bằng hàm này, nên số lệch thời lượng ở web, job_metrics và bảng benchmark so được với nhau.
```

##### ▸ mix_and_render(mixer: Mixer, job: dict, job_dir: Path, run_no: int, ducking_db: float = -12.0, max_atempo: float = 1.3, max_total_speedup: float = 1.3, loudness_lufs: float = -16.0, burn_subtitles: bool = False, progress: ProgressFn | None = None) -> dict

Đầu vào

```
mixer là adapter ffmpeg_mix. job là nội dung job.json: video = input/source.mp4, background = stems/bgm.wav, segments[] có start, tts.audio, tts.duration, tts.target_duration, tts.pre_speed. Hàm dựng MixInput rồi gọi mixer.mix(inp, progress). Mỗi câu đặt tại start (adelay). Atempo của câu = min(max_atempo, max_total_speedup / pre_speed, max(1.0, duration / target_duration)), áp bằng atempo. Câu ngắn hơn khe thì đệm lặng, không làm chậm. Câu vẫn dài hơn khe khi đã hết ngân sách thì phần dư lấn sang sau. Hai câu của hai người nói chồng nhau được sinh riêng rồi trộn chồng bằng amix, không ép tuần tự. Nhạc nền giảm ducking_db bằng sidechaincompress theo track giọng Việt. Bản trộn chuẩn hoá về loudness_lufs = -16 bằng loudnorm. burn_subtitles=true thì gọi render_subtitles rồi ghi phụ đề vào hình.
```

Đầu ra

```
Ví dụ:
{
  "run_no": 2,
  "video": "output/r2/dubbed.mp4",
  "dubbed_audio": "output/r2/vi_audio.wav",
  "loudness_lufs": -16.0,
  "applied_speed": {
    "12": 1.0,
    "13": 1.06
  },
  "overflow": [
    {
      "id": 31,
      "overflow_sec": 0.42
    }
  ]
}
Luồng video được copy, audio mã hoá AAC; file tạm vi_voice.wav, bgm_ducked.wav nằm trong mix/. overflow liệt kê câu vẫn dài hơn khe khi đã hết ngân sách tăng tốc, dùng cho chỉ số over_max_atempo trong job_metrics. Metric độ to đọc mục tiêu -16 LUFS từ cấu hình mix.
```

##### ▸ render_subtitles(segments: list[dict], fmt: Literal["srt", "vtt"], field: Literal["vi", "text", "both"] = "vi", speaker_names: dict[str, str] | None = None) -> str

Đầu vào

```
segments lấy từ CSDL (API GET outputs/srt, outputs/vtt) hoặc từ job.json (mix khi burn_subtitles). speaker_names truyền khi speaker_labels=true, ví dụ {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"}. subtitle=vi|source|both của API ứng với field vi, text, both. Module thuần Python, không import torch, để image API dùng được.
```

Đầu ra

```
Chuỗi phụ đề, đánh số 1..N theo start tăng dần, không theo idx. Ví dụ khối SRT: 11 / 00:01:23,420 --> 00:01:26,100 / [Lão Trương] Sao giờ anh mới tới?. field=both ghi hai dòng: tiếng Việt rồi câu gốc; vtt có dòng WEBVTT ở đầu và dùng dấu chấm trước phần mili giây.
```

##### ▸ <venv>/bin/python -m dubcore.run retranslate|shorten|synthesize|address_suggest --job-dir /data/jobs/{job_id} [--segments seg_00012,seg_00015] --profile gpu12 [--preset <tên>]

Đầu vào

```
Runner chọn venv theo adapter của job: retranslate, shorten và address_suggest dùng options.translation.adapter (address_suggest không nhận --segments, chạy cho cả job), synthesize dùng options.tts.adapter. Approve ma trận đã sửa sau khi dịch tạo một task retranslate cho mọi câu translation.stale=true trừ câu vi_edited=true (câu đó chỉ được gắn flags.address_mismatch). Ví dụ: envs/indextts/bin/python -m dubcore.run synthesize --job-dir /data/jobs/job_7k2m9qxa --segments seg_00012 --profile gpu12. Worker gpu (-Q gpu_interactive,gpu) lấy task lẻ trước khâu của job khác nhưng vẫn chờ khâu đang chạy xong. Worker gom mọi task queued cùng job, cùng action và cùng adapter vào một lần chạy. Runner xuất CSDL ra job.json kèm tham số từng câu. Ví dụ synthesize:
{
  "task_params": {
    "seg_00012": {
      "task_id": "task_k2p9x4mz",
      "seed": 42,
      "duration_mode": 2,
      "target_duration": 2.68
    }
  }
}
Ví dụ retranslate:
{
  "task_params": {
    "seg_00015": {
      "task_id": "task_r4d8w2nc",
      "hint": null
    }
  }
}
Ví dụ shorten:
{
  "task_params": {
    "seg_00031": {
      "task_id": "task_s7h2k5qd",
      "max_chars": 38
    }
  }
}
Task mức 1 có thêm duration_factor; khâu đổi sang speed = 1 / duration_factor rồi đưa vào DurationController.
```

Đầu ra

```
Mỗi câu xong in lên kênh tiến độ {"event": "segment_done", "segment_id": "seg_00012", "task_id": "task_k2p9x4mz"}; câu lỗi in segment_failed kèm error (ví dụ TTS_FAILED với details.adapter_code). Runner chỉ nhập lại trường vi, translation, flags (retranslate, shorten) hoặc tts (synthesize) của các câu đó để không ghi đè sửa khác; address_suggest nhập addressee, relation và address_matrix, tăng version, cập nhật bảng tasks, phát task.updated và segment.updated. Trong lúc task chạy, trang Duyệt phụ đề hiện "Đang dịch câu này · Thường mất dưới 30 giây." với retranslate, nút "Rút gọn giúp tôi" thành vòng xoay rồi hiện "Đã rút gọn" với shorten; với synthesize, nút nghe thử thành vòng xoay rồi tự phát giọng mới khi xong.
```

##### ▸ <venv>/bin/python -m dubcore.run preview --task-file /data/voices/tmp/task_9w3c5h7e.json --profile gpu12 [--preset <tên>]

Đầu vào

```
Runner gom mọi preview đang chờ cùng adapter vào một file task. Preview theo voice_id ghi file task và audio vào /data/voices/tmp/; preview theo job_id và speaker_id ghi vào /data/jobs/{job_id}/tts/tmp/. Ví dụ:
{
  "adapter": "indextts2_vi",
  "items": [
    {
      "task_id": "task_9w3c5h7e",
      "text": "Sao giờ anh mới tới?",
      "ref_audio": "/data/voices/voice_3h8d1x7k.wav",
      "ref_text": null,
      "seed": 42,
      "out": "/data/voices/tmp/task_9w3c5h7e.wav"
    }
  ]
}
Preview theo nhân vật dùng mẫu clone của nhân vật (cả khi voice_mode là clone_per_line), ví dụ ref_audio /data/jobs/job_7k2m9qxa/refs/SPK_0.wav kèm ref_text, out /data/jobs/job_7k2m9qxa/tts/tmp/{task_id}.wav. Lệnh không cần --job-dir.
```

Đầu ra

```
Tạo adapter qua registry, gọi DurationController.synthesize với target=None (chiến lược none) cho từng item, in {"event": "task_done", "task_id": "task_9w3c5h7e", "duration": 2.41}. Runner ghi tasks.result:
{
  "audio_url": "/api/v1/tasks/task_9w3c5h7e/audio",
  "duration": 2.41,
  "adapter": "indextts2_vi"
}
và phát task.updated nếu task gắn job. File .wav và .json tự xoá sau 24 giờ.
```

##### ▸ GET /internal/jobs/{job_id}/bundle và POST /internal/jobs/{job_id}/results (chế độ zip theo lô cho Colab/Kaggle)

Đầu vào

```
Dùng ở phiên bản 1 khi không có GPU tại chỗ, gọi bằng X-API-Key. bundle là zip thư mục job gồm job.json đã xuất từ CSDL (có options.tts.adapter và options.translation.adapter), file các khâu cần (audio/, stems/, refs/) và voices/{voice_id}.wav cho giọng được gán. Trong notebook, paths.voices_dir trỏ về voices/ của thư mục giải nén. Notebook dựng bằng uv đúng venv của adapter cần chạy từ cùng lock file, tải model bằng scripts/fetch_models.py (kiểm sha256 theo models.lock.yaml), rồi chạy từng khâu GPU còn pending, ví dụ envs/f5tts/bin/python -m dubcore.run tts --job-dir ./job_7k2m9qxa --profile gpu12 --preset f5tts_vi.
```

Đầu ra

```
Notebook nén job.json cùng file mới (stems/, refs/, tts/) rồi POST lên results. API kiểm tra job.json theo job.schema.json, nhập vào CSDL, đánh dấu các khâu đã chạy là done rồi gọi orchestrator. Ở chế độ này tác vụ lẻ không chạy được. Chế độ worker trực tuyến qua Tailscale chỉ làm nếu dư thời gian.
```

##### ▸ python -m dubcore.bench run|score|report --suite <tên> --presets <a,b,c>

Đầu vào

```
Một CLI duy nhất cho benchmark. Bộ test nằm ở /data/eval/bench/{suite}/, ví dụ /data/eval/bench/tts_vi_v1/ gồm câu tiếng Việt, target_duration, mẫu giọng kèm ref_text và bản thu human_ref. Ví dụ: python -m dubcore.bench run --suite tts_vi_v1 --presets indextts2_vi,f5tts_vi,vixtts,mms_tts_vie. run chạy mỗi preset trong một tiến trình con bằng python của venv adapter đó, với mọi mức trong duration_modes của adapter và cùng seed; score chấm điểm; report xuất bảng. Bảng baseline cho mọi adapter TTS có vào cuối GĐ1.
```

Đầu ra

```
Kết quả nằm ở /data/eval/runs/{run_id}/, ví dụ /data/eval/runs/tts_vi_v1_20261106/. Mỗi hệ thống một thư mục theo khoá <adapter>_m<mức> (indextts2_vi_m2, f5tts_vi_m2, mms_tts_vie_m1...), kèm metrics.jsonl và report.csv. Metric: CER và WER bằng PhoWhisper, độ giống giọng (SIM), UTMOS, lệch thời lượng đo bằng speech_span, tỉ lệ tràn khe, RTF, thời gian nạp, đỉnh VRAM. Audio được chuẩn hoá độ to theo mục tiêu đọc từ cấu hình mix (-16 LUFS) trước khi chấm. Mỗi checkpoint indextts25_vi được đăng ký thành preset và chạy run tự động. Script python -m app.eval.build_mos_set lấy audio từ đây để tạo bộ MOS.
```

