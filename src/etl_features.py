from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
RELNS = {"rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


FEATURE_FIELDS = [
    "symbol",
    "name",
    "trade_date",
    "rows",
    "first_time",
    "last_time",
    "previous_close",
    "open_price",
    "final_price",
    "min_price",
    "max_price",
    "limit_up_price",
    "limit_down_price",
    "final_volume",
    "final_amount",
    "final_transactions",
    "preopen_amount_pct",
    "open_30m_amount_pct",
    "mid_morning_amount_pct",
    "afternoon_amount_pct",
    "close_30m_amount_pct",
    "post_amount_pct",
    "max_burst_time",
    "max_burst_amount",
    "max_burst_volume",
    "max_burst_transactions",
    "first_limit_up_time",
    "limit_up_rows",
    "ask_empty_rows",
    "avg_bid_imbalance",
    "min_bid_imbalance",
    "max_bid_imbalance",
    "avg_total_bid_volume",
    "avg_total_ask_volume",
]


def extract_daily_features(path: Path) -> dict[str, Any]:
    rows = _read_xlsx_first_sheet(path)
    header = rows[0]
    records = [_record(header, row) for row in rows[1:]]
    records.sort(key=lambda row: int(float(row["date"])))
    _add_incremental_fields(records)

    prices = [row["price"] for row in records if row["price"] is not None]
    total_amount = sum(row["d_amount"] for row in records)
    amount_pct = {
        name: _phase_amount_pct(records, total_amount, start, end)
        for name, start, end in [
            ("preopen", None, "09:30:00"),
            ("open_30m", "09:30:00", "10:00:00"),
            ("mid_morning", "10:00:00", "11:30:00"),
            ("afternoon", "13:00:00", "14:30:00"),
            ("close_30m", "14:30:00", "15:00:01"),
            ("post", "15:00:00", None),
        ]
    }

    max_burst = max(records, key=lambda row: row["d_amount"])
    limit_up_price = records[0]["upprice"]
    limit_rows = [
        row
        for row in records
        if row["price"] is not None
        and limit_up_price is not None
        and abs(row["price"] - limit_up_price) < 1e-9
    ]
    book_stats = [_book_stats(row) for row in records]
    imbalances = [item["imbalance"] for item in book_stats if item["imbalance"] is not None]

    return {
        "symbol": records[0]["symbol"],
        "name": records[0]["name"],
        "trade_date": str(records[0]["dt"]),
        "rows": len(records),
        "first_time": _clock(records[0]),
        "last_time": _clock(records[-1]),
        "previous_close": records[0]["previousclose"],
        "open_price": next((row["openprice"] for row in records if row["openprice"] is not None), None),
        "final_price": records[-1]["price"],
        "min_price": min(prices),
        "max_price": max(prices),
        "limit_up_price": limit_up_price,
        "limit_down_price": records[0]["downprice"],
        "final_volume": records[-1]["volume"],
        "final_amount": records[-1]["amount"],
        "final_transactions": records[-1]["transactions"],
        "preopen_amount_pct": amount_pct["preopen"],
        "open_30m_amount_pct": amount_pct["open_30m"],
        "mid_morning_amount_pct": amount_pct["mid_morning"],
        "afternoon_amount_pct": amount_pct["afternoon"],
        "close_30m_amount_pct": amount_pct["close_30m"],
        "post_amount_pct": amount_pct["post"],
        "max_burst_time": _clock(max_burst),
        "max_burst_amount": max_burst["d_amount"],
        "max_burst_volume": max_burst["d_volume"],
        "max_burst_transactions": max_burst["d_transactions"],
        "first_limit_up_time": _clock(limit_rows[0]) if limit_rows else "",
        "limit_up_rows": len(limit_rows),
        "ask_empty_rows": sum(1 for item in book_stats if item["ask_empty"]),
        "avg_bid_imbalance": round(statistics.mean(imbalances), 3) if imbalances else "",
        "min_bid_imbalance": round(min(imbalances), 3) if imbalances else "",
        "max_bid_imbalance": round(max(imbalances), 3) if imbalances else "",
        "avg_total_bid_volume": round(_mean_present(records, "totalbidvolume"), 3),
        "avg_total_ask_volume": round(_mean_present(records, "totalaskvolume"), 3),
    }


def write_daily_features(features: Iterable[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FEATURE_FIELDS)
        writer.writeheader()
        for row in features:
            writer.writerow({field: row.get(field, "") for field in FEATURE_FIELDS})


def _read_xlsx_first_sheet(path: Path) -> list[list[Any]]:
    with zipfile.ZipFile(path) as zf:
        shared_strings = _shared_strings(zf)
        workbook = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_targets = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in rels.findall("rel:Relationship", RELNS)
        }
        sheet = workbook.find("a:sheets/a:sheet", NS)
        if sheet is None:
            raise ValueError(f"{path} has no worksheet")
        target = rel_targets[sheet.attrib[RID]]
        if not target.startswith("xl/"):
            target = f"xl/{target}"
        root = ET.fromstring(zf.read(target))
        return [_sheet_row(row, shared_strings) for row in root.findall("a:sheetData/a:row", NS)]


def _shared_strings(zf: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return [
        "".join(text.text or "" for text in item.findall(".//a:t", NS))
        for item in root.findall("a:si", NS)
    ]


def _sheet_row(row: ET.Element, shared_strings: list[str]) -> list[Any]:
    values: list[Any] = []
    last_col = 0
    for cell in row.findall("a:c", NS):
        col = _column_number(cell.attrib.get("r", ""))
        while last_col + 1 < col:
            values.append(None)
            last_col += 1
        values.append(_cell_value(cell, shared_strings))
        last_col = col
    return values


def _column_number(cell_ref: str) -> int:
    match = re.match(r"([A-Z]+)", cell_ref)
    if not match:
        return 0
    number = 0
    for char in match.group(1):
        number = number * 26 + ord(char) - 64
    return number


def _cell_value(cell: ET.Element, shared_strings: list[str]) -> Any:
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        return "".join(text.text or "" for text in cell.findall(".//a:t", NS))
    value = cell.find("a:v", NS)
    if value is None:
        return None
    if cell_type == "s":
        return shared_strings[int(value.text or "0")]
    return value.text


def _record(header: list[str], row: list[Any]) -> dict[str, Any]:
    record = {header[index]: row[index] if index < len(row) else None for index in range(len(header))}
    record["_datetime"] = _local_time(record["date"])
    for key in [
        "price",
        "openprice",
        "highprice",
        "lowprice",
        "previousclose",
        "volume",
        "amount",
        "transactions",
        "totalbidvolume",
        "totalaskvolume",
        "upprice",
        "downprice",
    ]:
        record[key] = _float(record.get(key))
    return record


def _add_incremental_fields(records: list[dict[str, Any]]) -> None:
    previous: dict[str, Any] | None = None
    for row in records:
        if previous is None:
            row["d_volume"] = 0.0
            row["d_amount"] = 0.0
            row["d_transactions"] = 0.0
        else:
            row["d_volume"] = max(0.0, (row["volume"] or 0.0) - (previous["volume"] or 0.0))
            row["d_amount"] = max(0.0, (row["amount"] or 0.0) - (previous["amount"] or 0.0))
            row["d_transactions"] = max(
                0.0,
                (row["transactions"] or 0.0) - (previous["transactions"] or 0.0),
            )
        previous = row


def _phase_amount_pct(
    records: list[dict[str, Any]],
    total_amount: float,
    start: str | None,
    end: str | None,
) -> float:
    amount = 0.0
    for row in records:
        clock = _clock(row)
        if start is not None and clock < start:
            continue
        if end is not None and clock >= end:
            continue
        amount += row["d_amount"]
    return round(amount / total_amount, 3) if total_amount else 0.0


def _book_stats(row: dict[str, Any]) -> dict[str, Any]:
    bids = _parse_book(row.get("bids"))
    asks = _parse_book(row.get("asks"))
    bid_volume = sum(float(level.get("volume") or 0.0) for level in bids[:10])
    ask_volume = sum(float(level.get("volume") or 0.0) for level in asks[:10])
    if bid_volume + ask_volume:
        imbalance = (bid_volume - ask_volume) / (bid_volume + ask_volume)
    else:
        imbalance = None
    return {"imbalance": imbalance, "ask_empty": len(asks) == 0}


def _parse_book(value: Any) -> list[dict[str, Any]]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def _mean_present(records: list[dict[str, Any]], key: str) -> float:
    values = [row[key] for row in records if row.get(key) is not None]
    return statistics.mean(values) if values else 0.0


def _float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    return float(value)


def _local_time(milliseconds: Any) -> datetime:
    timestamp = int(float(milliseconds)) / 1000
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).astimezone(timezone(timedelta(hours=8)))


def _clock(row: dict[str, Any]) -> str:
    return row["_datetime"].strftime("%H:%M:%S")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/AFAC2026赛题一训练数据.xlsx")
    parser.add_argument("--output", default="outputs/features_daily.csv")
    args = parser.parse_args()

    features = extract_daily_features(Path(args.input))
    write_daily_features([features], Path(args.output))
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
