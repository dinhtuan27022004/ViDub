"""Khâu diarize: gán nhân vật cho từng câu và cắt mẫu giọng refs/SPK_n.wav.

    run(job_dir, cfg, progress)    điểm vào của dubcore.run (dubcore.core.stage_api)
    run_diarization(diarizer, audio_path, segments, min_speakers=None, max_speakers=None, progress=None)
        -> list[dict]              (mục Giao diện nội bộ)

Đầu vào: stems/vocals.wav (hoặc audio/source_16k.wav khi stages.diarize.input là mix, docs/adr/1002; mẫu giọng
luôn cắt từ vocals), segments của asr, cfg["options"]["diarize"] {enabled, min_speakers,
max_speakers}, cfg["options"]["tts"]["default_voice"], cfg["stages"]["diarize"] (pyannote; khi
options.diarize.enabled=false registry đã đổi sang single_speaker ở venv core; profile dev dùng mock).
Gán câu theo độ chồng thời gian lớn nhất với lượt nói; câu chứa lời hai người được tách theo words, câu mới
nhận id lớn nhất cộng 1; nhãn SPK_0, SPK_1... đánh theo tổng thời lượng nói giảm dần. Ghi vào job.json
segments[].speaker, flags.overlap, khối speakers (name bằng nhãn, voice_mode theo default_voice, mẫu giọng)
kèm file refs/SPK_n.wav. Xong khâu thì orchestrator đặt job awaiting_speakers.

Gán người nói có LLM đọc kịch bản (stages.diarize.attribute, docs/adr/1017): khi adapter dịch của job có LLM,
câu được chia thành đơn vị lời tại mọi chỗ đổi lượt và chỗ ngừng, gắn chứng cứ âm học (embedding WavLM, cao
độ;
stages.diarize.evidence), LLM đọc kịch bản quyết ở chỗ âm học yếu, luật hợp nhất chọn người nói rồi câu được
chia
lại (dubcore.audio.attribution). Mỗi câu có thêm speaker_source (acoustic/llm), speaker_confidence,
speaker_conflict, speaker_reason; đơn vị không lời thành câu keep_original. Khối attribution của job.json tóm
tắt
(số đơn vị, LLM quyết bao nhiêu, mâu thuẫn, cặp gộp, lỗi chép đồng âm, mô tả nhân vật); chi tiết từng đơn vị ở
diarize/evidence.json. LLM hay model embedding lỗi thì gán theo lượt nói như cũ.
"""

from __future__ import annotations

import copy
import logging
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from dubcore.audio.attribution import (
    SOURCE_ACOUSTIC,
    AttributionPolicy,
    LLMResult,
    build_units,
    fuse,
    regroup,
)
from dubcore.audio.gender import speaker_genders
from dubcore.audio.refs import extract_ref_samples
from dubcore.audio.words import has_cjk, join_tokens, locate_words
from dubcore.core import jobfile, registry
from dubcore.core.crosstalk import overlap_spans
from dubcore.core.interfaces import Diarizer, ProgressFn, SpeakerTurn, Stage, StageError
from dubcore.core.progress import null_progress, scaled

log = logging.getLogger(__name__)

MIN_SPLIT_S = 1.0             # lượt của người khác trong câu ngắn hơn thế thì không tách câu
MIN_SPLIT_WORDS = 2           # ... hoặc ít từ hơn thế
OVERLAP_EPS = 0.01            # hai câu chồng nhau quá 10 ms thì gắn flags.overlap
DEFAULT_LABEL = "SPEAKER_00"  # nhãn thô khi bộ tách người nói không trả lượt nào
REF_MIN_S, REF_MAX_S = 5.0, 10.0
_ASR_KEYS = ("id", "start", "end", "text", "words", "asr_confidence")
_SPK_RE = re.compile(r"^SPK_(\d+)\.wav$")
_REASON_REF = re.compile(r"\{([^{}]+)\}")


# ---- gán người nói ----

def _clean_turns(turns: Sequence[SpeakerTurn]) -> list[SpeakerTurn]:
    out = [t for t in turns if float(t.end) > float(t.start)]
    return sorted(out, key=lambda t: (float(t.start), float(t.end), str(t.label)))


def _overlaps(a: float, b: float, turns: Sequence[SpeakerTurn]) -> dict[str, float]:
    acc: dict[str, float] = {}
    for t in turns:
        ov = min(b, float(t.end)) - max(a, float(t.start))
        if ov > 0:
            acc[str(t.label)] = acc.get(str(t.label), 0.0) + ov
    return acc


def label_for(a: float, b: float, turns: Sequence[SpeakerTurn]) -> str:
    """Nhãn thô có độ chồng thời gian lớn nhất với [a, b]; không chồng lượt nào thì lượt gần nhất."""
    if not turns:
        return DEFAULT_LABEL
    acc = _overlaps(a, b, turns)
    if acc:
        return max(acc.items(), key=lambda kv: (kv[1], -_first_start(kv[0], turns)))[0]
    nearest = min(turns, key=lambda t: (max(float(t.start) - b, a - float(t.end), 0.0), float(t.start)))
    return str(nearest.label)


def _first_start(label: str, turns: Sequence[SpeakerTurn]) -> float:
    return min(float(t.start) for t in turns if str(t.label) == label)


def _runs(words: Sequence[Mapping[str, Any]], labels: Sequence[str]) -> list[list[Any]]:
    """Gom từ liên tiếp cùng nhãn: [[nhãn, i0, i1], ...]."""
    runs: list[list[Any]] = []
    for i, lab in enumerate(labels):
        if runs and runs[-1][0] == lab:
            runs[-1][2] = i
        else:
            runs.append([lab, i, i])
    return runs


def _merge_short_runs(runs: list[list[Any]], words: Sequence[Mapping[str, Any]],
                      min_split_s: float, min_words: int) -> list[list[Any]]:
    """Gộp lượt quá ngắn (dưới min_split_s giây hoặc ít hơn min_words từ) vào lượt kề dài hơn."""
    def dur(r: list[Any]) -> float:
        return float(words[r[2]]["end"]) - float(words[r[1]]["start"])

    runs = [list(r) for r in runs]
    while len(runs) > 1:
        short = [k for k, r in enumerate(runs) if dur(r) < min_split_s or (r[2] - r[1] + 1) < min_words]
        if not short:
            break
        k = min(short, key=lambda j: (dur(runs[j]), j))
        if k == 0:
            nb = 1
        elif k == len(runs) - 1:
            nb = k - 1
        else:
            nb = k - 1 if dur(runs[k - 1]) >= dur(runs[k + 1]) else k + 1
        lo, hi = min(k, nb), max(k, nb)
        runs[lo:hi + 1] = [[runs[nb][0], runs[lo][1], runs[hi][2]]]
        merged: list[list[Any]] = []   # lượt kề cùng nhãn sau khi gộp thì nối lại
        for r in runs:
            if merged and merged[-1][0] == r[0]:
                merged[-1][2] = r[2]
            else:
                merged.append(r)
        runs = merged
    return runs


def _asr_part(seg: Mapping[str, Any]) -> dict[str, Any]:
    """Phần của câu thuộc khâu asr (dùng cho câu mới tách ra; bản dịch, giọng đã sinh không còn đúng)."""
    part = {k: copy.deepcopy(seg[k]) for k in _ASR_KEYS if k in seg}
    flags = seg.get("flags")
    if isinstance(flags, Mapping) and "low_confidence" in flags:
        part["flags"] = {"low_confidence": bool(flags["low_confidence"])}
    return part


def _split_segment(seg: Mapping[str, Any], turns: Sequence[SpeakerTurn], min_split_s: float,
                   min_words: int) -> list[tuple[dict[str, Any], str]]:
    """Câu -> [(câu, nhãn thô)]; câu chứa lời hai người được tách theo words."""
    start, end = float(seg["start"]), float(seg["end"])
    whole = label_for(start, end, turns)
    words = [w for w in seg.get("words") or [] if isinstance(w, Mapping)
             and isinstance(w.get("start"), (int, float)) and isinstance(w.get("end"), (int, float))]
    if len(words) < 2 * min_words or len({str(t.label) for t in turns}) < 2:
        return [(copy.deepcopy(dict(seg)), whole)]
    labels = [label_for(float(w["start"]), float(w["end"]), turns) for w in words]
    runs = _merge_short_runs(_runs(words, labels), words, min_split_s, min_words)
    if len(runs) < 2:
        return [(copy.deepcopy(dict(seg)), whole)]
    text = str(seg.get("text") or "")
    tokens = [str(w["w"]) for w in words]
    locs = locate_words(text, tokens)
    cuts = [0]
    for r in runs[1:]:
        loc = locs[r[1]]
        cuts.append(loc[0] if loc is not None else -1)
    cuts.append(len(text))
    use_text = all(c >= 0 for c in cuts) and all(cuts[i] < cuts[i + 1] for i in range(len(cuts) - 1))
    cjk = has_cjk(text)
    pieces: list[tuple[dict[str, Any], str]] = []
    for k, (lab, i0, i1) in enumerate(runs):
        piece = _asr_part(seg)
        piece["start"] = round(start if k == 0 else float(words[i0]["start"]), 2)
        piece["end"] = round(end if k == len(runs) - 1 else float(words[i1]["end"]), 2)
        if piece["end"] <= piece["start"]:
            piece["end"] = round(piece["start"] + 0.01, 2)
        piece["words"] = [copy.deepcopy(dict(w)) for w in words[i0:i1 + 1]]
        piece["text"] = text[cuts[k]:cuts[k + 1]].strip() if use_text else join_tokens(tokens[i0:i1 + 1], cjk)
        pieces.append((piece, str(lab)))
    return pieces


def assign_speakers(segments: Sequence[Mapping[str, Any]], turns: Sequence[SpeakerTurn], *,
                    min_split_s: float = MIN_SPLIT_S,
                    min_words: int = MIN_SPLIT_WORDS) -> list[dict[str, Any]]:
    """Gán SPK_n cho từng câu theo lượt nói (thuần Python, không cần audio). Trả bản sao các câu (thêm
    câu tách ra), sắp theo start; nhãn theo tổng thời lượng nói giảm dần, bằng nhau thì ai nói trước."""
    clean = _clean_turns(turns)
    ordered = sorted(segments, key=lambda s: (float(s["start"]), int(s["id"])))
    next_id = max((int(s["id"]) for s in segments), default=0) + 1
    out: list[dict[str, Any]] = []
    raw: list[str] = []
    for seg in ordered:
        for k, (piece, lab) in enumerate(_split_segment(seg, clean, min_split_s, min_words)):
            if k > 0:
                piece["id"] = next_id
                next_id += 1
            out.append(piece)
            raw.append(lab)
    totals: dict[str, float] = {}
    first: dict[str, float] = {}
    for piece, lab in zip(out, raw):
        totals[lab] = totals.get(lab, 0.0) + float(piece["end"]) - float(piece["start"])
        first[lab] = min(first.get(lab, float("inf")), float(piece["start"]))
    order = sorted(totals, key=lambda lab: (-round(totals[lab], 6), first[lab], lab))
    mapping = {lab: f"SPK_{i}" for i, lab in enumerate(order)}
    for piece, lab in zip(out, raw):
        piece["speaker"] = mapping[lab]
    out.sort(key=lambda s: (float(s["start"]), int(s["id"])))
    return out


def overlap_ids(segments: Sequence[Mapping[str, Any]], eps: float = OVERLAP_EPS) -> set[int]:
    """id các câu chồng thời gian với câu khác quá eps giây (flags.overlap)."""
    ordered = sorted(segments, key=lambda s: (float(s["start"]), float(s["end"])))
    active: list[Mapping[str, Any]] = []
    hit: set[int] = set()
    for seg in ordered:
        s, e = float(seg["start"]), float(seg["end"])
        active = [a for a in active if float(a["end"]) - s > eps]
        for a in active:
            if min(e, float(a["end"])) - max(s, float(a["start"])) > eps:
                hit.add(int(a["id"]))
                hit.add(int(seg["id"]))
        active.append(seg)
    return hit


def diarize_turns(diarizer: Diarizer, audio_path: str, min_speakers: int | None = None,
                  max_speakers: int | None = None, progress: ProgressFn | None = None) -> list[SpeakerTurn]:
    """Chạy bộ tách người nói, trả lượt nói thô (nạp, chạy, giải phóng model)."""
    prog = progress or null_progress
    diarizer.load()
    try:
        return list(diarizer.diarize(Path(audio_path), min_speakers, max_speakers, prog))
    finally:
        diarizer.unload()


def relabel(pieces: list[dict[str, Any]], raw_key: str = "speaker_raw") -> list[dict[str, Any]]:
    """Đánh SPK_0, SPK_1... theo tổng thời lượng nói giảm dần (bằng nhau thì ai nói trước) từ nhãn thô. Lý do
    của LLM nhắc người nói bằng {nhãn thô} (dubcore.translate.attribution.reason_refs) cũng đổi thành {SPK_n};
    nhãn không còn (đã gộp) thì giữ nguyên."""
    totals: dict[str, float] = {}
    first: dict[str, float] = {}
    for piece in pieces:
        lab = str(piece[raw_key])
        totals[lab] = totals.get(lab, 0.0) + float(piece["end"]) - float(piece["start"])
        first[lab] = min(first.get(lab, float("inf")), float(piece["start"]))
    order = sorted(totals, key=lambda lab: (-round(totals[lab], 6), first[lab], lab))
    mapping = {lab: f"SPK_{i}" for i, lab in enumerate(order)}
    for piece in pieces:
        piece["speaker"] = mapping[str(piece.pop(raw_key))]
        reason = piece.get("speaker_reason")
        if isinstance(reason, str) and "{" in reason:
            piece["speaker_reason"] = _REASON_REF.sub(
                lambda m: "{" + mapping[m.group(1)] + "}" if m.group(1) in mapping else m.group(0), reason)
    pieces.sort(key=lambda s: (float(s["start"]), int(s["id"])))
    return pieces


def run_diarization(diarizer: Diarizer, audio_path: str, segments: list[dict[str, Any]],
                    min_speakers: int | None = None, max_speakers: int | None = None,
                    progress: ProgressFn | None = None) -> list[dict[str, Any]]:
    """Chạy bộ tách người nói trên audio_path (stems/vocals.wav) rồi gán nhãn cho segments của asr.

    Trả danh sách segments như đầu vào, thêm trường speaker (SPK_n), có thể thêm câu tách ra."""
    prog = progress or null_progress
    diarizer.load()
    try:
        turns = diarizer.diarize(Path(audio_path), min_speakers, max_speakers, scaled(prog, 0.0, 0.9))
    finally:
        diarizer.unload()
    out = assign_speakers(segments, turns)
    n = len({s["speaker"] for s in out})
    prog(1.0, f"Đã nhận ra {n} nhân vật trong {len(out)} câu thoại")
    return out


# ---- khâu ----

def _vocals_path(job_dir: Path, job: Mapping[str, Any]) -> Path:
    rel = job.get("vocals") or jobfile.VOCALS
    path = jobfile.abs_path(job_dir, rel)
    if not path.is_file():
        raise StageError("STAGE_FAILED", f"Chưa có {rel}: cần chạy khâu tách lời (separate) trước",
                         {"missing": str(rel)})
    return path


def _diarize_input(job_dir: Path, job: Mapping[str, Any], vocals: Path, kind: Any) -> Path:
    """File đưa cho bộ tách người nói: vocals (mặc định) hoặc mix = tiếng gốc 16 kHz của khâu extract."""
    if kind in (None, "vocals"):
        return vocals
    if kind != "mix":
        raise StageError("STAGE_FAILED", f"stages.diarize.input phải là mix hoặc vocals, nhận {kind!r}")
    rel = (job.get("audio") or {}).get("source_16k") or jobfile.AUDIO_16K
    path = jobfile.abs_path(job_dir, rel)
    if not path.is_file():
        raise StageError("STAGE_FAILED", f"Chưa có {rel}: cần chạy khâu extract trước", {"missing": str(rel)})
    return path


def _opt_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        v = int(value)
    except (TypeError, ValueError):
        return None
    return v if v >= 1 else None


def _speaker_block(label: str, ref: Mapping[str, Any] | None, default_voice: str, source_lang: str | None,
                   count: int, total: float) -> dict[str, Any]:
    clone = default_voice == "clone"
    return {
        "name": label,
        "gender": (ref or {}).get("gender"),
        "voice_mode": "clone" if clone else "voice",
        "voice_id": None if clone else default_voice,
        "ref_audio": (ref or {}).get("ref_audio"),
        "ref_spans": list((ref or {}).get("spans") or []),
        "ref_duration": (ref or {}).get("duration"),
        "ref_text": (ref or {}).get("ref_text"),
        "ref_lang": source_lang,
        "ref_source": "auto",
        "segment_count": count,
        "total_speech": round(total, 2),
    }


def _remove_stale_refs(refs_dir: Path, keep: set[str]) -> None:
    """Xoá refs/SPK_n.wav của lần diarize trước mà nhân vật không còn (không đụng refs/lines/)."""
    if not refs_dir.is_dir():
        return
    for p in refs_dir.iterdir():
        m = _SPK_RE.match(p.name)
        if m and p.is_file() and p.stem not in keep:
            p.unlink(missing_ok=True)


def run(job_dir: Path, cfg: dict[str, Any], progress: ProgressFn) -> None:
    """Điểm vào của khâu diarize (dubcore.run diarize --job-dir ...)."""
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    vocals = _vocals_path(job_dir, job)
    segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
    if not segments:
        raise StageError("STAGE_FAILED",
                         "Chưa có câu thoại nào để nhận ra người nói: cần chạy khâu asr trước")
    options = cfg.get("options") or {}
    dia = options.get("diarize") or {}
    default_voice = str((options.get("tts") or {}).get("default_voice") or "clone")
    st = cfg["stages"][Stage.DIARIZE.value]
    params = st.get("params") or {}
    audio_in = _diarize_input(job_dir, job, vocals, st.get("input"))
    diarizer = registry.create_from_config(Stage.DIARIZE, st)
    progress(0.0, "Đang nhận ra ai đang nói")
    policy = AttributionPolicy.from_cfg(st.get("attribute"))
    llm_ready = policy.enabled and (cfg.get("stages") or {}).get(Stage.TRANSLATE.value) is not None
    turns = diarize_turns(diarizer, str(audio_in), _opt_int(dia.get("min_speakers")),  # type: ignore[arg-type]
                          _opt_int(dia.get("max_speakers")),
                          scaled(progress, 0.0, 0.45 if llm_ready else 0.6))
    labelled: list[dict[str, Any]] | None = None
    summary: dict[str, Any] | None = None
    voice_genders: dict[str, str | None] | None = None
    gender_clf = _gender_classifier(st)
    try:
        if llm_ready and len({str(t.label) for t in turns}) >= 1:
            try:
                labelled, summary = attribute_speakers(job_dir, job, cfg, segments, turns, vocals, policy,
                                                       scaled(progress, 0.45, 0.6), gender_clf)
            except Exception as e:   # LLM, mạng, model embedding lỗi: không chặn khâu, dùng cách gán cũ
                log.warning("gán người nói có LLM lỗi (%s: %s), gán theo lượt nói như cũ",
                            type(e).__name__, e)
                labelled, summary = None, None
        if labelled is None:
            labelled = assign_speakers(segments, turns)
        if gender_clf is not None:
            try:
                voice_genders = speaker_genders(gender_clf, vocals, labelled)
            except Exception as e:
                log.warning("đoán giới tính theo model lỗi (%s), dùng cao độ", e)
    finally:
        if gender_clf is not None:
            gender_clf.unload()
    n_speakers = len({s["speaker"] for s in labelled})
    progress(0.6, f"Đã nhận ra {n_speakers} nhân vật trong {len(labelled)} câu thoại")
    refs = extract_ref_samples(
        str(vocals), labelled, str(job_dir / jobfile.REFS_DIR),
        min_len=float(params.get("ref_min_s", REF_MIN_S)), max_len=float(params.get("ref_max_s", REF_MAX_S)),
        min_confidence=float(params.get("ref_min_confidence", 0.0)), progress=scaled(progress, 0.6, 0.97),
        avoid=overlap_spans(job))
    overlapped = overlap_ids(labelled)
    counts: dict[str, int] = {}
    totals: dict[str, float] = {}
    for seg in labelled:
        flags = seg.get("flags") if isinstance(seg.get("flags"), dict) else {}
        flags["overlap"] = int(seg["id"]) in overlapped
        # âm học chắc mà LLM nói khác: giữ âm học, gắn cờ để người dùng duyệt (docs/adr/1017)
        flags["speaker_conflict"] = bool(seg.pop("speaker_conflict", False))
        seg["flags"] = flags
        # ma trận xưng hô cũ gắn với nhân vật cũ: address_suggest sẽ suy lại người nghe
        seg["addressee"] = None
        lab = str(seg["speaker"])
        counts[lab] = counts.get(lab, 0) + 1
        totals[lab] = totals.get(lab, 0.0) + float(seg["end"]) - float(seg["start"])
    source_lang = job.get("source_lang")
    if source_lang not in ("en", "zh"):
        source_lang = job.get("detected_lang")
    labels = sorted(counts, key=lambda lab: int(lab.split("_")[1]))
    speakers = {lab: _speaker_block(lab, refs.get(lab), default_voice, source_lang, counts[lab], totals[lab])
                for lab in labels}
    if voice_genders is not None:   # model giới tính thay cao độ của mẫu giọng; không đủ chứng cứ thì null
        for lab, block in speakers.items():
            block["gender"] = voice_genders.get(lab)
        log.info("giới tính theo model giọng: %s", {lab: speakers[lab]["gender"] for lab in labels})
    with jobfile.edit(job_dir) as job:
        job["segments"] = labelled
        job["speakers"] = speakers
        job["address_matrix"] = None
        if summary is not None:
            job["attribution"] = summary
        else:
            job.pop("attribution", None)
    _remove_stale_refs(job_dir / jobfile.REFS_DIR, set(labels))   # sau khi job.json mới đã ghi xong
    log.info("diarize: %d nhân vật, %d câu (%d câu chồng lời)", len(speakers), len(labelled), len(overlapped))
    progress(1.0, f"Đã nhận ra {len(speakers)} nhân vật")


# ---- gán người nói có LLM đọc kịch bản (docs/adr/1017) ----

EVIDENCE_DIR = "diarize"


def _source_lang(job: Mapping[str, Any]) -> str:
    for cand in (job.get("source_lang"), job.get("detected_lang")):
        if cand in ("en", "zh"):
            return str(cand)
    return "en"


def _gender_classifier(st: Mapping[str, Any]) -> Any:
    """Model giới tính theo giọng (stages.diarize.evidence.gender_model, dubcore.audio.gender) đã load; thiếu
    model, thiếu torch (profile dev) hay lỗi thì None: giới tính quay về cao độ."""
    ev = st.get("evidence") if isinstance(st.get("evidence"), Mapping) else {}
    model = ev.get("gender_model") if ev.get("enabled", True) else None
    if not model or not Path(str(model)).is_dir():
        return None
    from dubcore.audio.gender import GenderClassifier

    try:
        clf = GenderClassifier(str(model), str(ev.get("device") or "auto"))
        clf.load()
        return clf
    except Exception as e:
        log.info("không nạp được model giới tính (%s): giới tính đoán theo cao độ", e)
        return None


def _evidence(units: list[Any], vocals: Path, st: Mapping[str, Any], cfg: Mapping[str, Any],
              gender_clf: Any = None) -> int:
    """Gắn chứng cứ âm học (dubcore.audio.speaker_embed); thiếu torch/model thì chỉ cao độ."""
    from dubcore.audio.speaker_embed import SpeakerEmbedder, add_evidence

    ev = st.get("evidence") if isinstance(st.get("evidence"), Mapping) else {}
    model = ev.get("model") if ev.get("enabled", True) else None
    embedder = None
    if model and Path(str(model)).is_dir():
        try:
            embedder = SpeakerEmbedder(str(model), str(ev.get("device") or "auto"))
            embedder.load()
        except Exception as e:   # venv không có torch/transformers (profile dev), model hỏng
            log.info("không nạp được model embedding giọng (%s): chỉ dùng nhãn diarizer và cao độ", e)
            embedder = None
    try:
        return add_evidence(units, vocals, embedder, gender_clf)
    finally:
        if embedder is not None:
            embedder.unload()


def attribute_speakers(job_dir: Path, job: Mapping[str, Any], cfg: Mapping[str, Any],
                       segments: list[dict[str, Any]], turns: list[SpeakerTurn], vocals: Path,
                       policy: AttributionPolicy, progress: ProgressFn,
                       gender_clf: Any = None) -> tuple[list[dict[str, Any]] | None, dict[str, Any] | None]:
    """Đơn vị lời -> chứng cứ âm học -> LLM -> hợp nhất -> chia lại câu (dubcore.audio.attribution). Adapter
    dịch không có attribute_speakers (nllb200, mock) thì (None, None): khâu gán theo lượt nói như cũ."""
    tcfg = (cfg.get("stages") or {}).get(Stage.TRANSLATE.value)
    translator = registry.create_from_config(Stage.TRANSLATE, tcfg)
    if not callable(getattr(translator, "attribute_speakers", None)):
        return None, None
    st = cfg["stages"][Stage.DIARIZE.value]
    units = build_units(segments, turns, overlaps=overlap_spans(job))
    progress(0.1, "Đang nghe giọng từng đoạn lời")
    embedded = _evidence(units, vocals, st, cfg, gender_clf)
    progress(0.4, "Đang đọc kịch bản để kiểm tra ai nói câu nào")
    translator.load()
    try:
        llm: LLMResult = translator.attribute_speakers(
            units, _source_lang(job), window=policy.window, overlap=policy.overlap,
            strong=(policy.strong_margin, policy.strong_min_s, policy.strong_share))
    finally:
        translator.unload()
    fin = fuse(units, llm, policy)
    texts = {uid: d.text for uid, d in llm.decisions.items() if d.text}
    pieces = regroup(segments, units, fin, policy, texts)
    pieces = relabel(pieces)
    raw_to_spk: dict[str, str] = {}
    for u in units:
        f = fin[u.uid]
        for p in pieces:
            if float(p["start"]) - 1e-6 <= (u.start + u.end) / 2 <= float(p["end"]) + 1e-6:
                raw_to_spk.setdefault(f.speaker, str(p["speaker"]))
                break
    corrections = []
    for c in llm.corrections:
        u = next((x for x in units if x.uid == c["unit"]), None)
        if u is None:
            continue
        mid = (u.start + u.end) / 2
        host = next((p for p in pieces if float(p["start"]) - 1e-6 <= mid <= float(p["end"]) + 1e-6), None)
        if host is not None:
            corrections.append({"segment_id": int(host["id"]), "from": c["from"], "to": c["to"],
                                "note": c.get("note") or ""})
    decided = sum(1 for f in fin.values() if f.source != SOURCE_ACOUSTIC)
    conflicts = sum(1 for f in fin.values() if f.conflict)
    summary = {
        "version": 1,
        "adapter": str(tcfg.get("adapter")) if isinstance(tcfg, Mapping) else None,
        "units": len(units), "embedded": embedded, "llm_decided": decided, "conflicts": conflicts,
        "nonverbal_units": sum(1 for f in fin.values() if f.nonverbal),
        "merges": [[raw_to_spk.get(a, a), raw_to_spk.get(b, b)] for a, b in llm.merges],
        "corrections": corrections,
        "cast": {raw_to_spk[k]: v for k, v in llm.cast.items() if k in raw_to_spk},
    }
    _write_evidence(job_dir, units, fin, llm)
    log.info("gán người nói có LLM: %d đơn vị (%d có embedding), LLM quyết %d, mâu thuẫn %d, %d câu sau khi "
             "chia lại (trước %d)", len(units), embedded, decided, conflicts, len(pieces), len(segments))
    progress(1.0, "Đã kiểm tra người nói theo kịch bản")
    return pieces, summary


def _write_evidence(job_dir: Path, units: list[Any], fin: Mapping[int, Any], llm: LLMResult) -> None:
    """diarize/evidence.json: chứng cứ và quyết định từng đơn vị, để soát và bench (không phải đầu vào của
    khâu nào)."""
    import json

    rows = []
    for u in units:
        f = fin[u.uid]
        d = llm.decisions.get(u.uid)
        rows.append({"uid": u.uid, "segment": u.seg_id, "start": round(u.start, 3), "end": round(u.end, 3),
                     "text": u.text, "diarizer": u.label, "share": round(u.share, 3), "sims": u.sims,
                     "f0": round(u.f0, 1) if u.f0 else None, "gender": u.gender, "female_p": u.female_p,
                     "nonverbal_rule": u.nonverbal, "crosstalk": u.crosstalk,
                     "llm": None if d is None else {"speaker": d.speaker, "confidence": d.confidence,
                                                   "reason": d.reason, "nonverbal": d.nonverbal,
                                                   "end": d.sentence_end},
                     "final": {"speaker": f.speaker, "source": f.source, "confidence": f.confidence,
                               "conflict": f.conflict, "nonverbal": f.nonverbal}})
    out = job_dir / EVIDENCE_DIR / "evidence.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    jobfile.atomic_write_text(out, json.dumps({"units": rows, "merges": llm.merges}, ensure_ascii=False,
                                              indent=1))


__all__ = ["assign_speakers", "attribute_speakers", "diarize_turns", "label_for", "overlap_ids", "relabel",
           "run", "run_diarization"]
