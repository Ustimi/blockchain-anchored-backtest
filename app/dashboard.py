"""Streamlit 面板：回测结果展示 · Sharpe/回撤策略对比 · 一键上链 · 链上验证 · 信任边界。

运行（项目根目录）:
    .venv/Scripts/python -m streamlit run app/dashboard.py

颜色（dataviz 参考调色板）:
    顺序色（幅值）: #2a78d6 (blue 400)
    状态色: good #0ca30c / critical #d03b3b，且始终配图标+文字
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))          # 使 scripts.* 可导入
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))  # 使 anchor/verify 内部的平级导入可用

from scripts.canonical import build_result_summary, hash_result, to_bytes32, validate_summary
from scripts.chain import get_account, get_contract, get_web3
from scripts.anchor import default_metadata, load_summary, save_receipt, send_anchor
from scripts.verify import verify_on_chain

SEQUENTIAL = "#2a78d6"  # 顺序色（蓝），幅值统一用它
GOOD = "#0ca30c"
CRITICAL = "#d03b3b"

st.set_page_config(page_title="锚定回测面板", page_icon="🔗", layout="wide")

st.title("🔗 Blockchain-Anchored Backtest Dashboard")
st.caption("MSBD5017 Group 23 · 回测结果 → 规范化哈希 → Sepolia 锚定 → 链上验证")

results_dir = PROJECT_ROOT / "results"
result_files = sorted(
    f for f in results_dir.glob("*.json") if not f.name.endswith(".receipt.json")
)
if not result_files:
    st.warning("results/ 目录下还没有结果文件")
    st.stop()

selected_name = st.sidebar.selectbox("回测结果", [f.name for f in result_files])
selected_path = results_dir / selected_name
summary = load_summary(selected_path)
summary = build_result_summary(**{k: summary[k] for k in (
    "engine", "strategy", "symbol", "interval",
    "data_range", "params", "metrics", "trades_hash",
)})
hash_hex = hash_result(summary)

st.sidebar.markdown("---")
st.sidebar.markdown("**链上锚定**")
st.sidebar.code(f"contract\n{st.session_state.get('caddr', '0x45c615…Cd04')}")
st.sidebar.markdown(f"**当前哈希**\n`0x{hash_hex[:16]}…`")

tab1, tab2, tab3 = st.tabs(["📊 回测与锚定", "🛡️ 信任边界", "🌳 锚定粒度 (E3)"])

# ============ Tab 1: 回测与锚定 ============
with tab1:
    # ---------- 0. 回测陷阱提示（D1，老师反馈 #4）----------
    with st.expander("⚠️ 回测陷阱提示 — 请先看这里再解读下方指标"):
        st.markdown(
            "> 锚定只证明\"结果未被篡改\"，**不证明回测本身算得对**。以下弱点已如实披露：\n\n"
            "- **已修复**：`max_drawdown` 语义错位（原为单笔最大亏损，现按净值曲线算组合回撤）；"
            "`trades_hash` 不可复现（已做确定性投影）；动量 `total_return` 本金高估（5 个 symbol 求和 → 真实单账户）。\n"
            "- **待补 / 需注意**：**过拟合** — fast=5/slow=20、lookback=60/topN=2 为默认值，未做参数敏感性分析，"
            "请勿视为稳健最优参数；**选择偏差** — universe 为 5 个头部币，非随机采样，结果不代表全市场。\n"
            "- 完整清单见 `pitfalls.md`。"
        )

    # ---------- 1. 当前回测 ----------
    st.header(f"📊 当前回测：{summary['strategy']}")
    st.caption(f"{summary['engine']} · {summary['symbol']} · {summary['interval']} · "
               f"{summary['data_range']['start']} → {summary['data_range']['end']}")

    m = summary["metrics"]
    cols = st.columns(5)
    cols[0].metric("总收益", f"{m['total_return']:+.2%}")
    cols[1].metric("夏普比率", f"{m['sharpe_ratio']:.2f}")
    cols[2].metric("最大回撤", f"{m['max_drawdown']:.2%}")
    cols[3].metric("交易次数", f"{m['n_trades']}")
    cols[4].metric("胜率", f"{m['win_rate']:.1%}")

    with st.expander("策略参数"):
        st.json(summary["params"])

    # ---------- 2. 策略对比（老师考核点：Sharpe + 回撤） ----------
    st.header("📈 策略对比：夏普比率与最大回撤")

    all_rows = []
    for f in result_files:
        try:
            s = load_summary(results_dir / f.name)
            s = build_result_summary(**{k: s[k] for k in (
                "engine", "strategy", "symbol", "interval",
                "data_range", "params", "metrics", "trades_hash",
            )})
            rp = results_dir / f.name.replace(".json", ".receipt.json")
            all_rows.append({
                "策略": s["strategy"], "标的": s["symbol"], "周期": s["interval"],
                "总收益": s["metrics"]["total_return"],
                "夏普比率": s["metrics"]["sharpe_ratio"],
                "最大回撤": s["metrics"]["max_drawdown"],
                "交易数": s["metrics"]["n_trades"],
                "胜率": s["metrics"]["win_rate"],
                "已锚定": "✅" if rp.exists() else "—",
            })
        except Exception as e:
            st.warning(f"{f.name} 解析失败: {e}")

    import pandas as pd

    cmp = pd.DataFrame(all_rows).sort_values("夏普比率", ascending=False)
    st.dataframe(
        cmp.style.format({
            "总收益": "{:+.2%}", "夏普比率": "{:.2f}",
            "最大回撤": "{:.2%}", "胜率": "{:.1%}",
        }),
        width="stretch", hide_index=True,
    )

    # 幅值 → 顺序色，单色阶；回撤为负值，自零线向下，保持诚实
    left, right = st.columns(2)
    with left:
        st.markdown("**夏普比率（高为佳）**")
        st.bar_chart(cmp.set_index("策略")[["夏普比率"]], color=SEQUENTIAL, height=260)
    with right:
        st.markdown("**最大回撤（浅为佳）**")
        st.bar_chart(cmp.set_index("策略")[["最大回撤"]], color=SEQUENTIAL, height=260)

    # ---------- 3. 锚定上链 ----------
    st.header("⛓️ 锚定上链")
    st.caption("最小锚定：无论回测多长，链上只写一个 bytes32 + 一行 metadata")

    receipt_path = selected_path.with_suffix(".receipt.json")
    if receipt_path.exists():
        rec = json.load(open(receipt_path, encoding="utf-8"))
        st.info(
            f"该结果已锚定：tx `{rec['tx_hash'][:26]}…` · block {rec['block_number']} · "
            f"gasUsed **{rec['gas_used']:,}** · "
            f"[Etherscan](https://sepolia.etherscan.io/tx/0x{rec['tx_hash']})"
        )

    if st.button("锚定上链", type="primary"):
        try:
            w3 = get_web3()
            contract = get_contract(w3)
            st.session_state["caddr"] = contract.address
            hash_b32 = to_bytes32(hash_hex)
            if contract.functions.exists(hash_b32).call():
                st.info("该哈希已在链上（最小锚定：同一结果只上一次链）")
            else:
                account = get_account(w3)
                with st.spinner("发送交易…"):
                    receipt = send_anchor(w3, contract, account, hash_b32, default_metadata(summary))
                save_receipt(selected_path, summary, hash_hex, receipt, default_metadata(summary))
                st.success(
                    f"✅ 锚定成功 · tx `0x{receipt['transactionHash'].hex()}` · "
                    f"block {receipt['blockNumber']} · gasUsed **{receipt['gasUsed']:,}** · "
                    f"[Etherscan](https://sepolia.etherscan.io/tx/0x{receipt['transactionHash'].hex()})"
                )
        except Exception as e:
            st.error(f"❌ 上链失败：{e}")

    # ---------- 4. 验证 / 篡改检测 ----------
    st.header("🔍 验证与篡改检测")

    col_v, col_t = st.columns(2)
    with col_v:
        if st.button("链上验证", type="primary"):
            try:
                ok = verify_on_chain(summary)
                if ok:
                    st.success("✅ PASS — 链上存在该哈希，结果未被篡改")
                else:
                    st.error("❌ FAIL — 链上无此哈希，结果已被篡改")
            except Exception as e:
                st.error(f"❌ 验证出错：{e}")

    with col_t:
        tamper = st.checkbox("篡改演示（内存中改一个参数，不影响文件）")
        if tamper:
            forged = json.loads(json.dumps(summary))
            forged["params"]["fast_period"] = forged["params"].get("fast_period", 0) + 1
            forged_hash = hash_result(forged)
            try:
                w3 = get_web3()
                contract = get_contract(w3)
                on_chain = contract.functions.exists(to_bytes32(forged_hash)).call()
            except Exception:
                on_chain = False
            if on_chain:
                st.success("✅ 篡改后的哈希仍在链上（罕见：参数改回历史值）")
            else:
                st.error(
                    f"❌ 篡改后哈希 `0x{forged_hash[:16]}…` 链上查无 — 检测到篡改\n\n"
                    f"原哈希 `0x{hash_hex[:16]}…` 仍有效，两者不一致即证明文件被改过"
                )

# ============ Tab 2: 信任边界（E4） ============
with tab2:
    st.header("🛡️ 威胁模型与完整性边界")
    st.markdown(
        "> **锚定证明\"这份哈希在某个区块之前已存在、之后未被改动\"；"
        "它不证明\"回测算得对\"，也不防御\"盖章之前\"的造假。**\n\n"
        "完整论证见 `docs/threat-model.md`。"
    )

    threat_rows = [
        ("锚定之后篡改结果文件", "✅ 能防", "重算哈希 ≠ 链上 bytes32，链不可改"),
        ("替换已发布的成交明细", "✅ 能防", "trades_hash 绑定明细（v1.1 投影后仍防有意义字段被改）"),
        ("事后伪造日期（backdating）", "✅ 能防", "锚定交易带公开区块时间戳"),
        ("锚定之前就造假", "❌ 不能防", "链上存的就是假哈希；缓解：明细公开 + 任何人可重跑核对"),
        ("回测本身算错（引擎 bug / 用错数据）", "❌ 不能防", "锚定不证\"算得对\"；缓解：交叉验证 + 公开重算"),
        ("数据源被操纵", "❌ 不能防", "不在威胁模型内；缓解：多数据源交叉（未来）"),
        ("私钥泄露、他人乱 anchor", "⚠️ 部分", "记录仍在但\"谁盖的章\"存疑；缓解：多签/白名单（未来）"),
        ("链重组 / 区块回滚", "⚠️ 部分", "需等足够确认块；测试网风险高于主网"),
        ("量子威胁", "⚠️ 远期", "SHA-256 / 签名被破；未来：后量子哈希"),
    ]
    import pandas as pd
    st.dataframe(
        pd.DataFrame(threat_rows, columns=["攻击 / 事故", "能防吗", "为什么"]),
        width="stretch", hide_index=True,
    )

    st.subheader("ZK 证明：未来工作（只分析，不实现）")
    st.markdown(
        "- **ZK 能补上两个洞**：回测算错不可防（zkVM 重放策略执行、证明输出匹配锚定哈希）+ "
        "策略源码不想公开（正确性证明 + 输入隐私）。\n"
        "- **现在不做的原因**：组内无 ZK 背景、证明生成成本高、超出课程 scope。\n"
        "- **未来接入路径**：摘要 schema 不变，`trades_hash` 的生成方式替换为\"zkVM 执行回测 → 输出承诺\"，"
        "链上仍只存一个 bytes32——**ZK 不改变最小锚定架构，只升级哈希背后的证据强度**。"
    )

# ============ Tab 3: 锚定粒度 (E3，老师反馈 #1) ============
with tab3:
    st.header("🌳 锚定粒度设计空间：单哈希 / 逐笔 / Merkle 根")
    st.markdown(
        "> 老师反馈 #1：在单次回测级（低 gas）与批量/逐笔级（高审计粒度）之间做粒度选择，"
        "用 Merkle 树让链上只存 root。"
    )

    # 三点对比表（gas 为本项目真实回执 460,701 的实测/推算，见 docs/gap-analysis.md）
    gp_rows = [
        ("整份单哈希", "≈460,701（常数）", "只有整份对/错", "1 slot", "原 anchor.py"),
        ("逐笔上链", "≈92,140,200（×200 笔）", "逐笔可定位", "N slot", "线性放大，不可行"),
        ("Merkle 根", "≈460,701（常数）", "逐笔可定位（proof）", "1 slot（根）", "✅ 最优解"),
    ]
    st.dataframe(
        pd.DataFrame(gp_rows, columns=["方案", "链上 gas", "审计粒度", "链上存储", "说明"]),
        width="stretch", hide_index=True,
    )
    st.caption("gas 基准来自本仓库真实回执（ma_crossover: 460,701）；逐笔 = 单笔 × 200 笔。")

    st.subheader("单调性结论")
    st.markdown(
        "> **Merkle 根以\"单哈希的常数 gas\"获得\"逐笔的审计粒度\"，支配性地优于另外两种方案——"
        "锚定成本与回测规模解耦。**"
    )

    st.subheader("现场演示：给当前结果的 Merkle proof")
    st.caption("用现有结果摘要作叶子建树，展示只上链 root + 单条 proof 离线验证。代码见 scripts/merkle.py、scripts/granular.py。")
    if st.button("生成 2 份结果的 Merkle 根与 proof"):
        try:
            sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
            from merkle import build_tree, generate_proof, verify_proof, root_to_hex
            from canonical import hash_result, build_result_summary as _brs
            # 取前两个结果作叶子
            picks = []
            for f in sorted(results_dir.glob("*.json")):
                if f.name.endswith(".receipt.json"):
                    continue
                s = json.load(open(f, encoding="utf-8"))
                s = _brs(**{k: s[k] for k in (
                    "engine", "strategy", "symbol", "interval",
                    "data_range", "params", "metrics", "trades_hash")})
                picks.append((f.name, s))
                if len(picks) == 2:
                    break
            leaves = [bytes.fromhex(hash_result(s)) for _, s in picks]
            root, _ = build_tree(leaves, encoder=lambda b: b)
            st.code(f"root (只上链这个 bytes32): {root_to_hex(root)}")
            for i, (name, _) in enumerate(picks):
                pr = generate_proof(leaves, i, encoder=lambda b: b)
                ok = verify_proof(leaves[i], root, pr, encoder=lambda b: b)
                st.markdown(f"- `{name}` proof（{len(pr)} 步）: {'✅ PASS' if ok else '❌ FAIL'}")
        except Exception as e:
            st.error(f"演示出错: {e}")

