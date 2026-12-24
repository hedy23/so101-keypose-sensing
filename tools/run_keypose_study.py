"""Five-arm follow-up using the original subscription controller. Dry run by default."""
import argparse
import csv
import hashlib
import json
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from itertools import groupby
from multiprocessing import get_context
from pathlib import Path

from keypose_plan import ROOT, DIGEST, DEFAULT_MODEL, MODELS, plan, run_root
from study_lock import lock_run


def settings(task):
    return dict(task=task, call_limit=72 if task == "thermal_window" else 30,
                history_turns=5, image_mode="native_attachments", heat_timing="event",
                history_media="last_seen", select_heat_detail=task == "thermal_window", sparse_touch=True)


def freeze(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise RuntimeError(f"Refusing to mix protocols or overwrite {path}")
    else:
        with path.open("xb") as stream:
            stream.write(data)


def manifest(path, data):
    freeze(path, (json.dumps(data, sort_keys=True, indent=2) + "\n").encode())


def register(root, mode, rows, workers, model=DEFAULT_MODEL):
    import mujoco
    import numpy
    import PIL
    from run_astra_study import EFFORT, SCHEMA_FILES, Astra
    from run_registered_astra import episode_key, registration
    from keypose_sequence import MAX_KEYPOSES

    if model not in MODELS:
        raise ValueError("Unknown keypose model")
    registration()  # Original checks on fixtures and seed matching.
    profile = (ROOT / "environment/gripper/profile.txt").read_text().strip()
    paths = [p for p in (ROOT / "environment").rglob("*")
             if p.is_file() and p.suffix in (".py", ".xml", ".json", ".stl", ".obj", ".png")]
    paths += [ROOT / "tools" / name for name in
              ("run_astra_study.py", "run_registered_astra.py", "keypose_plan.py", "run_keypose_study.py")]
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    common = dict(backend="chatgpt_subscription_codex_cli", model=model, reasoning_effort=EFFORT,
                  mode=mode, keypose_limit=MAX_KEYPOSES, geometry_profile=profile,
                  history_turns=5, identical_action_limit=5, decision_timeout_s=None,
                  assignments_sha256=DIGEST, cash_api_charge_measured=False,
                  packages=dict(mujoco=mujoco.__version__, numpy=numpy.__version__, pillow=PIL.__version__),
                  codex_version=subprocess.check_output(["codex", "--version"], text=True).strip())
    manifest(root / "manifest.json", {**common, "workers": workers, "plan": rows, "runtime_hashes": hashes})
    for task in dict.fromkeys(r["task"] for r in rows):
        folder = root / task
        folder.mkdir(exist_ok=True)
        selected = [r for r in rows if r["task"] == task]
        arms = list(dict.fromkeys(r["arm"] for r in selected))
        spec = {**common, **settings(task),
                "response_schema_files": {arm: SCHEMA_FILES[arm] for arm in arms},
                "plan": [{**asdict(episode_key(r)), "condition": r["arm"]} for r in selected]}
        manifest(folder / "manifest.json", spec)
        with tempfile.TemporaryDirectory() as work:
            for arm in arms:
                Astra(Path(work), 0, task, "event", task == "thermal_window", arm, model=model)
                for filename in ("instructions.txt", SCHEMA_FILES[arm]):
                    freeze(folder / filename, (Path(work) / filename).read_bytes())


def remaining(root, scene):
    pending = []
    for row in scene:
        case = root / row["task"] / (row["seed"] + "-" + row["arm"])
        if not case.exists():
            pending.append(row)
            continue
        if pending or not (case / "result.json").is_file():
            raise RuntimeError(f"Inspect incomplete or out-of-order ledger: {case}")
        result = json.loads((case / "result.json").read_bytes())
        if (result["condition"] != row["arm"] or result["key"]["seed"] != int(row["seed"])
                or result["outcome"] not in ("success", "failed", "timeout")
                or not (case / "turns.jsonl").exists()
                or len((case / "turns.jsonl").read_bytes().splitlines()) != result["calls"]):
            raise RuntimeError(f"Inspect failed transport or invalid ledger: {case}")
    return pending


def run_scene(job):
    from run_astra_study import Astra, simulate
    from run_registered_astra import episode_key
    root, scene = job
    model = json.loads((root / "manifest.json").read_bytes())["model"]
    if model not in MODELS:
        raise ValueError("Unregistered keypose model")
    for row in remaining(root, scene):
        task, arm = row["task"], row["arm"]
        case = root / task / (row["seed"] + "-" + arm)
        options = settings(task)
        options.pop("task")
        with tempfile.TemporaryDirectory(prefix="astra-controller-") as work:
            agent = Astra(Path(work), 0, task, "event", task == "thermal_window", arm, model=model)
            outcome = simulate(episode_key(row), arm, case, agent, **options)
        if outcome["outcome"] == "infrastructure_error":
            raise RuntimeError(f"Inspect the failed turn before continuing: {case}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("all", "extension"), default="all")
    parser.add_argument("--model", choices=MODELS, default=DEFAULT_MODEL,
                        help="Codex model for every arm in this run (default: %(default)s)")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--csv", type=Path, help="Write a new assignment CSV, never overwrite")
    parser.add_argument("--live", action="store_true", help="Send model requests using your ChatGPT subscription")
    args = parser.parse_args()
    rows = plan(args.mode)
    root = run_root(args.mode, args.model)
    print(f"Model: {args.model} | Results: {root.relative_to(ROOT)}")
    print(f"{len(rows)} slots, {len(set(r['seed'] for r in rows))} scenes, {dict(Counter(r['arm'] for r in rows))}")
    if args.csv:
        with args.csv.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    if not args.live:
        print("Plan only. No model requests.")
        return
    try:
        login = subprocess.run(["codex", "login", "status"], capture_output=True, text=True)
    except FileNotFoundError:
        parser.error("Codex CLI is not on PATH. Install it or add its bin directory, then run codex login.")
    if login.returncode or "using ChatGPT" not in login.stdout + login.stderr:
        parser.error("Run codex login with ChatGPT, then check codex login status. No model requests sent.")
    root.mkdir(exist_ok=True, parents=True)
    with (root / "run.lock").open("a") as lock:
        lock_run(lock)
        register(root, args.mode, rows, args.workers, args.model)
        with ProcessPoolExecutor(max_workers=args.workers, mp_context=get_context("spawn")) as pool:
            for wave, batch in groupby(rows, key=lambda r: r["wave"]):
                scenes = [list(group) for _, group in groupby(batch, key=lambda r: r["seed"])]
                print(f"Wave {wave}", flush=True)
                list(pool.map(run_scene, [(root, scene) for scene in scenes]))


if __name__ == "__main__":
    main()
