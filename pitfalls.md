# D1 · Backtest Pitfalls Remarks (Methodology of Credibility)

> On-chain anchoring only proves "the result was not tampered with" — it does **not** prove "the backtest itself is credible".
> This table honestly discloses the methodological limitations of our own backtest, with an "identified → handled / disclosed" note for each.
> This is the deepest layer of credibility: **honesty**.

---

## 1. Identified & Fixed (this round)

| # | Pitfall | Problem | Fix | Before → After |
|---|---|---|---|---|
| 1 | `max_drawdown` semantic mismatch | Argo's `trade_result.max_drawdown` is actually "max single-trade loss", not portfolio drawdown | Recompute peak-to-trough portfolio drawdown from a reconstructed equity curve | ma: -0.000184 → **-0.001666** (~9×) |
| 2 | `trades_hash` not reproducible | `trades.parquet` contains `order_id` (UUID), which changes on every re-run | Hash a deterministic projection (drop UUID, sort by `(time, symbol)`) | hash changed every re-run → **reproducible** |
| 3 | Momentum `total_return` inflated capital | 5 symbols each record `initial_balance` = 1e6, summing to 5e6, but it is a single 1e6 account | Compute from equity-curve final value / true capital (1e6) | -5.5e-05 → **-0.000273** (~5×) |

> #3 is an extra bug found this round: the old `ingest.py` summed `initial_balance` across the 5 per-symbol stats,
> turning a 1M account into a 5M one and understating the momentum return by ~5×.

---

## 2. Honestly Disclosed (this round, no code change)

| # | Pitfall | Disclosure |
|---|---|---|
| 4 | Selection bias (universe) | The universe of BTC/ETH/SOL/BNB/ADA is the 5 largest coins — a **non-random sample**; conclusions do not generalize to long-tail / small-cap assets |

---

## 3. Verified (this round)

| # | Pitfall | Finding |
|---|---|---|
| 5 | Over-fitting (ad-hoc parameters) | Ran a 9-combo grid (fast ∈ {3,5,10} × slow ∈ {15,20,30}); total_return spans only ~0.11% with no isolated spike, and the default (5/20) is **not** the best combo → no cherry-picking. See `results/grid_ma_crossover.png`. |

---

## 4. Evidence Files

| File | Purpose |
|---|---|
| `scripts/derive.py` | Deterministic trade fingerprint + equity-curve reconstruction + true drawdown (the fix itself) |
| `scripts/ingest.py` | Fixed summary generation (calls derive + canonical) |
| `results/*.json` | Fixed summaries (correct metrics + new hashes) |
| `results/*_equity.csv` | Equity curve (evidence for drawdown / total return, plot-ready) |
| `scripts/reference_impl.py` | E5: independent reimplementation of the hash (proves the schema is a spec) |
| `results/samples/` | E1: tamper / noise sample pack (for C's demo) |

---

## 5. One-line Conclusion

**We don't just anchor the backtest result on-chain; we also honestly disclose 5 weaknesses of our own method — 3 fixed, 1 disclosed (selection bias), 1 verified via parameter grid (over-fitting). Honesty is itself the hardest part of credibility.**
