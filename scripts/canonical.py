"""规范化序列化 + SHA-256 哈希。

回测侧（anchor.py）与验证侧（verify.py）共用本模块。
序列化规则只在此定义一次——任何一边不一致都会导致验证失败，
这是整个项目"标准化 / 可复现"的信任根基。

规则（与项目约定一致）：
1. 只对 schema 白名单字段做哈希（文件里多出的字段不影响哈希）；
2. json.dumps 使用 sort_keys + 无空格分隔符，保证字节串确定；
3. 指标统一 round 到 6 位小数，NaN/Inf 一律拒绝（会破坏确定性）；
4. 哈希在链下计算，合约只存 bytes32。
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

SCHEMA_VERSION = "1.0"

# 参与哈希的字段白名单（顺序无关，canonicalize 会排序）
_CANONICAL_KEYS = (
    "schema_version",
    "engine",
    "strategy",
    "symbol",
    "interval",
    "data_range",
    "params",
    "metrics",
    "trades_hash",
)

_REQUIRED_KEYS = set(_CANONICAL_KEYS)

_METRIC_KEYS = (
    "total_return",
    "sharpe_ratio",
    "max_drawdown",
    "n_trades",
    "win_rate",
)


def canonicalize(obj: Any) -> bytes:
    """确定性序列化：key 排序、无空格、UTF-8。"""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """SHA-256 十六进制摘要（64 位 hex，无 0x 前缀）。"""
    return hashlib.sha256(data).hexdigest()


def to_bytes32(hex_digest: str) -> bytes:
    """hex 摘要 → 32 字节 bytes32（供 Web3 调用合约用）。"""
    h = hex_digest[2:] if hex_digest.startswith("0x") else hex_digest
    if len(h) != 64:
        raise ValueError(f"expected 64 hex chars, got {len(h)}")
    return bytes.fromhex(h)


def _round_metrics(metrics: dict) -> dict:
    """指标归一化：浮点 round 到 6 位小数；拒绝 NaN/Inf；int 原样保留。"""
    out = {}
    for k, v in metrics.items():
        if isinstance(v, bool):
            raise ValueError(f"metric {k!r} must not be bool")
        if isinstance(v, int):
            out[k] = v
        elif isinstance(v, float):
            if not math.isfinite(v):
                raise ValueError(f"metric {k!r} is not finite: {v}")
            out[k] = round(v, 6)
        else:
            raise ValueError(f"metric {k!r} must be int or float, got {type(v).__name__}")
    return out


def build_result_summary(
    *,
    engine: str,
    strategy: str,
    symbol: str,
    interval: str,
    data_range: dict,
    params: dict,
    metrics: dict,
    trades_hash: str,
) -> dict:
    """构造一份规范化的回测结果摘要。

    这是与 A（Argo 回测侧）约定的唯一输入接口：
    A 把一次回测的这几项填进来（或由 ingest 脚本从 Argo results 目录生成），
    得到的就是可以上链 + 可以验证的规范对象。
    """
    if not isinstance(data_range, dict) or "start" not in data_range or "end" not in data_range:
        raise ValueError("data_range must be {'start': ..., 'end': ...}")
    return {
        "schema_version": SCHEMA_VERSION,
        "engine": engine,
        "strategy": strategy,
        "symbol": symbol,
        "interval": interval,
        "data_range": {
            "start": str(data_range["start"]),
            "end": str(data_range["end"]),
        },
        "params": dict(params),
        "metrics": _round_metrics(dict(metrics)),
        "trades_hash": trades_hash,
    }


def validate_summary(summary: dict) -> None:
    """校验摘要对象：必需字段齐全 + 指标确定性。"""
    missing = _REQUIRED_KEYS - set(summary)
    if missing:
        raise ValueError(f"missing required keys: {sorted(missing)}")
    _round_metrics(summary["metrics"])  # 再次归一化校验，NaN/Inf 会在此抛错


def hash_result(summary: dict) -> str:
    """对回测结果摘要做规范化哈希（64 位 hex）。"""
    validate_summary(summary)
    canonical = {k: summary[k] for k in _CANONICAL_KEYS}  # 白名单过滤
    return sha256_hex(canonicalize(canonical))


if __name__ == "__main__":
    # 自带自检：同一份结果两次哈希必须一致；改一个参数必须变化
    demo = build_result_summary(
        engine="argo-trading",
        strategy="ma_crossover",
        symbol="BTCUSDT",
        interval="1h",
        data_range={"start": "2026-01-01", "end": "2026-10-31"},
        params={"fast_period": 5, "slow_period": 20},
        metrics={
            "total_return": 0.183452,
            "sharpe_ratio": 1.240123,
            "max_drawdown": -0.112356,
            "n_trades": 87,
            "win_rate": 0.543211,
        },
        trades_hash="0x" + "0" * 64,
    )
    h1 = hash_result(demo)
    h2 = hash_result(demo)
    assert h1 == h2, "同一结果两次哈希不一致！"
    demo["params"]["fast_period"] = 6  # 模拟篡改
    h3 = hash_result(demo)
    assert h1 != h3, "篡改后哈希未变化！"
    print(f"self-test OK: hash={h1}")
    print(f"tampered      : hash={h3}")
