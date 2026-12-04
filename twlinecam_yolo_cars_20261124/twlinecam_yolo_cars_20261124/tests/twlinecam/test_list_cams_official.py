import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "twlinecam"))

import list_cams_official as list_cams  # noqa: E402


def test_parse_taipei_csv():
    text = (
        "流水號,縣市,攝影機編號,WGSX,WGSY\n"
        "1,臺北市,001-市民快承德,121.5169,25.04855\n"
    )
    cameras = list_cams.parse_taipei_csv(text, "T")
    assert cameras == [{
        "id": "001",
        "name": "001-市民快承德",
        "city": "台北市",
        "district": "",
        "location": "001-市民快承德",
        "lat": 25.04855,
        "lon": 121.5169,
        "source_page": list_cams.TAIPEI_PAGE,
        "stream_url": "",
        "stream_type": "unknown",
        "status": "untested",
        "fetched_at": "T",
    }]


def test_parse_taipei_csv_accepts_older_location_header():
    text = "攝影機編號位置,WGSX,WGSY\n001-市民快承德,121.5169,25.04855\n"
    cameras = list_cams.parse_taipei_csv(text, "T")
    assert cameras[0]["id"] == "001"
    assert cameras[0]["location"] == "001-市民快承德"


def test_parse_kaohsiung_json_uses_location_only():
    data = {
        "data": [{
            "No": "1",
            "警編": "KC98E0455",
            "位置": "林森一路123巷1號旁(向西)",
        }]
    }
    cameras = list_cams.parse_kaohsiung_json(json.dumps(data, ensure_ascii=False), "T")
    camera = cameras[0]
    assert camera["id"] == "KC98E0455"
    assert camera["location"] == "林森一路123巷1號旁(向西)"
    assert camera["lat"] is None and camera["lon"] is None
    assert camera["stream_url"] == "" and camera["status"] == "untested"


def test_parse_kaohsiung_json_accepts_older_name_field():
    data = {"data": [{"NO": "1", "警編": "KC101A0001", "名稱": "太子停車場(全景)"}]}
    camera = list_cams.parse_kaohsiung_json(json.dumps(data, ensure_ascii=False), "T")[0]
    assert camera["name"] == "太子停車場(全景)"


def test_parse_taipei_csv_rejects_missing_columns():
    try:
        list_cams.parse_taipei_csv("id,name\n1,camera\n", "T")
    except ValueError as exc:
        assert "缺少欄位" in str(exc)
    else:
        raise AssertionError("Invalid source schema should be reported")
