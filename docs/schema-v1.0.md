# 回测结果摘要 Schema 规范 v1.0（含 v1.1 变更提案）

> 本文件是**独立规范**，不是代码说明：任何实现（Python `canonical.py`、Go、JS、手写脚本）只要遵守本规范，
> 对同一份结果文件必须产出**同一个 64 位十六进制哈希**。
> E5「标准化独立复现」实验即按本规范执行。

---

## 1. 摘要对象（results/*.json）

回测结果摘要是一个 JSON 对象，**只允许**以下 9 个顶层字段（白名单）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | 固定 `"1.0"`（本规范版本） |
| `engine` | string | 回测引擎标识，如 `"argo-trading"` |
| `strategy` | string | 策略名，如 `"ma_crossover"` |
| `symbol` | string | 标的，如 `"BTCUSDT"`；跨币组合填 `"universe"` |
| `interval` | string | 数据周期，如 `"1m"`、`"1h"` |
| `data_range` | object | `{"start": "...", "end": "..."}`，ISO 日期字符串 |
| `params` | object | 策略参数 + 引擎参数（含 `initial_capital`），键用 snake_case |
| `metrics` | object | 指标，规则见 §3 |
| `trades_hash` | string | `"0x"` + 64 位十六进制，成交明细的哈希，语义见 §4 |

**禁止**出现其他顶层字段（时间戳、随机数、作者名等一律不得进入哈希白名单）。
文件中即使多写了别的字段，哈希计算时也会被忽略（见 §2 第 1 步）——但**建议不要写**，避免歧义。

## 2. 规范化序列化规则（哈希的唯一算法）

对摘要对象按以下步骤计算哈希：

1. **白名单过滤**：取上述 9 个字段组成新对象，其余字段丢弃；
2. **序列化**：`json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`，得到字符串；
3. **编码**：UTF-8 字节串；
4. **哈希**：SHA-256，输出 **64 位小写十六进制**（无 `0x` 前缀）；
5. **bytes32**：`bytes.fromhex(hex)` 得 32 字节，供合约 `anchor(bytes32, string)` 使用。

注意点（跨实现必须一致）：

- `sort_keys=True`：所有对象键按字典序排序（含嵌套的 params / metrics / data_range）；
- `separators=(",", ":")`：**不允许空格**；
- **数值字面类型参与哈希**：JSON 里 `1`（整数）与 `1.0`（浮点）序列化后是 `1` 与 `1.0`，哈希不同。
  写文件时保持字面量稳定：整数不加小数点；
- 浮点序列化采用 JSON 默认（最短往返表示，如 `0.33`、`-5.5e-05`），
  **不要**自行再格式化（但 metrics 里的值必须经过 §3 的舍入后再参与哈希）。

## 3. metrics 规则

| 字段 | 类型 | 规则 |
|---|---|---|
| `total_return` | float | 总收益率（比率），如 `-0.000926` |
| `sharpe_ratio` | float | 年化夏普比率 |
| `max_drawdown` | float | **组合最大回撤（比率，负数）**，从净值曲线计算，不是单笔亏损 |
| `n_trades` | int | 成交笔数 |
| `win_rate` | float | 胜率（比率） |

- 所有 float 一律 **round 到 6 位小数**，round 语义为 **round-half-to-even**
  （即 Python 内建 `round(x, 6)`；其他语言实现时注意不要用 round-half-up）；
- **NaN / Infinity 一律拒绝**（会破坏确定性）；
- bool 不得作为指标值；
- 未知指标键：本规范不禁止额外键（如未来加 `sortino_ratio`），
  但新增键必须同样满足上述舍入规则，且一经使用不得再改语义。

## 4. trades_hash 语义

**v1.0（现行）**：对**本次运行产出的** `trades.parquet` 文件的原始字节做 SHA-256。
它绑定"这一次发布的成交明细文件"，用于防止事后替换文件；**不具备跨重跑复现性**
（parquet 内含 `order_id`(UUID) 与 `timestamp`，每次重跑都会变化）。

**v1.1 提案（E2 确定性投影，已与 A 商定）**：改为对成交明细的**确定性投影**做哈希：

- 逐行抽取字段白名单：`symbol`、`side`、`order_type`、`quantity`、`price`；
  剔除 `order_id`、`timestamp`、`executed_at`、`reason`、`commission`、`pnl` 等非确定/冗余字段；
- **行序**：保持 `trades.parquet` 的写入顺序（引擎按时间序写入），不按字段重排；
- **舍入**：`quantity` round-half-to-even 到 4 位小数，`price` 到 6 位小数；
- 序列化为 JSON 数组（每行一个对象，键按 §2 规则排序、无空格），再做 SHA-256。
  该投影同时作为 E3 Merkle 树的叶子哈希。

> v1.1 上线后，`trades_hash` 同时具备：防篡改（有意义字段被改 → 哈希变）+ 跨重跑复现（同输入 → 同哈希）。
> 旧 v1.0 语义的已锚定记录保留为历史版本，不追溯更改。

## 5. 参考用例

`results/ma_crossover.json`（v1.0 语义）按本规范计算应为：

```
da4b40165cef3b35ea543bfdbd4affe4bc12992b37073e253614761319defe5d
```

任何独立实现请先以此用例自检，再用于 E5 交叉验证。
