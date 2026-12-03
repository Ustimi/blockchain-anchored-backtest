# -*- coding: utf-8 -*-
"""粒度选择与三点对比（老师反馈 #1 / 实验 E3）。

三种锚定粒度，链上永远只写一个 bytes32：
  single     : 单个结果摘要直接哈希上链（= 原 anchor.py，最低 gas，整份对/错）
  batch      : 多个结果摘要建 Merkle 树，只上链 root（一次锚定一批，逐份可 proof）
  per-trade  : 逐笔成交投影建 Merkle 树，只上链 root（逐笔可审计，最高粒度）

用法：
    # 离线（无需 RPC / 无需私钥）——默认，适合演示与出对比表
    python scripts/granular.py batch results/ma_crossover.json results/momentum.json
    python scripts/granular.py per-trade results/ma_crossover.json --trades <trades.parquet>

    # 真实上链（需 RPC + 私钥，只上链 root）
    python scripts/granular.py batch results/ma_crossover.json results/momentum.json --anchor

    # 验证某条记录的 proof
    python scripts/granular.py prove <bundle.json> <index>

产物 bundle JSON 保存 root、记录、每条 proof，可离线复验。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 平级导入（脚本同目录运行）
from canonical import build_result_summary, canonicalize, hash_result
from merkle import build_tree, generate_proof, root_to_hex, verify_proof, hex_to_root

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_summary(path: Path) -> dict:
    s = json.load(open(path, encoding="utf-8"))
    return build_result_summary(**{k: s[k] for k in (
        "engine", "strategy", "symbol", "interval",
        "data_range", "params", "metrics", "trades_hash",
    )})


def _leaf_of_summary(s: dict) -> bytes:
    """batch 模式的叶子：摘要的规范哈希字节。"""
    return bytes.fromhex(hash_result(s))


def _leaf_encoder_bytes(b: bytes):
    """叶子已是字节，直接返回（不再 canonicalize）。"""
    return b


def do_single(paths, out, anchor):
    s = _load_summary(Path(paths[0]))
    h = hash_result(s)
    bundle = {"mode": "single", "leaf_count": 1, "root": "0x" + h,
              "records": [s], "proofs": [[]], "strategy": s["strategy"]}
    print(f"[single] root = 0x{h}")
    _maybe_anchor(bundle, anchor)
    _save(bundle, out)
    return bundle


def do_batch(paths, out, anchor):
    summaries = [_load_summary(Path(p)) for p in paths]
    leaves = [_leaf_of_summary(s) for s in summaries]
    root, _ = build_tree(leaves, encoder=_leaf_encoder_bytes)
    proofs = [generate_proof(leaves, i, encoder=_leaf_encoder_bytes) for i in range(len(leaves))]
    proof_hex = [[{"hash": sb.hex(), "is_left": il} for sb, il in pr] for pr in proofs]
    bundle = {"mode": "batch", "leaf_count": len(leaves), "root": root_to_hex(root),
              "records": summaries, "proofs": proof_hex,
              "strategies": [s["strategy"] for s in summaries]}
    print(f"[batch] {len(leaves)} records -> root = {root_to_hex(root)}")
    for i, s in enumerate(summaries):
        ok = verify_proof(leaves[i], root, proofs[i], encoder=_leaf_encoder_bytes)
        print(f"  proof[{i}] {s['strategy']}: {'PASS' if ok else 'FAIL'}")
    _maybe_anchor(bundle, anchor)
    _save(bundle, out)
    return bundle


def do_per_trade(trades_path, out, anchor, summary_path=None):
    """逐笔模式：从 trades.parquet 用 derive.project_trades 的投影做叶子。"""
    try:
        import pyarrow.parquet as pq
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import derive
    except ImportError as e:
        print(f"[per-trade] 需要 pyarrow（pip install pyarrow）: {e}", file=sys.stderr)
        return None
    df = pq.read_table(trades_path).to_pandas()
    rows = derive.project_trades(df)  # 与 E2 同口径的确定性投影
    leaves = [f"{t_ns}|{sym}|{side}|{price:.8f}|{qty:.8f}" for (t_ns, sym, side, price, qty) in rows]
    root, _ = build_tree(leaves)
    proofs = [generate_proof(leaves, i) for i in range(len(leaves))]
    proof_hex = [[{"hash": sb.hex(), "is_left": il} for sb, il in pr] for pr in proofs]
    bundle = {"mode": "per-trade", "leaf_count": len(leaves), "root": root_to_hex(root),
              "records": leaves[:20],  # 仅存前 20 笔作样例，完整 proof 仍可逐笔生成
              "proofs": proof_hex[:20], "trades_file": str(trades_path)}
    print(f"[per-trade] {len(leaves)} trades -> root = {root_to_hex(root)}")
    for i in [0, len(leaves) // 2, len(leaves) - 1]:
        ok = verify_proof(leaves[i], root, proofs[i])
        print(f"  proof[{i}]: {'PASS' if ok else 'FAIL'}")
    # 篡改检测
    bad = verify_proof(leaves[0].replace("BUY", "SELL"), root, proofs[0])
    print(f"  tampered trade 0: {'FAIL (correct)' if not bad else 'PASS (WRONG!)'}")
    _maybe_anchor(bundle, anchor)
    _save(bundle, out)
    return bundle


def _maybe_anchor(bundle, anchor):
    if not anchor:
        print("[dry-run] no transaction sent")
        return
    try:
        from chain import get_contract, get_web3, get_account
        from anchor import send_anchor, save_receipt, estimate_gas
        b32 = hex_to_root(bundle["root"])
        metadata = f"merkle-{bundle['mode']} {bundle['leaf_count']} leaves"
        w3, c = get_web3(), get_contract(w3)
        if anchor == "dry-run":
            acct = get_account(w3)
            print(f"[dry-run] estimated gas: {estimate_gas(c, acct, b32, metadata)}")
        else:
            acct = get_account(w3)
            rec = send_anchor(w3, c, acct, b32, metadata)
            print(f"[anchor] block {rec['blockNumber']} gasUsed {rec['gasUsed']}")
    except Exception as e:
        print(f"[anchor] skipped/failed: {e}")


def _save(bundle, out):
    if out:
        Path(out).write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"saved  : {out}")


def do_prove(bundle_path, index):
    b = json.load(open(bundle_path, encoding="utf-8"))
    root = hex_to_root(b["root"])
    pr = [(bytes.fromhex(x["hash"]), x["is_left"]) for x in b["proofs"][index]]
    rec = b["records"][index]
    # 按模式还原叶子
    if b["mode"] == "batch":
        leaf = _leaf_of_summary(rec)
        ok = verify_proof(leaf, root, pr, encoder=_leaf_encoder_bytes)
    else:
        ok = verify_proof(rec, root, pr)
    print(f"proof[{index}] of {b['mode']} bundle: {'PASS' if ok else 'FAIL'}")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["single", "batch", "per-trade", "prove"])
    ap.add_argument("inputs", nargs="*", help="结果 JSON / bundle.json")
    ap.add_argument("--trades", help="per-trade 模式的 trades.parquet 路径")
    ap.add_argument("--anchor", nargs="?", const=True, default=False,
                    help="上链 root（可跟 --anchor dry-run 只估价）")
    ap.add_argument("-o", "--out", help="bundle 输出路径")
    args = ap.parse_args()

    if args.mode == "prove":
        do_prove(args.inputs[0], int(args.inputs[1]) if len(args.inputs) > 1 else 0)
        return
    if args.mode == "single":
        do_single(args.inputs, args.out, args.anchor)
    elif args.mode == "batch":
        do_batch(args.inputs, args.out, args.anchor)
    elif args.mode == "per-trade":
        do_per_trade(args.trades, args.out, args.anchor)


if __name__ == "__main__":
    main()
