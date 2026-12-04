import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "yolo_cars_mt"))

import compare_models  # noqa: E402

COCO_SUBSET = {0: "person", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
CUSTOM = {0: "car", 1: "motorcycle", 2: "bus", 3: "truck"}


def test_model_tag():
    assert compare_models.model_tag("yolov8m.pt") == "yolov8m"
    assert compare_models.model_tag("var/yolo_cars/runs/v1/weights/best.pt") == "best"


def test_resolve_class_ids_coco_and_custom():
    wanted = ["car", "motorcycle", "bus", "truck"]
    assert compare_models.resolve_class_ids(COCO_SUBSET, wanted) == [2, 3, 5, 7]
    assert compare_models.resolve_class_ids(CUSTOM, wanted) == [0, 1, 2, 3]


def test_resolve_class_ids_missing():
    with pytest.raises(ValueError):
        compare_models.resolve_class_ids({0: "person"}, ["car"])


def test_pick_device_explicit():
    assert compare_models.pick_device("cpu") == "cpu"
