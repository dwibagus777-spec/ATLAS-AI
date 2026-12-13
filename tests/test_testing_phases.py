"""Tests for the testing-stage boundary: historical backtest vs future demo.

These tests are static/current-state guards. They do not create orders, connect
to a terminal, or execute third-party code.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PHASES = ROOT / "docs" / "testing_phases.md"
DESIGN = ROOT / "docs" / "demo_forward_testing_design.md"
README = ROOT / "README.md"


def _normalized(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def _atlas_code() -> dict[Path, str]:
    return {path: path.read_text(encoding="utf-8") for path in (ROOT / "atlas").glob("*.py")}


def test_prompt_addendum_defines_three_stage_boundaries() -> None:
    text = _normalized(PHASES)
    assert "Backtest strategi di MT5 Strategy Tester" in text
    assert "Forward test di akun DEMO MT5" in text
    assert "Akun REAL bukan bagian pekerjaan ini" in text
    assert "Jangan mengirim order ke akun demo yang sedang login" in text
    assert "DEMO_FORWARD" in text
    assert "mode default tetap mati/read-only" in text
    assert "AccountInfoInteger(ACCOUNT_TRADE_MODE)" in text
    assert "ACCOUNT_TRADE_MODE_DEMO" in text
    assert "tidak ada jalur" in text.lower() or "tanpa jalur" in text.lower()
    assert "persetujuan terpisah" in text.lower()
    assert "yakin profit" in text.lower()


def test_demo_design_contains_risk_controls_and_stop_rules() -> None:
    text = _normalized(DESIGN)
    assert "belum diimplementasikan" in text.lower()
    assert "DEMO_FORWARD" in text
    assert "0,5%" in text
    assert "0,75%" in text
    assert "1,5%" in text
    assert "2%" in text
    assert "8%" in text
    assert "ACCOUNT_TRADE_MODE_DEMO" in text
    assert "martingale" in text.lower()
    assert "grid" in text.lower()
    assert "recovery" in text.lower()
    assert "averaging" in text.lower()
    assert "Stop loss" in text or "SL wajib" in text
    assert "Emergency Stop" in text
    assert "tanpa penutupan otomatis" in text.lower() or "tanpa menutup" in text.lower()
    assert "persetujuan terpisah" in text.lower()
    assert "tidak ada jalur" in text.lower() or "tanpa jalur" in text.lower()
    assert "REAL" in text


def test_current_app_code_has_no_enabled_demo_or_order_execution_path() -> None:
    code = _atlas_code()
    forbidden_calls = (
        r"\bOrderSend\s*\(",
        r"\border_send\s*\(",
        r"\bCTrade\b",
        r"\btrade\.(Buy|Sell)\s*\(",
        r"\bm_trade\.(Buy|Sell)\s*\(",
    )
    forbidden_flags = ("DEMO_FORWARD", "ACCOUNT_TRADE_MODE_DEMO")
    for path, text in code.items():
        for pattern in forbidden_calls:
            assert not re.search(pattern, text), f"{path}: {pattern}"
        for flag in forbidden_flags:
            assert flag not in text, f"{path}: {flag}"


@pytest.mark.parametrize(
    "ea",
    [
        ROOT / "experts" / "ATLAS_EMA_Trend_Pullback_v0.mq5",
        ROOT / "experts" / "ATLAS_KestrelEmaCross_v0.mq5",
    ],
)
def test_research_eas_remain_tester_guarded(ea: Path) -> None:
    text = ea.read_text(encoding="utf-8")
    assert "#property tester_only" in text
    assert "MQLInfoInteger(MQL_TESTER)" in text
    assert "OnInit" in text


def test_current_status_reports_no_backtest_and_no_demo_execution() -> None:
    readme = _normalized(README)
    design = _normalized(DESIGN)
    assert "belum dijalankan" in readme.lower() or "not_run" in readme.lower()
    assert "belum diimplementasikan" in design.lower()
    assert "belum ada modul/ea eksekusi demo" in design.lower()
    assert not list((ROOT / "experts").glob("*.ex5"))
    assert not (ROOT / ".mt5-tester").exists()
