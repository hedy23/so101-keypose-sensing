"""Export the 32 completed extension episodes as public, allowlisted decision rows."""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

from keypose_plan import ROOT, plan, run_root
from summarize_astra_study import per_call
from summarize_keypose_study import summarize

OUT = ROOT / "experiments/keypose-study/calls.csv"
SENSING = ("look_left", "look_right", "look_wrist", "measure_depth", "sense_heat", "feel_contact", "listen")
CHANNELS = ("rgb_left", "rgb_right", "wrist_rgb", "depth", "thermal", "touch_left", "touch_right", "audio")
MOVE = {"xyz_m", "tilt_deg", "roll_deg"}
POSE = MOVE | {"gap_mm"}
MOTION = {"move": MOVE, "set_grip": {"gap_mm"}, "execute_sequence": {"keyposes"}}
USAGE = ("reasoning_output_tokens", "cached_input_tokens", "cache_write_input_tokens")


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def valid_pose(pose):
    if not isinstance(pose, dict) or not pose or not set(pose) <= POSE:
        return False
    if not all(number(v) for k, v in pose.items() if k != "xyz_m"):
        return False
    if "xyz_m" not in pose:
        return set(pose) == {"gap_mm"}
    xyz = pose["xyz_m"]
    return isinstance(xyz, list) and len(xyz) == 3 and all(map(number, xyz))


def action_fields(raw, task, arm):
    """Never copy arbitrary strings. Omit malformed actions instead of guessing a correction."""
    if not isinstance(raw, dict) or raw.get("skill") not in (*SENSING, *MOTION, "finish", "give_up"):
        return "", "", 0
    skill = raw["skill"]
    allowed = {"skill"} | MOTION.get(skill, set())
    if skill in MOTION and arm == "F":
        allowed.add("observe_after")
    if skill == "sense_heat" and task == "thermal_window":
        allowed.update(("at_s", "roi_at_least_C", "detail"))
    obs = raw.get("observe_after", [])
    poses = raw.get("keyposes", [])
    count = len(poses) if skill == "execute_sequence" and isinstance(poses, list) else 0
    if (not set(raw) <= allowed or not isinstance(obs, list) or any(k not in SENSING for k in obs)
            or raw.get("detail", "full") not in ("full", "cup_roi")
            or any(not number(raw[k]) for k in ("at_s", "roi_at_least_C") if k in raw)
            or (skill in ("move", "set_grip") and not valid_pose({k: raw[k] for k in POSE & raw.keys()}))
            or (skill == "execute_sequence" and not (1 <= count <= 3 and all(map(valid_pose, poses))))):
        return skill, "", count
    return skill, json.dumps(raw, sort_keys=True, allow_nan=False, separators=(",", ":")), count


def decision(task, seed, arm, index, turn):
    result, usage = turn["result"], turn["usage"]
    skill, action, requested = action_fields(turn.get("action"), task, arm)
    completed = result.get("sequence", {}).get("completed_keyposes", 0)
    before, after, latency = (turn[k] for k in ("simulation_before_s", "simulation_after_s", "wall_s"))
    if (type(completed) is not int or not 0 <= completed <= requested
            or not all(number(t) and t >= 0 for t in (before, after, latency)) or after < before):
        raise ValueError("Invalid progress or time")
    extra = {k: usage.get(k) for k in USAGE}
    if any(v is not None and (type(v) is not int or v < 0) for v in extra.values()):
        raise ValueError("Invalid token detail")
    sensors = "|".join(k for k in CHANNELS if k in result.get("sensors", {}))
    inputs, outputs = usage["input_tokens"], usage["output_tokens"]
    return dict(task=task, seed=seed, arm=arm, call=index, skill=skill, action_json=action,
                keyposes_requested=requested, keyposes_completed=completed, error=int("error" in result),
                sensors=sensors, simulation_before_s=before, simulation_after_s=after,
                model_wall_s=latency, input_tokens=inputs, output_tokens=outputs,
                total_tokens=inputs + outputs, **extra, estimated_usd=per_call(usage))


def export(root, out):
    if not __debug__:
        raise RuntimeError("Run without -O so the packet audit can check assertions")
    from audit_astra_packets import audit

    schedule = plan("extension")
    manifest = json.loads((root / "manifest.json").read_bytes())
    if len(schedule) != 32 or manifest["mode"] != "extension" or manifest["plan"] != schedule:
        raise ValueError("Expected the exact 32-slot extension schedule")
    reports = summarize(root, "extension")
    episodes = {(r["task"], r["seed"], r["arm"]): r for r in reports["episodes"] if r["source"] == "new"}
    if len(episodes) != 32 or any(r["outcome"] not in ("success", "failed", "timeout") for r in episodes.values()):
        raise ValueError("Expected 32 completed robot episodes")
    for task in sorted({r["task"] for r in schedule}):
        checks = audit(root / task)
        count = sum(e["calls"] for e in episodes.values() if e["task"] == task)
        if checks["in_flight"] or checks["attempts"] != count or checks["receipts"] != count:
            raise ValueError("Incomplete receipt audit")
    rows = []
    for item in schedule:
        task, seed, arm = item["task"], item["seed"], item["arm"]
        case = root / task / f"{seed}-{arm}"
        turns = (case / "turns.jsonl").read_bytes().splitlines()
        episode = episodes[task, seed, arm]
        batch = [decision(task, seed, arm, i, json.loads(line)) for i, line in enumerate(turns, 1)]
        if len(batch) != episode["calls"] or any(
                sum(r[k] for r in batch) != episode[k] for k in ("input_tokens", "output_tokens")):
            raise ValueError("Export differs from the audited episode")
        rows.extend(batch)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=run_root("extension"))
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()
    try:
        count = export(args.root.resolve(), args.out)
    except (AssertionError, OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError):
        sys.exit("No verified export. Check the complete 32-episode extension, packet audits and output permissions.")
    print(f"Verified 32 episodes and exported {count} decisions.")


if __name__ == "__main__":
    main()
