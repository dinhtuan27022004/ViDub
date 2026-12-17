"""Đầu-cuối với profile dev (adapter mock, ffmpeg thật), đi đúng đường của hệ thống (07-thiết-kế-hệ-thống,
"Một job đi qua hệ thống" và "Trạng thái job"):

- API tạo job như POST /api/v1/jobs: thư mục job, input/source.mp4 ghi .part rồi đổi tên, job.json ban đầu
  (status queued, run_no 1, options điền adapter mặc định của configs/pipeline.yaml, speakers và segments
  rỗng).
- Runner trước mỗi khâu xuất trạng thái và khối run ra job.json, dựng lệnh bằng registry.stage_command như
  runner (venv theo adapter, adapter tts/translate theo options của job), chạy tiến trình con với stdout là
  kênh tiến độ và stderr ghi vào logs/{khâu}.log; sau khâu kiểm job.json theo job.schema.json.
- Người dùng: speakers/confirm (tên, giọng clone và clone_per_line) rồi address_suggest, sửa và duyệt ma trận
  xưng hô, sửa một câu ở trang Duyệt phụ đề rồi approve, tác vụ lẻ retranslate, shorten, synthesize, nghe thử,
  rerun từ tts với preset TTS khác (và giọng thư viện) ra output/r2.
- Đường lỗi: video lặng NO_SPEECH_DETECTED (mã 12), file hỏng FFMPEG_FAILED (mã 14), preset lạ
  INVALID_ADAPTER_PARAMS (mã 11, MODEL_LOAD_FAILED), huỷ bằng SIGTERM giữa khâu không để lại file .part.

Preset TTS thứ hai (mock_alt) chỉ có trong cấu hình tạm của test (không thêm vào configs/pipeline.yaml,
docs/adr/0194).
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import pytest
import soundfile as sf
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent / "contract"))
import contract_support as cs  # noqa: E402  (tests/contract/contract_support.py)

from dubcore.core import jobfile, registry  # noqa: E402
from dubcore.core.config import deep_merge  # noqa: E402
from dubcore.core.ffmpeg import has_filter  # noqa: E402
from dubcore.core.interfaces import AdapterError  # noqa: E402
from dubcore.translate.address import check_address, has_second_person, other_terms_for  # noqa: E402
from dubcore.translate.api import build_address_ctx  # noqa: E402
from dubcore.translate.budget import compute_syllable_budget, count_syllables  # noqa: E402
from dubcore.translate.core import vi_max_chars  # noqa: E402

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")]

PROFILE = "dev"
DURATION = 30.0
LINES = [   # 2 nhân vật nói xen kẽ, khoảng lặng >= 1,2 s để bộ tách người nói giả đổi người
    mb.Line(1.0, 2.6, 130), mb.Line(4.8, 2.4, 225), mb.Line(8.5, 3.0, 130), mb.Line(12.8, 2.2, 225),
    mb.Line(16.4, 2.8, 130), mb.Line(20.6, 2.5, 225), mb.Line(24.4, 2.2, 130), mb.Line(27.9, 1.6, 225),
]
NAMES = {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"}
ALT_PRESET = "mock_alt"
ALT_PARAMS = {"sec_per_syllable": 0.2, "jitter": 0.0}
EXPECTED_ADAPTER = {"extract": "ffmpeg_extract", "separate": "mock", "asr": "mock", "diarize": "mock",
                    "address_suggest": "mock", "translate": "mock", "retranslate": "mock", "shorten": "mock",
                    "tts": "mock", "synthesize": "mock", "mix": "ffmpeg_mix"}


# ---- môi trường của test: dữ liệu, cấu hình (thêm preset mock_alt), media ----

@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("e2e"), prefix="dubcore-e2e-")


@pytest.fixture(scope="module")
def env(root: Path) -> cs.ContractEnv:
    base = cs.make_contract_env(root / "data", "en", PROFILE)
    cfg = json.loads(json.dumps(base.cfg))
    presets = cfg.setdefault("presets", {}).setdefault("tts", {})
    presets[ALT_PRESET] = {"adapter": "mock", "params": ALT_PARAMS}
    path = root / "data" / "pipeline.e2e.yaml"
    path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return cs.ContractEnv(cfg=cfg, cfg_path=path, data_root=base.data_root, lang="en", profile=PROFILE)


def _video(root: Path, name: str, lines: list[mb.Line], duration: float = DURATION,
           music_amp: float | None = 0.05) -> Path:
    track = mb.write_wav(root / f"{name}.wav", mb.dialogue(lines, duration, music_amp=music_amp))
    return mb.make_video(root / f"{name}.mp4", duration, track)


# ---- runner giả lập ----

@dataclass
class Runner:
    """Phần runner và orchestrator làm quanh mỗi lệnh dubcore.run (không có CSDL: job.json là nguồn đúng)."""

    env: cs.ContractEnv
    job_dir: Path
    runs: list[cs.CliRun] = field(default_factory=list)

    def command(self, name: str, *, segments: list[str] | None = None,
                preset: str | None = None) -> list[str]:
        """Lệnh như runner dựng: registry.stage_command với options của job (tts, translate theo options)."""
        job = jobfile.load(self.job_dir)
        cmd = registry.stage_command(self.env.cfg, name, self.job_dir, PROFILE, preset=preset,
                                     segments=segments, job_options=job.get("options"))
        python = cmd[0] if Path(cmd[0]).is_file() else sys.executable   # máy không dựng venv riêng (CI)
        return [python, *cmd[1:]]

    def start(self, name: str, **kw: Any) -> cs.CliProcess:
        cmd = kw.pop("cmd", None) or self.command(name, **kw)
        return cs.CliProcess(cmd, self.env.child_env(DUB_PROFILE=PROFILE),
                             self.job_dir / jobfile.log_rel(name), cwd=self.job_dir)

    def call(self, name: str, *, expect: int = 0, export: bool = True, **kw: Any) -> cs.CliRun:
        if export and name in cs.STAGE_NAMES:
            cs.runner_export(self.job_dir)
        run = self.start(name, **kw).wait(timeout=600)
        self.runs.append(run)
        assert not run.bad_lines, f"kênh tiến độ có dòng không phải JSON: {run.bad_lines[:3]}"
        assert run.returncode == expect, run.describe()
        assert run.events and run.last["event"] in ("done", "error")
        assert run.events[0]["event"] == "started" or expect != 0   # lỗi cấu hình: chưa kịp báo started
        if expect == 0:
            assert run.last["event"] == "done" and run.last["adapter"] == EXPECTED_ADAPTER[name], run.last
            assert f"bắt đầu {name}" in (self.job_dir / jobfile.log_rel(name)).read_text(encoding="utf-8")
        assert cs.part_files(self.job_dir) == [], f"còn file tạm: {cs.part_files(self.job_dir)}"
        jobfile.load(self.job_dir, validate=True)     # runner kiểm job.json theo schema sau mỗi khâu
        return run


@dataclass
class Pipeline:
    """Một job đi qua cả hệ thống; mỗi bước chạy một lần, bước sau tự chạy các bước trước nó."""

    env: cs.ContractEnv
    root: Path
    job_dir: Path | None = None
    runner: Runner | None = None
    video: Path | None = None
    done: dict[str, Any] = field(default_factory=dict)
    failed: dict[str, BaseException] = field(default_factory=dict)

    STEPS = ("create", "extract", "separate", "asr", "diarize", "confirm", "approve_matrix", "translate",
             "approve_review", "tts", "mix", "retranslate", "shorten", "synthesize", "preview", "rerun_r2")

    def need(self, step: str) -> Any:
        for name in self.STEPS[:self.STEPS.index(step) + 1]:
            if name in self.failed:
                pytest.fail(f"bước {name} đã lỗi trước đó: {self.failed[name]!r}")
            if name not in self.done:
                try:
                    self.done[name] = getattr(self, f"_{name}")()
                except BaseException as e:
                    self.failed[name] = e
                    raise
        return self.done[step]

    @property
    def job(self) -> dict[str, Any]:
        assert self.job_dir is not None
        return jobfile.load(self.job_dir, validate=True)

    def edit(self) -> Any:
        assert self.job_dir is not None
        return jobfile.edit(self.job_dir, validate=True)

    # ---- các bước ----

    def _create(self) -> dict[str, Any]:
        self.video = _video(self.root, "phim_mau_01", LINES)
        job_id = cs.new_id("job")
        self.job_dir = self.env.data_root / "jobs" / job_id
        job = cs.api_initial_job(self.job_dir, self.video, self.env.cfg, options={"source_lang": "auto"})
        self.runner = Runner(self.env, self.job_dir)
        return job

    def _stage(self, name: str) -> cs.CliRun:
        assert self.runner is not None
        return self.runner.call(name)

    def _extract(self) -> cs.CliRun:
        return self._stage("extract")

    def _separate(self) -> cs.CliRun:
        return self._stage("separate")

    def _asr(self) -> cs.CliRun:
        return self._stage("asr")

    def _diarize(self) -> cs.CliRun:
        run = self._stage("diarize")
        assert self.job_dir is not None
        cs.set_status(self.job_dir, "awaiting_speakers")      # orchestrator: diarize done thì dừng chờ
        return run

    def _confirm(self) -> cs.CliRun:
        """PATCH speakers (tên, giọng) rồi POST speakers/confirm: task address_suggest."""
        assert self.job_dir is not None and self.runner is not None
        cs.api_confirm_speakers(self.job_dir, NAMES, {"SPK_0": {"voice_mode": "clone"},
                                                       "SPK_1": {"voice_mode": "clone_per_line"}})
        return self.runner.call("address_suggest")

    def _approve_matrix(self) -> int:
        """PUT address-matrix (Nhân vật 2 gọi Lão Trương là "ông") rồi approve: job queued, chờ translate."""
        assert self.job_dir is not None
        return cs.api_approve_matrix(self.job_dir, {("SPK_1", "SPK_0"): "ông", ("SPK_0", "SPK_1"): "cháu"})

    def _translate(self) -> cs.CliRun:
        run = self._stage("translate")
        assert self.job_dir is not None
        cs.set_status(self.job_dir, "awaiting_review")        # translate done -> luôn awaiting_review
        return run

    def _approve_review(self) -> dict[str, Any]:
        """PATCH segments/seg_00003 (sửa lời Việt) rồi POST approve: job queued, chờ tts."""
        with self.edit() as job:
            seg = job["segments"][2]
            seg["vi"] = "Tôi đã sửa câu này bằng tay."
            seg["vi_edited"] = True
            job["status"] = "queued"
            return dict(seg)

    def _tts(self) -> cs.CliRun:
        return self._stage("tts")

    def _mix(self) -> cs.CliRun:
        run = self._stage("mix")
        assert self.job_dir is not None
        cs.set_status(self.job_dir, "completed")              # mix done -> completed
        return run

    def _task(self, name: str, params: dict[str, dict[str, Any]]) -> cs.CliRun:
        """Runner ghi task_params của từng câu vào job.json rồi chạy một lô tác vụ lẻ."""
        assert self.runner is not None
        with self.edit() as job:
            job["task_params"] = params
        return self.runner.call(name, segments=list(params))

    def _retranslate(self) -> dict[str, Any]:
        before = self.job
        params = {"seg_00003": {"task_id": cs.new_id("task"), "hint": None}}
        return {"before": before, "params": params, "run": self._task("retranslate", params)}

    def _shorten(self) -> dict[str, Any]:
        before = self.job
        params = {"seg_00005": {"task_id": cs.new_id("task"), "max_chars": 12, "max_syllables": 3}}
        return {"before": before, "params": params, "run": self._task("shorten", params)}

    def _synthesize(self) -> dict[str, Any]:
        assert self.job_dir is not None
        before = self.job
        wavs = cs.snapshot_files(self.job_dir / jobfile.TTS_DIR, "*.wav")
        seg = before["segments"][2]
        params = {"seg_00003": {"task_id": cs.new_id("task"), "seed": 42, "duration_mode": 2,
                                "target_duration": round(seg["end"] - seg["start"], 2)}}
        return {"before": before, "wavs": wavs, "params": params, "run": self._task("synthesize", params)}

    def _preview(self) -> dict[str, Any]:
        """POST /tts/preview theo nhân vật: runner ghi file task vào voices/tmp rồi gọi preview."""
        assert self.job_dir is not None and self.runner is not None
        job = self.job
        tid = cs.new_id("task")
        sp = job["speakers"]["SPK_0"]
        out = self.job_dir / jobfile.TTS_TMP_DIR / f"{tid}.wav"
        task_file = self.env.data_root / "voices" / "tmp" / f"{tid}.json"
        task_file.write_text(json.dumps({"adapter": job["options"]["tts"]["adapter"], "items": [{
            "task_id": tid, "text": "Sao giờ anh mới tới?", "ref_audio": str(self.job_dir / sp["ref_audio"]),
            "ref_text": sp["ref_text"], "seed": 42, "out": str(out)}]}, ensure_ascii=False), encoding="utf-8")
        preset = job["options"]["tts"]["adapter"]
        cmd = registry.preview_command(self.env.cfg, task_file, PROFILE, preset=preset)
        cmd = [cmd[0] if Path(cmd[0]).is_file() else sys.executable, *cmd[1:]]
        run = cs.CliProcess(cmd, self.env.child_env(DUB_PROFILE=PROFILE), None).wait(timeout=600)
        assert run.returncode == 0 and not run.bad_lines, run.describe()
        return {"run": run, "task_id": tid, "out": out}

    def _rerun_r2(self) -> dict[str, Any]:
        """POST rerun {from_stage: tts, only_stale: true, options: {tts: {adapter: mock_alt}}} và đổi Nhân vật
        2 sang giọng thư viện: run_no 2, adapter mới nằm trong tts_hash nên mọi câu được sinh lại; mix ra
        r2."""
        assert self.job_dir is not None and self.runner is not None
        voice_id = cs.new_id("voice")
        shutil.copyfile(cs.MEDIA_DIR / "vi_ref_6s.wav", self.env.data_root / "voices" / f"{voice_id}.wav")
        vi_text = cs.media_manifest()["vi_ref_6s.wav"]["text"]
        burn = has_filter("subtitles")      # ffmpeg có libass thì đốt phụ đề vào hình ở lượt r2
        with self.edit() as job:
            job["options"] = deep_merge(job["options"], {"tts": {"adapter": ALT_PRESET},
                                                         "mix": {"burn_subtitles": burn}})
            job["speakers"]["SPK_1"].update(voice_mode="voice", voice_id=voice_id, voice_ref_text=vi_text,
                                            voice_ref_lang="vi")
            job.pop("task_params", None)
        cs.runner_export(self.job_dir, status="running", run_no=2, from_stage="tts", only_stale=True)
        before = self.job
        tts = self.runner.call("tts", export=False)
        mix = self.runner.call("mix", export=False)
        cs.set_status(self.job_dir, "completed")
        return {"before": before, "tts": tts, "mix": mix, "voice_id": voice_id, "burn": burn}


@pytest.fixture(scope="module")
def pipe(env: cs.ContractEnv, root: Path) -> Pipeline:
    return Pipeline(env, root)


# =====================================================================================================
# Đường chính
# =====================================================================================================

def test_api_creates_job_like_post_jobs(pipe: Pipeline) -> None:
    job = pipe.need("create")
    assert pipe.job_dir is not None
    assert job["status"] == "queued" and job["run_no"] == 1 and job["video"] == "input/source.mp4"
    assert job["speakers"] == {} and job["segments"] == [] and job["address_matrix"] is None
    assert job["options"]["tts"]["adapter"] == "indextts25_vi"          # mặc định của configs/pipeline.yaml
    assert job["options"]["translation"]["adapter"] == "llm_api"
    assert all((pipe.job_dir / d).is_dir() for d in cs.JOB_SUBDIRS)
    assert (pipe.job_dir / "input/source.mp4").is_file() and cs.part_files(pipe.job_dir) == []
    jobfile.load(pipe.job_dir, validate=True)


def test_runner_picks_venv_and_adapter_like_stage_command(pipe: Pipeline, env: cs.ContractEnv) -> None:
    pipe.need("create")
    assert pipe.runner is not None
    core = env.cfg["envs"]["core"]["python"]
    for stage in cs.STAGE_NAMES:
        cmd = registry.stage_command(env.cfg, stage, pipe.runner.job_dir, PROFILE,
                                     job_options=pipe.job["options"])
        assert cmd[0] == core and cmd[3] == stage and cmd[cmd.index("--profile") + 1] == PROFILE


def test_extract(pipe: Pipeline) -> None:
    pipe.need("extract")
    job = pipe.job
    assert job["duration"] == pytest.approx(DURATION, abs=0.05) and job["has_video"] is True
    assert pipe.job_dir is not None
    a16 = sf.info(str(pipe.job_dir / job["audio"]["source_16k"]))
    a44 = sf.info(str(pipe.job_dir / job["audio"]["source_44k"]))
    assert (a16.samplerate, a16.channels, a44.samplerate, a44.channels) == (16_000, 1, 44_100, 2)
    assert (pipe.job_dir / jobfile.THUMBNAIL).stat().st_size > 0


def test_separate(pipe: Pipeline) -> None:
    pipe.need("separate")
    job = pipe.job
    assert (job["vocals"], job["background"]) == (jobfile.VOCALS, jobfile.BACKGROUND)
    assert pipe.job_dir is not None
    for rel in (jobfile.VOCALS, jobfile.BACKGROUND):
        info = sf.info(str(pipe.job_dir / rel))
        assert (info.samplerate, info.channels) == (44_100, 2)
        assert info.frames / info.samplerate == pytest.approx(DURATION, abs=0.05)


def test_asr(pipe: Pipeline) -> None:
    pipe.need("asr")
    job = pipe.job
    assert job["source_lang"] == "en" and job["detected_lang"] == "en" and job["detected_lang_prob"] > 0.5
    segs = job["segments"]
    assert len(segs) == len(LINES)
    for want, seg in zip(LINES, segs):
        assert seg["start"] == pytest.approx(want.start, abs=0.06)
        assert seg["end"] == pytest.approx(want.end, abs=0.06)
        assert seg["words"] and seg["text"].strip()


def test_diarize_then_awaiting_speakers(pipe: Pipeline) -> None:
    pipe.need("diarize")
    job = pipe.job
    assert job["status"] == "awaiting_speakers"
    assert [s["speaker"] for s in job["segments"]] == ["SPK_0", "SPK_1"] * 4
    assert set(job["speakers"]) == {"SPK_0", "SPK_1"}
    assert job["speakers"]["SPK_0"]["gender"] == "male" and job["speakers"]["SPK_1"]["gender"] == "female"
    assert pipe.job_dir is not None
    for label, sp in job["speakers"].items():
        assert sp["name"] == label and sp["voice_mode"] == "clone"
        assert (pipe.job_dir / sp["ref_audio"]).is_file() and 3.0 <= sp["ref_duration"] <= 10.0


def test_speakers_confirm_runs_address_suggest(pipe: Pipeline) -> None:
    run = pipe.need("confirm")
    job = pipe.job
    assert {k: v["name"] for k, v in job["speakers"].items()} == NAMES
    matrix = job["address_matrix"]
    assert matrix["status"] == "ready" and matrix["version"] == 1 and matrix["approved_version"] is None
    assert {(c["from"], c["to"]) for c in matrix["cells"]} == {("SPK_0", "SPK_1"), ("SPK_0", "all"),
                                                                ("SPK_1", "SPK_0"), ("SPK_1", "all")}
    assert all(s["addressee"] in ("SPK_0", "SPK_1", "all") and s["addressee"] != s["speaker"]
               for s in job["segments"])
    assert all(isinstance(sp["relation"], dict) for sp in job["speakers"].values())
    assert run.last["summary"]["cells"] == 4


def test_matrix_approved_then_translate_awaiting_review(pipe: Pipeline) -> None:
    version = pipe.need("approve_matrix")
    pipe.need("translate")
    job = pipe.job
    assert version == 2 and job["address_matrix"]["approved_version"] == 2
    assert job["status"] == "awaiting_review"
    address = build_address_ctx(job)
    other = other_terms_for(job["address_matrix"])
    for seg in job["segments"]:
        assert seg["vi"].strip() and seg["vi_edited"] is False
        assert seg["vi_max_chars"] == vi_max_chars(seg["start"], seg["end"], 17)
        # ngân sách âm tiết theo giọng TTS của profile dev (mock 0,22 s/âm tiết), tối thiểu theo thời gian nói
        budget = compute_syllable_budget(seg, 0.22)
        assert (seg["vi_min_syllables"], seg["vi_max_syllables"]) == budget
        assert seg["translation"]["stale"] is False and seg["translation"]["matrix_version"] == 2
        assert seg["translation"].get("reviewed") is True      # mock soát lại bản dịch (ADR 1012)
        ctx = address[seg["id"]]
        mismatch = check_address(seg["text"], seg["vi"], ctx, other, "en")
        assert seg["flags"]["address_mismatch"] == mismatch
        if seg["speaker"] == "SPK_1" and ctx["addressee"] == "SPK_0" and has_second_person(seg["text"], "en"):
            assert "ông" in seg["vi"].lower(), seg      # ô đã sửa: Nhân vật 2 gọi Lão Trương là "ông"


def test_review_approve_then_tts(pipe: Pipeline) -> None:
    edited = pipe.need("approve_review")
    pipe.need("tts")
    job = pipe.job
    assert pipe.job_dir is not None
    for seg in job["segments"]:
        tts = seg["tts"]
        assert tts["audio"] == jobfile.tts_rel(seg["id"]) and seg["tts_stale"] is False and tts["run_no"] == 1
        assert tts["adapter"] == "mock" and tts["hash"]
        info = sf.info(str(pipe.job_dir / tts["audio"]))
        assert (info.samplerate, info.channels) == (24_000, 1)
        if seg["speaker"] == "SPK_1":   # clone_per_line: mẫu theo từng câu (hoặc lùi về mẫu nhân vật)
            assert tts["ref"]["source"] in ("line", "speaker")
    assert job["segments"][2]["vi"] == edited["vi"] and job["segments"][2]["vi_edited"] is True


def test_mix_outputs_r1(pipe: Pipeline) -> None:
    pipe.need("mix")
    job = pipe.job
    assert pipe.job_dir is not None and pipe.video is not None
    out = job["outputs"]
    assert out["run_no"] == 1 and out["tts_adapter"] == "mock" and job["status"] == "completed"
    video = pipe.job_dir / out["video"]
    assert out["video"] == "output/r1/dubbed.mp4" and out["dubbed_audio"] == "output/r1/vi_audio.wav"
    probe = cs.ffprobe(video)
    assert sorted(s["codec_type"] for s in probe["streams"]) == ["audio", "video"]
    source = float(cs.ffprobe(pipe.video)["format"]["duration"])
    assert abs(float(probe["format"]["duration"]) - source) <= 0.1
    loud = cs.ebur128_measure(pipe.job_dir / out["dubbed_audio"])
    # độ to đích theo tiếng gốc (stages.mix.loudness_target: source, docs/adr/1015)
    assert loud["i"] == pytest.approx(out.get("loudness_target", -16.0), abs=1.0) and loud["tp"] <= -1.0
    assert out["loudness_lufs"] == pytest.approx(loud["i"], abs=0.2)
    for seg in job["segments"]:
        assert seg["tts"]["total_speedup"] * seg["tts"]["mix_atempo"] <= 1.3 + 1e-6
        assert (pipe.job_dir / "mix" / "vi_voice.wav").is_file()


def test_task_retranslate(pipe: Pipeline) -> None:
    res = pipe.need("retranslate")
    [done] = res["run"].of("segment_done")
    assert done["segment_id"] == "seg_00003" and done["task_id"] == res["params"]["seg_00003"]["task_id"]
    job = pipe.job
    seg = job["segments"][2]
    assert seg["vi"] != "Tôi đã sửa câu này bằng tay." and seg["vi_edited"] is False
    assert seg["tts_stale"] is True and seg["translation"]["stale"] is False
    others = [(a, b) for a, b in zip(res["before"]["segments"], job["segments"]) if b["id"] != 3]
    assert all(a == b for a, b in others)


def test_task_shorten(pipe: Pipeline) -> None:
    res = pipe.need("shorten")
    [done] = res["run"].of("segment_done")
    before = res["before"]["segments"][4]
    assert done["segment_id"] == "seg_00005" and done["previous_vi"] == before["vi"]
    seg = pipe.job["segments"][4]
    n = count_syllables(seg["vi"])
    assert seg["vi"] == done["vi"] and n <= count_syllables(before["vi"])
    assert seg["flags"]["too_long"] == (n > 3) == done["still_too_long"] and seg["vi_max_syllables"] == 3
    if seg["vi"] != before["vi"]:
        assert seg["tts_stale"] is True


def test_task_synthesize_only_requested_line(pipe: Pipeline) -> None:
    res = pipe.need("synthesize")
    [done] = res["run"].of("segment_done")
    assert done["segment_id"] == "seg_00003" and done["audio"] == "tts/3.wav"
    job = pipe.job
    assert pipe.job_dir is not None
    wavs = cs.snapshot_files(pipe.job_dir / jobfile.TTS_DIR, "*.wav")
    for old, new in zip(res["before"]["segments"], job["segments"]):
        if new["id"] == 3:
            assert new["tts"]["seed"] == 42 and new["tts_stale"] is False
        else:
            assert new["tts"] == old["tts"] and wavs[f"{new['id']}.wav"] == res["wavs"][f"{new['id']}.wav"]


def test_task_preview(pipe: Pipeline) -> None:
    res = pipe.need("preview")
    [done] = res["run"].of("task_done")
    assert done["task_id"] == res["task_id"] and done["duration"] > 0 and done["adapter"] == "mock"
    info = sf.info(str(res["out"]))
    assert (info.samplerate, info.channels) == (24_000, 1)


def test_rerun_from_tts_with_other_preset_outputs_r2(pipe: Pipeline) -> None:
    res = pipe.need("rerun_r2")
    job = pipe.job
    assert pipe.job_dir is not None
    assert job["run"] == {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    assert res["tts"].last["preset"] == ALT_PRESET
    for seg in job["segments"]:   # adapter nằm trong tts_hash: mọi câu được sinh lại dù only_stale
        assert seg["tts"]["adapter"] == ALT_PRESET and seg["tts"]["run_no"] == 2
        old = next(s for s in res["before"]["segments"] if s["id"] == seg["id"])
        assert seg["tts"]["hash"] != old["tts"]["hash"]
    out = job["outputs"]
    assert out["run_no"] == 2 and out["tts_adapter"] == ALT_PRESET
    assert out["video"] == "output/r2/dubbed.mp4" and (pipe.job_dir / out["video"]).is_file()
    assert (pipe.job_dir / "output/r1/dubbed.mp4").is_file()          # r1 giữ để so sánh
    assert pipe.video is not None
    probe = cs.ffprobe(pipe.job_dir / out["video"])
    assert sorted(s["codec_type"] for s in probe["streams"]) == ["audio", "video"]
    source = float(cs.ffprobe(pipe.video)["format"]["duration"])
    assert abs(float(probe["format"]["duration"]) - source) <= 0.1
    if res["burn"]:   # phụ đề đốt vào hình: luồng hình mã hoá lại, phụ đề dựng từ job.json
        srt = (pipe.job_dir / "mix" / "subtitles.srt").read_text(encoding="utf-8")
        assert all(seg["vi"].strip()[:10] in srt for seg in job["segments"])
    loud = cs.ebur128_measure(pipe.job_dir / out["dubbed_audio"])
    # độ to đích theo tiếng gốc (stages.mix.loudness_target: source, docs/adr/1015)
    assert loud["i"] == pytest.approx(out.get("loudness_target", -16.0), abs=1.0) and loud["tp"] <= -1.0


# =====================================================================================================
# Đường lỗi
# =====================================================================================================

def _new_job(env: cs.ContractEnv, media: Path, **options: Any) -> Runner:
    job_dir = env.data_root / "jobs" / cs.new_id("job")
    cs.api_initial_job(job_dir, media, env.cfg, options=options or None)
    return Runner(env, job_dir)


def test_silent_video_fails_asr_with_no_speech(env: cs.ContractEnv, root: Path) -> None:
    runner = _new_job(env, _video(root, "lang_im", [], music_amp=None))
    runner.call("extract")
    runner.call("separate")
    run = runner.call("asr", expect=12)
    assert run.last["code"] == "NO_SPEECH_DETECTED"
    assert run.last["details"]["adapter_code"] == "NO_SPEECH_DETECTED"
    assert run.last["exit_code"] == 12 and jobfile.load(runner.job_dir)["segments"] == []


def test_corrupt_upload_fails_extract_with_ffmpeg_failed(env: cs.ContractEnv, root: Path) -> None:
    bad = root / "hong.mp4"
    bad.write_bytes(b"\x00\x01" * 8192)
    runner = _new_job(env, bad)
    run = runner.call("extract", expect=14)
    assert run.last["code"] == "FFMPEG_FAILED" and run.last["details"]["adapter_code"] == "FFMPEG_FAILED"
    assert "duration" not in jobfile.load(runner.job_dir)


def test_unknown_preset_maps_to_invalid_adapter_params(pipe: Pipeline, env: cs.ContractEnv) -> None:
    """Runner: stage_command báo INVALID_ADAPTER_PARAMS ngay khi dựng lệnh. Tiến trình con: preset lạ (tham
    số --preset hay options.tts.adapter) thoát 11, MODEL_LOAD_FAILED, details.adapter_code
    INVALID_ADAPTER_PARAMS."""
    pipe.need("mix")
    assert pipe.job_dir is not None
    job_dir = env.data_root / "jobs" / cs.new_id("job")
    shutil.copytree(pipe.job_dir, job_dir)
    with jobfile.edit(job_dir) as job:
        job["job_id"] = job_dir.name
        job["options"]["tts"]["adapter"] = "khong_co"
    with pytest.raises(AdapterError) as ei:
        registry.stage_command(env.cfg, "tts", job_dir, PROFILE, job_options=jobfile.load(job_dir)["options"])
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"
    runner = Runner(env, job_dir)
    python = env.cfg["envs"]["core"]["python"]
    python = python if Path(python).is_file() else sys.executable
    base = [python, "-m", "dubcore.run", "tts", "--job-dir", str(job_dir), "--profile", PROFILE]
    for cmd in (base, [*base, "--preset", "khong_co_preset"]):
        run = runner.call("tts", cmd=cmd, expect=11)
        assert run.last["code"] == "MODEL_LOAD_FAILED"
        assert run.last["details"]["adapter_code"] == "INVALID_ADAPTER_PARAMS"


@pytest.fixture(scope="module")
def long_job(env: cs.ContractEnv, root: Path) -> Path:
    """Job 3 phút đã qua extract và separate, có giọng Việt giả cho 40 câu: khâu đủ lâu để huỷ giữa chừng."""
    duration = 180.0
    lines = [mb.Line(1.0 + 4.4 * k, 2.4, 130 if k % 2 == 0 else 225) for k in range(40)]
    runner = _new_job(env, _video(root, "dai_3_phut", lines, duration))
    runner.call("extract")
    runner.call("separate")
    with jobfile.edit(runner.job_dir) as job:
        job["speakers"] = {"SPK_0": {"name": "Lão Trương", "voice_mode": "clone"},
                           "SPK_1": {"name": "Nhân vật 2", "voice_mode": "clone"}}
        segs = []
        for k, ln in enumerate(lines, start=1):
            mb.tts_clip(runner.job_dir / jobfile.tts_rel(k), ln.duration * 0.9, seed=k)
            segs.append({"id": k, "start": round(ln.start, 2), "end": round(ln.end, 2), "text": f"line {k}",
                         "speaker": f"SPK_{(k - 1) % 2}", "vi": f"Câu số {k}.",
                         "tts": {"audio": jobfile.tts_rel(k), "adapter": "mock", "duration": 2.16,
                                 "target_duration": 2.4, "duration_mode": 2, "strategy": "native",
                                 "speed": 1.0, "total_speedup": 1.0, "attempts": 1, "seed": 1,
                                 "hash": f"h{k}"}})
        job["segments"] = segs
    return runner.job_dir


@pytest.mark.parametrize(("stage", "at", "delay"), [("extract", 0.0, 0.15), ("separate", 0.3, 0.0),
                                                   ("mix", 0.5, 0.0)])
def test_sigterm_mid_stage_leaves_no_part_files(stage: str, at: float, delay: float, env: cs.ContractEnv,
                                                long_job: Path, root: Path) -> None:
    """Runner huỷ job (SIGTERM cho nhóm tiến trình) khi khâu đang chạy được một phần: tiến trình dừng trong
    5 giây với mã 143, không còn ffmpeg mồ côi, không còn file .part, job.json vẫn hợp lệ."""
    job_dir = root / "cancel" / stage / long_job.name
    if job_dir.exists():
        shutil.rmtree(job_dir)
    shutil.copytree(long_job, job_dir)
    runner = Runner(env, job_dir)
    cs.runner_export(job_dir)
    proc = runner.start(stage)
    ev = proc.wait_event(lambda e: e.get("event") == "progress" and float(e.get("progress") or 0) >= at,
                         timeout=300)
    if delay:
        time.sleep(delay)            # extract: chờ ffmpeg chạy hẳn (tiến độ 0 báo trước khi gọi ffmpeg)
    assert ev is not None and proc.proc.poll() is None, "khâu xong trước khi kịp huỷ"
    sent = proc.terminate_group()
    run = proc.wait(timeout=60)
    assert time.monotonic() - sent <= cs.SIGTERM_LIMIT_S
    assert run.returncode == 143, run.describe()
    deadline = time.monotonic() + 2.0
    while proc.group_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not proc.group_alive(), "còn ffmpeg chạy sau khi huỷ"
    assert cs.part_files(job_dir) == [], f"còn file tạm sau khi huỷ: {cs.part_files(job_dir)}"
    jobfile.load(job_dir, validate=True)
    if stage == "extract":   # extract chưa xong thì chưa có khối audio mới; job.json giữ bản cũ hợp lệ
        assert jobfile.load(job_dir)["duration"] == jobfile.load(long_job)["duration"]


def test_stage_resumes_after_cancel(env: cs.ContractEnv, long_job: Path, root: Path) -> None:
    """Khâu dở về pending; chạy lại sau khi huỷ thì xong bình thường (không bị file dở chặn)."""
    job_dir = root / "resume" / long_job.name
    shutil.copytree(long_job, job_dir)
    runner = Runner(env, job_dir)
    cs.runner_export(job_dir)
    proc = runner.start("mix")
    proc.wait_event(lambda e: e.get("event") == "progress" and float(e.get("progress") or 0) >= 0.3,
                    timeout=300)
    proc.terminate_group()
    assert proc.wait(timeout=60).returncode == 143
    runner.call("mix")
    out = jobfile.load(job_dir)["outputs"]
    assert out["run_no"] == 1 and (job_dir / out["video"]).is_file()

