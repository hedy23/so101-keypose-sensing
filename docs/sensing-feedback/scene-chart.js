"use strict";

(() => {
  // Both tables remain readable before JS runs. The bars use the printed
  // values and share one scale within each metric.
  function addBars(cells, valueOf) {
    const values = cells.map(cell => valueOf(cell.textContent));
    const max = Math.max(...values);
    if (!max || !values.every(Number.isFinite)) return;
    cells.forEach((cell, i) => {
      cell.classList.add("quantity-cell");
      cell.style.setProperty("--quantity", values[i] / max);
    });
  }
  const totals = document.querySelector("#condition-totals tbody");
  if (totals) addBars([...totals.rows].map(r => r.cells[2]), Number);
  addBars([...document.querySelectorAll("#task-totals tbody td")],
    text => Number(text.split("·")[1]?.trim().replace("회", "")));

  const plotHost = document.querySelector("#paired-scenes .scene-display");
  const tasks = {
    can_transfer: ["얇은 캔", "#69cbd0"],
    thermal_window: ["시험지", "#ffae76"],
    warm_transfer: ["따뜻한 통", "#abb4fc"],
    dropper: ["스포이드", "#e39ac6"]
  };
  const arms = ["A", "C", "E", "AP", "F"];
  const names = ["전체 센서", "별도 요청", "동작 직후", "연속·전체", "연속·선택"];
  const labelOf = arm => arm === "AP" ? "A′" : arm;
  const outcomeOf = row => row.outcome === "success" ? "성공" : "실패";

  function svg(tag, attributes = {}, value = "") {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, v] of Object.entries(attributes)) node.setAttribute(key, v);
    node.textContent = value;
    return node;
  }

  function chart(scenes, field, heading, tick) {
    const panel = document.createElement("div");
    const title = document.createElement("h4");
    title.textContent = heading;
    const root = svg("svg", {viewBox:"0 0 340 197", role:"img",
      "aria-label":heading + " · 동일한 16개 장면에서 A, C, E, A′, F 비교"});
    const x = arms.map((_, i) => 55 + 63 * i);
    const top = Math.ceil(Math.max(...scenes.flatMap(rows => rows.map(r => r[field]))) / tick) * tick;
    const y = n => 151 - n / top * 130;
    for (let n = 0; n <= top; n += tick) {
      root.append(svg("line", {x1:43, x2:318, y1:y(n), y2:y(n), class:"scene-gridline"}),
        svg("text", {x:36, y:y(n) + 4, "text-anchor":"end"}, field === "calls" ? n : n.toFixed(2)));
    }
    // Two fixed rows keep all five condition names legible in the narrow layout.
    arms.forEach((arm, i) => {
      const axis = svg("text", {x:x[i], y:171, "text-anchor":"middle"});
      axis.append(svg("tspan", {"font-weight":"700"}, labelOf(arm)),
        svg("tspan", {x:x[i], y:187}, names[i]));
      root.append(axis);
    });
    scenes.forEach((rows, index) => {
      const group = svg("g", {"data-seed":rows[0].seed, stroke:tasks[rows[0].task][1], class:"scene-series"});
      // A small fixed horizontal offset separates coincident scores without changing the y values.
      const dx = (index - (scenes.length - 1) / 2) * .65;
      const points = rows.map((r, i) => [x[i] + dx, y(r[field])]);
      group.append(svg("polyline", {pathLength:1, points:points.map(p => p.join(",")).join(" "), fill:"none"}));
      points.forEach(([px, py], i) => {
        const row = rows[i];
        const marker = row.outcome === "success"
          ? svg("circle", {cx:px, cy:py, r:2.7, fill:tasks[row.task][1]})
          : svg("path", {d:`M${px-3} ${py-3}l6 6m-6 0l6 -6`, "stroke-width":2.1});
        const value = field === "calls" ? row.calls + "회" : "$" + row.estimated_usd.toFixed(3);
        marker.append(svg("title", {}, [tasks[row.task][0], row.seed, labelOf(row.arm), outcomeOf(row), value].join(" · ")));
        group.append(marker);
      });
      root.append(group);
    });
    panel.append(title, root);
    return panel;
  }

  function load(cases) {
    // Fall back to the published figure on missing, duplicate or mismatched records.
    if (!plotHost || !Array.isArray(cases) || cases.length !== 16 * arms.length) return;
    const grouped = new Map();
    for (const row of cases) {
      if (!tasks[row.task] || !arms.includes(row.arm) || !Number.isSafeInteger(row.seed) ||
          !Number.isInteger(row.calls) || row.calls < 1 || !Number.isFinite(row.estimated_usd) ||
          row.estimated_usd < 0 || !["success", "failed", "timeout"].includes(row.outcome)) return;
      if (!grouped.has(row.seed)) grouped.set(row.seed, new Map());
      if (grouped.get(row.seed).has(row.arm)) return;
      grouped.get(row.seed).set(row.arm, row);
    }
    const scenes = [...grouped.values()].map(byArm => arms.map(arm => byArm.get(arm)));
    if (scenes.length !== 16 || scenes.some(rows => rows.some(r => !r || r.task !== rows[0].task))) return;
    scenes.sort((a, b) => a[0].seed - b[0].seed);

    const label = document.createElement("label");
    label.className = "scene-picker";
    label.textContent = "비교할 장면 ";
    const picker = document.createElement("select");
    picker.add(new Option("전체 " + scenes.length + "개 장면", ""));
    const legend = document.createElement("div");
    legend.className = "scene-legend";
    for (const [task, [name, color]] of Object.entries(tasks)) {
      const item = document.createElement("span");
      item.style.setProperty("--scene-color", color);
      item.textContent = name;
      legend.append(item);
      const group = document.createElement("optgroup");
      group.label = name;
      for (const [row] of scenes.filter(rows => rows[0].task === task)) {
        group.append(new Option(name + " · 시드 " + row.seed, String(row.seed)));
      }
      picker.append(group);
    }
    label.append(picker);
    const plots = document.createElement("div");
    plots.className = "scene-plots";
    plots.append(chart(scenes, "calls", "실행당 모델 호출 수 (회)", 5),
      chart(scenes, "estimated_usd", "실행당 API 단가 환산액 (USD)", .5));
    const reading = document.createElement("div");
    reading.className = "scene-reading";
    reading.setAttribute("aria-live", "polite");
    picker.addEventListener("change", () => {
      reading.replaceChildren();
      plots.classList.toggle("has-selection", Boolean(picker.value));
      for (const series of plots.querySelectorAll(".scene-series")) {
        const selected = series.dataset.seed === picker.value;
        series.classList.toggle("selected", selected);
        if (selected) series.parentNode.append(series);
      }
      const rows = scenes.find(rows => String(rows[0].seed) === picker.value);
      if (!rows) return;
      for (const row of rows) {
        const link = document.createElement("a");
        link.href = "?case=" + row.seed + "-" + row.arm + "#astra-runs";
        link.textContent = labelOf(row.arm) + " · " + outcomeOf(row) +
          " · " + row.calls + "회 · $" + row.estimated_usd.toFixed(3) + " ↗";
        reading.append(link);
      }
    });
    plotHost.replaceChildren(label, legend, plots, reading);
  }
  load(window.keyposeEpisodes);
})();
