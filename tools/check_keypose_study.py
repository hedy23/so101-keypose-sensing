"""Test registration, contracts, interrupted execution and audit without a model."""
from collections import Counter
import csv
import json
from pathlib import Path
import tempfile
from unittest import TestCase, main
from unittest.mock import patch

from keypose_plan import ARMS, SOURCE, ROOT, ARCHIVE_MODEL, DEFAULT_MODEL, plan, run_root
from run_keypose_study import register, remaining, run_scene
from run_astra_study import Astra, decision_contract
from run_registered_astra import episode_key
from audit_astra_packets import audit
from replay_endpoint import check as replay


class Checks(TestCase):
    def test_model_isolation(self):
        self.assertEqual(DEFAULT_MODEL, "gpt-6.3-astra")
        for mode in ("all", "extension"):
            self.assertNotEqual(run_root(mode), run_root(mode, ARCHIVE_MODEL))
            self.assertIn(DEFAULT_MODEL, run_root(mode).name)
        self.assertEqual(run_root("extension", ARCHIVE_MODEL).name, "keypose-extension")
        with tempfile.TemporaryDirectory() as d:
            for model in (DEFAULT_MODEL, ARCHIVE_MODEL):
                agent = Astra(Path(d), 0, condition="F", model=model)
                self.assertEqual(agent.command[agent.command.index("-m") + 1], model)

    def test_plan(self):
        full = plan()
        extension = plan("extension")
        with SOURCE.open(newline="") as stream:
            original = list(csv.DictReader(stream))
        def signature(row):
            return tuple(row[k] for k in ("task", "seed", "fixture", "arm", "wave"))
        self.assertEqual([signature(r) for r in full if r["arm"] in ("A", "C", "E")],
                         list(map(signature, original)))
        self.assertEqual([signature(r) for r in full if r["arm"] in ("AP", "F")],
                         list(map(signature, extension)))
        self.assertEqual(Counter(r["arm"] for r in full), Counter({a: 16 for a in ARMS}))
        for row in full:
            self.assertEqual(episode_key(row).seed, int(row["seed"]))
        for mode, name in (("all", "assignments"), ("extension", "extension")):
            with (ROOT / f"experiments/keypose-study/{name}.csv").open(newline="") as stream:
                self.assertEqual(plan(mode), list(csv.DictReader(stream)))

    def test_schema_isolation(self):
        for task in ("can_transfer", "warm_transfer", "dropper", "thermal_window"):
            for arm in ("AP", "F", "A", "C", "E", "B", "D"):
                _, schema = decision_contract(task, "event", task == "thermal_window", arm)
                fields = schema["properties"]
                self.assertEqual(set(schema["required"]), set(fields))
                self.assertEqual("observe_after" in fields, arm in ("E", "F"))
                self.assertEqual("keyposes" in fields, arm in ("AP", "F"))
                self.assertEqual("execute_sequence" in fields["skill"]["enum"], arm in ("AP", "F"))
                if "keyposes" in fields:
                    item = fields["keyposes"]["items"]
                    self.assertEqual(set(item["required"]), {"xyz_m", "tilt_deg", "roll_deg", "gap_mm"})
                    self.assertFalse(item["additionalProperties"])

    def test_runner_and_replay(self):
        # Synthetic controller issues a valid grip and then an unreachable pose.
        # The second turn sees the updated state and stops. No token receipts are made.
        def decide(agent, prompt, images):
            self.assertEqual(agent.command[agent.command.index("-m") + 1], DEFAULT_MODEL)
            packet = json.loads(prompt)
            if packet["earlier_public_turns"]:
                now = packet["latest_observation"]
                self.assertEqual(now["sequence"]["completed_actions"], 1)
                self.assertEqual(now["sequence"]["failed_keypose"], 2)
                self.assertEqual(bool(now["sensors"]), "observe_after" not in packet["mission"]["commands"])
                command = {"skill": "give_up"}
            else:
                command = {"skill": "execute_sequence",
                           "keyposes": [{"gap_mm": 55}, {"xyz_m": [1., 1., 1.]}, {"gap_mm": 30}]}
                if "observe_after" in packet["mission"]["commands"]:
                    command["observe_after"] = ["feel_contact"]
            return {"action": command, "wall_s": 0., "usage": None}

        with tempfile.TemporaryDirectory() as tmp, patch.object(Astra, "decide", decide), \
                patch("run_keypose_study.subprocess.check_output", return_value="test-only"):
            root = Path(tmp)
            rows = plan("extension")
            register(root, "extension", rows, 1)
            self.assertEqual(json.loads((root / "manifest.json").read_bytes())["model"], DEFAULT_MODEL)
            with self.assertRaises(RuntimeError):
                register(root, "extension", rows, 1, ARCHIVE_MODEL)
            group = rows[:2]
            self.assertEqual(remaining(root, group), group)
            run_scene((root, group))
            self.assertEqual(remaining(root, group), [])
            folder = root / group[0]["task"]
            stats = audit(folder)
            self.assertEqual((stats["attempts"], stats["receipts"]), (4, 0))
            for row in group:
                review = replay(folder / (row["seed"] + "-" + row["arm"]))
                self.assertEqual(review["replayed_actions"], 2)
            (folder / (group[0]["seed"] + "-" + group[0]["arm"]) / "result.json").unlink()
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                remaining(root, group)


if __name__ == "__main__":
    main()
