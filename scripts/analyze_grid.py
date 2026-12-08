# -*- coding: utf-8 -*-
"""过拟合网格结果分析：读 results/grid/*.json，输出汇总表 + 热力图。

用法:
    python scripts/analyze_grid.py --strategy ma_crossover
    python scripts/analyze_grid.py --strategy ma_crossover --out results/grid_heatmap.png

作用（D1 第 4 项「过拟合」的证据）:
  把不同参数组合的 total_return / max_drawdown 画成热力图，
  若指标随参数平滑变化、无突兀的"爆点"，即说明结果不是 cherry-pick（过拟合风险低）。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GRID_DIR = os.path.join(PROJECT_ROOT, "results", "grid")


def load_grid(strategy):
    files = sorted(glob.glob(os.path.join(GRID_DIR, f"{strategy}_*.json")))
    rows = []
    for f in files:
        d = json.load(open(f, encoding="utf-8"))
        rows.append((d["params"], d["metrics"]))
    return rows


def _label(strategy, params):
    if strategy == "ma_crossover":
        return f"fast={params['fast_period']}, slow={params['slow_period']}"
    return f"lookback={params['lookback']}, topN={params['top_n']}, rb={params['rebalance']}"


def print_table(strategy, rows):
    print(f"\n===== {strategy} 参数网格汇总 =====")
    print(f"{'参数':<34}{'total_return':>14}{'max_drawdown':>14}{'n_trades':>10}{'win_rate':>10}")
    for p, m in rows:
        print(f"{_label(strategy, p):<34}{m['total_return']:>14.6f}{m['max_drawdown']:>14.6f}"
              f"{m['n_trades']:>10}{m['win_rate']:>10.4f}")
    # 平滑性粗判：total_return 的极差
    tr = [m["total_return"] for _, m in rows]
    print(f"\n总收益范围: {min(tr):.6f} ~ {max(tr):.6f}（极差 {max(tr)-min(tr):.6f}）")
    return tr


def heatmap(strategy, rows, out_png):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    if strategy == "ma_crossover":
        fasts = sorted({p["fast_period"] for p, _ in rows})
        slows = sorted({p["slow_period"] for p, _ in rows})
        tr = np.full((len(fasts), len(slows)), np.nan)
        dd = np.full((len(fasts), len(slows)), np.nan)
        for p, m in rows:
            i = fasts.index(p["fast_period"])
            j = slows.index(p["slow_period"])
            tr[i, j] = m["total_return"]
            dd[i, j] = m["max_drawdown"]

        fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
        for ax, data, title in [(axes[0], tr, "total_return"),
                                (axes[1], dd, "max_drawdown")]:
            im = ax.imshow(data, cmap="RdYlGn", aspect="auto")
            ax.set_xticks(range(len(slows)))
            ax.set_xticklabels([f"s={s}" for s in slows])
            ax.set_yticks(range(len(fasts)))
            ax.set_yticklabels([f"f={f}" for f in fasts])
            ax.set_title(title)
            ax.set_xlabel("slow_period")
            ax.set_ylabel("fast_period")
            for i in range(len(fasts)):
                for j in range(len(slows)):
                    if not np.isnan(data[i, j]):
                        ax.text(j, i, f"{data[i, j]:.4f}", ha="center", va="center",
                                fontsize=8, color="black")
            fig.colorbar(im, ax=ax, shrink=0.8)
        fig.suptitle(f"ma_crossover parameter sensitivity ({len(rows)} combos)", fontsize=12)
        fig.tight_layout()
        fig.savefig(out_png, dpi=120, bbox_inches="tight")
        print(f"\n热力图已保存: {out_png}")

        # 结论
        tr_vals = tr[~np.isnan(tr)]
        spread = float(np.nanmax(tr_vals) - np.nanmin(tr_vals))
        print(f"\n===== 过拟合判断 =====")
        print(f"total_return 跨参数极差: {spread:.6f}")
        if spread < 0.001:
            print("→ 各参数组合收益都接近 0（本就在零附近震荡），对参数不敏感，无明显 cherry-pick 迹象。")
        else:
            print("→ 收益随参数有一定波动，需看热力图是否有孤立爆点；若无孤立极值，仍是平滑变化。")
    else:
        # momentum：一维（lookback）
        lbs = sorted({p["lookback"] for p, _ in rows})
        tr = [next(m["total_return"] for p, m in rows if p["lookback"] == lb) for lb in lbs]
        dd = [next(m["max_drawdown"] for p, m in rows if p["lookback"] == lb) for lb in lbs]
        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.plot(lbs, tr, "o-", label="total_return")
        ax.set_xlabel("lookback")
        ax.set_ylabel("total_return")
        ax.set_title("momentum parameter sensitivity")
        fig.tight_layout()
        fig.savefig(out_png, dpi=120, bbox_inches="tight")
        print(f"\n图已保存: {out_png}")


def main():
    parser = argparse.ArgumentParser(description="过拟合网格结果分析")
    parser.add_argument("--strategy", choices=["ma_crossover", "momentum"], default="ma_crossover")
    parser.add_argument("--out", default=None, help="热力图输出路径（默认 results/grid_<strategy>.png）")
    args = parser.parse_args()

    rows = load_grid(args.strategy)
    if not rows:
        print(f"results/grid/ 下没有 {args.strategy} 的结果，先跑 scripts/grid.py。")
        return

    tr = print_table(args.strategy, rows)
    out_png = args.out or os.path.join(PROJECT_ROOT, "results", f"grid_{args.strategy}.png")
    heatmap(args.strategy, rows, out_png)


if __name__ == "__main__":
    main()
