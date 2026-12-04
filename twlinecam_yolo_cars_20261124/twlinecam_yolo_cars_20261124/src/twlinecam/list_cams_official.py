"""從台北市與高雄市政府開放資料產生攝影機位置清單。"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from streamtype import classify_url  # noqa: E402

TAIPEI_SOURCE = (
    "https://data.taipei/api/frontstage/tpeod/dataset/resource.download"
    "?rid=d317a3c4-ff08-48af-894e-31dfb5155de3"
)
TAIPEI_PAGE = "https://data.taipei/dataset/detail?id=50a5c4ec-9515-4c30-b83f-30b66e37053d"
KAOHSIUNG_SOURCE = (
    "https://openapi.kcg.gov.tw/Api/Service/Get/"
    "7e6a3f01-9a1f-41df-accf-a1f8b881e2f5"
)
KAOHSIUNG_PAGE = "https://data.gov.tw/dataset/170694"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search?"
USER_AGENT = "CTNotebook-twlinecam/1.0 (+https://github.com/lincoung/11222219)"
GEOCODE_DELAY_SEC = 1.1
FIELDS = [
    "id", "name", "city", "district", "location", "lat", "lon", "source_page",
    "stream_url", "stream_type", "status", "fetched_at",
]
CITIES = {
    "taipei": ("台北市", TAIPEI_SOURCE, TAIPEI_PAGE),
    "kaohsiung": ("高雄市", KAOHSIUNG_SOURCE, KAOHSIUNG_PAGE),
}


def fetch_text(url: str, timeout: int = 30) -> str:
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/csv, application/json"},
        timeout=timeout,
    )
    response.raise_for_status()
    encoding = response.encoding or "utf-8-sig"
    if encoding.casefold().replace("_", "-") == "big-5":
        encoding = "big5"
    return response.content.decode(encoding)


def _build_camera(
    camera_id: str,
    location: str,
    city: str,
    source_page: str,
    fetched_at: str,
    lat: float | None = None,
    lon: float | None = None,
) -> dict:
    return {
        "id": camera_id,
        "name": location,
        "city": city,
        "district": "",
        "location": location,
        "lat": lat,
        "lon": lon,
        "source_page": source_page,
        "stream_url": "",
        "stream_type": classify_url(""),
        "status": "untested",
        "fetched_at": fetched_at,
    }


def parse_taipei_csv(text: str, fetched_at: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames is None:
        raise ValueError("台北 CCTV CSV 沒有標題列")
    reader.fieldnames = [name.strip().lstrip("\ufeff") for name in reader.fieldnames]
    location_field = next(
        (name for name in ("攝影機編號", "攝影機編號位置") if name in reader.fieldnames),
        None,
    )
    required = {"WGSX", "WGSY"}
    missing = required - set(reader.fieldnames)
    if location_field is None:
        missing.add("攝影機編號")
    if missing:
        raise ValueError(f"台北 CCTV CSV 缺少欄位：{sorted(missing)}")

    city, _, source_page = CITIES["taipei"]
    cameras = []
    for row_number, row in enumerate(reader, 2):
        location = (row.get(location_field) or "").strip()
        if not location:
            continue
        camera_id = location.partition("-")[0].strip()
        if not camera_id:
            raise ValueError(f"台北 CCTV CSV 第 {row_number} 列缺少攝影機編號")
        try:
            lon = float(row["WGSX"])
            lat = float(row["WGSY"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"台北 CCTV CSV 第 {row_number} 列座標無效") from exc
        cameras.append(_build_camera(camera_id, location, city, source_page, fetched_at, lat, lon))
    if not cameras:
        raise ValueError("台北 CCTV CSV 沒有解析到任何攝影機")
    return cameras


def parse_kaohsiung_json(text: str, fetched_at: str) -> list[dict]:
    payload = json.loads(text)
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("高雄 CCTV API 回應沒有 data 清單")

    city, _, source_page = CITIES["kaohsiung"]
    cameras = []
    for row_number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"高雄 CCTV API 第 {row_number} 筆不是物件")
        camera_id = str(row.get("警編") or row.get("No") or row.get("NO") or "").strip()
        location = str(row.get("位置") or row.get("名稱") or "").strip()
        if not camera_id or not location:
            continue
        cameras.append(_build_camera(camera_id, location, city, source_page, fetched_at))
    if not cameras:
        raise ValueError("高雄 CCTV API 沒有解析到任何攝影機")
    return cameras


def load_geocode_cache(path: Path) -> dict:
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(cache, dict):
        raise ValueError(f"地理編碼快取格式錯誤：{path}")
    return cache


def save_geocode_cache(cache: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def geocode_location(location: str, city: str, timeout: int = 30) -> tuple[float, float] | None:
    query = urlencode({"q": f"{city} {location}", "format": "jsonv2", "limit": 1})
    response = requests.get(
        NOMINATIM_URL + query,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=timeout,
    )
    response.raise_for_status()
    results = response.json()
    if not results:
        return None
    return float(results[0]["lat"]), float(results[0]["lon"])


def geocode_cameras(cameras: list[dict], cache_path: Path) -> int:
    cache = load_geocode_cache(cache_path)
    last_request = 0.0
    unresolved = 0
    for camera in cameras:
        if camera["lat"] is not None and camera["lon"] is not None:
            continue
        location = camera["location"]
        if location not in cache:
            wait = GEOCODE_DELAY_SEC - (time.monotonic() - last_request)
            if last_request and wait > 0:
                time.sleep(wait)
            coordinates = geocode_location(location, camera["city"])
            last_request = time.monotonic()
            cache[location] = (
                {"lat": coordinates[0], "lon": coordinates[1]}
                if coordinates
                else None
            )
            save_geocode_cache(cache, cache_path)
        coordinates = cache[location]
        if isinstance(coordinates, dict):
            camera["lat"] = coordinates.get("lat")
            camera["lon"] = coordinates.get("lon")
        if camera["lat"] is None or camera["lon"] is None:
            unresolved += 1
    return unresolved


def write_outputs(cameras: list[dict], out_dir: Path, city_key: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{city_key}_cams.json"
    csv_path = out_dir / f"{city_key}_cams.csv"
    json_path.write_text(
        json.dumps({"count": len(cameras), "cameras": cameras}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    with csv_path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(cameras)
    return json_path, csv_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="從地方政府開放資料抓取攝影機位置")
    parser.add_argument("--city", choices=CITIES, default="taipei")
    parser.add_argument(
        "--geocode",
        action="store_true",
        help="使用 Nominatim 為沒有座標的高雄位置文字轉座標（每次請求至少間隔 1.1 秒並快取）",
    )
    args = parser.parse_args(argv)
    city, source, _ = CITIES[args.city]
    print(f"下載{city}官方資料：{source}")
    try:
        text = fetch_text(source)
        fetched_at = datetime.now().astimezone().isoformat(timespec="seconds")
        if args.city == "taipei":
            cameras = parse_taipei_csv(text, fetched_at)
        else:
            cameras = parse_kaohsiung_json(text, fetched_at)
    except (requests.RequestException, UnicodeError, LookupError, ValueError) as exc:
        print(f"官方資料讀取／解析失敗：{exc}", file=sys.stderr)
        return 1

    if args.geocode:
        cache_path = Path.cwd() / "var" / "twlinecam" / "geocode_cache.json"
        try:
            unresolved = geocode_cameras(cameras, cache_path)
        except requests.RequestException as exc:
            print(f"地理編碼請求失敗：{exc}", file=sys.stderr)
            return 1
        if unresolved:
            print(f"警告：{unresolved} 台沒有取得座標", file=sys.stderr)

    out_dir = Path.cwd() / "var" / "twlinecam" / args.city
    json_path, csv_path = write_outputs(cameras, out_dir, args.city)
    print(f"共 {len(cameras)} 台；官方資料未提供串流網址，狀態為 untested。")
    print(f"已寫入：{json_path}\n        {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
