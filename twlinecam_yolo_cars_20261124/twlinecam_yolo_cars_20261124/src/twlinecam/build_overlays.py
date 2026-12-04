"""從 OpenStreetMap（Overpass API）抓新竹科學園區輪廓、國道 1／3 號與台 68 線路線、交流道，
存成小型檔 etc/twlinecam/hsinchu_overlays.json（進 Git，畫圖時不需連網）。

- 科學園區：OSM relation 10351419「新竹科學園區」（landuse=industrial 多邊形，新竹基地）。
  不含寶山擴建區、竹南等其他基地。
- 高速公路：highway=motorway 且 ref 為 1 或 3；台 68 線為 highway=trunk（快速公路，另外標示）。
- 交流道：highway=motorway_junction（國道 1、3 號）。
原始回應快取在 var/twlinecam/overlays_*.json；加 --refresh 重新下載。
資料來源 © OpenStreetMap contributors（ODbL）。請在專案根目錄執行。

格式：
  {"source": ..., "science_park": {"name", "osm", "rings": [[[lon, lat], ...]]},
   "highways": [{"ref", "name", "kind": "motorway|expressway", "line": [[lon, lat], ...]}],
   "junctions": [{"name", "ref", "lon", "lat"}]}
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

OVERPASS = "https://overpass-api.de/api/interpreter"
BBOX = "24.55,120.85,24.95,121.45"  # 南,西,北,東：涵蓋新竹縣市
PARK_RELATION = 10351419
REF_NAME = {"1": "國道1號", "3": "國道3號", "68": "台68線"}

QUERIES = {
    "park": "[out:json][timeout:90];\nrelation(id:10351419);\nout geom;\n",
    "highways": (
        '[out:json][timeout:120];\n'
        f'way["highway"~"^(motorway|trunk)$"]["ref"~"^(1|3|68)$"]({BBOX});\n'
        "out tags geom;\n"
    ),
    "junctions": (
        '[out:json][timeout:90];\n'
        f'node["highway"="motorway_junction"]["ref"~"^[0-9]"]({BBOX});\n'
        "out;\n"
    ),
}


def fetch(name: str, cache_dir: Path, refresh: bool) -> dict:
    cache = cache_dir / f"overlays_{name}.json"
    if refresh or not cache.exists():
        print(f"下載 {name} …", file=sys.stderr)
        data = urllib.parse.urlencode({"data": QUERIES[name]}).encode()
        req = urllib.request.Request(OVERPASS, data=data, headers={"User-Agent": "hsinchu-map-script/1.0", "Accept": "application/json"})
        for attempt in range(1, 4):  # Overpass 偶爾回 502/504，等一下再試
            try:
                with urllib.request.urlopen(req, timeout=150) as resp:
                    cache.write_bytes(resp.read())
                break
            except urllib.error.HTTPError as exc:
                if attempt == 3 or exc.code not in (429, 502, 503, 504):
                    raise
                print(f"HTTP {exc.code}，{10 * attempt} 秒後重試", file=sys.stderr)
                time.sleep(10 * attempt)
    return json.loads(cache.read_text(encoding="utf-8"))


def pts(geometry: list[dict]) -> list[list[float]]:
    return [[round(p["lon"], 5), round(p["lat"], 5)] for p in geometry]


def assemble_rings(ways: list[list[list[float]]]) -> list[list[list[float]]]:
    """把 relation 的 outer ways 接成封閉環（已封閉的直接用，沒封閉的用端點接起來）。"""
    rings = [w for w in ways if len(w) > 3 and w[0] == w[-1]]
    open_ways = [list(w) for w in ways if not (len(w) > 3 and w[0] == w[-1])]
    while open_ways:
        ring = open_ways.pop(0)
        progressed = True
        while ring[0] != ring[-1] and progressed:
            progressed = False
            for w in open_ways:
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[::-1][1:]
                elif w[-1] == ring[0]:
                    ring = w[:-1] + ring
                elif w[0] == ring[0]:
                    ring = w[::-1][:-1] + ring
                else:
                    continue
                open_ways.remove(w)
                progressed = True
                break
        if ring[0] == ring[-1]:
            rings.append(ring)
        else:
            print("警告：有一段邊界無法接成封閉環，已略過", file=sys.stderr)
    return rings


def build(park_raw: dict, hw_raw: dict, junction_raw: dict) -> dict:
    rel = next(e for e in park_raw["elements"] if e["id"] == PARK_RELATION)
    outers = [pts(m["geometry"]) for m in rel["members"] if m["type"] == "way" and m.get("role") == "outer"]
    highways = []
    for e in hw_raw["elements"]:
        ref = e["tags"].get("ref")
        if e["type"] != "way" or ref not in REF_NAME or "geometry" not in e:
            continue
        highways.append({
            "ref": REF_NAME[ref],
            "name": e["tags"].get("name", ""),
            "kind": "expressway" if e["tags"].get("highway") == "trunk" else "motorway",
            "line": pts(e["geometry"]),
        })
    groups: dict[str, list[dict]] = {}
    for e in junction_raw["elements"]:
        t = e["tags"]
        name = t.get("name") or t.get("name:zh") or ""
        if "交流道" in name and "平交" not in name:  # 去掉平交匝道、端點
            groups.setdefault(name, []).append(e)
    junctions = [  # 同名（南下、北上、各匝道）合併成一點，取平均位置
        {
            "name": name,
            "ref": es[0]["tags"].get("ref", ""),
            "lon": round(sum(e["lon"] for e in es) / len(es), 5),
            "lat": round(sum(e["lat"] for e in es) / len(es), 5),
        }
        for name, es in groups.items()
    ]
    return {
        "source": "© OpenStreetMap contributors（ODbL），經 Overpass API 取得",
        "science_park": {"name": rel["tags"].get("name", "新竹科學園區"), "osm": f"relation/{rel['id']}", "rings": assemble_rings(outers)},
        "highways": highways,
        "junctions": junctions,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="抓科學園區輪廓與高速公路路線（OSM），存成 etc/twlinecam/hsinchu_overlays.json")
    ap.add_argument("--refresh", action="store_true", help="重新下載（預設沿用 var/twlinecam/ 的快取）")
    args = ap.parse_args(argv)
    root = Path.cwd()
    cache_dir = root / "var" / "twlinecam"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = root / "etc" / "twlinecam" / "hsinchu_overlays.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    data = build(*(fetch(n, cache_dir, args.refresh) for n in ("park", "highways", "junctions")))
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    sp = data["science_park"]
    print(f"{out}（{out.stat().st_size // 1024} KB）：科學園區 {len(sp['rings'])} 個外環、路段 {len(data['highways'])} 段、交流道 {len(data['junctions'])} 個")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
