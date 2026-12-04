# Blockchain-Anchored Multi-Strategy Portfolio Back-testing Framework

MSBD5017 (Introduction to Blockchain Technology) · Group 23 · Trade Track

用 **RxArgo 平台**开发并回测交易策略，把每次回测的结果摘要（策略名、参数、指标）做
SHA-256 哈希后**最小化锚定**到 Sepolia 测试网，任何人可验证"这份结果未被篡改"。
用夏普比率与最大回撤比较各策略表现。

## 架构与数据流

```
Argo 策略(Go → WASM) → Argo 回测引擎(cmd/backtest)
        ↓                    ↓ 结果存本地 (trades / stats / logs, parquet)
   回测结果摘要 JSON  ←── 从 Argo results 目录生成（results/*.json）
        ↓
  规范化序列化(sort_keys, 无空格) → SHA-256 → bytes32   (scripts/canonical.py)
        ↓
  Solidity 合约 anchor(hash, metadata) → Sepolia 上链 → tx hash + gasUsed
        ↓
  验证: 重算哈希 → 合约 exists(hash) → 一致=未篡改 / 查无=被篡改
        ↓
  Streamlit 面板: 指标、Sharpe/回撤对比、一键上链、tx hash、验证状态
```

**信任边界**：链上锚定证明的是"这份摘要哈希在某个区块之前已存在、之后未被改动"，
不证明回测本身算得对；哈希在链下计算，合约只存 bytes32，因此上链成本与内容大小无关。

## 目录结构

```
├── smart-contracts/        
│   ├── contracts/Anchor.sol  # Solidity 合约源码
│   └── test/Anchor.ts        # 合约单元测试
├── contracts/abi.json        # B 的合约 ABI (anchor / anchoredAt / exists / metadataOf)
├── scripts/
│   ├── canonical.py          # 规范化 + 哈希（回测侧与验证侧共用的唯一规则）
│   ├── chain.py              # Web3 连接 + 合约封装
│   ├── anchor.py             # 上链：结果 JSON → 哈希 → anchor(hash, metadata)
│   ├── verify.py             # 验证：重算哈希 → exists(hash) 核对
│   ├── derive.py             # 确定性成交投影 + 净值曲线重建 + 真回撤（E2/D1）
│   ├── ingest.py             # 从 Argo 原始输出生成结果摘要（需 argo/results/）
│   ├── reference_impl.py     # E5：照 schema 独立重推哈希，验证规范唯一
│   ├── make_tamper_samples.py# E1：生成篡改/噪声样本包
│   ├── merkle.py             # E3：Merkle 树 core（叶子复用 derive 投影）
│   └── granular.py           # E3：single/batch/per-trade 粒度 + proof
├── docs/
│   ├── schema-v1.0.md        # 结果摘要 schema 独立规范（E5）
│   └── threat-model.md       # 威胁模型 + 完整性边界 + ZK 未来工作（E4）
├── pitfalls.md               # 回测注意事项表（D1）
├── data/                     # 行情 parquet（真实 Argo 回测输入）
├── app/dashboard.py          # Streamlit 面板（3 个 tab：回测/信任边界/锚定粒度）
└── results/                  # 回测结果摘要 JSON + 链上回执 + 净值曲线 + 篡改样本
```

## 分工

| 成员 | 主责 |
|---|---|
| A | 用 Argo 写策略（Go/WASM）、跑回测、产出结果与指标 |
| B | Solidity 合约 + Sepolia 部署 + gas 记录 |
| C | 验证桥接 + UI + 统筹（本仓库 scripts/app 部分） |

## 快速开始（C 部分）

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Windows
# 或: .venv/bin/python -m pip install -r requirements.txt  # macOS/Linux

cp .env.example .env   # 填入测试钱包私钥（anchor 需要；verify 不需要）
```

自检规范化模块（离线，无需 RPC）：

```bash
.venv/Scripts/python scripts/canonical.py
```

上链（真实交易，需要钱包里有 Sepolia 测试币）：

```bash
.venv/Scripts/python scripts/anchor.py results/sample_result.json --dry-run  # 先试算哈希与估 gas
.venv/Scripts/python scripts/anchor.py results/sample_result.json            # 真实上链
```

验证 / 篡改检测：

```bash
.venv/Scripts/python scripts/verify.py results/sample_result.json
# 改 sample_result.json 里任意一个参数（如 fast_period: 5 → 6）再跑一次 → FAIL
```

Streamlit 面板（指标、Sharpe/回撤对比、一键上链、验证状态、篡改演示）：

```bash
.venv/Scripts/python -m streamlit run app/dashboard.py
```

## 回测结果摘要 Schema（A ↔ C 接口，已冻结）

**规范全文**：`docs/schema-v1.0.md`（E5 的独立规范，任何实现照此可复现同一哈希）。
真实结果示例：`results/ma_crossover.json`、`results/momentum.json`（`results/sample_result.json` 为早期占位模板，面板与 gas 统计均已排除）。

- `engine` / `strategy` / `symbol` / `interval` — 回测标识
- `data_range` — 数据起止（确定性，来自数据文件本身）
- `params` — 策略参数（**篡改演示就是改这里**）
- `metrics` — 总收益、夏普比率、最大回撤（净值曲线 peak-to-trough）、交易数、胜率（round 到 6 位小数）
- `trades_hash` — 成交明细**确定性投影**的 SHA-256（v1.1：剔除 UUID/时间戳，字段白名单 + 行序 + 舍入见规范），跨重跑可复现；投影同时作为 E3 Merkle 叶子

规则：只对白名单字段做哈希；序列化 `sort_keys` + 无空格；禁止时间戳/随机字段；
指标必须有限且 round 到 6 位小数（NaN/Inf 会被拒绝）。

## Gas 测量

- 每次上链，`anchor.py` 自动打印并保存 `gasUsed` / `effectiveGasPrice` / 费用（ETH）到
  `results/<名>.receipt.json`；
- 最小锚定设计：无论回测多长、成交多少笔，链上只写**一个** bytes32（约一次 SSTORE）；
- 报告中对比：单哈希锚定 vs 逐笔交易上链的理论 gas（逐笔 = 单笔 × 成交数，线性放大）。
- 一键生成实测三点对比表（gas 取自真实回执、非估算）：
  ```bash
  python scripts/gas_compare.py                      # 终端打印
  python scripts/gas_compare.py -o docs/gas-table.md # 存成 Markdown 贴进报告
  ```

## 实验证据（E1–E5 + D1）

| 实验 | 研究点 | 证据（全部真实链上/可复现） |
|---|---|---|
| **E1 篡改检测** | 可信度 | 样本包 `results/samples/`：original + 4 个篡改变体 + 2 个良性噪声。**4/4 篡改 FAIL、2/2 良性 PASS**；验证全程不读私钥（公开可验证）。复跑：`python scripts/verify.py results/samples/ma_crossover/<样本>.json` |
| **E2 复现正反例** | 可复现性 | v1 哈希含 UUID/时间戳不可复现 → v1.1 确定性投影修复（`scripts/derive.py`）；v2 已锚定（`ba32b9e2…` @12262516 / `d0c84613…` @12262517），v1 锚定（`da4b4016…` / `eb2acb7f…`）保留为版本历史 |
| **E3 锚定粒度** | 最小锚定 (子问题 a) | 三点对比表 `docs/gas-table.md`（真实回执生成）；**batch Merkle 根已上链**：root `0xf8625049…` @ block 12267902，gas 239,931，2 条 proof 离线复验 PASS（`results/merkle_batch_bundle.json`） |
| **E4 威胁模型** | 边界 (子问题 b) | `docs/threat-model.md`：10 行威胁表（能防/不能防/部分）+ ZK 未来工作分析；面板"信任边界"tab 同步展示 |
| **E5 独立复现** | 标准化 | `scripts/reference_impl.py` 照规范独立实现，与 `canonical.py` 哈希完全一致（两文件各一哈希，比对记录见脚本输出） |
| **D1 注意事项** | 可信度方法论 | `pitfalls.md`：回撤语义错位 / UUID 非确定性（已修复）；过拟合与选择偏差（如实标注） |

## 合约接口（B 部署于 Sepolia）

- 地址：`0x45c615F4C9Be8fBE203d7Ab20d02AF0Ac7d8Cd04`
- `anchor(bytes32 hash, string metadata)` — 锚定（metadata：策略名+标的/周期+日期）
- `exists(bytes32) → bool` — 是否已上链（验证用）
- `anchoredAt(bytes32) → uint256` — 锚定区块号
- `metadataOf(bytes32) → string` — 查询 metadata
- 事件：`Anchored(bytes32 indexed hash, uint256 indexed blockNumber, string metadata)`

## 锚定粒度选择（老师反馈 #1 / E3）

三种粒度，链上永远只写一个 bytes32；默认离线 dry-run，加 `--anchor` 才真实上链：

```bash
python scripts/granular.py single results/sample_result.json          # 单哈希（最低 gas）
python scripts/granular.py batch results/ma_crossover.json results/momentum.json -o /tmp/b.json  # 批量 Merkle 根
python scripts/granular.py prove /tmp/b.json 0                        # 离线验证某条的 proof
python scripts/granular.py per-trade --trades <trades.parquet>        # 逐笔 Merkle 根（最高粒度）
```
