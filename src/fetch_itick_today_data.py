from __future__ import annotations

import argparse
import csv
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.fetch_market_data import default_trade_date, load_stock_universe


BASE_URL = "https://api0.itick.org"

DEPTH_FIELDS = [
    "trade_date",
    "fetched_at",
    "stock_code",
    "stock_name",
    "itick_symbol",
    "region",
    "side",
    "level",
    "price",
    "volume",
    "order_count",
]

TICK_FIELDS = [
    "trade_date",
    "fetched_at",
    "stock_code",
    "stock_name",
    "itick_symbol",
    "region",
    "last_price",
    "trade_time",
    "volume",
    "direction",
    "trading_session",
]


def itick_region(stock_code: str) -> tuple[str, str]:
    code = stock_code.split(".")[0]
    suffix = stock_code.split(".")[-1].upper() if "." in stock_code else ""
    if suffix == "SH" or code.startswith(("6", "9")):
        return "SH", code
    if suffix == "SZ" or code.startswith(("0", "3")):
        return "SZ", code
    if suffix == "BJ" or code.startswith(("4", "8")):
        return "BJ", code
    return suffix or "SH", code


def build_itick_url(kind: str, region: str, code: str, base_url: str = BASE_URL) -> str:
    params = urllib.parse.urlencode({"region": region, "code": code})
    return f"{base_url.rstrip('/')}/stock/{kind}?{params}"


def fetch_itick_json(
    kind: str,
    stock_code: str,
    token: str,
    timeout: float = 15,
    base_url: str = BASE_URL,
) -> dict[str, Any]:
    region, code = itick_region(stock_code)
    request = urllib.request.Request(
        build_itick_url(kind, region, code, base_url=base_url),
        headers={
            "accept": "application/json",
            "token": token,
            "User-Agent": "quat-itick-fetch/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def flatten_depth_payload(
    payload: dict[str, Any],
    stock: dict[str, str],
    trade_date: str,
    fetched_at: str,
) -> list[dict[str, Any]]:
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    region, code = itick_region(stock["stock_code"])
    rows: list[dict[str, Any]] = []
    for side, key in (("ask", "a"), ("bid", "b")):
        levels = data.get(key)
        if not isinstance(levels, list):
            continue
        for level in levels:
            if not isinstance(level, dict):
                continue
            rows.append(
                {
                    "trade_date": trade_date,
                    "fetched_at": fetched_at,
                    "stock_code": stock["stock_code"],
                    "stock_name": stock["stock_name"],
                    "itick_symbol": data.get("s") or code,
                    "region": region,
                    "side": side,
                    "level": level.get("po"),
                    "price": level.get("p"),
                    "volume": level.get("v"),
                    "order_count": level.get("o"),
                }
            )
    return rows


def flatten_tick_payload(
    payload: dict[str, Any],
    stock: dict[str, str],
    trade_date: str,
    fetched_at: str,
) -> dict[str, Any]:
    data = payload.get("data")
    if not isinstance(data, dict):
        data = {}
    region, code = itick_region(stock["stock_code"])
    return {
        "trade_date": trade_date,
        "fetched_at": fetched_at,
        "stock_code": stock["stock_code"],
        "stock_name": stock["stock_name"],
        "itick_symbol": data.get("s") or code,
        "region": region,
        "last_price": data.get("ld"),
        "trade_time": data.get("t"),
        "volume": data.get("v"),
        "direction": data.get("d"),
        "trading_session": data.get("te"),
    }


def write_csv(rows: list[dict[str, Any]], path: Path, fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def _now_iso() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")


def _write_jsonl(records: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", default="data/股票样本.xlsx")
    parser.add_argument("--date", default=default_trade_date())
    parser.add_argument("--out-dir", default="data/itick")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--sleep", type=float, default=0.25)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--token", default="")
    parser.add_argument("--token-env", default="ITICK_API_TOKEN")
    parser.add_argument("--base-url", default=BASE_URL)
    parser.add_argument("--types", default="depth,tick", help="Comma-separated: depth,tick")
    args = parser.parse_args(argv)

    token = args.token or os.environ.get(args.token_env, "")
    if not token:
        raise SystemExit(f"missing iTick token; set {args.token_env} or pass --token")

    requested_types = {item.strip() for item in args.types.split(",") if item.strip()}
    unknown_types = requested_types - {"depth", "tick"}
    if unknown_types:
        raise SystemExit(f"unsupported --types: {','.join(sorted(unknown_types))}")

    stocks = load_stock_universe(Path(args.universe))
    if args.limit:
        stocks = stocks[: args.limit]

    out_dir = Path(args.out_dir)
    depth_rows: list[dict[str, Any]] = []
    tick_rows: list[dict[str, Any]] = []
    raw_records: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    for index, stock in enumerate(stocks, 1):
        for kind in ("depth", "tick"):
            if kind not in requested_types:
                continue
            fetched_at = _now_iso()
            try:
                payload = fetch_itick_json(
                    kind,
                    stock["stock_code"],
                    token,
                    timeout=args.timeout,
                    base_url=args.base_url,
                )
                raw_records.append(
                    {
                        "kind": kind,
                        "stock_code": stock["stock_code"],
                        "stock_name": stock["stock_name"],
                        "fetched_at": fetched_at,
                        "payload": payload,
                    }
                )
                if payload.get("code") != 0:
                    failures.append(
                        {
                            "kind": kind,
                            "stock_code": stock["stock_code"],
                            "stock_name": stock["stock_name"],
                            "error": payload.get("msg") or payload,
                        }
                    )
                    continue
                if kind == "depth":
                    depth_rows.extend(flatten_depth_payload(payload, stock, args.date, fetched_at))
                else:
                    tick_rows.append(flatten_tick_payload(payload, stock, args.date, fetched_at))
            except Exception as exc:  # noqa: BLE001 - keep batch fetch resilient.
                failures.append(
                    {
                        "kind": kind,
                        "stock_code": stock["stock_code"],
                        "stock_name": stock["stock_name"],
                        "error": repr(exc),
                    }
                )
        print(f"fetched {index}/{len(stocks)} {stock['stock_code']}")
        if index < len(stocks):
            time.sleep(args.sleep)

    depth_path = out_dir / f"itick_depth_{args.date}.csv"
    tick_path = out_dir / f"itick_tick_{args.date}.csv"
    raw_path = out_dir / f"itick_raw_{args.date}.jsonl"
    meta_path = out_dir / f"itick_fetch_meta_{args.date}.json"

    if "depth" in requested_types:
        write_csv(depth_rows, depth_path, DEPTH_FIELDS)
    if "tick" in requested_types:
        write_csv(tick_rows, tick_path, TICK_FIELDS)
    _write_jsonl(raw_records, raw_path)
    meta_path.write_text(
        json.dumps(
            {
                "source": "itick",
                "universe": args.universe,
                "date": args.date,
                "requested_stock_count": len(stocks),
                "requested_types": sorted(requested_types),
                "base_url": args.base_url,
                "depth_row_count": len(depth_rows),
                "tick_row_count": len(tick_rows),
                "failure_count": len(failures),
                "failures": failures,
                "depth_csv": str(depth_path) if "depth" in requested_types else "",
                "tick_csv": str(tick_path) if "tick" in requested_types else "",
                "raw_jsonl": str(raw_path),
                "note": "iTick REST depth/tick fetches current snapshots. It is not a full-day historical Level-2 replay unless the provider account exposes that separately.",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"wrote {meta_path} "
        f"({len(depth_rows)} depth rows, {len(tick_rows)} tick rows, {len(failures)} failures)"
    )


if __name__ == "__main__":
    main()
