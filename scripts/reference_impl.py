# -*- coding: utf-8 -*-
"""E5 · 独立参考实现：不 import canonical.py，照 v1.0 schema 规范重推摘要哈希。

目的：证明 schema 是一份「规范」，不是 canonical.py 的代码巧合——
两个独立实现（C 的 canonical.py vs 本文件的 spec 直译）应得到同一个哈希。

本文件的 canonical_hash() 只依据下面这段 v1.0 规范文字，不读 canonical.py 源码：

  (1) 只对白名单字段做哈希：schema_version / engine / strategy / symbol / interval
      / data_range / params / metrics / trades_hash；文件里多出的字段一律忽略。
  (2) metrics 内的浮点值须已 round 到 6 位、且有限（NaN/Inf 非法）；int 原样保留。
  (3) 序列化：json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
      后按 UTF-8 编码。
  (4) SHA-256，输出 64 位十六进制（无 0x 前缀）。

用法:
    python 回测/reference_impl.py [results/<strategy>.json ...]

输出：独立实现算出的哈希 vs canonical.py 算出的哈希，一致即验证"规范唯一"。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

WHITELIST = (
    "schema_version", "engine", "strategy", "symbol", "interval",
    "data_range", "params", "metrics", "trades_hash",
)


def canonical_hash(summary: dict) -> str:
    """照上面 v1.0 规范独立实现（白名单过滤 → 确定性序列化 → SHA-256）。"""
    # (1) 白名单过滤，按规范顺序取字段
    obj = {k: summary[k] for k in WHITELIST if k in summary}
    # (3) 确定性序列化
    raw = json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    # (4) SHA-256
    return hashlib.sha256(raw).hexdigest()


def main(argv) -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(here)
    paths = argv or [
        os.path.join(project_root, "results", "ma_crossover.json"),
        os.path.join(project_root, "results", "momentum.json"),
    ]

    # 作为对照的"另一边实现"：C 侧共享的 canonical.py（只用于比对，不参与计算）
    sys.path.insert(0, here)
    import canonical as ref

    ok = True
    for p in paths:
        summary = json.load(open(p, encoding="utf-8"))
        h_indep = canonical_hash(summary)
        h_ref = ref.hash_result(summary)
        match = (h_indep == h_ref)
        ok = ok and match
        mark = "一致" if match else "不一致"
        print(f"{os.path.basename(p)}")
        print(f"  独立实现   {h_indep}")
        print(f"  canonical.py {h_ref}")
        print(f"  => {mark}")
    print()
    print("结论:", "规范唯一（两个独立实现同哈希）" if ok else "规范存在歧义，需排查")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
