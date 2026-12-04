"""用多個 YOLO 模型偵測同一段影片，各輸出一支標好車輛框的影片，供人眼比較（便宜實驗）。

不需互動：每個模型產生 <輸出目錄>/<影片名>_<模型名>.mov，並印出／寫出統計表（summary.csv）。
影片上標示：車輛框（依類別上色）、類別與信心度、左上角的模型名稱／解析度／門檻／該幀車輛數。
模型權重放在 var/yolo_cars/models/（沒有時由 Ultralytics 自動下載）。請在專案根目錄執行。

用法：
  .venv/bin/python bin/yolo_cars_compare.py
  .venv/bin/python bin/yolo_cars_compare.py --models yolov8n.pt,yolov8m.pt,yolo11m.pt --imgsz 1280
"""

from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_MODELS = "yolov8n.pt,yolov8m.pt,yolo11m.pt"
VEHICLE_NAMES = ("car", "motorcycle", "bus", "truck")
# BGR 顏色：依類別區分，方便肉眼看出誤判類別
COLORS = {"car": (0, 200, 0), "motorcycle": (0, 140, 255), "bus": (255, 120, 0), "truck": (0, 0, 230)}


def eprint(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def model_tag(model: str) -> str:
    """yolov8m.pt → yolov8m；用在輸出檔名。"""
    return Path(model).stem


def resolve_class_ids(names: dict[int, str], wanted: list[str]) -> list[int]:
    """用模型自己的 names 反查類別編號（內建模型與自訂模型都適用）。"""
    by_name = {v: k for k, v in names.items()}
    missing = [w for w in wanted if w not in by_name]
    if missing:
        raise ValueError(f"模型沒有這些類別：{missing}；模型類別：{sorted(by_name)}")
    return [by_name[w] for w in wanted]


def pick_device(requested: str) -> str:
    if requested != "auto":
        return requested
    import torch

    if torch.cuda.is_available():
        return "0"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def open_writer(path: Path, width: int, height: int, fps: float) -> subprocess.Popen:
    """用 ffmpeg 把 BGR 原始畫面編成 H.264（QuickTime／VLC 都能播）。"""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("找不到 ffmpeg，請先安裝")
    cmd = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", f"{fps}", "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(path),
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def annotate(frame, result, names: dict[int, str], header: str):
    """在畫面上畫車輛框與左上角資訊，回傳該幀各類別的數量。"""
    import cv2

    counts = {n: 0 for n in VEHICLE_NAMES}
    boxes = result.boxes
    for (x1, y1, x2, y2), conf, cls in zip(boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.int().tolist()):
        name = names[cls]
        counts[name] = counts.get(name, 0) + 1
        color = COLORS.get(name, (200, 200, 200))
        p1, p2 = (int(x1), int(y1)), (int(x2), int(y2))
        cv2.rectangle(frame, p1, p2, color, 2)
        label = f"{name} {conf:.2f}"
        (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        top = max(p1[1] - th - base - 2, 0)
        cv2.rectangle(frame, (p1[0], top), (p1[0] + tw + 4, top + th + base + 2), color, -1)
        cv2.putText(frame, label, (p1[0] + 2, top + th + 1), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    total = sum(counts.values())
    text = f"{header} | vehicles {total}"
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
    cv2.rectangle(frame, (0, 0), (tw + 16, th + base + 14), (0, 0, 0), -1)
    cv2.putText(frame, text, (8, th + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    return counts


def run_model(model_path: str, video: Path, out_dir: Path, args, device: str) -> dict:
    import cv2
    from ultralytics import YOLO

    tag = model_tag(model_path)
    weights = Path(model_path)
    if not weights.is_absolute() and weights.parent == Path("."):  # 只給檔名 → 放 var/yolo_cars/models/
        weights = Path.cwd() / "var" / "yolo_cars" / "models" / weights.name
        weights.parent.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(weights))
    class_ids = resolve_class_ids(model.names, args.vehicle_classes.split(","))

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"無法開啟影片 {video}")
    width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 10.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    limit = args.max_frames if args.max_frames > 0 else total_frames

    out_path = out_dir / f"{video.stem}_{tag}.mov"
    writer = open_writer(out_path, width, height, fps)
    header = f"{tag} | imgsz {args.imgsz} | conf {args.confidence}"
    per_frame = []
    sums = {n: 0 for n in VEHICLE_NAMES}
    infer_ms = []
    index = 0
    try:
        while index < limit:
            ok, frame = cap.read()
            if not ok:
                break
            t0 = time.perf_counter()
            result = model.predict(frame, imgsz=args.imgsz, conf=args.confidence, iou=args.iou,
                                   classes=class_ids, device=device, verbose=False)[0]
            infer_ms.append((time.perf_counter() - t0) * 1000)
            counts = annotate(frame, result, model.names, header)
            for k, v in counts.items():
                sums[k] = sums.get(k, 0) + v
            per_frame.append({"frame": index, **counts, "total": sum(counts.values())})
            writer.stdin.write(frame.tobytes())
            index += 1
            if index % 100 == 0:
                eprint(f"  [{tag}] {index}/{limit} 幀")
    finally:
        cap.release()
        writer.stdin.close()
        writer.wait()

    with (out_dir / f"{video.stem}_{tag}_frames.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["frame", *VEHICLE_NAMES, "total"])
        w.writeheader()
        w.writerows(per_frame)
    n = max(index, 1)
    # infer_ms 的第一幀含模型暖機，不納入平均
    warm = infer_ms[1:] or infer_ms
    return {
        "model": tag, "imgsz": args.imgsz, "conf": args.confidence, "frames": index,
        "avg_vehicles_per_frame": round(sum(sums.values()) / n, 2),
        **{f"total_{k}": sums.get(k, 0) for k in VEHICLE_NAMES},
        "avg_infer_ms": round(sum(warm) / max(len(warm), 1), 1),
        "output": str(out_path),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="用多個 YOLO 模型偵測同一段影片，各輸出一支標好車輛框的影片")
    ap.add_argument("--video", default="var/recordings/HSZ169.mov", help="輸入影片")
    ap.add_argument("--models", default=DEFAULT_MODELS, help="以逗號分隔的模型（檔名放 var/yolo_cars/models/，沒有會自動下載）")
    ap.add_argument("--imgsz", type=int, default=1280, help="推論解析度")
    ap.add_argument("--confidence", type=float, default=0.35, help="信心度門檻（與 yolo_cars-u.py 預設相同）")
    ap.add_argument("--iou", type=float, default=0.5, help="NMS IoU 門檻（與 yolo_cars-u.py 預設相同）")
    ap.add_argument("--vehicle-classes", default=",".join(VEHICLE_NAMES), help="要偵測的類別名稱")
    ap.add_argument("--device", default="auto", help="auto／mps／cpu／0")
    ap.add_argument("--max-frames", type=int, default=0, help="最多處理幾幀（0＝全部，測試用）")
    ap.add_argument("--output-dir", default="var/yolo_cars/compare", help="輸出目錄")
    args = ap.parse_args(argv)

    root = Path.cwd()
    video = root / args.video
    if not video.exists():
        eprint(f"找不到影片 {video}")
        return 1
    out_dir = root / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    device = pick_device(args.device)
    eprint(f"影片 {video.name}，裝置 {device}，imgsz {args.imgsz}，conf {args.confidence}")

    rows = []
    for model_path in [m.strip() for m in args.models.split(",") if m.strip()]:
        eprint(f"== {model_path} ==")
        rows.append(run_model(model_path, video, out_dir, args, device))
        print(f"{rows[-1]['output']}　平均每幀 {rows[-1]['avg_vehicles_per_frame']} 輛，{rows[-1]['avg_infer_ms']} ms/幀")

    summary = out_dir / f"{video.stem}_summary.csv"
    with summary.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"統計表 {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
