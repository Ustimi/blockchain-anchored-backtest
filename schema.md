# Data Schema Specification (for Third-party Reproduction)

> Addresses TA feedback point 3: *Standardize data schema to support 3rd party backtesting tools*.
> This file documents the **input-side data format** of the backtest. Any third-party tool that reads data
> according to this schema and recomputes the hash per the v1.0 summary spec can independently reproduce the same result.

---

## 1. Market Data (Parquet)

`data/*.parquet`, Binance 1-minute bars. Fields:

| Field | Type | Description |
|---|---|---|
| `time` | timestamp | Bar time (minute granularity) |
| `symbol` | string | Trading pair (e.g. BTCUSDT) |
| `open` / `high` / `low` / `close` | double | OHLC prices |
| `volume` | double | Traded volume |

> Note: single-symbol files may carry an extra `id` (UUID) column, which is non-deterministic and can be ignored — reproduction depends only on time/symbol/OHLC.

---

## 2. Deterministic Trade Projection (`scripts/derive.py` → `trade_leaf`)

Backtest trades are first projected onto deterministic fields (**drop the `order_id` UUID, sort by `(time, symbol)`**) before hashing. Fields:

| Field | Type | Description |
|---|---|---|
| `time_ns` | int | Bar time in nanoseconds (integer) |
| `symbol` | string | Trading pair |
| `side` | string | `BUY` / `SELL` |
| `executed_price` | double | Fill price (rounded to 8 decimals) |
| `executed_qty` | double | Filled quantity (rounded to 8 decimals) |

> Each row `time_ns|symbol|side|price|qty` is also the leaf node of the E3 Merkle tree.

---

## 3. Result Summary Schema (v1.0)

See the "Backtest Result Summary Schema" section of the group README:
whitelist fields (`schema_version` / `engine` / `strategy` / `symbol` / `interval` / `data_range` / `params` / `metrics` / `trades_hash`) + `sort_keys` no-whitespace serialization + metrics rounded to 6 decimals + NaN/Inf rejected.

---

## 4. Reproduction Chain

1. Use `data/*.parquet` as input;
2. Generate each trade's canonical string via the Deterministic Trade Projection and compute `trades_hash`;
3. Assemble the summary per the v1.0 spec and compute SHA-256;
4. Compare with the hash recorded in `results/*.json` — a match means reproduction succeeded.

> Independent-implementation verification: see `scripts/reference_impl.py` (E5) — two independent implementations produce the same hash, proving this spec is a "spec", not a "code accident".
