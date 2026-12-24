#!/usr/bin/env python3
"""Bước 1 của quy trình dữ liệu fine-tune IndexTTS 2.5: tải audio YouTube.

Đọc FineTune/IndexTTS2_Finetune_YouTube_Dataset.xlsx (sheet Danh_Sach_Video + Danh_Sach_Playlist),
chọn video theo ngân sách giờ thô từng miền, rồi tải luồng audio gốc (không chuyển mã) về ổ 2T.

Các lệnh con (chạy lần lượt, chạy lại được, không tải trùng):
  sources   đọc xlsx -> manifest/sources.tsv
  list      liệt kê video trong từng playlist/kênh -> manifest/entries/<source_id>.jsonl
  plan      chọn video theo ngân sách -> manifest/plan.tsv
  download  tải theo plan.tsv -> raw/<domain>/<source_id>/<video_id>.<ext> (+ .info.json)
  status    thống kê theo miền: giờ dự kiến / đã tải / dung lượng
  all       sources + list + plan + download + status

Bố cục đầu ra (out_dir trong configs/step1_download.yaml):
  raw/<domain>/<source_id>/<video_id>.opus|.m4a   audio gốc YouTube (thường opus 48 kHz)
  raw/<domain>/<source_id>/<video_id>.info.json   metadata yt-dlp (tiêu đề, kênh, thời lượng)
  manifest/sources.tsv, plan.tsv, downloaded.tsv  danh mục; downloaded.tsv là đầu vào của Bước 2
  manifest/archive.txt                            download-archive của yt-dlp (để chạy tiếp)
  logs/download-<thời điểm>.log, logs/failed.tsv
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path

import openpyxl
import yaml

REPO = Path(__file__).resolve().parents[2]
DEFAULT_CFG = REPO / "FineTune" / "configs" / "step1_download.yaml"
AUDIO_EXTS = (".opus", ".m4a", ".webm", ".ogg", ".mp3", ".aac", ".wav", ".flac")

SOURCE_COLS = ["kind", "domain", "lang", "source_id", "title", "url", "note"]
PLAN_COLS = ["domain", "lang", "source_id", "kind", "video_id", "duration_s", "title", "url"]
DL_COLS = ["domain", "lang", "source_id", "video_id", "duration_s", "path", "bytes", "acodec", "asr",
           "title", "channel"]


def load_cfg(path: Path) -> dict:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = Path(cfg["out_dir"])
    cfg["_out"] = out
    cfg["_manifest"] = out / "manifest"
    cfg["_raw"] = out / "raw"
    cfg["_logs"] = out / "logs"
    for p in (cfg["_manifest"] / "entries", cfg["_raw"], cfg["_logs"], Path(cfg["ytdlp_cache_dir"])):
        p.mkdir(parents=True, exist_ok=True)
    return cfg


def write_tsv(path: Path, cols: list[str], rows: list[dict]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else str(r.get(k)).replace("\t", " ").replace("\n", " "))
                        for k in cols})
    tmp.replace(path)


def read_tsv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


# ---------------------------------------------------------------- sources
def cmd_sources(cfg: dict) -> list[dict]:
    wb = openpyxl.load_workbook(REPO / cfg["xlsx"], data_only=False)
    rows: list[dict] = []
    ws = wb["Danh_Sach_Video"]
    hdr = [c.value for c in ws[1]]
    for r in ws.iter_rows(min_row=2, values_only=True):
        d = dict(zip(hdr, r))
        if not d.get("Source ID") or not d.get("Link YouTube"):
            continue
        rows.append({"kind": "video", "domain": d["Domain"], "lang": d["Ngôn ngữ"], "source_id": d["Source ID"],
                     "title": d["Tên video"], "url": d["Link YouTube"].strip(), "note": d.get("Ghi chú") or ""})
    ws = wb["Danh_Sach_Playlist"]
    hdr = [c.value for c in ws[1]]
    for r in ws.iter_rows(min_row=2, values_only=True):
        d = dict(zip(hdr, r))
        if not d.get("Source ID") or not d.get("Link YouTube"):
            continue
        rows.append({"kind": "playlist", "domain": d["Domain"], "lang": d["Ngôn ngữ"], "source_id": d["Source ID"],
                     "title": d["Tên Playlist / Kênh"], "url": d["Link YouTube"].strip(),
                     "note": d.get("Ghi chú") or ""})
    for x in cfg.get("extra_sources") or []:  # nguồn bổ sung ngoài xlsx (configs/step1_download.yaml)
        rows.append({"kind": "playlist", **{k: x.get(k, "") for k in SOURCE_COLS if k != "kind"}})
    ids = [r["source_id"] for r in rows]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        sys.exit(f"Source ID trùng trong xlsx: {sorted(dup)}")
    write_tsv(cfg["_manifest"] / "sources.tsv", SOURCE_COLS, rows)
    nv = sum(r["kind"] == "video" for r in rows)
    print(f"[sources] {nv} video lẻ + {len(rows) - nv} playlist/kênh -> {cfg['_manifest'] / 'sources.tsv'}")
    return rows


# ---------------------------------------------------------------- list
def _ydl(cfg: dict, extra: dict | None = None):
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "cachedir": cfg["ytdlp_cache_dir"],
            "ignoreerrors": True, "sleep_interval_requests": cfg.get("sleep_requests_s", 1)}
    if cfg.get("cookies_file"):
        opts["cookiefile"] = cfg["cookies_file"]
    opts.update(extra or {})
    return yt_dlp.YoutubeDL(opts)


def source_opts(cfg: dict, sid: str) -> dict:
    """Tuỳ chọn riêng của một nguồn: extra_sources[...] + source_max_hours."""
    opts = {"max_hours": cfg.get("source_max_hours", {}).get(sid)}
    for x in cfg.get("extra_sources") or []:
        if x["source_id"] == sid:
            opts.update({k: v for k, v in x.items() if v is not None})
    return opts


def _flat(cfg: dict, url: str, limit: int | None = None) -> list[dict]:
    with _ydl(cfg, {"extract_flat": "in_playlist", "playlistend": limit or cfg["list_limit"]}) as y:
        info = y.extract_info(url, download=False)
    return list((info or {}).get("entries") or [])


def _is_video(e: dict) -> bool:
    url = e.get("url") or ""
    return e.get("ie_key") == "Youtube" or ("watch?v=" in url) or ("/shorts/" in url)


def list_source(cfg: dict, src: dict) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()

    def add(e: dict, parent: str) -> None:
        vid = e.get("id")
        if not vid or vid in seen:
            return
        seen.add(vid)
        out.append({"video_id": vid, "duration_s": e.get("duration"), "title": e.get("title"),
                    "live_status": e.get("live_status"), "availability": e.get("availability"),
                    "url": f"https://www.youtube.com/watch?v={vid}", "parent": parent})

    nested = 0
    for e in _flat(cfg, src["url"], source_opts(cfg, src["source_id"]).get("list_limit")):
        if not e:
            continue
        if _is_video(e):
            add(e, src["url"])
        elif nested < cfg["max_nested_playlists"]:  # kênh /playlists, /podcasts -> mở playlist con
            nested += 1
            sub = e.get("url") or ""
            for se in _flat(cfg, sub):
                if se and _is_video(se):
                    add(se, sub)
    return out


def cmd_list(cfg: dict, only: set[str] | None, refresh: bool) -> None:
    for src in read_tsv(cfg["_manifest"] / "sources.tsv"):
        if src["kind"] != "playlist" or (only and src["source_id"] not in only):
            continue
        path = cfg["_manifest"] / "entries" / f"{src['source_id']}.jsonl"
        if path.exists() and not refresh:
            continue
        try:
            entries = list_source(cfg, src)
        except Exception as ex:  # noqa: BLE001 - một nguồn lỗi không dừng cả bước
            print(f"[list] {src['source_id']}: LỖI {ex}")
            continue
        with path.open("w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        hrs = sum(e["duration_s"] or 0 for e in entries) / 3600
        print(f"[list] {src['source_id']:<22} {len(entries):>4} video, {hrs:7.1f} h  ({src['url']})")


# ---------------------------------------------------------------- plan
def _waterfill(budget: float, avail: dict[str, float]) -> dict[str, float]:
    """Chia đều ngân sách giữa các nguồn; nguồn nào không đủ hàng thì phần dư chia cho nguồn còn lại."""
    alloc = {k: 0.0 for k in avail}
    left = {k: v for k, v in avail.items() if v > 0}
    while budget > 1e-6 and left:
        share = budget / len(left)
        done = [k for k, v in left.items() if v <= share]
        if not done:
            for k in left:
                alloc[k] += share
            break
        for k in done:
            alloc[k] += left[k]
            budget -= left[k]
            del left[k]
    return alloc


def cmd_plan(cfg: dict) -> None:
    sources = read_tsv(cfg["_manifest"] / "sources.tsv")
    lo, hi = cfg["min_duration_s"], cfg["max_duration_s"]
    plan: list[dict] = []
    taken: set[str] = set()

    # 1) Video lẻ: chọn tay, lấy hết (chỉ bỏ live). Thời lượng lấy từ xlsx hoặc metadata sau khi tải.
    wb = openpyxl.load_workbook(REPO / cfg["xlsx"], data_only=False)
    ws = wb["Danh_Sach_Video"]
    hdr = [c.value for c in ws[1]]
    minutes = {}
    for r in ws.iter_rows(min_row=2, values_only=True):
        d = dict(zip(hdr, r))
        if d.get("Source ID") and isinstance(d.get("Số phút"), (int, float)):
            minutes[d["Source ID"]] = float(d["Số phút"])
    for s in sources:
        if s["kind"] != "video":
            continue
        vid = _video_id(s["url"])
        if vid in taken:
            continue
        taken.add(vid)
        plan.append({**s, "video_id": vid, "duration_s": round(minutes.get(s["source_id"], 0) * 60)})

    # 2) Playlist/kênh: chia phần ngân sách còn lại của miền.
    by_domain: dict[str, list[dict]] = {}
    for s in sources:
        if s["kind"] == "playlist":
            by_domain.setdefault(s["domain"], []).append(s)
    for domain, srcs in by_domain.items():
        used = sum(float(p["duration_s"] or 0) for p in plan if p["domain"] == domain) / 3600
        budget = max(0.0, float(cfg["domain_raw_hours"].get(domain, 0)) - used)
        cands: dict[str, list[dict]] = {}
        avail: dict[str, float] = {}
        title_ex = re.compile(cfg["title_exclude"], re.I) if cfg.get("title_exclude") else None
        loop_ex = re.compile(cfg["loop_exclude"], re.I) if cfg.get("loop_exclude") else None
        for s in srcs:
            so = source_opts(cfg, s["source_id"])
            extra_ex = re.compile(so["extra_exclude"], re.I) if so.get("extra_exclude") else None
            path = cfg["_manifest"] / "entries" / f"{s['source_id']}.jsonl"
            if not path.exists():
                print(f"[plan] {s['source_id']}: chưa có danh sách (chạy lệnh list), bỏ qua")
                continue
            ok = []
            for line in path.read_text(encoding="utf-8").splitlines():
                e = json.loads(line)
                d = e.get("duration_s")
                if e["video_id"] in taken or e.get("live_status") in ("is_live", "is_upcoming", "post_live"):
                    continue
                if e.get("availability") in ("subscriber_only", "premium_only", "needs_auth"):
                    continue
                if d is None or not (lo <= d <= hi):
                    continue
                t = e.get("title") or ""
                if (title_ex and title_ex.search(t)) or (extra_ex and extra_ex.search(t)) or \
                        (so.get("skip_loops") and loop_ex and loop_ex.search(t)):
                    continue
                ok.append(e)
            if so.get("order") == "spread":  # rải đều theo thời gian thay vì chỉ lấy video mới nhất
                random.Random(s["source_id"]).shuffle(ok)
            ok = ok[: int(so.get("max_videos") or cfg["max_videos_per_source"])]
            cap = float(so.get("max_hours") or 1e9)
            cands[s["source_id"]] = ok
            avail[s["source_id"]] = min(cap, sum(e["duration_s"] for e in ok) / 3600)
        alloc = _waterfill(budget, avail)
        src_by_id = {s["source_id"]: s for s in srcs}
        for sid, ok in cands.items():
            h = 0.0
            for e in ok:
                if h >= alloc[sid] or e["video_id"] in taken:
                    continue
                taken.add(e["video_id"])
                h += e["duration_s"] / 3600
                s = src_by_id[sid]
                plan.append({"domain": domain, "lang": s["lang"], "source_id": sid, "kind": "playlist",
                             "video_id": e["video_id"], "duration_s": e["duration_s"], "title": e["title"],
                             "url": e["url"]})
    write_tsv(cfg["_manifest"] / "plan.tsv", PLAN_COLS, plan)
    _print_table("plan", plan, cfg)


def _video_id(url: str) -> str:
    from urllib.parse import parse_qs, urlparse
    u = urlparse(url)
    if u.netloc.endswith("youtu.be"):
        return u.path.strip("/")
    return parse_qs(u.query).get("v", [u.path.rsplit("/", 1)[-1]])[0]


def _print_table(tag: str, rows: list[dict], cfg: dict) -> None:
    agg: dict[str, list[float]] = {}
    for r in rows:
        a = agg.setdefault(r["domain"], [0, 0.0])
        a[0] += 1
        a[1] += float(r["duration_s"] or 0) / 3600
    print(f"[{tag}] {'miền':<12}{'số video':>9}{'giờ thô':>10}{'ngân sách':>11}")
    for d in cfg["domain_raw_hours"]:
        n, h = agg.get(d, [0, 0.0])
        print(f"[{tag}] {d:<12}{n:>9}{h:>10.1f}{cfg['domain_raw_hours'][d]:>11}")
    print(f"[{tag}] {'TỔNG':<12}{sum(a[0] for a in agg.values()):>9}{sum(a[1] for a in agg.values()):>10.1f}"
          f"{sum(cfg['domain_raw_hours'].values()):>11}")


# ---------------------------------------------------------------- download
def _ytdlp_base(cfg: dict) -> list[str]:
    cmd = [sys.executable, "-m", "yt_dlp",
           "-f", "bestaudio/best", "-x", "--audio-format", "best",   # giữ codec gốc, chỉ tách khỏi video
           "--js-runtimes", "node",
           "--cache-dir", cfg["ytdlp_cache_dir"],
           "--download-archive", str(cfg["_manifest"] / "archive.txt"),
           "--write-info-json", "--no-write-playlist-metafiles", "--no-overwrites", "--continue",
           "--no-playlist", "--ignore-errors", "--no-progress", "--newline",
           "--retries", str(cfg["retries"]), "--fragment-retries", str(cfg["retries"]),
           "--sleep-requests", str(cfg["sleep_requests_s"]),
           "--sleep-interval", str(cfg["sleep_interval_s"]),
           "--max-sleep-interval", str(cfg["max_sleep_interval_s"]),
           "--match-filter", "!is_live & live_status != 'is_upcoming'"]
    if cfg.get("cookies_file"):
        cmd += ["--cookies", cfg["cookies_file"]]
    return cmd


def cmd_download(cfg: dict, only: set[str] | None, domains: set[str] | None, limit: int | None) -> None:
    plan = read_tsv(cfg["_manifest"] / "plan.tsv")
    if only:
        plan = [p for p in plan if p["source_id"] in only]
    if domains:
        plan = [p for p in plan if p["domain"] in domains]
    if limit:
        done0 = _archive_ids(cfg)
        plan = [p for p in plan if p["video_id"] not in done0][:limit]
    log = cfg["_logs"] / f"download-{dt.datetime.now():%Y%m%d-%H%M%S}.log"
    # Thiếu bộ giải JS của YouTube nên thỉnh thoảng gặp 403 thoáng qua: tải lại phần lỗi thêm vài lượt.
    for n in range(1, int(cfg.get("retry_passes", 3)) + 1):
        done = _archive_ids(cfg)
        todo = [p for p in plan if p["video_id"] not in done]
        print(f"[download] lượt {n}: {len(plan)} trong plan, {len(plan) - len(todo)} đã có, sẽ tải {len(todo)}",
              flush=True)
        if not todo:
            break
        _download_pass(cfg, todo, log)
    cmd_catalog(cfg)
    print(f"[download] log: {log}")


def _download_pass(cfg: dict, todo: list[dict], log: Path) -> None:
    groups: dict[tuple[str, str], list[dict]] = {}
    for p in todo:
        groups.setdefault((p["domain"], p["source_id"]), []).append(p)
    for (domain, sid), items in groups.items():
        dest = cfg["_raw"] / domain / sid
        dest.mkdir(parents=True, exist_ok=True)
        batch = cfg["_logs"] / f"batch-{sid}.txt"
        batch.write_text("\n".join(p["url"] for p in items) + "\n", encoding="utf-8")
        cmd = _ytdlp_base(cfg) + ["-P", str(dest), "-P", f"temp:{dest / '.part'}",
                                  "-o", "%(id)s.%(ext)s", "-a", str(batch)]
        hrs = sum(float(p["duration_s"] or 0) for p in items) / 3600
        print(f"[download] {domain}/{sid}: {len(items)} video, ~{hrs:.1f} h", flush=True)
        with log.open("a", encoding="utf-8") as lf:
            lf.write(f"\n===== {domain}/{sid} {dt.datetime.now().isoformat()}\n")
            lf.flush()
            subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, check=False)
        batch.unlink(missing_ok=True)
        _record_failures(cfg, items)
        cmd_catalog(cfg, quiet=True)


def _archive_ids(cfg: dict) -> set[str]:
    p = cfg["_manifest"] / "archive.txt"
    if not p.exists():
        return set()
    return {ln.split()[-1] for ln in p.read_text().splitlines() if ln.strip()}


def _record_failures(cfg: dict, items: list[dict]) -> None:
    done = _archive_ids(cfg)
    path = cfg["_logs"] / "failed.tsv"
    old = {r["video_id"]: r for r in read_tsv(path)}
    for p in items:
        if p["video_id"] in done:
            old.pop(p["video_id"], None)
        else:
            old[p["video_id"]] = {**p, "when": dt.datetime.now().isoformat(timespec="seconds")}
    write_tsv(path, PLAN_COLS + ["when"], list(old.values()))


def cmd_catalog(cfg: dict, quiet: bool = False) -> list[dict]:
    """Quét raw/ -> manifest/downloaded.tsv (đầu vào của Bước 2)."""
    lang = {s["source_id"]: s["lang"] for s in read_tsv(cfg["_manifest"] / "sources.tsv")}
    rows = []
    for info in sorted(cfg["_raw"].glob("*/*/*.info.json")):
        vid = info.name[: -len(".info.json")]
        audio = next((info.with_name(vid + e) for e in AUDIO_EXTS if info.with_name(vid + e).exists()), None)
        if audio is None:
            continue
        try:
            meta = json.loads(info.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            meta = {}
        sid, domain = info.parent.name, info.parent.parent.name
        rows.append({"domain": domain, "lang": lang.get(sid, ""), "source_id": sid, "video_id": vid,
                     "duration_s": meta.get("duration"), "path": str(audio), "bytes": audio.stat().st_size,
                     "acodec": meta.get("acodec"), "asr": meta.get("asr"), "title": meta.get("title"),
                     "channel": meta.get("channel") or meta.get("uploader")})
    write_tsv(cfg["_manifest"] / "downloaded.tsv", DL_COLS, rows)
    if not quiet:
        _print_table("đã tải", rows, cfg)
        gb = sum(int(r["bytes"]) for r in rows) / 1e9
        print(f"[đã tải] dung lượng {gb:.2f} GB -> {cfg['_manifest'] / 'downloaded.tsv'}")
    return rows


def cmd_status(cfg: dict) -> None:
    plan = read_tsv(cfg["_manifest"] / "plan.tsv")
    if plan:
        _print_table("plan", plan, cfg)
    cmd_catalog(cfg)
    failed = read_tsv(cfg["_logs"] / "failed.tsv")
    if failed:
        print(f"[status] {len(failed)} video chưa tải được: {cfg['_logs'] / 'failed.tsv'}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["sources", "list", "plan", "download", "status", "all"])
    ap.add_argument("--config", type=Path, default=DEFAULT_CFG)
    ap.add_argument("--source", action="append", help="chỉ xử lý source_id này (lặp được)")
    ap.add_argument("--domain", action="append", help="chỉ tải miền này (lặp được)")
    ap.add_argument("--limit", type=int, help="download: chỉ tải N video đầu (chạy thử)")
    ap.add_argument("--refresh", action="store_true", help="list: liệt kê lại cả nguồn đã có danh sách")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    only = set(a.source) if a.source else None
    doms = set(a.domain) if a.domain else None
    if a.cmd in ("sources", "all"):
        cmd_sources(cfg)
    if a.cmd in ("list", "all"):
        cmd_list(cfg, only, a.refresh)
    if a.cmd in ("plan", "all"):
        cmd_plan(cfg)
    if a.cmd in ("download", "all"):
        cmd_download(cfg, only, doms, a.limit)
    if a.cmd == "status":
        cmd_status(cfg)


if __name__ == "__main__":
    os.umask(0o002)
    main()
