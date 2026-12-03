# -*- coding: utf-8 -*-
"""从 Argo 原始输出（trades.parquet + 行情）派生确定性的成交指纹与组合净值曲线。

这是 A 侧"可信回测结果"的核心层，解决 D1 里两个已识别的问题：

  1. trades_hash 不可复现 —— Argo 的 trades.parquet 含 order_id(UUID)，每次重跑都变。
     这里把成交投影到确定字段并排序，得到可复现指纹（对应实验 E2）。
  2. max_drawdown 语义错位 —— Argo 的 trade_result.max_drawdown 实为"最大单笔亏损"。
     这里从净值曲线算 peak-to-trough 组合最大回撤（对应 D1 第 1 项）。

另外，重建净值曲线顺带给出正确的组合最终净值（旧版动量把 5 个 symbol 的
initial_balance 求和，高估本金，见 ingest.py 的 total_return 修复）。

确定性规则（与 canonical.py 的白名单 / round 规则属同一套"标准化"设计）：
  - 逐笔投影只取 [时间, 标的, 方向, 成交价, 成交量]，剔除 UUID 与执行时间戳；
  - 按 (时间, 标的, 方向) 排序，保证行序确定；
  - 价格 / 数量 round 到 8 位、固定格式输出，避免浮点表示差异。
"""
from __future__ import annotations

import hashlib
from collections import defaultdict


def _ts_ns(ts):
    """pandas Timestamp → 纳秒整数（精确、可哈希、跨精度一致）。"""
    return int(ts.value)


def load_closes_by_time(parquet_path):
    """读行情文件 → {time_ns: {symbol: close}}。单币 / 多币通用。"""
    import pyarrow.parquet as pq

    df = pq.read_table(parquet_path).to_pandas()
    out = {}
    for _, r in df.iterrows():
        t = _ts_ns(r["time"])
        out.setdefault(t, {})[str(r["symbol"])] = float(r["close"])
    return out


def project_trades(trades_df):
    """成交明细 → 确定性逐笔投影 [(time_ns, symbol, side, price, qty), ...]（已排序）。"""
    rows = []
    for _, r in trades_df.iterrows():
        rows.append(
            (
                _ts_ns(r["timestamp"]),
                str(r["symbol"]),
                str(r["order_type"]).upper(),  # BUY / SELL
                round(float(r["executed_price"]), 8),
                round(float(r["executed_qty"]), 8),
            )
        )
    rows.sort(key=lambda x: (x[0], x[1], x[2]))
    return rows


def trade_leaf(row):
    """单笔交易的确定性字符串（同时是实验 E3 Merkle 树的叶子）。"""
    t_ns, sym, side, price, qty = row
    return f"{t_ns}|{sym}|{side}|{price:.8f}|{qty:.8f}"


def trades_fingerprint(trades_df):
    """确定性投影 → SHA-256（带 0x 前缀），可复现的 trades_hash。"""
    payload = "\n".join(trade_leaf(r) for r in project_trades(trades_df))
    return "0x" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_equity_curve(trades_df, closes_by_time, initial_capital, universe):
    """重建组合净值曲线：现金 + 持仓按市值逐 bar 标记。

    返回 dict:
      curve     [(time_ns, equity), ...] 按时间升序
      max_dd    全程最小 (equity - peak) / peak（负比率，真·组合最大回撤）
      final     最终净值（现金 + 持仓市值）
      n_trades  成交笔数
    """
    proj = project_trades(trades_df)
    trades_by_time = defaultdict(list)
    for row in proj:
        trades_by_time[row[0]].append(row)

    cash = float(initial_capital)
    pos = {sym: 0.0 for sym in universe}
    peak = None
    max_dd = 0.0
    curve = []

    for t in sorted(closes_by_time):
        # 1) 先成交（限价单成交价 = 该 bar 收盘价，入场无瞬时盈亏）
        for (_t, sym, side, price, qty) in trades_by_time.get(t, []):
            if side == "BUY":
                cash -= price * qty
                pos[sym] += qty
            else:  # SELL
                cash += price * qty
                pos[sym] -= qty
        # 2) 再按该 bar 收盘价标记持仓市值
        equity = cash
        for sym in universe:
            if pos.get(sym, 0.0) != 0.0:
                equity += pos[sym] * closes_by_time[t].get(sym, 0.0)
        if peak is None or equity > peak:
            peak = equity
        if peak and peak > 0:
            dd = (equity - peak) / peak
            if dd < max_dd:
                max_dd = dd
        curve.append((t, equity))

    return {
        "curve": curve,
        "max_dd": max_dd,
        "final": equity,
        "n_trades": len(proj),
    }
