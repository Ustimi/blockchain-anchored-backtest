# Blockchain-Anchored Verifiable Backtesting

**MSBD5017 (Introduction to Blockchain Technology) · Group 22 · Trade Track**

A framework that makes quantitative backtesting results **verifiable**: strategies run on the
[RxArgo](https://github.com/rxtech-lab/argo-trading) platform, every result is reduced to a
canonical summary, and a single SHA-256 hash is **minimally anchored** to the Sepolia testnet.
Anyone can recompute the hash and check the chain — a backtest claim becomes a publicly
checkable, tamper-evident record.

> **Trust boundary (stated honestly):** anchoring proves a result *existed at a block and was
> not changed since*. It does **not** prove the backtest was computed correctly — correctness is
> approached through openness: the full schema, parameters and artifacts are public, so anyone
> can re-run the computation and judge it independently. See `docs/threat-model.md`.

---

## Architecture

```
Argo strategies (Go → WASM)  →  Argo backtest engine
      →  raw results (trades / stats, parquet)
      →  canonical result summary (results/*.json, 9-field schema)
      →  canonical serialization → SHA-256 → bytes32
      →  Anchor contract: anchor(hash, metadata) on Sepolia
      →  verification: recompute hash → exists(hash) → PASS / FAIL
      →  Streamlit dashboard (comparison · anchoring · tamper demo · granularity · trust boundary)
```

**On-chain:** one 32-byte hash, its block number, and a short metadata label — never strategy
parameters or trade details. **Off-chain:** market data, WASM strategies, trade records, equity
curves and result summaries (this repository). The chain is a trust anchor, not a data store.

## Quick start

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt    # Windows
# macOS/Linux: .venv/bin/python -m pip install -r requirements.txt

cp .env.example .env    # PRIVATE_KEY needed only for anchoring; verification is key-free
```

Run the dashboard (metrics, Sharpe/drawdown comparison, one-click anchoring, tamper detection,
granularity analysis, trust boundary):

```bash
.venv/Scripts/python -m streamlit run app/dashboard.py
```

## Testing instructions

**Python self-tests (offline, no RPC or key needed):**

```bash
.venv/Scripts/python scripts/canonical.py      # canonical hashing rules
.venv/Scripts/python scripts/merkle.py         # Merkle tree + proofs
.venv/Scripts/python scripts/reference_impl.py # E5: independent re-implementation must match
```

**Anchor & verify (real Sepolia transactions):**

```bash
.venv/Scripts/python scripts/anchor.py results/ma_crossover.json --dry-run   # preview hash + gas
.venv/Scripts/python scripts/anchor.py results/ma_crossover.json             # real anchor
.venv/Scripts/python scripts/verify.py results/ma_crossover.json             # on-chain check
.venv/Scripts/python scripts/verify.py results/samples/ma_crossover/tamper_fast_period.json  # FAIL
```

**Smart contract — compile, deploy, tests:**

The contract is already deployed on Sepolia at `0x45c615F4C9Be8fBE203d7Ab20d02AF0Ac7d8Cd04`.
To compile/redeploy it yourself:

1. Open [Remix IDE](https://remix.ethereum.org), paste `smart-contracts/contracts/Anchor.sol`,
   compile with Solidity ≥ 0.8.20;
2. Deploy to Sepolia with a test wallet, then set `CONTRACT_ADDRESS` in `.env` to the new address.
   (No constructor arguments; the contract holds no funds and makes no external calls.)
3. Unit tests: `smart-contracts/test/Anchor.ts` covers the `Anchored` event, duplicate rejection
   (`Already anchored`), `exists()` and `metadataOf()` — runnable with Hardhat v3
   (`bun hardhat test test/Anchor.ts`; config files are not bundled in this repo).

## Smart contract

```solidity
anchor(bytes32 hash, string metadata)   // store hash → block number; rejects duplicates
exists(bytes32) → bool                  // verification entry point (view)
anchoredAt(bytes32) → uint256           // anchoring block (view)
metadataOf(bytes32) → string            // human-readable label (view)
event Anchored(bytes32 indexed hash, uint256 indexed blockNumber, string metadata)
```

## Result summary schema

A frozen, implementation-independent specification: `docs/schema-v1.0.md`. Nine whitelisted
fields (engine, strategy, symbol, interval, data_range, params, metrics, trades_hash);
canonical serialization (`sort_keys`, no spaces, metrics rounded to 6 decimals); SHA-256.
The `trades_hash` field (v1.1) is a deterministic projection of the trade record (UUIDs and
timestamps excluded), so the hash is reproducible across re-runs — and it doubles as the
Merkle leaf format.

## Experiments & evidence (all real on-chain / reproducible)

| Experiment | Point | Evidence |
|---|---|---|
| E1 Tamper detection | Credibility | 4/4 tampered variants FAIL, 2/2 benign edits PASS; verification needs no private key |
| E2 Reproducibility | Reproducibility | v1 hashes broke on re-runs (UUIDs); v1.1 deterministic projection fixed it; v1 anchors kept as history |
| E3 Anchoring granularity | Minimal anchoring | Single hash / per-trade / Merkle root compared with **measured** gas (`docs/gas-table.md`); a batch Merkle root is anchored on-chain (root `0xf8625049…` @ block 12267902) with verifiable per-record proofs |
| E4 Threat model | Trust boundary | 10-row threat table + ZK future-work analysis (`docs/threat-model.md`) |
| E5 Independent reproduction | Standardization | `scripts/reference_impl.py` re-derives identical hashes from the spec alone |
| D1 Backtest pitfalls | Methodology honesty | `pitfalls.md`: 3 fixed, 2 disclosed |

Real anchored results (receipts in `results/*.receipt.json`, verifiable on Etherscan):

| Strategy | n_trades | Total return | Max drawdown | Gas used | Block |
|---|---:|---:|---:|---:|---:|
| ma_crossover (BTCUSDT 1m) | 200 | -0.000926 | -0.001666 | 460,701 | 12262516 |
| momentum (5-coin universe 1m) | 171 | -0.000273 | -0.000981 | 240,051 | 12262517 |

Gas is measured from real transaction receipts: single-hash anchoring costs a constant
460,701 gas (upper bound); a Merkle root buys per-trade auditability at the same constant cost
(measured 239,931 for the batch root).

## Repository layout

```
├── smart-contracts/          # Anchor.sol + unit tests
├── contracts/abi.json        # deployed contract ABI
├── strategies/               # Argo Go/WASM strategies (ma_crossover, momentum)
├── scripts/                  # canonical / anchor / verify / ingest / derive /
│                             # reference_impl / merkle / granular / gas_compare
├── app/dashboard.py          # Streamlit dashboard (3 tabs)
├── docs/                     # schema spec, threat model, gas table
├── results/                  # result summaries, receipts, samples, Merkle bundle
└── pitfalls.md               # backtest methodology caveats (D1)
```

## Team & contributions

| Member | Primary work |
|---|---|
| **A** | Argo strategies (Go/WASM), backtests & real results, deterministic trade projection (E2), independent reference implementation (E5), backtest pitfalls (D1) |
| **B** | Smart contract + Sepolia deployment, gas measurement & three-point granularity comparison, Merkle tree & proofs (E3) |
| **C** | Canonical schema & hashing rules, anchoring/verification bridge, tamper-detection demo (E1), threat model & ZK analysis (E4), Streamlit dashboard, documentation integration |

## Acknowledgements

Built on the [RxArgo](https://github.com/rxtech-lab/argo-trading) trading-strategy framework
(RxTech Lab, HKUST). This is a course project for MSBD5017 — testnet-only, no real funds.
