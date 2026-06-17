# Submission 20260616

Files in `submit.zip`:

- `pattern_reco.csv`
- `predict_result.csv`

Coverage:

- Target stock-days: 100
- Quote rows: 100
- iTick depth rows: 680
- iTick tick rows: 67
- iTick failed requests: 65

Label distribution:

- capital_type: {'游资': 26, '量化': 34, '散户': 40}
- capital_intention: {'买入': 26, '卖出': 34, 'T0交易': 40}
- pattern_type: {'分时脉冲': 11, '盘中诱多': 3, '涨停封板': 7, '缩量博弈': 35, '压单吸货': 32, '大单吸筹': 4, '连续小单推升': 2, '激进卖出': 1, '日内套利': 5}

Caveat: iTick REST is a snapshot, not full-day historical Level-2 replay.
