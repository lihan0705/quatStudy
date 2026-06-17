# quat

AFAC2026 赛题一最小提交仓库。

## Kept Files

```text
data/
  AFAC2026赛题一训练数据.xlsx        # 官方样例，不修改
  股票样本.xlsx                     # 100 支目标股票池
  赛题一A榜提交样例/                # 官方提交格式参考
  market/tencent_quotes_20260616.csv
  market/tencent_quotes_20260616.raw.txt
  market/fetch_meta_20260616.json
  itick_20260616_sleep5/

src/
  etl_features.py                  # xlsx 读取/样例特征工具，被其他脚本依赖
  fetch_market_data.py             # 腾讯行情抓取
  fetch_today_data.py              # 腾讯行情入口
  fetch_itick_today_data.py         # iTick depth/tick 快照抓取
  generate_submission.py           # 生成官方格式提交包

outputs/submissions/20260616/
  pattern_reco.csv
  predict_result.csv
  submit.zip
  README.md
```

## Regenerate Submission

```bash
uv run python -m src.generate_submission --date 20260616 --itick-dir data/itick_20260616_sleep5
```

输出：

```text
outputs/submissions/20260616/submit.zip
```

## Refresh Data

腾讯行情：

```bash
uv run python -m src.fetch_today_data --date 20260616
```

iTick 快照：

```bash
ITICK_API_TOKEN=your_token uv run python -m src.fetch_itick_today_data \
  --date 20260616 \
  --out-dir data/itick_20260616_sleep5 \
  --sleep 5
```

## Caveat

iTick REST 是抓取时刻的盘口/tick 快照，不是全天历史 Level-2 回放。当前提交是可上传的启发式 baseline，不是最终模型。
