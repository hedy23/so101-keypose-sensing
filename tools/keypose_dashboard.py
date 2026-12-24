"""Rebuild the linked charts and comparison tables from the 80 public runs."""
import csv
import json
import re

from keypose_plan import ARMS, ROOT, plan
from keypose_usage import usage, CHANNELS

SOURCE = ROOT / "experiments/keypose-study"
DOCS = ROOT / "docs"
NAMES = ("A", "C", "E", "A′", "F")
METHODS = ("전체 센서", "별도 요청", "동작 직후", "연속 전체", "연속 선택")
TASKS = {"can_transfer": "얇은 캔 이송", "thermal_window": "순간 가열 시험지",
         "warm_transfer": "따뜻한 통 이송", "dropper": "스포이드 한 방울"}
CHANNEL_NAMES = ("왼쪽 RGB", "오른쪽 RGB", "손목 RGB", "손목 깊이", "열화상", "음향", "양손 촉각")


def episodes(standalone):
    with (SOURCE / "keypose-episodes.csv").open(encoding="utf-8", newline="") as stream:
        raw = list(csv.DictReader(stream))
    expected = {(r["task"], int(r["seed"]), r["arm"], r["fixture"]) for r in plan()}
    output = []
    for r in raw:
        key = r["task"], int(r["seed"]), r["arm"], r["fixture"]
        if key not in expected:
            raise ValueError(f"Extra or duplicate case {key}")
        expected.remove(key)
        item = {k: r[k] for k in ("task", "arm", "outcome", "fixture", "source")}
        item.update({k: int(r[k]) for k in ("seed", "calls", "input_tokens", "output_tokens", "total_tokens")})
        item.update(estimated_usd=float(r["estimated_usd"]), standalone_sensing=standalone[key[1:3]])
        if item["input_tokens"] + item["output_tokens"] != item["total_tokens"]:
            raise ValueError(f"Token mismatch for {key}")
        output.append(item)
    if expected:
        raise ValueError(f"Missing cases: {expected}")
    return sorted(output, key=lambda r: (r["seed"], ARMS.index(r["arm"])))


def row(name, values):
    return '<tr><th scope="row">' + name + '</th>' + ''.join(f'<td>{v}</td>' for v in values) + '</tr>'


def update(html, data, sensors):
    totals, tasks, channels = [], [], []
    cols = ''
    for arm, name, method in zip(ARMS, NAMES, METHODS):
        full = name + " · " + method
        cols += (f'<th scope="col" aria-label="{full}" title="{full}"><span class="long-label">{full}</span>'
                 f'<span class="short-label">{name}</span></th>')
        part = [r for r in data if r["arm"] == arm]
        wins = sum(r["outcome"] == "success" for r in part)
        cost = sum(r["estimated_usd"] for r in part)
        totals.append(row(full, [f'{wins} / {len(part)}', sum(r["calls"] for r in part),
                          sum(r["standalone_sensing"] for r in part), '$' + f'{cost / wins:.3f}' if wins else "—"]))
    for task, name in TASKS.items():
        values = []
        for arm in ARMS:
            part = [r for r in data if r["arm"] == arm and r["task"] == task]
            wins = sum(r["outcome"] == "success" for r in part)
            mean = sum(r["calls"] for r in part) / len(part)
            values.append(f'{wins}/{len(part)} · {mean:.1f}회')
        tasks.append(row(name, values))
    for ch, name in zip(CHANNELS, CHANNEL_NAMES):
        channels.append(row(name, [sensors[arm][ch] for arm in ARMS]))
    for tid, first, body in (("condition-totals", None, totals), ("task-totals", "과제", tasks),
                             ("channel-totals", "센서", channels)):
        pattern = rf'(<table id="{tid}">.*?<thead><tr>)(.*?)(</tr></thead><tbody>).*?</tbody>'
        def replace(m):
            header = m[2] if first is None else f'<th scope="col">{first}</th>' + cols
            return m[1] + header + m[3] + ''.join(body) + '</tbody>'
        html, count = re.subn(pattern, replace, html, flags=re.DOTALL)
        if count != 1:
            raise ValueError(f"Expected one table {tid}")
    return html


def main():
    standalone, sensors = usage()
    data = episodes(standalone)
    index = DOCS / "index.html"
    updated = update(index.read_text(encoding="utf-8"), data, sensors)
    script = "window.keyposeEpisodes = " + json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + ";\n"
    (DOCS / "sensing-feedback/keypose-episodes.js").write_text(script, encoding="utf-8", newline="\n")
    index.write_text(updated, encoding="utf-8", newline="\n")
    print(len(data), "runs,", sum(r["calls"] for r in data), "calls")


if __name__ == "__main__":
    main()
