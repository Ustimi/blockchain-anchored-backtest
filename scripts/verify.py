"""验证回测结果是否与链上锚定一致（篡改检测）。

用法（在项目根目录）:
    python scripts/verify.py results/sample_result.json            # 链上核对 exists(hash)
    python scripts/verify.py results/sample_result.json --offline  # 仅与本地回执比对（无需 RPC）

流程:
    读结果 JSON → 重算规范化哈希 → 合约 exists(hash) 核对
    → 一致 = 未篡改（并显示锚定区块号）；查无 = 被篡改

退出码: 0 = 验证通过 / 1 = 验证失败（方便脚本化演示）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from canonical import build_result_summary, hash_result, to_bytes32, validate_summary
# 注意：chain/web3 只在链上验证时按需导入，--offline 不依赖 web3（答辩/离线演示零依赖）

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_summary(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        summary = json.load(f)
    validate_summary(summary)
    return build_result_summary(**{k: summary[k] for k in (
        "engine", "strategy", "symbol", "interval",
        "data_range", "params", "metrics", "trades_hash",
    )})


def verify_on_chain(summary: dict) -> bool:
    """重算哈希 → 合约 exists(hash) 核对。"""
    from chain import get_contract, get_web3  # 延迟导入：离线验证无需 web3
    hash_b32 = to_bytes32(hash_result(summary))
    w3 = get_web3()
    contract = get_contract(w3)
    print(f"contract : {contract.address}")
    if contract.functions.exists(hash_b32).call():
        block = contract.functions.anchoredAt(hash_b32).call()
        print(f"hash 0x{hash_b32.hex()} exists on-chain, anchored at block {block}")
        return True
    print(f"hash 0x{hash_b32.hex()} NOT found on-chain")
    return False


def verify_offline(result_path: Path, summary: dict) -> bool:
    """与本地回执文件中的哈希比对（不依赖 RPC）。"""
    hash_hex = hash_result(summary)
    receipt_path = result_path.with_suffix(".receipt.json")
    if not receipt_path.exists():
        print(f"no local receipt at {receipt_path.name}; cannot verify offline")
        return False
    with open(receipt_path, encoding="utf-8") as f:
        record = json.load(f)
    if record["hash"] == "0x" + hash_hex:
        print(f"hash matches local receipt (tx {record['tx_hash'][:18]}...)")
        return True
    print(f"hash mismatch! local receipt has {record['hash']}")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="回测结果摘要 JSON")
    parser.add_argument("--offline", action="store_true", help="仅与本地回执比对")
    args = parser.parse_args()

    summary = load_summary(args.result)
    print(f"strategy : {summary['strategy']}  {summary['symbol']}-{summary['interval']}")
    print(f"sha256   : 0x{hash_result(summary)}")

    ok = verify_offline(args.result, summary) if args.offline else verify_on_chain(summary)
    print("verdict  : " + ("PASS (not tampered)" if ok else "FAIL (tampered / not anchored)"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
