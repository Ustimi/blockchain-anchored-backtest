# -*- coding: utf-8 -*-
"""过拟合参数网格编排（D1 第 4 项「过拟合」的证据采集）。

对一组参数组合，逐个执行：
  1. 把参数写成策略配置（JSON 存进 config/strategy/<strategy>.yaml）
  2. 跑 backtest.exe（Argo 引擎）→ 产生一个新的 argo/results/<时间戳>/ 目录
  3. 跑 scripts/ingest.py --grid --strategy <strategy>
     → 结果写进 results/grid/<strategy>_<参数>.json，不碰主结果

跑完用 summarize() 把 results/grid/*.json 汇总成一张"参数 → 指标"表，
证明结果随参数平滑变化、不是 cherry-pick。

用法（在项目根目录）:
    python scripts/grid.py --dry-run                  # 只打印命令，不真的跑（先这样核对路径）
    python scripts/grid.py                            # 真的跑默认网格（ma_crossover 3×3）
    python scripts/grid.py --strategy momentum

注意：下方 CONFIG 里的路径是按本仓库布局推断的，跑之前务必用 --dry-run 核对，
    尤其是 BACKTEST_EXE 与 WASM 的实际位置（Windows 上 backtest.exe 在 argo/ 目录下）。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # .../proj

# ===== CONFIG（按你本机调整）=====
ARGO_DIR = os.path.join(PROJECT_ROOT, "argo")
BACKTEST_EXE = os.path.join(ARGO_DIR, "backtest.exe")
ENGINE_CFG = os.path.join(ARGO_DIR, "config", "backtest-engine-v1-config.yaml")
STRATEGY_CFG_DIR = os.path.join(ARGO_DIR, "config", "strategy")
WASM = {
    "ma_crossover": os.path.join(ARGO_DIR, "ma_crossover.wasm"),
    "momentum": os.path.join(ARGO_DIR, "momentum.wasm"),
}
# -data 相对于 argo/ 目录（backtest 从 argo 目录运行）
DATA = {
    "ma_crossover": "data/BTCUSDT_2026-11-01_2026-11-03_1_minute.parquet",
    "momentum": "data/universe.parquet",
}
INGEST = [sys.executable, os.path.join(PROJECT_ROOT, "scripts", "ingest.py")]

# 默认网格（ma_crossover 的 fast 必须 < slow；momentum 只扫 lookback）
GRID = {
    "ma_crossover": [
        {"fastPeriod": f, "slowPeriod": s, "quantity": 1.0}
        for f in (3, 5, 10)
        for s in (15, 20, 30)
        if f < s
    ],
    "momentum": [
        {"universe": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "ADAUSDT"],
         "lookback": lb, "topN": 2, "rebalance": 30, "quantity": 1.0}
        for lb in (30, 60, 90)
    ],
}

# 收尾保护：网格跑完后把策略配置恢复成 canonical（默认）参数
CANONICAL = {
    "ma_crossover": {"fastPeriod": 5, "slowPeriod": 20, "quantity": 1.0},
    "momentum": {
        "universe": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "ADAUSDT"],
        "lookback": 60, "topN": 2, "rebalance": 30, "quantity": 1.0,
    },
}


def write_strategy_config(strategy, params):
    """把参数写成策略配置（Argo 读的是单行 JSON，文件后缀 .yaml 只是惯例）。"""
    os.makedirs(STRATEGY_CFG_DIR, exist_ok=True)
    path = os.path.join(STRATEGY_CFG_DIR, f"{strategy}.yaml")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(params, f)  # 单行 JSON，和 momentum.yaml 现状一致
    return path


def run_backtest(strategy, dry_run):
    cfg = os.path.join(STRATEGY_CFG_DIR, f"{strategy}.yaml")
    cmd = [
        BACKTEST_EXE,
        "-strategy-wasm", WASM[strategy],
        "-config", ENGINE_CFG,
        "-data", DATA[strategy],
        "-strategy-config", cfg,
        "-results", "results",
    ]
    print(f"  $ (cd argo && {os.path.basename(BACKTEST_EXE)} " + " ".join(cmd[1:]) + ")")
    if dry_run:
        return
    subprocess.run(cmd, cwd=ARGO_DIR, check=True)


def run_ingest(strategy, dry_run):
    cmd = INGEST + ["--grid", "--strategy", strategy]
    print(f"  $ {' '.join(cmd)}")
    if dry_run:
        return
    subprocess.run(cmd, cwd=PROJECT_ROOT, check=True)


def summarize(strategy):
    grid_dir = os.path.join(PROJECT_ROOT, "results", "grid")
    files = sorted(glob.glob(os.path.join(grid_dir, f"{strategy}_*.json")))
    if not files:
        print("  （results/grid/ 下还没有结果，先跑几组）")
        return
    print(f"\n===== 网格结果汇总：{strategy} =====")
    print(f"{'文件':<40}{'total_return':>14}{'max_drawdown':>14}{'n_trades':>10}{'win_rate':>10}")
    for f in files:
        d = json.load(open(f, encoding="utf-8"))
        m = d["metrics"]
        print(f"{os.path.basename(f):<40}{m['total_return']:>14.6f}{m['max_drawdown']:>14.6f}"
              f"{m['n_trades']:>10}{m['win_rate']:>10.4f}")


def main():
    parser = argparse.ArgumentParser(description="过拟合参数网格编排")
    parser.add_argument("--strategy", choices=["ma_crossover", "momentum"], default="ma_crossover")
    parser.add_argument("--dry-run", action="store_true", help="只打印命令，不执行")
    args = parser.parse_args()

    combos = GRID[args.strategy]
    print(f"策略: {args.strategy}，共 {len(combos)} 组参数")
    for i, params in enumerate(combos, 1):
        print(f"\n[{i}/{len(combos)}] params = {params}")
        if not args.dry_run:
            write_strategy_config(args.strategy, params)
        run_backtest(args.strategy, dry_run=args.dry_run)
        run_ingest(args.strategy, dry_run=args.dry_run)

    if not args.dry_run:
        # 收尾保护：恢复 canonical 参数，避免下次普通回测误用网格参数
        write_strategy_config(args.strategy, CANONICAL[args.strategy])
        summarize(args.strategy)
        print("\n===== 收尾保护 =====")
        print(f"已将策略配置恢复为 canonical 参数：{CANONICAL[args.strategy]}")
        print("提醒：canonical 的 results/*.json 已提交 git，请勿再用普通 `python scripts/ingest.py` 重跑（会读到最新网格结果）。")
    else:
        print("\n（--dry-run 模式，未实际执行；核对命令无误后去掉 --dry-run 再跑）")


if __name__ == "__main__":
    main()
