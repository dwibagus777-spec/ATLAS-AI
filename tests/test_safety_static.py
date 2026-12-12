from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
EA_SOURCE = PROJECT / "experts" / "ATLAS_EMA_Trend_Pullback_v0.mq5"
MANIFEST = PROJECT / "experts" / "ATLAS_EMA_Trend_Pullback_v0.rules.json"


class SafetyStaticTests(unittest.TestCase):
    def test_ea_source_has_tester_guard_and_no_grid_logic(self):
        source = EA_SOURCE.read_text(encoding="utf-8")
        self.assertIn("MQLInfoInteger(MQL_TESTER)", source)
        self.assertIn("return INIT_FAILED", source)
        self.assertIn("#property tester_only", source)
        self.assertNotIn("MaxLayers", source)
        self.assertNotIn("martingale", source.lower())
        self.assertNotRegex(source, r"(?i)\b(OrderSend|OrderSendAsync|PositionOpen)\s*\(")
        self.assertNotRegex(source, r"(?i)\bfor\s*\([^;]*\b(?:MaxLayers|multiplier|grid)\b")

    def test_manifest_declares_research_only_and_no_repeat_grid(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertIn("Research Only", manifest["name"])
        self.assertIn("bukan strategi tervalidasi", manifest["disclaimer"].lower())
        self.assertIn("tanpa", manifest["repeat_position_rule"].lower())
        self.assertIn("grid", manifest["repeat_position_rule"].lower())
        self.assertGreaterEqual(manifest["inputs"]["InpRiskPercent"]["max"], 0.5)
        self.assertEqual(manifest["inputs"]["InpRiskPercent"]["max"], 0.5)

    def test_live_application_has_no_order_facing_api(self):
        forbidden = (
            r"\bOrderSend\s*\(",
            r"\bOrderSendAsync\s*\(",
            r"\bOrderModify\s*\(",
            r"\bPositionOpen\s*\(",
            r"\bmt5\.order_send\s*\(",
            r"\bCTrade\b",
            r"\btrade\.(Buy|Sell|PositionClose)\s*\(",
        )
        for path in sorted((PROJECT / "atlas").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            for pattern in forbidden:
                self.assertIsNone(
                    re.search(pattern, text),
                    f"{path.name} memuat jalur order: {pattern}",
                )


if __name__ == "__main__":
    unittest.main()