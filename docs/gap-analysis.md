# 老师反馈落地对照与差距清单

> 对照 James Lei 对中期报告的 4 条反馈，逐条核对当前代码的实现程度。
> 本清单是 2026-12-04 的代码审阅结果，供结题前查漏补缺。

## 一、四条反馈的落地状态

| # | 老师反馈 | 落地状态 | 证据 |
|---|---|---|---|
| 1 | 粒度选择（单次 / 批量 / 逐笔），Merkle 树只上链 root | ✅ **本轮已补齐代码** | `scripts/merkle.py`、`scripts/granular.py`、面板 Tab3 |
| 2 | ZK-proof：验证者不接触策略源码即可验完整性 | ✅ 合理辩证处理（只分析不实现） | `docs/threat-model.md` §ZK、面板 Tab2 |
| 3 | 标准化 schema 支持第三方回测工具 | ✅ 已完成 | `docs/schema-v1.0.md`、`scripts/reference_impl.py`，两实现哈希一致 |
| 4 | 回测陷阱备注（过拟合、偏差、bug） | ✅ **本轮补齐剩余两项** | `pitfalls.md` + 面板 Tab1 顶部提示卡片 |

### 反馈 1 本轮新增内容

- `scripts/merkle.py`：Merkle 树 core（build_tree / generate_proof / verify_proof），叶子口径复用 `derive.trade_leaf`，与 E2 确定性投影一致。自检：5 叶子全部 proof PASS，篡改 FAIL。
- `scripts/granular.py`：`single` / `batch` / `per-trade` 三种粒度，链上只写 root；`prove` 子命令离线复验；`--anchor` 真实上链（默认 dry-run）。
- 面板新增「🌳 锚定粒度 (E3)」tab：三点对比表 + 现场 proof 演示。

## 二、三点对比（E3 的核心产出，实测数据）

| 方案 | 链上 gas | 审计粒度 | 链上存储 |
|---|---|---|---|
| 整份单哈希 | ≈460,701（常数） | 只有整份对/错 | 1 slot |
| 逐笔上链 | ≈92,140,200（×200 笔） | 逐笔可定位 | N slot |
| **Merkle 根** | **≈460,701（常数）** | **逐笔可定位（proof）** | **1 slot（根）** |

gas 基准来自本仓库真实回执 `results/ma_crossover.receipt.json`（gasUsed=460,701，区块 12262516）；
逐笔 = 单笔 × 200 笔。结论：**Merkle 根以常数 gas 获得逐笔审计粒度，支配性最优，锚定成本与回测规模解耦。**

## 三、需要小组自己处理的事项（我无法代劳）

### ⚠️ A1：两个真实结果的 sharpe_ratio 都是 0.0

- `results/ma_crossover.json`、`results/momentum.json` 的 `sharpe_ratio` 均为 `0.0`。
- `sample_result.json` 的 1.240123 是**占位假数据**（README 已注明），不要用它冒充真实结果。
- 老师明确要求「用夏普比率与最大回撤比较各策略表现」，两个真实策略夏普都是 0，对比图失去意义。
- **请回查 Argo 的 `stats.yaml`**：确认 `trade_result.sharpe_ratio` 字段是否真的为 0；若是 1 分钟 bars 年化因子/无风险利率配置问题，需在 `engine_config.yaml` 里修正后重跑。这是数据质量问题，我不能凭空捏造。

### ⚠️ A2：`ingest.py` 无法在本机重跑（可复现性硬伤）

- `ingest.py` 从 `argo/results/*/{strategy}/*/stats.yaml` 与 `state.db/trades.parquet` 读原始输出，
  但 **`argo/results/` 目录不在交付包里**（也未被 .gitignore 排除，只是没打包）。
- 后果：第三方拿到包后无法重跑 ingest，"可复现性"主张落空。
- **请补充**：把至少一次真实回测的原始输出目录（`stats.yaml` + `trades.parquet` + 行情）放进仓库（可放 `argo/results/` 并加入 git，或单独附一份样例），
  并在 README 写明 `ingest.py` 的输入路径。注意 `trades.parquet` 可能较大，可只附一个策略的最小样例。

### ⚠️ A3：`pitfalls.md` 剩余两项的实证

- 过拟合、选择偏差两项已写入面板提示卡片与文档，但「参数敏感性热力图」尚未产出。
- 若有时间，用 `results/*_equity.csv` 对不同参数重跑出一组网格结果画热力图；若来不及，至少在报告中如实标注（面板卡片已标注）。

## 四、本轮同步修复的工程问题

1. `requirements.txt` 补上 `pyarrow`（`derive.py`/`granular.py` 需要）与 `pyyaml`（`ingest.py` 需要）——否则按原 requirements 安装后脚本会 ImportError。
2. 面板 Tab1 顶部加回测陷阱提示卡片（完成反馈 #4 的用户可见部分）。
3. 新增本清单，把"已补 / 待补 / 需你提供"区分清楚。

## 五、提交前自检命令

```bash
python scripts/canonical.py              # 哈希规则自检
python scripts/merkle.py                 # Merkle 自检
python scripts/reference_impl.py         # E5：两实现哈希一致
python scripts/granular.py batch results/ma_crossover.json results/momentum.json -o results/bundle.json
python scripts/granular.py prove results/bundle.json 0
python -m streamlit run app/dashboard.py # 三个 tab 均可打开
```
