"""Replay fixed thin-can motions through five real MuJoCo interfaces, without an LLM."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
import sys
import tempfile

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "environment"))
from pilot import EpisodeKey
from pilot_console import Bench, CHANNELS
from skillbook import OBSERVATIONS, Skillbook

ARMS = {"A": "전체 관측", "C": "별도 관측", "E": "선택 관측",
        "AP": "연속 동작 · 전체 관측", "F": "연속 동작 · 선택 관측"}
LABELS = {arm: "A′" if arm == "AP" else arm for arm in ARMS}
SELECTED = ["feel_contact", "sense_heat", "listen"]
SUBSET = {c for name in SELECTED for c in OBSERVATIONS[name]}
STAGES = ("캔 위로 접근", "캔 옆으로 하강", "그리퍼 닫기")


def check(condition, message):
    if not condition:
        raise AssertionError(message)


class TraceBench(Bench):
    """Record simulator state without triggering additional sensor reads."""

    def execute(self, command):
        result = super().execute(command)
        if command["op"] == "act":
            self.trace.append((self.steps, self.data.time, self.data.qpos.copy(), self.data.qvel.copy()))
            self.received.append(set(result["sensors"]))
        return result


def canonical(packet):
    samples = {}
    for channel, raw in packet.items():
        sample = dict(raw)
        if "image" in sample:
            sample["image"] = sha256(Path(sample["image"]).read_bytes()).hexdigest()
        samples[channel] = sample
    return samples


def frame(packet, camera, caption):
    sample = packet[camera]
    data = b64encode(Path(sample["image"]).read_bytes()).decode("ascii")
    return (f'<figure><img alt="{caption}" src="data:image/png;base64,{data}">'
            f'<figcaption>{caption} <b>{sample["t_s"]:.3f} s</b></figcaption></figure>')


def replay(key, arm, folder):
    folder.mkdir()
    bench = TraceBench(key, folder)
    bench.trace, bench.received = [], []
    try:
        book = Skillbook(bench, arm)
        start = book.greeting().get("initial", {}).get("sensors", {})
        full = arm in ("A", "AP")
        check(set(start) == (set(CHANNELS) if full else set()), f"{arm} initial sensors")
        # Same known target as check_post_action_sensing.py. Never used by the model runner.
        x, y = bench.data.body(bench.mission.warm_body).xpos[:2].tolist()
        above = {"xyz_m": [x, y, .076], "tilt_deg": -16}
        low = {"xyz_m": [x, y, .024], "tilt_deg": -6}
        grip = {"gap_mm": 26}
        actions = [{"skill": "move", **above}, {"skill": "move", **low}, {"skill": "set_grip", **grip}]
        if arm in ("AP", "F"):
            actions = [{"skill": "execute_sequence", "keyposes": [above, {**low, **grip}]}]
        if arm in ("E", "F"):
            actions[-1]["observe_after"] = SELECTED
        outputs = [book.step(action) for action in actions]
        if arm in ("AP", "F"):
            check(outputs[-1]["sequence"] == {"completed_actions": 3, "completed_keyposes": 2},
                  f"{arm} sequence counts")
        end = outputs[-1]["sensors"]
        expected = set(CHANNELS) if full else (set() if arm == "C" else SUBSET)
        middle = set(CHANNELS) if arm == "A" else set()
        check(bench.received == [middle, middle, expected], f"{arm} sensor delivery")
        check(set(end) == expected, f"{arm} endpoint channels")
        frames = []
        if arm == "A":
            frames = [frame(output["sensors"], "rgb_left", f"A · {stage}") for output, stage in zip(outputs, STAGES)]
        if arm == "AP":
            frames = [frame(end, "rgb_right", "A′ · 오른쪽 카메라"), frame(end, "wrist_rgb", "A′ · 손목 카메라")]
        if arm == "F":
            frames = [frame(end, "thermal", "F · 열화상")]
        return dict(trace=bench.trace, start=canonical(start), end=canonical(end), frames=frames,
                    commands=len(actions), robot=bench.robot_state())
    finally:
        bench.camera.close()


def verify(arm, result, records):
    baseline = records.get("A", result)
    check(len(result["trace"]) == 3, f"{arm} primitive count")
    for name, state, reference in zip(STAGES, result["trace"], baseline["trace"]):
        check(state[:2] == reference[:2], f"{arm} {name} clock")
        for field, value, original in zip(("qpos", "qvel"), state[2:], reference[2:]):
            check(np.isfinite(value).all() and np.array_equal(value, original), f"{arm} {name} {field}")
    for channel, sample in result["end"].items():
        check(sample == baseline["end"][channel], f"A vs {arm} {channel}")
    if arm == "AP":
        check(result["start"] == baseline["start"], "A vs AP initial samples")
        check(result["end"] == baseline["end"], "A vs AP endpoint")
    if arm == "F":
        check(result["end"] == records["E"]["end"], "E vs F endpoint")


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f5f6f4;color:#182e35;font:15px/1.55 system-ui,'Malgun Gothic',sans-serif;word-break:keep-all}
main{max-width:1120px;margin:auto;padding:36px 24px}header{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
strong{color:#006f61}header strong{font-size:13px;letter-spacing:.11em}h1{font-size:clamp(24px,4vw,36px);letter-spacing:-.05em;margin:12px 0 4px}
h2{font-size:20px;letter-spacing:-.035em;margin:30px 0 12px}p{margin:8px 0;color:#415861}
progress{accent-color:#008776;width:100%;height:8px}section{margin:22px 0 44px}
.gallery{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:12px 0}
figure{margin:0;overflow:hidden;background:white;border-radius:9px;border:1px solid #dfe6e5}
img{width:100%;display:block;aspect-ratio:16/9;object-fit:contain;background:#1d2a31}
figcaption{display:flex;justify-content:space-between;gap:6px;padding:8px 12px;font-size:13px}
.table{overflow:auto;background:white;border-radius:9px;border:1px solid #dfe6e5}
table{width:100%;border-collapse:collapse;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td,th{padding:10px 14px;border-bottom:1px solid #e4e9e8}th{background:#eaf0ef;color:#43585b;font-size:13px}
td:first-child,th:first-child{text-align:left}td:last-child{color:#006f61;font-weight:600}
small{color:#51676a;font-weight:400;font-size:13px}aside{padding:14px;background:#ffe5d9;color:#8e330c}
summary{cursor:pointer;color:#006f61}details{margin-top:16px}code{overflow-wrap:anywhere}
@media(max-width:660px){main{padding:24px 14px}.gallery{grid-template-columns:1fr}}
"""


def section(key, records):
    rows = []
    for arm, record in records.items():
        state = record["trace"][-1]
        sensors = record["end"]
        load = "—"
        if "touch_left" in sensors:
            force = [sum(f[2] for f in sensors[c]["xyz_N"]) for c in ("touch_left", "touch_right")]
            load = f"{force[0]:.3f} / {force[1]:.3f}"
        rows.append(f'<tr><td><b>{LABELS[arm]}</b>　{ARMS[arm]}</td><td>{record["commands"]}회</td>'
                    f'<td>{state[0]:,}</td><td>{state[1]:.3f}</td><td>{record["robot"]["gripper_gap_mm"]:.2f}</td>'
                    f'<td>{load}</td><td>{"기준" if arm == "A" else "일치"}</td></tr>')
    if not rows:
        return ""
    frames = "".join(f for r in records.values() for f in r["frames"])
    label = "표시 있음" if key.visibility == "labelled" else "열화상 구분"
    spacing = "넓은 간격" if key.spacing == "open" else "좁은 간격"
    readings = ""
    if "F" in records:
        readings = "<p><strong>파지 직후의 센서값도 일치했어.</strong> A와 A′의 전체 관측, E와 F의 촉각·열화상·소리를 각각 비교했어.</p>"
    return f"""<section><h2>얇은 캔　<small>시드 {key.seed}　/　{label}　/　{spacing}</small></h2>
<div class="gallery">{frames}</div><div class="table"><table><thead><tr>
<th>관측 방식</th><th>동작 명령</th><th>물리 스텝</th><th>시각 (s)</th><th>실측 간격 (mm)</th>
<th>좌·우 하중 (N)</th><th>물리 상태</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>{readings}
<small>세 동작이 끝날 때마다 A와 모든 위치·속도 값(qpos, qvel), 누적 스텝과 시각을 대조했어.
C는 별도 관측을 요청하지 않아 하중이 표시되지 않아. 열화상에는 마지막으로 촬영한 시각을 표시해.</small></section>"""


def publish(out, scenes, total, status, running=False, failure=""):
    count = sum(len(records) for _, records in scenes)
    refresh = '<meta http-equiv="refresh" content="4">' if running else ""
    error = f"<aside>{escape(failure)}</aside>" if failure else ""
    html = f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{refresh}<title>SO-ARM101 · 연속 동작 물리 검증</title><style>{STYLE}</style>
<main><header><strong>SO-ARM101　/　MUJOCO {mujoco.__version__}</strong><b>{status}　{count} / {total}</b></header>
<progress value="{count}" max="{total}"></progress>{error}
<h1>동작을 묶어도 같은 자세로 캔을 잡을까?</h1>
<p>같은 위치로 접근하고 하강한 뒤 그리퍼를 26 mm로 닫도록 지시했어. A·C·E에서는 세 번에 나눠 보내고
A′·F에서는 두 목표 자세와 파지를 한 번에 보냈어.</p>
<p><strong>고정 명령으로 실행한 물리 검증</strong>　모델 호출 0회 · 토큰 사용량과 작업 성공률은 평가하지 않았어.</p>
{''.join(section(key, records) for key, records in scenes)}
<details><summary>검증 방법</summary><p>시뮬레이터의 캔 중심 좌표를 사용해 높이 76 mm, 기울기 −16°에서 높이 24 mm, 기울기 −6°로 이동했어.
팔을 움직이는 동안에는 추가 센서 조회를 하지 않았어. A와 A′는 처음에도 모든 센서를 받고,
E와 F는 파지 직후에만 선택한 센서를 받도록 했어. 센서값과 측정 시각을 비교하고 이미지 파일은 바이트 단위로 검증했어.
화면의 동작 명령 수는 실험 코드가 보낸 요청 횟수야. 이 검증에서는 캔을 옮기거나 성공 판정을 내리지 않아.</p></details>
</main></html>"""
    temp = out.with_suffix(out.suffix + ".tmp")
    temp.write_text(html, encoding="utf-8", newline="\n")
    temp.replace(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "runs/keypose-check/index.html")
    parser.add_argument("--scenes", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    scenes = []
    total = len(ARMS) * args.scenes
    try:
        for i in range(args.scenes):
            key = EpisodeKey(2026155000 + i, ("labelled", "thermal_only")[i % 2],
                             ("open", "close")[i // 2], "can")
            records = {}
            scenes.append((key, records))
            with tempfile.TemporaryDirectory() as temp:
                for arm in ARMS:
                    publish(args.out, scenes, total, f"{LABELS[arm]} 실행 중", running=True)
                    print(f"seed {key.seed} arm {arm}", flush=True)
                    result = replay(key, arm, Path(temp) / arm)
                    verify(arm, result, records)
                    records[arm] = result
    except (Exception, KeyboardInterrupt) as error:
        publish(args.out, scenes, total, "검증 중단", failure=f"{type(error).__name__} {error}")
        raise
    publish(args.out, scenes, total, "검증 완료")
    print(f"{total} replays, 0 model calls. {args.out}")


if __name__ == "__main__":
    main()
