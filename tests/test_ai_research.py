"""Tests for the expanded repo catalog and the offline AI prototype.

These tests are static/synthetic: they do not execute cloned third-party code,
do not use the live terminal, and do not place orders.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "ai_prototype"))

import prototype as proto  # noqa: E402


CATALOG = ROOT / "research" / "ai_strategy_catalog.json"
SURVEY = ROOT / "research" / "ai_strategy_survey.md"


def _catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def _synthetic_bars(n: int = 400, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    close = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.004, n)))
    high = close * (1.0 + np.abs(rng.normal(0.0, 0.002, n)))
    low = close * (1.0 - np.abs(rng.normal(0.0, 0.002, n)))
    open_ = np.r_[close[0], close[:-1]]
    ts = np.arange(n, dtype=float)
    return np.column_stack([ts, open_, high, low, close, np.zeros(n)])


def test_catalog_counts_and_decisions_are_consistent() -> None:
    data = _catalog()
    repos = data["repos"]
    counts = data["counts"]

    assert counts["found"] == len(repos) == 28
    assert counts["cloned"] == 8
    assert counts["audited_code"] == 8
    assert counts["audited_readme_metadata"] == 2
    assert counts["audited_prior"] == 2
    assert counts["accepted_research_reference"] == 5
    assert counts["rejected"] == 15
    assert counts["reference_only"] == 1
    assert counts["adapted_existing"] == 1
    assert counts["found_not_selected"] == 6

    decisions = [r["decision"] for r in repos]
    assert len(decisions) == 28
    assert decisions.count("accept_research_reference") == 5
    assert decisions.count("reject_for_adaptation") == 15
    assert decisions.count("reference_only") == 1
    assert decisions.count("adapt_existing") == 1
    assert decisions.count("found_not_selected") == 6

    for repo in repos:
        if repo["decision"] == "reject_for_adaptation":
            assert repo.get("rejection_reason"), repo["repo"]
        if repo["license"] in {"GPL-3.0", "GPL-2.0"} or repo["license"] is None:
            assert repo["decision"] == "reject_for_adaptation", repo["repo"]
        if repo["cloned"]:
            assert repo["commit_sha"]
            assert repo["local_dir"]


def test_survey_exists_and_matches_catalog() -> None:
    assert SURVEY.exists()
    text = SURVEY.read_text(encoding="utf-8")
    assert "28" in text
    assert "8" in text
    assert "bukan" in text.lower()
    assert "result_complete" in text or "tidak lengkap" in text.lower()


def test_chronological_split_is_contiguous_and_disjoint() -> None:
    train, val, test = proto.chronological_split(1000, 0.60, 0.20)
    assert len(train) == 600 and len(val) == 200 and len(test) == 200
    assert np.array_equal(np.r_[train, val, test], np.arange(1000))
    assert train[-1] < val[0] < test[0]
    assert set(train).isdisjoint(val)
    assert set(val).isdisjoint(test)


def test_features_use_only_closed_past_bars() -> None:
    bars = _synthetic_bars()
    X, y, next_ret, idx, rule, names = proto.build_features(bars)
    assert X.shape[1] == 4
    assert len(y) == len(next_ret) == len(idx) == len(rule)
    assert len(names) == 4
    assert np.all(np.diff(idx) > 0)

    k = 60
    cut = int(idx[k])
    modified = bars.copy()
    modified[cut + 1 :, 4] *= 1.5  # change only future closes
    X2, y2, next_ret2, idx2, rule2, _ = proto.build_features(modified)

    assert np.array_equal(idx, idx2)
    # Rows up to k must not see bars after cut.
    assert np.allclose(X2[: k + 1], X[: k + 1])
    # The target return for row k uses the next bar, so it must change.
    assert not np.isclose(next_ret2[k], next_ret[k])


def test_test_segment_is_not_used_for_training_or_threshold() -> None:
    bars = _synthetic_bars()
    _, _, _, idx, _, _ = proto.build_features(bars)
    cfg = proto.Config(epochs=200)

    _, meta1 = proto.run_pipeline(bars, cfg)
    test_first_sample = int(meta1["split"]["test"]["first_sample"])
    test_start_bar = int(idx[test_first_sample])

    modified = bars.copy()
    modified[test_start_bar + 1 :, 4] *= 1.25  # alter only the test segment
    _, meta2 = proto.run_pipeline(modified, cfg)

    # Training and validation must be unchanged, so model/threshold must match.
    assert meta1["model"]["weights"] == pytest.approx(meta2["model"]["weights"])
    assert meta1["model"]["bias"] == pytest.approx(meta2["model"]["bias"])
    assert meta1["model"]["hyperparameters"]["threshold_selected_on_validation"] == pytest.approx(
        meta2["model"]["hyperparameters"]["threshold_selected_on_validation"]
    )
    assert meta1["split"] == meta2["split"]


def test_metadata_records_config_costs_limitations_and_no_order_path() -> None:
    bars = _synthetic_bars()
    metrics, meta = proto.run_pipeline(bars, proto.Config(epochs=200))

    assert meta["status"] == "research_pilot_not_mt5"
    assert meta["result_complete"] is False
    assert meta["order_path"] == "none"
    assert meta["integration"] == "none"
    assert meta["costs"]["included"] is False
    assert meta["costs"]["spread"] == "unknown"
    assert len(meta["features"]) == 4
    assert len(meta["model"]["weights"]) == 4
    assert meta["limitations"]

    train = meta["split"]["train"]
    val = meta["split"]["validation"]
    test = meta["split"]["test"]
    assert train["last_sample"] < val["first_sample"] < test["first_sample"]
    assert train["count"] + val["count"] + test["count"] == meta["data"]["valid_samples"]

    assert set(metrics) >= {"logistic", "ema_v0_long_flat", "no_trade", "test_accuracy_logistic"}
    for name in ("logistic", "ema_v0_long_flat", "no_trade"):
        assert {"net_return", "max_drawdown", "trades", "profit_factor"} <= set(metrics[name])


def test_prototype_has_no_order_or_live_api_path() -> None:
    source = (ROOT / "research" / "ai_prototype" / "prototype.py").read_text(encoding="utf-8")
    forbidden = ["OrderSend", "order_send", "mt5.", "CTrade", "position_open", "trade.Buy", "trade.Sell"]
    for pattern in forbidden:
        assert pattern not in source, pattern
    assert "mode=ro" in source
    assert "mode=rw" not in source


def test_cloned_repos_exist_with_matching_commits_and_are_ignored() -> None:
    data = _catalog()
    clones = [r for r in data["repos"] if r["cloned"]]
    assert len(clones) == 8

    for repo in clones:
        local = ROOT / "research" / "upstream_ai" / repo["local_dir"]
        assert local.is_dir(), local
        assert (local / ".git").exists(), local
        head = subprocess.check_output(
            ["git", "-C", str(local), "rev-parse", "HEAD"], text=True
        ).strip()
        assert head == repo["commit_sha"], repo["repo"]

    assert _git("check-ignore", "-q", "research/upstream_ai").returncode == 0
    tracked = _git("ls-files", "research/upstream_ai").stdout.strip()
    assert tracked == ""


def test_no_runtime_or_binary_files_are_tracked() -> None:
    tracked = _git("ls-files").stdout.splitlines()
    forbidden_suffixes = (".onnx", ".pt", ".keras", ".h5", ".ex5", ".ex4", ".sqlite", ".sqlite3")
    forbidden_names = {"config.local.toml", ".env"}
    forbidden_prefixes = ("data/", "logs/", "research/upstream_ai/", "research/upstream/")

    for path in tracked:
        assert not path.endswith(forbidden_suffixes), path
        assert Path(path).name not in forbidden_names, path
        assert not path.startswith(forbidden_prefixes), path
