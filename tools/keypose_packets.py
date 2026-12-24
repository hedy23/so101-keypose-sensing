"""Build the viewer's AP/F sensor packs from completed extension runs, without a model.

Each gzip is a map from seed-arm to {record, inputs, csv}. The accompanying
MP4s are independent replays sampled at --fps, starting at the first decision.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from export_keypose_calls import CHANNELS, USAGE, decision, number
from keypose_plan import ROOT, plan, run_root
from observation_exposure import exposure
from publish_call_inputs import export as original_inputs
from summarize_keypose_study import summarize

DEST = ROOT / "docs/keypose-study/executions"
LIMIT = 22_000_000
STATE = ("sim_t_s", "ee_m", "gripper_gap_mm", "tilt_deg", "roll_deg", "tcp_error_m")
SENSOR = ("t_s", "attachment", "taxel_count", "nonzero_index_Fx_Fy_Fz_N", "cup_surface_roi_median_C",
          "axes_in_base", "origin_base_m", "crop_origin_xy_px", "parent_size_px", "invalid_rgb",
          "scale_m", "scale_C", "span_s", "scale_dBFS", "bandwidth_Hz")


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def read_source(case, name):
    path = (case.parent / name).resolve()
    relative = path.relative_to(case.resolve()).as_posix()
    if re.fullmatch(r"turns\.jsonl|prompt-\d{3}\.json", relative):
        return path.read_bytes()
    if not re.fullmatch(r"observations/\d+-(?:rgb_left|rgb_right|wrist_rgb|depth|thermal(?:-crop)?|audio)\.png", relative):
        raise ValueError("Unexpected attachment path")
    # Preserve the exact PNG bytes used at inference. Reject embedded metadata.
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Expected a simulator PNG")
    offset = 8
    while offset < len(data):
        if data[offset+4:offset+8] not in (b"IHDR", b"IDAT", b"IEND"):
            raise ValueError("Unexpected PNG metadata")
        offset += int.from_bytes(data[offset:offset+4], "big") + 12
    if offset != len(data) or data[-8:-4] != b"IEND":
        raise ValueError("Invalid PNG frame")
    return data


def numeric(value):
    if isinstance(value, list):
        return [numeric(v) for v in value]
    if not number(value):
        raise ValueError("Expected finite simulation quantities")
    return value


def project(data, fields):
    return {key: numeric(data[key]) for key in fields if key in data}


def observation(packet):
    out = project(packet, STATE)
    if "robot" in packet:
        out["robot"] = project(packet["robot"], STATE)
    out["sensors"] = {k: project(v, SENSOR) for k, v in packet.get("sensors", {}).items() if k in CHANNELS}
    return out


def sensor_packet(raw, actions, error):
    latest = observation(raw["latest_observation"])
    history = raw["earlier_public_turns"]
    prior = [{"observation": observation(h["observation"]), "action": a}
             for h, a in zip(history, actions[len(actions)-len(history):], strict=True)]
    pads = {}
    for obs in [*(h["observation"] for h in prior), latest]:
        for name, sample in obs["sensors"].items():
            if name in ("touch_left", "touch_right") and "nonzero_index_Fx_Fy_Fz_N" in sample:
                pads.setdefault(name, {})[str(sample["t_s"])] = sample["nonzero_index_Fx_Fy_Fz_N"]
    feedback = raw["result"]
    result = project(feedback, ("tcp_error_m", "gripper_gap_mm"))
    result["sensor_times"] = project(feedback["sensor_times"], CHANNELS)
    for k in ("terminal", "success"):
        if type(feedback.get(k)) is bool:
            result[k] = feedback[k]
    if error:
        result["error"] = error
    return dict(images=raw["images"], pads=pads, latest_observation=latest, earlier_public_turns=prior,
                state=project(raw["state"], STATE), prior_error="rejected" if raw["prior_error"] else None,
                result=result)


def package(root, item, summary, goal, positions, fps):
    task, seed, arm = (item[k] for k in ("task", "seed", "arm"))
    case = root / task / f"{seed}-{arm}"
    turns_bytes = (case / "turns.jsonl").read_bytes()
    turns = list(map(json.loads, turns_bytes.splitlines()))
    digest = hashlib.sha256(turns_bytes).hexdigest()
    raw = original_inputs(lambda name: read_source(case, name), case.name)
    if raw["goal"] != goal or len(turns) != summary["calls"]:
        raise ValueError(f"Unexpected mission or call count: {case.name}")
    events, calls, actions, seen = [], [], [], set()
    ledger = io.StringIO()
    for i, (turn, packet) in enumerate(zip(turns, raw["calls"], strict=True), 1):
        clean = decision(task, seed, arm, i, turn)
        if i == 1:
            writer = csv.DictWriter(ledger, fieldnames=list(clean), lineterminator="\n")
            writer.writeheader()
        writer.writerow(clean)
        if not clean["action_json"]:
            raise ValueError(f"Unrecognized action: {case.name} #{i}")
        action = json.loads(clean["action_json"])
        error = "rejected" if clean["error"] else None
        call = sensor_packet(packet, actions, error)
        calls.append(call)
        actions.append(action)
        event = dict(call=i, skill=clean["skill"], action=action, error=error,
                     at_s=clean["simulation_before_s"], until_s=clean["simulation_after_s"],
                     wall_s=clean["model_wall_s"], keyposes_requested=clean["keyposes_requested"],
                     keyposes_completed=clean["keyposes_completed"], prompt_sha256=turn["prompt_sha256"],
                     usage={k: clean[k] for k in ("input_tokens", "output_tokens", *USAGE)},
                     **exposure(call, seen))
        if i > 1 and event["at_s"] != events[-1]["until_s"]:
            raise ValueError("Non-contiguous simulation clock")
        events.append(event)
    start, end = events[0]["at_s"], events[-1]["until_s"]
    duration = round(end - start, 6)
    frames = math.floor(duration * fps + 1e-7) + 1
    elapsed = (datetime.fromisoformat(turns[-1]["finished_utc"]) -
               datetime.fromisoformat(turns[0]["submitted_utc"])).total_seconds() + numeric(turns[-1]["local_s"])
    status = summary["outcome"]
    if status not in ("success", "failed", "timeout") or elapsed < 0:
        raise ValueError("Non-terminal episode or invalid clock")
    inputs = dict(case=case.name, mission={"goal": goal}, goal=goal, handling_rule=None, calls=calls,
                  images=raw["images"], positions_mm=positions, source_turns_sha256=digest)
    record = dict(film_version=2, task=task, case=case.name, cohort="keypose-extension",
                  source_sha256={"turns.jsonl": digest}, fps=fps, frames=frames, media_s=frames/fps,
                  start_sim_s=start, events=events, real_clock={"duration_s": elapsed},
                  endpoint=dict(case=case.name, task=task, recorded_outcome=status, final_sim_s=end))
    cost = summary["estimated_usd"]
    row = dict(slot=int(item["slot"]), task=task, arm=arm, seed=int(seed), path=case.name, status=status,
               goal=goal, calls=len(turns), receipts=len(turns), input_tokens=summary["input_tokens"],
               output_tokens=summary["output_tokens"], estimated_usd=float(cost) if cost is not None else None,
               elapsed_s=elapsed, simulation_s=duration)
    return row, dict(record=record, inputs=inputs, csv=ledger.getvalue()), datetime.fromisoformat(turns[-1]["finished_utc"])


def chunks(entries):
    data = gzip.compress(encode(dict(entries)), compresslevel=5, mtime=0)
    if len(data) <= LIMIT:
        yield entries, data
    elif len(entries) == 1:
        raise ValueError("A single episode exceeds the bundle limit")
    else:
        mid = len(entries) // 2
        yield from chunks(entries[:mid])
        yield from chunks(entries[mid:])


def build(root, out, fps):
    if not __debug__:
        raise RuntimeError("Enable packet audit assertions")
    from audit_astra_packets import audit

    schedule = plan("extension")
    manifest = json.loads((root / "manifest.json").read_bytes())
    if manifest["plan"] != schedule or manifest["mode"] != "extension":
        raise ValueError("Unexpected run plan")
    old = json.loads((ROOT / "docs/sensing-feedback/executions/index.json").read_bytes())
    goals = {(r["task"], r["seed"]): r["goal"] for r in old["cases"]}
    geometry = json.loads((ROOT / "environment/pxsr_stdcp03b_points.json").read_bytes())
    positions = [[numeric(p[f"{k}_mm"]) for k in "xyz"] for p in geometry["points"]]
    if len(positions) != 77:
        raise ValueError("Unexpected tactile geometry")
    summaries = {(r["seed"], r["arm"]): r for r in summarize(root, "extension")["episodes"] if r["source"] == "new"}
    rows, files, finished = [], {}, []
    for task in dict.fromkeys(item["task"] for item in schedule):
        check = audit(root / task)
        entries = []
        for item in (r for r in schedule if r["task"] == task):
            summary = summaries[item["seed"], item["arm"]]
            goal = goals[task, int(item["seed"])]
            row, payload, stamp = package(root, item, summary, goal, positions, fps)
            finished.append(stamp)
            entries.append((row["path"], payload))
            rows.append(row)
        count = sum(r["calls"] for r in rows if r["task"] == task)
        if check["attempts"] != count or check["receipts"] != count or check["in_flight"]:
            raise ValueError(f"Incomplete task: {task}")
        for number_, (part, blob) in enumerate(chunks(entries), 1):
            name = f"{task}-{number_}.json.gz"
            files[name] = blob
            for r in rows:
                if r["path"] in {k for k, _ in part}:
                    r["bundle"] = name
    rows.sort(key=lambda r: r["slot"])
    if len(rows) != 32 or not all(r.get("bundle") for r in rows):
        raise ValueError("Incomplete case index")
    out.mkdir(parents=True, exist_ok=True)
    for name, blob in files.items():
        (out / name).write_bytes(blob)
        print(name, len(blob), "bytes")
    index = dict(as_of_utc=max(finished).astimezone(timezone.utc).isoformat(timespec="seconds"),
                 backend="chatgpt_subscription_codex_cli", parallel_workers=int(manifest["workers"]), cases=rows)
    (out / "index.json").write_bytes(encode(index) + b"\n")
    print(len(rows), "cases,", sum(r["calls"] for r in rows), "decisions")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=run_root("extension"))
    p.add_argument("--out", type=Path, default=DEST)
    p.add_argument("--fps", type=int, default=10, choices=range(1, 61))
    args = p.parse_args()
    build(args.root.resolve(), args.out, args.fps)
