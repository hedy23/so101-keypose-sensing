"""Report complete, matched keypose cohorts. Amounts use the original rate card."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from keypose_plan import ARMS, plan, run_root
from summarize_astra_study import per_call

ROOT = Path(__file__).resolve().parents[1]
HISTORICAL = ROOT / "experiments/2026-12-05/subscription-study/episodes.csv"
CONTRASTS = (("F", "AP"), ("F", "E"), ("AP", "A"), ("F", "A"), ("E", "C"))
COUNTS = ("calls", "input_tokens", "output_tokens", "total_tokens")
OUTCOMES = ("success", "failed", "timeout", "infrastructure_error")


def total_cost(values):
    values = list(values)
    return None if None in values else sum(values, Decimal(0))


def measured(case, arm, seed):
    result = json.loads((case / "result.json").read_bytes())
    calls = list(map(json.loads, (case / "turns.jsonl").read_bytes().splitlines()))
    if (result["condition"] != arm or result["key"]["seed"] != int(seed) or not calls or
            result["calls"] != len(calls) or result["outcome"] not in OUTCOMES):
        raise ValueError(f"Episode mismatch: {case}")
    prices = []
    counts = Counter()
    for i, call in enumerate(calls, 1):
        usage = call.get("usage")
        receipt = call.get("receipt") or {}
        if (call["index"] != i or not usage or receipt.get("usage") != usage or
                receipt.get("type") != "turn.completed"):
            raise ValueError(f"Missing or inconsistent usage receipt: {case} #{i}")
        for name in ("input_tokens", "output_tokens"):
            if type(usage.get(name)) is not int or usage[name] < 0:
                raise ValueError(f"Invalid {name}: {case} #{i}")
            counts[name] += usage[name]
        prices.append(per_call(usage))
    return dict(source="new", outcome=result["outcome"], reason=result["reason"],
                calls=len(calls), **counts, estimated_usd=total_cost(prices))


def historical(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            calls = int(row["calls"])
            if (row["condition"] not in ("A", "C", "E") or row["outcome"] not in OUTCOMES or
                    calls <= 0 or int(row["usage_receipts"]) != calls):
                raise ValueError(f"Incomplete historical episode: {row['seed']}")
            yield dict(task=row["task"], seed=row["seed"], fixture=row["fixture"], arm=row["condition"],
                       source="historical-2026-12-05", outcome=row["outcome"], reason=row["reason"],
                       calls=calls, input_tokens=int(row["input_tokens"]), output_tokens=int(row["output_tokens"]),
                       estimated_usd=Decimal(row["estimated_usd"]) if row["estimated_usd"] else None)


def summarize(root, mode, baseline=HISTORICAL):
    schedule = plan(mode)
    rows = list(historical(baseline)) if mode == "extension" else []
    for item in schedule:
        task, seed, arm = item["task"], str(item["seed"]), item["arm"]
        case = root / task / f"{seed}-{arm}"
        rows.append(dict(task=task, seed=seed, fixture=item["fixture"], arm=arm, **measured(case, arm, seed)))
    scenes = defaultdict(dict)
    for row in rows:
        group = scenes[row["task"], row["seed"], row["fixture"]]
        if row["arm"] in group or min(row["input_tokens"], row["output_tokens"]) < 0:
            raise ValueError(f"Invalid or duplicate episode: {row['seed']}-{row['arm']}")
        row["total_tokens"] = row["input_tokens"] + row["output_tokens"]
        group[row["arm"]] = row
    pairs = []
    for (task, seed, fixture), group in scenes.items():
        if set(group) != set(ARMS):
            raise ValueError(f"Unmatched scene: {task}/{seed}/{fixture}")
        for a, b in CONTRASTS:
            left, right = group[a], group[b]
            usd = (left["estimated_usd"], right["estimated_usd"])
            pairs.append(dict(task=task, seed=seed, fixture=fixture, difference=f"{a}-{b}",
                              left_source=left["source"], right_source=right["source"],
                              left_outcome=left["outcome"], right_outcome=right["outcome"],
                              **{k: left[k] - right[k] for k in COUNTS},
                              estimated_usd=None if None in usd else usd[0] - usd[1]))
    summary = []
    for task in ["all", *sorted({r["task"] for r in rows})]:
        for arm in ARMS:
            group = [r for r in rows if r["arm"] == arm and task in ("all", r["task"])]
            outcomes = Counter(r["outcome"] for r in group)
            wins = outcomes["success"]
            counts = {k: sum(r[k] for r in group) for k in COUNTS}
            cost = total_cost(r["estimated_usd"] for r in group)
            summary.append(dict(task=task, arm=arm, source=group[0]["source"], episodes=len(group),
                                **{k: outcomes[k] for k in OUTCOMES}, **counts,
                                tokens_per_success=counts["total_tokens"] / wins if wins else None,
                                estimated_usd=cost,
                                estimated_usd_per_success=cost / wins if wins and cost is not None else None))
    return {"episodes": rows, "summary": summary, "pairs": pairs}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("all", "extension"), default="all")
    p.add_argument("--root", type=Path)
    args = p.parse_args()
    root = args.root or run_root(args.mode)
    try:
        reports = summarize(root, args.mode)
    except (OSError, ValueError, KeyError) as err:
        p.error(str(err))
    for name, rows in reports.items():
        with (root / f"keypose-{name}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    for row in reports["summary"]:
        if row["task"] == "all":
            print("{arm} ({source}): {success}/{episodes} successes, {calls} calls, "
                  "{total_tokens} tokens, estimated USD {estimated_usd}".format(**row))


if __name__ == "__main__":
    main()
