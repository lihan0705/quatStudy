---
name: stock-behavior-analysis
description: Use when analyzing AFAC2026 task-one data, A-share Level-2 order/trade/cancel/order-book data, market participant behavior, hot-money vs quant identification, capital intention labels, or submission files for pattern_reco.csv and predict_result.csv.
---

# Stock Behavior Analysis

## Purpose

Use this project skill for AFAC2026 赛题一: converting A股逐笔委托、逐笔成交、逐笔撤单、十档盘口快照 into daily behavior labels:

- `pattern_reco.csv`: `stock_code, transaction_date, pattern_type, pattern_explanation`
- `predict_result.csv`: `stock_code, transaction_date, capital_type, capital_intention`

This is not a generic investment-advice skill. Keep outputs tied to observable microstructure evidence.

## Trigger

Use this skill when the user asks to:

- Analyze the example stock or any A榜/B榜 stock-day.
- Build ETL/features for Level-2, tick, order, cancel, or order-book data.
- Decide `游资` vs `量化` or `买入/卖出/T0交易`.
- Generate, inspect, or explain `submit.zip`.
- Interpret official task examples such as 缩量博弈、冰山拆单、激进卖出、快速撤单、尾盘突袭、涨停封板.

## Core Workflow

1. **Check label availability**
   - Do not assume true labels exist.
   - Treat submission examples as format/category hints unless explicitly labeled as ground truth.
   - State the current prediction granularity: one row per `stock_code + transaction_date`, not one submitted row per tick.

2. **Normalize data into layers**
   - Snapshot layer: price, cumulative volume/amount, ten-level bids/asks, weighted bid/ask, total bid/ask volume.
   - Trade layer: per-trade price, volume, amount, aggressor side if available.
   - Order layer: order submit time, side, price, volume, queue position if available.
   - Cancel layer: cancel time, side, price, volume, order lifetime if available.
   - Derived windows: 1min/5min/session windows for open, morning, afternoon, close.

3. **Extract behavior features**
   - Direction: active buy/sell amount share, price impact, VWAP deviation, close-vs-open move.
   - Concentration: open/close amount pct, peak amount ratio, Herfindahl concentration.
   - Order rhythm: interval mean/median/CV, burst ratio, regularity score.
   - Splitting: repeated similar order sizes, run length, iceberg-like execution.
   - Cancellation: cancel ratio, fast cancel ratio, buy/sell cancel imbalance, lifetime distribution.
   - Book pressure: best bid/ask ratio, near-best pressure, spread crossing, order-book imbalance.
   - Limit behavior: limit-up/down touch time, ask-empty/bid-empty rows, seal volume, reopen count.

4. **Score participant hypotheses**
   - `量化`: highly regular intervals, high cancel/replace, fast probing, balanced intraday buy/sell, low net price impact, T0-like mean reversion.
   - `游资`: concentrated bursts, large order impact, strong one-sided direction, open/close attacks, seal-board behavior, visible price-shaping.
   - If both appear, decide the **dominant** participant from impact and explanatory strength, not just event count.

5. **Infer capital intention**
   - `买入`: active buy dominance, positive price impact, strong close, absorbed sell pressure, seal-board or sustained bid support.
   - `卖出`: active sell dominance, negative impact, high sell pressure, failed rebound, late-day outflow.
   - `T0交易`: high two-sided activity, repeated buy/sell alternation, range trading, weak net direction.
   - If official text mentions `中性` but submission labels only allow `买入/卖出/T0交易`, map neutral intraday arbitrage to `T0交易`.

6. **Assign pattern**
   - Prefer evidence-backed names from observed behavior.
   - Common labels: `大单吸筹`, `尾盘突袭`, `日内套利`, `对倒拉升`, `压单吸货`, `集合竞价异动`, `分时脉冲`, `连续小单推升`, `盘中诱多`, `涨停板打开`, `涨停封板`, `缩量博弈`.
   - Keep `pattern_explanation` short and causal: feature -> behavior -> interpretation.

7. **Generate submission**
   - Validate field names and order exactly.
   - Use `YYYYMMDD` transaction dates.
   - One row per target stock-date.
   - Package `pattern_reco.csv` and `predict_result.csv` into `submit.zip`.

## Evidence Standard

Every final label should have a compact evidence bundle:

```text
stock-date:
  participant: 游资/量化
  intention: 买入/卖出/T0交易
  pattern: ...
  evidence:
    - strongest 3-5 numeric facts
    - time windows where behavior happened
    - caveats about missing raw orders/cancels if applicable
```

Avoid unsupported claims like “机构建仓” unless backed by order-size, direction, absorption, or persistence features.

## Multi-Agent Review Pattern

Adapted from the referenced stock-analysis-team idea, but task-specific:

- **Microstructure analyst**: extracts Level-2 features and detects anomalies.
- **Participant classifier**: compares quant vs hot-money evidence.
- **Pattern analyst**: maps behavior to pattern labels.
- **Skeptic/risk reviewer**: checks if evidence is actually sufficient and flags missing data.
- **Submission engineer**: verifies CSV schema, dates, row coverage, and zip packaging.

Use these roles as a thinking checklist, not as theatrical personas.

## Current Project Commands

Use `uv`:

```bash
uv run python -m src.etl_features
uv run python -m unittest discover -s tests
```

Current ETL output:

```text
outputs/features_daily.csv
```

## Project Facts

- Local sample `AFAC2026赛题一训练数据.xlsx` has no true label columns.
- The sample currently covers `603997.SH 继峰股份` on `20260507`.
- Submission examples provide format and category hints, not guaranteed ground truth for the sample stock.
- The competition output is daily summary classification, while internal feature extraction may operate at tick/window/order level.

## Source Adaptation

This project skill is inspired by `wudengyao/stock-analysis-team`, but it intentionally narrows the workflow from generic stock research to AFAC2026 Level-2 participant-behavior classification.
