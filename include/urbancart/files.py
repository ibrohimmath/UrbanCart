"""T1-T2: find the POS files of a business day and decide whether enough stores have arrived."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
import csv


def list_sales_files(landing_dir, business_date: dt.date) -> dict[str, Path]:
    """T1. {store_id: path} of the files that count for this business day (DATASET.md §2)."""
    folder = Path(landing_dir) / "sales" / str(business_date)
    storesWithPath: dict[str, Path] = {}
    storeVersions: dict[str, int] = {}
    for file in folder.glob("*.csv"):
        if file.stat().st_size == 0:
            continue
        file_str = str(file.name).split(".")[0]
        if "_v" in file_str:
            file_str, version = file_str.split("_v")
            version = int(version)
            file_str_upp = file_str.upper()
            if (
                file_str_upp not in storesWithPath
                or version > storeVersions[file_str_upp]
            ):
                # print(file_str_upp, file)
                storesWithPath[file_str_upp] = file
                storeVersions[file_str_upp] = version

            continue

        file_str_upp = file_str.upper()

        # assert (
        #     file_str_upp not in storesWithPath or storeVersions[file_str_upp] > 1
        # ), "duplicate exists"
        if file_str_upp not in storesWithPath:
            storesWithPath[file_str_upp] = file
            storeVersions[file_str_upp] = 1

    return storesWithPath


def expected_stores(landing_dir, business_date: dt.date) -> list[str]:
    """T2. Sorted ids of the stores that are open on this business day (landing/stores.csv)."""
    store_path = Path(landing_dir) / "stores.csv"
    expected_store_ids = set()

    with open(store_path, mode="r", newline="", encoding="utf-8") as f:
        files = csv.DictReader(f)

        for line in files:
            opened = dt.date.fromisoformat(line["opened_on"])
            closed = (
                dt.date.fromisoformat(line["closed_on"]) if line["closed_on"] else None
            )

            if opened <= business_date and (closed is None or closed > business_date):
                expected_store_ids.add(line["store_id"].strip().upper())

    # print(expected_store_ids)
    return sorted(expected_store_ids)


def sales_ready(landing_dir, business_date: dt.date, min_share: float) -> bool:
    """T2. True when files from at least `min_share` of the expected stores have arrived."""
    expected_store_ids = expected_stores(landing_dir, business_date)

    if len(expected_store_ids) == 0:
        return True

    stores_with_files = list_sales_files(landing_dir, business_date)
    stores_with_files = set(stores_with_files.keys())

    common_cnt = 0
    for store_id in expected_store_ids:
        if store_id in stores_with_files:
            common_cnt += 1

    calc_share = common_cnt / len(expected_store_ids)
    # print(calc_share, min_share)
    return calc_share >= min_share
