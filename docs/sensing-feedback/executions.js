async function showAstraExecutions() {
  const progress = document.getElementById("cohort-progress");
  const originalDir = "sensing-feedback/executions/", extensionDir = "keypose-study/executions/";
  async function index(dir) {
    const response = await fetch(dir + "index.json");
    if (!response.ok) throw new Error("Missing experiment snapshot");
    return (await response.json()).cases.filter(row => row.path).map(r => ({...r, seed:Number(r.seed)}));
  }
  // Keep the original player available if the separately published extension is offline.
  const [original, extension] = await Promise.all([index(originalDir), index(extensionDir).catch(() => [])]);
  const finished = original.concat(extension);
  progress.textContent = "기존 A·C·E " + original.length + "회 (R4) · " +
    (extension.length ? "후속 A′·F " + extension.length + "회 (공개 근사 그리퍼)" : "후속 실행 기록을 불러오지 못했다.");
  if (!finished.length) return;
  const tasks = {can_transfer:"얇은 캔", warm_transfer:"따뜻한 통", thermal_window:"시험지", dropper:"스포이드"};
  const arms = {A:"전체 센서", C:"별도 요청", E:"동작 직후", AP:"연속 · 전체", F:"연속 · 선택"};
  const armName = arm => arm === "AP" ? "A′" : arm;
  const methods = {
    A:"시작할 때와 동작이 끝날 때 모든 센서 데이터를 자동으로 받는다.",
    C:"센서가 필요할 때 별도 호출로 요청한다.",
    E:"별도 요청도 가능하고, 동작에 요청을 붙여 끝나는 순간의 데이터를 받을 수 있다.",
    AP:"목표 자세를 최대 세 개까지 한 번에 지시할 수 있다. 시작할 때와 동작 묶음이 끝날 때 전체 센서를 받는다.",
    F:"목표 자세를 최대 세 개까지 한 번에 지시할 수 있다. 동작 묶음의 끝에 받을 센서를 고르거나 따로 요청한다."
  };
  const skills = {look_left:"왼쪽 RGB", look_right:"오른쪽 RGB", look_wrist:"손목 RGB", measure_depth:"깊이",
    listen:"소리", sense_heat:"열화상", feel_contact:"양손 촉각", move:"이동", set_grip:"그립 조절",
    execute_sequence:"연속 동작", finish:"완료 선언", give_up:"작업 포기"};
  const outcomes = {success:"성공", failed:"실패", timeout:"상한 종료", infrastructure_error:"실행 오류"};
  const el = id => document.getElementById(id);
  const video = el("cohort-film"), scenes = el("run-scene"), strip = el("turn-strip");
  const prev = el("turn-prev"), next = el("turn-next");
  let current, heldTime = null;
  const preferred = {};
  for (const link of document.querySelectorAll(".task-previews a")) {
    const row = findCase(new URL(link.href));
    if (row) preferred[row.task] = row.seed;
  }
  function findCase(url) {
    return finished.find(row => row.seed + "-" + row.arm === url.searchParams.get("case"));
  }
  function controls(id, labels, onPick) {
    return Object.entries(labels).map(([key,label]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.value = key;
      button.textContent = label;
      button.onclick = () => onPick(key);
      el(id).append(button);
      return button;
    });
  }
  const taskButtons = controls("run-tasks", tasks, task => changeScene(preferred[task],current.arm));
  const armButtons = controls("run-arms", arms, arm => changeScene(current.seed,arm));
  scenes.onchange = () => changeScene(Number(scenes.value), current.arm);
  function changeScene(seed, arm) {
    const row = finished.find(item => item.seed === seed && item.arm === arm) ||
      finished.find(item => item.seed === seed);
    if (!row) return;
    arm = row.arm;
    const sync = seed === current.seed && arm !== current.arm && el("run-sync").checked;
    const url = new URL(location.href);
    url.search = "?case=" + seed + "-" + arm;
    url.hash = "astra-runs";
    history.replaceState(null, "", url);
    // Switching to a shorter run and back should preserve the reference time.
    heldTime = sync ? heldTime ?? video.currentTime : null;
    select(row, !sync || !video.paused, null, heldTime ?? 0);
  }
  function updatePicker(row) {
    current = row;
    const guide = el("warm-guide");
    if (guide) guide.hidden = row.task !== "warm_transfer";
    preferred[row.task] = row.seed;
    taskButtons.forEach(button => button.setAttribute("aria-pressed", button.value === row.task));
    const seeds = [...new Set(finished.filter(r => r.task === row.task).map(r => r.seed))].sort();
    scenes.replaceChildren(...seeds.map((seed,i) => new Option((i+1) + "/" + seeds.length + " · " + seed,seed)));
    scenes.value = row.seed;
    for (const button of armButtons) {
      const r = finished.find(item => item.seed === row.seed && item.arm === button.value);
      button.setAttribute("aria-pressed", r === row);
      button.disabled = !r;
      const title = document.createElement("b"), detail = document.createElement("span");
      const method = document.createElement("span");
      method.className = "arm-method";
      method.textContent = arms[button.value];
      title.append(armName(button.value), method);
      const fullName = armName(button.value) + " · " + arms[button.value];
      if (!r) {
        detail.textContent = "기록 없음";
        button.setAttribute("aria-label", fullName + " 기록 없음");
        button.replaceChildren(title, detail);
        continue;
      }
      const cost = document.createElement("small");
      cost.textContent = r.estimated_usd == null ? "미확인" : "$" + Number(r.estimated_usd).toFixed(3);
      detail.append(outcomes[r.status] + " · " + r.calls + "회", cost);
      button.setAttribute("aria-label", [fullName, outcomes[r.status], "호출 " + r.calls + "회", "환산액 " + cost.textContent].join(" "));
      button.replaceChildren(title,detail);
    }
    el("run-method").textContent = methods[row.arm];
    if (heldTime > row.simulation_s) el("run-method").append(" 이 실행은 먼저 끝나 마지막 화면을 표시한다.");
  }
  const channelNames = {rgb_left:"왼쪽 RGB", rgb_right:"오른쪽 RGB", wrist_rgb:"손목 RGB", depth:"깊이",
    thermal:"열화상", "thermal-crop":"열화상 ROI", audio:"소리", touch_left:"왼손 촉각", touch_right:"오른손 촉각"};
  const board = createSensorBoard(document.getElementById("cohort-board"), document.getElementById("cohort-detail"),
    channelNames, () => video.pause());
  const turnSelect = document.getElementById("cohort-turn");
  const command = document.getElementById("cohort-command");
  const feedback = document.getElementById("cohort-feedback");
  const ledger = document.getElementById("cohort-ledger");
  let trace, packets, request = 0, shown = -1, manual = null;

  function describePose(pose, i) {
    const parts = [];
    if (pose.xyz_m) {
      parts.push("XYZ " + pose.xyz_m.map(v => Math.round(v * 10000) / 10).join("/") + " mm");
      if (pose.tilt_deg != null) parts.push("기울기 " + pose.tilt_deg + "°");
      if (pose.roll_deg != null) parts.push("롤 " + pose.roll_deg + "°");
    }
    if (pose.gap_mm != null) parts.push("간격 " + pose.gap_mm + " mm");
    return (i + 1) + ". " + parts.join(" · ");
  }

  function describe(event, packet, samples) {
    const a = event.action;
    const heat = packet.latest_observation.sensors?.thermal?.cup_surface_roi_median_C;
    const counts = {latest:[],history:[],repeated:[]};
    const loads = [];
    for (const sample of samples.values()) {
      counts[sample.origin].push(channelNames[sample.channel]);
      if (sample.points) {
        const force = sample.points.reduce((sum,p) => sum + p[3],0);
        loads.push((sample.channel === "touch_left" ? "좌 " : "우 ") + force.toFixed(2) + " N");
      }
    }
    const newest = counts.latest;
    const old = counts.history.length + counts.repeated.length;
    const brief = newest.length > 2 ? "새 입력 " + newest.length + "칸" : newest.join(" · ") || "새 센서 입력 없음";
    const reading = Number.isFinite(heat) ? "컵 표면 " + heat.toFixed(2) + " °C" : loads.join("  ");
    el("run-evidence").textContent = [event.at_s.toFixed(2) + "초", brief, old && "이전 표본 " + old + "칸", reading].filter(Boolean).join(" · ");
    let action = skills[event.skill] || event.skill, detail = "";
    if (event.skill === "execute_sequence") {
      const poses = a.keyposes;
      action = "연속 동작 · 목표 자세 " + event.keyposes_completed + "/" + poses.length + "개 완료";
      detail = poses.map(describePose).join(" → ");
    } else if (event.skill === "move") {
      const dz = Math.round((a.xyz_m[2] - packet.state.ee_m[2])*1000);
      action = Math.abs(dz) < 1 ? "목표점으로 이동" :
        Math.abs(dz) + " mm " + (dz > 0 ? "높은" : "낮은") + " 목표점으로 이동";
      detail = "목표 XYZ " + a.xyz_m.map(v=>Math.round(v*1000)).join(" / ") + " mm";
    } else if (event.skill === "set_grip") {
      action = "그리퍼 간격을 " + a.gap_mm + " mm로 설정";
      detail = "명령 전 " + packet.state.gripper_gap_mm + " mm";
    } else if (event.skill === "finish" || event.skill === "give_up") {
      detail = "과제 판정 · " + outcomes[current.status];
    } else {
      action += " 요청";
      if (a.at_s != null) detail = a.at_s + "초에 관측";
      if (a.roi_at_least_C != null) detail = "컵 표면 " + a.roi_at_least_C + " °C 도달 또는 " + a.at_s + "초까지 관측";
    }
    if (event.error) {
      if (event.skill === "execute_sequence") {
        action += " · " + (event.keyposes_completed + 1) + "번째 목표에서 중단";
      } else {
        action += " · 거부";
        detail = event.skill === "move" ? "요청한 위치로 이동하지 않았다." : "요청이 거부됐다.";
      }
    } else if (a.observe_after?.length) {
      detail += " · 직후 요청 " + a.observe_after.map(k=>skills[k] || k).join(", ");
    }
    el("run-action").textContent = "→ " + action;
    command.textContent = detail || event.skill;
    feedback.textContent = "표본 " + samples.size + "/8칸 · 응답 대기 " + event.wall_s.toFixed(1) + "초";
  }

  function alignSteps() {
    if (shown < 0) return;
    const visible = Math.min(7, Math.max(3, Math.floor(strip.clientWidth / 76)));
    strip.style.setProperty("--steps", visible);
    const start = Math.max(0, shown - Math.floor(visible / 2));
    strip.scrollLeft = strip.children[start].offsetLeft;
  }
  new ResizeObserver(alignSteps).observe(strip);

  function addCues() {
    const cues = new Map();
    const heat = packets.calls.findIndex(c => Number.isFinite(c.latest_observation.sensors?.thermal?.cup_surface_roi_median_C));
    if (heat >= 0) cues.set(heat, "첫 컵 온도");
    const sequence = trace.events.findIndex(e => e.skill === "execute_sequence");
    if (sequence >= 0) cues.set(sequence, "첫 연속 동작");
    const rejected = trace.events.findIndex(e => e.error);
    if (rejected >= 0) cues.set(rejected, rejected === sequence ? "첫 연속 동작 중단" : "첫 명령 거부");
    const grip = trace.events.findIndex(e => e.skill === "set_grip" ||
      e.action.keyposes?.some((p, i) => p.gap_mm != null && i < e.keyposes_completed));
    if (grip >= 0 && !cues.has(grip)) cues.set(grip, "첫 그립 조절");
    const contact = packets.calls.findIndex(c => ["touch_left","touch_right"].every(k =>
      c.latest_observation.sensors?.[k]?.nonzero_index_Fx_Fy_Fz_N?.length));
    if (contact >= 0 && !cues.has(contact)) cues.set(contact, "양손 접촉 입력");
    cues.set(trace.events.length - 1, "최종 판정");
    for (const [index,label] of [...cues].sort(([a],[b]) => a-b)) {
      const button = document.createElement("button");
      const number = document.createElement("span");
      number.textContent = "#" + trace.events[index].call;
      button.type = "button";
      button.append(number, label);
      button.onclick = () => {
        inspect(index);
        video.scrollIntoView({block:"start"});
      };
      el("run-cues").append(button);
    }
  }
  function markStep(index) {
    const button = strip.children[index];
    button.setAttribute("aria-current","step");
    alignSteps();
    prev.disabled = index === 0;
    next.disabled = index === strip.children.length-1;
    const tr = ledger.rows[index], viewport = ledger.closest(".table-viewport");
    const top = tr.getBoundingClientRect().top - viewport.getBoundingClientRect().top;
    if (top < tr.offsetHeight || top + tr.offsetHeight > viewport.clientHeight) {
      viewport.scrollTop += top - viewport.clientHeight/2;
    }
  }
  function renderTurn(mediaTime) {
    if (!trace || !packets) return;
    const sim = trace.start_sim_s + mediaTime;
    // On the same physics frame, a manual choice can inspect even rejected commands.
    const index = manual ?? (video.ended ? trace.events.length-1 :
      Math.max(0,trace.events.findLastIndex(event => event.at_s <= sim + .00001)));
    if (index === shown) return;
    if (shown >= 0) {
      ledger.rows[shown]?.removeAttribute("aria-current");
      strip.children[shown]?.removeAttribute("aria-current");
    }
    shown = index;
    ledger.rows[index].setAttribute("aria-current", "step");
    turnSelect.value = String(index);
    const event = trace.events[index], packet = packets.calls[index];
    const samples = samplesFromPacket(packet, event, packets.images);
    board.setSamples(samples);
    describe(event, packet, samples);
    markStep(index);
  }
  function inspect(index) {
    if (!trace?.events[index]) return;
    video.pause();
    heldTime = null;
    el("run-method").textContent = methods[current.arm];
    manual = index;
    const mediaTime = trace.events[index].at_s - trace.start_sim_s;
    const frame = Math.min(trace.frames - 1, Math.ceil(mediaTime * trace.fps - 1e-7));
    video.currentTime = (frame + .01) / trace.fps;
    renderTurn(mediaTime);
    const url = new URL(location.href);
    url.search = "?case=" + current.seed + "-" + current.arm + "&call=" + trace.events[index].call;
    url.hash = "astra-runs";
    history.replaceState(null, "", url);
  }
  prev.onclick = () => inspect(shown-1);
  next.onclick = () => inspect(shown+1);
  turnSelect.onchange = () => inspect(Number(turnSelect.value));
  video.addEventListener("seeking", () => {
    if (heldTime != null && Math.abs(video.currentTime - Math.min(current.simulation_s, heldTime)) > .025) heldTime = null;
    if (manual != null && trace &&
        Math.abs(video.currentTime + trace.start_sim_s - trace.events[manual].at_s) > 1.05 / trace.fps) manual = null;
  });
  video.addEventListener("play", () => {
    heldTime = null;
    manual = null;
    el("run-method").textContent = methods[current.arm];
  });
  for (const name of ["timeupdate","seeked","loadedmetadata","ended"]) {
    video.addEventListener(name, () => renderTurn(video.currentTime));
  }
  if (video.requestVideoFrameCallback) {
    const onFrame = (_, frame) => {
      if (!video.paused && !video.seeking) renderTurn(frame.mediaTime);
      video.requestVideoFrameCallback(onFrame);
    };
    video.requestVideoFrameCallback(onFrame);
  }

  // Keep only one decompressed group. A neighbouring condition often uses the same file.
  let cachedGroup, downloads = [];
  async function loadGroup(name) {
    const response = await fetch(extensionDir + name);
    if (!response.ok) throw new Error("Missing extension bundle");
    const blob = await response.blob();
    const signature = new Uint8Array(await blob.slice(0, 2).arrayBuffer());
    // Static hosts may already have decoded the transport's Content-Encoding.
    if (signature[0] === 31 && signature[1] === 139) {
      return new Response(blob.stream().pipeThrough(new DecompressionStream("gzip"))).json();
    }
    return JSON.parse(await blob.text());
  }
  async function loadFiles(row, dir) {
    if (row.bundle) {
      if (cachedGroup?.name !== row.bundle) {
        cachedGroup = {name:row.bundle, data:loadGroup(row.bundle)};
      }
      const group = cachedGroup;
      try {
        const item = (await group.data)[row.seed + "-" + row.arm];
        return [item.record, item.inputs, item.csv];
      } catch (error) {
        if (cachedGroup === group) cachedGroup = null;
        throw error;
      }
    }
    return Promise.all(["record.json","inputs.json"].map(async name => {
      const response = await fetch(dir + name);
      if (!response.ok) throw new Error("Missing model input file");
      return response.json();
    }));
  }
  function download(id, name, content, type) {
    const link = el(id);
    link.href = URL.createObjectURL(new Blob([content], {type}));
    link.download = name;
    downloads.push(link.href);
  }

  async function select(row, autoplay, initialCall = null, offset = 0) {
    updatePicker(row);
    const dir = originalDir + row.path + "/";
    for (const preview of document.querySelectorAll(".task-previews a")) {
      const same = new URL(preview.href).searchParams.get("case") === row.seed + "-" + row.arm;
      if (same) preview.setAttribute("aria-current", "true");
      else preview.removeAttribute("aria-current");
    }
    const speed = video.playbackRate;
    video.pause();
    video.src = row.bundle ? extensionDir + row.path + ".mp4" : dir + "episode.mp4";
    // Use the first real frame rather than the mid-grasp gallery poster.
    if (offset) video.currentTime = Math.min(offset, row.simulation_s);
    video.defaultPlaybackRate = speed;
    video.playbackRate = speed;
    document.getElementById("cohort-goal").textContent = "모델이 받은 지시　“" + row.goal + "”";
    document.getElementById("cohort-clock").textContent = "MuJoCo " + row.simulation_s.toFixed(2) +
      "초 · 응답 대기 포함 " + Math.floor(row.elapsed_s / 60) + "분 " + (row.elapsed_s % 60).toFixed(1) + "초";
    const tokens = n => n == null ? "미확인" : n.toLocaleString("ko-KR");
    const cost = row.estimated_usd == null ? "미확인" : "$" + Number(row.estimated_usd).toFixed(4);
    document.getElementById("cohort-usage").textContent = "모델 호출 " + row.calls + "회 · 사용 기록 " +
      row.receipts + "건 · 입력 " + tokens(row.input_tokens) + "토큰 · 출력 " + tokens(row.output_tokens) +
      "토큰 · 합계 " + tokens(row.input_tokens == null || row.output_tokens == null ? null :
        Number(row.input_tokens) + Number(row.output_tokens)) + "토큰 · API 단가 환산 " + cost;
    const outages = row.routing_outages || row.pre_action_outages || [];
    if (outages.length) {
      const seconds = outages.reduce((total,r) => total+r.wall_s,0);
      document.getElementById("cohort-usage").append(" · 연결 실패 " + outages.length +
        "회 (" + seconds.toFixed(1) + "초, 사용량 미확인). 총 경과는 첫 유효 요청부터 마지막 응답까지다.");
    }
    for (const url of downloads) URL.revokeObjectURL(url);
    downloads = [];
    for (const link of [el("cohort-csv"), el("cohort-trace")]) link.removeAttribute("href");
    if (!row.bundle) {
      el("cohort-csv").download = "";
      el("cohort-csv").href = dir + "calls.csv";
      el("cohort-trace").removeAttribute("download");
      el("cohort-trace").href = dir + "record.json";
    }
    const id = ++request;
    shown = -1;
    manual = null;
    trace = packets = null;
    board.setSamples(new Map());
    strip.replaceChildren();
    el("run-cues").replaceChildren();
    prev.disabled = next.disabled = true;
    el("run-evidence").textContent = el("run-action").textContent = "";
    ledger.replaceChildren();
    turnSelect.replaceChildren();
    turnSelect.disabled = true;
    command.textContent = "호출 기록을 불러오는 중";
    feedback.textContent = "";
    try {
      const files = await loadFiles(row, dir);
      if (id !== request) return;
      [trace, packets] = files;
      if (trace.events.length !== packets.calls.length || trace.source_sha256["turns.jsonl"] !== packets.source_turns_sha256) {
        throw new Error("Mismatched episode records");
      }
      if (row.bundle) {
        download("cohort-csv", row.path + "-calls.csv", files[2], "text/csv;charset=utf-8");
        download("cohort-trace", row.path + "-record.json", JSON.stringify(trace), "application/json");
      }
      board.setGeometry(packets.positions_mm);
      trace.events.forEach((event, i) => turnSelect.add(new Option("#" + event.call + " · " + event.skill, i)));
      for (const [i,event] of trace.events.entries()) {
        const step = document.createElement("button");
        step.type = "button";
        const number = document.createElement("span");
        number.textContent = "#" + event.call + (event.error ? (event.skill === "execute_sequence" ? " 중단" : " 거부") : "");
        step.append(number, skills[event.skill]);
        step.title = event.at_s.toFixed(2) + "초 · " + event.skill;
        step.onclick = () => inspect(i);
        strip.append(step);
        const tr = ledger.insertRow(), link = document.createElement("button");
        link.type = "button";
        link.textContent = "#" + event.call;
        link.addEventListener("click", () => {
          inspect(i);
          el("cohort-film").scrollIntoView({block:"start"});
        });
        tr.insertCell().append(link);
        for (const value of [event.skill, event.wall_s.toFixed(2) + "초", tokens(event.usage?.input_tokens),
            tokens(event.usage?.output_tokens), event.until_s.toFixed(2) + " s"]) tr.insertCell().textContent = value;
      }
      addCues();
      turnSelect.disabled = false;
      const initialIndex = trace.events.findIndex(event => event.call === initialCall);
      if (initialIndex >= 0) {
        turnSelect.value = String(initialIndex);
        turnSelect.dispatchEvent(new Event("change"));
      } else {
        renderTurn(video.currentTime);
        if (autoplay && offset < row.simulation_s) video.play().catch(() => {});
      }
    } catch (error) {
      if (id !== request) return;
      trace = packets = null;
      command.textContent = "이 실행의 센서 입력 기록을 불러오지 못했다.";
    }
  }
  function selectFromUrl(url, play = false) {
    heldTime = null;
    const selected = findCase(url);
    select(selected || finished[0], play, selected ? Number(url.searchParams.get("call")) : null);
  }
  const address = new URL(location.href);
  selectFromUrl(address, address.searchParams.get("play") === "1" && address.searchParams.has("case"));
  document.addEventListener("click", event => {
    const link = event.target.closest('.study a[href^="?case="]');
    if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const url = new URL(link.href);
    if (!findCase(url)) return;
    event.preventDefault();
    history.pushState(null, "", url);
    selectFromUrl(url, url.searchParams.get("play") === "1");
    const focusFilm = matchMedia("(max-width:780px)").matches;
    el(focusFilm ? "cohort-film" : "cohort-player").scrollIntoView({block:"start"});
  });
  window.addEventListener("popstate", () => {
    const url = new URL(location.href);
    if (url.hash === "#astra-runs") selectFromUrl(url);
  });
  document.getElementById("cohort-player").hidden = false;
}
showAstraExecutions().catch(() => {
  document.getElementById("cohort-progress").textContent = "실행 기록을 불러오지 못했다.";
});
