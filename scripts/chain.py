"""Web3 连接 + 合约封装（anchor.py / verify.py 共用）。

环境变量从项目根目录的 .env 读取：
    PRIVATE_KEY       测试专用钱包私钥（仅 anchor 需要，verify 不需要）
    RPC_URL           Sepolia RPC 端点
    CONTRACT_ADDRESS  已部署的锚定合约地址（B 部署）
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from web3 import Web3

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ABI_PATH = PROJECT_ROOT / "contracts" / "abi.json"


def _load_env() -> None:
    load_dotenv(PROJECT_ROOT / ".env")


def get_web3() -> Web3:
    _load_env()
    rpc_url = os.environ.get("RPC_URL")
    if not rpc_url:
        raise RuntimeError("missing RPC_URL in .env")
    w3 = Web3(Web3.HTTPProvider(rpc_url))
    if not w3.is_connected():
        raise RuntimeError(f"cannot connect to RPC: {rpc_url}")
    return w3


def get_account(w3: Web3):
    """测试专用钱包账户（本地私钥签名，私钥不离开本机）。"""
    _load_env()
    private_key = os.environ.get("PRIVATE_KEY")
    if not private_key:
        raise RuntimeError("missing PRIVATE_KEY in .env")
    return w3.eth.account.from_key(private_key)


def get_contract(w3: Web3):
    """已部署的锚定合约实例。"""
    _load_env()
    address = os.environ.get("CONTRACT_ADDRESS")
    if not address:
        raise RuntimeError("missing CONTRACT_ADDRESS in .env")
    with open(ABI_PATH, encoding="utf-8") as f:
        abi = json.load(f)
    return w3.eth.contract(address=w3.to_checksum_address(address), abi=abi)


def get_contract_address() -> str:
    _load_env()
    return os.environ.get("CONTRACT_ADDRESS", "")
