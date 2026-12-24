"""Update the integrated project page from the completed 32-run extension."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "docs/index.html"
NAMES = {"A": "A · 전체", "C": "C · 별도 요청", "E": "E · 선택",
         "AP": "A′ · 연속 동작과 전체 관측", "F": "F · 연속 동작과 선택 관측"}
SECTION = '<section class="result-block" id="keypose-results" aria-labelledby="keypose-results-title">'
REPLAY = '<section class="result-block" id="keypose-replay" aria-labelledby="keypose-title">'
VIEWER = '<a href="keypose-study/actions.html">A′·F 후속 실험 32회 · 호출별 명령 보기</a>'


def measured(rows):
    group = {}
    for row in rows:
        if row["task"] != "all":
            continue
        arm = row["arm"]
        source = "new" if arm in ("AP", "F") else "historical-2026-12-05"
        if (arm not in NAMES or arm in group or row["source"] != source or row["episodes"] != 16
                or not 0 <= row["success"] <= 16 or row["calls"] < 16
                or min(row["input_tokens"], row["output_tokens"]) < 0
                or row["input_tokens"] + row["output_tokens"] != row["total_tokens"]):
            raise ValueError(f"Invalid extension data for {arm}")
        group[arm] = row
    if set(group) != set(NAMES) or not group["A"]["total_tokens"]:
        raise ValueError("Expected complete A/C/E and A′/F measurements")
    return group


def comparison(group):
    def difference(arm, ref):
        base = group[ref]["total_tokens"]
        return f'{(group[arm]["total_tokens"] - base) / base:+.1%}' if base else "—"

    def heading(scope, full, short):
        if full == short:
            return f'<th scope="{scope}">{full}</th>'
        return (f'<th scope="{scope}" aria-label="{full}" title="{full}">'
                f'<span class="long-label">{full}</span><span class="short-label">{short}</span></th>')

    headers = (("조건", "조건"), ("성공 / 배정", "성공"), ("모델 호출", "호출"),
               ("입력 토큰", "입력"), ("출력 토큰", "출력"), ("총 토큰", "총 토큰"),
               ("A 대비 총 토큰", "A 대비"), ("성공당 환산액", "성공당 $"))
    head = "".join(heading("col", *labels) for labels in headers)
    body = []
    for arm, label in NAMES.items():
        r = group[arm]
        price = r["estimated_usd_per_success"]
        cells = (f'{r["success"]} / 16', f'{r["calls"]:,}', f'{r["input_tokens"]:,}', f'{r["output_tokens"]:,}',
                 f'<strong>{r["total_tokens"]:,}</strong>', "기준" if arm == "A" else difference(arm, "A"),
                 "—" if price is None else f"${price:.3f}")
        name = heading("row", label, label.split(" · ")[0])
        body.append(f"<tr>{name}" + "".join(f"<td>{v}</td>" for v in cells) + "</tr>")
    return f"""{SECTION}
<h3 id="keypose-results-title">연속 동작을 계획하면 총 토큰은 얼마나 달라질까?</h3>
<p>기존 16개 장면에서 모델이 한 번에 최대 세 개의 목표 자세를 정하도록 했다. 마지막 동작이 끝나면 A′는 전체 센서를, F는 미리 선택한 센서를 받는다. 두 조건 모두 중간에 관측이 필요하면 한 동작만 지시할 수 있다.</p>
<div class="table-viewport" tabindex="0" role="region" aria-label="기존 세 조건과 후속 두 조건의 모델 사용량과 성공 횟수">
<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>
<p>전체 관측에서 A′의 총 토큰 변화율은 A 대비 <strong>{difference("AP", "A")}</strong>, 선택 관측에서 F의 변화율은 E 대비 <strong>{difference("F", "E")}</strong>였다. 같은 후속 실험에서 F와 A′를 비교하면 <strong>{difference("F", "AP")}</strong>다.</p>
<p class="note">A·C·E는 R4 정밀 그리퍼로 실행한 기존 48회, A′·F는 공개 근사 형상(public-schematic)으로 실행한 후속 32회다. 실행 시기와 카메라에 보이는 그리퍼가 달라 두 실험의 차이를 동작 묶기의 효과만으로 해석하기 어렵다. 실패도 합산했다. 총 토큰은 입력과 출력의 합이며 성공당 환산액은 API 단가로 계산한 총액을 성공 수로 나눈 값이다.</p>
<p class="links">{VIEWER}<a href="keypose-study/results.html">과제별 토큰·비용·성공률</a></p>
</section>"""


def build(html, rows):
    """Keep the original three-arm player and charts intact on every rebuild."""
    block = comparison(measured(rows))
    start = SECTION if SECTION in html else REPLAY
    if html.count(start) != 1 or html.count(REPLAY) != 1:
        raise ValueError("Expected one keypose replay section in the project page")
    html = html[:html.index(start)] + block + "\n" + html[html.index(REPLAY):]
    html = html.replace("같은 MuJoCo 장면 16개에서 세 가지 관측 방식을 비교했다.",
                        "MuJoCo 16개 장면에서 기존 세 관측 방식과 연속 동작을 허용한 두 조건을 비교했다.")
    html = html.replace("같은 16개 장면에서 세 방식 모두 15번 성공했다.",
                        "기존 A·C·E 실험에서는 16개 장면 중 각 조건이 15번 성공했다.")
    html = html.replace("이번 실험에서는 <strong>전체 센서를", "기존 세 조건 중에서는 <strong>전체 센서를")
    html = html.replace("<p>요청을 동작에 묶자 호출이 270회에서 192회로 줄었다.",
                        "<p>기존 세 조건에서 센서 요청을 동작에 묶자 호출이 270회에서 192회로 줄었다.")
    html = html.replace('<a href="#keypose-replay">A′·F 연속 동작 재생</a>',
                        '<a href="#keypose-results">A′·F 실측 결과</a>')
    anchor = '<a href="#comparison">성공률·호출·비용</a>'
    toc = '<a href="#keypose-results">연속 동작 실측</a>'
    if toc not in html:
        html = html.replace(anchor, anchor + toc, 1)
    player = '<p id="cohort-progress"'
    link = f'<p class="links">{VIEWER}</p>'
    if link not in html:
        html = html.replace(player, link + "\n" + player, 1)
    html = html.replace("A′·F · 연속 동작을 묶으면 명령은 얼마나 줄어들까?", "별도 검증 · 기존 명령을 묶어 재생하면?")
    html = html.replace("위 본실험에서 A·C·E는 모델이 직접 판단했다. 이번 재생에서는 모델을 새로 호출하지 않았다. A′와 F의 실제 토큰 사용량·비용·성공률은 아직 측정하지 않았다.",
                        "이 표는 기존 명령을 묶어 재생했을 때의 환경 명령 수다. 모델 호출은 0회이며 명령 감소율과 위 실측 토큰 변화율은 각각 따로 계산했다.")
    html = html.replace('<a href="keypose-study/results.html">토큰·비용·과제별 비교</a> · ', "")
    if "아직 측정하지 않았다" in html[html.index(REPLAY):html.index("</section>", html.index(REPLAY))]:
        raise ValueError("Stale measurement note in the replay section")
    return html


def main():
    from keypose_results import report

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-root", type=Path, default=ROOT / "experiments/keypose-study")
    parser.add_argument("--out", type=Path, default=INDEX)
    args = parser.parse_args()
    page = build(INDEX.read_text(encoding="utf-8"), report(args.live_root))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    temp = args.out.with_suffix(args.out.suffix + ".tmp")
    temp.write_text(page, encoding="utf-8", newline="\n")
    temp.replace(args.out)
    print(f"Saved {args.out}")


if __name__ == "__main__":
    main()
