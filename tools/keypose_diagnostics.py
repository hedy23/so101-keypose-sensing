"""Explain measured changes in total tokens using the public episode and call tables."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from keypose_plan import ARMS, ROOT, plan
from summarize_keypose_study import CONTRASTS, HISTORICAL, historical
from export_keypose_calls import SENSING, action_fields


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def identity(r):
    return r["task"], r["seed"], r["arm"]


def load(folder):
    episodes = read(folder / "keypose-episodes.csv")
    old = {identity(r): r for r in historical(HISTORICAL)}
    expected = {identity(r): r["fixture"] for r in plan()}
    turns = defaultdict(list)
    for c in read(folder / "calls.csv"):
        turns[identity(c)].append(c)
    for row in episodes:
        key = identity(row)
        if row["fixture"] != expected.pop(key, None) or row["outcome"] not in ("success", "failed", "timeout"):
            raise ValueError(f"Unexpected episode {key}")
        for k in ("calls", "input_tokens", "output_tokens", "total_tokens"):
            row[k] = int(row[k])
        if (row["calls"] <= 0 or row["total_tokens"] != row["input_tokens"] + row["output_tokens"]
                or row["input_tokens"] < 0 or row["output_tokens"] < 0):
            raise ValueError(f"Invalid counts for {key}")
        if key in old:
            if any(row[k] != old[key][k] for k in ("calls", "input_tokens", "output_tokens", "source", "outcome")):
                raise ValueError(f"Original counts changed for {key}")
            continue
        group = turns.pop(key, [])
        if (row["source"] != "new" or len(group) != row["calls"]
                or any(sum(int(c[k]) for c in group) != row[k] for k in ("input_tokens","output_tokens","total_tokens"))):
            raise ValueError(f"Calls do not match {key}")
        for i, c in enumerate(group, 1):
            if (int(c["call"]) != i or int(c["total_tokens"]) != int(c["input_tokens"]) + int(c["output_tokens"])
                    or not 0 <= int(c["keyposes_completed"]) <= int(c["keyposes_requested"])):
                raise ValueError(f"Malformed call {key} #{i}")
            if c["action_json"]:
                skill, sanitized, count = action_fields(json.loads(c["action_json"]), c["task"], c["arm"])
                if not sanitized or skill != c["skill"] or count != int(c["keyposes_requested"]):
                    raise ValueError(f"Invalid action for {key} #{i}")
        row["turns"] = group
    if expected or turns:
        raise ValueError("Incomplete schedule or unmatched decisions")
    return episodes


def analyze(episodes):
    comparisons, sequences = [], []
    for task in ["all", *sorted({r["task"] for r in episodes})]:
        groups = {arm: {r["seed"]: r for r in episodes if r["arm"] == arm and task in ("all", r["task"])}
                  for arm in ARMS}
        for arm in ("AP", "F"):
            turns = [c for r in groups[arm].values() for c in r["turns"]]
            seq = [c for c in turns if c["skill"] == "execute_sequence"]
            sequences.append(dict(task=task, arm=arm, episodes=len(groups[arm]), calls=len(turns),
                                  standalone_sensing=sum(c["skill"] in SENSING for c in turns),
                                  sequence_calls=len(seq), sequences_with_error=sum(int(c["error"]) for c in seq),
                                  requested_keyposes=sum(int(c["keyposes_requested"]) for c in seq),
                                  completed_keyposes=sum(int(c["keyposes_completed"]) for c in seq),
                                  error_calls=sum(int(c["error"]) for c in turns),
                                  sequence_tokens=sum(int(c["total_tokens"]) for c in seq)))
        for left, right in CONTRASTS:
            x, y = groups[left], groups[right]
            if not x or set(x) != set(y):
                raise ValueError("Paired scenes required")
            both = [s for s in x if x[s]["outcome"] == y[s]["outcome"] == "success"]
            def total(g, k):
                return sum(r[k] for r in g.values())
            nx, ny = total(x,"calls"), total(y,"calls")
            tx, ty = total(x,"total_tokens"), total(y,"total_tokens")
            if not tx or not ty:
                raise ValueError("Measured token totals required")
            def pct(a, b):
                return round((a / b - 1) * 100, 4)
            # Hold mean cost at the reference value first. This is an arithmetic identity.
            volume = round((nx-ny) * ty / ny, 2)
            comparisons.append(dict(task=task, arm=left, reference=right, pairs=len(x),
                                    calls_change_pct=pct(nx,ny), mean_tokens_per_call=round(tx/nx,2),
                                    reference_mean_tokens_per_call=round(ty/ny,2),
                                    mean_change_pct=pct(tx/nx,ty/ny), total_change_pct=pct(tx,ty),
                                    total_difference=tx-ty, calls_component=volume,
                                    mean_component=round(tx-ty-volume,2),
                                    fewer_tokens=sum(x[s]["total_tokens"] < y[s]["total_tokens"] for s in x),
                                    both_success=len(both),
                                    fewer_tokens_both_success=sum(x[s]["total_tokens"] < y[s]["total_tokens"] for s in both),
                                    total_difference_both_success=sum(x[s]["total_tokens"] - y[s]["total_tokens"] for s in both)
                                    if both else None))
    return comparisons, sequences


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=ROOT / "experiments/keypose-study")
    folder = p.parse_args().folder
    comparisons, sequences = analyze(load(folder))
    write(folder / "comparisons.csv", comparisons)
    write(folder / "sequences.csv", sequences)
    for row in comparisons:
        if row["task"] == "all":
            print("{arm} vs {reference}: calls {calls_change_pct:+.1f}%, mean {mean_change_pct:+.1f}%, "
                  "total {total_change_pct:+.1f}%".format(**row))


if __name__ == "__main__":
    main()
