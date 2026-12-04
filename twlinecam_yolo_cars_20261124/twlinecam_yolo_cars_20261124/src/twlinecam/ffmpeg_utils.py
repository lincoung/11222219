"""ffmpeg 相關的共用函式（tw-live-cam-mac.py 與 probe_cams.py 共用）。"""

from __future__ import annotations

import os
import shutil
import subprocess

BREW_PATHS = "/opt/homebrew/bin:/usr/local/bin"
RW_TIMEOUT_US = "15000000"


def find_tool(name: str) -> str | None:
    """Homebrew 路徑（Apple Silicon / Intel）可能不在 GUI/IDE 啟動的 PATH 中。"""
    path = os.environ.get("PATH", "") + os.pathsep + BREW_PATHS
    return shutil.which(name, path=path)


def has_encoder(ffmpeg: str, name: str) -> bool:
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        check=False,
    )
    return name in result.stdout


def input_args(stream_type: str | None = None) -> list[str]:
    """依串流類型給 ffmpeg 的輸入參數。MJPEG 需指定 mpjpeg；HLS 讓 ffmpeg 自動偵測。"""
    args = ["-rw_timeout", RW_TIMEOUT_US]
    if stream_type == "mjpeg":
        args += ["-f", "mpjpeg"]
    return args


def probe_size(
    ffprobe: str, url: str, stream_type: str | None = "mjpeg", timeout: int = 60
) -> tuple[int, int] | None:
    """用 ffprobe 取得串流解析度；失敗回傳 None。"""
    cmd = [ffprobe, "-v", "error", *input_args(stream_type)]
    cmd += [
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=p=0:s=x",
        url,
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, check=False, timeout=timeout
        )
        w, h = result.stdout.strip().splitlines()[0].split("x")
        return int(w), int(h)
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return None
