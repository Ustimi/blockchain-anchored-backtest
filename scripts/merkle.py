# -*- coding: utf-8 -*-
"""Merkle 树：回应老师反馈 #1（粒度选择 + 只上链 root）。

对应实验设计 E3：每笔交易（用 derive.trade_leaf 的确定性投影）作为一个叶子，
两两拼接哈希建树，只把 root 作为 bytes32 上链；任意一笔交易可用约 log2(N) 个
兄弟哈希构成的 proof 离线证明"属于这棵树"，从而以"单哈希的常数 gas"获得
"逐笔可审计"的粒度。

叶子口径刻意复用 derive.trade_leaf，保证与 E2（确定性投影）完全一致——
E2 是 E3 的前置，这一点在《实验设计与推进.md》里已经写明。

设计要点：
  - 叶子哈希 = sha256(canonicalize(leaf_string))，与原摘要哈希同一套确定性规则；
  - 成对拼接，奇数个节点复制自身配对（比特币式），保证任意 N 都能建树；
  - proof = 从叶子到根路径上的兄弟哈希 + 左右位置标记；
  - verify_proof 沿路径重算，比对 root。

用法：
    python scripts/merkle.py            # 自检（无需任何依赖）
"""
from __future__ import annotations

import hashlib
from typing import Any, Callable, Iterable

try:  # 兼容从项目根导入 scripts.merkle 与脚本同目录平级导入
    from .canonical import canonicalize
except ImportError:  # pragma: no cover
    from canonical import canonicalize


def leaf_hash(leaf: Any, encoder: Callable[[Any], bytes] = canonicalize) -> bytes:
    """把任意叶子对象确定性序列化后做 SHA-256，返回 32 字节。"""
    return hashlib.sha256(encoder(leaf)).digest()


def _parent(left: bytes, right: bytes) -> bytes:
    """父节点 = sha256(left_bytes + right_bytes)，顺序敏感。"""
    return hashlib.sha256(left + right).digest()


def build_tree(leaves: Iterable[Any], encoder: Callable[[Any], bytes] = canonicalize):
    """构建 Merkle 树。

    返回 (root_bytes, levels)：
      levels[0] 为叶子哈希层，levels[-1] 只有一个元素即 root。
      奇数层末尾复制最后一个节点与自己配对。
    """
    level = [leaf_hash(x, encoder) for x in leaves]
    if not level:
        raise ValueError("cannot build Merkle tree from empty leaves")
    levels = [level]
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level), 2):
            left = level[i]
            right = level[i + 1] if i + 1 < len(level) else left  # 奇数复制自身
            nxt.append(_parent(left, right))
        level = nxt
        levels.append(level)
    return level[0], levels


def get_root(leaves: Iterable[Any], encoder: Callable[[Any], bytes] = canonicalize) -> bytes:
    """只取 root（不保留整棵树，适合大量交易）。"""
    return build_tree(leaves, encoder)[0]


def generate_proof(
    leaves: Iterable[Any], index: int, encoder: Callable[[Any], bytes] = canonicalize
):
    """为第 index 个叶子生成 proof。

    proof 元素为 (sibling_hash: bytes, is_left: bool)，is_left 表示当前节点
    是兄弟节点的左孩子（验证时需把 sibling 放在当前节点之前）。
    """
    _, levels = build_tree(leaves, encoder)
    if index < 0 or index >= len(levels[0]):
        raise IndexError(f"leaf index {index} out of range")
    proof = []
    idx = index
    for level in levels[:-1]:
        if idx % 2 == 0:  # 当前是左孩子，兄弟在右
            sibling = level[idx + 1] if idx + 1 < len(level) else level[idx]
            proof.append((sibling, False))
        else:  # 当前是右孩子，兄弟在左
            sibling = level[idx - 1]
            proof.append((sibling, True))
        idx //= 2
    return proof


def verify_proof(leaf: Any, root: bytes, proof, encoder: Callable[[Any], bytes] = canonicalize) -> bool:
    """沿 proof 从叶子重算到根，判断是否等于 root。"""
    cur = leaf_hash(leaf, encoder)
    for sibling, is_left in proof:
        cur = _parent(sibling, cur) if is_left else _parent(cur, sibling)
    return cur == root


# ---------- 便捷：与交易投影对接 ----------
def trades_merkle_root(projected_rows):
    """对 derive.project_trades 的投影行建树，返回 root（bytes）。"""
    return get_root(projected_rows)


def root_to_hex(root: bytes) -> str:
    """root bytes → 0x 前缀 hex（供 to_bytes32/合约使用）。"""
    return "0x" + root.hex()


def hex_to_root(hex_str: str) -> bytes:
    """0x hex → root bytes。"""
    return bytes.fromhex(hex_str[2:] if hex_str.startswith("0x") else hex_str)


if __name__ == "__main__":
    # 自检：建树 → 每个叶子 proof 都通过 → 篡改叶子失败
    rows = [
        "1762194000000000000|BTCUSDT|BUY|60000.00000000|1.00000000",
        "1762194060000000000|BTCUSDT|SELL|60100.00000000|1.00000000",
        "1762194120000000000|ETHUSDT|BUY|3000.00000000|2.00000000",
        "1762194180000000000|ETHUSDT|SELL|3010.00000000|2.00000000",
        "1762194240000000000|SOLUSDT|BUY|150.00000000|10.00000000",  # 奇数个，测复制配对
    ]
    root, levels = build_tree(rows)
    print(f"leaf count : {len(rows)}")
    print(f"tree levels: {[len(l) for l in levels]}")
    print(f"root       : {root_to_hex(root)}")
    ok = True
    for i, r in enumerate(rows):
        p = generate_proof(rows, i)
        good = verify_proof(r, root, p)
        ok = ok and good
        print(f"  proof[{i}] ({len(p)} steps): {'PASS' if good else 'FAIL'}")
    bad = verify_proof("1762194000000000000|BTCUSDT|BUY|99999.00000000|1.00000000", root, generate_proof(rows, 0))
    print(f"  tampered leaf 0      : {'FAIL (correct)' if not bad else 'PASS (WRONG!)'}")
    assert ok and not bad, "Merkl 自检失败"
    print("self-test OK")
