"""Replay completed A′ and F episodes through MuJoCo to build the local decision viewer."""
import argparse
import base64
import csv
import hashlib
import io
import json
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

import mujoco
import numpy as np

from keypose_plan import ROOT, plan, run_root
from replay_endpoint import check
from capture_lab_tasks import VIEWS
from preview_rig import render_view
from sensors import visual_options
from summarize_keypose_study import measured

VIEW = {"can_transfer": "transport", "warm_transfer": "transport", "thermal_window": "thermal_strip",
        "dropper": "dropper"}
HERE = Path(__file__).resolve().parent
PUBLIC = ROOT / "experiments/keypose-study"
DOCS = ROOT / "docs/keypose-study"


class Observer:
    """Use the original study camera, never insert a reading into the policy's input."""

    def __init__(self, stack, task):
        self.stack = stack
        target, eye, lens = VIEWS[VIEW[task]][0]
        self.view = (np.array(eye), target, [0, 0, 1], lens)
        self.frames = []
        self.images = []
        self.turns = []

    def attach(self, bench):
        self.bench = bench
        self.options = visual_options()
        self.renderer = self.stack.enter_context(mujoco.Renderer(bench.model, width=512, height=288))
        advance = bench.advance
        self.capture()
        step = max(1, round(bench.hz / 3))

        def record(steps):
            while steps > 0:
                n = min(steps, step - (bench.steps - self.tick))
                advance(n)
                steps -= n
                if bench.steps - self.tick >= step:
                    self.capture()
        bench.advance = record

    def capture(self):
        if self.frames and self.tick == self.bench.steps:
            return len(self.frames) - 1
        self.tick = self.bench.steps
        image = render_view(self.renderer, self.bench.data, self.options, *self.view)
        encoded = io.BytesIO()
        image.save(encoded, "WEBP", quality=80, method=4)
        value = base64.b64encode(encoded.getvalue()).decode("ascii")
        if not self.images or self.images[-1] != value:
            self.images.append(value)
        self.frames.append([round(self.bench.data.time, 6), len(self.images) - 1])
        return len(self.frames) - 1

    def decision(self, turn):
        if turn["index"] != len(self.turns) + 1:
            raise ValueError("Nonconsecutive decisions")
        self.turns.append(self.capture())


def render(case, row, cache):
    ep = measured(case, row["arm"], row["seed"])
    if ep["outcome"] == "infrastructure_error":
        raise ValueError(f"Unresolved transport error in {case.name}")
    digest = hashlib.sha256()
    for path in (Path(__file__), case.parents[1] / "manifest.json", case.parent / "manifest.json",
                 case / "result.json", case / "turns.jsonl"):
        digest.update(path.read_bytes())
    dest = cache / (case.name + "-" + digest.hexdigest() + ".json")
    if dest.exists():
        return json.loads(dest.read_bytes())
    print(f"Replaying {case.name} ({ep['calls']} decisions)", flush=True)
    with ExitStack() as stack:
        camera = Observer(stack, row["task"])
        report = check(case, camera)
        camera.turns.append(camera.capture())
    if (len(camera.turns) != ep["calls"] + 1 or report["recorded_outcome"] != ep["outcome"]
            or not camera.frames or not camera.images):
        raise ValueError(f"Failed replay: {case.name}")
    record = dict(task=row["task"], seed=row["seed"], arm=row["arm"], outcome=ep["outcome"],
                  frames=camera.frames, images=camera.images, bounds=camera.turns,
                  tokens=ep["input_tokens"] + ep["output_tokens"])
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, separators=(",", ":")), encoding="utf-8")
    tmp.replace(dest)
    return record


def combine(records, calls_path):
    calls = defaultdict(list)
    with calls_path.open(encoding="utf-8-sig", newline="") as stream:
        for c in csv.DictReader(stream):
            if int(c["input_tokens"]) + int(c["output_tokens"]) != int(c["total_tokens"]):
                raise ValueError("Inconsistent usage")
            calls[c["task"], c["seed"], c["arm"]].append(c)
    for r in records:
        group = calls.pop((r["task"], r["seed"], r["arm"]))
        if (len(group) != len(r["bounds"]) - 1 or sum(int(c["total_tokens"]) for c in group) != r["tokens"]):
            raise ValueError("Totals do not match replay")
        r["calls"] = []
        for i, c in enumerate(group):
            a, b = r["bounds"][i:i+2]
            if (int(c["call"]) != i+1 or abs(float(c["simulation_before_s"]) - r["frames"][a][0]) > 1e-5
                    or abs(float(c["simulation_after_s"]) - r["frames"][b][0]) > 1e-5):
                raise ValueError("Replay clock differs from public call record")
            r["calls"].append(dict(skill=c["skill"], action=json.loads(c["action_json"] or "{}"),
                                   error=int(c["error"]), sensors=c["sensors"].split("|") if c["sensors"] else [],
                                   completed=int(c["keyposes_completed"]), wall=round(float(c["model_wall_s"]), 2),
                                   input=int(c["input_tokens"]), output=int(c["output_tokens"])))
    if calls:
        raise ValueError("Extra ledger entries")
    data = json.dumps(records, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (HERE / "keypose_actions.html").read_text(encoding="utf-8")
    if template.count("__EPISODES__") != 1:
        raise ValueError("Expected one data insertion point")
    return template.replace("__EPISODES__", data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=run_root("extension"))
    p.add_argument("--calls", type=Path, default=PUBLIC / "calls.csv")
    p.add_argument("--out", type=Path, default=DOCS / "actions.html")
    p.add_argument("--cache-only", action="store_true", help="Render completed episodes without publishing a page")
    args = p.parse_args()
    if not __debug__:
        p.error("Enable replay assertions by running Python without -O.")
    root = args.root.resolve()
    schedule = plan("extension")
    meta = json.loads((root / "manifest.json").read_bytes())
    if meta["mode"] != "extension" or meta["plan"] != schedule:
        p.error("Requires the registered 32-slot extension")
    cache = root / "observer"
    cache.mkdir(exist_ok=True)
    records = []
    for row in schedule:
        case = root / row["task"] / (row["seed"] + "-" + row["arm"])
        if args.cache_only and not (case / "result.json").is_file():
            continue
        records.append(render(case, row, cache))
    print(f"{len(records)} episodes, {sum(len(r['frames']) for r in records)} frames")
    if not args.cache_only:
        page = combine(records, args.calls)
        args.out.write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
