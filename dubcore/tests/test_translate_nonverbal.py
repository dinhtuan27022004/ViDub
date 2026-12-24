"""Văn nói đời thường và câu không lời giữ tiếng gốc (docs/adr/0997): luật nhận câu không lời, dấu "<GIỮ>"
của LLM, prompt văn nói, khâu translate bỏ qua câu không lời, retranslate luôn dịch, tts bỏ qua, mix phát lại
giọng gốc, phụ đề không có lời Việt."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Sequence

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf
from test_translate_stage import build_job, make_cfg, stage_over, write_job

from dubcore.adapters.mix.ffmpeg_mix import FfmpegMix
from dubcore.core import jobfile, progress
from dubcore.core.interfaces import AdapterBase, Stage, StageError, TranslateCapabilities, TranslateItem
from dubcore.core.progress import MemoryChannel
from dubcore.core.registry import register
from dubcore.mix import mix_and_render
from dubcore.mix.render import job_clips, keep_spans
from dubcore.mix.subtitles import render_subtitles
from dubcore.translate import prompts as P
from dubcore.translate import stage as translate_stage
from dubcore.translate.api import TranslateContext
from dubcore.translate.nonverbal import (
    KEEP_MARKER,
    is_keep_marker,
    is_nonverbal,
    llm_keep_allowed,
    source_size,
)

# ---- luật nhận câu không lời ----

NONVERBAL_EN = [
    "Ah!", "Aah", "Ahh...", "Aaaaah!", "AAAAHHHH!!!", "Argh!", "Aargh", "Aaaarrrgh!", "Oh.", "Ohhh...", "Ooh",
    "Uh...", "Uhh", "Um", "Umm", "Hmm?", "Hmmmm", "Huh?", "Hah!", "Ha!", "Ha ha ha", "Haha", "Hahaha!",
    "Hahahaaa", "Heh", "Hehe", "Muahahaha!", "Wow!", "Whoa!", "Woah", "Ow!", "Owww", "Ouch!", "Ugh.",
    "Ughhh", "Eh?", "Gah!", "Grrr", "Shh!", "Shhhh", "Phew.", "Yikes!", "Oof", "Mm.", "Mmm", "Mhm",
    "Mm-hmm", "Uh-huh", "Uh-oh", "Oh, ah, ugh!", "- Oh!", "Sigh...", "Sighs.", "Whew!", "Pfff", "Huff",
    "[screams]", "(laughing)", "*gasps*", "[sighs] Hmm.", "♪ la la la ♪", "♪…♪", "...",
]
NONVERBAL_ZH = [
    "啊！", "啊啊啊啊", "阿", "哦", "噢", "喔", "嗯", "嗯嗯", "呃……", "额", "哎", "哎呀！", "哎呀呀", "哎哟",
    "唉", "哇！", "哇哦", "呀", "嘿！", "嘿嘿", "哈", "哈哈", "哈哈哈！", "呵呵", "嘻嘻", "哼！", "呜呜呜",
    "嘘——", "（笑）", "【音乐】", "啊 oh", "嗐", "唉——", "唉……",
]
VERBAL = [
    "No!", "Nooooo!", "Yes", "Yesss", "Yeah", "Hey!", "Stop!", "Help!", "Wait!", "Okay", "Hi", "Go!", "Mom!",
    "Oh, no!", "Oh my God", "Ah, I see.", "Aha, gotcha", "(laughing) No way!", "[screams] Help me!", "Hello",
    "He", "Yo", "123", "不", "好", "喂", "走", "救命", "啊，救命！", "嘿，你好", "嘿哈", "哦，是吗", "阿明",
    "我要杀了你", "", "Sigh of relief.", "唉，算了吧",
]


@pytest.mark.parametrize("text", NONVERBAL_EN + NONVERBAL_ZH)
def test_nonverbal_lines(text: str) -> None:
    assert is_nonverbal(text) is True


@pytest.mark.parametrize("text", VERBAL)
def test_meaningful_lines_are_not_nonverbal(text: str) -> None:
    assert is_nonverbal(text) is False


def test_keep_marker_forms() -> None:
    for ok in (KEEP_MARKER, "<giữ>", ' "<GIỮ>" ', "＜GIỮ＞", "<GIU>.", "〈GIỮ〉"):
        assert is_keep_marker(ok), ok
    for bad in ("Giữ!", "GIỮ", "<GIỮ> lấy nó", "Giữ lấy!", "", None):
        assert not is_keep_marker(bad), bad


def test_llm_keep_allowed_only_for_short_sources() -> None:
    assert source_size("I will kill you") == (4, 0) and source_size("我要杀了你") == (0, 5)
    assert llm_keep_allowed("Hngh!") and llm_keep_allowed("Rrraaah ha ha") and llm_keep_allowed("啊呀呀呀")
    assert not llm_keep_allowed("I will kill you") and not llm_keep_allowed("我要杀了你")
    assert not llm_keep_allowed("[screams]")   # chỉ có mô tả: luật đã bắt, LLM không cần


# ---- prompt văn nói ----

def _item(i: int, text: str) -> TranslateItem:
    return TranslateItem(id=i, text=text, max_chars=46, speaker="SPK_0", addressee="SPK_1",
                         address_term="anh", self_term="tôi", min_syllables=4, max_syllables=8)


def test_translate_prompt_has_spoken_style_rules_and_examples() -> None:
    system = P.translate_messages([_item(1, "Where are you going?")], "en", [])[0]["content"]
    assert "VĂN NÓI ĐỜI THƯỜNG" in system
    for particle in ("à", "ư", "nhé", "nhỉ", "đấy", "chứ", "mà", "thôi", "cơ", "hả"):
        assert particle in system
    assert "\"phẩm hạnh\" → \"đức tính\"" in system and "\"không tưởng\" → \"không ai ngờ tới\"" in system
    assert "\"hiểm họa\" → \"mối nguy\"" in system
    assert "\"Tôi mang ký ức của cậu ấy\"" in system and "\"một cách\"" in system and "\"của\"" in system
    assert "độ mạnh của cảm xúc và câu chửi" in system
    assert 4 <= len(P.STYLE_EXAMPLES) <= 12
    assert any(P.has_han(src) for src, _, _ in P.STYLE_EXAMPLES)                     # có nguồn tiếng Trung
    assert any(src.isascii() for src, _, _ in P.STYLE_EXAMPLES)                     # và tiếng Anh
    for src, stiff, good in P.STYLE_EXAMPLES:
        assert f"Gốc: {src} | Tránh: {stiff} | Nên: {good}" in system
        assert "một cách" not in good
    # vẫn giữ các luật cũ: xưng hô, âm tiết, thuật ngữ, JSON
    assert "đã gọi người nghe thì ĐÚNG" in system and "TUYỆT ĐỐI không vượt quá số âm tiết tối đa" in system
    assert "Giữ đúng thuật ngữ" in system and "Chỉ trả về một đối tượng JSON" in system
    assert KEEP_MARKER in system and "\"9\": \"<GIỮ>\"" in system


def test_keep_rule_off_for_retranslate_and_shorten_style() -> None:
    ctx = TranslateContext(allow_keep=False)
    system = P.translate_messages([_item(1, "Argh!")], "en", [], ctx)[0]["content"]
    assert P.NO_KEEP_RULE.strip() in system and P.KEEP_RULE.strip() not in system
    assert "\"9\": \"<GIỮ>\"" not in system and "VĂN NÓI ĐỜI THƯỜNG" in system
    shorten = P.shorten_messages([_item(2, "You came too late.")], ["Sao bây giờ anh mới chịu tới vậy?"])
    assert "văn nói đời thường" in shorten[0]["content"] and KEEP_MARKER in shorten[0]["content"]


# ---- khâu translate ----

@pytest.fixture
def scripted(registry_sandbox: Any) -> dict[str, Any]:
    """Adapter dịch giả "scripted": câu trả lời theo bảng answers {id: [lần 1, lần 2, ...]} (hết thì câu dịch
    mặc định), ghi lại các câu và ngữ cảnh của mỗi lời gọi."""
    rec: dict[str, Any] = {"calls": [], "contexts": [], "answers": {}}

    @register(Stage.TRANSLATE, "scripted", venv="core")
    class Scripted(AdapterBase):
        def __init__(self) -> None:
            self.capabilities = TranslateCapabilities(languages=frozenset({"en", "zh"}), uses_context=True,
                                                      uses_address=True, respects_max_chars=True)

        def load(self) -> None:
            pass

        def unload(self) -> None:
            pass

        def translate(self, items: Sequence[TranslateItem], src_lang: str, glossary: Any, prog: Any, *,
                      context: TranslateContext | None = None) -> list[str]:
            rec["calls"].append([it.id for it in items])
            rec["contexts"].append(context)
            out = []
            for it in items:
                queue = rec["answers"].get(it.id) or []
                term = (it.address_term or "này").capitalize()
                out.append(queue.pop(0) if queue else f"{term} đi đâu thế {it.id}, nói mau lên nào?")
            return out

    return rec


def _job(texts: list[str]) -> dict[str, Any]:
    job = build_job(len(texts))
    for seg, text in zip(job["segments"], texts):
        seg["text"] = text
    return job


def test_stage_keeps_nonverbal_lines_without_llm(tmp_path: Path, pipeline_cfg: dict[str, Any],
                                                 scripted: dict[str, Any]) -> None:
    job = _job(["Where are you going 1?", "Aaaargh!", "[laughing]", "Where are you going 4?", "哈哈哈！"])
    job["segments"][1]["tts"] = {"audio": "tts/2.wav", "duration": 1.0}   # giọng cũ: không lồng nữa
    jd = write_job(tmp_path, job)
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("scripted")),
                        progress.MemoryChannel())
    assert scripted["calls"] == [[1, 4]]                     # câu không lời không gửi cho LLM
    out = jobfile.segment_map(jobfile.load(jd, validate=True))
    for sid in (2, 3, 5):
        seg = out[sid]
        assert seg["keep_original"] is True and seg["keep_original_by"] == "rule" and seg["vi"] is None
        assert seg["translation"] == {"stale": False, "matrix_version": 1, "reason": "nonverbal"}
        assert seg["flags"]["too_long"] is False and seg["flags"]["too_short"] is False
        assert seg["flags"]["address_mismatch"] is False
        assert seg["vi_max_syllables"] >= 1                 # ngân sách vẫn có cho API
    assert out[1]["vi"].startswith("Anh đi đâu thế") and out[4]["vi"].startswith("Ông đi đâu thế")
    for sid in (1, 4):
        assert out[sid]["keep_original"] is False
    # Ngữ cảnh của lô vẫn có câu không lời (không kèm lời Việt) để LLM hiểu mạch.
    ctx = scripted["contexts"][0]
    assert ctx.allow_keep is True
    # Chạy lại: câu đã giữ tiếng gốc không dịch lại, không gọi LLM.
    scripted["calls"] = []
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("scripted")),
                        progress.MemoryChannel())
    assert scripted["calls"] == []


def test_user_decision_is_respected(tmp_path: Path, pipeline_cfg: dict[str, Any],
                                    scripted: dict[str, Any]) -> None:
    job = _job(["Argh!", "Where are you going 2?", "Oh!"])
    job["segments"][0].update(keep_original=False, keep_original_by="user")     # người dùng muốn dịch
    job["segments"][1].update(keep_original=True, keep_original_by="user")      # người dùng muốn giữ
    jd = write_job(tmp_path, job)
    scripted["answers"] = {1: [KEEP_MARKER, "Á, đau quá!"]}
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("scripted")),
                        progress.MemoryChannel())
    out = jobfile.segment_map(jobfile.load(jd, validate=True))
    assert scripted["calls"] == [[1], [1]]           # LLM trả "<GIỮ>" cho câu người dùng muốn dịch: hỏi lại
    assert P.MUST_TRANSLATE_NOTE in scripted["contexts"][1].notes
    assert out[1]["vi"] == "Á, đau quá!" and out[1]["keep_original"] is False
    assert out[1]["keep_original_by"] == "user"
    assert out[2]["keep_original"] is True and out[2]["vi"] is None and out[2]["keep_original_by"] == "user"
    assert out[3]["keep_original"] is True and out[3]["keep_original_by"] == "rule"


def test_llm_keep_marker(tmp_path: Path, pipeline_cfg: dict[str, Any], scripted: dict[str, Any]) -> None:
    job = _job(["Hnnngh rrrah!", "I will never forgive you for this", "Where are you going 3?"])
    jd = write_job(tmp_path, job)
    scripted["answers"] = {1: [KEEP_MARKER], 2: [" \"<GIỮ>\" ", "Tôi sẽ không bao giờ tha thứ cho ông đâu!"]}
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("scripted")),
                        progress.MemoryChannel())
    assert scripted["calls"] == [[1, 2, 3], [2]]
    out = jobfile.segment_map(jobfile.load(jd, validate=True))
    assert out[1]["keep_original"] is True and out[1]["keep_original_by"] == "llm" and out[1]["vi"] is None
    assert out[1]["translation"]["reason"] == "nonverbal" and out[1]["flags"]["too_short"] is False
    assert out[2]["keep_original"] is False and out[2]["vi"] == "Tôi sẽ không bao giờ tha thứ cho ông đâu!"
    assert out[3]["keep_original"] is False


def test_llm_marker_twice_on_long_line_fails(tmp_path: Path, pipeline_cfg: dict[str, Any],
                                             scripted: dict[str, Any]) -> None:
    jd = write_job(tmp_path, _job(["I will never forgive you for this"]))
    scripted["answers"] = {1: [KEEP_MARKER, KEEP_MARKER]}
    with pytest.raises(StageError) as ei:
        translate_stage.run(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("scripted")),
                            progress.MemoryChannel())
    assert ei.value.details["adapter_code"] == "EMPTY_TRANSLATION"


def test_retranslate_turns_kept_line_into_translation(tmp_path: Path, pipeline_cfg: dict[str, Any],
                                                      scripted: dict[str, Any]) -> None:
    job = _job(["Argh!", "Where are you going 2?"])
    translation = {"stale": False, "matrix_version": 1, "reason": "nonverbal"}
    job["segments"][0].update(keep_original=True, keep_original_by="rule", translation=translation)
    jd = write_job(tmp_path, job)
    scripted["answers"] = {1: [KEEP_MARKER, "Á á á!"]}
    cfg = make_cfg(pipeline_cfg, jd, "retranslate", stage_over=stage_over("scripted"))
    translate_stage.run_task("retranslate", jd, cfg, ["seg_00001"], progress.MemoryChannel())
    assert scripted["contexts"][0].allow_keep is False          # retranslate không cho giữ tiếng gốc
    assert P.MUST_TRANSLATE_NOTE in scripted["contexts"][1].notes
    seg = jobfile.segment_map(jobfile.load(jd, validate=True))[1]
    assert seg["vi"] == "Á á á!" and seg["keep_original"] is False and seg["keep_original_by"] == "user"
    assert seg["translation"] == {"stale": False, "matrix_version": 1}


def test_cli_dev_profile_keeps_nonverbal(tmp_path: Path, run_cli: Callable[..., Any]) -> None:
    job = _job(["Where are you going 1?", "Ahhh!"])
    job["options"]["translation"].pop("adapter")       # profile dev: adapter mock
    jd = write_job(tmp_path, job)
    proc = run_cli(["translate", "--job-dir", str(jd), "--profile", "dev"])
    assert proc.returncode == 0, proc.stderr
    out = jobfile.segment_map(jobfile.load(jd, validate=True))
    assert out[2]["keep_original"] is True and out[2]["vi"] is None and out[1]["vi"]


# ---- phụ đề ----

def test_subtitles_skip_vietnamese_of_kept_lines() -> None:
    segs = [{"id": 1, "start": 1.0, "end": 2.0, "text": "Where?", "vi": "Đâu?"},
            {"id": 2, "start": 3.0, "end": 4.0, "text": "Aaah!", "vi": "Á!", "keep_original": True}]
    vi = render_subtitles(segs, "vtt", "vi")
    assert "Đâu?" in vi and "Á!" not in vi and vi.count("-->") == 1
    both = render_subtitles(segs, "vtt", "both")
    assert "Aaah!" in both and "Á!" not in both and both.count("-->") == 2


# ---- tts ----

def test_tts_stage_skips_kept_lines(fast_tmp_path: Path, pipeline_cfg: dict[str, Any], tone: Any) -> None:
    from test_tts_stage import make_job, run_stage

    jd = make_job(fast_tmp_path / "data", 3, tone=tone)
    with jobfile.edit(jd) as job:
        seg = job["segments"][1]
        seg.update(vi=None, keep_original=True, keep_original_by="rule")
    run_stage(pipeline_cfg, jd)
    out = jobfile.segment_map(jobfile.load(jd, validate=True))
    assert out[1]["tts"]["audio"] == "tts/1.wav" and out[3]["tts"]["audio"] == "tts/3.wav"
    assert out[2].get("tts") is None and not (jd / "tts/2.wav").exists()


# ---- mix ----

def test_keep_spans_pad_merge_and_avoid_dubbed_lines() -> None:
    def seg(sid: int, s: float, e: float, keep: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {"id": sid, "start": s, "end": e, "text": "x"}
        if keep:
            out["keep_original"] = True
        else:
            out["tts"] = {"audio": f"tts/{sid}.wav"}
        return out

    job = {"segments": [
        seg(1, 1.0, 2.0), seg(2, 2.05, 3.0, True),          # đệm trước không lấn vào câu 1 (tới 2,0)
        seg(3, 3.0, 3.5, True),                             # liền câu 2: gộp
        seg(4, 3.55, 5.0),                                  # đệm sau cắt tại đầu câu 4
        seg(5, 6.0, 7.0, True), seg(6, 6.5, 6.8),           # câu lồng tiếng nằm giữa: chia hai đoạn
        seg(7, 9.0, 9.5, True),
        {"id": 8, "start": 9.55, "end": 9.9, "text": "y", "vi": "Ừ."},   # chưa có giọng vẫn là câu lồng tiếng
        seg(9, 0.0, 0.3, True),
    ]}
    assert keep_spans(job) == [(0.0, 0.4), (2.0, 3.55), (5.9, 6.5), (6.8, 7.1), (8.9, 9.55)]
    assert keep_spans(job, duration=9.52)[-1] == (8.9, 9.52)
    # Câu giữ tiếng gốc không có clip giọng Việt dù còn khối tts cũ.
    job["segments"][1]["tts"] = {"audio": "tts/2.wav"}
    assert keep_spans(job)[1] == (2.0, 3.55)


@pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")
def test_mix_plays_original_vocals_for_kept_lines(fast_tmp_path: Path) -> None:
    work = fast_tmp_path
    keep_hz, leak_hz = 3000.0, 4200.0
    clips = {"tts/1.wav": mb.tts_clip(work / "c1.wav", 2.0, f0=140, seed=1),
             "tts/4.wav": mb.tts_clip(work / "c4.wav", 1.2, f0=140, seed=4)}
    segs = [mb.tts_segment(1, 1.0, 3.5, "tts/1.wav"), mb.tts_segment(2, 5.0, 6.0, "tts/2.wav"),
            mb.tts_segment(3, 7.0, 8.0, None), mb.tts_segment(4, 8.05, 9.5, "tts/4.wav")]
    for seg in segs[1:3]:
        seg.update(vi=None, keep_original=True, keep_original_by="rule")
    jd = mb.mix_job(work, "keep", segments=segs, clips=clips)
    # stem giọng gốc: tiếng hét (3 kHz) ở câu 2 và 3, lời gốc (4,2 kHz) ở câu 1 và 4 không được lọt ra.
    sr = 44_100
    vocals = np.zeros((int(12.0 * sr), 2), np.float32)

    def put(hz: float, a: float, b: float, amp: float = 0.2) -> None:
        t = np.arange(int((b - a) * sr)) / sr
        vocals[int(a * sr):int(a * sr) + len(t)] += (amp * np.sin(2 * np.pi * hz * t))[:, None]

    put(leak_hz, 1.0, 3.5)
    put(leak_hz, 8.05, 9.5)
    put(keep_hz, 5.0, 6.0)
    put(keep_hz, 7.0, 8.2)          # tiếng hét kéo dài sang câu 4: phần sau 8,05 không được giữ
    sf.write(str(jd / jobfile.VOCALS), vocals, sr, subtype="PCM_16")
    with jobfile.edit(jd) as job:
        job["vocals"] = jobfile.VOCALS
    job = jobfile.load(jd)
    assert [c.wav_path.name for c in job_clips(job, jd)[0]] == ["1.wav", "4.wav"]
    result = mix_and_render(FfmpegMix(), job, jd, 1, progress=MemoryChannel("mix"))
    assert result["keep_spans"] == [[4.9, 6.1], [6.9, 8.05]] and result["preview"] == "output/r1/preview.mp4"
    assert set(result["applied_speed"]) == {"1", "4"}
    for rel in ("mix/vi_voice.wav", result["dubbed_audio"]):
        x, rate = sf.read(str(jd / rel), dtype="float32", always_2d=True)
        mono = x.mean(axis=1)

        def band(hz: float, a: float, b: float, mono: np.ndarray = mono, rate: int = rate) -> float:
            return mb.band_db(mono[int(a * rate):int(b * rate)], rate, hz - 15, hz + 15)

        assert band(keep_hz, 5.2, 5.8) > band(keep_hz, 3.8, 4.6) + 30         # câu 2: giọng gốc có mặt
        assert band(keep_hz, 7.2, 7.8) > band(keep_hz, 3.8, 4.6) + 30         # câu 3
        assert band(keep_hz, 8.3, 9.3) < band(keep_hz, 7.2, 7.8) - 30         # không lấn sang câu 4
        assert band(leak_hz, 1.2, 3.3) < band(keep_hz, 5.2, 5.8) - 30         # câu lồng tiếng: không lọt
    # fade 30 ms: mẫu đầu đoạn gần như lặng
    x, rate = sf.read(str(jd / "mix/vi_voice.wav"), dtype="float32")
    head = x[int(4.9 * rate):int(4.9 * rate) + int(0.003 * rate)]
    assert float(np.max(np.abs(head))) < 0.05
    assert (jd / result["video"]).is_file() and not (jd / "mix/keep").exists()
