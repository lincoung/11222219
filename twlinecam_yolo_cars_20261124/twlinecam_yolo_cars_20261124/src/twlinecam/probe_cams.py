"""逐台檢測攝影機：取流 N 秒，確認串流真的有畫面在更新。

讀 var/twlinecam/hsinchu_cams.json（由 twlinecam_list.py 產生），
輸出 var/twlinecam/probe_<時間>/report.{json,csv} 與 shots/（每台的第一張與最後一張）。
只解碼、不編碼成影片。請在專案根目錄執行。
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ffmpeg_utils  # noqa: E402
import streamtype  # noqa: E402

FIELDS = [
    "id", "name", "location", "lat", "lon", "stream_type", "status", "frames", "duration_sec", "width", "height",
    "mean_diff", "first_shot", "last_shot", "error", "stream_url", "checked_at",
]
_SHOWINFO_RE = re.compile(r"Parsed_showinfo.*\bn:\s*\d+")
_TIMEOUT_RE = re.compile(r"timed out|timeout", re.IGNORECASE)
_HTTP_ERR_RE = re.compile(r"(HTTP error \d+[^\n]*|Server returned [^\n]+)")


def detect_type(url: str, listed: str, timeout: float = 8.0) -> tuple[str, str]:
    """清單格式為 unknown 時，連線看 Content-Type 再判斷。回傳 (格式, 說明)。"""
    if listed != "unknown":
        return listed, ""
    import requests

    try:
        with requests.get(url, stream=True, timeout=timeout) as resp:
            detected = streamtype.classify_content_type(resp.headers.get("Content-Type", ""))
            if resp.status_code != 200:
                return "unknown", f"HTTP {resp.status_code} {resp.headers.get('Content-Type', '')}".strip()
            return detected, ""
    except Exception as exc:  # 連線層級的錯誤、異常的回應標頭等
        return "unknown", f"{type(exc).__name__}: {exc}"[:200]


def frame_diff(first: Path, last: Path) -> float:
    """兩張圖縮成 64x64 灰階後的平均絕對差（0–255）。"""

    def load(path: Path) -> np.ndarray:
        with Image.open(path) as im:
            return np.asarray(im.convert("L").resize((64, 64)), dtype=np.float32)

    return float(np.abs(load(first) - load(last)).mean())


def run_ffmpeg(ffmpeg: str, url: str, stream_type: str, seconds: float, first: Path, last: Path):
    """解碼 seconds 秒。回傳 (真實解碼幀數, stderr 文字, 是否被強制逾時)。"""
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "info", "-nostdin", "-y"]
    cmd += ["-use_wallclock_as_timestamps", "1", *ffmpeg_utils.input_args(stream_type)]
    cmd += ["-t", str(seconds), "-i", url, "-an", "-map", "0:v:0", "-fps_mode", "passthrough"]
    cmd += ["-frames:v", "1", "-update", "1", str(first)]
    cmd += ["-map", "0:v:0", "-fps_mode", "passthrough", "-update", "1", str(last)]
    cmd += ["-map", "0:v:0", "-fps_mode", "passthrough", "-vf", "showinfo", "-f", "null", "-"]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace",
            timeout=seconds + 20, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        err = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return len(_SHOWINFO_RE.findall(err)), err, True
    return len(_SHOWINFO_RE.findall(proc.stderr)), proc.stderr, False


def last_error_line(stderr: str) -> str:
    m = _HTTP_ERR_RE.search(stderr)
    if m:
        return m.group(1)[:200]
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    return (lines[-1] if lines else "")[:200]


def probe_one(cam: dict, ffmpeg: str, shots: Path, opts: argparse.Namespace,
              host_locks: dict[str, threading.Semaphore]) -> dict:
    result = {
        "id": cam["id"], "name": cam["name"], "location": cam.get("location", ""),
        "lat": cam.get("lat"), "lon": cam.get("lon"),
        "stream_type": cam["stream_type"], "status": "error", "frames": 0, "duration_sec": 0.0, "width": None, "height": None,
        "mean_diff": None, "first_shot": "", "last_shot": "", "error": "",
        "stream_url": cam["stream_url"], "checked_at": "",
    }
    url = (cam.get("stream_url") or "").strip()
    if not url:
        result["status"] = "untested"
        result["error"] = "資料來源未提供串流網址"
        result["checked_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        return result

    host = urlparse(url).netloc
    with host_locks[host]:
        started = time.monotonic()
        stype, note = detect_type(url, cam["stream_type"])
        result["stream_type"] = stype
        if stype not in streamtype.SUPPORTED:
            result["status"] = "unsupported"
            result["error"] = note
            result["checked_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            return result

        first = shots / f"{cam['id']}_first.jpg"
        last = shots / f"{cam['id']}_last.jpg"
        for p in (first, last):
            p.unlink(missing_ok=True)
        frames, stderr, killed = run_ffmpeg(ffmpeg, url, stype, opts.seconds, first, last)
        result["duration_sec"] = round(time.monotonic() - started, 1)

    result["frames"] = frames
    result["checked_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    if first.exists():
        result["first_shot"] = first.name
        with Image.open(first) as im:
            result["width"], result["height"] = im.size
    if last.exists():
        result["last_shot"] = last.name

    if frames == 0:
        if killed or _TIMEOUT_RE.search(stderr):
            result["status"] = "timeout"
        else:
            result["status"] = "error"
        result["error"] = last_error_line(stderr)
    elif frames < opts.min_frames:
        result["status"] = "no_frames"
        result["error"] = f"只解出 {frames} 幀（門檻 {opts.min_frames}）"
    else:
        diff = frame_diff(first, last)
        result["mean_diff"] = round(diff, 2)
        result["status"] = "ok" if diff >= opts.freeze_threshold else "frozen"
    return result


def write_reports(results: list[dict], out_dir: Path, summary: dict) -> tuple[Path, Path]:
    json_path = out_dir / "report.json"
    csv_path = out_dir / "report.csv"
    json_path.write_text(
        json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(results)
    return json_path, csv_path


def main(argv: list[str] | None = None) -> int:
    root = Path.cwd() / "var" / "twlinecam"
    ap = argparse.ArgumentParser(description="逐台檢測攝影機是否有畫面")
    ap.add_argument("--input", type=Path, default=root / "hsinchu_cams.json", help="清單 JSON")
    ap.add_argument("--seconds", type=float, default=2.0, help="每台取流秒數（預設 2）")
    ap.add_argument("--workers", type=int, default=1, help="同時檢測的台數（預設 1，避免對主機造成壓力）")
    ap.add_argument("--per-host", type=int, default=2, help="同一主機最多同時連線數（預設 2）")
    ap.add_argument("--min-frames", type=int, default=2, help="至少要解出幾幀才算有畫面（預設 2）")
    ap.add_argument("--freeze-threshold", type=float, default=0.3,
                    help="首尾畫面平均差低於此值視為凍結（0–255，預設 0.3）")
    ap.add_argument("--limit", type=int, help="只測前 N 台（除錯用）")
    ap.add_argument("--id", action="append", help="只測指定 ID，可重複")
    opts = ap.parse_args(argv)

    if not opts.input.is_file():
        print(f"找不到清單：{opts.input}。請先執行 bin/twlinecam_list.py", file=sys.stderr)
        return 1

    cams = json.loads(opts.input.read_text(encoding="utf-8"))["cameras"]
    if opts.id:
        cams = [c for c in cams if c["id"] in set(opts.id)]
    if opts.limit:
        cams = cams[: opts.limit]
    if not cams:
        print("沒有要檢測的攝影機。", file=sys.stderr)
        return 1

    ffmpeg = ffmpeg_utils.find_tool("ffmpeg") or ""
    needs_ffmpeg = any((cam.get("stream_url") or "").strip() for cam in cams)
    if needs_ffmpeg and not ffmpeg:
        print("找不到 FFmpeg。macOS 可先執行：brew install ffmpeg", file=sys.stderr)
        return 1

    stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    out_dir = opts.input.parent / f"probe_{stamp}"
    shots = out_dir / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    host_locks = {
        urlparse(c["stream_url"]).netloc: threading.Semaphore(opts.per_host) for c in cams
    }

    print(f"檢測 {len(cams)} 台，每台 {opts.seconds:g} 秒，{opts.workers} 個 worker → {out_dir}")
    started = time.monotonic()
    results: dict[str, dict] = {}
    done = 0
    try:
        with ThreadPoolExecutor(max_workers=opts.workers) as pool:
            futures = {pool.submit(probe_one, c, ffmpeg, shots, opts, host_locks): c for c in cams}
            for fut in as_completed(futures):
                cam = futures[fut]
                try:
                    res = fut.result()
                except Exception as exc:  # 單台失敗不得中斷整體
                    res = {k: "" for k in FIELDS}
                    res.update(id=cam["id"], name=cam["name"], stream_type=cam["stream_type"],
                               location=cam.get("location", ""),
                               status="error", error=f"{type(exc).__name__}: {exc}"[:200],
                               stream_url=cam["stream_url"])
                results[cam["id"]] = res
                done += 1
                print(f"[{done}/{len(cams)}] {res['status']:<11} {res['id']} {res['name']}"
                      + (f"  ({res['error']})" if res["error"] else ""))
    except KeyboardInterrupt:
        print("\n已中斷，輸出目前已完成的結果。", file=sys.stderr)

    ordered = [results[c["id"]] for c in cams if c["id"] in results]
    summary = {
        "total": len(ordered),
        "by_status": dict(Counter(r["status"] for r in ordered)),
        "elapsed_sec": round(time.monotonic() - started, 1),
        "params": {k: str(v) if isinstance(v, Path) else v for k, v in vars(opts).items()},
        "started_at": stamp,
    }
    json_path, csv_path = write_reports(ordered, out_dir, summary)
    print(f"完成：{summary['by_status']}，耗時 {summary['elapsed_sec']} 秒")
    print(f"報告：{json_path}\n      {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
