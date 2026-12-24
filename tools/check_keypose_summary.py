"""Exercise both report modes with synthetic CLI ledgers, no simulation or model."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from keypose_plan import plan
from summarize_keypose_study import summarize


def fixture(root, mode):
    for row in plan(mode):
        arm, seed = row["arm"], row["seed"]
        case = root / row["task"] / f"{seed}-{arm}"
        case.mkdir(parents=True)
        outcome = "failed" if arm == "F" else "success"
        result = dict(key={"seed": int(seed)}, condition=arm, calls=1, outcome=outcome, reason=outcome)
        (case / "result.json").write_text(json.dumps(result))
        usage = dict(input_tokens=100, output_tokens=10, reasoning_output_tokens=8,
                     cached_input_tokens=60, cache_write_input_tokens=0)
        call = dict(index=1, usage=usage, receipt=dict(type="turn.completed", usage=usage))
        (case / "turns.jsonl").write_text(json.dumps(call) + "\n")
    return case


class SummaryChecks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_all(self):
        fixture(self.root, "all")
        reports = summarize(self.root, "all")
        self.assertEqual(len(reports["episodes"]), 80)
        self.assertEqual(len(reports["pairs"]), 80)
        failed = next(r for r in reports["summary"] if r["arm"] == "F" and r["task"] == "all")
        self.assertEqual((failed["failed"], failed["total_tokens"]), (16, 1760))
        self.assertIsNone(failed["tokens_per_success"])
        self.assertAlmostEqual(float(failed["estimated_usd"]), 16 * .000744)
        self.assertTrue(all(r["total_tokens"] == 0 for r in reports["pairs"]))

    def test_extension(self):
        case = fixture(self.root, "extension")
        reports = summarize(self.root, "extension")
        totals = {r["arm"]: r for r in reports["summary"] if r["task"] == "all"}
        self.assertEqual(totals["A"]["total_tokens"], 1667533)
        self.assertEqual(totals["E"]["total_tokens"], 2110554)
        self.assertNotEqual(totals["AP"]["source"], totals["A"]["source"])
        ledger = case / "turns.jsonl"
        call = json.loads(ledger.read_text())
        for usage in (call["usage"], call["receipt"]["usage"]):
            del usage["cached_input_tokens"]
        ledger.write_text(json.dumps(call))
        self.assertIsNone(summarize(self.root, "extension")["episodes"][-1]["estimated_usd"])
        del call["receipt"]
        ledger.write_text(json.dumps(call))
        with self.assertRaisesRegex(ValueError, "receipt"):
            summarize(self.root, "extension")
        ledger.unlink()
        with self.assertRaises(FileNotFoundError):
            summarize(self.root, "extension")


if __name__ == "__main__":
    unittest.main()
