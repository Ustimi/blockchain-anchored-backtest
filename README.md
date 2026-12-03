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
│   ├── threat-model.md       # 威胁模型 + 完整性边界 + ZK 未来工作（E4）
│   └── gap-analysis.md       # 老师反馈落地对照与差距清单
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

## 回测结果摘要 Schema（A ↔ C 接口，已冻结 v1.0）

字段见 `results/sample_result.json`（占位数据，A 用真实 Argo 结果替换）：

- `engine` / `strategy` / `symbol` / `interval` — 回测标识
- `data_range` — 数据起止（确定性，来自数据文件本身）
- `params` — 策略参数（**篡改演示就是改这里**）
- `metrics` — 总收益、夏普比率、最大回撤、交易数、胜率（round 到 6 位小数）
- `trades_hash` — 原始成交明细文件的 SHA-256，把完整明细绑定进摘要，链上存储不变

规则：只对上述白名单字段做哈希；序列化 `sort_keys` + 无空格；禁止时间戳/随机字段；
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
  B 的 E3 四项交付汇总见 **`docs/e3-gas-merkle.md`**。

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
python scripts/granular.py batch results/ma_crossover.json results/momentum.json -o results/bundle.json  # 批量 Merkle 根
python scripts/granular.py prove results/bundle.json 0               # 离线验证某条的 proof
python scripts/granular.py per-trade --trades <trades.parquet>        # 逐笔 Merkle 根（最高粒度）
```

面板第三个 tab「🌳 锚定粒度 (E3)」有三点 gas/审计/存储对比表和现场 proof 演示。
老师反馈的完整落地对照、以及需要小组自己处理的 3 项数据问题（真实 sharpe=0、argo 原始输出未打包、过拟合热力图），见 **`docs/gap-analysis.md`**。
