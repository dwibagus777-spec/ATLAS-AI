from __future__ import annotations

import ast
import unittest
from pathlib import Path

from atlas.mt5_client import Mt5ReadOnlyClient, ReadOnlyViolation, _ReadOnlyMT5

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {
    "order_send",
    "order_check",
    "trade_request",
    "position_close",
    "positions_close",
    "position_modify",
    "order_modify",
    "order_send_async",
}


class ReadonlyTests(unittest.TestCase):
    def test_no_order_functions_called_in_source(self):
        files = list((ROOT / "atlas").rglob("*.py")) + [ROOT / "run.py"]
        offenders: list[str] = []
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
                    if name in FORBIDDEN:
                        offenders.append(f"{path.name}:{node.lineno} -> {name}")
        self.assertEqual(offenders, [], f"Fungsi order ditemukan: {offenders}")

    def test_client_has_no_order_methods(self):
        for name in FORBIDDEN:
            self.assertFalse(hasattr(Mt5ReadOnlyClient, name), name)

    def test_proxy_blocks_unknown_mt5_functions(self):
        class Dummy:
            def initialize(self):
                return True

            def order_send(self):
                raise AssertionError("order_send should not be reachable")

        proxy = _ReadOnlyMT5(Dummy())
        self.assertTrue(proxy.initialize())
        with self.assertRaises(ReadOnlyViolation):
            proxy.order_send  # noqa: B018 - akses secara sengaja


if __name__ == "__main__":
    unittest.main()