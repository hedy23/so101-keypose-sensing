"""Publish a Korean comparison from historical receipts, replay and optional new model runs."""
import argparse
import csv
from decimal import Decimal
from pathlib import Path

from keypose_plan import ARMS, ROOT, plan
from summarize_keypose_study import HISTORICAL, historical, total_cost

EXPERIMENT = ROOT / "experiments/keypose-study"
PAGE = ROOT / "docs/keypose-study/results.html"
TASKS = {"all": "전체", "can_transfer": "얇은 캔", "warm_transfer": "따뜻한 통",
         "thermal_window": "가열 시험지", "dropper": "스포이드"}
LABEL = {"A": "A", "C": "C", "E": "E", "AP": "A′", "F": "F"}
REFERENCE = {"AP": "A", "F": "E"}
SOURCES = {"historical-2026-12-05": "기존 실측", "new": "신규 실측", "unmeasured": "미측정"}
FIELDS = ("episodes", "success", "calls", "input_tokens", "output_tokens", "total_tokens")


def indexed(rows, keys, expected):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key in result:
            raise ValueError(f"Duplicate case: {key}")
        result[key] = row
    if set(result) != expected:
        raise ValueError(f"Unmatched cases: {set(result) ^ expected}")
    return result


def load_inputs(live_root):
    keys = ("task", "seed", "arm")
    cases = {tuple(r[k] for k in keys) for r in plan()}
    old = indexed(historical(HISTORICAL), keys, {k for k in cases if k[2] not in REFERENCE})
    with (EXPERIMENT / "replay.csv").open(encoding="utf-8-sig", newline="") as stream:
        replay = indexed(csv.DictReader(stream), keys, cases)
    for (task, seed, arm), row in replay.items():
        if arm in REFERENCE:
            base = replay[task, seed, REFERENCE[arm]]
            equal = all(row[k] == base[k] for k in ("sim_s", "state_sha256", "outcome", "rejected"))
            if str(equal) != row["matched"] or row["original_requests"] != base["requests"]:
                raise ValueError(f"Inconsistent replay pair: {seed}-{arm}")
        else:
            original = old[task, seed, arm]
            if original["outcome"] != row["outcome"] or original["calls"] != int(row["requests"]):
                raise ValueError(f"Original and replay disagree: {seed}-{arm}")
    live = {}
    if live_root:
        with (live_root / "keypose-summary.csv").open(encoding="utf-8-sig", newline="") as stream:
            live = indexed(csv.DictReader(stream), ("task", "arm"), {(t, a) for t in TASKS for a in ARMS})
        for arm in ARMS:
            total = live["all", arm]
            parts = [live[t, arm] for t in TASKS if t != "all"]
            if (total["source"] not in ("new", "historical-2026-12-05")
                    or arm in REFERENCE and total["source"] != "new"
                    or any(r["source"] != total["source"] for r in parts)
                    or any(int(total[k]) != sum(int(r[k]) for r in parts) for k in FIELDS)):
                raise ValueError(f"Inconsistent live summary: {arm}")
    return old, replay, live


def pct(n, d):
    return None if n is None or not d else round(100 * n / d, 4)


def change(n, base):
    return pct(n - base, base) if n is not None and base else None


def report(live_root=None):
    old, replay, live = load_inputs(live_root)
    rows = []
    for task in TASKS:
        group = {}
        for arm in ARMS:
            keys = [k for k in replay if k[2] == arm and task in ("all", k[0])]
            n = len(keys)
            if live:
                r = live[task, arm]
                stats = {k: int(r[k]) for k in FIELDS}
                if (min(stats.values()) < 0 or stats["episodes"] != n or stats["success"] > n
                        or stats["total_tokens"] != stats["input_tokens"] + stats["output_tokens"]):
                    raise ValueError(f"Invalid live counts: {task}-{arm}")
                cost = Decimal(r["estimated_usd"]) if r["estimated_usd"] else None
                source = r["source"]
            elif arm in REFERENCE:
                stats = dict.fromkeys(FIELDS)
                cost, source = None, "unmeasured"
            else:
                samples = [old[k] for k in keys]
                stats = {k: sum(r[k] for r in samples) for k in ("calls", "input_tokens", "output_tokens")}
                stats.update(episodes=n, success=sum(r["outcome"] == "success" for r in samples),
                             total_tokens=stats["input_tokens"] + stats["output_tokens"])
                cost, source = total_cost(r["estimated_usd"] for r in samples), samples[0]["source"]
            wins = stats["success"]
            unit_cost = cost / wins if wins and cost is not None else None
            per_call = round(stats["total_tokens"] / stats["calls"], 2) if stats["calls"] else None
            per_success = round(stats["total_tokens"] / wins, 2) if wins else None
            subset = [replay[k] for k in keys]
            requests = sum(int(r["requests"]) for r in subset)
            successes = sum(r["outcome"] == "success" for r in subset)
            ref = REFERENCE.get(arm)
            base_requests = group[ref]["replay_requests"] if ref else None
            result = dict(task=task, arm=arm, source=source, **stats, success_pct=pct(wins, n),
                          tokens_per_call=per_call, tokens_per_success=per_success,
                          estimated_usd=cost, estimated_usd_per_success=unit_cost,
                          replay_episodes=n, replay_success=successes, replay_success_pct=pct(successes, n),
                          replay_requests=requests, replay_reference=ref,
                          replay_request_change_pct=change(requests, base_requests),
                          replay_rejected=sum(int(r["rejected"]) for r in subset),
                          physics_matches=sum(r["matched"] == "True" for r in subset) if ref else None)
            group[arm] = result
            for name in ("calls", "total_tokens", "estimated_usd_per_success"):
                result[f"{name}_vs_A_pct"] = change(result[name], group["A"][name])
            rows.append(result)
    return rows


def fmt(n, spec=","):
    return "—" if n is None else format(n, spec)


def delta(n):
    return "—" if n is None else f"{n:+.1f}%"


def table(headers, records):
    head = "".join(f'<th scope="col">{h}</th>' for h in headers)
    body = "".join(f'<tr><th scope="row">{row[0]}</th>' + "".join(f"<td>{v}</td>" for v in row[1:])
                   + "</tr>" for row in records)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def hypothetical(group):
    """Keep retrospective arithmetic separate from the measured tables."""
    path = EXPERIMENT / "token-scenario.csv"
    if not path.exists() or group["F"]["source"] != "unmeasured":
        return ""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        cases = indexed(csv.DictReader(stream), ("task", "seed", "scenario"),
                        {(r["task"], r["seed"], r["arm"]) for r in plan("extension")})
    totals = {}
    for arm, base in REFERENCE.items():
        subset = [r for r in cases.values() if r["scenario"] == arm]
        if sum(int(r["source_total_tokens"]) for r in subset) != group[base]["total_tokens"]:
            raise ValueError(f"Scenario differs from source ledger: {arm}")
        totals[arm] = sum(int(r["scenario_total_tokens"]) for r in subset)
    a, e, ap, f = group["A"]["total_tokens"], group["E"]["total_tokens"], totals["AP"], totals["F"]
    return f"""<article><b>가정 계산 · 모델 실측 전</b>
    <p>기존 A의 {a:,}토큰과 E의 {e:,}토큰에서 각 명령 묶음의 첫 입력만 남기고 모든 출력은 그대로 합산했다.
    이 가정에서 A′는 {ap:,}토큰(A 대비 {change(ap,a):+.2f}%), F는 {f:,}토큰(E 대비 {change(f,e):+.2f}%, A 대비 {change(f,a):+.2f}%)이다.
    새 명령 형식과 경로 계획에 드는 토큰, 관측·이력의 변화, 재시도는 반영하지 않았다.</p></article>"""


def panel(task, rows):
    group = {r["arm"]: r for r in rows if r["task"] == task}
    n = group["A"]["replay_episodes"]
    measured, playback, totals = [], [], []
    for arm, r in group.items():
        name, status = LABEL[arm], SOURCES[r["source"]]
        score = "—" if r["success"] is None else f'{r["success"]}/{n} · {r["success_pct"]:.2f}%'
        price = r["estimated_usd_per_success"]
        measured.append([name, status, score, fmt(r["calls"]), fmt(r["tokens_per_call"], ",.0f"),
                         f'<b>{fmt(r["total_tokens"])}</b>', delta(r["total_tokens_vs_A_pct"]),
                         "—" if price is None else "$" + fmt(price, ".3f")])
        totals.append([name, fmt(r["input_tokens"]), fmt(r["output_tokens"]),
                       fmt(r["tokens_per_success"], ",.0f"), delta(r["calls_vs_A_pct"]),
                       "—" if r["estimated_usd"] is None else "$" + fmt(r["estimated_usd"], ".3f")])
        ref = r["replay_reference"]
        playback.append([name, f'{r["replay_success"]}/{n} · {r["replay_success_pct"]:.2f}%',
                         r["replay_requests"], ref or "—", delta(r["replay_request_change_pct"]),
                         r["replay_rejected"], f'{r["physics_matches"]}/{n}' if ref else "—"])
    results = table(["조건", "출처", "작업 성공", "모델 호출", "토큰/호출", "총 토큰", "토큰 Δ A", "성공당 환산액"], measured)
    detail = table(["조건", "입력 토큰", "출력 토큰", "성공당 토큰", "호출 Δ A", "총 환산액"], totals)
    replay = table(["조건", "재생 통과", "환경 명령", "기준", "명령 변화", "거부 횟수", "물리 일치"], playback)
    a, f = group["A"]["total_tokens"], group["F"]["total_tokens"]
    note = (f'F가 A보다 적은 토큰을 쓰려면 {n}개 장면에서 총 <b>{a-1:,}토큰 이하</b>를 써야 한다.'
            if f is None else f'F는 총 {f:,}토큰을 사용했다. A 대비 <b>{delta(change(f,a))}</b>, '
            f'E 대비 <b>{delta(change(f,group["E"]["total_tokens"]))}</b>, '
            f'A′ 대비 <b>{delta(change(f,group["AP"]["total_tokens"]))}</b>다.')
    return f"""<section id="panel-{task}">
<h2>모델 사용량과 작업 성공률 <small>{n}개 장면</small></h2>
{results}
<p>총 토큰은 호출 수에 호출당 평균 토큰을 곱한 값이다. 평균은 정수로 반올림했다. Δ A는 A 대비 변화율이다.</p>
<aside>{note} 성공률도 함께 비교해야 한다.</aside>
<h2>입력과 출력 <small>실패한 실행도 합산</small></h2>
{detail}
<p>총 토큰은 입력과 출력의 합이다. 캐시 입력과 추론 출력은 이미 포함되어 있다. 성공당 수치는 전체 사용량을 성공 수로 나눴다. 환산액은 기존 연구의 API 단가를 적용한 추정치다.</p>
<h2>기록된 명령의 MuJoCo 재생 <small>{5*n}회 재생 · 모델 호출 0회</small></h2>
{replay}
<p>원본의 이동을 최대 3개씩 묶고 직후의 파지 명령을 마지막 목표에 붙였다. 물리 일치는 기준과 관절 위치·속도, 제어값, 시뮬레이션 시각, 판정, 거부 횟수가 모두 같은 장면 수다.</p>
{hypothetical(group) if task == 'all' else ''}
</section>"""


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f6f6;color:#172d3c;font:14px/1.6 system-ui,'Malgun Gothic',sans-serif;word-break:keep-all;font-variant-numeric:tabular-nums}
main{max-width:1170px;margin:auto;padding:24px}nav,footer{display:flex;flex-wrap:wrap;gap:16px;align-items:center;font-size:13px;color:#486470}
nav b{margin-right:auto;letter-spacing:.06em}a{color:#006856;text-underline-offset:4px}
h1{font-size:clamp(23px,3vw,32px);letter-spacing:-.055em;margin:14px 0 3px}h2{font-size:18px;letter-spacing:-.025em;margin:20px 0 8px}
p{color:#486470;margin:7px 0 14px}section p{font-size:13px}small{font-size:13px;color:#006856;margin-left:10px}
input{position:absolute;opacity:0}label{display:inline-block;padding:6px 16px;border-radius:6px;margin:3px 4px 0 0;color:#345360;background:#e1e9ec;cursor:pointer;font-weight:650}
input:checked+label{background:#006856;color:white}input:focus-visible+label{outline:3px solid #2971a0;outline-offset:2px}section{display:none}
.scroll{overflow:auto;border:1px solid #d5e1e3;border-radius:9px;background:white}
table{border-collapse:collapse;width:100%;text-align:right;white-space:nowrap}td,th{padding:7px 12px}
thead{background:#e4edef;color:#415e68;font-size:13px}th:first-child{text-align:left}
tbody tr+tr{border-top:1px solid #e4edef}tbody tr:nth-last-child(-n+2){background:#f2fbf8}
tbody tr:hover{background:#e7f2f7}tbody th,aside b{color:#006856}aside{background:#dfeeea;padding:11px 16px;border-left:3px solid #007764}
article{background:#fff5df;padding:11px 16px;color:#764910;border-left:3px solid #b47824}article p{margin:3px 0 0;color:#66491e}
footer{border-top:1px solid #d1dfe2;padding-top:12px;margin-top:18px}
@media(max-width:700px){main{padding:14px}td,th,label{padding:6px 9px;font-size:13px}small{display:block;margin-left:0}th:first-child{position:sticky;left:0;background:#e4edef}}
"""


def page(rows):
    selectors = ",".join(f"#tab-{t}:checked~#panel-{t}" for t in TASKS)
    tabs = "".join(f'<input id="tab-{t}" type="radio" name="task"{" checked" if t=="all" else ""}>'
                   f'<label for="tab-{t}">{name}</label>' for t, name in TASKS.items())
    panels = "".join(panel(task, rows) for task in TASKS)
    source = {r["source"] for r in rows}
    note = ("A·C·E는 기존 모델 실행 48회의 기록이다. A′·F의 모델 사용량과 작업 성공률은 아직 측정하지 않았다."
            if "unmeasured" in source else "A·C·E는 기존 48회(R4 그리퍼), A′·F는 신규 32회다. 같은 시드를 사용해도 실행 시기와 그리퍼 형상이 다를 수 있다."
            if len(source) > 1 else "다섯 조건 모두 새로 실행한 모델의 사용량과 판정을 집계했다.")
    if len(source) > 1 and "unmeasured" not in source:
        profiles = {r.get("geometry_profile") for r in rows if r["source"] == "new"}
        if profiles == {"public-schematic"}:
            note = ("기존 A·C·E 48회는 R4 그리퍼, 후속 A′·F 32회는 공개 근사 형상을 사용했다. "
                    "시드가 같아도 실행 시기와 로봇의 외형이 달라 두 실험의 비교는 탐색적이다.")
    viewer = ('<a href="actions.html">A′·F 호출별 동작</a>'
              if "unmeasured" not in source and len(source) > 1 and (PAGE.parent / "actions.html").is_file() else "")
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>연속 동작과 선택 관측 실험 결과 · Sensor Skillbook</title>
<style>{STYLE}{selectors}{{display:block}}</style></head>
<body><main><nav><b>SENSOR SKILLBOOK　/　SO-ARM101</b>{viewer}<a href="replay.html">기존 명령 재생</a><a href="index.html">파지 검증</a></nav>
<h1>연속 동작과 선택 관측 실험 결과</h1>
<p>{note}<br>아래 재생에서는 이미 기록된 명령을 사용했다. 재생 통과율과 명령 감소율로 새 모델의 성공률이나 토큰 절감률을 판단할 수 없다.</p>
{tabs}{panels}
<footer>전체 관측 A · 별도 관측 C · 동작 직후 선택 관측 E · 연속 동작과 전체 관측 A′ · 연속 동작과 선택 관측 F</footer>
</main></body></html>
"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live-root", type=Path, help="Directory with the completed keypose-summary.csv")
    args = p.parse_args()
    archived = EXPERIMENT if (EXPERIMENT / "keypose-summary.csv").is_file() else None
    folder = args.live_root or archived
    rows = report(folder)
    manifest = folder / "manifest.json" if folder else None
    if manifest and manifest.is_file():
        import json
        profile = json.loads(manifest.read_bytes())["geometry_profile"]
        for row in rows:
            row["geometry_profile"] = profile if row["source"] == "new" else "R4"
    for filename, overall in (("results.csv", True), ("by-task.csv", False)):
        with (EXPERIMENT / filename).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(r for r in rows if (r["task"] == "all") == overall)
    PAGE.parent.mkdir(parents=True, exist_ok=True)
    PAGE.write_text(page(rows), encoding="utf-8", newline="\n")
    print(f"Saved {len(rows)} rows and {PAGE.name}")


if __name__ == "__main__":
    main()
