from __future__ import annotations

import signal
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


CAMERA_ID = "HSZ169"
CAMERA_URL = (
    "https://nvr3.hccg.gov.tw/thi-vms/cgi-bin/zms"
    "?monitor=104&user=viewer&pass=--"
)
RECORD_SECONDS = 60
# 以本機時間為準的固定輸出幀率：串流停滯時以最後一張 frame 補滿空檔
OUTPUT_FPS = 10


def main() -> int:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        print(
            "找不到 FFmpeg。macOS 可先執行：brew install ffmpeg",
            file=sys.stderr,
        )
        return 1

    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        print("找不到 ffprobe，請重新安裝 FFmpeg。", file=sys.stderr)
        return 1

    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    output_directory = Path.cwd() / "var" / "recordings"
    output_directory.mkdir(parents=True, exist_ok=True)
    output_path = output_directory / f"{CAMERA_ID}_{timestamp}.mov"
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-use_wallclock_as_timestamps",
        "1",
        "-rw_timeout",
        "15000000",
        "-f",
        "mpjpeg",
        "-i",
        CAMERA_URL,
        "-t",
        str(RECORD_SECONDS),
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-fps_mode",
        "cfr",
        "-r",
        str(OUTPUT_FPS),
        "-movflags",
        "+faststart",
        "-f",
        "mov",
        str(output_path),
    ]

    print(f"開始錄製 {CAMERA_ID}，限時 {RECORD_SECONDS} 秒...")
    process = subprocess.Popen(command)
    stopped_by_timer = False
    try:
        return_code = process.wait(timeout=RECORD_SECONDS + 10)
    except subprocess.TimeoutExpired:
        stopped_by_timer = True
        print("錄影時間到，正在停止並封存影片...", flush=True)
        process.send_signal(signal.SIGINT)
        try:
            return_code = process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            print(
                "FFmpeg 未能正常完成封存；請檢查輸出的影片檔。",
                file=sys.stderr,
            )
            return 1

    if return_code != 0 and not stopped_by_timer:
        print(
            f"錄製失敗（FFmpeg 結束碼 {return_code}）。"
            "請確認網路及攝影機串流是否可用。",
            file=sys.stderr,
        )
        return return_code

    if not output_path.is_file() or output_path.stat().st_size == 0:
        print("FFmpeg 未產生有效的影片檔。", file=sys.stderr)
        return 1

    probe = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(output_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0:
        print(f"無法驗證 MOV 檔案：{probe.stderr.strip()}", file=sys.stderr)
        return 1

    try:
        duration = float(probe.stdout.strip())
    except ValueError:
        print("無法讀取 MOV 檔案時長。", file=sys.stderr)
        return 1
    if duration < RECORD_SECONDS - 0.5:
        print(
            f"錄製不完整：影片長度只有 {duration:.1f} 秒，"
            f"未達 {RECORD_SECONDS} 秒。",
            file=sys.stderr,
        )
        return 1

    print(f"錄製完成（{duration:.1f} 秒）：{output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())