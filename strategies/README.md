# 交易策略（A · 回测引擎）

本目录存放 A（回测引擎）的两个交易策略：Go 源码 + 编译好的 WASM 产物。
两次回测的结果摘要见 [`../results/`](../results/)。

## 策略一览

| 目录 | 策略 | 逻辑 | 回测结果 |
|---|---|---|---|
| [`ma_crossover/`](ma_crossover/) | 均线金叉 | 快线上穿慢线买入、下穿卖出 | BTCUSDT 1m，200 笔 → [`../results/ma_crossover.json`](../results/ma_crossover.json) |
| [`momentum/`](momentum/) | 跨币动量 | 每 N 根 K 线按过去收益排序，持有最强 topN | 5 币 universe，1m，171 笔 → [`../results/momentum.json`](../results/momentum.json) |

## ma_crossover — 均线金叉

- 快线（短期均线）上穿慢线（长期均线）时买入，下穿时卖出。
- 用滚动窗口自行计算两条均线，不依赖宿主的 MA indicator（避免两个同类型指标无法区分的问题）。

配置（策略自身 JSON，camelCase）：

| 字段 | 含义 | 默认 |
|---|---|---|
| `fastPeriod` | 快线周期 | 5 |
| `slowPeriod` | 慢线周期（须 > `fastPeriod`） | 20 |
| `quantity` | 每次下单数量 | 1.0 |

## momentum — 跨币动量

- 每 `rebalance` 根 K 线，按过去 `lookback` 根的收益率给 `universe` 排序，等权持有最强的 `topN` 个，跌出前 N 的卖出。

配置（策略自身 JSON，camelCase）：

| 字段 | 含义 | 默认 |
|---|---|---|
| `universe` | 币种列表 | 必填 |
| `lookback` | 动量回看周期（根） | 60 |
| `topN` | 持有数量（须 ≤ 币种数） | 2 |
| `rebalance` | 调仓周期（根） | 30 |
| `quantity` | 每次下单数量 | 1.0 |

> 说明：策略自身配置用 camelCase（如 `fastPeriod`）；在回测结果摘要（v1.0 schema）中
> 已统一转成 snake_case（如 `fast_period`），两者指同一件事。

## 编译为 WASM

策略依赖 Argo 框架（`github.com/rxtech-lab/argo-trading`），需在框架工作区内编译：

```bash
GOOS=wasip1 GOARCH=wasm go build -buildmode=c-shared -o <name>.wasm <name>.go
```
