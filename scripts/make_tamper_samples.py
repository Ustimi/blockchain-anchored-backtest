# -*- coding: utf-8 -*-
"""E1 · 生成篡改检测样本包：original + 篡改变体 + 噪声变体。

供 C 侧 verify.py 做篡改检测演示：
  - 篡改变体（改核心字段）→ 哈希应改变 → 链上验不出 → FAIL（证明"改了验得出"）。
  - 噪声变体（加无关字段 / 字段乱序）→ 哈希应不变 → 仍 PASS（证明"白名单只认核心字段"）。

用法:
    python 回测/make_tamper_samples.py

产出目录:
    回测/samples/<strategy>/
"""
from __future__ import annotations

import copy
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import canonical

PROJECT_ROOT = os.path.dirname(HERE)
RESULTS_DIR = os.path.join(PROJECT_ROOT, "results")
SAMPLES_DIR = os.path.join(PROJECT_ROOT, "results", "samples")


def _write(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, sort_keys=True)


def _hash(obj):
    return canonical.hash_result(obj)


def gen_ma_crossover():
    base = json.load(open(os.path.join(RESULTS_DIR, "ma_crossover.json"), encoding="utf-8"))
    d = os.path.join(SAMPLES_DIR, "ma_crossover")
    h0 = _hash(base)

    variants = []

    # 篡改参数（演示里点名的 fast_period 5→6）
    v = copy.deepcopy(base)
    v["params"]["fast_period"] = 6
    variants.append(("tamper_fast_period", v))

    # 篡改指标（total_return 被人为美化）
    v = copy.deepcopy(base)
    v["metrics"]["total_return"] = round(base["metrics"]["total_return"] + 0.01, 6)
    variants.append(("tamper_total_return", v))

    # 篡改数据范围（把回测区间拉长，冒充更长的样本）
    v = copy.deepcopy(base)
    v["data_range"]["end"] = "2026-12-31"
    variants.append(("tamper_data_range", v))

    # 篡改成交明细指纹（换成另一个 hash）
    v = copy.deepcopy(base)
    v["trades_hash"] = "0x" + "0" * 64
    variants.append(("tamper_trades_hash", v))

    # 噪声：加无关字段（白名单过滤，不应改变哈希）
    v = copy.deepcopy(base)
    v["author"] = "hacker"
    variants.append(("noise_extra_field", v))

    # 噪声：字段乱序（sort_keys，不应改变哈希）——手工构造乱序 dict
    v = {
        "trades_hash": base["trades_hash"],
        "metrics": base["metrics"],
        "interval": base["interval"],
        "symbol": base["symbol"],
        "params": base["params"],
        "engine": base["engine"],
        "data_range": base["data_range"],
        "strategy": base["strategy"],
        "schema_version": base["schema_version"],
    }
    variants.append(("noise_reorder", v))

    _write(base, os.path.join(d, "original.json"))
    for name, obj in variants:
        _write(obj, os.path.join(d, f"{name}.json"))

    return h0, d, [(name, _hash(obj), _hash(obj) != h0) for name, obj in variants]


def main():
    print("=" * 60)
    print("E1 篡改样本包生成")
    print("=" * 60)

    h0, d, rows = gen_ma_crossover()
    print(f"\n[ma_crossover] original 哈希: {h0}")
    print(f"  样本目录: {d}\n")
    print(f"  {'文件':<24}{'哈希变化':<8}{'预期 verify 结果'}")
    for name, h, changed in rows:
        expect = "FAIL(篡改)" if changed else "PASS(未篡改)"
        print(f"  {name + '.json':<24}{('变' if changed else '不变'):<8}{expect}")

    print("\n说明: 篡改变体哈希变化 → verify.py 判 FAIL；噪声变体哈希不变 → 仍 PASS。")


if __name__ == "__main__":
    main()
