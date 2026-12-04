from __future__ import annotations

import subprocess
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 共用的 ffmpeg 函式放在 src/twlinecam/ffmpeg_utils.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "twlinecam"))
import ffmpeg_utils  # noqa: E402
from ffmpeg_utils import RW_TIMEOUT_US, find_tool, has_encoder  # noqa: E402


CAMERA_ID = "HSZ169"
CAMERA_URL = (
    "https://nvr3.hccg.gov.tw/thi-vms/cgi-bin/zms"
    "?monitor=104&user=viewer&pass=--"
)
RECORD_SECONDS = 60
# 以本機時間為準的固定輸出幀率：串流停滯時以最後一張 frame 補滿空檔
OUTPUT_FPS = 10

FONT_CANDIDATES = [
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
]


def load_font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def stamp_frame(frame: np.ndarray, text: str, font: ImageFont.ImageFont) -> np.ndarray:
    """在右下角畫上白字半透明黑底的時間戳記。"""
    height, width, _ = frame.shape
    image = Image.fromarray(frame).convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    text_w, text_h = right - left, bottom - top
    pad, margin = 6, 12
    x1 = width - text_w - pad * 2 - margin
    y1 = height - text_h - pad * 2 - margin
    draw.rectangle((x1, y1, width - margin, height - margin), fill=(0, 0, 0, 128))
    draw.text((x1 + pad - left, y1 + pad - top), text, font=font, fill=(255, 255, 255, 255))
    return np.asarray(Image.alpha_composite(image, overlay).convert("RGB"))


def main() -> int:
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        print("找不到 FFmpeg。macOS 可先執行：brew install ffmpeg", file=sys.stderr)
        return 1
    ffprobe = find_tool("ffprobe")
    if ffprobe is None:
        print("找不到 ffprobe，請重新安裝 FFmpeg。", file=sys.stderr)
        return 1

    print("偵測串流解析度...")
    size = ffmpeg_utils.probe_size(ffprobe, CAMERA_URL, "mjpeg")
    if size is None:
        print("無法取得串流解析度，請確認網路及攝影機串流是否可用。", file=sys.stderr)
        return 1
    width, height = size
    frame_bytes = width * height * 3

    if has_encoder(ffmpeg, "h264_videotoolbox"):
        video_args = ["-c:v", "h264_videotoolbox", "-b:v", "2M"]
    else:
        video_args = ["-c:v", "libx264", "-preset", "veryfast"]

    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    output_directory = Path.cwd() / "var" / "recordings"
    output_directory.mkdir(parents=True, exist_ok=True)
    output_path = output_directory / f"{CAMERA_ID}_{timestamp}.mov"

    decoder_cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "warning",
        "-use_wallclock_as_timestamps", "1",
        "-rw_timeout", RW_TIMEOUT_US,
        "-f", "mpjpeg", "-i", CAMERA_URL,
        "-t", str(RECORD_SECONDS),
        "-an",
        "-fps_mode", "cfr", "-r", str(OUTPUT_FPS),
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ]
    encoder_cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}", "-r", str(OUTPUT_FPS), "-i", "-",
        *video_args,
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-f", "mov", str(output_path),
    ]

    print(f"開始錄製 {CAMERA_ID}，限時 {RECORD_SECONDS} 秒（{width}x{height}）...")
    decoder = subprocess.Popen(decoder_cmd, stdout=subprocess.PIPE)
    encoder = subprocess.Popen(encoder_cmd, stdin=subprocess.PIPE)

    # 保險：解碼端若卡住超過時限，強制結束
    watchdog = threading.Timer(RECORD_SECONDS + 20, decoder.kill)
    watchdog.start()

    font = load_font(max(14, height // 30))
    start = datetime.now()
    frames = 0
    try:
        assert decoder.stdout is not None and encoder.stdin is not None
        while True:
            data = decoder.stdout.read(frame_bytes)
            if len(data) < frame_bytes:
                break
            frame = np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)
            now = start + timedelta(seconds=frames / OUTPUT_FPS)
            stamped = stamp_frame(frame, now.strftime("%Y-%m-%d %H:%M:%S"), font)
            encoder.stdin.write(stamped.tobytes())
            frames += 1
    except BrokenPipeError:
        print("編碼程序提前結束。", file=sys.stderr)
    finally:
        watchdog.cancel()
        if encoder.stdin:
            try:
                encoder.stdin.close()
            except BrokenPipeError:
                pass
        if decoder.poll() is None:
            decoder.kill()
        decoder.wait()
        encoder.wait()

    if frames == 0 or encoder.returncode != 0:
        print(
            f"錄製失敗（共 {frames} 幀，編碼結束碼 {encoder.returncode}）。"
            "請確認網路及攝影機串流是否可用。",
            file=sys.stderr,
        )
        return 1

    duration = frames / OUTPUT_FPS
    if duration < RECORD_SECONDS - 0.5:
        print(
            f"錄製不完整：影片長度只有 {duration:.1f} 秒，未達 {RECORD_SECONDS} 秒。",
            file=sys.stderr,
        )
        return 1

    print(f"錄製完成（{duration:.1f} 秒）：{output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
