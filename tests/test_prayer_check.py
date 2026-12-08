import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prayer_check  # noqa: E402


class OneBadCountry(unittest.TestCase):
    def test_it_keeps_its_old_values_without_blocking_the_others(self):
        def adapt(code, country, problems):
            if code == "AA":
                problems.append("AA: spread too large")
            if code == "BB":
                raise SystemExit("BB: only 3 comparable days")
            return {"minutes": "new"}, {}

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            registry = {c: {"night_rule": True} for c in ("AA", "BB", "CC")}
            (root / "registry.json").write_text(json.dumps({"countries": registry}))
            old = {c: {"minutes": "old"} for c in registry}
            (root / "tune.json").write_text(json.dumps(
                {"_version": "1.0.0", "countries": {}, "adapted": old}))

            with mock.patch.multiple(prayer_check, REGISTRY=root / "registry.json",
                                     TUNE=root / "tune.json", REPORTS=root / "reports",
                                     adapt=adapt), \
                    mock.patch.object(sys, "argv", ["prayer_check.py"]), \
                    self.assertRaises(SystemExit) as stop:
                prayer_check.main()

            saved = json.loads((root / "tune.json").read_text())
            self.assertEqual(saved["adapted"], {"AA": {"minutes": "old"}, "BB": {"minutes": "old"},
                                                "CC": {"minutes": "new"}})
            self.assertEqual(saved["_version"], "1.0.1")
            self.assertEqual(stop.exception.code, 1)
            self.assertFalse((root / "reports" / "AA.json").exists())


if __name__ == "__main__":
    unittest.main()
