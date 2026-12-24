"use strict";
(() => {
  const host = document.getElementById("outcome-chart");
  const brief = document.getElementById("brief-bars");
  const episodes = window.keyposeEpisodes;
  if (!host || !Array.isArray(episodes)) return;
  const arms = [
    ["A", "전체 센서", "var(--all)"],
    ["C", "별도 요청", "var(--separate)"],
    ["E", "동작 직후", "var(--after)"],
    ["AP", "연속 전체", "var(--keypose-all, #b9acff)"],
    ["F", "연속 선택", "var(--keypose-select, #72ddae)"]
  ];
  // Leave the static comparison tables intact if any matched result is missing.
  const scene = row => row.task + "/" + row.seed;
  const scenes = new Set(episodes.map(scene));
  if (episodes.length !== 80 || scenes.size !== 16 || episodes.some(row =>
    ![row.calls, row.standalone_sensing, row.total_tokens].every(Number.isSafeInteger) ||
    row.calls < 1 || row.standalone_sensing < 0 || row.standalone_sensing > row.calls ||
    row.total_tokens !== row.input_tokens + row.output_tokens ||
    !Number.isFinite(row.estimated_usd) || row.estimated_usd < 0)) return;
  const rows = [];
  for (const [arm, label, color] of arms) {
    const runs = episodes.filter(row => row.arm === arm);
    if (runs.length !== scenes.size || new Set(runs.map(scene)).size !== scenes.size) return;
    const wins = runs.filter(row => row.outcome === "success").length;
    const sum = key => runs.reduce((total, run) => total + run[key], 0);
    rows.push({code: arm === "AP" ? "A′" : arm, label, color, wins,
      price: wins ? sum("estimated_usd") / wins : null, calls: sum("calls"),
      tokens: sum("total_tokens"), sensing: sum("standalone_sensing")});
  }
  const priceLabel = value => value == null ? "—" : "$" + value.toFixed(3);
  const countLabel = value => value.toLocaleString("ko-KR") + "회";
  const metrics = [
    {label: "성공당 비용", key: "price", step: .25, unit: "USD", format: priceLabel,
      note: "실패한 실행까지 포함한 총 환산액을 성공 횟수로 나눴다. 구독에 기록된 토큰에 당시 API 단가를 적용했다."},
    {label: "총 토큰", key: "tokens", step: 500000, unit: "토큰", format: value => value.toLocaleString("ko-KR"),
      note: "16개 장면의 모든 호출에서 입력과 출력 토큰을 합산했다. 캐시에서 읽은 입력과 실패한 실행도 포함한다."},
    {label: "모델 호출", key: "calls", step: 75, unit: "회", format: countLabel,
      note: "16개 장면에서 모델이 명령을 내린 횟수다. A′와 F가 여러 목표 자세를 한꺼번에 지정해도 한 번으로 센다."},
    {label: "별도 센서 요청", key: "sensing", step: 35, unit: "회", format: countLabel,
      note: "관측만 요청한 호출을 셌다. E와 F가 조작 명령에 붙인 센서 요청은 제외했다."},
    {label: "성공률", key: "wins", step: scenes.size, unit: "%", format: value => (value / scenes.size * 100) + "%",
      note: "각 조건에 배정한 16개 장면 중 시뮬레이터가 성공으로 판정한 비율이다."}
  ];
  function el(tag, name, text) {
    const node = document.createElement(tag);
    if (name) node.className = name;
    if (text) node.textContent = text;
    return node;
  }
  const figure = el("figure", "outcome-figure");
  const head = el("div", "outcome-head");
  const title = el("h3", "", "다섯 조건의 결과");
  const choices = el("div", "outcome-choices");
  choices.setAttribute("role", "group");
  choices.setAttribute("aria-label", "그래프에 표시할 지표");
  head.append(title, choices);
  const plot = el("div", "outcome-plot");
  const caption = el("figcaption");
  caption.setAttribute("aria-live", "polite");
  figure.append(head, plot, caption);
  const series = rows.map(row => {
    const bar = el("div", "outcome-row");
    const name = el("span", "outcome-name", row.code + " · " + row.label);
    const track = el("div", "outcome-track");
    const fill = el("i");
    fill.style.background = row.color;
    track.setAttribute("aria-hidden", "true");
    track.append(fill);
    const value = el("b");
    bar.append(name, track, value);
    plot.append(bar);
    return {fill, value};
  });
  const axis = el("div", "outcome-axis");
  axis.setAttribute("aria-hidden", "true");
  const origin = el("span", "", "0");
  const end = el("span");
  axis.append(origin, end);
  plot.append(axis);
  function show(metric) {
    plot.dataset.metric = metric.key;
    const values = rows.map(row => row[metric.key]);
    const scale = Math.max(metric.step, Math.ceil(Math.max(...values) / metric.step) * metric.step);
    series.forEach(({fill, value}, i) => {
      fill.style.transform = "scaleX(" + values[i] / scale + ")";
      value.textContent = metric.format(values[i]);
    });
    end.textContent = metric.key === "wins" ? "100%" :
      metric.key === "tokens" ? (scale / 10000) + "만" : scale + " " + metric.unit;
    caption.textContent = metric.note;
    [...choices.children].forEach((button, i) => {
      button.setAttribute("aria-pressed", String(metric === metrics[i]));
    });
  }
  for (const metric of metrics) {
    const button = el("button", "", metric.label);
    button.type = "button";
    button.addEventListener("click", () => show(metric));
    choices.append(button);
  }
  show(metrics[0]);
  host.replaceChildren(figure);

  if (!brief) return;
  const limit = Math.max(1, ...rows.map(row => row.price));
  brief.replaceChildren();
  for (const row of rows) {
    const name = el("span", "", row.code + " " + row.label);
    const bar = el("i");
    const price = el("strong", "", priceLabel(row.price));
    bar.style.setProperty("--amount", row.price / limit);
    bar.style.setProperty("--shade", row.color);
    brief.append(name, bar, price);
  }
  if (!window.IntersectionObserver) return;
  const observer = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    brief.closest(".findings-strip")?.classList.add("in-view");
    observer.disconnect();
  });
  observer.observe(brief);
})();
