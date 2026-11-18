"""把一次回测的结果摘要锚定上链。

用法（在项目根目录）:
    python scripts/anchor.py results/sample_result.json
    python scripts/anchor.py results/sample_result.json --metadata "ma_crossover BTCUSDT-1h"
    python scripts/anchor.py results/sample_result.json --force   # 已上链也重复锚定
    python scripts/anchor.py results/sample_result.json --dry-run # 只算哈希+估gas，不发交易

流程:
    读结果 JSON → 校验 schema → 规范化哈希(bytes32)
    → 调合约 anchor(hash, metadata) → 等待回执
    → 打印 tx hash / gasUsed / 费用 → 回执存 results/<名>.receipt.json
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

from canonical import build_result_summary, hash_result, to_bytes32, validate_summary
from chain import get_account, get_contract, get_web3

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_ROOT / "results"


def load_summary(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        summary = json.load(f)
    validate_summary(summary)
    return summary


def default_metadata(summary: dict) -> str:
    """人可读的链上 metadata：策略名 + 标的/周期 + 日期（B 约定的格式）。"""
    today = datetime.date.today().isoformat()
    return f"{summary['strategy']} {summary['symbol']}-{summary['interval']} {today}"


def estimate_gas(contract, account, hash_b32: bytes, metadata: str) -> int:
    try:
        gas = contract.functions.anchor(hash_b32, metadata).estimate_gas(
            {"from": account.address}
        )
        return int(gas * 1.2)  # 留 20% 余量
    except Exception:
        return 100_000  # 估计失败时给一个保守上限


def send_anchor(w3, contract, account, hash_b32: bytes, metadata: str):
    """构造并发送 anchor 交易（EIP-1559 费用），返回回执。"""
    tx = contract.functions.anchor(hash_b32, metadata).build_transaction(
        {
            "from": account.address,
            "nonce": w3.eth.get_transaction_count(account.address),
            "gas": estimate_gas(contract, account, hash_b32, metadata),
            "maxFeePerGas": w3.eth.gas_price * 2,  # Sepolia 上 gas_price 与 EIP-1559 兼容
            "maxPriorityFeePerGas": w3.eth.max_priority_fee,
        }
    )
    signed = account.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    print(f"transaction sent: {tx_hash.hex()}")
    return w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)


def save_receipt(result_path: Path, summary: dict, hash_hex: str, receipt: dict, metadata: str) -> Path:
    """本地保存回执（含 gas 数据，供报告与离线验证用）。"""
    gas_used = receipt["gasUsed"]
    gas_price = receipt.get("effectiveGasPrice", 0)
    cost_wei = gas_used * gas_price
    record = {
        "result_file": result_path.name,
        "hash": "0x" + hash_hex,
        "metadata": metadata,
        "tx_hash": receipt["transactionHash"].hex(),
        "block_number": receipt["blockNumber"],
        "gas_used": gas_used,
        "effective_gas_price_wei": gas_price,
        "cost_wei": cost_wei,
        "status": receipt["status"],
    }
    receipt_path = result_path.with_suffix(".receipt.json")
    with open(receipt_path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)
    return receipt_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="回测结果摘要 JSON（schema 见 canonical.py）")
    parser.add_argument("--metadata", help="链上 metadata（默认 策略名+标的/周期+日期）")
    parser.add_argument("--force", action="store_true", help="已上链也重复锚定")
    parser.add_argument("--dry-run", action="store_true", help="只计算哈希与估 gas，不发交易")
    args = parser.parse_args()

    summary = load_summary(args.result)
    # 从原始字段重建规范化摘要，保证 hash 与白名单规则一致
    summary = build_result_summary(**{k: summary[k] for k in (
        "engine", "strategy", "symbol", "interval",
        "data_range", "params", "metrics", "trades_hash",
    )})
    hash_hex = hash_result(summary)
    hash_b32 = to_bytes32(hash_hex)
    metadata = args.metadata or default_metadata(summary)
    print(f"strategy : {summary['strategy']}  {summary['symbol']}-{summary['interval']}")
    print(f"sha256   : 0x{hash_hex}")
    print(f"metadata : {metadata}")

    w3 = get_web3()
    contract = get_contract(w3)
    print(f"contract : {contract.address}  (chain_id={w3.eth.chain_id})")

    if args.dry_run:
        try:
            account = get_account(w3)
            gas = estimate_gas(contract, account, hash_b32, metadata)
            print(f"[dry-run] estimated gas: {gas}")
        except RuntimeError as e:
            print(f"[dry-run] {e} (skipping gas estimate)")
        print("[dry-run] no transaction sent")
        return 0

    # 最小锚定：同一哈希只上一次链，除非 --force
    if contract.functions.exists(hash_b32).call() and not args.force:
        print("hash already anchored on-chain (use --force to re-anchor)")
        return 0

    account = get_account(w3)
    receipt = send_anchor(w3, contract, account, hash_b32, metadata)
    if receipt["status"] != 1:
        print("transaction reverted!", file=sys.stderr)
        return 1

    receipt_path = save_receipt(args.result, summary, hash_hex, receipt, metadata)
    print(f"anchored  : block {receipt['blockNumber']}")
    print(f"gas used  : {receipt['gasUsed']}")
    print(f"receipt   : {receipt_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
