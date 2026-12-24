"""Historical input-deletion scenario. This is NOT an API receipt or a policy evaluation."""
from collections import Counter
import csv
from pathlib import Path

from replay_keypose_study import groups, LEDGERS, ROOT

OUT = ROOT / "experiments/keypose-study"
HISTORY = ROOT / "experiments/2026-12-05/subscription-study/episodes.csv"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def scenario():
    """Keep one input per recorded group and all original output, including reasoning."""
    cases = {(r["seed"], r["arm"]): r for r in read(OUT / "replay.csv")}
    if len(cases) != 80:
        raise ValueError("Expected the full 80-case replay")
    rows = []
    for original in read(HISTORY):
        task, seed, arm = (original[k] for k in ("task", "seed", "condition"))
        turns = read(LEDGERS / task / f"{seed}-{arm}" / "calls.csv")
        if (len(turns) != int(original["calls"]) or
                any(sum(int(t[k]) for t in turns) != int(original[k])
                    for k in ("input_tokens", "output_tokens"))):
            raise ValueError(f"Unmatched source: {seed}-{arm}")
        if arm == "C":
            continue
        target = {"A": "AP", "E": "F"}[arm]
        recorded = cases[seed, target]
        bundles = list(groups(turns, True))
        if (len(bundles) != int(recorded["requests"]) or recorded["matched"] != "True"
                or sum(end-start+1 for start, end, _ in bundles) != len(turns)):
            raise ValueError(f"Replay mismatch: {seed}-{target}")
        retained = sum(int(turns[start]["input_tokens"]) for start, _, _ in bundles)
        outputs = int(original["output_tokens"])
        baseline = int(original["input_tokens"]) + outputs
        estimate = retained + outputs
        rows.append(dict(task=task, seed=seed, source=arm, scenario=target,
                         source_calls=len(turns), replay_requests=len(bundles),
                         source_total_tokens=baseline, retained_source_input=retained,
                         unchanged_source_output=outputs, scenario_total_tokens=estimate,
                         scenario_delta_pct=round(100*(estimate/baseline-1), 3)))
    if Counter(r["scenario"] for r in rows) != {"AP": 16, "F": 16}:
        raise ValueError("Missing scenarios")
    return rows


if __name__ == "__main__":
    rows = scenario()
    with (OUT / "token-scenario.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for arm in ("AP", "F"):
        group = [r for r in rows if r["scenario"] == arm]
        original = sum(r["source_total_tokens"] for r in group)
        total = sum(r["scenario_total_tokens"] for r in group)
        print(f"{arm} hypothetical only: {original:,} -> {total:,} ({100*(total/original-1):+.2f}%)")
