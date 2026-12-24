"""Offline checks for the real Skillbook dispatcher using a recording Bench."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "environment"))
from keypose_sequence import SequenceRejected

CHANNELS = ["rgb_left", "rgb_right", "wrist_rgb", "depth", "touch_left", "touch_right", "thermal", "audio"]
# Stub the physics dependencies only. No renderer or model connection is needed.
with patch.dict(sys.modules, {
    "lab_tasks": SimpleNamespace(PULSE_PROFILES=(), TASKS={}, THERMAL_ROI=()),
    "pilot": SimpleNamespace(EpisodeKey=None, GOAL="", LEGEND="", SPACING=(), VISIBILITY=()),
    "pilot_console": SimpleNamespace(Bench=None, CHANNELS=tuple(CHANNELS)),
}):
    from skillbook import Skillbook


class RecordingBench:
    def __init__(self, reject_at=None):
        self.commands = []
        self.reject_at = reject_at

    def robot_state(self):
        return {"sim_t_s": len(self.commands)}

    def equipment(self):
        return {}

    def execute(self, cmd):
        if len(self.commands) == self.reject_at:
            raise ValueError("IK target outside tolerance")
        self.commands.append(cmd)
        return {**self.robot_state(), "sensors": {s: {"t_s": len(self.commands)} for s in cmd["sensors"]}}


MOVE = {"xyz_m": [.19, .04, .10], "tilt_deg": -10, "roll_deg": -87}
GRIP = {"gap_mm": 32}


def sequence(*poses, **extra):
    return {"skill": "execute_sequence", "keyposes": list(poses), **extra}


class SequenceTests(unittest.TestCase):
    def test_condition_boundaries(self):
        for condition in ("A", "B", "C", "D", "E", "AP", "F"):
            book = Skillbook(RecordingBench(), condition)
            greeting = book.greeting()
            self.assertEqual("initial" in greeting, condition in ("A", "AP"))
            self.assertEqual("execute_sequence" in greeting["skills"], condition in ("AP", "F"))
            if condition not in ("AP", "F"):
                with self.assertRaises(ValueError):
                    book.step(sequence(MOVE))

    def test_endpoint_and_order(self):
        for condition in ("AP", "F"):
            bench = RecordingBench()
            options = {} if condition == "AP" else {"observe_after": ["feel_contact", "listen", "feel_contact"]}
            sensors = CHANNELS if condition == "AP" else ["touch_left", "touch_right", "audio"]
            packet = Skillbook(bench, condition).step(sequence(MOVE, {**MOVE, **GRIP}, GRIP, **options))
            self.assertEqual(bench.commands, [
                {"op": "act", "sensors": [], **MOVE}, {"op": "act", "sensors": [], **MOVE},
                {"op": "act", "sensors": [], **GRIP}, {"op": "act", "sensors": sensors, **GRIP},
            ])
            self.assertEqual(packet["sequence"], {"completed_keyposes": 3, "completed_actions": 4})
            self.assertEqual(list(packet["sensors"]), sensors)
            self.assertEqual(packet["sim_t_s"], 4)

    def test_null_placeholders_and_single_pose_parity(self):
        for base, arm in (("A", "AP"), ("E", "F")):
            for skill, fields in (("move", MOVE), ("set_grip", GRIP)):
                pose = dict.fromkeys([*MOVE, *GRIP]) | fields
                packet = Skillbook(RecordingBench(), arm).step(sequence(pose))
                packet.pop("sequence")
                reference = Skillbook(RecordingBench(), base).step({"skill": skill, **fields})
                self.assertEqual(packet, reference)

    def test_bad_requests_never_move(self):
        bench = RecordingBench()
        bad = [None, {}, {"gap_mm": -1}, {"gap_mm": 83}, {"gap_mm": True},
               {"gap_mm": 30, "tilt_deg": 2}, {"xyz_m": [0, 1]}, {"xyz_m": [0, 1, float("nan")]},
               {**MOVE, "roll_deg": float("inf")}, {**MOVE, "skill": "finish"}, {**MOVE, "observe_after": []}]
        requests = [sequence(), sequence(*[MOVE] * 4), sequence(MOVE, observe_after=["finish"]),
                    sequence(MOVE, observe_after="listen"), sequence(MOVE, gap_mm=20)]
        for req in requests + [sequence(MOVE, pose) for pose in bad]:
            with self.subTest(req=req), self.assertRaises(ValueError):
                Skillbook(bench, "F").step(req)
        with self.assertRaises(ValueError):
            Skillbook(bench, "AP").step(sequence(MOVE, observe_after=[]))
        self.assertEqual(bench.commands, [])

    def test_stop_at_first_rejection(self):
        for at, failed_pose, failed_skill in ((0, 1, "move"), (1, 1, "set_grip"), (2, 2, "move")):
            bench = RecordingBench(reject_at=at)
            with self.assertRaisesRegex(SequenceRejected, "IK target") as caught:
                Skillbook(bench, "F").step(sequence({**MOVE, **GRIP}, MOVE, observe_after=["listen"]))
            self.assertEqual(caught.exception.sequence, {
                "completed_actions": at, "completed_keyposes": failed_pose - 1,
                "failed_keypose": failed_pose, "failed_skill": failed_skill,
            })
            self.assertEqual(len(bench.commands), at)
            self.assertTrue(all(not cmd["sensors"] for cmd in bench.commands))


if __name__ == "__main__":
    unittest.main()
