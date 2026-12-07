"""Kiểm thử chung cho mọi adapter, tầng tiến trình con: ``<python của venv adapter> -m dubcore.run <khâu>
--job-dir <job_min>`` như runner gọi (stdout là kênh tiến độ, stderr ghi vào logs/{khâu}.log, nhóm tiến
trình riêng). Mục [Tiến trình con] của "Kiểm thử chung cho mọi adapter": thoát 0, job.json hợp lệ theo
job.schema.json và ghi nguyên tử, chạy lại cho cùng kết quả, SIGTERM dừng trong 5 giây (không còn file .part),
DUBCORE_FAKE_OOM=1 ra mã 10, mọi dòng kênh tiến độ là JSON, print của thư viện nằm trong log; cùng các mục
theo khâu (extract, separate, asr, diarize, translate, tts, mix) kiểm trên kết quả của tiến trình con."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Callable

import contract_support as cs
import numpy as np
import pytest
import soundfile as sf
import yaml

from dubcore.audio.words import split_words
from dubcore.core import jobfile, registry
from dubcore.core.audio_utils import audio_info, speech_span
from dubcore.core.config import deep_merge
from dubcore.core.interfaces import AdapterError, Stage
from dubcore.translate.address import check_address, other_terms_for
from dubcore.translate.api import build_address_ctx, capabilities_of, is_suggester
from dubcore.translate.budget import count_syllables
from dubcore.translate.core import vi_max_chars
from dubcore.translate.prompts import has_han

RUN_TIMEOUT = 1800.0
SIGTERM_EXIT = 143                      # SystemExit(128 + SIGTERM) của dubcore.run


# ---- chạy như runner ----

def _args(case: cs.AdapterCase, job_dir: Path, oom_level: int | None = None) -> list[str]:
    assert case.res is not None
    level = case.res.oom_level if oom_level is None else oom_level
    args = ["--job-dir", str(job_dir), "--profile", case.res.profile]
    if case.res.preset:
        args += ["--preset", case.res.preset]
    if level:
        args += ["--oom-level", str(level)]
    return args


def _job(job_min: cs.JobMin, case: cs.AdapterCase, root: Path, snapshot: str | None = None,
         job_id: str = "job_c0ntract") -> Path:
    """Bản sao job_min trước khâu của adapter, áp tuỳ chọn job của khối YAML (ví dụ diarize.enabled=false),
    rồi ghi trạng thái và khối run như runner xuất ra trước khâu."""
    assert case.res is not None
    job_dir = job_min.input_for(snapshot or case.cli_stage.value, root, job_id=job_id)
    if case.res.job_options:
        with jobfile.edit(job_dir) as job:
            job["options"] = deep_merge(job.get("options") or {}, case.res.job_options)
    cs.runner_export(job_dir)
    return job_dir


def _run(env: cs.ContractEnv, case: cs.AdapterCase, job_dir: Path, command: str | None = None,
         args: list[str] | None = None, extra_env: dict[str, str] | None = None) -> cs.CliRun:
    python = cs.cli_python(env, case)
    assert python is not None
    assert case.res is not None
    child = env.child_env(DUB_PROFILE=case.res.profile, **(extra_env or {}))
    command = command or case.cli_stage.value
    return cs.run_cli(python, command, args if args is not None else _args(case, job_dir), child, job_dir,
                      timeout=RUN_TIMEOUT)


def _clean_run(run: cs.CliRun, case: cs.AdapterCase, job_dir: Path, command: str | None = None) -> None:
    """Thoát 0, kênh tiến độ chỉ có JSON (print của thư viện đã sang log), dòng đầu started, dòng cuối done,
    log của khâu có dòng của dubcore.run, job.json hợp lệ, không còn file .part."""
    assert case.res is not None
    command = command or case.cli_stage.value
    assert run.returncode == 0, run.describe()
    assert not run.bad_lines, f"kênh tiến độ có dòng không phải JSON: {run.bad_lines[:5]}"
    assert run.events and run.events[0]["event"] == "started", run.events[:2]
    assert run.last["event"] == "done", run.describe()
    assert run.events[0]["adapter"] == run.last["adapter"] == case.res.stage_block["adapter"]
    assert run.last["command"] == command and isinstance(run.last["elapsed_sec"], (int, float))
    for ev in run.of("progress"):
        assert 0.0 <= ev["progress"] <= 1.0 and (ev["message"] is None or isinstance(ev["message"], str))
    log = job_dir / jobfile.log_rel(command)
    assert log.is_file() and f"bắt đầu {command}" in log.read_text(encoding="utf-8", errors="replace")
    assert cs.part_files(job_dir) == [], f"còn file tạm: {cs.part_files(job_dir)}"
    jobfile.load(job_dir, validate=True)


# ---- kiểm kết quả từng khâu ----

def _check_extract(case: cs.AdapterCase, job_dir: Path, env: cs.ContractEnv) -> None:
    job = jobfile.load(job_dir)
    media = jobfile.abs_path(job_dir, job["video"])
    want = float(cs.ffprobe(media)["format"]["duration"])
    assert abs(job["duration"] - want) <= 0.011 and job["has_video"] is True
    a16 = sf.info(str(jobfile.abs_path(job_dir, job["audio"]["source_16k"])))
    a44 = sf.info(str(jobfile.abs_path(job_dir, job["audio"]["source_44k"])))
    assert (a16.samplerate, a16.channels) == (16_000, 1) and (a44.samplerate, a44.channels) == (44_100, 2)
    for info in (a16, a44):
        assert abs(info.frames / info.samplerate - want) <= 0.010
    assert job["audio"]["thumbnail"] == jobfile.THUMBNAIL and (job_dir / jobfile.THUMBNAIL).stat().st_size > 0


def _check_separate(case: cs.AdapterCase, job_dir: Path, env: cs.ContractEnv) -> None:
    job = jobfile.load(job_dir)
    assert (job["vocals"], job["background"]) == (jobfile.VOCALS, jobfile.BACKGROUND)
    src, _ = sf.read(str(job_dir / jobfile.AUDIO_44K), dtype="float64", always_2d=True)
    stems = []
    for rel in (jobfile.VOCALS, jobfile.BACKGROUND):
        info = sf.info(str(job_dir / rel))
        assert (info.samplerate, info.channels) == (44_100, 2)
        assert abs(info.frames - len(src)) <= 0.010 * 44_100
        x, _ = sf.read(str(job_dir / rel), dtype="float64", always_2d=True)
        stems.append(x[:len(src)])
    err = src[:len(stems[0])] - (stems[0] + stems[1])
    snr = 10 * math.log10(float(np.sum(src ** 2)) / max(float(np.sum(err ** 2)), 1e-20))
    assert snr > 20.0, f"vocals + bgm lệch bản gốc: SNR {snr:.1f} dB"


def _check_asr(case: cs.AdapterCase, job_dir: Path, env: cs.ContractEnv) -> None:
    job = jobfile.load(job_dir)
    duration = float(job["duration"])
    segs = job["segments"]
    assert segs and [s["id"] for s in segs] == list(range(1, len(segs) + 1))
    assert [s["start"] for s in segs] == sorted(s["start"] for s in segs)
    for s in segs:
        assert 0.0 <= s["start"] < s["end"] <= duration + 0.01 and s["text"].strip()
        for w in s["words"]:
            assert s["start"] - 0.02 <= w["start"] <= w["end"] <= s["end"] + 0.02
        assert isinstance(s["flags"]["low_confidence"], bool)
        assert not s.get("speaker") and not s.get("vi")
    assert job["source_lang"] in ("en", "zh")
    assert job["detected_lang"] == job["source_lang"] and 0.0 <= job["detected_lang_prob"] <= 1.0
    if not case.is_mock:
        assert job["source_lang"] == env.lang


def _norm_text(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _check_diarize(case: cs.AdapterCase, job_dir: Path, env: cs.ContractEnv) -> None:
    job = jobfile.load(job_dir)
    segs, speakers = job["segments"], job["speakers"]
    labels = sorted(speakers, key=lambda lab: int(lab.split("_")[1]))
    assert labels == [f"SPK_{i}" for i in range(len(labels))], labels
    totals = {lab: sum(s["end"] - s["start"] for s in segs if s["speaker"] == lab) for lab in labels}
    assert all(totals[a] >= totals[b] - 0.01 for a, b in zip(labels, labels[1:])), totals
    if case.name == "single_speaker" or not ((job["options"].get("diarize") or {}).get("enabled", True)):
        assert labels == ["SPK_0"]
    assert job["address_matrix"] is None
    for s in segs:
        assert s["speaker"] in speakers and s.get("addressee") is None
        assert isinstance(s["flags"]["overlap"], bool)
    for lab, sp in speakers.items():
        mine = [s for s in segs if s["speaker"] == lab]
        others = [s for s in segs if s["speaker"] != lab]
        assert sp["segment_count"] == len(mine)
        assert sp["total_speech"] == pytest.approx(totals[lab], abs=0.02)
        assert sp["voice_mode"] in ("clone", "voice") and sp["ref_source"] == "auto"
        assert sp["ref_audio"] == jobfile.ref_rel(lab), sp
        wav = job_dir / sp["ref_audio"]
        assert 3.0 - 0.05 <= sp["ref_duration"] <= 10.0 + 0.05, (lab, sp["ref_duration"])
        assert audio_info(wav).duration == pytest.approx(sp["ref_duration"], abs=0.05)
        words: list[str] = []
        for span in sp["ref_spans"]:
            a, b = span["start"], span["end"]
            assert any(s["start"] - 0.02 <= a and b <= s["end"] + 0.02 for s in mine), \
                f"{lab}: đoạn mẫu {span} không nằm trong câu của chính nhân vật"
            for o in others:
                assert min(b, o["end"]) - max(a, o["start"]) <= 0.02, \
                    f"{lab}: đoạn mẫu {span} chồng câu {o['id']}"
            for s in mine:
                words += [w["w"] for w in s["words"] if w["start"] >= a - 0.02 and w["end"] <= b + 0.02]
        assert _norm_text(sp["ref_text"] or "") == _norm_text("".join(words)), \
            f"{lab}: ref_text {sp['ref_text']!r} không khớp words trong các đoạn mẫu"
        assert sp["ref_lang"] == job["source_lang"]


def _check_translate(case: cs.AdapterCase, job_dir: Path, env: cs.ContractEnv) -> None:
    job = jobfile.load(job_dir)
    matrix = job["address_matrix"]
    max_cps = float(job["options"]["translation"]["max_chars_per_second"])
    address = build_address_ctx(job)
    other = other_terms_for(matrix)
    for s in job["segments"]:
        assert isinstance(s["vi"], str) and s["vi"].strip() and not has_han(s["vi"]), s
        assert s["vi_max_chars"] == vi_max_chars(s["start"], s["end"], max_cps)
        # translation còn có reviewed/review khi adapter soát lại bản dịch (ADR 1012)
        assert s["translation"]["stale"] is False and s["translation"]["matrix_version"] == matrix["version"]
        assert s["vi_edited"] is False
        # ngân sách âm tiết (ADR 0993): cờ độ dài theo số âm tiết đọc ra so với [min, max] âm tiết của câu
        low, high = s["vi_min_syllables"], s["vi_max_syllables"]
        assert 1 <= low <= high
        n = count_syllables(s["vi"])
        assert s["flags"]["too_long"] == (n > high) and s["flags"]["too_short"] == (n < low), s
        ctx = address.get(s["id"])
        want = ctx is not None and check_address(s["text"], s["vi"], ctx, other, job["source_lang"])
        assert s["flags"]["address_mismatch"] == want, s


def _preset_label(case: cs.AdapterCase) -> str:
    assert case.res is not None
    return case.res.preset or str(case.res.stage_block["adapter"])


def _check_tts(case: cs.AdapterCase, job_dir: Path, env: cs.ContractEnv) -> None:
    job = jobfile.load(job_dir)
    duration = (case.res.stage_block.get("duration") or {}) if case.res else {}
    budget = float(duration.get("max_total_speedup", 1.3))
    for s in job["segments"]:
        tts = s["tts"]
        assert tts["audio"] == jobfile.tts_rel(s["id"]) and s["tts_stale"] is False
        info = sf.info(str(job_dir / tts["audio"]))
        assert (info.samplerate, info.channels, info.subtype) == (24_000, 1, "PCM_16")
        assert tts["adapter"] == _preset_label(case) and tts["hash"] and tts["run_no"] == 1
        assert tts["duration"] == pytest.approx(speech_span(job_dir / tts["audio"]), abs=0.02)
        # khe = cửa sổ nói; câu dài hơn được lấn tối đa 0,4 s vào khoảng trống sau (docs/adr/1025)
        slot = round(s["end"] - s["start"], 2)
        assert slot - 1e-9 <= tts["target_duration"] <= slot + 0.4 + 1e-9
        assert tts["duration_mode"] == job["options"]["tts"]["duration_mode"]
        assert 1.0 - 1e-9 <= tts["speed"] and tts["total_speedup"] * tts["speed"] <= budget + 1e-6
        assert isinstance(s["flags"]["too_long"], bool)


def _check_mix(case: cs.AdapterCase, job_dir: Path, env: cs.ContractEnv) -> None:
    job = jobfile.load(job_dir)
    out = job["outputs"]
    assert out["run_no"] == 1 and out["video"] == jobfile.output_rel(1, jobfile.OUTPUT_VIDEO)
    assert out["dubbed_audio"] == jobfile.output_rel(1, jobfile.OUTPUT_AUDIO)
    adapters = {s["tts"]["adapter"] for s in job["segments"] if s.get("tts")}
    assert out["tts_adapter"] in adapters
    probe = cs.ffprobe(job_dir / out["video"])
    kinds = sorted(st["codec_type"] for st in probe["streams"])
    assert kinds == ["audio", "video"], kinds
    source = cs.ffprobe(jobfile.abs_path(job_dir, job["video"]))
    v_src = [float(st["duration"]) for st in source["streams"] if st["codec_type"] == "video"][0]
    assert abs(float(probe["format"]["duration"]) - v_src) <= 0.05, (probe["format"]["duration"], v_src)
    target = float((case.res.stage_block.get("params") or {}).get("loudnorm_i", -16.0)) if case.res else -16.0
    # loudness_target "source": độ to đích theo tiếng gốc, khâu mix ghi số thực dùng (docs/adr/1015)
    target = float(out.get("loudness_target", target))
    loud = cs.ebur128_measure(job_dir / out["dubbed_audio"])
    assert loud["i"] == pytest.approx(target, abs=1.0)
    assert loud["tp"] <= -1.0
    assert out["loudness_lufs"] == pytest.approx(loud["i"], abs=0.2)
    for s in job["segments"]:
        tts = s.get("tts")
        if tts:
            assert tts["total_speedup"] * tts["mix_atempo"] <= 1.3 + 1e-6, s["id"]
            assert tts["speed"] == tts["mix_atempo"] == out["applied_speed"][str(s["id"])]


STAGE_CHECKS: dict[Stage, Callable[[cs.AdapterCase, Path, cs.ContractEnv], None]] = {
    Stage.EXTRACT: _check_extract, Stage.SEPARATE: _check_separate, Stage.ASR: _check_asr,
    Stage.DIARIZE: _check_diarize, Stage.TRANSLATE: _check_translate, Stage.TTS: _check_tts,
    Stage.MIX: _check_mix,
}


# =====================================================================================================
# Mọi adapter
# =====================================================================================================

def test_cli_runs_like_runner_and_is_idempotent(cli_case: cs.AdapterCase, contract_env: cs.ContractEnv,
                                                job_min: cs.JobMin, work: Path) -> None:
    """Thoát 0; job.json hợp lệ, được thay nguyên tử (inode mới); kết quả đúng hợp đồng của khâu; chạy lần
    hai thoát 0 và job.json như lần một."""
    case = cli_case
    job_dir = _job(job_min, case, work)
    inode = (job_dir / jobfile.JOB_FILE).stat().st_ino
    first = _run(contract_env, case, job_dir)
    _clean_run(first, case, job_dir)
    assert (job_dir / jobfile.JOB_FILE).stat().st_ino != inode, "job.json không được ghi bằng os.replace"
    STAGE_CHECKS[case.cli_stage](case, job_dir, contract_env)
    after_first = jobfile.load(job_dir)
    second = _run(contract_env, case, job_dir)
    _clean_run(second, case, job_dir)
    assert jobfile.load(job_dir) == after_first, "chạy lại khâu cho kết quả khác"


def _sigterm_once(env: cs.ContractEnv, case: cs.AdapterCase, job_dir: Path,
                  trigger: Callable[[dict[str, Any]], bool]) -> tuple[cs.CliRun, float, cs.CliProcess]:
    python = cs.cli_python(env, case)
    assert python is not None and case.res is not None
    proc = cs.CliProcess(cs.dubcore_cmd(python, case.cli_stage.value, *_args(case, job_dir)),
                         env.child_env(DUB_PROFILE=case.res.profile),
                         job_dir / jobfile.log_rel(case.cli_stage.value), cwd=job_dir)
    proc.wait_event(trigger, timeout=600)
    sent = proc.terminate_group()
    run = proc.wait(timeout=60)
    return run, time.monotonic() - sent, proc


def test_cli_sigterm_stops_within_5s_without_part_files(cli_case: cs.AdapterCase,
                                                        contract_env: cs.ContractEnv, job_min: cs.JobMin,
                                                        work: Path) -> None:
    """SIGTERM cho nhóm tiến trình (như runner huỷ job): thoát trong 5 giây với mã 143, không còn tiến trình
    con mồ côi, không còn file .part, job.json vẫn đọc được và hợp lệ."""
    case = cli_case
    triggers: list[Callable[[dict[str, Any]], bool]] = [
        lambda e: e.get("event") == "progress",          # khâu đã bắt đầu làm việc
        lambda e: e.get("event") == "started",           # khâu quá nhanh: huỷ ngay khi tiến trình báo started
    ]
    for k, trigger in enumerate(triggers):
        job_dir = _job(job_min, case, work / f"try{k}")
        run, waited, proc = _sigterm_once(contract_env, case, job_dir, trigger)
        if run.returncode == 0 and k + 1 < len(triggers):
            continue                                      # xong trước khi tín hiệu tới: thử huỷ sớm hơn
        assert run.returncode == SIGTERM_EXIT, run.describe()
        assert waited <= cs.SIGTERM_LIMIT_S, f"dừng sau {waited:.1f} s"
        deadline = time.monotonic() + 2.0
        while proc.group_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not proc.group_alive(), "còn tiến trình con (ffmpeg...) chạy sau khi huỷ"
        assert cs.part_files(job_dir) == [], f"còn file tạm sau khi huỷ: {cs.part_files(job_dir)}"
        jobfile.load(job_dir, validate=True)
        return
    pytest.fail("khâu xong trước khi kịp gửi SIGTERM ở mọi lần thử")


def test_cli_fake_oom_exits_10_then_degraded_rerun_passes(cli_case: cs.AdapterCase,
                                                          contract_env: cs.ContractEnv, job_min: cs.JobMin,
                                                          work: Path) -> None:
    """DUBCORE_FAKE_OOM giả lập OOM ở lần chạy đầu: mã thoát 10, dòng error GPU_OUT_OF_MEMORY kèm profile và
    oom_level; runner chạy lại với --oom-level tăng 1 (áp oom_fallback) thì qua."""
    case = cli_case
    assert case.res is not None
    level = case.res.oom_level
    job_dir = _job(job_min, case, work)
    oom = _run(contract_env, case, job_dir, extra_env={"DUBCORE_FAKE_OOM": str(level + 1)})
    assert oom.returncode == 10, oom.describe()
    assert oom.last["event"] == "error" and oom.last["code"] == "GPU_OUT_OF_MEMORY"
    assert oom.last["details"]["adapter_code"] == "GPU_OUT_OF_MEMORY"
    assert oom.last["details"]["profile"] == case.res.profile and oom.last["details"]["oom_level"] == level
    assert not oom.bad_lines and cs.part_files(job_dir) == []
    # oom_fallback có thể đổi adapter sang venv khác: chạy lại bằng python của venv adapter ở mức mới.
    python, venv = cs.oom_retry_python(contract_env, case, level + 1)
    if python is None:
        pytest.skip(f"oom_fallback ở oom_level {level + 1} cần venv {venv} chưa dựng: "
                    f"scripts/build_envs.sh {venv}")
    child = contract_env.child_env(DUB_PROFILE=case.res.profile, DUBCORE_FAKE_OOM=str(level + 1))
    again = cs.run_cli(python, case.cli_stage.value, _args(case, job_dir, oom_level=level + 1), child,
                       job_dir, timeout=RUN_TIMEOUT)
    assert again.returncode == 0, again.describe()
    jobfile.load(job_dir, validate=True)


# =====================================================================================================
# extract
# =====================================================================================================

def test_cli_extract_audio_only_and_corrupt(cli_extract_case: cs.AdapterCase, contract_env: cs.ContractEnv,
                                            contract_media: cs.ContractMedia, work: Path) -> None:
    """File chỉ có tiếng: has_video=false, không có thumbnail. File hỏng: FFMPEG_FAILED, mã thoát 14."""
    case = cli_extract_case
    job_dir = work / cs.new_id("job")
    cs.api_initial_job(job_dir, contract_media.audio_only, contract_env.cfg)
    cs.runner_export(job_dir)
    run = _run(contract_env, case, job_dir)
    _clean_run(run, case, job_dir)
    job = jobfile.load(job_dir)
    assert job["has_video"] is False and job["audio"]["thumbnail"] is None
    assert not (job_dir / jobfile.THUMBNAIL).exists()
    bad = work / "hong.mp4"
    bad.write_bytes(b"\x00" * 4096)
    job_dir = work / cs.new_id("job")
    cs.api_initial_job(job_dir, bad, contract_env.cfg)
    cs.runner_export(job_dir)
    run = _run(contract_env, case, job_dir)
    assert run.returncode == 14, run.describe()
    assert run.last["code"] == "FFMPEG_FAILED" and run.last["details"]["adapter_code"] == "FFMPEG_FAILED"
    assert run.last["details"]["adapter"] == _preset_label(case)
    assert cs.part_files(job_dir) == [] and "duration" not in jobfile.load(job_dir)


# =====================================================================================================
# asr
# =====================================================================================================

def _config_with_params(env: cs.ContractEnv, case: cs.AdapterCase, params: dict[str, Any],
                        dest: Path) -> Path:
    """Bản cấu hình có thêm tham số cho khối của adapter ở profile đang dùng (giả lập cho adapter giả)."""
    assert case.res is not None
    cfg = json.loads(json.dumps(env.cfg))
    prof = cfg["profiles"].setdefault(case.res.profile, {}) or {}
    cfg["profiles"][case.res.profile] = prof
    block = prof.setdefault("stages", {}).setdefault(case.cli_stage.value, {})
    block["adapter"] = case.res.stage_block["adapter"]
    block["params"] = {**(case.res.stage_block.get("params") or {}), **params}
    dest.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return dest


def _replace_vocals(job_dir: Path, mono: np.ndarray, sr: int) -> None:
    import media_builder as mb

    x = np.asarray(mono, dtype=np.float32)
    if sr != 44_100:
        idx = np.arange(int(len(x) * 44_100 / sr)) * (sr / 44_100)
        x = np.interp(idx, np.arange(len(x)), x).astype(np.float32)
    mb.write_wav(job_dir / jobfile.VOCALS, np.stack([x, x], axis=1))


def test_cli_asr_no_speech_and_foreign_language(cli_asr_case: cs.AdapterCase, contract_env: cs.ContractEnv,
                                                contract_media: cs.ContractMedia, job_min: cs.JobMin,
                                                work: Path) -> None:
    """Không có lời (lặng; với adapter thật thêm clip chỉ có nhạc): NO_SPEECH_DETECTED mã 12, segments giữ
    rỗng. Tiếng Nhật với source_lang=auto: LANGUAGE_NOT_SUPPORTED mã 13 kèm detected_lang."""
    case = cli_asr_case
    hints = cs.hints_for(case)
    clips = [contract_media.silence_16k] + ([contract_media.music_16k] if hints.hears_music else [])
    for k, clip in enumerate(clips):
        job_dir = _job(job_min, case, work / f"nospeech{k}")
        x, sr = sf.read(str(clip), dtype="float32")
        _replace_vocals(job_dir, x, sr)
        run = _run(contract_env, case, job_dir)
        assert run.returncode == 12, run.describe()
        assert run.last["code"] == "NO_SPEECH_DETECTED" and not run.bad_lines
        assert jobfile.load(job_dir)["segments"] == []
    job_dir = _job(job_min, case, work / "foreign")
    extra: dict[str, str] = {}
    if hints.foreign_params is not None:
        cfg_path = _config_with_params(contract_env, case, dict(hints.foreign_params), work / "foreign.yaml")
        extra["DUB_CONFIG"] = str(cfg_path)
        x, sr = sf.read(str(contract_media.speech_16k), dtype="float32")
    else:
        x, sr = sf.read(str(contract_media.foreign_16k), dtype="float32")
    _replace_vocals(job_dir, x, sr)
    run = _run(contract_env, case, job_dir, extra_env=extra)
    assert run.returncode == 13, run.describe()
    assert run.last["code"] == "LANGUAGE_NOT_SUPPORTED"
    assert run.last["details"]["detected_lang"] not in (None, "en", "zh")
    assert jobfile.load(job_dir)["segments"] == []


# =====================================================================================================
# diarize
# =====================================================================================================

def test_cli_diarize_disabled_runs_single_speaker_in_core(cli_diarize_case: cs.AdapterCase,
                                                          contract_env: cs.ContractEnv, job_min: cs.JobMin,
                                                          work: Path) -> None:
    """options.diarize.enabled=false: stage_command chọn single_speaker ở venv core và chạy được khi không có
    HF_TOKEN; mọi câu thuộc SPK_0."""
    case = cli_diarize_case
    if case.name != "single_speaker":
        pytest.skip("chỉ adapter single_speaker là chế độ tắt của khâu diarize")
    assert case.res is not None
    job_dir = _job(job_min, case, work)
    options = jobfile.load(job_dir)["options"]
    options = deep_merge(options, {"diarize": {"enabled": False}})
    with jobfile.edit(job_dir) as job:
        job["options"] = options
    cmd = registry.stage_command(contract_env.cfg, "diarize", job_dir, case.res.profile, job_options=options)
    assert cmd[0] == contract_env.cfg["envs"]["core"]["python"]
    child = {k: v for k, v in contract_env.child_env(DUB_PROFILE=case.res.profile).items()
             if k not in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN")}
    python = cs.cli_python(contract_env, case)
    assert python is not None
    run = cs.run_cli(python, "diarize", cmd[cmd.index("--job-dir"):], child, job_dir, timeout=RUN_TIMEOUT)
    _clean_run(run, case, job_dir)
    assert {s["speaker"] for s in jobfile.load(job_dir)["segments"]} == {"SPK_0"}


# =====================================================================================================
# translate
# =====================================================================================================

def test_cli_translate_approves_pending_matrix(cli_translate_case: cs.AdapterCase,
                                               contract_env: cs.ContractEnv, job_min: cs.JobMin,
                                               work: Path) -> None:
    """Ma trận ready chưa duyệt: khâu translate tự duyệt nguyên bản đó rồi dịch (lồng tiếng trước, sửa sau,
    docs/adr/1010)."""
    case = cli_translate_case
    job_dir = _job(job_min, case, work)
    with jobfile.edit(job_dir) as job:
        job["address_matrix"]["approved_version"] = None
    run = _run(contract_env, case, job_dir)
    assert run.returncode == 0, run.describe()
    done = jobfile.load(job_dir)
    matrix = done["address_matrix"]
    assert matrix["approved_version"] == matrix["version"] and matrix["approved_at"]
    assert any(s.get("vi") for s in done["segments"])


def _shorten_supported(env: cs.ContractEnv, case: cs.AdapterCase) -> bool:
    """Như dubcore.translate.stage._shorten: rút gọn bằng adapter của job nếu là AddressSuggester hoặc nhận
    giới hạn ký tự; không thì bằng adapter mặc định của máy chủ (stages_default.translate) khi nó khác adapter
    của job và là AddressSuggester."""
    assert case.res is not None
    primary = case.create()
    if is_suggester(primary) or capabilities_of(primary).respects_max_chars:
        return True
    default = registry.resolve_stage(env.cfg, Stage.TRANSLATE, case.res.profile, case.res.oom_level)
    if default.get("adapter") == case.name:
        return False
    try:
        return is_suggester(registry.create_from_config(Stage.TRANSLATE, default))
    except AdapterError:
        return False


def test_cli_translate_tasks(cli_translate_case: cs.AdapterCase, contract_env: cs.ContractEnv,
                             job_min: cs.JobMin, work: Path) -> None:
    """address_suggest ghi addressee, relation và ma trận status ready; retranslate và shorten báo
    segment_done từng câu kèm task_id và chỉ đổi đúng các câu đó."""
    case = cli_translate_case
    job_dir = _job(job_min, case, work / "suggest", snapshot="awaiting_speakers")
    cs.api_confirm_speakers(job_dir)
    run = _run(contract_env, case, job_dir, command="address_suggest")
    _clean_run(run, case, job_dir, command="address_suggest")
    job = jobfile.load(job_dir)
    matrix = job["address_matrix"]
    assert matrix["status"] == "ready" and matrix["approved_version"] is None and matrix["version"] >= 1
    labels = set(job["speakers"])
    assert {(c["from"], c["to"]) for c in matrix["cells"]} == {
        (a, b) for a in labels for b in (labels | {"all"}) - {a}}
    assert all(s["addressee"] in (labels | {"all"}) - {s["speaker"]} for s in job["segments"])
    assert all(isinstance(sp.get("relation"), dict) for sp in job["speakers"].values())
    assert run.last["summary"]["cells"] == len(matrix["cells"])

    job_dir = _job(job_min, case, work / "tasks", snapshot="tts")
    before = jobfile.load(job_dir)
    ids = [jobfile.seg_id(s["id"]) for s in before["segments"][:2]]
    task_ids = [cs.new_id("task") for _ in ids]
    with jobfile.edit(job_dir) as job:
        job["task_params"] = {sid: {"task_id": tid, "hint": None} for sid, tid in zip(ids, task_ids)}
    run = _run(contract_env, case, job_dir, command="retranslate",
               args=[*_args(case, job_dir), "--segments", ",".join(ids)])
    _clean_run(run, case, job_dir, command="retranslate")
    done = {e["segment_id"]: e for e in run.of("segment_done")}
    assert set(done) == set(ids) and [done[s]["task_id"] for s in ids] == task_ids
    after = jobfile.load(job_dir)
    for old, new in zip(before["segments"], after["segments"]):
        if jobfile.seg_id(new["id"]) in ids:
            assert new["vi"].strip() and new["vi_edited"] is False and new["tts_stale"] is True
            assert new["translation"]["stale"] is False
        else:
            assert new == old
    if not _shorten_supported(contract_env, case):
        return      # không adapter nào rút gọn được (adapter mặc định của máy chủ cũng là nó)
    target = before["segments"][2]
    sid = jobfile.seg_id(target["id"])
    budget = max(2, count_syllables(target["vi"]) // 2)
    with jobfile.edit(job_dir) as job:
        job["task_params"] = {sid: {"task_id": cs.new_id("task"), "max_syllables": budget}}
    snapshot = jobfile.load(job_dir)
    run = _run(contract_env, case, job_dir, command="shorten",
               args=[*_args(case, job_dir), "--segments", sid])
    _clean_run(run, case, job_dir, command="shorten")
    [ev] = run.of("segment_done")
    assert ev["segment_id"] == sid and ev["previous_vi"] == target["vi"]
    n = count_syllables(ev["vi"])
    assert n <= count_syllables(target["vi"]) and ev["still_too_long"] == (n > budget)
    final = jobfile.load(job_dir)
    for old, new in zip(snapshot["segments"], final["segments"]):
        if new["id"] != target["id"]:
            assert new == old


# =====================================================================================================
# tts
# =====================================================================================================

def test_cli_tts_ref_text_required_exits_15(cli_tts_case: cs.AdapterCase, contract_env: cs.ContractEnv,
                                            job_min: cs.JobMin, work: Path) -> None:
    """Adapter needs_ref_text=True mà nhân vật không có ref_text: mã thoát 15, dòng error TTS_FAILED với
    details.adapter_code REF_TEXT_REQUIRED và segment_id."""
    case = cli_tts_case
    if not case.create().capabilities.needs_ref_text:
        pytest.skip("adapter không cần văn bản mẫu (needs_ref_text=False)")
    job_dir = _job(job_min, case, work)
    with jobfile.edit(job_dir) as job:
        for sp in job["speakers"].values():
            sp["ref_text"] = ""
    run = _run(contract_env, case, job_dir)
    assert run.returncode == 15, run.describe()
    assert run.last["code"] == "TTS_FAILED" and run.last["details"]["adapter_code"] == "REF_TEXT_REQUIRED"
    assert jobfile.is_seg_id(run.last["details"].get("segment_id"))


def test_cli_tts_clone_per_line(cli_tts_case: cs.AdapterCase, contract_env: cs.ContractEnv,
                                job_min: cs.JobMin, work: Path) -> None:
    """Nhân vật clone_per_line: adapter có capabilities.clone_per_line nhận mẫu theo từng câu (tts.ref);
    adapter không có thì job bị từ chối bằng INVALID_ADAPTER_PARAMS (MODEL_LOAD_FAILED, mã 11) trước khi
    sinh câu nào."""
    case = cli_tts_case
    caps = case.create().capabilities
    job_dir = _job(job_min, case, work)
    with jobfile.edit(job_dir) as job:
        job["speakers"]["SPK_1"]["voice_mode"] = "clone_per_line"
    run = _run(contract_env, case, job_dir)
    job = jobfile.load(job_dir)
    if caps.clone_per_line:
        _clean_run(run, case, job_dir)
        for s in job["segments"]:
            ref = s["tts"].get("ref")
            if s["speaker"] == "SPK_1":
                assert ref and ref["source"] in ("line", "speaker"), s["tts"]
                if ref["source"] == "line":
                    assert (job_dir / ref["audio"]).is_file()
            else:
                assert ref is None
    else:
        assert run.returncode == 11, run.describe()
        assert run.last["details"]["adapter_code"] == "INVALID_ADAPTER_PARAMS"
        assert all(not s.get("tts") for s in job["segments"])


def test_cli_synthesize_regenerates_only_requested_line(cli_tts_case: cs.AdapterCase,
                                                        contract_env: cs.ContractEnv, job_min: cs.JobMin,
                                                        work: Path) -> None:
    """synthesize --segments seg_0000N chỉ sinh lại đúng câu đó theo task_params (seed, duration_mode,
    target_duration); câu khác giữ nguyên khối tts và file wav."""
    case = cli_tts_case
    job_dir = _job(job_min, case, work, snapshot="mix")
    before = jobfile.load(job_dir)
    target = before["segments"][1]
    sid, tid = jobfile.seg_id(target["id"]), cs.new_id("task")
    slot = round(target["end"] - target["start"], 2)
    with jobfile.edit(job_dir) as job:
        job["task_params"] = {sid: {"task_id": tid, "seed": 42, "duration_mode": 2, "target_duration": slot}}
    wavs = cs.snapshot_files(job_dir / jobfile.TTS_DIR, "*.wav")
    run = _run(contract_env, case, job_dir, command="synthesize",
               args=[*_args(case, job_dir), "--segments", sid])
    _clean_run(run, case, job_dir, command="synthesize")
    [ev] = run.of("segment_done")
    assert (ev["segment_id"], ev["task_id"]) == (sid, tid) and ev["audio"] == jobfile.tts_rel(target["id"])
    after = jobfile.load(job_dir)
    changed = cs.snapshot_files(job_dir / jobfile.TTS_DIR, "*.wav")
    for old, new in zip(before["segments"], after["segments"]):
        name = Path(jobfile.tts_rel(new["id"])).name
        if new["id"] == target["id"]:
            assert new["tts"]["seed"] == 42 and new["tts"]["adapter"] == _preset_label(case)
            assert new["tts"]["target_duration"] == slot and new["tts_stale"] is False
        else:
            assert new["tts"] == old["tts"], new["id"]
            assert changed[name] == wavs[name], f"{name} bị ghi lại"


def test_cli_preview(cli_tts_case: cs.AdapterCase, contract_env: cs.ContractEnv, job_min: cs.JobMin) -> None:
    """preview --task-file: mỗi mục ra task_done kèm duration, file wav mono 24 kHz ở đường dẫn out."""
    case = cli_tts_case
    assert case.res is not None
    job_id = cs.new_id("job")
    job_dir = job_min.input_for("mix", contract_env.data_root / "jobs", job_id=job_id)
    try:
        job = jobfile.load(job_dir)
        sp = job["speakers"]["SPK_0"]
        tid = cs.new_id("task")
        out = job_dir / jobfile.TTS_TMP_DIR / f"{tid}.wav"
        task_file = contract_env.data_root / "voices" / "tmp" / f"{tid}.json"
        # runner ghi vào file task tên adapter của job (options.tts.adapter: preset hoặc adapter gốc)
        preset = case.res.preset or str(contract_env.cfg["stages"]["tts"]["adapter"])
        task_file.write_text(json.dumps({"adapter": preset, "items": [{
            "task_id": tid, "text": "Sao giờ anh mới tới?", "ref_audio": str(job_dir / sp["ref_audio"]),
            "ref_text": sp["ref_text"], "seed": 42, "out": str(out)}]}, ensure_ascii=False), encoding="utf-8")
        python = cs.cli_python(contract_env, case)
        assert python is not None
        cmd = registry.preview_command(contract_env.cfg, task_file, case.res.profile, preset=preset)
        assert Path(cmd[0]) == Path(contract_env.cfg["envs"][case.venv]["python"])
        run = cs.run_cli(python, "preview", cmd[cmd.index("--task-file"):],
                         contract_env.child_env(DUB_PROFILE=case.res.profile), None, timeout=RUN_TIMEOUT)
        assert run.returncode == 0 and not run.bad_lines, run.describe()
        [ev] = run.of("task_done")
        assert ev["task_id"] == tid and ev["duration"] > 0 and Path(ev["out"]) == out
        info = sf.info(str(out))
        assert (info.samplerate, info.channels) == (24_000, 1)
        task_file.unlink()
    finally:
        import shutil

        shutil.rmtree(job_dir, ignore_errors=True)


# =====================================================================================================
# mix
# =====================================================================================================

def test_cli_mix_layers_overlapping_lines(cli_mix_case: cs.AdapterCase, contract_env: cs.ContractEnv,
                                          job_min: cs.JobMin, work: Path) -> None:
    """Câu nói chồng được trộn bằng amix, không ép tuần tự (đo trên vi_audio.wav với nhạc nền lặng)."""
    case = cli_mix_case
    job_dir = _job(job_min, case, work)
    job = jobfile.load(job_dir)
    info = sf.info(str(job_dir / jobfile.BACKGROUND))
    sf.write(str(job_dir / jobfile.BACKGROUND), np.zeros((info.frames, 2), np.float32), info.samplerate,
             subtype="PCM_16")
    sr = 24_000
    for idx, freq in ((1, 300.0), (2, 520.0)):
        t = np.arange(int(2.0 * sr)) / sr
        tone = 0.4 * np.sin(2 * np.pi * freq * t) * np.minimum(1.0, np.minimum(t, t[::-1]) / 0.01)
        pad = np.zeros(int(0.05 * sr))
        sf.write(str(job_dir / jobfile.tts_rel(idx)), np.concatenate([pad, tone, pad]).astype(np.float32), sr,
                 subtype="PCM_16")
    segs = []
    for seg, start in zip(job["segments"][:2], (10.0, 11.0)):
        seg = dict(seg)
        seg.update(start=start, end=start + 2.2)
        seg["tts"] = {"audio": jobfile.tts_rel(seg["id"]), "adapter": "mock", "duration": 2.0,
                      "target_duration": 2.2, "duration_mode": 2, "strategy": "native", "speed": 1.0,
                      "total_speedup": 1.0, "attempts": 1, "seed": 1, "hash": f"h{seg['id']}"}
        seg["words"] = []
        segs.append(seg)
    with jobfile.edit(job_dir) as current:
        current["segments"] = segs
    run = _run(contract_env, case, job_dir)
    _clean_run(run, case, job_dir)
    x, rate = sf.read(str(job_dir / jobfile.output_rel(1, jobfile.OUTPUT_AUDIO)), dtype="float64",
                      always_2d=True)
    mono = x.mean(axis=1)

    def level(t0: float, t1: float, f: float) -> float:
        return cs.band_level_db(mono, rate, t0, t1, f - 30, f + 30)

    assert level(11.3, 11.9, 300.0) > level(11.3, 11.9, 1500.0) + 20, "câu đầu bị cắt khi câu sau bắt đầu"
    assert level(11.3, 11.9, 520.0) > level(11.3, 11.9, 1500.0) + 20, "câu sau không vang lên đúng mốc"
    assert level(10.2, 10.8, 520.0) < level(10.2, 10.8, 300.0) - 20, "câu sau vang trước mốc của nó"
    out = jobfile.load(job_dir)["outputs"]
    assert out["overflow"] == [] and set(out["applied_speed"]) == {str(s["id"]) for s in segs}


def test_words_helper_matches_ref_text_rule() -> None:
    """Quy tắc so ref_text với words dùng ở trên bỏ dấu câu, khoảng trắng và hoa thường (chữ Hán theo ký
    tự)."""
    zh = "你怎么现在才来？我在这儿。"
    assert _norm_text(zh) == _norm_text("".join(split_words(zh, "zh")))
    assert _norm_text("So, it is likely.") == _norm_text("".join(["So,", "it", "is", "likely."]))
