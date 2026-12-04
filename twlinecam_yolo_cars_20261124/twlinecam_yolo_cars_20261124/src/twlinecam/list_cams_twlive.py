"""從 tw.live 抓新竹市、台北市或高雄市的攝影機清單。

流程：城市頁取得攝影機或行政區清單 → 逐台單台頁取行政區、座標、串流網址。
單台資料會沿用對應城市上次輸出的結果，只抓新增的攝影機。

新竹輸出：var/twlinecam/hsinchu_cams.json 與 hsinchu_cams.csv
台北／高雄輸出：var/twlinecam/<city>/<city>_cams.json 與 CSV
請在專案根目錄執行（用 Path.cwd() 找 var/）。
改用 tw.live 的原因：livecam.tw 在部分網路被 Web Filter 擋下（403）。
"""

from __future__ import annotations

import argparse
import csv
import html as htmllib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

sys.path.insert(0, str(Path(__file__).resolve().parent))
from streamtype import classify_url  # noqa: E402

BASE_URL = "https://tw.live"
CITY_PATH = "/county/hsinchucity/"
CITY = "新竹市"
CITY_CONFIGS = {
    "hsinchu": (CITY, CITY_PATH, False),
    "taipei": ("台北市", "/city/taipeicity/", True),
    "kaohsiung": ("高雄市", "/city/kaohsiungcity/", True),
}
FIELDS = [
    "id", "name", "city", "district", "lat", "lon", "source_page", "stream_url",
    "stream_type", "fetched_at",
]
USER_AGENT = "Mozilla/5.0 (compatible; CTNotebook-twlinecam)"
# 城市頁：<a ... href="/cam/?id=HSZ099"\n aria-label="查看 名稱 即時影像">
_CARD_RE = re.compile(
    r'href="/cam/\?id=([A-Za-z0-9_-]+)"\s+aria-label="查看\s*(.*?)\s*即時影像"', re.S
)
_DISTRICT_PAGE_RE = re.compile(
    r'<a\b[^>]*href="(/city/(?:taipeicity|kaohsiungcity)/[^"]+/)"[^>]*>'
    r'.*?<p class="phw-hub-card__title">(.*?)</p>',
    re.S,
)
_DISTRICT_RE = re.compile(r"<title>[^<]*?(?:新竹市|台北市|高雄市)([^\s<-]*?[區])")
_COORD_RE = re.compile(r"nearby/\?lat=(-?\d+(?:\.\d+)?)&(?:amp;)?lng=(-?\d+(?:\.\d+)?)")
_STREAM_RE = re.compile(r'data-original-src="([^"]+)"')
_CONTENT_URL_RE = re.compile(r'"contentUrl"\s*:\s*"([^"]+)"')
# 台灣（含離島）大致範圍，超出視為無效座標
_LAT_RANGE = (21.5, 26.5)
_LON_RANGE = (118.0, 123.0)
REQUEST_DELAY_SEC = 1.0
RETRY_STATUS = (429, 503)
MAX_TRIES = 5


def fetch_html(url: str, timeout: int = 30) -> str:
    """GET；遇到 429／503（被限流）時依 Retry-After 或遞增秒數等待後重試。"""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(1, MAX_TRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code == 403 and (exc.headers or {}).get("Cf-Mitigated") == "challenge":
                raise RuntimeError(
                    "tw.live 回傳 Cloudflare challenge（403），拒絕此自動 HTTP 抓取；"
                    "請稍後再試或改用其他授權資料來源。"
                ) from exc
            if exc.code not in RETRY_STATUS or attempt == MAX_TRIES:
                raise
            retry_after = exc.headers.get("Retry-After", "")
            wait = int(retry_after) if retry_after.isdigit() else 10 * attempt
            time.sleep(min(wait, 60))
    raise RuntimeError("unreachable")


def parse_city_page(html: str) -> list[tuple[str, str]]:
    """回傳去重後的 [(攝影機 ID, 名稱)]，保留頁面順序。"""
    seen: dict[str, str] = {}
    for cam_id, name in _CARD_RE.findall(html):
        seen.setdefault(cam_id, htmllib.unescape(" ".join(name.split())))
    return list(seen.items())


def parse_district_pages(html: str) -> list[tuple[str, str]]:
    """回傳城市首頁的 [(行政區, 頁面路徑)]，保留頁面順序。"""
    seen: set[str] = set()
    districts = []
    for path, name in _DISTRICT_PAGE_RE.findall(html):
        if path not in seen:
            districts.append((htmllib.unescape(" ".join(name.split())), path))
            seen.add(path)
    return districts


def parse_cam_page(html: str) -> dict:
    """從單台頁面取行政區、座標、串流網址；取不到的欄位為空字串／None。"""
    m = _DISTRICT_RE.search(html)
    district = m.group(1) if m else ""
    lat = lon = None
    m = _COORD_RE.search(html)
    if m:
        la, lo = float(m.group(1)), float(m.group(2))
        if _LAT_RANGE[0] <= la <= _LAT_RANGE[1] and _LON_RANGE[0] <= lo <= _LON_RANGE[1]:
            lat, lon = la, lo
    m = _STREAM_RE.search(html) or _CONTENT_URL_RE.search(html)
    stream = htmllib.unescape(m.group(1)) if m else ""
    return {"district": district, "lat": lat, "lon": lon, "stream_url": stream}


def load_cache(json_path: Path) -> dict[str, dict]:
    """讀上一次的清單；已有串流網址的攝影機不必重抓單台頁。"""
    try:
        old = json.loads(json_path.read_text(encoding="utf-8"))["cameras"]
    except (OSError, ValueError, KeyError):
        return {}
    return {c["id"]: c for c in old if c.get("stream_url") and c.get("district")}


def build_cam(cam_id: str, name: str, detail: dict, fetched_at: str,
              city: str = CITY) -> dict:
    return {
        "id": cam_id,
        "name": name,
        "city": city,
        "district": detail.get("district", ""),
        "lat": detail.get("lat"),
        "lon": detail.get("lon"),
        "source_page": urljoin(BASE_URL, f"/cam/?id={cam_id}"),
        "stream_url": detail.get("stream_url", ""),
        "stream_type": classify_url(detail.get("stream_url", "")),
        "fetched_at": fetched_at,
    }


def write_outputs(cams: list[dict], out_dir: Path,
                  city_key: str = "hsinchu") -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{city_key}_cams.json"
    csv_path = out_dir / f"{city_key}_cams.csv"
    json_path.write_text(
        json.dumps({"count": len(cams), "cameras": cams}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(cams)
    return json_path, csv_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="抓取 tw.live 市區攝影機清單")
    ap.add_argument("--city", choices=CITY_CONFIGS, default="hsinchu",
                    help="城市（預設：hsinchu）")
    ap.add_argument("--no-detail", "--no-coords", dest="no_detail", action="store_true",
                    help="不逐台抓行政區／座標／串流網址（沿用快取；新攝影機細節留空）")
    ap.add_argument("--refresh", "--refresh-coords", dest="refresh", action="store_true",
                    help="忽略上次快取，每台都重抓")
    ap.add_argument("--html", type=Path,
                    help="改用本機城市頁或單一行政區頁 HTML 解析（除錯用，不連線）")
    args = ap.parse_args(argv)

    city, city_path, has_district_pages = CITY_CONFIGS[args.city]
    source = urljoin(BASE_URL, city_path)
    if args.html:
        html = args.html.read_text(encoding="utf-8")
    else:
        print(f"開啟 {source} ...")
        try:
            html = fetch_html(source)
        except Exception as exc:
            print(f"抓取失敗：{exc}", file=sys.stderr)
            return 1

    entries = parse_city_page(html)
    if has_district_pages and not args.html:
        districts = parse_district_pages(html)
        if not districts:
            print("沒有解析到任何行政區，頁面結構可能已改變。", file=sys.stderr)
            return 1
        entries = []
        seen: set[str] = set()
        for district, path in districts:
            district_url = urljoin(BASE_URL, path)
            try:
                district_html = fetch_html(district_url)
            except Exception as exc:
                print(f"警告：{district}頁面抓取失敗：{exc}", file=sys.stderr)
                continue
            for cam_id, name in parse_city_page(district_html):
                if cam_id not in seen:
                    entries.append((cam_id, name))
                    seen.add(cam_id)
            time.sleep(REQUEST_DELAY_SEC)
    if not entries:
        print("沒有解析到任何攝影機，頁面結構可能已改變。", file=sys.stderr)
        return 1

    out_dir = Path.cwd() / "var" / "twlinecam"
    if args.city != "hsinchu":
        out_dir /= args.city
    cache = {} if args.refresh else load_cache(out_dir / f"{args.city}_cams.json")
    fetched_at = datetime.now().astimezone().isoformat(timespec="seconds")
    fetch_detail = not args.html and not args.no_detail
    todo = [e for e in entries if e[0] not in cache]
    if fetch_detail:
        print(f"共 {len(entries)} 支，快取 {len(entries) - len(todo)} 支，需抓單台頁 {len(todo)} 支 ...")

    cams: list[dict] = []
    failed = 0
    for i, (cam_id, name) in enumerate(entries, 1):
        if cam_id in cache:
            detail = cache[cam_id]
        elif fetch_detail:
            try:
                detail = parse_cam_page(fetch_html(urljoin(BASE_URL, f"/cam/?id={cam_id}")))
            except Exception as exc:
                print(f"警告：{cam_id} 抓取失敗：{exc}", file=sys.stderr)
                detail = {}
            time.sleep(REQUEST_DELAY_SEC)
            if not detail.get("stream_url"):
                failed += 1
        else:
            detail = {}
        cams.append(build_cam(cam_id, name, detail, fetched_at, city))
        if fetch_detail and cam_id not in cache and (i % 20 == 0 or i == len(entries)):
            print(f"  進度 {i}/{len(entries)}")

    if failed:
        print(f"警告：{failed} 台沒有取得串流網址", file=sys.stderr)
    nocoord = sum(1 for c in cams if c["lat"] is None)
    if fetch_detail and nocoord:
        print(f"警告：{nocoord} 台沒有座標", file=sys.stderr)

    json_path, csv_path = write_outputs(cams, out_dir, args.city)
    types: dict[str, int] = {}
    districts: dict[str, int] = {}
    for cam in cams:
        types[cam["stream_type"]] = types.get(cam["stream_type"], 0) + 1
        districts[cam["district"]] = districts.get(cam["district"], 0) + 1
    print(f"共 {len(cams)} 支；依行政區：{districts}；依格式：{types}")
    print(f"已寫入：{json_path}\n        {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
