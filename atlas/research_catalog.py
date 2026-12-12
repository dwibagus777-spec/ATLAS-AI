"""Katalog riset strategi ATLAS (read-only, tanpa jalur trading).

Katalog ini dibaca dari research/strategy_catalog.json. Fungsi di sini hanya
menyajikan metadata dan keputusan audit; tidak membuat order, tidak membuka
koneksi MT5, dan tidak mengaktifkan strategi apa pun untuk live.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = PROJECT_ROOT / "research" / "strategy_catalog.json"

ALLOWED_STATUS = {"found", "audited", "adapted", "compiled", "tested"}
ALLOWED_LICENSES = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "GPL-3.0-only", "MPL-2.0"}
DECISIONS = {"accept", "reject"}
USAGES = {"research_adaptation_only", "reference_only", "none"}

BLOCKING_RISK_KEYS = ("grid", "martingale", "recovery", "averaging")
REQUIRED_RISK_KEYS = (
    "grid",
    "martingale",
    "recovery",
    "averaging",
    "lot_cap",
    "stop_loss_present",
    "stop_loss_ignorable",
    "take_profit_ignorable",
    "network_calls",
    "credentials",
    "binary_download",
)
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class CatalogError(ValueError):
    """Katalog riset tidak valid atau tidak dapat dibaca."""


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise CatalogError(f"{label} harus objek JSON.")
    return value


def _require_list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise CatalogError(f"{label} harus array JSON.")
    return value


def _require_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CatalogError(f"{label} wajib diisi string non-kosong.")
    return value.strip()


def load_catalog(path: str | Path | None = None) -> dict[str, Any]:
    """Buka dan validasi katalog. Tolak seluruh katalog bila ada kesalahan struktural."""
    catalog_path = Path(path) if path is not None else CATALOG_PATH
    try:
        raw = catalog_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CatalogError(f"Tidak dapat membaca katalog riset: {catalog_path} ({exc})") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogError(f"Katalog riset bukan JSON valid: {exc}") from exc
    validate_catalog(data)
    return data


def validate_catalog(data: Any) -> list[str]:
    """Kembalikan daftar kesalahan; kosong berarti katalog valid."""
    errors: list[str] = []
    root = _require_mapping(data, "Katalog")

    _require_string(root.get("catalog_version"), "catalog_version")
    audited_at = _require_string(root.get("audited_at"), "audited_at")
    if not DATE_RE.match(audited_at):
        errors.append("audited_at harus format YYYY-MM-DD.")

    candidates = _require_list(root.get("candidates"), "candidates")
    if not candidates:
        errors.append("candidates tidak boleh kosong.")

    seen_ids: set[str] = set()
    for index, raw_candidate in enumerate(candidates):
        label = f"candidates[{index}]"
        candidate = _require_mapping(raw_candidate, label)
        cid = _require_string(candidate.get("id"), f"{label}.id")
        if cid in seen_ids:
            errors.append(f"duplicate candidate id: {cid}")
        seen_ids.add(cid)

        _require_string(candidate.get("name"), f"{label}.name")
        url = _require_string(candidate.get("url"), f"{label}.url")
        if not url.startswith("https://github.com/"):
            errors.append(f"{cid}.url harus https://github.com/...")
        sha = _require_string(candidate.get("commit_sha"), f"{label}.commit_sha")
        if not SHA_RE.match(sha):
            errors.append(f"{cid}.commit_sha harus 40 karakter hex.")
        audited = _require_string(candidate.get("audited_at"), f"{label}.audited_at")
        if not DATE_RE.match(audited):
            errors.append(f"{cid}.audited_at harus format YYYY-MM-DD.")

        license_info = _require_mapping(candidate.get("license"), f"{label}.license")
        lic_id = _require_string(license_info.get("id"), f"{label}.license.id")
        if lic_id not in ALLOWED_LICENSES:
            errors.append(f"{cid}.license.id tidak dikenal/ tidak jelas: {lic_id!r}")
        _require_string(license_info.get("spdx"), f"{label}.license.spdx")
        _require_string(license_info.get("file"), f"{label}.license.file")
        _require_string(license_info.get("copyright"), f"{label}.license.copyright")

        _require_string(candidate.get("strategy_type"), f"{label}.strategy_type")
        _require_list(candidate.get("strategies"), f"{label}.strategies")
        _require_list(candidate.get("instruments_timeframes"), f"{label}.instruments_timeframes")
        rules = _require_mapping(candidate.get("rules"), f"{label}.rules")
        for key in ("entry", "exit", "stop_loss", "take_profit", "position_sizing"):
            _require_string(rules.get(key), f"{label}.rules.{key}")

        status = _require_string(candidate.get("status"), f"{label}.status")
        if status not in ALLOWED_STATUS:
            errors.append(f"{cid}.status tidak diizinkan: {status!r}")
        decision = _require_string(candidate.get("decision"), f"{label}.decision")
        if decision not in DECISIONS:
            errors.append(f"{cid}.decision harus 'accept' atau 'reject'.")
        usage = _require_string(candidate.get("usage"), f"{label}.usage")
        if usage not in USAGES:
            errors.append(f"{cid}.usage tidak diizinkan: {usage!r}")
        _require_string(candidate.get("decision_reason"), f"{label}.decision_reason")
        _require_string(candidate.get("atlas_integration"), f"{label}.atlas_integration")
        blockers = _require_list(candidate.get("blockers"), f"{label}.blockers")
        for item in blockers:
            _require_string(item, f"{label}.blockers[]")

        audit = _require_mapping(candidate.get("audit"), f"{label}.audit")
        findings = _require_list(audit.get("findings"), f"{label}.audit.findings")
        if not findings:
            errors.append(f"{cid}.audit.findings tidak boleh kosong.")
        for finding_index, raw_finding in enumerate(findings):
            finding = _require_mapping(raw_finding, f"{label}.audit.findings[{finding_index}]")
            _require_string(finding.get("id"), f"{label}.audit.findings[{finding_index}].id")
            _require_string(finding.get("title"), f"{label}.audit.findings[{finding_index}].title")
            _require_string(finding.get("evidence"), f"{label}.audit.findings[{finding_index}].evidence")

        risks = _require_mapping(audit.get("risks_checked"), f"{label}.audit.risks_checked")
        for key in REQUIRED_RISK_KEYS:
            if key not in risks:
                errors.append(f"{cid}.audit.risks_checked.{key} wajib ada.")
                continue
            if not isinstance(risks[key], bool):
                errors.append(f"{cid}.audit.risks_checked.{key} harus boolean.")

        blocking = [key for key in BLOCKING_RISK_KEYS if risks.get(key) is True]
        if blocking and decision != "reject":
            errors.append(
                f"{cid}: strategi berisiko {', '.join(blocking)} wajib decision 'reject'."
            )
        if risks.get("stop_loss_ignorable") is True and decision != "reject":
            errors.append(f"{cid}: SL yang bisa diabaikan wajib decision 'reject'.")
        if risks.get("take_profit_ignorable") is True and decision != "reject":
            errors.append(f"{cid}: TP yang bisa diabaikan wajib decision 'reject'.")
        if risks.get("lot_cap") is False and decision != "reject":
            errors.append(f"{cid}: lot tanpa cap wajib decision 'reject'.")

        if status == "tested":
            evidence = _require_mapping(audit.get("backtest_evidence"), f"{label}.audit.backtest_evidence")
            for key in ("report_path", "model", "from_date", "to_date", "trades"):
                if key not in evidence:
                    errors.append(f"{cid}.status tested butuh audit.backtest_evidence.{key}.")
        if status == "compiled":
            evidence = _require_mapping(audit.get("compiled_evidence"), f"{label}.audit.compiled_evidence")
            for key in ("ex5_path", "compiler"):
                if key not in evidence:
                    errors.append(f"{cid}.status compiled butuh audit.compiled_evidence.{key}.")

    return errors


def _candidate_summary(candidate: dict[str, Any]) -> dict[str, Any]:
    risks = candidate["audit"]["risks_checked"]
    blockers = list(candidate.get("blockers", []))
    ready = (
        candidate["decision"] == "accept"
        and candidate["status"] in {"adapted", "compiled", "tested"}
        and not blockers
    )
    return {
        "id": candidate["id"],
        "name": candidate["name"],
        "url": candidate["url"],
        "commit_sha": candidate["commit_sha"],
        "audited_at": candidate["audited_at"],
        "license_id": candidate["license"]["id"],
        "status": candidate["status"],
        "decision": candidate["decision"],
        "usage": candidate["usage"],
        "ready_for_tester": bool(ready),
        "live_enabled": False,
        "strategy_type": candidate["strategy_type"],
        "decision_reason": candidate["decision_reason"],
        "blockers": blockers,
        "risk_flags": {
            key: risks.get(key) for key in BLOCKING_RISK_KEYS + ("lot_cap", "stop_loss_ignorable")
        },
        "atlas_integration": candidate["atlas_integration"],
        "adaptation": candidate.get("atlas_adaptation"),
    }


def research_payload(catalog_path: str | Path | None = None) -> dict[str, Any]:
    """Payload untuk /api/lab/research. Tetap read-only dan tidak ada order."""
    try:
        data = load_catalog(catalog_path)
    except CatalogError as exc:
        return {
            "catalog_version": None,
            "audited_at": None,
            "live_enabled": False,
            "available": False,
            "error": str(exc),
            "candidates": [],
        }
    candidates = [_candidate_summary(candidate) for candidate in data["candidates"]]
    return {
        "catalog_version": data["catalog_version"],
        "audited_at": data["audited_at"],
        "live_enabled": False,
        "available": True,
        "note": (
            "Katalog riset read-only. Kandidat tidak aktif di live, tidak dihubungkan "
            "ke monitor, dan tidak ada jalur order. Uji hanya di Strategy Tester terisolasi."
        ),
        "candidates": candidates,
    }