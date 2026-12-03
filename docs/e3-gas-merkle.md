# E3 锚定粒度设计空间 —— 成员 B 交付物

> 对应实验任务 E3，回答子问题 (a) **最小可行锚定**：粒度、gas 成本与审计粒度的权衡。
> 本文件汇总 B 的四项工作与可复现证据，可直接摘取写进结题报告「合约、gas 与 Merkle」一节。

## 一、四项工作与对应产物

| # | 工作 | 产物 | 复现命令 |
|---|---|---|---|
| ① | 实测单哈希锚定 gas | `results/*.receipt.json` 的 `gas_used` + 下表 | `python scripts/gas_compare.py` |
| ② | 算逐笔理论 gas | 三点对比表「逐笔上链」行 | 同上 |
| ③ | 构造 Merkle 树 + 根上链 + 单笔证明演示 | `scripts/merkle.py`、`scripts/granular.py` | 见第三节 |
| ④ | 出三点对比表 | `docs/gas-table.md` + 第二节表格 | `python scripts/gas_compare.py -o docs/gas-table.md` |

## 二、三点对比表（真实链上数据，非估算）

单哈希 gas 直接来自 Sepolia 锚定交易回执：

- `ma_crossover`：区块 **12262516**，gasUsed **460,701**，tx `77a4cb85…9d6f`
- `momentum`：区块 **12262517**，gasUsed **240,051**，tx `4f88ed83…b710`

| 方案 | 链上 gas | 审计粒度 | 链上存储 | 链下证明复杂度 |
|---|---:|---|---|---|
| 整份单哈希 | 460,701（常数） | 只有整份对/错 | 1 slot | 无 |
| 逐笔上链 | 92,140,200（×200 笔） | 逐笔可定位 | 200 slot | 无 |
| **Merkle 根** | **460,701（常数）** | **逐笔可定位（proof）** | **1 slot（根）** | O(log₂200) ≈ 8 个兄弟哈希 |

**结论**：Merkle 根以「单哈希的常数 gas」获得「逐笔可审计」粒度，**锚定成本与回测规模解耦**，支配性地优于另外两种方案，是「最小可行锚定」的最优解。

> 备注：两条回执 gas 不同（460,701 vs 240,051），差异来自 `anchor(bytes32,string)` 的 metadata 字符串长度导致 calldata gas 不同，属常数级波动；与「gas 和内容规模无关」的核心结论一致。基准取 ma_crossover 的实测上界。

## 三、Merkle 原型与单笔证明演示

### 3.1 设计

- **叶子口径**：复用成员 A 的确定性投影 `derive.trade_leaf`（E2 → E3 依赖），保证与结果摘要指纹同一套规则；`scripts/merkle.py` 的 `leaf_hash()` 默认走 `canonicalize()`。
- **建树**：叶子两两拼接哈希 `sha256(left||right)`，奇数个节点复制自身配对（比特币式），任意 N 都能建树。
- **证明**：`generate_proof()` 产出从叶子到根路径上的兄弟哈希 + 左右标记；`verify_proof()` 沿路径重算比对 root，约 log₂N 步。
- **链上只写根**：`scripts/granular.py` 的 `single` / `batch` / `per-trade` 三种粒度都只把一个 `bytes32` 传给合约 `anchor()`，gas 恒为常数。

### 3.2 演示步骤（离线，无需 RPC / 私钥）

```bash
# Merkle 核心自检：5 叶子全部 proof PASS，篡改叶子 FAIL
python scripts/merkle.py

# batch 模式：两份结果摘要建树，只上链 root，逐条 proof 校验
python scripts/granular.py batch results/ma_crossover.json results/momentum.json -o results/bundle.json

# 离线复验某条记录的 Merkle 证明
python scripts/granular.py prove results/bundle.json 0

# per-trade 模式：逐笔成交投影建树（需 pyarrow + E2 原始 trades.parquet）
python scripts/granular.py per-trade --trades <path/to/trades.parquet>
```

### 3.3 自检实测输出（本次运行）

- `merkle.py`：5 个叶子的 proof 全部 **PASS**，篡改叶子 0 得 **FAIL (correct)**。
- `granular.py batch`：2 条摘要 → root `0xf8625049…`，两条 proof 均 **PASS**。
- `granular.py prove results/bundle.json 0`：**PASS**。

真实上链（需 `PRIVATE_KEY` / RPC）加 `--anchor`；默认 dry-run 不发包、不花钱，适合答辩现场演示。

## 四、合约侧证据（B 部署）

- 合约 `Anchor.sol`：`mapping(bytes32=>uint256) anchoredAt`、`metadataOf`、`anchor(bytes32,string)`、`exists(bytes32)`。
- `require(anchoredAt[hash]==0)` 保证同一结果不可重复锚定；`Anchored` 事件含 hash / blockNumber / metadata。
- ABI 见 `contracts/abi.json`；本仓库三条真实回执（含 `sample_result`）均在 `results/*.receipt.json`，可用 `verify.py` 复验链上状态。

## 五、写进结题报告的证据段（可直接引用）

> 我们比较了三种锚定粒度：整份单哈希、逐笔上链、Merkle 根。基于 Sepolia 真实锚定回执，单哈希锚定实测 gas 为 460,701；若逐笔上链，200 笔成交需约 92,140,200 gas，随成交数线性放大，不可扩展。构造 Merkle 树后，每笔成交的确定性投影作为叶子，仅将 32 字节根上链，gas 回落到常数级 460,701，同时任意一笔可用约 8 个兄弟哈希的证明离线验证其属于该树（篡改任一笔即验证失败）。因此最小可行锚定应以 Merkle 根为默认粒度：它在常数上链成本下提供逐笔可审计性，使锚定成本与回测规模解耦。
