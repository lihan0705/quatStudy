from __future__ import annotations

import argparse
import csv
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from src.etl_features import _read_xlsx_first_sheet


TENCENT_FIELDS = [
    "stock_code",
    "stock_name",
    "price",
    "last_close",
    "open",
    "change_amt",
    "change_pct",
    "high",
    "low",
    "amount_wan",
    "turnover_pct",
    "pe_ttm",
    "amplitude_pct",
    "mcap_yi",
    "float_mcap_yi",
    "pb",
    "limit_up",
    "limit_down",
    "vol_ratio",
    "pe_static",
    "servertime",
]

FUND_FLOW_FIELDS = [
    "stock_code",
    "stock_name",
    "time",
    "main_net",
    "small_net",
    "mid_net",
    "large_net",
    "super_net",
]


def default_trade_date(now_factory=datetime.now) -> str:
    return now_factory(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")


def load_stock_universe(path: Path) -> list[dict[str, str]]:
    rows = _read_xlsx_first_sheet(path)
    stocks = []
    for row in rows[1:]:
        if len(row) < 2 or not row[0]:
            continue
        stocks.append({"stock_code": str(row[0]), "stock_name": str(row[1] or "")})
    return stocks


def tencent_symbol(stock_code: str) -> str:
    code = stock_code.split(".")[0]
    suffix = stock_code.split(".")[-1].upper() if "." in stock_code else ""
    if suffix == "SH" or code.startswith(("6", "9")):
        return f"sh{code}"
    if suffix == "BJ" or code.startswith("8"):
        return f"bj{code}"
    return f"sz{code}"


def fetch_tencent_quotes(stock_codes: list[str], batch_size: int = 80) -> tuple[list[dict[str, object]], str]:
    all_rows: list[dict[str, object]] = []
    raw_parts: list[str] = []
    for start in range(0, len(stock_codes), batch_size):
        batch = stock_codes[start : start + batch_size]
        symbols = [tencent_symbol(code) for code in batch]
        url = "https://qt.gtimg.cn/q=" + ",".join(symbols)
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=15) as response:
            raw = response.read().decode("gbk", errors="replace")
        raw_parts.append(raw)
        all_rows.extend(parse_tencent_quote_response(raw))
        time.sleep(0.2)
    return all_rows, "\n".join(raw_parts)


def fetch_eastmoney_fund_flow(
    stocks: list[dict[str, str]],
    min_interval: float = 1.2,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    all_rows: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    for index, stock in enumerate(stocks, start=1):
        code = stock["stock_code"]
        plain = code.split(".")[0]
        secid = f"1.{plain}" if code.endswith(".SH") or plain.startswith("6") else f"0.{plain}"
        params = {
            "secid": secid,
            "klt": "1",
            "fields1": "f1,f2,f3,f7",
            "fields2": "f51,f52,f53,f54,f55,f56,f57",
        }
        url = "https://push2.eastmoney.com/api/qt/stock/fflow/kline/get?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://quote.eastmoney.com/",
                "Origin": "https://quote.eastmoney.com",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                payload = json.loads(response.read().decode("utf-8", errors="replace"))
            rows = parse_eastmoney_fund_flow_response(payload)
            for row in rows:
                row["stock_code"] = code
                row["stock_name"] = stock["stock_name"]
            all_rows.extend(rows)
        except Exception as exc:  # noqa: BLE001 - keep batch fetch resilient.
            failures.append({"stock_code": code, "stock_name": stock["stock_name"], "error": repr(exc)})
        if index < len(stocks):
            time.sleep(min_interval)
    return all_rows, failures


def parse_tencent_quote_response(raw: str) -> list[dict[str, object]]:
    rows = []
    for line in raw.strip().split(";"):
        if not line.strip() or '"' not in line:
            continue
        key_part, payload = line.split("=", 1)
        symbol = key_part.rsplit("_", 1)[-1]
        values = payload.split('"')[1].split("~")
        if len(values) < 53:
            continue
        plain_code = symbol[2:]
        suffix = {"sh": "SH", "sz": "SZ", "bj": "BJ"}.get(symbol[:2], "")
        stock_code = f"{plain_code}.{suffix}" if suffix else plain_code
        rows.append(
            {
                "stock_code": stock_code,
                "stock_name": values[1],
                "price": _float(values[3]),
                "last_close": _float(values[4]),
                "open": _float(values[5]),
                "change_amt": _float(values[31]),
                "change_pct": _float(values[32]),
                "high": _float(values[33]),
                "low": _float(values[34]),
                "amount_wan": _float(values[37]),
                "turnover_pct": _float(values[38]),
                "pe_ttm": _float(values[39]),
                "amplitude_pct": _float(values[43]),
                "mcap_yi": _float(values[44]),
                "float_mcap_yi": _float(values[45]),
                "pb": _float(values[46]),
                "limit_up": _float(values[47]),
                "limit_down": _float(values[48]),
                "vol_ratio": _float(values[49]),
                "pe_static": _float(values[52]),
                "servertime": _server_time(values),
            }
        )
    return rows


def parse_eastmoney_fund_flow_response(payload: dict[str, object]) -> list[dict[str, object]]:
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    klines = data.get("klines")
    if not isinstance(klines, list):
        return []
    rows = []
    for line in klines:
        if not isinstance(line, str):
            continue
        parts = line.split(",")
        if len(parts) < 6:
            continue
        rows.append(
            {
                "time": parts[0],
                "main_net": _float(parts[1]),
                "small_net": _float(parts[2]),
                "mid_net": _float(parts[3]),
                "large_net": _float(parts[4]),
                "super_net": _float(parts[5]),
            }
        )
    return rows


def write_csv(rows: list[dict[str, object]], path: Path, fields: list[str] = TENCENT_FIELDS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def _float(value: str) -> float:
    return float(value) if value else 0.0


def _server_time(values: list[str]) -> str:
    for value in values:
        if re.fullmatch(r"\d{14}", value or ""):
            return value
    return ""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", default="data/股票样本.xlsx")
    parser.add_argument("--date", default=default_trade_date())
    parser.add_argument("--out-dir", default="data/market")
    parser.add_argument("--include-fund-flow", action="store_true")
    args = parser.parse_args(argv)

    stocks = load_stock_universe(Path(args.universe))
    codes = [stock["stock_code"] for stock in stocks]
    rows, raw = fetch_tencent_quotes(codes)
    out_dir = Path(args.out_dir)
    csv_path = out_dir / f"tencent_quotes_{args.date}.csv"
    raw_path = out_dir / f"tencent_quotes_{args.date}.raw.txt"
    meta_path = out_dir / f"fetch_meta_{args.date}.json"

    write_csv(rows, csv_path)
    raw_path.write_text(raw, encoding="utf-8")
    meta_path.write_text(
        json.dumps(
            {
                "source": "tencent_quote",
                "universe": args.universe,
                "requested_count": len(codes),
                "received_count": len(rows),
                "date": args.date,
                "csv": str(csv_path),
                "raw": str(raw_path),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"wrote {csv_path} ({len(rows)}/{len(codes)} rows)")

    if args.include_fund_flow:
        flow_rows, failures = fetch_eastmoney_fund_flow(stocks)
        flow_path = out_dir / f"eastmoney_fund_flow_minute_{args.date}.csv"
        failure_path = out_dir / f"eastmoney_fund_flow_failures_{args.date}.json"
        write_csv(flow_rows, flow_path, FUND_FLOW_FIELDS)
        failure_path.write_text(json.dumps(failures, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {flow_path} ({len(flow_rows)} minute rows, {len(failures)} failures)")


if __name__ == "__main__":
    main()
