"""把攝影機清單畫成地圖（左）＋編號／路口清單（右），輸出 PNG。

讀：var/twlinecam/hsinchu_cams.json（清單）、var/twlinecam/probe_*/report.json（檢測狀態）、
    etc/twlinecam/hsinchu_boundary.json（縣市輪廓，由 build_boundary.py 產生）
寫：var/twlinecam/cams_map_<時間>.png

狀態標示：
  亮綠燈（綠點加光暈）＝ ok，有即時畫面
  黑色 X ＝ 故障（frozen 畫面凍結、no_frames 離線、timeout、error）
  灰色空心圈 ＝ 尚未檢測或不支援
有多份檢測報告時，每台取「最新一次檢測」的結果。沒有座標的攝影機不畫在地圖上，只列在右側清單。
請在專案根目錄執行。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

FAULT = {"frozen", "no_frames", "timeout", "error"}
GREEN, GREEN_HALO, GRAY = "#16c60c", "#8df08a", "#8a8f98"
FONTS = ["PingFang TC", "Heiti TC", "Noto Sans CJK TC", "Microsoft JhengHei", "Arial Unicode MS", "DejaVu Sans"]


def load_status(twlinecam_dir: Path, probe_dir: Path | None = None) -> dict[str, dict]:
    """回傳 {攝影機 id: 最新一筆檢測結果}。probe_dir 指定時只用該份報告。"""
    if probe_dir is not None:
        reports = [probe_dir / "report.json"]
    else:
        reports = sorted(twlinecam_dir.glob("probe_*/report.json"))  # 目錄名含時間，字典序即時間序
    status: dict[str, dict] = {}
    for report in reports:
        for row in json.loads(report.read_text(encoding="utf-8")).get("results", []):
            status[row["id"]] = row  # 後面的報告覆蓋前面的
    return status


def classify(row: dict | None) -> str:
    """ok / fault / unknown"""
    if row is None:
        return "unknown"
    if row["status"] == "ok":
        return "ok"
    if row["status"] in FAULT:
        return "fault"
    return "unknown"


def common_prefix_len(ids: list[str]) -> int:
    """所有編號共同的英文字母前綴長度（HSZ099 → 3），用來縮短地圖上的標籤。"""
    n = 0
    while ids and all(len(i) > n and i[n].isalpha() for i in ids) and len({i[n] for i in ids}) == 1:
        n += 1
    return n


def polygon_rings(polys: list) -> list[list[list[float]]]:
    return [ring for poly in polys for ring in poly]


def draw_outline(ax, boundary: dict) -> None:
    from matplotlib.patches import Polygon

    def add(rings, **kw):
        for ring in rings:
            ax.add_patch(Polygon(ring, closed=True, **kw))

    for name, polys in boundary["counties"].items():  # 背景：桃園、苗栗
        if name in ("新竹縣", "新竹市"):
            continue
        add(polygon_rings(polys), facecolor="#eceff3", edgecolor="#c3c9d2", linewidth=0.8, zorder=1)
    for key, polys in boundary["towns"].items():  # 新竹縣市各鄉鎮區
        county = key.split("/")[0]
        face = "#e9f1fb" if county == "新竹市" else "#f6f3e8"
        add(polygon_rings(polys), facecolor=face, edgecolor="#9aa5b4", linewidth=0.6, zorder=2)
    for name in ("新竹縣", "新竹市"):  # 縣市外框加粗
        add(polygon_rings(boundary["counties"][name]), facecolor="none", edgecolor="#3b4a5e", linewidth=1.6, zorder=3)


PARK_COLOR = "#d6336c"
HWY_COLOR = {"國道1號": "#e8590c", "國道3號": "#1971c2", "台68線": "#7048e8"}


def draw_overlays(ax, overlays: dict, xlim, ylim) -> None:
    """高速公路（國道 1、3 號，粗實線）、台 68 線（快速公路，虛線）、交流道名稱、科學園區輪廓。"""
    from matplotlib.patches import Polygon

    for hw in overlays.get("highways", []):
        xs, ys = zip(*hw["line"])
        expressway = hw["kind"] == "expressway"
        ax.plot(xs, ys, color=HWY_COLOR[hw["ref"]], linewidth=2.0 if expressway else 3.2, linestyle="--" if expressway else "-",
                solid_capstyle="round", alpha=0.85, zorder=3.5)
    for j in overlays.get("junctions", []):
        if xlim[0] < j["lon"] < xlim[1] and ylim[0] < j["lat"] < ylim[1]:
            ax.plot([j["lon"]], [j["lat"]], marker="s", ms=5, mfc="white", mec="#444", mew=1, zorder=3.7)
            ax.text(j["lon"], j["lat"] + 0.0025, j["name"], fontsize=8, ha="center", va="bottom", color="#444", zorder=3.8,
                    bbox={"boxstyle": "round,pad=0.1", "fc": "white", "ec": "none", "alpha": 0.7})
    park = overlays.get("science_park")
    if park:
        for ring in park["rings"]:
            ax.add_patch(Polygon(ring, closed=True, facecolor=PARK_COLOR, alpha=0.18, edgecolor="none", zorder=3.2))
            ax.add_patch(Polygon(ring, closed=True, facecolor="none", edgecolor=PARK_COLOR, linewidth=2.2, zorder=3.3))
        pts = [p for ring in park["rings"] for p in ring]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts) - 0.004  # 略偏南，避開上方攝影機標籤
        ax.text(cx, cy, park["name"], fontsize=13, fontweight="bold", color=PARK_COLOR,
                ha="center", va="center", zorder=3.9, bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.8})


def town_labels(ax, boundary: dict, xlim, ylim) -> None:
    for key, polys in boundary["towns"].items():
        pts = [p for ring in polygon_rings(polys) for p in ring]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        if xlim[0] < cx < xlim[1] and ylim[0] < cy < ylim[1]:
            ax.text(cx, cy, key.split("/")[1], color="#7b8794", fontsize=15, ha="center", va="center", alpha=0.55, zorder=2.5)


def place_labels(ax, fig, points: list[tuple[str, float, float]], fontsize: float) -> list[tuple[str, float, float]]:
    """簡單的貪婪避讓：每個標籤依序試 8 個方向、2 種距離，挑第一個不和已放標籤、其他圖標重疊的。
    回傳 [(標籤, 資料座標 x, y)]。"""
    ax.apply_aspect()
    fig.canvas.draw()
    to_px = ax.transData.transform
    scale = fig.dpi / 72
    char_w, char_h = fontsize * 0.62 * scale, fontsize * 1.15 * scale
    pix = [(label, *to_px((x, y))) for label, x, y in points]
    marker_r = 7 * scale
    boxes: list[tuple[float, float, float, float]] = []
    placed = []
    for label, px, py in pix:
        w = char_w * len(label)
        best = None
        for r in (1.0, 1.9):
            for ang in (45, 135, 315, 225, 0, 180, 90, 270):
                cos, sin = math.cos(math.radians(ang)), math.sin(math.radians(ang))
                cx = px + cos * (marker_r * r + (w / 2 if abs(cos) > 0.3 else 0))
                cy = py + sin * (marker_r * r + char_h / 2)
                box = (cx - w / 2, cy - char_h / 2, cx + w / 2, cy + char_h / 2)
                hit = any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in boxes)
                hit = hit or any(
                    box[0] - marker_r < qx < box[2] + marker_r and box[1] - marker_r < qy < box[3] + marker_r
                    for _, qx, qy in pix
                    if (qx, qy) != (px, py)
                )
                if not hit:
                    best = (cx, cy, box)
                    break
            if best:
                break
        if best is None:  # 擠不下就放右上，接受重疊
            cx, cy = px + marker_r, py + marker_r
            best = (cx, cy, (cx - w / 2, cy - char_h / 2, cx + w / 2, cy + char_h / 2))
        boxes.append(best[2])
        placed.append((label, best[0], best[1]))
    inv = ax.transData.inverted().transform
    return [(label, *inv((cx, cy))) for label, cx, cy in placed]


def draw_marker(ax, x, y, kind: str, size: float, zorder: float = 5) -> None:
    if kind == "ok":
        ax.scatter([x], [y], s=size * 3.2, c=GREEN_HALO, alpha=0.55, linewidths=0, zorder=zorder)  # 光暈
        ax.scatter([x], [y], s=size, c=GREEN, edgecolors="#0b7a06", linewidths=0.8, zorder=zorder + 0.1)
    elif kind == "fault":
        ax.scatter([x], [y], s=size * 1.1, c="black", marker="X", edgecolors="white", linewidths=0.6, zorder=zorder)
    else:
        ax.scatter([x], [y], s=size * 0.8, facecolors="white", edgecolors=GRAY, linewidths=1.0, zorder=zorder)


def render(cams: list[dict], status: dict[str, dict], boundary: dict, output: Path, full: bool = False, dpi: int = 150,
           overlays: dict | None = None) -> Counter:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = FONTS
    plt.rcParams["axes.unicode_minus"] = False

    cams = sorted(cams, key=lambda c: c["id"])
    kinds = {c["id"]: classify(status.get(c["id"])) for c in cams}
    counts = Counter(kinds.values())
    located = [c for c in cams if c.get("lat") and c.get("lon")]
    prefix = common_prefix_len([c["id"] for c in cams])

    fig = plt.figure(figsize=(24, 14))
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0.015, 0.05, 0.56, 0.84])
    draw_outline(ax, boundary)

    if full:  # 新竹縣市＋背景縣市全部
        pts = [p for polys in boundary["counties"].values() for ring in polygon_rings(polys) for p in ring]
    else:  # 預設：新竹市完整輪廓 ∪ 攝影機 ∪ 科學園區，三者都要完整入鏡
        pts = [p for ring in polygon_rings(boundary["counties"]["新竹市"]) for p in ring]
        pts += [[c["lon"], c["lat"]] for c in located]
        if overlays and overlays.get("science_park"):
            pts += [p for ring in overlays["science_park"]["rings"] for p in ring]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    pad = 0.03 if full else 0.012
    xlim, ylim = (min(xs) - pad, max(xs) + pad), (min(ys) - pad, max(ys) + pad)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect(1 / math.cos(math.radians(sum(ylim) / 2)))
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)
    town_labels(ax, boundary, xlim, ylim)
    if overlays:
        draw_overlays(ax, overlays, xlim, ylim)

    size = 40 if full else 150
    for c in located:
        draw_marker(ax, c["lon"], c["lat"], kinds[c["id"]], size)
    label_font = 4.5 if full else 7.5
    for label, lx, ly in place_labels(ax, fig, [(c["id"][prefix:], c["lon"], c["lat"]) for c in located], label_font):
        ax.text(lx, ly, label, fontsize=label_font, ha="center", va="center", color="#1f2937", zorder=6,
                bbox={"boxstyle": "round,pad=0.12", "fc": "white", "ec": "none", "alpha": 0.75})

    handles = [
        plt.Line2D([], [], marker="o", ls="", ms=11, mfc=GREEN, mec="#0b7a06", label=f"正常（亮綠燈） {counts['ok']}"),
        plt.Line2D([], [], marker="X", ls="", ms=11, mfc="black", mec="white", label=f"故障（黑色 X） {counts['fault']}"),
        plt.Line2D([], [], marker="o", ls="", ms=10, mfc="white", mec=GRAY, label=f"未檢測／不支援 {counts['unknown']}"),
    ]
    if overlays:
        from matplotlib.patches import Patch

        handles += [
            Patch(fc=PARK_COLOR, ec=PARK_COLOR, alpha=0.35, label="新竹科學園區"),
            plt.Line2D([], [], color=HWY_COLOR["國道1號"], lw=3.2, label="國道1號"),
            plt.Line2D([], [], color=HWY_COLOR["國道3號"], lw=3.2, label="國道3號"),
            plt.Line2D([], [], color=HWY_COLOR["台68線"], lw=2, ls="--", label="台68線（快速公路）"),
        ]
    title = f"編號省略前綴「{cams[0]['id'][:prefix]}」" if prefix else None
    ax.legend(handles=handles, loc="lower right", fontsize=12, frameon=True, framealpha=0.9, title=title)

    fig.text(0.015, 0.94, "新竹縣市交通監視器分布與運作狀態", fontsize=26, fontweight="bold", color="#1f2937")
    stamps = [r["checked_at"] for r in status.values() if r.get("checked_at")]
    when = f"　檢測時間 {min(stamps)[:16].replace('T', ' ')} ～ {max(stamps)[:16].replace('T', ' ')}" if stamps else ""
    no_coord = len(cams) - len(located)
    fig.text(0.015, 0.905, f"共 {len(cams)} 台（地圖上 {len(located)} 台，{no_coord} 台無座標只列於清單）{when}", fontsize=13, color="#4b5563")

    # 右側清單：分三欄，依編號排序
    lax = fig.add_axes([0.585, 0.05, 0.405, 0.84])
    lax.set_xlim(0, 3)
    lax.set_ylim(0, 1)
    lax.axis("off")
    lax.text(0, 1.012, "編號與路口清單", fontsize=16, fontweight="bold", color="#1f2937", va="bottom")
    per_col = math.ceil(len(cams) / 3) or 1
    row_h = 1 / (per_col + 0.5)
    for i, c in enumerate(cams):
        col, row = divmod(i, per_col)
        x0, y = col + 0.02, 1 - (row + 0.6) * row_h
        draw_marker(lax, x0 + 0.03, y, kinds[c["id"]], 28)
        has_xy = bool(c.get("lat") and c.get("lon"))
        lax.text(x0 + 0.09, y, c["id"], fontsize=7.8, va="center", ha="left", fontweight="bold", color="#111827" if has_xy else "#9ca3af")
        lax.text(x0 + 0.30, y, c["name"] + ("" if has_xy else "（無座標）"), fontsize=7.8, va="center", ha="left",
                 color="#374151" if has_xy else "#9ca3af")

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=dpi)
    plt.close(fig)
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="把攝影機清單與檢測狀態畫成地圖 PNG（左地圖、右清單）")
    ap.add_argument("--input", default="var/twlinecam/hsinchu_cams.json", help="攝影機清單 JSON")
    ap.add_argument("--probe", help="指定某一份檢測目錄（如 var/twlinecam/probe_20261123_095110）；預設合併全部，每台取最新一次")
    ap.add_argument("--boundary", default="etc/twlinecam/hsinchu_boundary.json", help="縣市輪廓檔")
    ap.add_argument("--overlays", default="etc/twlinecam/hsinchu_overlays.json", help="科學園區與高速公路（由 build_overlays.py 產生）")
    ap.add_argument("--output", help="輸出 PNG，預設 var/twlinecam/cams_map_<時間>.png")
    ap.add_argument("--full", action="store_true", help="顯示整個新竹縣市範圍（預設拉近到攝影機所在位置）")
    ap.add_argument("--dpi", type=int, default=150)
    args = ap.parse_args(argv)

    root = Path.cwd()
    cams_path, boundary_path = root / args.input, root / args.boundary
    if not cams_path.exists():
        print(f"找不到清單 {cams_path}，請先執行 bin/twlinecam_list_twlive.py", file=sys.stderr)
        return 1
    if not boundary_path.exists():
        print(f"找不到輪廓檔 {boundary_path}，請先執行 .venv/bin/python src/twlinecam/build_boundary.py", file=sys.stderr)
        return 1
    cams = json.loads(cams_path.read_text(encoding="utf-8"))["cameras"]
    status = load_status(cams_path.parent, root / args.probe if args.probe else None)
    boundary = json.loads(boundary_path.read_text(encoding="utf-8"))
    output = root / (args.output or f"var/twlinecam/cams_map_{datetime.now():%Y%m%d_%H%M%S}.png")
    overlays_path = root / args.overlays
    overlays = None
    if overlays_path.exists():
        overlays = json.loads(overlays_path.read_text(encoding="utf-8"))
    else:
        print(f"找不到 {overlays_path}，略過科學園區與高速公路（可執行 src/twlinecam/build_overlays.py 產生）", file=sys.stderr)
    counts = render(cams, status, boundary, output, args.full, args.dpi, overlays)
    print(f"{output}　正常 {counts['ok']}、故障 {counts['fault']}、未檢測 {counts['unknown']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
