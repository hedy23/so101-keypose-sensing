"use strict";

(() => {
  const gallery = document.querySelector(".task-gallery");
  const clips = [...gallery.querySelectorAll("video")];
  const toggle = document.getElementById("preview-motion");
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  let enabled = !reducedMotion.matches;
  let visible = false;

  function update() {
    const play = enabled && visible && !document.hidden;
    for (const clip of clips) {
      if (!play) {
        clip.pause();
        continue;
      }
      if (!clip.hasAttribute("src")) clip.src = clip.dataset.src;
      clip.play().catch(() => {});
    }
    toggle.textContent = enabled ? "미리보기 정지" : "미리보기 재생";
  }

  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    update();
  }, {threshold: 0.15}).observe(gallery.querySelector("nav"));
  toggle.hidden = false;
  toggle.addEventListener("click", () => {
    enabled = !enabled;
    update();
  });
  document.addEventListener("visibilitychange", update);
  reducedMotion.addEventListener("change", () => {
    enabled = !reducedMotion.matches;
    update();
  });

  // F is the longest recording. Its media clock drives all five clips.
  const film = document.getElementById("timing-film");
  if (!film?.classList.contains("thermal-sync")) return;
  const slider = film.querySelector("input[type=range]");
  const clock = film.querySelector("output");
  const play = film.querySelector(".thermal-play");
  const status = film.querySelector(".thermal-status");
  const cues = [...film.querySelectorAll("[data-sim-time]")];
  const start = Number(slider.min);
  const tracks = [...film.querySelectorAll("video")].map(video => ({
    video, seconds:Number(video.dataset.seconds), fps:Number(video.dataset.fps),
    last:Number(video.dataset.frames)-1
  }));
  const master = tracks.reduce((a,b) => a.seconds > b.seconds ? a : b);
  let position = 0, playing = false, frame = 0, generation = 0;
  function display(offset) {
    position = Math.min(offset, master.seconds);
    const seconds = (position + start).toFixed(3);
    slider.value = seconds;
    clock.textContent = seconds + "초";
    slider.setAttribute("aria-valuetext", clock.textContent);
    for (const cue of cues) {
      cue.setAttribute("aria-pressed", String(!playing && Number(cue.dataset.simTime) === Number(seconds)));
    }
  }
  function seek(track) {
    if (!track.video.readyState) return;
    // First recorded sample at or after the event, never the blank tail of the MP4.
    const index = Math.min(track.last, Math.ceil(position * track.fps - 1e-7));
    track.video.currentTime = (index + .01) / track.fps;
  }
  function stopAt(offset) {
    playing = false;
    generation++;
    cancelAnimationFrame(frame);
    play.textContent = offset >= master.seconds ? "다시 재생" : "함께 재생";
    display(offset);
    for (const track of tracks) {
      track.video.pause();
      seek(track);
    }
  }
  function tick() {
    if (!playing) return;
    const now = master.video.currentTime;
    if (now >= master.seconds || master.video.ended) return stopAt(master.seconds);
    display(now);
    for (const t of tracks) {
      if (t === master || t.video.seeking) continue;
      if (position >= t.seconds) {
        if (!t.video.paused) {
          t.video.pause();
          seek(t);
        }
      } else if (Math.abs(t.video.currentTime - position) > Math.max(.12, .06 * master.video.playbackRate)) {
        t.video.currentTime = position;
      }
    }
    frame = requestAnimationFrame(tick);
  }
  function fail() {
    if (playing) stopAt(position);
    status.textContent = "일부 영상을 불러오지 못했다. 조건 이름을 눌러 개별 실행 기록을 확인할 수 있다.";
  }
  for (const track of tracks) {
    track.video.addEventListener("loadedmetadata", () => { if (position) seek(track); });
    track.video.addEventListener("error", fail);
  }
  play.addEventListener("click", () => {
    if (playing) return stopAt(master.video.currentTime);
    if (position >= master.seconds) stopAt(0);
    status.textContent = "";
    playing = true;
    const id = ++generation;
    play.textContent = "일시 정지";
    for (const cue of cues) cue.setAttribute("aria-pressed", "false");
    for (const track of tracks) {
      if (position >= track.seconds) continue;
      if (track.video.readyState) track.video.currentTime = position;
      track.video.play().catch(() => { if (id === generation) fail(); });
    }
    frame = requestAnimationFrame(tick);
  });
  slider.addEventListener("input", () => stopAt(Number(slider.value) - start));
  for (const cue of cues) cue.addEventListener("click", () => stopAt(Number(cue.dataset.simTime) - start));
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && playing) stopAt(master.video.currentTime);
  });
  film.addEventListener("click", event => {
    if (playing && event.target.closest("a")) stopAt(master.video.currentTime);
  });
  film.querySelector(".thermal-controls").hidden = film.querySelector(".thermal-cues").hidden = false;
  display(0);
})();
