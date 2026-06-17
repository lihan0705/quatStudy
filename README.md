# quat

AFAC2026 赛题一数据分析、特征工程和首版提交工具。

## 环境

```bash
uv run python -m unittest
```

## 当前结论

本地样例 Excel 没有真值标签列。`pattern_type`、`capital_type`、`capital_intention` 只出现在提交样例 CSV 中，不能视为 `603997.SH` 的训练真值。

## 项目级 Skill

赛题专用分析 skill 放在：

```text
skills/stock-behavior-analysis/SKILL.md
```

用于 Level-2 微观结构特征、游资/量化识别、资金意图判断和 A榜/B榜提交文件生成。

A 股数据源工具 skill 放在：

```text
skills/a-stock-data/SKILL.md
```

用于获取/参考行情、盘口、逐笔成交、资金流、龙虎榜、公告、研报等 A 股数据接口。当前项目里它主要作为数据获取和外部信息补充层，最终比赛标签判断仍以 `stock-behavior-analysis` 为准。
