import urllib.error
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "twlinecam"))

import list_cams_twlive as list_cams  # noqa: E402
import streamtype  # noqa: E402

CITY_HTML = """
<div id="cctv-container"><div class="cctv-stack">
<a target="_blank" href="/cam/?id=HSZ099"
    aria-label="查看 中山路與北門街(往城隍廟) 即時影像"><img alt="x"></a></div>
<div class="cctv-stack"><a href="/cam/?id=HSZ128"
    aria-label="查看 中央路 &amp; 中正路 即時影像"></a></div>
<a href="/cam/?id=HSZ099" aria-label="查看 中山路與北門街(往城隍廟) 即時影像">重複</a>
</div>
"""

CAM_HTML = """
<html><head><title>中山路與北門街(往城隍廟)即時影像-新竹市北區 - 即時影像監視器</title></head><body>
<a class="cam-traffic-more" href="/pbs/nearby/?lat=24.804961&amp;lng=120.966084&amp;city=x">更多</a>
<img src="https://nvr2.example/zms?monitor=36&amp;user=viewer&amp;pass=--" class="cctv-image"
 id="cam-media-image" data-original-src="https://nvr2.example/zms?monitor=36&amp;user=viewer&amp;pass=--">
</body></html>
"""


def test_parse_city_page():
    assert list_cams.parse_city_page(CITY_HTML) == [
        ("HSZ099", "中山路與北門街(往城隍廟)"),
        ("HSZ128", "中央路 & 中正路"),
    ]
    assert list_cams.parse_city_page("<html></html>") == []


def test_parse_district_pages():
    html = """
    <a href="/city/taipeicity/zhongzheng/">
      <p class="phw-hub-card__title">中正區</p></a>
    <a href="/city/taipeicity/daan/">
      <p class="phw-hub-card__title">大安區</p></a>
    <a href="/city/taipeicity/zhongzheng/">
      <p class="phw-hub-card__title">重複區</p></a>
    """
    assert list_cams.parse_district_pages(html) == [
        ("中正區", "/city/taipeicity/zhongzheng/"),
        ("大安區", "/city/taipeicity/daan/"),
    ]


def test_fetch_html_reports_cloudflare_challenge():
    error = urllib.error.HTTPError(
        "https://tw.live/", 403, "Forbidden", {"Cf-Mitigated": "challenge"}, None
    )
    with patch("list_cams_twlive.urllib.request.urlopen", side_effect=error):
        try:
            list_cams.fetch_html("https://tw.live/")
        except RuntimeError as exc:
            assert "Cloudflare challenge" in str(exc)
        else:
            raise AssertionError("Cloudflare challenge should be reported")


def test_parse_cam_page():
    d = list_cams.parse_cam_page(CAM_HTML)
    assert d["district"] == "北區"
    assert (d["lat"], d["lon"]) == (24.804961, 120.966084)
    assert d["stream_url"] == "https://nvr2.example/zms?monitor=36&user=viewer&pass=--"


def test_parse_cam_page_extracts_city_stream_url():
    html = """
    <title>008-水源快師大即時影像-台北市中正區 - 即時影像監視器</title>
    <script type="application/ld+json">
    {"@type": "VideoObject",
     "contentUrl": "https://hls.example/live/index.html?id=008"}
    </script>
    """
    d = list_cams.parse_cam_page(html)
    assert d["district"] == "中正區"
    assert d["stream_url"] == "https://hls.example/live/index.html?id=008"


def test_parse_cam_page_missing_or_out_of_range():
    d = list_cams.parse_cam_page("<title>x</title>")
    assert d == {"district": "", "lat": None, "lon": None, "stream_url": ""}
    # 超出台灣範圍的座標視為無效
    assert list_cams.parse_cam_page("nearby/?lat=0&amp;lng=0")["lat"] is None


def test_build_cam():
    d = list_cams.parse_cam_page(CAM_HTML)
    cam = list_cams.build_cam("HSZ099", "名稱", d, "T")
    assert cam["source_page"] == "https://tw.live/cam/?id=HSZ099"
    assert cam["city"] == "新竹市" and cam["district"] == "北區"
    assert cam["stream_type"] == "mjpeg"


def test_classify_url():
    c = streamtype.classify_url
    assert c("rtsp://h/x") == "rtsp"
    assert c("https://www.youtube.com/embed/abc") == "youtube"
    assert c("https://h/a/b.m3u8?x=1") == "hls"
    assert c("https://h/thi-vms/cgi-bin/zms?monitor=1") == "mjpeg"
    assert c("https://h/T15-73K+600") == "unknown"
    assert c("") == "unknown"


def test_classify_content_type():
    c = streamtype.classify_content_type
    assert c("multipart/x-mixed-replace; boundary=ZoneMinderFrame") == "mjpeg"
    assert c("application/vnd.apple.mpegurl") == "hls"
    assert c("video/mp4") == "unknown"


def test_load_cache(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(
        '{"cameras": [{"id": "A", "district": "北區", "stream_url": "u"},'
        ' {"id": "B", "district": "", "stream_url": ""}]}',
        encoding="utf-8",
    )
    assert list(list_cams.load_cache(path)) == ["A"]
    assert list_cams.load_cache(tmp_path / "missing.json") == {}
