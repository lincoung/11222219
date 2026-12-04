#!/usr/bin/env python3
"""台北市交通監視器清單、連線檢測與地圖入口。"""

import sys

from twlinecam_city_map import main


if __name__ == "__main__":
    raise SystemExit(main(["--city", "taipei", *sys.argv[1:]]))
