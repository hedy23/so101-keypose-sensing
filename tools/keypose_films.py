"""Re-render the registered extension using the original film layout, sensors and audio."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import mujoco
import numpy as np
from PIL import Image

from keypose_plan import ROOT, plan, run_root
from replay_endpoint import check
import episode_films as films
from sensors import visual_options
from thermal_rgb import ThermalRGB
from bench_capture import write_pcm24

FPS = 10
SIZE = (films.WIDTH, films.HEIGHT)
DEST = ROOT / "docs/keypose-study/executions"


class ReplayFilm(films.EpisodeFilm):
    def attach(self, bench):
        self.bench, self.start = bench, bench.steps
        if bench.hz % FPS:
            raise ValueError("FPS must divide the simulation frequency")
        self.render = self.stack.enter_context(mujoco.Renderer(bench.model, width=704, height=396))
        self.aligned = self.stack.enter_context(ThermalRGB(bench.model))
        self.options = visual_options()
        self.action = "초기 관측"
        self.encoder = SimpleNamespace(stdin=self)
        advance = bench.advance
        def recorded(steps):
            for _ in range(steps):
                advance(1)
                self.sound.append(bench.ring[(bench.steps-1) % len(bench.ring)].copy())
                self.sample()
        bench.advance = recorded
        self.sample()

    def write(self, rgb):
        frame = Image.frombytes("RGB", SIZE, rgb)
        frame.save(self.folder / f"{self.frames:04d}.png", compress_level=1)


def capture(folder, case):
    folder.mkdir(exist_ok=True, parents=True)
    digest = films.digest(case / "turns.jsonl")
    meta = folder / "capture.json"
    if meta.exists():
        old = json.loads(meta.read_bytes())
        if old["source"] != digest or old["fps"] != FPS:
            raise ValueError(f"Stale capture {folder}")
        return old
    films.FPS = FPS
    with ExitStack() as stack:
        film = ReplayFilm(folder, stack, case.parent.name, case.name)
        review = check(case, film)
        steps = film.bench.steps - film.start
        if film.frames != 1 + steps // (film.bench.hz // FPS):
            raise ValueError("Unexpected frame count")
        if not film.sound or review["recorded_outcome"] not in ("success", "failed", "timeout"):
            raise ValueError("No complete simulation")
        write_pcm24(folder / "audio.wav", np.concatenate(film.sound))
        info = dict(fps=FPS, frames=film.frames, source=digest, start=film.start/film.bench.hz,
                    duration=steps/film.bench.hz, review=review)
    meta.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def encode(folder, dest, count):
    tmp = dest.with_suffix(".tmp.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS),
                    "-i", str(folder/"%04d.png"), "-i", str(folder/"audio.wav"),
                    "-frames:v", str(count), "-c:v", "libx264", "-crf", "19", "-g", str(FPS),
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                    str(tmp)], check=True)
    tmp.replace(dest)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=run_root("extension"))
    p.add_argument("--out", type=Path, default=DEST)
    p.add_argument("--capture-only", action="store_true")
    p.add_argument("--part", type=int, default=0)
    p.add_argument("--parts", type=int, default=1)
    args = p.parse_args()
    if not __debug__ or not 0 <= args.part < args.parts:
        p.error("Use normal assertions and a valid zero-based part number")
    schedule = plan("extension")
    manifest = json.loads((args.root/"manifest.json").read_bytes())
    if manifest["mode"] != "extension" or manifest["plan"] != schedule:
        p.error("Unexpected extension schedule")
    args.out.mkdir(exist_ok=True, parents=True)
    for r in schedule[args.part::args.parts]:
        tag = r["seed"] + "-" + r["arm"]
        folder = args.root / "films" / tag
        case = args.root / r["task"] / tag
        print("Rendering", tag, flush=True)
        info = capture(folder, case)
        if not args.capture_only:
            encode(folder, args.out / f"{tag}.mp4", info["frames"])
        print(tag, info["frames"], "frames", flush=True)


if __name__ == "__main__":
    main()
