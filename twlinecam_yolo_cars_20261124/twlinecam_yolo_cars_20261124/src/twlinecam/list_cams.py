"""從 livecam.tw 抓新竹市（不含新竹縣）所有攝影機清單。

輸出：var/twlinecam/hsinchu_cams.json 與 hsinchu_cams.csv
請在專案根目錄執行（用 Path.cwd() 找 var/）。
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

sys.path.insert(0, str(Path(__file__).resolve().parent))
from streamtype import classify_url  # noqa: E402

BASE_URL = "https://livecam.tw"
CITY_PATH = "/hsinchu-city/"
CITY = "新竹市"
FIELDS = [
    "id", "name", "city", "district", "lat", "lon", "source_page", "stream_url",
    "stream_type", "fetched_at",
]
_DISTRICT_RE = re.compile(r"^\s*(.+?)\s*[（(]\s*(\d+)\s*支")
_TOTAL_RE = re.compile(r"(\d+)\s*支\s*CCTV")
_LAT_RE = re.compile(r'data-lat="(-?\d+(?:\.\d+)?)"')
_LNG_RE = re.compile(r'data-lng="(-?\d+(?:\.\d+)?)"')
# 台灣（含離島）大致範圍，超出視為無效座標
_LAT_RANGE = (21.5, 26.5)
_LON_RANGE = (118.0, 123.0)
COORD_DELAY_SEC = 0.5


class CityPageParser(HTMLParser):
    """解析城市頁：卡片（data-cam-id）與行政區標題（「東區（76 支）」）。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[dict] = []
        self.districts: dict[str, int] = {}  # 行政區 → 頁面標示的支數
        self.title = ""
        self._district = ""
        self._card: dict | None = None
        self._in_district_link = False
        self._in_card_title = False
        self._in_title = False
        self._buf = ""

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "title":
            self._in_title = True
        elif tag == "a" and "district-link" in classes:
            self._in_district_link = True
            self._buf = ""
        elif tag == "div" and "card" in classes and a.get("data-cam-id"):
            self._card = {
                "id": a["data-cam-id"],
                "district": self._district,
                "name": "",
                "stream_url": "",
                "title_text": "",
            }
            self.cards.append(self._card)
        elif self._card is not None:
            if tag == "img":
                if a.get("data-fallback"):
                    self._card["stream_url"] = a["data-fallback"]
                self._card["name"] = self._card["name"] or (a.get("alt") or "").strip()
            elif tag == "div" and "card-title" in classes:
                self._in_card_title = True
                self._buf = ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._in_district_link:
            self._in_district_link = False
            m = _DISTRICT_RE.match(self._buf)
            if m:
                self._district = m.group(1)
                self.districts[self._district] = int(m.group(2))
        elif tag == "div" and self._in_card_title and self._card is not None:
            self._in_card_title = False
            self._card["title_text"] = " ".join(self._buf.split())

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif self._in_district_link or self._in_card_title:
            self._buf += data


def parse_city_page(html: str, source_page: str, fetched_at: str) -> tuple[list[dict], dict]:
    """回傳 (去重後的攝影機清單, 檢核資訊)。"""
    parser = CityPageParser()
    parser.feed(html)

    cams: dict[str, dict] = {}
    for card in parser.cards:
        if card["id"] in cams:
            continue
        url = card["stream_url"]
        cams[card["id"]] = {
            "id": card["id"],
            "name": card["name"] or card["title_text"],
            "city": CITY,
            "district": card["district"],
            "lat": None,
            "lon": None,
            "source_page": urljoin(source_page, f"/cam/{card['id']}/"),
            "stream_url": url,
            "stream_type": classify_url(url),
            "fetched_at": fetched_at,
        }

    m = _TOTAL_RE.search(parser.title)
    check = {
        "cards": len(parser.cards),
        "unique": len(cams),
        "title_total": int(m.group(1)) if m else None,
        "district_expected": parser.districts,
        "district_actual": {},
    }
    for cam in cams.values():
        d = cam["district"]
        check["district_actual"][d] = check["district_actual"].get(d, 0) + 1
    return list(cams.values()), check


def check_warnings(check: dict) -> list[str]:
    warnings = []
    total = check["title_total"]
    if total is not None and total != check["unique"]:
        warnings.append(f"頁面標示 {total} 支，實際抓到 {check['unique']} 支")
    if check["cards"] != check["unique"]:
        warnings.append(f"有重複的攝影機 ID：{check['cards']} 張卡片 → {check['unique']} 支")
    for district, expected in check["district_expected"].items():
        actual = check["district_actual"].get(district, 0)
        if actual != expected:
            warnings.append(f"{district} 標示 {expected} 支，實際 {actual} 支")
    if not check["district_expected"]:
        warnings.append("找不到行政區標題，頁面結構可能已改變")
    return warnings


def fetch_city_html(url: str, timeout_ms: int = 30000) -> str:
    """用 Playwright 取得伺服器送出的原始 HTML。

    刻意停用 JavaScript：頁面的縮圖載入腳本會把卡片上的 data-fallback（串流網址）
    逐一取走，執行 JS 後的 DOM 反而缺網址。
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(java_script_enabled=False)
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_selector("div.card[data-cam-id]", timeout=timeout_ms)
            return page.content()
        finally:
            browser.close()


def parse_coords(html: str) -> tuple[float, float] | None:
    """從單台頁面取座標（頁面的 data-lat / data-lng）；沒有或超出台灣範圍回傳 None。"""
    lat_m, lng_m = _LAT_RE.search(html), _LNG_RE.search(html)
    if not (lat_m and lng_m):
        return None
    lat, lon = float(lat_m.group(1)), float(lng_m.group(1))
    if not (_LAT_RANGE[0] <= lat <= _LAT_RANGE[1] and _LON_RANGE[0] <= lon <= _LON_RANGE[1]):
        return None
    return lat, lon


def load_cached_coords(json_path: Path) -> dict[str, tuple[float, float]]:
    """讀上一次的清單，已有座標的攝影機不必重抓。"""
    try:
        old = json.loads(json_path.read_text(encoding="utf-8"))["cameras"]
    except (OSError, ValueError, KeyError):
        return {}
    return {
        c["id"]: (c["lat"], c["lon"])
        for c in old
        if c.get("lat") is not None and c.get("lon") is not None
    }


def fetch_coords(cams: list[dict], cached: dict[str, tuple[float, float]],
                 timeout_ms: int = 30000) -> int:
    """逐台抓單台頁面補上座標（就地修改 cams）。回傳抓不到座標的台數。"""
    todo = [c for c in cams if c["id"] not in cached]
    for cam in cams:
        if cam["id"] in cached:
            cam["lat"], cam["lon"] = cached[cam["id"]]
    if not todo:
        return 0

    from playwright.sync_api import sync_playwright

    missing = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(java_script_enabled=False)
            for i, cam in enumerate(todo, 1):
                try:
                    resp = context.request.get(cam["source_page"], timeout=timeout_ms)
                    coords = parse_coords(resp.text()) if resp.ok else None
                except Exception as exc:
                    print(f"警告：{cam['id']} 取座標失敗：{exc}", file=sys.stderr)
                    coords = None
                if coords:
                    cam["lat"], cam["lon"] = coords
                else:
                    missing += 1
                if i % 20 == 0 or i == len(todo):
                    print(f"  座標 {i}/{len(todo)}")
                time.sleep(COORD_DELAY_SEC)
        finally:
            browser.close()
    return missing


def write_outputs(cams: list[dict], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "hsinchu_cams.json"
    csv_path = out_dir / "hsinchu_cams.csv"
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
    ap = argparse.ArgumentParser(description="抓取 livecam.tw 新竹市攝影機清單")
    ap.add_argument("--no-coords", action="store_true", help="不抓座標（只抓清單，較快）")
    ap.add_argument("--refresh-coords", action="store_true", help="忽略上次的座標，全部重抓")
    ap.add_argument("--html", type=Path, help="改用本機 HTML 檔解析（除錯／測試用，不開瀏覽器）")
    args = ap.parse_args(argv)

    source = urljoin(BASE_URL, CITY_PATH)
    if args.html:
        html = args.html.read_text(encoding="utf-8")
    else:
        print(f"開啟 {source} ...")
        try:
            html = fetch_city_html(source)
        except Exception as exc:  # Playwright 的錯誤型別很多，統一回報
            print(f"抓取失敗：{exc}", file=sys.stderr)
            return 1
        time.sleep(1)

    fetched_at = datetime.now().astimezone().isoformat(timespec="seconds")
    cams, check = parse_city_page(html, source, fetched_at)
    if not cams:
        print("沒有解析到任何攝影機，頁面結構可能已改變。", file=sys.stderr)
        return 1

    for message in check_warnings(check):
        print(f"警告：{message}", file=sys.stderr)

    out_dir = Path.cwd() / "var" / "twlinecam"
    if not args.html:
        cached = {} if args.refresh_coords else load_cached_coords(out_dir / "hsinchu_cams.json")
        if args.no_coords:
            # 只沿用上次已有的座標，不連線抓新的
            for cam in cams:
                if cam["id"] in cached:
                    cam["lat"], cam["lon"] = cached[cam["id"]]
        else:
            print(f"抓取座標（已有快取 {len(cached)} 台）...")
            missing = fetch_coords(cams, cached)
            if missing:
                print(f"警告：{missing} 台沒有取得座標", file=sys.stderr)

    json_path, csv_path = write_outputs(cams, out_dir)
    types: dict[str, int] = {}
    for cam in cams:
        types[cam["stream_type"]] = types.get(cam["stream_type"], 0) + 1
    print(f"共 {len(cams)} 支；依行政區：{check['district_actual']}；依格式：{types}")
    print(f"已寫入：{json_path}\n        {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
