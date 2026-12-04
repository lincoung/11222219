import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "twlinecam"))

import list_cams  # noqa: E402
import streamtype  # noqa: E402

HTML = """
<html><head><title>新竹即時影像監視器｜3 支 CCTV 路口</title></head><body>
<h3 class="section-title"><a href="/hsinchu-city/east-district/" class="district-link">東區（2 支）<span>&rarr;</span></a></h3>
<div class="grid">
<div class="card" data-cam-id="A1"><a href="/cam/A1/"><div class="card-img">
<img data-mjpeg="https://nvr1.example/zms?mode=single&#38;monitor=1" data-fallback="https://nvr1.example/zms?monitor=1&#38;user=viewer&#38;pass=--" alt="光復路"></div>
<div class="card-title"> 光復路 </div></a></div>
<div class="card" data-cam-id="A2"><a href="/cam/A2/"><div class="card-img">
<img data-fallback="https://cctv.example:443/T15-73K+600"></div>
<div class="card-title"> 台15線 </div></a></div>
<div class="card" data-cam-id="A2"><div class="card-title">重複</div></div>
</div>
<h3 class="section-title"><a href="/hsinchu-city/north-district/" class="district-link">北區（1 支）</a></h3>
<div class="card" data-cam-id="B1"><img data-fallback="https://x.example/live/index.m3u8" alt="北區一號"></div>
</body></html>
"""


def test_parse_city_page():
    cams, check = list_cams.parse_city_page(HTML, "https://livecam.tw/hsinchu-city/", "T")
    assert [c["id"] for c in cams] == ["A1", "A2", "B1"]
    a1, a2, b1 = cams
    assert a1["name"] == "光復路" and a1["district"] == "東區"
    assert a1["stream_url"] == "https://nvr1.example/zms?monitor=1&user=viewer&pass=--"
    assert a1["stream_type"] == "mjpeg"
    assert a1["source_page"] == "https://livecam.tw/cam/A1/"
    assert a2["name"] == "台15線" and a2["stream_type"] == "unknown"
    assert b1["district"] == "北區" and b1["stream_type"] == "hls"
    assert check["cards"] == 4 and check["unique"] == 3 and check["title_total"] == 3


def test_check_warnings():
    _, check = list_cams.parse_city_page(HTML, "https://livecam.tw/hsinchu-city/", "T")
    warnings = list_cams.check_warnings(check)
    assert any("重複" in w for w in warnings)
    assert not any("東區" in w for w in warnings)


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


def test_parse_coords():
    html = '<div id="aqi-widget" data-lat="24.791017" data-lng="121.004577" data-county="新竹市">'
    assert list_cams.parse_coords(html) == (24.791017, 121.004577)
    assert list_cams.parse_coords("<div></div>") is None
    # 超出台灣範圍視為無效
    assert list_cams.parse_coords('data-lat="0" data-lng="0"') is None


def test_load_cached_coords(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(
        '{"cameras": [{"id": "A", "lat": 24.8, "lon": 120.9}, {"id": "B", "lat": null, "lon": null}]}',
        encoding="utf-8",
    )
    assert list_cams.load_cached_coords(path) == {"A": (24.8, 120.9)}
    assert list_cams.load_cached_coords(tmp_path / "missing.json") == {}
