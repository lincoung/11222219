"""把 taiwan-atlas 的 TopoJSON 轉成新竹縣市（含桃園、苗栗當背景）的小型邊界檔。

輸入：var/twlinecam/towns-10t.json（不存在時自動從 jsdelivr 下載）
輸出：etc/twlinecam/hsinchu_boundary.json（進 Git，畫圖時不需連網）

格式：{"source": ..., "counties": {縣市: [polygon]}, "towns": {"縣市/鄉鎮": [polygon]}}
polygon = [ring, ...]，ring = [[lon, lat], ...]
資料來源：內政部國土測繪中心鄉鎮市區界線（經 taiwan-atlas 2021.9.20 轉換、簡化），同 headline 台北地圖。
請在專案根目錄執行。
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

URL = "https://cdn.jsdelivr.net/npm/taiwan-atlas@2021.9.20/towns-10t.json"
FOCUS = ("新竹縣", "新竹市")
CONTEXT = ("桃園市", "苗栗縣")


def decode_arcs(topo: dict) -> list[list[tuple[float, float]]]:
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((round(x * sx + tx, 4), round(y * sy + ty, 4)))
        arcs.append(pts)
    return arcs


def ring_points(arcs: list, indexes: list[int]) -> list[list[float]]:
    pts: list[tuple[float, float]] = []
    for i in indexes:
        seg = arcs[i] if i >= 0 else arcs[~i][::-1]
        pts.extend(seg if not pts else seg[1:])
    return [list(p) for p in pts]


def geometry_polygons(arcs: list, geom: dict) -> list[list[list[list[float]]]]:
    polys = [geom["arcs"]] if geom["type"] == "Polygon" else geom["arcs"]
    return [[ring_points(arcs, ring) for ring in poly] for poly in polys]


def build(topo: dict) -> dict:
    arcs = decode_arcs(topo)
    keep = FOCUS + CONTEXT
    counties = {}
    for g in topo["objects"]["counties"]["geometries"]:
        name = g["properties"]["COUNTYNAME"].replace("台", "臺")
        if name in keep:
            counties[name] = geometry_polygons(arcs, g)
    towns = {}
    for g in topo["objects"]["towns"]["geometries"]:
        p = g["properties"]
        county = p["COUNTYNAME"].replace("台", "臺")
        if county in FOCUS:
            towns[f'{county}/{p["TOWNNAME"]}'] = geometry_polygons(arcs, g)
    return {
        "source": "內政部國土測繪中心鄉鎮市區界線（經 taiwan-atlas 2021.9.20 轉換、簡化）",
        "counties": counties,
        "towns": towns,
    }


def main() -> int:
    root = Path.cwd()
    src = root / "var" / "twlinecam" / "towns-10t.json"
    if not src.exists():
        src.parent.mkdir(parents=True, exist_ok=True)
        print(f"下載 {URL}", file=sys.stderr)
        urllib.request.urlretrieve(URL, src)
    out = root / "etc" / "twlinecam" / "hsinchu_boundary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    data = build(json.loads(src.read_text(encoding="utf-8")))
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{out}（{out.stat().st_size // 1024} KB，縣市 {len(data['counties'])}、鄉鎮 {len(data['towns'])}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
