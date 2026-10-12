"""Chạy trọn pipeline lồng tiếng cho một video từ dòng lệnh, không cần web/API/worker.

Script làm thay phần API, orchestrator và runner: tạo thư mục job và job.json như POST /api/v1/jobs,
chạy từng khâu bằng `python -m dubcore.run` trong đúng venv của adapter (registry.stage_command), và tự
"duyệt" hai điểm dừng: awaiting_speakers (đặt tên nhân vật, chạy address_suggest, duyệt ma trận gợi ý)
và awaiting_review (giữ bản dịch).

Ví dụ:
    source scripts/dev-env.sh
    python scripts/run_full.py data/samples/sample_en_01/source.mp4 --profile dev
    python scripts/run_full.py phim.mp4 --profile cpu_debug --lang zh
    python scripts/run_full.py phim.mp4 --profile gpu12 --tts f5tts_vi
    python scripts/run_full.py phim.mp4 --profile gpu12 --translate xai
    python scripts/run_full.py --job-dir data/jobs/job_xxxxxxxx --from tts --profile dev  # chạy lại
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from dubcore.core import jobfile, registry
from dubcore.core.config import default_job_options, load_config

STAGES = ("extract", "separate", "asr", "diarize", "translate", "tts", "mix")
JOB_SUBDIRS = ("input", "audio", "stems", "refs", "refs/lines", "tts", "tts/tmp", "mix", "output", "logs")
ID_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"   # Crockford base32 chữ thường (bỏ i, l, o, u)


def new_id(prefix: str) -> str:
    return f"{prefix}_" + "".join(secrets.choice(ID_ALPHABET) for _ in range(8))


def create_job(media: Path, data_dir: Path, cfg: dict[str, Any], lang: str, tts: str | None,
               translate: str | None = None) -> Path:
    """Thư mục job và job.json ban đầu như POST /api/v1/jobs ghi."""
    job_id = new_id("job")
    job_dir = data_dir / "jobs" / job_id
    for sub in JOB_SUBDIRS:
        (job_dir / sub).mkdir(parents=True, exist_ok=True)
    rel = jobfile.input_rel(media.suffix or ".mp4")
    part = job_dir / (rel + ".part")
    shutil.copyfile(media, part)
    os.replace(part, job_dir / rel)
    options = default_job_options(cfg)
    options["source_lang"] = lang
    if tts:
        options.setdefault("tts", {})["adapter"] = tts
    if translate:
        options.setdefault("translation", {})["adapter"] = translate
    job = {"schema_version": "1.0", "job_id": job_id, "video": rel, "status": "queued", "source_lang": lang,
           "detected_lang": None, "detected_lang_prob": None, "options": options, "run_no": 1,
           "speakers": {}, "address_matrix": None, "segments": []}
    jobfile.save(job_dir, job, validate=True)
    return job_dir


def set_status(job_dir: Path, status: str) -> None:
    with jobfile.edit(job_dir) as job:
        job["status"] = status


def export_run(job_dir: Path, from_stage: str | None) -> None:
    """Phần runner làm trước mỗi khâu: trạng thái running và khối run trong job.json."""
    with jobfile.edit(job_dir) as job:
        no = int(job.get("run_no") or 1)
        job["status"] = "running"
        job["run"] = {"run_no": no, "from_stage": from_stage, "only_stale": False, "keep_manual_edits": True}


def run_cmd(name: str, job_dir: Path, cfg: dict[str, Any], cfg_path: Path, profile: str) -> None:
    job = jobfile.load(job_dir)
    cmd = registry.stage_command(cfg, name, job_dir, profile, job_options=job.get("options"))
    if not Path(cmd[0]).is_file():
        sys.exit(f"Chưa dựng venv cho {name}: {cmd[0]} (chạy scripts/build_envs.sh)")
    env = {**os.environ, "DUB_PROFILE": profile, "DUB_CONFIG": str(cfg_path)}
    log = job_dir / jobfile.log_rel(name)
    log.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    print(f"▶ {name:<16} {Path(cmd[0]).parent.parent.name:<8}", end="", flush=True)
    with open(log, "ab") as err:
        proc = subprocess.run(cmd, check=False, stdout=subprocess.PIPE, stderr=err, cwd=job_dir, env=env)
    dt = time.monotonic() - t0
    last = proc.stdout.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
    if proc.returncode != 0:
        print(f" LỖI (mã {proc.returncode}, {dt:.1f} s)\n  {last[0][:600]}\n  log: {log}")
        set_status(job_dir, "failed")
        sys.exit(proc.returncode)
    print(f" xong {dt:6.1f} s")


def confirm_speakers(job_dir: Path) -> None:
    """Thay trang Thông tin nhân vật: đặt tên Nhân vật n, giữ giọng gốc (clone)."""
    with jobfile.edit(job_dir) as job:
        for i, (label, sp) in enumerate(sorted(job["speakers"].items(),
                                               key=lambda kv: int(kv[0].split("_")[1]))):
            if not sp.get("name") or sp["name"] == label:
                sp["name"] = f"Nhân vật {i + 1}"


def approve_matrix(job_dir: Path) -> None:
    """Thay trang Ma trận xưng hô: duyệt nguyên gợi ý."""
    with jobfile.edit(job_dir) as job:
        matrix = job["address_matrix"]
        matrix["approved_version"] = matrix["version"]
        matrix["approved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        job["status"] = "queued"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", nargs="?", type=Path, help="video gốc (mp4, mkv, mov, webm)")
    ap.add_argument("--job-dir", type=Path, help="dùng job có sẵn thay vì tạo mới")
    ap.add_argument("--from", dest="from_stage", choices=STAGES, help="chạy từ khâu này (cùng --job-dir)")
    ap.add_argument("--profile", default=os.environ.get("DUB_PROFILE", "dev"),
                    help="dev (mock, CPU) | cpu_debug (model nhỏ, CPU) | gpu12 | gpu24")
    ap.add_argument("--lang", default="auto", choices=("auto", "en", "zh"), help="ngôn ngữ trong video")
    ap.add_argument("--tts", 
                    help="TTS: indextts25_vi (mặc định), indextts2_vi, f5tts_vi, vixtts, mms_tts_vie...")
    ap.add_argument("--translate", help="preset dịch: xah (mặc định), openrouter, xai, qwen25_hf, nllb200")
    ap.add_argument("--config", type=Path, default=None, 
                    help="mặc định DUB_CONFIG hoặc configs/pipeline.yaml")
    a = ap.parse_args()

    root = Path(__file__).resolve().parents[1]
    cfg_path = a.config or Path(os.environ.get("DUB_CONFIG", root / "configs" / "pipeline.yaml"))
    cfg = load_config(cfg_path)
    data_dir = Path(os.environ.get("DUB_DATA_DIR", root / "data"))

    if a.job_dir:
        job_dir = a.job_dir.resolve()
        start = a.from_stage or "extract"
    elif a.video:
        job_dir = create_job(a.video.resolve(), data_dir, cfg, a.lang, a.tts, a.translate)
        start = "extract"
    else:
        ap.error("cần video hoặc --job-dir")
    print(f"Job: {job_dir}  (profile {a.profile})")

    for stage in STAGES[STAGES.index(start):]:
        if stage == "translate":
            job = jobfile.load(job_dir)
            matrix = job.get("address_matrix")
            if not matrix or matrix.get("approved_version") != matrix.get("version"):
                confirm_speakers(job_dir)
                run_cmd("address_suggest", job_dir, cfg, cfg_path, a.profile)
                approve_matrix(job_dir)
        export_run(job_dir, start)
        run_cmd(stage, job_dir, cfg, cfg_path, a.profile)
        if stage == "diarize":
            set_status(job_dir, "awaiting_speakers")
        elif stage == "translate":
            set_status(job_dir, "awaiting_review")      # tự duyệt: giữ nguyên bản dịch
    set_status(job_dir, "completed")

    job = jobfile.load(job_dir)
    run_no = int(job.get("run_no") or 1)
    print(f"\nXong: {job_dir / 'output' / f'r{run_no}' / 'dubbed.mp4'}")
    print(f"Phụ đề, câu dịch, thời lượng: {job_dir / 'job.json'}")


if __name__ == "__main__":
    main()
