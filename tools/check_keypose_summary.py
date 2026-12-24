"""Exercise both report modes with synthetic CLI ledgers, no simulation or model."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from keypose_plan import plan
from summarize_keypose_study import summarize
from export_keypose_calls import action_fields, decision
from keypose_diagnostics import analyze, load, write
from keypose_results import report, page
from keypose_site import build, INDEX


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

    def test_decision_privacy(self):
        for raw in ({"skill": "move", "xyz_m": ["local", 1, 2]},
                    {"skill": "look_left", "notes": "local"},
                    {"skill": "execute_sequence", "keyposes": [{"gap_mm": "local"}]},
                    {"skill": "move", "xyz_m": [1, 2, 3], "observe_after": ["local"]}):
            self.assertFalse(action_fields(raw, "warm_transfer", "F")[1])

    def test_public_reports(self):
        fixture(self.root, "extension")
        tables = summarize(self.root, "extension")
        for name, rows in tables.items():
            write(self.root / f"keypose-{name}.csv", rows)
        calls = []
        for row in plan("extension"):
            task, seed, arm = (row[k] for k in ("task", "seed", "arm"))
            case = self.root / task / f"{seed}-{arm}"
            turn = json.loads((case / "turns.jsonl").read_bytes())
            turn.update(action=dict(skill="execute_sequence", keyposes=[dict(gap_mm=20), dict(gap_mm=30)]),
                        result=dict(sequence=dict(completed_keyposes=1),error="local"),
                        simulation_before_s=0.0, simulation_after_s=0.5, wall_s=1.0)
            calls.append(decision(task, seed, arm, 1, turn))
        write(self.root / "calls.csv", calls)
        self.assertNotIn("local", (self.root / "calls.csv").read_text())
        comparisons, sequences = analyze(load(self.root))
        self.assertEqual((len(comparisons), len(sequences)), (25, 10))
        self.assertEqual(sequences[0]["requested_keyposes"], 32)
        self.assertEqual(sequences[0]["completed_keyposes"], 16)
        for r in comparisons:
            self.assertAlmostEqual(r["calls_component"] + r["mean_component"], r["total_difference"])
        rows = report(self.root)
        html = page(rows)
        self.assertNotIn("미측정", html)
        self.assertIn("1,667,533", html)
        site = build(INDEX.read_text(encoding="utf-8"), rows)
        self.assertEqual(build(site, rows), site)
        write(self.root / "calls.csv", calls[:-1])
        with self.assertRaises(ValueError):
            load(self.root)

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
