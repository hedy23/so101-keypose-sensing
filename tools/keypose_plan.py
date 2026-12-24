"""Re-use the registered 16 fixtures without changing the original assignments."""
import csv
import hashlib
from collections import Counter
from itertools import groupby
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "experiments/2026-12-05/assignments.csv"
DIGEST = "6be6a9ecfcd6f021c25b222e1f10c9a8f833fb6226511c1ae1324630c071c403"
ARMS = ("A", "C", "E", "AP", "F")
DEFAULT_MODEL = "gpt-6.3-astra"
ARCHIVE_MODEL = "gpt-6.2-astra"
MODELS = (DEFAULT_MODEL, ARCHIVE_MODEL)


def plan(mode="all"):
    if mode not in ("all", "extension"):
        raise ValueError("Expected all or extension")
    data = SOURCE.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Original 48-slot assignments changed. Recheck matching before running.")
    original = csv.DictReader(data.decode("utf-8").splitlines())
    result, index = [], Counter()
    for i, (_, rows) in enumerate(groupby(original, key=lambda r: r["seed"])):
        trio = list(rows)
        base = trio[0]
        task = base["task"]
        # Spread the two new slots across positions 1..5. Alternate the order
        # within each task. The A/C/E relative order is exactly the registered one.
        pair = ["AP", "F"] if index[task] % 2 == 0 else ["F", "AP"]
        index[task] += 1
        order = [r["arm"] for r in trio]
        first, second = sorted([i % 5, (i + 2) % 5])
        order.insert(first, pair[0])
        order.insert(second, pair[1])
        for arm in order if mode == "all" else pair:
            result.append({**base, "slot": str(len(result) + 1), "arm": arm})
    return result


def run_root(mode, model=DEFAULT_MODEL):
    """Keep the published 6.2 ledgers in their original locations."""
    if mode not in ("all", "extension") or model not in MODELS:
        raise ValueError("Unknown keypose mode or model")
    name = "keypose-study" if mode == "all" else "keypose-extension"
    return ROOT / "runs" / (name if model == ARCHIVE_MODEL else f"{name}-{model}")
