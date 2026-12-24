"""Build the script-free five-arm comparison figure from the public episode ledger."""
import csv
import math
import xml.etree.ElementTree as ET

from keypose_plan import ARMS, ROOT, plan

LEDGER = ROOT / "experiments/keypose-study/keypose-episodes.csv"
OUTPUT = ROOT / "docs/sensing-feedback/keypose-comparison.svg"
TASKS = {
    "can_transfer": ("얇은 캔", "#69cbd0"),
    "thermal_window": ("시험지", "#ffae76"),
    "warm_transfer": ("따뜻한 통", "#abb4fc"),
    "dropper": ("스포이드", "#e39ac6"),
}
NAMES = ("전체 센서", "별도 요청", "동작 직후", "연속·전체", "연속·선택")
PANEL = "#151d19"


def read_scenes(path):
    expected = {(r["seed"], r["arm"]): (r["task"], r["fixture"]) for r in plan()}
    scenes = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row["seed"], row["arm"])
            if expected.pop(key, None) != (row["task"], row["fixture"]):
                raise ValueError(f"Duplicate or unmatched episode {key}")
            row["calls"] = int(row["calls"])
            usd = row["estimated_usd"] = float(row["estimated_usd"])
            if (row["calls"] < 1 or not math.isfinite(usd) or usd < 0
                    or row["outcome"] not in ("success", "failed", "timeout")):
                raise ValueError(f"Invalid episode {key}")
            scenes.setdefault(int(row["seed"]), {})[row["arm"]] = row
    if expected or len(scenes) != 16:
        raise ValueError("The complete 16-scene, five-condition ledger is required")
    return [[scenes[seed][arm] for arm in ARMS] for seed in sorted(scenes)]


def text(parent, x, y, value, size=20, color="#d4dfd7", anchor="start", weight=400):
    ET.SubElement(parent, "text", {"x": str(x), "y": str(y), "fill": color, "text-anchor": anchor,
                                   "font-size": str(size), "font-weight": str(weight)}).text = value


def chart(root, scenes, offset, key, title, tick):
    panel = ET.SubElement(root, "g", transform=f"translate(0 {offset})")
    text(panel, 36, 34, title, 25, "#f1f6f0", weight=700)
    count = max(1, math.ceil(max(row[key] for scene in scenes for row in scene) / tick))
    xs = [122 + 161 * i for i in range(len(ARMS))]

    def y(n):
        return f"{341 - n * 264 / (count * tick):.3f}"

    for step in range(count + 1):
        n = step * tick
        ET.SubElement(panel, "line", x1="89", x2="799", y1=y(n), y2=y(n), stroke="#3b4b42")
        text(panel, 75, float(y(n)) + 7, str(n) if key == "calls" else f"{n:.2f}", anchor="end")
    for x, arm, name in zip(xs, ARMS, NAMES):
        code = "A′" if arm == "AP" else arm
        text(panel, x, 376, code, 23, "#f1f6f0", "middle", 700)
        text(panel, x, 405, name, anchor="middle")

    # Draw all trajectories before the markers, and draw failures last.
    lines = ET.SubElement(panel, "g", fill="none", opacity="0.80",
                          attrib={"stroke-width": "2.2", "stroke-linejoin": "round"})
    dots = ET.SubElement(panel, "g")
    crosses = ET.SubElement(panel, "g", fill="none", attrib={"stroke-linecap": "round"})
    for i, scene in enumerate(scenes):
        name, color = TASKS[scene[0]["task"]]
        # Same per-scene horizontal offset across conditions. Values on the y-axis are exact.
        dx = (i - (len(scenes) - 1) / 2) * 1.6
        points = [(f"{x + dx:.1f}", y(row[key])) for x, row in zip(xs, scene)]
        ET.SubElement(lines, "polyline", points=" ".join(f"{x},{v}" for x, v in points), stroke=color)
        for row, (x, v) in zip(scene, points):
            passed = row["outcome"] == "success"
            if passed:
                marker = ET.SubElement(dots, "circle", cx=x, cy=v, r="5", fill=color, opacity=".9")
            else:
                marker = ET.SubElement(crosses, "g", transform=f"translate({x} {v})")
                for stroke, width in ((PANEL, "7"), (color, "3.5")):
                    ET.SubElement(marker, "path", d="M-6-6 L6 6 M-6 6 L6-6", stroke=stroke,
                                  attrib={"stroke-width": width})
            value = f"{row['calls']}회" if key == "calls" else f"${row['estimated_usd']:.4f}"
            ET.SubElement(marker, "title").text = " · ".join(
                [name, row["seed"], row["arm"].replace("AP", "A′"), "성공" if passed else "실패", value])


def figure(scenes):
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width="860", height="1040",
                      viewBox="0 0 860 1040", role="img",
                      attrib={"aria-labelledby": "title desc", "xml:lang": "ko",
                              "font-family": "Apple SD Gothic Neo, Noto Sans KR, Malgun Gothic, sans-serif"})
    ET.SubElement(root, "title", id="title").text = "같은 16개 장면에서 비교한 모델 호출 수와 API 단가 환산액"
    ET.SubElement(root, "desc", id="desc").text = (
        "각 선은 한 장면의 A, C, E, A′, F 실행을 연결한다. 실패한 실행은 ×로 표시하고 집계에 포함했다.")
    ET.SubElement(root, "rect", width="860", height="1040", fill=PANEL)
    for x, (name, color) in zip((42, 178, 318, 485), TASKS.values()):
        ET.SubElement(root, "circle", cx=str(x), cy="42", r="7", fill=color)
        text(root, x + 17, 49, name)
    text(root, 822, 49, "● 성공     × 실패", anchor="end")
    for y in (78, 524, 970):
        ET.SubElement(root, "line", x1="36", x2="824", y1=str(y), y2=str(y), stroke="#3b4b42")
    chart(root, scenes, 94, "calls", "실행당 모델 호출 수 (회)", 5)
    chart(root, scenes, 540, "estimated_usd", "실행당 API 단가 환산액 (USD)", .5)
    text(root, 36, 1013, "같은 장면을 선으로 연결했다. 16개 장면 × 5개 조건 = 80회 실행", color="#b5c5bb")
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"


if __name__ == "__main__":
    OUTPUT.write_text(figure(read_scenes(LEDGER)), encoding="utf-8", newline="\n")
    print(f"Saved {OUTPUT.name}")
