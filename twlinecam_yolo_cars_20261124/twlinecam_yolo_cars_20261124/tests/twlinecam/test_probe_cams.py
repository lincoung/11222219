import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "twlinecam"))

import ffmpeg_utils  # noqa: E402
import probe_cams  # noqa: E402


def _save(path: Path, array: np.ndarray) -> Path:
    Image.fromarray(array.astype(np.uint8)).save(path)
    return path


def test_frame_diff_identical_is_zero(tmp_path):
    img = np.random.default_rng(0).integers(0, 255, (120, 160), dtype=np.uint8)
    a = _save(tmp_path / "a.png", img)
    b = _save(tmp_path / "b.png", img)
    assert probe_cams.frame_diff(a, b) == 0.0


def test_frame_diff_detects_change(tmp_path):
    a = _save(tmp_path / "a.png", np.zeros((120, 160)))
    b = _save(tmp_path / "b.png", np.full((120, 160), 50))
    assert abs(probe_cams.frame_diff(a, b) - 50.0) < 0.5


def test_last_error_line():
    err = "x\n[https @ 0x1] HTTP error 404 Not Found\nError opening input\n"
    assert probe_cams.last_error_line(err) == "HTTP error 404 Not Found"
    assert probe_cams.last_error_line("a\nlast line\n") == "last line"
    assert probe_cams.last_error_line("") == ""


def test_detect_type_keeps_known_type_without_network():
    assert probe_cams.detect_type("https://x/y", "mjpeg") == ("mjpeg", "")


def test_missing_stream_url_is_untested(tmp_path):
    cam = {
        "id": "KHC000027",
        "name": "路口",
        "city": "高雄市",
        "location": "高雄市某路口",
        "lat": None,
        "lon": None,
        "stream_type": "unknown",
        "stream_url": "",
    }
    opts = argparse.Namespace(seconds=2.0, min_frames=2, freeze_threshold=0.3)
    result = probe_cams.probe_one(cam, "", tmp_path, opts, {})
    assert result["status"] == "untested"
    assert result["error"] == "資料來源未提供串流網址"


def test_input_args():
    assert ffmpeg_utils.input_args("mjpeg")[-2:] == ["-f", "mpjpeg"]
    assert "-f" not in ffmpeg_utils.input_args("hls")
