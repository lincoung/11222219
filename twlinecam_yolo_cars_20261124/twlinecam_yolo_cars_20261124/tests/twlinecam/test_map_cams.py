import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "twlinecam"))

import build_boundary  # noqa: E402
import map_cams  # noqa: E402


def write_report(d: Path, rows: list[dict]) -> None:
    d.mkdir(parents=True)
    (d / "report.json").write_text(json.dumps({"summary": {}, "results": rows}), encoding="utf-8")


def test_load_status_latest_probe_wins(tmp_path):
    write_report(tmp_path / "probe_20261123_090000", [{"id": "A1", "status": "frozen"}, {"id": "A2", "status": "ok"}])
    write_report(tmp_path / "probe_20261123_110000", [{"id": "A1", "status": "ok"}])
    status = map_cams.load_status(tmp_path)
    assert status["A1"]["status"] == "ok"
    assert status["A2"]["status"] == "ok"


def test_load_status_specific_probe(tmp_path):
    write_report(tmp_path / "probe_1", [{"id": "A1", "status": "frozen"}])
    write_report(tmp_path / "probe_2", [{"id": "A1", "status": "ok"}])
    assert map_cams.load_status(tmp_path, tmp_path / "probe_1")["A1"]["status"] == "frozen"


def test_classify():
    assert map_cams.classify(None) == "unknown"
    assert map_cams.classify({"status": "ok"}) == "ok"
    for s in ("frozen", "no_frames", "timeout", "error"):
        assert map_cams.classify({"status": s}) == "fault"
    assert map_cams.classify({"status": "unsupported"}) == "unknown"


def test_common_prefix_len():
    assert map_cams.common_prefix_len(["HSZ001", "HSZ099"]) == 3
    assert map_cams.common_prefix_len(["HSZ001", "AB002"]) == 0
    assert map_cams.common_prefix_len([]) == 0


def test_decode_topojson_square():
    topo = {
        "transform": {"scale": [1, 1], "translate": [120, 24]},
        "arcs": [[[0, 0], [1, 0], [0, 1], [-1, 0], [0, -1]]],
        "objects": {},
    }
    arcs = build_boundary.decode_arcs(topo)
    assert arcs[0][0] == (120, 24) and arcs[0][2] == (121, 25)
    poly = build_boundary.geometry_polygons(arcs, {"type": "Polygon", "arcs": [[0]]})
    assert poly[0][0][0] == [120, 24]
    reversed_ring = build_boundary.ring_points(arcs, [~0])
    assert reversed_ring[0] == [120, 24] and reversed_ring[1] == [120, 25]


def test_assemble_rings_joins_open_ways():
    import build_overlays

    a = [[0, 0], [1, 0], [1, 1]]
    b = [[1, 1], [0, 1], [0, 0]]
    rings = build_overlays.assemble_rings([a, b])
    assert len(rings) == 1 and rings[0][0] == rings[0][-1]
    closed = [[0, 0], [1, 0], [1, 1], [0, 0]]
    assert build_overlays.assemble_rings([closed]) == [closed]


def test_render_png_with_overlays_covers_whole_city(tmp_path):
    square = [[[120.9, 24.7], [121.1, 24.7], [121.1, 24.9], [120.9, 24.9], [120.9, 24.7]]]
    boundary = {"counties": {"新竹市": [square], "新竹縣": [square]}, "towns": {"新竹市/東區": [square]}}
    overlays = {
        "science_park": {"name": "新竹科學園區", "rings": [[[121.0, 24.75], [121.03, 24.75], [121.03, 24.78], [121.0, 24.75]]]},
        "highways": [{"ref": "國道1號", "name": "", "kind": "motorway", "line": [[120.95, 24.7], [121.0, 24.9]]},
                     {"ref": "台68線", "name": "", "kind": "expressway", "line": [[120.9, 24.8], [121.1, 24.8]]}],
        "junctions": [{"name": "新竹交流道", "ref": "95", "lon": 121.0, "lat": 24.77}],
    }
    cams = [{"id": "HSZ001", "name": "光復路", "lat": 24.8, "lon": 121.0}]
    out = tmp_path / "map2.png"
    map_cams.render(cams, {}, boundary, out, dpi=40, overlays=overlays)
    assert out.stat().st_size > 1000


def test_render_png(tmp_path):
    square = [[[120.9, 24.7], [121.1, 24.7], [121.1, 24.9], [120.9, 24.9], [120.9, 24.7]]]
    boundary = {"counties": {"新竹市": [square], "新竹縣": [square]}, "towns": {"新竹市/東區": [square]}}
    cams = [
        {"id": "HSZ001", "name": "光復路", "lat": 24.8, "lon": 121.0},
        {"id": "HSZ002", "name": "無座標路口", "lat": None, "lon": None},
    ]
    status = {"HSZ001": {"id": "HSZ001", "status": "ok", "checked_at": "2026-11-23T09:51:13+08:00"}}
    out = tmp_path / "map.png"
    counts = map_cams.render(cams, status, boundary, out, dpi=40)
    assert out.stat().st_size > 1000
    assert counts["ok"] == 1 and counts["unknown"] == 1
