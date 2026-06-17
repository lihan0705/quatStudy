from __future__ import annotations

import argparse
import csv
import json
import math
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from src.fetch_market_data import load_stock_universe


PREDICT_FIELDS = ["stock_code", "transaction_date", "capital_type", "capital_intention"]
PATTERN_FIELDS = ["stock_code", "transaction_date", "pattern_type", "pattern_explanation"]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def number(row: dict[str, Any], key: str, default: float = 0.0) -> float:
    try:
        value = row.get(key, default)
        if value in ("", None):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def build_submission(
    date: str,
    universe: Path,
    quote_csv: Path,
    itick_dir: Path,
    out_dir: Path,
) -> None:
    stocks = load_stock_universe(universe)
    quotes = {row["stock_code"]: row for row in read_csv(quote_csv)}
    depth = _load_depth(itick_dir / f"itick_depth_{date}.csv")
    ticks = {row["stock_code"]: row for row in read_csv(itick_dir / f"itick_tick_{date}.csv")}
    meta = _read_json(itick_dir / f"itick_fetch_meta_{date}.json")

    predict_rows: list[dict[str, str]] = []
    pattern_rows: list[dict[str, str]] = []
    evidence_rows: list[dict[str, Any]] = []

    for stock in stocks:
        result = classify_stock(stock, date, quotes.get(stock["stock_code"], {}), depth, ticks)
        predict_rows.append(
            {
                "stock_code": stock["stock_code"],
                "transaction_date": date,
                "capital_type": result["capital_type"],
                "capital_intention": result["capital_intention"],
            }
        )
        pattern_rows.append(
            {
                "stock_code": stock["stock_code"],
                "transaction_date": date,
                "pattern_type": result["pattern_type"],
                "pattern_explanation": result["pattern_explanation"],
            }
        )
        evidence_rows.append(result["evidence"])

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(out_dir / "predict_result.csv", PREDICT_FIELDS, predict_rows)
    _write_csv(out_dir / "pattern_reco.csv", PATTERN_FIELDS, pattern_rows)
    _write_json(
        out_dir / f"submission_evidence_{date}.json",
        {
            "date": date,
            "method": "direction/activity/limit behavior plus iTick REST book-pressure heuristic",
            "coverage": {
                "stocks": len(stocks),
                "quote_rows": len(quotes),
                "itick_depth_rows": meta.get("depth_row_count"),
                "itick_tick_rows": meta.get("tick_row_count"),
                "itick_failed_requests": meta.get("failure_count"),
            },
            "label_distribution": {
                "capital_type": dict(Counter(row["capital_type"] for row in predict_rows)),
                "capital_intention": dict(Counter(row["capital_intention"] for row in predict_rows)),
                "pattern_type": dict(Counter(row["pattern_type"] for row in pattern_rows)),
            },
            "rows": evidence_rows,
        },
    )
    _write_readme(out_dir / "README.md", date, len(stocks), len(quotes), meta, predict_rows, pattern_rows)
    with zipfile.ZipFile(out_dir / "submit.zip", "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(out_dir / "pattern_reco.csv", arcname="pattern_reco.csv")
        zf.write(out_dir / "predict_result.csv", arcname="predict_result.csv")


def classify_stock(
    stock: dict[str, str],
    date: str,
    quote: dict[str, str],
    depth: dict[str, dict[str, float]],
    ticks: dict[str, dict[str, str]],
) -> dict[str, Any]:
    code = stock["stock_code"]
    name = stock["stock_name"]
    book = depth.get(code, {"bid": 0.0, "ask": 0.0, "rows": 0, "nonzero_levels": 0})
    tick = ticks.get(code, {})

    change = number(quote, "change_pct")
    amplitude = number(quote, "amplitude_pct")
    turnover = number(quote, "turnover_pct")
    amount = number(quote, "amount_wan")
    vol_ratio = number(quote, "vol_ratio")
    price = number(quote, "price")
    high = number(quote, "high")
    low = number(quote, "low")
    limit_up = number(quote, "limit_up")
    limit_down = number(quote, "limit_down")
    total_book = book["bid"] + book["ask"]
    imbalance = (book["bid"] - book["ask"]) / total_book if total_book else 0.0
    has_book = book["rows"] > 0
    tick_direction = number(tick, "direction", default=math.nan) if tick else math.nan

    near_up = bool(limit_up and price and abs(price - limit_up) <= 0.02) or change >= 9.5
    near_down = bool(limit_down and price and abs(price - limit_down) <= 0.02) or change <= -9.0
    high_participation = turnover >= 8 or amount >= 80000
    bursty = amplitude >= 7 or (high and low and price and (high - low) / price * 100 >= 6)
    weak_direction = abs(change) <= 1.5
    strong_bid_book = has_book and imbalance >= 0.30
    strong_ask_book = has_book and imbalance <= -0.30

    if near_up:
        capital_type, intention, pattern = "游资", "买入", "涨停封板"
        reason = f"收盘贴近涨停，涨幅{change:.2f}%，成交额{amount:.0f}万，价格冲击强"
    elif near_down:
        capital_type, intention, pattern = "量化", "卖出", "激进卖出"
        reason = f"收盘接近跌停，跌幅{abs(change):.2f}%，卖压集中释放"
    elif change >= 4 and high_participation:
        capital_type, intention = "游资", "买入"
        pattern = "大单吸筹" if turnover >= 10 else "分时脉冲"
        reason = f"涨幅{change:.2f}%，换手{turnover:.2f}%，成交额{amount:.0f}万，主动上攻明显"
    elif change <= -4 and high_participation:
        capital_type, intention = ("量化" if vol_ratio <= 1.2 or turnover >= 8 else "游资"), "卖出"
        pattern = "盘中诱多" if amplitude >= 6 else "压单吸货"
        reason = f"跌幅{abs(change):.2f}%，振幅{amplitude:.2f}%，高参与下收弱，卖压占优"
    elif strong_bid_book and change > 0.5:
        capital_type, intention, pattern = "游资", "买入", "压单吸货"
        reason = f"盘口不平衡{imbalance:.2f}偏买，价格上涨{change:.2f}%，低位承接较强"
    elif strong_ask_book and change < -0.5:
        capital_type, intention, pattern = "量化", "卖出", "压单吸货"
        reason = f"盘口不平衡{imbalance:.2f}偏卖，价格下跌{abs(change):.2f}%，上方抛压较重"
    elif bursty and weak_direction:
        capital_type, intention, pattern = ("量化" if turnover >= 8 else "散户"), "T0交易", "日内套利"
        reason = f"振幅{amplitude:.2f}%但收盘涨跌{change:.2f}%，方向弱、日内波动空间较大"
    elif change >= 2:
        capital_type, intention = "游资", "买入"
        pattern = "连续小单推升" if amount < 50000 else "分时脉冲"
        reason = f"涨幅{change:.2f}%，成交额{amount:.0f}万，资金温和推升"
    elif change <= -2:
        capital_type, intention, pattern = "量化", "卖出", "压单吸货"
        reason = f"跌幅{abs(change):.2f}%，量比{vol_ratio:.2f}，价格重心下移"
    else:
        capital_type, intention, pattern = "散户", "T0交易", "缩量博弈"
        reason = f"涨跌幅{change:.2f}%，振幅{amplitude:.2f}%，未见单边资金主导"

    return {
        "capital_type": capital_type,
        "capital_intention": intention,
        "pattern_type": pattern,
        "pattern_explanation": reason[:120],
        "evidence": {
            "stock_code": code,
            "stock_name": name,
            "date": date,
            "participant": capital_type,
            "intention": intention,
            "pattern": pattern,
            "change_pct": change,
            "amplitude_pct": amplitude,
            "turnover_pct": turnover,
            "amount_wan": amount,
            "vol_ratio": vol_ratio,
            "book_imbalance": round(imbalance, 4) if has_book else None,
            "book_rows": int(book["rows"]),
            "tick_direction": None if math.isnan(tick_direction) else tick_direction,
        },
    }


def _load_depth(path: Path) -> dict[str, dict[str, float]]:
    result: defaultdict[str, dict[str, float]] = defaultdict(
        lambda: {"bid": 0.0, "ask": 0.0, "rows": 0.0, "nonzero_levels": 0.0}
    )
    for row in read_csv(path):
        item = result[row["stock_code"]]
        side = row.get("side")
        volume = number(row, "volume")
        price = number(row, "price")
        item["rows"] += 1
        if volume > 0 or price > 0:
            item["nonzero_levels"] += 1
        if side == "bid":
            item["bid"] += volume
        elif side == "ask":
            item["ask"] += volume
    return dict(result)


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_readme(
    path: Path,
    date: str,
    stock_count: int,
    quote_count: int,
    meta: dict[str, Any],
    predict_rows: list[dict[str, str]],
    pattern_rows: list[dict[str, str]],
) -> None:
    path.write_text(
        "\n".join(
            [
                f"# Submission {date}",
                "",
                "Files in `submit.zip`:",
                "",
                "- `pattern_reco.csv`",
                "- `predict_result.csv`",
                "",
                "Coverage:",
                "",
                f"- Target stock-days: {stock_count}",
                f"- Quote rows: {quote_count}",
                f"- iTick depth rows: {meta.get('depth_row_count')}",
                f"- iTick tick rows: {meta.get('tick_row_count')}",
                f"- iTick failed requests: {meta.get('failure_count')}",
                "",
                "Label distribution:",
                "",
                f"- capital_type: {dict(Counter(row['capital_type'] for row in predict_rows))}",
                f"- capital_intention: {dict(Counter(row['capital_intention'] for row in predict_rows))}",
                f"- pattern_type: {dict(Counter(row['pattern_type'] for row in pattern_rows))}",
                "",
                "Caveat: iTick REST is a snapshot, not full-day historical Level-2 replay.",
                "",
            ]
        ),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--universe", default="data/股票样本.xlsx")
    parser.add_argument("--quote-csv", default="")
    parser.add_argument("--itick-dir", default="")
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args(argv)

    date = args.date
    build_submission(
        date=date,
        universe=Path(args.universe),
        quote_csv=Path(args.quote_csv or f"data/market/tencent_quotes_{date}.csv"),
        itick_dir=Path(args.itick_dir or f"data/itick_{date}_sleep5"),
        out_dir=Path(args.out_dir or f"outputs/submissions/{date}"),
    )


if __name__ == "__main__":
    main()
