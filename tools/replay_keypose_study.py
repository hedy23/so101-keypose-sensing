"""Offline only: coalesce recorded actions and compare their MuJoCo endpoints."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import tempfile

from keypose_plan import ROOT, plan
from run_astra_study import Bench, Skillbook
from run_registered_astra import episode_key
from keypose_sequence import MAX_KEYPOSES
from keypose_replay_view import publish

BASE = {"AP": "A", "F": "E"}
LEDGERS = ROOT / "docs/sensing-feedback/executions"
ORDER = ("A", "AP", "C", "E", "F")


def groups(turns, bundle):
    """Oracle grouping for parity tests only. Never give these commands to the live agent."""
    i = 0
    while i < len(turns):
        row = turns[i]
        action = json.loads(row["command_json"])
        if not bundle or row["error"] or row["skill"] != "move":
            yield i, i, action
            i += 1
            continue
        start, targets = i, []
        while (i < len(turns) and turns[i]["skill"] == "move"
               and not turns[i]["error"] and len(targets) < MAX_KEYPOSES):
            action = json.loads(turns[i]["command_json"])
            targets.append({k: v for k, v in action.items() if k not in ("skill", "observe_after")})
            i += 1
        if i < len(turns) and turns[i]["skill"] == "set_grip" and not turns[i]["error"]:
            action = json.loads(turns[i]["command_json"])
            targets[-1]["gap_mm"] = action["gap_mm"]
            i += 1
        if i > start + 1:
            command = dict(skill="execute_sequence", keyposes=targets)
            if "observe_after" in action:
                command["observe_after"] = action["observe_after"]
        else:
            command = action
        yield start, i-1, command


def fingerprint(bench):
    digest = hashlib.sha256()
    for item in (bench.data.qpos, bench.data.qvel, bench.data.ctrl):
        digest.update(item.tobytes())
    return digest.hexdigest()


def replay(row, arm, folder):
    task, seed = row["task"], row["seed"]
    source = LEDGERS / task / (seed + "-" + BASE.get(arm, arm)) / "calls.csv"
    with source.open(encoding="utf-8", newline="") as stream:
        turns = list(csv.DictReader(stream))
    if not turns or [int(t["call"]) for t in turns] != list(range(1, len(turns)+1)):
        raise ValueError(f"Bad ledger: {source}")
    key = episode_key(row)
    bench = Bench(key, folder, task=getattr(key, "task", None),
                  thermal_profile=getattr(key, "fixture_profile", getattr(key, "thermal_profile", "warming")))
    book = Skillbook(bench, arm, getattr(key, "task", None), "event", task == "thermal_window")
    rejected = requests = 0
    outcome = "timeout"
    try:
        book.greeting()
        for start, end, action in groups(turns, arm in BASE):
            requests += 1
            if abs(bench.data.time - float(turns[start]["before_sim_s"])) > 1e-5:
                raise ValueError(f"{seed}-{arm} time mismatch before #{start+1}")
            try:
                packet = book.step(action)
            except (ValueError, KeyError, TypeError) as exc:
                if not turns[end]["error"] or start != end:
                    raise
                rejected += 1
                packet = {}
            else:
                if turns[end]["error"]:
                    raise ValueError(f"{seed}-{arm} expected rejection at #{end+1}")
            if abs(bench.data.time - float(turns[end]["after_sim_s"])) > 1e-5:
                raise ValueError(f"{seed}-{arm} time mismatch after #{end+1}")
            if packet.get("terminal"):
                if end != len(turns)-1:
                    raise ValueError("Premature terminal command")
                outcome = "success" if packet["success"] else "failed"
        # Observer-only image after grading. No camera bytes are routed to a model.
        image = Path(bench.packet(["rgb_left"])["rgb_left"]["image"]).read_bytes()
        return dict(task=task, seed=seed, arm=arm, requests=requests, original_requests=len(turns),
                    sim_s=round(bench.data.time, 6), state_sha256=fingerprint(bench),
                    matched=None, outcome=outcome, rejected=rejected, image=image)
    finally:
        bench.camera.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "runs/keypose-check/replay.html")
    args = parser.parse_args()
    out = args.out
    out.parent.mkdir(exist_ok=True, parents=True)
    path = out.with_suffix(".csv")
    records = []
    fixtures = [row for row in plan() if row["arm"] == "A"]
    with path.open("x", newline="", encoding="utf-8") as stream:
        try:
            for row in fixtures:
                baseline = {}
                for arm in ORDER:
                    active = dict(task=row["task"], seed=row["seed"], arm=arm)
                    publish(out, records, active)
                    print(row["task"], row["seed"], arm, flush=True)
                    with tempfile.TemporaryDirectory() as temp:
                        record = replay(row, arm, Path(temp))
                    if arm in BASE:
                        reference = baseline[BASE[arm]]
                        record["matched"] = all(record[k] == reference[k] for k in
                                                ("sim_s", "state_sha256", "outcome", "rejected"))
                    else:
                        baseline[arm] = record
                    if not records:
                        writer = csv.DictWriter(stream, fieldnames=[k for k in record if k != "image"],
                                                extrasaction="ignore", lineterminator="\n")
                        writer.writeheader()
                    records.append(record)
                    writer.writerow(record)
                    stream.flush()
                    if record["matched"] is False:
                        raise ValueError(f"{row['seed']} {arm} endpoint differs from {BASE[arm]}")
        except Exception as exc:
            publish(out, records, None, error=str(exc))
            raise
    publish(out, records, None)
    print("Offline replays:", Counter(r["arm"] for r in records), "model calls: 0")


if __name__ == "__main__":
    main()
