"""Count sensing commands and sensor exposure from the public playback records."""
import csv
import gzip
import json
from itertools import groupby
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANNELS = ("rgb_left", "rgb_right", "wrist_rgb", "depth", "thermal", "audio", "touch")
SENSING = {"look_left", "look_right", "look_wrist", "measure_depth", "sense_heat",
           "feel_contact", "listen"}
SLOTS = ("new_sample_times_s", "repeated_sample_times_s", "history_raw_times_s")


def records():
    """Read the original JSON and the extension's gzip bundles one group at a time."""
    for name in ("sensing-feedback", "keypose-study"):
        folder = ROOT / "docs" / name / "executions"
        cases = json.loads((folder / "index.json").read_bytes())["cases"]
        for bundle, rows in groupby(cases, key=lambda r: r.get("bundle")):
            if bundle:
                with gzip.open(folder / bundle) as stream:
                    packets = json.load(stream)
            for row in rows:
                record = (packets[row["path"]]["record"] if bundle else
                          json.loads((folder / row["path"] / "record.json").read_bytes()))
                yield row, record["events"]


def usage():
    """Return separate sensor calls per episode and channel inclusions per condition.

    An event contributes at most once per channel, even if the latest sample
    and the history both contain it. The two fingertip arrays form one channel.
    """
    with (ROOT / "experiments/keypose-study/keypose-episodes.csv").open(encoding="utf-8", newline="") as f:
        expected = {(int(r["seed"]), r["arm"]): int(r["calls"]) for r in csv.DictReader(f)}
    standalone, sensors = {}, {}
    for case, events in records():
        arm = case["arm"]
        key = int(case["seed"]), arm
        if (key in standalone or expected.get(key) != len(events) or case["calls"] != len(events)
                or [e["call"] for e in events] != list(range(1, len(events) + 1))):
            raise ValueError(f"Duplicate or inconsistent playback record: {key}")
        standalone[key] = sum(e["skill"] in SENSING for e in events)
        counts = sensors.setdefault(arm, dict.fromkeys(CHANNELS, 0))
        for event in events:
            included = {channel for slot in SLOTS for channel in event[slot]}
            if included.intersection({"touch_left", "touch_right"}):
                included.difference_update({"touch_left", "touch_right"})
                included.add("touch")
            for channel in included:
                counts[channel] += 1
    if standalone.keys() != expected.keys():
        raise ValueError("Missing playback records in the public study")
    return standalone, sensors


if __name__ == "__main__":
    calls, channels = usage()
    print("arm", "standalone", *CHANNELS)
    for arm in ("A", "C", "E", "AP", "F"):
        print(arm, sum(n for (_, a), n in calls.items() if a == arm), *channels[arm].values())
