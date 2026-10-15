"""dubcore.core.preview: bản xem trước H.264 480p, AAC 96 kbps stereo, +faststart cho trình phát web."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import media_builder as mb
import pytest

from dubcore.core.interfaces import AdapterError
from dubcore.core.preview import PreviewSettings, preview_args, render_preview, scale_filter

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

DUR = 3.0


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("preview"))


@pytest.fixture(scope="module")
def tone(work: Path) -> Path:
    return mb.write_wav(work / "tone.wav", mb.dialogue([mb.Line(0.5, 2.0)], DUR))


def test_settings_defaults_and_params() -> None:
    s = PreviewSettings()
    assert (s.height, s.crf, s.maxrate, s.bufsize, s.preset, s.audio_bitrate) == \
        (480, 28, "900k", "1800k", "veryfast", "96k")
    custom = PreviewSettings.from_params({"preview_height": 360, "preview_crf": None,
                                          "preview_maxrate": "600k"})
    assert (custom.height, custom.crf, custom.maxrate) == (360, 28, "600k")
    for bad in ({"height": 100}, {"crf": 52}, {"preset": "placebo"}, {"keyframe_s": 0.1}):
        with pytest.raises(AdapterError) as ei:
            PreviewSettings(**bad)  # type: ignore[arg-type]
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_preview_args() -> None:
    assert scale_filter(480) == "scale=w=-2:h='trunc(min(480,ih)/2)*2'"
    args = preview_args(Path("in.mkv"), Path("out.mp4.part"))
    assert args[:2] == ["-i", "in.mkv"] and "0:a:0?" in args and args[-3:] == ["-f", "mp4", "out.mp4.part"]
    joined = " ".join(args)
    for want in ("-c:v libx264", "-preset veryfast", "-crf 28", "-maxrate 900k", "-bufsize 1800k",
                 "-pix_fmt yuv420p", "-c:a aac", "-b:a 96k", "-ac 2", "-movflags +faststart"):
        assert want in joined
    with_audio = preview_args(Path("v.mp4"), Path("o.part"), audio=Path("vi.wav"))
    assert with_audio[:4] == ["-i", "v.mp4", "-i", "vi.wav"] and "1:a:0" in with_audio


@pytest.mark.parametrize("size,want", [("1920x1080", (854, 480)), ("640x361", (640, 360)),
                                       ("720x1280", (270, 480))])
def test_render_preview_sizes(work: Path, tone: Path, size: str, want: tuple[int, int]) -> None:
    src = mb.make_video(work / f"src_{size}.mp4", DUR, tone, size=size)
    out = render_preview(src, work / f"out_{size}" / "preview.mp4", total_s=DUR)
    info = mb.assert_preview(out, src, height=want[1])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (int(video["width"]), int(video["height"])) == want
    assert not list(out.parent.glob("*.part"))


def test_render_preview_replaces_audio_and_reports_progress(work: Path, tone: Path) -> None:
    src = mb.make_video(work / "silent_src.mp4", DUR, None, size="1280x720")
    seen: list[float] = []
    out = render_preview(src, work / "with_audio.mp4", audio=tone, total_s=DUR,
                         progress=lambda f, m: seen.append(f))
    assert mb.decoded_duration(out) == pytest.approx(DUR, abs=0.1)
    assert seen and seen == sorted(seen) and seen[-1] <= 1.0


def test_render_preview_failure_leaves_no_part(work: Path) -> None:
    bad = work / "bad.mp4"
    bad.write_bytes(b"khong phai video" * 50)
    out = work / "bad_out" / "preview.mp4"
    with pytest.raises(AdapterError) as ei:
        render_preview(bad, out)
    assert ei.value.code == "FFMPEG_FAILED"
    assert not out.exists() and not list(out.parent.glob("*.part"))
