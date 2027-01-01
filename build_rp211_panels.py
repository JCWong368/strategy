# -*- coding: utf-8 -*-
"""风险平价2.11专属执行状态面板。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def build_execution_status(root: Path) -> dict:
    base = root / "富易" / "开盘前调仓" / "风险平价2.11_银行国债准入门禁"
    scaled_files = sorted(base.glob("scaled_holdings_*.json"), key=lambda p: p.stat().st_mtime)
    if not scaled_files:
        return {"available": False}
    scaled = json.loads(scaled_files[-1].read_text(encoding="utf-8"))
    t = scaled["precompute_date"]
    pre = json.loads((root / "实盘运行策略" / "风险平价2.11_银行国债准入门禁"
                      / "results" / "precompute" / f"{t}_precompute.json").read_text(encoding="utf-8"))
    t1 = pre["meta"]["t1_date"]
    order_path = base / f"{t1}_开盘前调仓指令.xlsx"
    order = {"exists": order_path.exists(), "filename": order_path.name}
    if order_path.exists():
        frame = pd.read_excel(order_path)
        buy = frame[frame["交易类型"].astype(str).str.contains("买入")]
        sell = frame[frame["交易类型"].astype(str).str.contains("卖出")]
        order.update({
            "buy_count": len(buy), "buy_qty": int(buy["委托数量"].sum()),
            "sell_count": len(sell), "sell_qty": int(sell["委托数量"].sum()),
            "mtime": pd.Timestamp(order_path.stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M:%S"),
        })
    return {
        "available": True, "t_date": t, "t1_date": t1,
        "total_assets": scaled["total_assets"], "used_mv": scaled["used_mv"],
        "residual_cash": scaled["residual_cash"], "residual_pct": scaled["residual_pct"],
        "scaled_weight_sum": float(sum(h["scaled_weight"] for h in scaled["holdings"])),
        "order": order,
    }
