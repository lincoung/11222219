"""由串流 URL 判斷格式（不連線）。

回傳值：mjpeg / hls / rtsp / youtube / iframe / unknown。
只有 mjpeg 與 hls 會被檢測；其他類型在 probe 階段標為 unsupported。
"""

from __future__ import annotations

from urllib.parse import urlparse

SUPPORTED = ("mjpeg", "hls")

_MJPEG_HINTS = ("/zms", "/mjpg", "mjpeg", "nph-", "/video.cgi", "/videostream")


def classify_url(url: str) -> str:
    """只看 URL 特徵。無法確定時回傳 unknown，交給 probe 用 Content-Type 再判斷。"""
    if not url:
        return "unknown"
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()

    if scheme in ("rtsp", "rtsps"):
        return "rtsp"
    if host.endswith(("youtube.com", "youtu.be", "youtube-nocookie.com")):
        return "youtube"
    if path.endswith(".m3u8"):
        return "hls"
    lowered = f"{path}?{parsed.query.lower()}"
    if any(hint in lowered for hint in _MJPEG_HINTS):
        return "mjpeg"
    if path.endswith((".html", ".htm")) or "/embed" in path:
        return "iframe"
    return "unknown"


def classify_content_type(content_type: str) -> str:
    """由 HTTP Content-Type 判斷格式；不認得時回傳 unknown。"""
    value = (content_type or "").split(";")[0].strip().lower()
    if value == "multipart/x-mixed-replace":
        return "mjpeg"
    if value in ("application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl"):
        return "hls"
    if value == "text/html":
        return "iframe"
    return "unknown"
