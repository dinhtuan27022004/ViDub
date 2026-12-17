"""CLI đọc kịch bản bằng giọng mẫu (chạy bằng python của venv adapter TTS, ví dụ indextts):

    python -m dubcore.voiceover plan  --docx kich_ban.docx [--split-before "Ăn ngon mỗi ngày, tiết kiệm"]
    python -m dubcore.voiceover render --docx kich_ban.docx --ref ref.wav [--promo promo.wav] --out thu_muc \
        [--scripts 1,3] [--adapter indextts25_vi] [--device cpu] [--no-verify]

render ghi <out>/<số>_<tên>.wav|.mp3|.json|.srt cho từng kịch bản; cache từng cụm ở --cache (mặc định
<out>/chunks/).
Tham số adapter lấy từ configs/pipeline.yaml (stages.tts hoặc presets.tts.<adapter>), device ghi đè.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Sequence

from dubcore.voiceover.plan import PausePolicy, plan_script
from dubcore.voiceover.script import Script, parse_docx

log = logging.getLogger("dubcore.voiceover")


def slug(text: str, max_len: int = 48) -> str:
    base = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    base = base.replace("đ", "d").replace("Đ", "D")
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").lower()
    return base[:max_len].strip("-") or "kich-ban"


def _scripts(args: argparse.Namespace) -> list[Script]:
    scripts = parse_docx(Path(args.docx), split_before=args.split_before or [])
    if args.scripts:
        wanted = {int(x) for x in args.scripts.split(",") if x.strip()}
        scripts = [s for s in scripts if s.index in wanted]
    return scripts


def cmd_plan(args: argparse.Namespace) -> int:
    for s in _scripts(args):
        chunks = plan_script(s, PausePolicy())
        print(f"===== {s.index:02d} {s.name} ({len(s.lines)} dòng, {len(chunks)} cụm)")
        for c in chunks:
            print(f"  {c.style:7} nhịp {c.pace:.2f} ({c.pace_reason}) nghỉ {c.pause_after_ms:4d} ms"
                  f" | {c.tts_text}")
    return 0


def _adapter_stage_cfg(adapter: str) -> dict[str, Any]:
    from dubcore.core.config import load_config

    cfg = load_config()
    tts = cfg["stages"]["tts"]
    if tts.get("adapter") == adapter:
        return {"adapter": adapter, "params": dict(tts.get("params") or {}),
                "verify": tts.get("verify") or {}}
    preset = (cfg.get("presets", {}).get("tts", {}) or {}).get(adapter)
    if preset is None:
        raise SystemExit(f"không có adapter TTS {adapter!r} trong configs/pipeline.yaml")
    return {"adapter": preset.get("adapter", adapter), "params": dict(preset.get("params") or {}),
            "verify": tts.get("verify") or {}}


def cmd_render(args: argparse.Namespace) -> int:
    import dubcore.adapters  # noqa: F401  đăng ký adapter
    from dubcore.core import registry
    from dubcore.core.config import default_paths, load_config
    from dubcore.core.interfaces import Stage
    from dubcore.voiceover.render import RenderConfig, Renderer

    scripts = _scripts(args)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    st = _adapter_stage_cfg(args.adapter)
    params = dict(st["params"])
    if args.device:
        params["device"] = args.device
    adapter = registry.create(Stage.TTS, st["adapter"], params)
    t0 = time.monotonic()
    adapter.load()
    log.info("nạp %s trên %s: %.1fs", st["adapter"], params.get("device", "mặc định"), time.monotonic() - t0)
    if args.flow:
        return _render_takes(args, scripts, adapter, st["adapter"], out_dir)
    verifier = None
    if not args.no_verify:
        from dubcore.tts.verify import Verifier

        vcfg = dict(st["verify"])
        vcfg.update(enabled=True, device="cpu" if args.device == "cpu" else vcfg.get("device", "auto"))
        verifier = Verifier.from_cfg({"verify": vcfg}, default_paths(load_config()))
        verifier.load()
    cfg = RenderConfig(ref_wav=Path(args.ref), promo_wav=Path(args.promo) if args.promo else None,
                       seed=args.seed, max_attempts=1 if args.no_verify else args.max_attempts,
                       target_rate=args.rate if args.rate > 0 else None)

    def progress(i: int, n: int, r: Any) -> None:
        mark = "" if r.syllable_errors is None else f" sai {r.syllable_errors}/{r.syllables} âm tiết"
        pace = f" {r.rate:.1f}/{r.target_rate:.1f} ât/s x{r.speed:.2f}" if r.rate and r.target_rate else ""
        print(f"[{i}/{n}] {r.style:7} {r.duration:5.2f}s x{r.attempts}{mark}{pace} | {r.tts_text[:70]}",
              flush=True)

    cache_dir = Path(args.cache) if args.cache else out_dir / "chunks"
    renderer = Renderer(adapter, cfg, verifier=verifier, cache_dir=cache_dir, progress=progress)
    summary: list[dict[str, Any]] = []
    for s in scripts:
        chunks = plan_script(s, PausePolicy())
        print(f"===== {s.index:02d} {s.name}: {len(chunks)} cụm", flush=True)
        t1 = time.monotonic()
        results = renderer.synth_all(chunks)
        base = out_dir / f"{s.index:02d}_{slug(s.title or s.label)}"
        tl = renderer.assemble(results, base, title=s.name,
                               extra_meta={"adapter": st["adapter"], "seed": args.seed,
                                           "ref": Path(args.ref).name,
                                           "promo": Path(args.promo).name if args.promo else None})
        summary.append({"index": s.index, "name": s.name, "file": base.with_suffix(".mp3").name,
                        "duration": tl["duration"], "chunks": len(chunks),
                        "retaken": sum(1 for r in results if r.attempts > 1),
                        "syllable_errors": sum(r.syllable_errors or 0 for r in results),
                        "syllables": sum(r.syllables or 0 for r in results),
                        "synth_s": round(time.monotonic() - t1, 1)})
        print(f"----- xong {base.name}: {tl['duration']:.1f}s audio, {summary[-1]['synth_s']}s", flush=True)
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                              encoding="utf-8")
    return 0


def _render_takes(args: argparse.Namespace, scripts: list[Script], adapter: Any, name: str,
                  out_dir: Path) -> int:
    """Chế độ đọc liền mạch (--flow): nhiều lần sinh mỗi cụm, chọn bằng PhoWhisper-large (voiceover.takes)."""
    from dubcore.core.config import default_paths, load_config
    from dubcore.tts.verify import VerifyConfig, create_judge
    from dubcore.voiceover.render import RenderConfig, Renderer, StyleSpec
    from dubcore.voiceover.takes import TakesConfig, choose_takes, synth_takes

    cfg = TakesConfig(ref_wav=Path(args.ref), flow_wav=Path(args.flow), takes=args.takes, seed=args.seed,
                      target_rate=args.rate if args.rate > 0 else 4.4)
    cache = Path(args.cache) if args.cache else out_dir / "takes"
    planned = [(s, plan_script(s, PausePolicy())) for s in scripts]
    takes = [synth_takes(adapter, chunks, cfg, cache,
                         lambda i, n, t: print(f"[{i}/{n}] {t[:70]}", flush=True)) for _, chunks in planned]
    adapter.unload()
    models = Path(default_paths(load_config())["models_dir"])
    judge = create_judge(VerifyConfig(enabled=True, judge="phowhisper_large", batch_size=8,
                                      model_path=str(models / "PhoWhisper-large"),
                                      device=args.device or "cuda"))
    judge.load()
    styles = {"normal": StyleSpec(), "promo": StyleSpec(gain_db=1.0), "heading": StyleSpec(gain_db=1.0)}
    renderer = Renderer(adapter, RenderConfig(ref_wav=cfg.ref_wav, styles=styles, seed=args.seed),
                        cache_dir=cache)
    heard = [json.loads(Path(p).read_text(encoding="utf-8")) for p in args.heard or []]
    summary: list[dict[str, Any]] = []
    for (s, chunks), paths in zip(planned, takes):
        base = out_dir / f"{s.index:02d}_{slug(s.title or s.label)}"
        results = choose_takes(judge, chunks, paths, cfg, out_dir / f"{s.index:02d}_cum", heard)
        tl = renderer.assemble(results, base, title=s.name, extra_meta={
            "adapter": name, "seed": args.seed, "ref": cfg.ref_wav.name, "flow": cfg.flow_wav.name})
        summary.append({"index": s.index, "name": s.name, "file": base.with_suffix(".mp3").name,
                        "duration": tl["duration"], "chunks": len(chunks), "takes": cfg.takes,
                        "syllable_errors": sum(r.syllable_errors or 0 for r in results),
                        "syllables": sum(r.syllables or 0 for r in results)})
        print(f"----- xong {base.name}: {tl['duration']:.1f}s", flush=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(prog="python -m dubcore.voiceover", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "render"):
        p = sub.add_parser(name)
        p.add_argument("--docx", required=True)
        p.add_argument("--split-before", action="append", help="tiền tố dòng buộc tách sang kịch bản mới")
        p.add_argument("--scripts", help="chỉ các kịch bản này (số thứ tự, cách nhau dấu phẩy)")
        if name == "render":
            p.add_argument("--ref", required=True, help="mẫu giọng (wav)")
            p.add_argument("--promo", help="mẫu nhấn cho phần khuyến mại (wav)")
            p.add_argument("--flow",
                           help="mẫu đọc liền mạch (wav): lấy nhịp, cảm xúc; bật chế độ nhiều lần sinh")
            p.add_argument("--takes", type=int, default=8, help="số lần sinh mỗi cụm khi có --flow")
            p.add_argument("--heard", action="append",
                           help="json tên file -> lời do máy chép khác nghe, chấm cùng PhoWhisper")
            p.add_argument("--out", required=True)
            p.add_argument("--cache", help="thư mục cache từng cụm (mặc định <out>/chunks)")
            p.add_argument("--adapter", default="indextts25_vi")
            p.add_argument("--device", help="cpu | cuda | cuda:N (ghi đè cấu hình)")
            p.add_argument("--seed", type=int, default=1234)
            p.add_argument("--rate", type=float, default=4.4,
                           help="tốc độ đích của câu kể (âm tiết/giây); 0 = tốc độ tự nhiên của model")
            p.add_argument("--max-attempts", type=int, default=3)
            p.add_argument("--no-verify", action="store_true")
    args = ap.parse_args(argv)
    return cmd_plan(args) if args.cmd == "plan" else cmd_render(args)


if __name__ == "__main__":
    sys.exit(main())
