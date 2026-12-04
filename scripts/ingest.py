# -*- coding: utf-8 -*-
"""从 Argo 回测结果目录生成「回测结果摘要 JSON」（v1.0 schema，A↔C 接口）——修复版。

用法（在项目根目录）:
    python scripts/ingest.py                          # 原流程：两个策略 → results/*.json（不变）
    python scripts/ingest.py --grid --strategy ma_crossover   # 过拟合网格：结果写进 results/grid/，不覆盖主结果
    python scripts/ingest.py --strategy momentum      # 只跑指定策略

--grid 模式说明（D1「过拟合」证据采集）:
  每次先用 backtest.exe 以某组参数跑一次回测，再跑本脚本 --grid。
  本脚本会读取最新一次回测的参数，拼成文件名（如 ma_crossover_f5_s20.json），
  写进 results/grid/，从而保证多组参数各自一个文件、互不覆盖、也不碰主结果。

流程:
  1. 读 Argo 跑出来的 stats.yaml + trades.parquet + 行情 parquet
  2. derive.py 重建净值曲线，算真·组合最大回撤与最终净值
  3. derive.py 对成交做确定性投影，得到可复现的 trades_hash
  4. 按 v1.0 schema 构造摘要，调 canonical.py 生成规范对象并哈希
  5. 写出摘要 JSON（+ 净值曲线 CSV，仅非 grid 模式），打印哈希

与旧版的三处关键修复（对应 D1 注意事项表，详见 derive.py 顶注）:
  1. trades_hash  —— 旧版哈希整份 parquet（含 UUID），不可复现 → 改为确定性投影哈希。
  2. max_drawdown —— 旧版误用 Argo 的"最大单笔亏损" → 改为净值曲线 peak-to-trough 回撤。
  3. total_return —— 旧版动量把 5 个 symbol 的 initial_balance 求和(500 万)高估本金
                    → 改为净值曲线末值 / 真实初始本金。
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys

import pyarrow.parquet as pq
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))  # .../proj/scripts
PROJECT_ROOT = os.path.dirname(HERE)               # .../proj
sys.path.insert(0, HERE)

import canonical  # 与 C 侧共享的规范化哈希规则（副本，必须与 scripts/canonical.py 一致）
import derive

ENGINE = "argo-trading"
INTERVAL = "1m"
DATA_RANGE = {"start": "2026-11-01", "end": "2026-11-03"}

ARGO_RESULTS = os.path.join(PROJECT_ROOT, "argo", "results")
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
OUT_DIR = os.path.join(PROJECT_ROOT, "results")
GRID_DIR = os.path.join(OUT_DIR, "grid")


def _latest(*patterns):
    files = []
    for p in patterns:
        files.extend(glob.glob(p, recursive=True))
    if not files:
        raise FileNotFoundError(f"no files match: {patterns}")
    return max(files, key=os.path.getmtime)


def _read_stats(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _read_trades(path):
    return pq.read_table(path).to_pandas()


def _write_summary(summary, out_path):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False, sort_keys=True)
    return canonical.hash_result(summary)


def _write_equity_curve(curve, out_path):
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time_ns", "equity"])
        w.writerows(curve)


def _grid_filename(strategy, params):
    """根据策略参数拼出 grid 文件名（每组合一个文件，避免覆盖）。"""
    if strategy == "ma_crossover":
        return f"ma_crossover_f{params['fast_period']}_s{params['slow_period']}.json"
    if strategy == "momentum":
        return f"momentum_lb{params['lookback']}_top{params['top_n']}_rb{params['rebalance']}.json"
    return f"{strategy}.json"


def ingest_ma_crossover(grid=False):
    stats_path = _latest(os.path.join(ARGO_RESULTS, "*", "ma_crossover", "*", "stats.yaml"))
    trades_path = _latest(os.path.join(ARGO_RESULTS, "*", "ma_crossover", "*", "state.db", "trades.parquet"))
    data_path = glob.glob(os.path.join(DATA_DIR, "BTCUSDT_*.parquet"))[0]

    stats = _read_stats(stats_path)[0]
    trades = _read_trades(trades_path)
    closes = derive.load_closes_by_time(data_path)
    universe = [stats["symbol"]]
    init_cap = int(float(stats["backtest_config"]["initial_capital"]))

    eq = derive.build_equity_curve(trades, closes, init_cap, universe)

    sc = stats["strategy_config"]
    params = {
        "fast_period": sc.get("fastPeriod"),
        "slow_period": sc.get("slowPeriod"),
        "quantity": sc.get("quantity"),
        "initial_capital": init_cap,
    }
    metrics = {
        "total_return": eq["final"] / init_cap - 1.0,
        "sharpe_ratio": float(stats["trade_result"]["sharpe_ratio"]),
        "max_drawdown": eq["max_dd"],
        "n_trades": int(eq["n_trades"]),
        "win_rate": float(stats["trade_result"]["win_rate"]),
    }
    summary = canonical.build_result_summary(
        engine=ENGINE, strategy="ma_crossover", symbol=stats["symbol"],
        interval=INTERVAL, data_range=DATA_RANGE,
        params=params, metrics=metrics,
        trades_hash=derive.trades_fingerprint(trades),
    )

    if grid:
        # 网格模式：写进 results/grid/，文件名带参数；不写净值曲线 CSV（热力图只需 metrics）
        h = _write_summary(summary, os.path.join(GRID_DIR, _grid_filename("ma_crossover", params)))
    else:
        h = _write_summary(summary, os.path.join(OUT_DIR, "ma_crossover.json"))
        _write_equity_curve(eq["curve"], os.path.join(OUT_DIR, "ma_crossover_equity.csv"))
    return h, summary, eq


def ingest_momentum(grid=False):
    stats_path = _latest(os.path.join(ARGO_RESULTS, "*", "momentum", "*", "stats.yaml"))
    trades_path = _latest(os.path.join(ARGO_RESULTS, "*", "momentum", "*", "state.db", "trades.parquet"))
    data_path = os.path.join(DATA_DIR, "universe.parquet")

    stats_list = _read_stats(stats_path)
    trades = _read_trades(trades_path)
    closes = derive.load_closes_by_time(data_path)

    sc = stats_list[0]["strategy_config"]
    universe = list(sc["universe"])
    init_cap = int(float(stats_list[0]["backtest_config"]["initial_capital"]))

    eq = derive.build_equity_curve(trades, closes, init_cap, universe)

    params = {
        "lookback": sc.get("lookback"),
        "top_n": sc.get("topN"),
        "rebalance": sc.get("rebalance"),
        "quantity": sc.get("quantity"),
        "universe": universe,
        "initial_capital": init_cap,
    }
    # 赢 / 输笔数：5 个 symbol 各自记一份，求和得到组合层面的成交级胜率
    wins = sum(s["trade_result"]["number_of_winning_trades"] for s in stats_list)
    losses = sum(s["trade_result"]["number_of_losing_trades"] for s in stats_list)
    win_rate = wins / (wins + losses) if (wins + losses) else 0.0
    metrics = {
        "total_return": eq["final"] / init_cap - 1.0,
        "sharpe_ratio": sum(float(s["trade_result"]["sharpe_ratio"]) for s in stats_list) / len(stats_list),
        "max_drawdown": eq["max_dd"],
        "n_trades": int(eq["n_trades"]),
        "win_rate": win_rate,
    }
    summary = canonical.build_result_summary(
        engine=ENGINE, strategy="momentum", symbol="universe",
        interval=INTERVAL, data_range=DATA_RANGE,
        params=params, metrics=metrics,
        trades_hash=derive.trades_fingerprint(trades),
    )

    if grid:
        h = _write_summary(summary, os.path.join(GRID_DIR, _grid_filename("momentum", params)))
    else:
        h = _write_summary(summary, os.path.join(OUT_DIR, "momentum.json"))
        _write_equity_curve(eq["curve"], os.path.join(OUT_DIR, "momentum_equity.csv"))
    return h, summary, eq


def main():
    parser = argparse.ArgumentParser(description="从 Argo 回测结果生成摘要 JSON（v1.0 schema）")
    parser.add_argument("--grid", action="store_true",
                        help="grid 模式：结果写进 results/grid/，文件名带参数，不覆盖主结果")
    parser.add_argument("--strategy", choices=["ma_crossover", "momentum"], default=None,
                        help="只跑指定策略（grid 模式建议指定）")
    args = parser.parse_args()

    strategies = {
        "ma_crossover": ingest_ma_crossover,
        "momentum": ingest_momentum,
    }
    names = [args.strategy] if args.strategy else list(strategies)

    os.makedirs(GRID_DIR if args.grid else OUT_DIR, exist_ok=True)

    for name in names:
        h, summary, eq = strategies[name](grid=args.grid)
        m = summary["metrics"]
        out = _grid_filename(name, summary["params"]) if args.grid else f"{name}.json"
        loc = f"results/grid/{out}" if args.grid else f"results/{out}"
        print(f"[{name}] 已生成 {loc}")
        print(f"   哈希     : {h}")
        print(f"   总收益   : {m['total_return']:.6f}   最大回撤: {m['max_drawdown']:.6f}")
        print(f"   成交/胜率: {m['n_trades']} / {m['win_rate']:.6f}   最终净值: {eq['final']:.2f}")
        print()


if __name__ == "__main__":
    main()
