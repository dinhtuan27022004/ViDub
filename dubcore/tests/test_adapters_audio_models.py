"""Chạy bốn adapter âm thanh với model thật trên CPU (profile cpu_debug và khối oom_fallback CPU), so với
ground truth của clip_30s_en/zh. Chỉ chạy trong venv của adapter (demucs, speech hoặc nemo) khi có model;
venv core tự bỏ qua. Ví dụ:

    source scripts/dev-env.sh
    .venvs/speech/bin/python -m pytest dubcore/tests/test_adapters_audio_models.py -k "not demucs"
    .venvs/demucs/bin/python -m pytest dubcore/tests/test_adapters_audio_models.py -k "demucs or roformer"
    .venvs/nemo/bin/python -m pytest dubcore/tests/test_adapters_audio_models.py -k nemotron3
    .venvs/moss/bin/python -m pytest dubcore/tests/test_adapters_audio_models.py -k moss
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pytest
import soundfile as sf

from dubcore.core import registry
from dubcore.core.interfaces import StageError, stage_error

pytestmark = [pytest.mark.model, pytest.mark.slow]

MEDIA = Path(__file__).resolve().parent / "fixtures" / "media"
MODELS = Path(os.environ.get("DUB_DATA_DIR") or "/data") / "models"


def _need(module: str, rel: str) -> None:
    pytest.importorskip(module, reason=f"venv này không có {module}")
    if not (MODELS / rel).exists():
        pytest.skip(f"chưa có model {MODELS / rel}")


def _truth(lang: str) -> dict[str, Any]:
    return json.loads((MEDIA / f"clip_30s_{lang}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Audio 16 kHz mono và 44,1 kHz stereo của hai clip (như khâu extract ghi)."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("cần ffmpeg")
    root = tmp_path_factory.mktemp("clips")
    out: dict[str, Path] = {}
    for lang in ("en", "zh"):
        for name, args in ((f"{lang}16", ["-ac", "1", "-ar", "16000"]),
                           (f"{lang}44", ["-ac", "2", "-ar", "44100"])):
            dst = root / f"{name}.wav"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(MEDIA / f"clip_30s_{lang}.mp4"),
                            "-vn", *args, str(dst)], check=True)
            out[name] = dst
    return out


def edit_distance(a: list[str], b: list[str]) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y))
        prev = cur
    return prev[-1]


def tokens(text: str, lang: str) -> list[str]:
    """Chuẩn hoá thô để tính WER (en, theo từ) và CER (zh, theo chữ): chữ thường, bỏ dấu câu."""
    import unicodedata

    kept = "".join(ch.lower() if unicodedata.category(ch)[0] in "LNZ" else " " for ch in text)
    return [ch for ch in kept if not ch.isspace()] if lang == "zh" else kept.split()


def error_rate(hyp: str, ref: str, lang: str) -> float:
    r = tokens(ref, lang)
    return edit_distance(tokens(hyp, lang), r) / max(1, len(r))


# ---- separate.demucs ----

@pytest.fixture(scope="module")
def demucs_cpu() -> Iterator[Any]:
    _need("demucs", "demucs/htdemucs.yaml")
    adapter = registry.create("separate", "demucs", {"model": "htdemucs", "repo": str(MODELS / "demucs"),
                                                     "device": "cpu", "segment": 7, "shifts": 0,
                                                     "cpu_threads": 4})
    adapter.load()
    yield adapter
    adapter.unload()


def test_demucs_stems_rebuild_mix_and_isolate_speech(demucs_cpu: Any, clips: dict[str, Path],
                                                     tmp_path: Path) -> None:
    """Hai stem dài đúng bằng gốc, cộng lại ra gốc (SNR > 20 dB); trong khoảng không có lời, vocals nhỏ hơn
    nhạc nền rõ rệt."""
    src = clips["en44"]
    seen: list[float] = []
    res = demucs_cpu.separate(src, tmp_path, lambda f, _m: seen.append(f))
    ref, sr = sf.read(str(src), always_2d=True)
    voc, sr_v = sf.read(str(res.vocals), always_2d=True)
    bgm, _ = sf.read(str(res.background), always_2d=True)
    assert sr == sr_v == 44_100 and voc.shape == bgm.shape == ref.shape
    err = ref - (voc + bgm)
    assert 10 * math.log10(float(np.sum(ref ** 2)) / float(np.sum(err ** 2))) > 20.0
    gap = slice(int(0.1 * sr), int(0.9 * sr))      # 0,1-0,9 s: chỉ có nhạc (lời bắt đầu ở 1,0 s)
    assert np.sqrt(np.mean(voc[gap] ** 2)) < 0.25 * np.sqrt(np.mean(bgm[gap] ** 2))
    assert seen and seen == sorted(seen) and seen[-1] == 1.0
    # tiến độ theo từng đoạn 7 s trong khối (30 s, overlap 0,25: 6 đoạn), không chỉ đầu và cuối khối
    assert len(set(seen)) >= 6, seen
    assert not list(tmp_path.glob("*.part"))


# ---- separate.roformer ----

@pytest.fixture(scope="module", params=["bs_roformer_viperx_1297", "mel_band_roformer_kim"])
def roformer_cpu(request: pytest.FixtureRequest) -> Iterator[Any]:
    _need("msst_roformer", f"roformer/{request.param}.ckpt")
    adapter = registry.create("separate", "roformer", {"model": request.param,
                                                       "repo": str(MODELS / "roformer"), "device": "cpu",
                                                       "batch_size": 1, "cpu_threads": 4})
    adapter.load()
    yield adapter
    adapter.unload()


def test_roformer_stems_rebuild_mix_and_isolate_speech(roformer_cpu: Any, clips: dict[str, Path],
                                                       tmp_path: Path) -> None:
    """Như Demucs: hai stem dài đúng bằng gốc, cộng lại ra gốc, ngoài lời thì vocals nhỏ hơn nhạc nền rõ
    rệt; tiến độ báo theo từng đoạn 8 s (30 s, num_overlap 2: 8 đoạn), không để lại file tạm."""
    src = clips["en44"]
    seen: list[float] = []
    res = roformer_cpu.separate(src, tmp_path, lambda f, _m: seen.append(f))
    ref, sr = sf.read(str(src), always_2d=True)
    voc, sr_v = sf.read(str(res.vocals), always_2d=True)
    bgm, _ = sf.read(str(res.background), always_2d=True)
    assert sr == sr_v == 44_100 and voc.shape == bgm.shape == ref.shape
    err = ref - (voc + bgm)
    assert 10 * math.log10(float(np.sum(ref ** 2)) / float(np.sum(err ** 2))) > 40.0
    gap = slice(int(0.1 * sr), int(0.9 * sr))      # 0,1-0,9 s: chỉ có nhạc (lời bắt đầu ở 1,0 s)
    assert np.sqrt(np.mean(voc[gap] ** 2)) < 0.25 * np.sqrt(np.mean(bgm[gap] ** 2))
    assert seen and seen == sorted(seen) and seen[-1] == 1.0 and len(set(seen)) >= 6, seen
    assert not list(tmp_path.glob("*.part"))


# ---- asr.faster_whisper + align.whisperx_align ----

@pytest.fixture(scope="module")
def speech_pair() -> Iterator[tuple[Any, Any]]:
    _need("faster_whisper", "faster-whisper-small/model.bin")
    _need("whisperx", "whisperx_align")
    asr = registry.create("asr", "faster_whisper", {"model": str(MODELS / "faster-whisper-small"),
                                                    "compute_type": "int8", "batch_size": 1, "device": "cpu",
                                                    "cpu_threads": 4})
    aligner = registry.create("align", "whisperx_align", {"model_dir": str(MODELS / "whisperx_align"),
                                                          "device": "cpu", "cpu_threads": 4})
    yield asr, aligner
    asr.unload()
    aligner.unload()


@pytest.mark.parametrize("lang,max_err", [("en", 0.15), ("zh", 0.25)])
def test_asr_align_matches_ground_truth(lang: str, max_err: float, speech_pair: tuple[Any, Any],
                                        clips: dict[str, Path]) -> None:
    """Nhận đúng ngôn ngữ, đủ 6 câu, mốc câu lệch ground truth dưới 0,8 s, WER/CER dưới ngưỡng (bản small),
    words nằm trong câu; tiếng Trung có từ nhiều chữ (jieba).

    Mốc của ground truth đo theo năng lượng (ngưỡng 40 dB) nên tính cả tiếng thở, tiếng ồn micro trước và sau
    lời: căn mốc WhisperX ngay trong cửa sổ đúng của ground truth cho từ đầu câu 2 bắt đầu sau mốc đó 0,74 s,
    từ cuối câu 2, 4, 6 kết thúc sớm hơn 0,4 đến 0,6 s. Ngưỡng 0,8 s bao được phần không phải lời đó."""
    from dubcore.audio.asr import run_asr

    asr, aligner = speech_pair
    out = run_asr(asr, aligner, str(clips[f"{lang}16"]), "auto")
    truth = _truth(lang)["utterances"]
    assert out["language"] == lang and out["language_prob"] > 0.9
    segs = out["segments"]
    assert len(segs) == len(truth)
    for seg, ref in zip(segs, truth):
        assert abs(seg["start"] - ref["start"]) < 0.8 and abs(seg["end"] - ref["end"]) < 0.8, (seg, ref)
        assert seg["words"]
        assert all(seg["start"] <= w["start"] <= w["end"] <= seg["end"] for w in seg["words"])
        assert 0.0 <= seg["asr_confidence"] <= 1.0
    hyp = " ".join(s["text"] for s in segs)
    ref_text = " ".join(u["text"] for u in truth)
    assert error_rate(hyp, ref_text, lang) < max_err
    if lang == "zh":
        assert any(len(w["w"]) > 1 for s in segs for w in s["words"])


def test_asr_without_vad_handles_audio_longer_than_30s(speech_pair: tuple[Any, Any],
                                                       clips: dict[str, Path]) -> None:
    """vad_filter=false trên clip 30,01 s: chế độ theo lô sẽ báo RuntimeError "No clip timestamps found" (và
    cửa sổ 30 s cố định làm rơi câu cuối), adapter giải mã tuần tự nên chép được lời tới cuối clip."""
    params = {"model": str(MODELS / "faster-whisper-small"), "compute_type": "int8", "batch_size": 1,
              "device": "cpu", "cpu_threads": 4, "vad_filter": False}
    asr = registry.create("asr", "faster_whisper", params)
    duration = sf.info(str(clips["en16"])).duration
    assert duration > 30.0
    with asr:
        res = asr.transcribe(clips["en16"], "en", lambda *_: None)
    truth = _truth("en")["utterances"]
    assert res.language == "en" and len(res.segments) >= len(truth) - 1
    assert res.segments[-1].end > truth[-1]["start"]
    hyp = " ".join(s.text for s in res.segments)
    assert error_rate(hyp, " ".join(u["text"] for u in truth), "en") < 0.2


def test_asr_music_and_foreign_language(speech_pair: tuple[Any, Any]) -> None:
    from dubcore.audio.asr import run_asr

    asr, _ = speech_pair
    with pytest.raises(StageError) as ei:
        run_asr(asr, None, str(MEDIA / "music_only.wav"), "auto")
    assert stage_error("asr", ei.value)[1] == 12
    with pytest.raises(StageError) as ei:
        run_asr(asr, None, str(MEDIA / "ja_6s.wav"), "auto")
    error, code = stage_error("asr", ei.value)
    assert code == 13 and error["details"]["detected_lang"] == "ja"


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_asr_relaxed_pass_recovers_dropped_line(lang: str, speech_pair: tuple[Any, Any],
                                                clips: dict[str, Path],
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    """Không bỏ sót lời thoại (docs/adr/1013), model thật: lượt theo lô "đánh rơi" câu 3 của ground truth và
    lượt một không chép lại; lượt hai phải chép lại đúng câu đó (WER/CER thấp, mốc trong câu thật) và không
    thêm câu nào khác. Tắt lượt hai thì câu đó nằm trong uncovered_speech. Clip đủ lời: uncovered_speech gần
    như rỗng. Kiểm trên câu của adapter (trước bước chia lại câu của run_asr)."""
    from dubcore.adapters.asr import faster_whisper as fw
    from dubcore.audio.asr import uncovered_speech

    asr, _aligner = speech_pair
    truth = _truth(lang)["utterances"]
    gone = truth[2]
    audio = clips[f"{lang}16"]
    duration = sf.info(str(audio)).duration

    def run() -> tuple[Any, list[dict[str, float]]]:
        with asr:
            res = asr.transcribe(audio, lang, lambda *_: None)
        segs = [{"start": s.start, "end": s.end} for s in res.segments]
        return res, uncovered_speech(res.speech, segs, duration)

    res, missed = run()
    assert len(res.segments) == len(truth) and res.speech
    assert sum(u["end"] - u["start"] for u in missed) < 1.0, missed

    real_load = asr.load

    def load() -> None:
        real_load()
        pipe = asr._pipeline

        class DropLine:
            last_speech_timestamp = 0.0

            def transcribe(self, samples: Any, **kw: Any) -> Any:
                pipe.last_speech_timestamp = self.last_speech_timestamp
                it, info = pipe.transcribe(samples, **kw)
                if kw.get("clip_timestamps"):
                    return it, info
                return [s for s in it if not (s.start < gone["end"] and s.end > gone["start"])], info

        asr._pipeline = DropLine()

    monkeypatch.setattr(asr, "load", load)
    monkeypatch.setattr(fw.FasterWhisperASR, "_recover", lambda self, *a, **k: [])
    res, missed = run()
    found = [s for s in res.segments if s.start < gone["end"] and s.end > gone["start"]]
    got = [(s.start, s.end, s.text) for s in res.segments]
    assert len(res.segments) == len(truth) and len(found) == 1, got
    assert gone["start"] - 0.8 < found[0].start < found[0].end < gone["end"] + 0.8
    assert error_rate(found[0].text, gone["text"], lang) < 0.35, found[0].text
    assert found[0].words and found[0].asr_confidence is not None and found[0].asr_confidence > 0.5
    assert not any(u["start"] < gone["end"] and u["end"] > gone["start"] for u in missed)
    monkeypatch.setattr(asr, "recover_relaxed", False)
    res, missed = run()
    assert len(res.segments) == len(truth) - 1
    lost = sum(min(u["end"], gone["end"]) - max(u["start"], gone["start"]) for u in missed
               if u["start"] < gone["end"] and u["end"] > gone["start"])
    assert lost > 0.7 * (gone["end"] - gone["start"]), missed


# ---- diarize.nemotron3 ----

@pytest.mark.parametrize("clip", ["en16", "en44"])
def test_nemotron3_cpu_finds_two_alternating_speakers(clips: dict[str, Path], clip: str) -> None:
    """16 kHz mono và 44,1 kHz stereo (đổi trong bộ nhớ) đều ra hai người khớp ground truth (ADR 1002)."""
    _need("nemo", "nemotron-3-diarization/Nemotron-3-Diarization.nemo")
    from dubcore.audio.diarize import assign_speakers

    model = str(MODELS / "nemotron-3-diarization")
    adapter = registry.create("diarize", "nemotron3", {"model": model, "device": "cpu", "cpu_threads": 4})
    with adapter:
        turns = adapter.diarize(clips[clip], None, None, lambda *_: None)
    assert len({t.label for t in turns}) == 2
    for a, b in zip(turns, turns[1:]):
        assert b.start >= a.end
    truth = _truth("en")["utterances"]
    segs = [{"id": i + 1, "start": u["start"], "end": u["end"], "text": u["text"], "words": []}
            for i, u in enumerate(truth)]
    labelled = assign_speakers(segs, turns)
    mapping: dict[str, str] = {}
    for seg, ref in zip(labelled, truth):
        assert mapping.setdefault(ref["speaker"], seg["speaker"]) == seg["speaker"]
    assert len(set(mapping.values())) == 2


def test_nemotron3_windows_link_same_speakers(clips: dict[str, Path], tmp_path: Path) -> None:
    """Clip hai người lặp ba lần (90 s), cửa sổ 40 s chồng 10 s: sau khi nối nhãn bằng vùng chồng và
    TitaNet vẫn chỉ có hai người, và mỗi lần lặp cùng một người giữ cùng nhãn (ADR 1003)."""
    _need("nemo", "nemotron-3-diarization/Nemotron-3-Diarization.nemo")
    if not (MODELS / "titanet-large" / "speakerverification_en_titanet_large.nemo").is_file():
        pytest.skip("chưa có model titanet-large")
    from dubcore.audio.diarize import assign_speakers

    wav, sr = sf.read(str(clips["en16"]), dtype="float32")
    period = len(wav) / sr
    sf.write(str(tmp_path / "x3.wav"), np.concatenate([wav, wav, wav]), sr)
    params = {"model": str(MODELS / "nemotron-3-diarization"), "device": "cpu", "cpu_threads": 4,
              "embedding_model": str(MODELS / "titanet-large"), "window_s": 40.0, "overlap_s": 10.0,
              "min_window_s": 20.0}
    adapter = registry.create("diarize", "nemotron3", params)
    with adapter:
        turns = adapter.diarize(tmp_path / "x3.wav", None, None, lambda *_: None)
    truth = _truth("en")["utterances"]
    segs = [{"id": k * 100 + i + 1, "start": u["start"] + k * period, "end": u["end"] + k * period,
             "text": u["text"], "words": []} for k in range(3) for i, u in enumerate(truth)]
    labelled = assign_speakers(segs, turns)
    mapping: dict[str, str] = {}
    refs = [u["speaker"] for _ in range(3) for u in truth]
    for seg, ref in zip(sorted(labelled, key=lambda s: s["start"]), refs):
        assert mapping.setdefault(ref, seg["speaker"]) == seg["speaker"]
    assert len(set(mapping.values())) == 2


# ---- diarize.moss ----

def test_moss_finds_two_alternating_speakers(clips: dict[str, Path]) -> None:
    """Clip 30 s hai người: MOSS-Transcribe-Diarize ra đúng hai nhãn khớp ground truth, max_speakers=1 còn một
    nhãn, exclusive không chồng lời (ADR 1005). Chạy GPU khi có (CPU float32 khá chậm)."""
    _need("moss_transcribe_diarize", "moss-transcribe-diarize/config.json")
    import torch

    from dubcore.audio.diarize import assign_speakers

    device = "cuda" if torch.cuda.is_available() else "cpu"
    params = {"model": str(MODELS / "moss-transcribe-diarize"), "device": device, "max_new_tokens": 2048,
              "cpu_threads": 4}
    adapter = registry.create("diarize", "moss", params)
    with adapter:
        turns = adapter.diarize(clips["en16"], None, None, lambda *_: None)
        one = adapter.diarize(clips["en16"], None, 1, lambda *_: None)
    assert len({t.label for t in turns}) == 2 and len({t.label for t in one}) == 1
    for a, b in zip(turns, turns[1:]):
        assert b.start >= a.end
    truth = _truth("en")["utterances"]
    segs = [{"id": i + 1, "start": u["start"], "end": u["end"], "text": u["text"], "words": []}
            for i, u in enumerate(truth)]
    labelled = assign_speakers(segs, turns)
    mapping: dict[str, str] = {}
    for seg, ref in zip(labelled, truth):
        assert mapping.setdefault(ref["speaker"], seg["speaker"]) == seg["speaker"]
    assert len(set(mapping.values())) == 2


# ---- diarize.pyannote ----

def test_pyannote_cpu_finds_two_alternating_speakers(clips: dict[str, Path]) -> None:
    _need("pyannote.audio", "speaker-diarization-community-1/config.yaml")
    from dubcore.audio.diarize import assign_speakers

    model = str(MODELS / "speaker-diarization-community-1")
    adapter = registry.create("diarize", "pyannote", {"model": model, "device": "cpu", "cpu_threads": 4})
    with adapter:
        turns = adapter.diarize(clips["en16"], None, None, lambda *_: None)
        one = adapter.diarize(clips["en16"], None, 1, lambda *_: None)
    assert len({t.label for t in turns}) == 2 and len({t.label for t in one}) == 1
    for a, b in zip(turns, turns[1:]):
        assert b.start >= a.end
    truth = _truth("en")["utterances"]
    segs = [{"id": i + 1, "start": u["start"], "end": u["end"], "text": u["text"], "words": []}
            for i, u in enumerate(truth)]
    labelled = assign_speakers(segs, turns)
    mapping: dict[str, str] = {}
    for seg, ref in zip(labelled, truth):
        assert mapping.setdefault(ref["speaker"], seg["speaker"]) == seg["speaker"]
    assert len(set(mapping.values())) == 2
