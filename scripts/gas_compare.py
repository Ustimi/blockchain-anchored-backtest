# -*- coding: utf-8 -*-
"""E3（B）｜gas 实测 + 三点对比表生成器。

读取仓库里的真实链上回执 results/*.receipt.json 与结果摘要 results/*.json，

  1) 实测单哈希锚定 gas：直接取回执 gasUsed（Sepolia 真实交易，非估算）。
  2) 算逐笔理论 gas：单笔锚定 gas × 成交笔数 n_trades，线性放大。
  3) Merkle 根 gas：与单哈希同一合约同一函数 anchor(bytes32,string)，常数级。

产出一张三点对比表（gas / 审计粒度 / 链上存储 / 复杂度）。

用法（项目根目录）：
    python scripts/gas_compare.py                       # 打印对比表
    python scripts/gas_compare.py -o docs/gas-table.md  # 存成 Markdown
    python scripts/gas_compare.py --baseline momentum   # 指定基准策略

数据来源说明：
  - gasUsed 来自锚定交易回执，见 results/<策略>.receipt.json；
  - n_trades 来自结果摘要 metrics.n_trades（E2 确定性投影后的真实成交数）；
  - 两者均为本仓库真实产物，脚本不联网、不估算、不编造。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:  # Windows GBK 控制台兼容（log₂ 等下标字符）
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_ROOT / "results"

# 排除占位假数据（sample_result / momentum_demo）与 samples/（篡改样本包）
EXCLUDE = {"sample_result.json", "momentum_demo.json"}


def _load(p: Path) -> dict:
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def collect() -> list[dict]:
    """汇总每个真实策略的 {strategy, gas_used, n_trades, block, hash}。"""
    rows = []
    for rpath in sorted(RESULTS_DIR.glob("*.json")):
        if rpath.name in EXCLUDE or rpath.name.endswith(".receipt.json"):
            continue
        summary = _load(rpath)
        receipt_path = rpath.with_suffix(".receipt.json")
        if not receipt_path.exists():
            continue  # 未上链的结果不进入 gas 实测
        rec = _load(receipt_path)
        rows.append({
            "strategy": summary.get("strategy", rpath.stem),
            "result_file": rpath.name,
            "gas_used": int(rec.get("gas_used", 0)),
            "n_trades": int(summary.get("metrics", {}).get("n_trades", 0)),
            "block": rec.get("block_number"),
            "hash": rec.get("hash"),
            "effective_gas_price_wei": rec.get("effective_gas_price_wei"),
            "cost_wei": rec.get("cost_wei"),
        })
    if not rows:
        print("未在 results/ 找到含回执的真实结果，无法实测 gas。", file=sys.stderr)
    return rows


def fmt(n: int) -> str:
    return f"{n:,}"


def render_markdown(rows: list[dict], baseline: str) -> str:
    by_name = {r["strategy"]: r for r in rows}
    if baseline not in by_name:
        baseline = rows[0]["strategy"]
    b = by_name[baseline]
    gas = b["gas_used"]
    n = b["n_trades"]
    per_trade_total = gas * n if n else 0
    # 上界：所有已锚定策略里最大的单笔 gas（不同的 metadata 长度会影响 calldata gas）
    gas_max = max(r["gas_used"] for r in rows)
    per_trade_upper = gas_max * n if n else 0

    lines = []
    lines.append("# E3 三点锚定方案对比（真实链上数据）\n")
    lines.append("> 生成方式：`python scripts/gas_compare.py`。gas 来自 Sepolia 真实回执，非估算。\n")
    lines.append("## 1. 实测单哈希锚定 gas\n")
    lines.append("| 策略 | 区块 | n_trades | gasUsed | 链上哈希 |")
    lines.append("|---|---|---:|---:|---|")
    for r in rows:
        lines.append(f"| {r['strategy']} | {r['block']} | {r['n_trades']} | "
                     f"{fmt(r['gas_used'])} | `{str(r['hash'])[:18]}…` |")
    lines.append("")
    lines.append(f"以 **{baseline}** 为基准：单哈希锚定实测 **{fmt(gas)} gas**（"
                 f"不同 metadata 长度使 calldata gas 有小幅差异，取实测值，max={fmt(gas_max)}）。\n")

    lines.append("## 2. 逐笔理论 gas（线性外推）\n")
    lines.append(f"逐笔上链 = 单笔锚定 gas × 成交笔数 = {fmt(gas)} × {n} = "
                 f"**{fmt(per_trade_total)} gas**"
                 + (f"（上界 {fmt(per_trade_upper)}）" if gas_max != gas else "") + "。\n")

    lines.append("## 3. 三点对比表\n")
    lines.append("| 方案 | 链上 gas | 审计粒度 | 链上存储 | 链下证明复杂度 |")
    lines.append("|---|---:|---|---|---|")
    lines.append(f"| 整份单哈希 | {fmt(gas)}（常数） | 只有整份对/错 | 1 slot | 无 |")
    lines.append(f"| 逐笔上链 | {fmt(per_trade_total)}（×{n}） | 逐笔可定位 | {n} slot | 无 |")
    lines.append(f"| **Merkle 根** | **{fmt(gas)}（常数）** | **逐笔可定位（proof）** | "
                 f"**1 slot（根）** | O(log₂{n}) ≈ {_log2_ceil(n)} 个兄弟哈希 |")
    lines.append("")
    lines.append("> 结论：Merkle 根以「单哈希的常数 gas」获得「逐笔可审计」粒度，"
                 "锚定成本与回测规模解耦，支配性地优于另外两种方案。\n")
    return "\n".join(lines)


def _log2_ceil(n: int) -> int:
    import math
    return max(0, math.ceil(math.log2(n))) if n else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--out", help="把对比表写入 Markdown 文件")
    ap.add_argument("--baseline", default="ma_crossover",
                    help="作为基准的真实策略（默认 ma_crossover）")
    args = ap.parse_args()

    rows = collect()
    if not rows:
        return 1
    md = render_markdown(rows, args.baseline)
    print(md)
    if args.out:
        out = Path(args.out)
        if not out.is_absolute():
            out = PROJECT_ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(f"[saved] {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
