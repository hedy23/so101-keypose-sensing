"""Self-contained viewer for matched, model-free MuJoCo command replays."""
from base64 import b64encode
from html import escape
from pathlib import Path

if __package__:
    from .keypose_plan import ARMS, plan
else:
    from keypose_plan import ARMS, plan


TASK = {"can_transfer": "얇은 캔", "thermal_window": "가열 시험지",
        "warm_transfer": "따뜻한 통", "dropper": "스포이드"}
ARM = {arm: "A′" if arm == "AP" else arm for arm in ARMS}
PAIRS = {"AP": "A", "F": "E"}
SCENES = tuple(dict.fromkeys((r["task"], r["seed"]) for r in plan()))


def _key(run):
    return run["task"], str(run["seed"]), run["arm"]


def _comparison(done, arm, title):
    base = PAIRS[arm]
    pairs = [(done[t, s, base], done[t, s, arm]) for t, s in SCENES
             if (t, s, base) in done and (t, s, arm) in done]
    original = sum(a["requests"] for a, _ in pairs)
    bundled = sum(b["requests"] for _, b in pairs)
    matches = sum(bool(b["matched"]) for _, b in pairs)
    counts = f"{original} → {bundled}회" if pairs else "대기 중"
    change = f"{(bundled / original - 1) * 100:+.1f}%" if original else ""
    status = "warn" if matches < len(pairs) else "pass"
    detail = f"최종 상태 {matches}/{len(pairs)} 일치" if pairs else "두 조건을 모두 마치면 표시"
    return f"""<article><div><b>{base} → {ARM[arm]}　{title}</b>
<span>{len(pairs)} / {len(SCENES)}쌍</span></div>
<div><strong>{counts}</strong><em>{change}</em><small class="{status}">{detail}</small></div></article>"""


def _cell(done, key, now):
    if key == now:
        return '<td class="active">재생</td>'
    run = done.get(key)
    if not run:
        return '<td class="empty">·</td>'
    t, seed, arm = key
    status, mark, explanation = "", "", ""
    if arm in PAIRS and (t, seed, PAIRS[arm]) in done:
        if run["matched"] is not None:
            status, mark, explanation = (("pass", "✓", "일치") if run["matched"] else ("warn", "≠", "불일치"))
    tip = (f'{ARM[arm]}　원본 명령 {run["original_requests"]}회 · 재생 명령 {run["requests"]}회 · '
           f'거부 {run["rejected"]}회 · 시뮬레이션 {run["sim_s"]:.3f}초')
    if explanation:
        tip += f" · {PAIRS[arm]}와 최종 상태 {explanation}"
    return f'<td class="{status}" title="{escape(tip)}">{run["requests"]} {mark}</td>'


def _frames(records):
    frames = {}
    for run in reversed(records):
        task, seed, arm = _key(run)
        if task in frames or not run.get("image"):
            continue
        src = b64encode(run["image"]).decode("ascii")
        caption = f"{TASK[task]} · {ARM[arm]}"
        frames[task] = f"""<figure><img src="data:image/png;base64,{src}" alt="{caption} 재생 종료 화면">
<figcaption><b>{caption}</b><span>{escape(seed)}　{run['sim_s']:.2f} s</span></figcaption></figure>"""
        if len(frames) == 2:
            break
    return "".join(frames.values()) or "<p>첫 장면이 끝나면 화면이 표시됩니다.</p>"


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f6f6;color:#172d3c;font:14px/1.5 system-ui,'Malgun Gothic',sans-serif;font-variant-numeric:tabular-nums;word-break:keep-all}
main{max-width:1140px;margin:auto;padding:18px 24px}header,article div,figcaption,nav{display:flex;align-items:center;justify-content:space-between;gap:8px}
nav{font-size:12px;letter-spacing:.08em;color:#45616a}a{letter-spacing:0;color:#006856;text-underline-offset:3px}
h1{font-size:clamp(22px,3vw,30px);letter-spacing:-.055em;margin:7px 0}h2{font-size:16px;margin:0 0 8px}
header{flex-wrap:wrap}header b{font-size:16px;color:#006856}p,span,small{color:#516975}p{margin:7px 0 10px}span,small,figcaption{font-size:12px}
progress{display:block;width:100%;height:7px;accent-color:#007f70}section,.summary{display:grid;gap:14px;grid-template-columns:1.84fr 1fr}
.summary{grid-template-columns:1fr 1fr;margin:14px 0 18px}article,.table,figure{border-radius:10px;background:white;overflow:hidden;border:1px solid #d9e3e4}
article{padding:11px 16px}article div{flex-wrap:wrap}strong{font-size:24px;letter-spacing:-.035em}em{font-weight:700;font-style:normal;color:#12649a}small{margin-left:auto}
table{width:100%;border-collapse:collapse;text-align:right;white-space:nowrap}td,th{padding:3px 13px;border-bottom:1px solid #ecf1f2}
th{color:#526878;font-size:13px;background:#e7eef0}td:first-child,th:first-child{text-align:left}
td:nth-child(2){color:#526878;font-size:12px}td:nth-last-child(-n+2){background:#f3fbf9}tr:last-child td{border:0}
.empty{color:#9aadb2}.pass{font-weight:700;color:#006755}td.active{background:#185678;color:white;font-size:12px}
.warn,td.warn{color:#aa360a;background:#fff0e3;font-weight:700}aside{padding:10px;overflow-wrap:anywhere}
figure{margin:0 0 12px}img{width:100%;height:auto;display:block}figcaption{padding:7px 11px}footer{margin-top:10px;color:#526878;font-size:12px}
@media(max-width:850px){section{grid-template-columns:1fr}.frames{display:grid;gap:12px;grid-template-columns:1fr 1fr}}
@media(max-width:640px){main{padding:14px}.summary,.frames{grid-template-columns:1fr;gap:8px}td,th{padding:5px 6px}td{font-size:12px}.table{overflow:auto}strong{font-size:20px}}
"""


def publish(path, records, active, error=None):
    """Refresh only during a live run. Compare completed pairs on the same seed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {_key(r): r for r in records}
    total = len(SCENES) * len(ARMS)
    now = _key(active) if active is not None and error is None else None
    refresh = '<meta http-equiv="refresh" content="5">' if now else ""
    status = "재생 완료" if len(done) == total else "재생 종료"
    if now:
        t, seed, arm = now
        status = f"{TASK[t]} · {seed} · {ARM[arm]} 재생 중"
    if error is not None:
        status = "재생 중단"
    notice = f'<aside class="warn">{escape(str(error))}</aside>' if error is not None else ""
    columns = "".join(f"<th>{ARM[arm]}</th>" for arm in ARMS)
    rows = []
    for task, seed in SCENES:
        cells = "".join(_cell(done, (task, seed, arm), now) for arm in ARMS)
        rows.append(f"<tr><td>{TASK[task]}</td><td>{seed}</td>{cells}</tr>")
    page = f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{refresh}<title>SO-ARM101 · 16개 장면 명령 재생</title><style>{STYLE}</style><main>
<nav><b>SO-ARM101　/　MuJoCo</b><a href="index.html">고정 동작 검증 보기 ↗</a></nav>
<header><h1>16개 장면의 명령 재생</h1><b>{escape(status)}　{len(done)} / {total}</b></header>
<progress value="{len(done)}" max="{total}"></progress>{notice}
<p>기존 모델의 명령을 같은 장면에서 다시 실행했습니다. A′와 F는 연속 동작을 묶었습니다.
새 모델 호출은 0회이며 토큰 절감률과 작업 성공률은 평가하지 않습니다.</p>
<div class="summary">{_comparison(done, "AP", "전체 관측")}{_comparison(done, "F", "선택 관측")}</div>
<section><div><h2>장면별 명령 수 <span>　단위는 회 · ✓ 최종 상태 일치 · ≠ 불일치</span></h2>
<div class="table"><table><thead><tr><th>과제</th><th>시드</th>{columns}</tr></thead>
<tbody>{''.join(rows)}</tbody></table></div></div>
<div><h2>최근 재생 화면 <span>　관찰용 RGB</span></h2><div class="frames">{_frames(records)}</div></div></section>
<footer>합계와 변화율은 같은 시드에서 두 조건을 모두 마친 경우만 집계합니다.
명령 수에 마우스를 올리면 거부 횟수와 시뮬레이션 시간을 확인할 수 있습니다.</footer></main></html>"""
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(page, encoding="utf-8", newline="\n")
    temp.replace(path)
