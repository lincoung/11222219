#!/usr/bin/env python3
"""Build open-data CCTV inventories, check supplied stream URLs, and map them.

All files are written below var/twlinecam/<city>/; existing project data is kept.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import ssl
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "var" / "twlinecam"
USER_AGENT = "twlinecam-city-assignment/2.0 (open data student project)"
CITIES = {
    "taipei": {
        "name": "臺北市", "center": [25.04, 121.56], "zoom": 11,
        "url": "https://data.taipei/api/frontstage/tpeod/dataset/resource.download?rid=d317a3c4-ff08-48af-894e-31dfb5155de3",
        "source": "臺北市資料大平臺：臺北市CCTV設施",
    },
    "kaohsiung": {
        "name": "高雄市", "center": [22.63, 120.30], "zoom": 10,
        "url": "https://data.kcg.gov.tw/File/DirectDownload/7e6a3f01-9a1f-41df-accf-a1f8b881e2f5",
        "source": "政府資料開放平臺：高雄市114年路口監視器",
    },
}
INVENTORY_FIELDS = ["id", "name", "city", "district", "location", "lat", "lon", "source_page", "stream_url", "stream_type", "fetched_at"]
REPORT_FIELDS = ["id", "name", "lat", "lon", "stream_type", "status", "http_status", "checked_at", "error", "stream_url"]
HOST_LOCKS: dict[str, threading.Semaphore] = {}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def tls_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch(url: str, timeout: int = 30, headers: dict | None = None) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urlopen(req, timeout=timeout, context=tls_context()) as response:
        return response.read()


def decode_text(payload: bytes) -> str:
    """Decode portal data without replacing Traditional Chinese characters."""
    for encoding in ("utf-8-sig", "cp950", "big5"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise RuntimeError("資料檔不是可辨識的 UTF-8/Big5 編碼，拒絕以替代字元破壞中文")


def keymap(row: dict) -> dict:
    # Keep Unicode letters (including Chinese); strip separators only.
    return {normalize_key(k): v for k, v in row.items() if k is not None}


def normalize_key(value: str) -> str:
    return re.sub(r"[\W_]", "", str(value).lower(), flags=re.UNICODE)


def val(row: dict, *names: str) -> str:
    row = keymap(row)
    for name in names:
        value = row.get(normalize_key(name))
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def load_records(city: str) -> list[dict]:
    cfg = CITIES[city]
    payload = fetch(cfg["url"], headers={"Accept": "text/csv,application/json,*/*"})
    text = decode_text(payload).strip()
    if text.startswith(("[", "{")):
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("data") or data.get("records") or data.get("result") or data.get("value") or []
        if not isinstance(data, list):
            raise RuntimeError("開放資料回傳的 JSON 不是資料列清單")
        return data
    # Both city portals provide CSV resources. DictReader handles quoted commas in names.
    return list(csv.DictReader(text.splitlines()))


def parse_coordinate(value: str) -> float | None:
    try:
        return float(value.replace(",", "")) if value else None
    except ValueError:
        return None


def parse_camera(city: str, raw: dict, index: int, stamp: str) -> dict:
    cfg = CITIES[city]
    name = val(raw, "名稱", "攝影機編號位置", "位置", "路口名稱", "camera number", "camera name", "name", "location")
    code = val(raw, "警編", "攝影機編號", "camera id", "cctvid", "編號", "no", "seq", "流水號", "serial number")
    if not name:
        name = f"監視器 {code or index}"
    if not code:
        code = f"{city.upper()}-{index:05d}"
    district_match = re.search(r"([\u4e00-\u9fff]{1,3}區)", name)
    district = val(raw, "行政區", "district") or (district_match.group(1) if district_match else "")
    location = val(raw, "位置", "攝影機編號位置", "地點", "路口", "地址", "camera number", "name", "名稱") or name
    lat = parse_coordinate(val(raw, "WGSY", "PositionLat", "Latitude", "lat", "緯度", "緯度座標"))
    lon = parse_coordinate(val(raw, "WGSX", "PositionLon", "Longitude", "lon", "經度", "經度座標"))
    if lat is not None and lon is not None and not (21 <= lat <= 26 and 118 <= lon <= 123):
        lat = lon = None
    stream = val(raw, "VideoStreamURL", "VideoImageURL", "stream_url", "影像網址", "串流網址")
    try:
        import streamtype
        stream_type = streamtype.classify_url(stream)
    except Exception:
        stream_type = "unknown" if stream else "none"
    return {"id": code, "name": name, "city": cfg["name"], "district": district,
            "location": location, "lat": lat, "lon": lon,
            "source_page": cfg["url"], "stream_url": stream,
            "stream_type": stream_type, "fetched_at": stamp}


def geocode(cams: list[dict], city: str, delay: float) -> int:
    """Optional Nominatim geocoding for location-only records; cache successful results."""
    cache_path = OUT / "geocode_cache.json"
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        cache = {}
    missing = [c for c in cams if c["lat"] is None and c["location"]]
    new_points = 0
    for i, cam in enumerate(missing, 1):
        query = f"{CITIES[city]['name']}{cam['location']}"
        if query not in cache:
            if delay:
                time.sleep(delay)
            url = "https://nominatim.openstreetmap.org/search?" + urlencode({"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "tw"})
            try:
                found = json.loads(fetch(url, timeout=20, headers={"Accept": "application/json"}).decode("utf-8"))
                cache[query] = {"lat": float(found[0]["lat"]), "lon": float(found[0]["lon"])} if found else None
            except Exception:
                cache[query] = None
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        point = cache.get(query)
        if point:
            cam["lat"], cam["lon"] = point["lat"], point["lon"]
            new_points += 1
        if i % 50 == 0:
            print(f"地理編碼進度 {i}/{len(missing)}")
    return new_points


def inventory(city: str, do_geocode: bool, delay: float) -> list[dict]:
    records = load_records(city)
    stamp = now()
    cams = [parse_camera(city, row, i + 1, stamp) for i, row in enumerate(records) if isinstance(row, dict)]
    if not cams:
        raise RuntimeError("資料來源沒有回傳可辨識的攝影機資料")
    if do_geocode:
        added = geocode(cams, city, max(1.0, delay))
        print(f"地理編碼新增座標 {added} 台（結果已快取）")
    return cams


def outdir(city: str) -> Path:
    return OUT / city


def save_inventory(city: str, cams: list[dict]) -> None:
    folder = outdir(city)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{city}_cams.json").write_text(json.dumps({"count": len(cams), "source": CITIES[city]["source"], "cameras": cams}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (folder / f"{city}_cams.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=INVENTORY_FIELDS)
        writer.writeheader()
        writer.writerows(cams)
    print(f"已儲存 {len(cams)} 台設備清單：{folder}")


def check_one(cam: dict, timeout: float) -> dict:
    url = cam.get("stream_url", "")
    result = {k: cam.get(k, "") for k in ("id", "name", "lat", "lon", "stream_type", "stream_url")}
    result.update(status="untested", http_status="", checked_at=now(), error="")
    if not url:
        result["error"] = "來源未提供公開串流網址；未檢測"
        return result
    host = urlparse(url).netloc
    lock = HOST_LOCKS.setdefault(host, threading.Semaphore(1))
    with lock:
        try:
            req = Request(url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"}, method="GET")
            with urlopen(req, timeout=timeout, context=tls_context()) as response:
                result["http_status"] = response.status
                result["status"] = "available" if 200 <= response.status < 400 else "unavailable"
                result["error"] = "連線成功" if result["status"] == "available" else f"HTTP {response.status}"
        except HTTPError as exc:
            result["http_status"] = exc.code
            # Some stream servers reject Range requests while still serving ordinary requests.
            result["status"] = "unavailable"
            result["error"] = f"HTTP {exc.code}: {exc.reason}"
        except (URLError, TimeoutError, OSError) as exc:
            result["status"] = "unavailable"
            result["error"] = f"{type(exc).__name__}: {exc}"[:240]
    result["checked_at"] = now()
    return result


def probe(city: str, workers: int, per_host: int, timeout: float) -> Path:
    folder = outdir(city)
    inv = json.loads((folder / f"{city}_cams.json").read_text(encoding="utf-8"))["cameras"]
    global HOST_LOCKS
    HOST_LOCKS = {}
    for cam in inv:
        host = urlparse(cam.get("stream_url", "")).netloc
        HOST_LOCKS.setdefault(host, threading.Semaphore(per_host))
    stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    report_dir = folder / f"probe_{stamp}"
    report_dir.mkdir(parents=True, exist_ok=True)
    results = [None] * len(inv)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(check_one, cam, timeout): i for i, cam in enumerate(inv)}
        for n, future in enumerate(as_completed(futures), 1):
            index = futures[future]
            try:
                results[index] = future.result()
            except Exception as exc:
                cam = inv[index]
                results[index] = {"id": cam["id"], "name": cam["name"], "lat": cam["lat"], "lon": cam["lon"], "stream_type": cam["stream_type"], "status": "unavailable", "http_status": "", "checked_at": now(), "error": f"{type(exc).__name__}: {exc}"[:240], "stream_url": cam["stream_url"]}
            if n % 100 == 0 or n == len(inv):
                print(f"檢測進度 {n}/{len(inv)}")
    counts = Counter(r["status"] for r in results)
    summary = {"total": len(results), "by_status": dict(counts),
               "by_stream_type": dict(Counter(r["stream_type"] or "unknown" for r in results)),
               "checked_at": now(), "workers": workers, "per_host": per_host,
               "note": "未提供串流網址者列為 untested，不計入可用率分母。"}
    (report_dir / "report.json").write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (report_dir / "report.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=REPORT_FIELDS)
        writer.writeheader()
        writer.writerows(results)
    print(f"狀態統計：{dict(counts)}；報告：{report_dir}")
    return report_dir


def make_map(city: str, report_dir: Path | None) -> Path:
    """Render a submission-ready PNG with a map, status totals, and compact list."""
    import math
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon
    from matplotlib.lines import Line2D

    folder = outdir(city)
    cams = json.loads((folder / f"{city}_cams.json").read_text(encoding="utf-8"))["cameras"]
    results = {}
    if report_dir:
        report = json.loads((report_dir / "report.json").read_text(encoding="utf-8"))
        results = {str(row["id"]): row for row in report["results"]}
    for cam in cams:
        cam["status"] = results.get(str(cam["id"]), {}).get("status", "untested")

    status_order = ("available", "unavailable", "untested")
    counts = Counter(c["status"] for c in cams)
    colors = {"available": "#19a437", "unavailable": "#111111", "untested": "#9299a3"}
    located = [c for c in cams if c.get("lat") is not None and c.get("lon") is not None]
    checked_at = max((r.get("checked_at", "") for r in results.values()), default="尚未檢測")
    boundary_path = folder / "town.topojson"
    boundary_features = []
    if boundary_path.exists():
        bd = json.loads(boundary_path.read_text(encoding="utf-8"))
        city_prefix = "63000" if city == "taipei" else "64000"
        boundary_features = [f for f in bd.get("features", [])
                             if str(f.get("properties", {}).get("county_id", "")).startswith(city_prefix)]
    else:
        topo_path = OUT / "towns-10t.json"
        if topo_path.exists():
            topo = json.loads(topo_path.read_text(encoding="utf-8"))
            sx, sy = topo["transform"]["scale"]
            tx, ty = topo["transform"]["translate"]
            decoded_arcs = []
            for arc in topo["arcs"]:
                x = y = 0
                points = []
                for dx, dy in arc:
                    x += dx
                    y += dy
                    points.append([round(x * sx + tx, 6), round(y * sy + ty, 6)])
                decoded_arcs.append(points)

            def ring_points(indexes):
                points = []
                for index in indexes:
                    segment = decoded_arcs[index] if index >= 0 else decoded_arcs[~index][::-1]
                    points.extend(segment if not points else segment[1:])
                return points

            def geometry_polygons(geometry):
                if geometry["type"] == "Polygon":
                    source = [geometry["arcs"]]
                elif geometry["type"] == "MultiPolygon":
                    source = geometry["arcs"]
                else:
                    return []
                return [[ring_points(ring) for ring in polygon] for polygon in source]

            city_name = "臺北市" if city == "taipei" else "高雄市"
            for geometry in topo["objects"]["towns"]["geometries"]:
                properties = geometry.get("properties", {})
                county_name = str(properties.get("COUNTYNAME", "")).replace("台", "臺")
                if county_name == city_name:
                    polygons = geometry_polygons(geometry)
                    boundary_features.extend(
                        {"properties": properties, "geometry": {"type": "Polygon", "coordinates": polygon}}
                        for polygon in polygons
                    )

    # Use a common Traditional Chinese font when available (particularly Windows).
    plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "Noto Sans CJK TC", "Arial Unicode MS", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    fig = plt.figure(figsize=(24, 14), facecolor="white")
    ax = fig.add_axes([0.025, 0.06, 0.56, 0.82])
    ax.set_facecolor("#f7f5ec")
    for feature in boundary_features:
        geom = feature.get("geometry") or {}
        polygons = geom.get("coordinates", [])
        if geom.get("type") == "Polygon":
            polygons = [polygons]
        for poly in polygons:
            for ring_index, ring in enumerate(poly):
                if len(ring) >= 3:
                    ax.add_patch(Polygon(ring, closed=True,
                                         facecolor="#e8eff8" if ring_index == 0 else "#f7f5ec",
                                         edgecolor="#667487" if ring_index == 0 else "#aab3bf",
                                         linewidth=1.1 if ring_index == 0 else .45, zorder=1))

    if located:
        xs = [c["lon"] for c in located]
        ys = [c["lat"] for c in located]
        xpad = max((max(xs) - min(xs)) * .07, .01)
        ypad = max((max(ys) - min(ys)) * .07, .01)
        ax.set_xlim(min(xs) - xpad, max(xs) + xpad)
        ax.set_ylim(min(ys) - ypad, max(ys) + ypad)
    else:
        ax.set_xlim(CITIES[city]["center"][1] - .15, CITIES[city]["center"][1] + .15)
        ax.set_ylim(CITIES[city]["center"][0] - .12, CITIES[city]["center"][0] + .12)
    ax.set_aspect(1 / math.cos(math.radians(CITIES[city]["center"][0])))
    ax.set_xticks([]); ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)
    for cam in located:
        status = cam["status"] if cam["status"] in colors else "untested"
        ax.scatter(cam["lon"], cam["lat"], s=34, marker="o" if status != "unavailable" else "X",
                   c=colors[status], edgecolors="white" if status == "unavailable" else "#126d28",
                   linewidths=.5, zorder=4)

    title = CITIES[city]["name"]
    fig.text(.025, .948, f"{title}交通監視器分布與連線狀態", fontsize=25, fontweight="bold", color="#1f2937")
    usable = counts["available"] + counts["unavailable"]
    rate = counts["available"] / usable * 100 if usable else 0
    fig.text(.025, .909,
             f"共 {len(cams)} 台（地圖上 {len(located)} 台，{len(cams)-len(located)} 台無座標）　檢測時間 {checked_at}　可用率 {rate:.1f}%（僅計已檢測）",
             fontsize=12, color="#4b5563")

    handles = [Line2D([], [], marker="o", ls="", color=colors["available"], label=f"可用 {counts['available']} 台"),
               Line2D([], [], marker="X", ls="", color=colors["unavailable"], label=f"不可用 {counts['unavailable']} 台"),
               Line2D([], [], marker="o", ls="", markerfacecolor="white", markeredgecolor=colors["untested"], label=f"未檢測 {counts['untested']} 台")]
    ax.legend(handles=handles, loc="lower left", framealpha=.95, fontsize=10, title="串流連線狀態")

    # Three columns keep hundreds of devices legible while listing every record.
    list_ax = fig.add_axes([.60, .06, .39, .82])
    list_ax.set_xlim(0, 4); list_ax.set_ylim(0, 1); list_ax.axis("off")
    list_ax.text(0, 1.012, "編號與路口清單", fontsize=15, fontweight="bold", va="bottom", color="#1f2937")
    cams = sorted(cams, key=lambda c: str(c["id"]))
    per_col = max(1, math.ceil(len(cams) / 4))
    row_h = .98 / per_col
    fs = max(5.5, min(8.2, 760 / per_col))
    for i, cam in enumerate(cams):
        col, row = divmod(i, per_col)
        y = .985 - (row + .55) * row_h
        status = cam["status"] if cam["status"] in colors else "untested"
        mark = "●" if status == "available" else ("✖" if status == "unavailable" else "○")
        color = colors[status]
        list_ax.text(col + .015, y, mark, fontsize=fs, color=color, va="center", ha="left")
        has_coord = cam.get("lat") is not None and cam.get("lon") is not None
        list_ax.text(col + .075, y, str(cam["id"]), fontsize=fs, va="center", ha="left",
                     color="#111827" if has_coord else "#9299a3", fontweight="bold")
        name = str(cam.get("name") or cam.get("location") or "")
        if name.startswith("監視器 "):
            name = str(cam.get("location") or cam.get("id") or "")
        if name.startswith("監視器 ") or not name:
            name = str(cam.get("id") or "")
        if name == str(cam.get("id") or ""):
            match = re.match(r"^\d+[-_](.+)$", name)
            if match:
                name = "" if match.group(1) in name else match.group(1)
        name = name[:20] + ("…" if len(name) > 20 else "")
        list_ax.text(col + .31, y, name, fontsize=fs,
                     va="center", ha="left", color="#374151" if has_coord else "#9299a3")

    output = folder / f"{city}_map.png"
    fig.savefig(output, dpi=160, facecolor="white")
    plt.close(fig)
    print(f"PNG 地圖已輸出：{output}（有座標 {len(located)}/{len(cams)} 台）")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="從台北/高雄政府開放資料建立監視器清單、連線狀態報告與互動地圖")
    parser.add_argument("--city", required=True, choices=CITIES)
    parser.add_argument("--action", choices=("all", "list", "probe", "map"), default="all")
    parser.add_argument("--workers", type=int, default=3, help="同時檢測數，預設 3")
    parser.add_argument("--per-host", type=int, default=1, help="每個主機同時連線數，預設 1")
    parser.add_argument("--timeout", type=float, default=8, help="每個串流網址連線逾時秒數")
    parser.add_argument("--delay", type=float, default=1.1, help="地理編碼請求間隔秒數")
    parser.add_argument("--geocode", action="store_true", help="用 Nominatim 對只有位置文字的資料補座標；低速執行並快取結果")
    parser.add_argument("--probe-dir", type=Path, help="map 動作使用的 probe_... 報告資料夾")
    args = parser.parse_args(argv)
    try:
        report_dir = args.probe_dir
        if args.action in ("all", "list"):
            save_inventory(args.city, inventory(args.city, args.geocode, args.delay))
        if args.action in ("all", "probe"):
            report_dir = probe(args.city, max(1, args.workers), max(1, args.per_host), args.timeout)
        if args.action in ("all", "map"):
            make_map(args.city, report_dir)
    except Exception as exc:
        print(f"執行失敗：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
