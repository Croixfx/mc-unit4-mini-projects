/* Auto tour: an opt-in switch that steps a calculator page through its key states on a slow
   timer, so the page keeps moving while the presenter talks. Off by default; the choice is
   remembered per page. Touching any control on the page stops the tour, so it never fights
   the presenter. The page provides the steps; every number still comes from the server. */
(function () {
  "use strict";

  // Read ?tour=1 now: the page scripts rewrite the URL with their own state when they load.
  const TOUR_PARAM = new URLSearchParams(location.search).get("tour");

  /**
   * @param {object} o
   * @param {string} o.key         remembered on/off per page (localStorage)
   * @param {number} o.count       number of steps
   * @param {(i:number)=>Promise<string|null>} o.run  show step i, resolve to a caption (HTML)
   * @param {number} [o.intervalMs] time each step stays on screen
   */
  function tour({ key, count, run, intervalMs = 12000 }) {
    const root = document.getElementById("tour");
    if (!root || !count) return;
    const storeKey = `tour:${key}`;
    const secs = Math.round(intervalMs / 1000);
    root.innerHTML = `
      <label class="switch" for="tour-toggle">
        <input id="tour-toggle" type="checkbox">
        <span class="switch-track" aria-hidden="true"></span>
        <span>Auto tour <span class="faint" style="font-weight:500">(next step every ${secs} s)</span></span>
      </label>
      <div class="tour-status" hidden aria-live="polite">
        <div class="tour-caption"></div>
        <div class="tour-progress" aria-hidden="true"><span></span></div>
      </div>`;
    const toggle = root.querySelector("#tour-toggle");
    const status = root.querySelector(".tour-status");
    const caption = root.querySelector(".tour-caption");
    const bar = root.querySelector(".tour-progress span");
    root.style.setProperty("--tour-ms", `${intervalMs}ms`);

    let step = -1;
    let timer = null;

    function restartBar() {
      bar.classList.remove("run");
      void bar.offsetWidth; // restart the CSS animation
      bar.classList.add("run");
    }

    function schedule() {
      clearTimeout(timer);
      if (!toggle.checked || document.hidden) { bar.classList.remove("run"); return; }
      restartBar();
      timer = setTimeout(next, intervalMs);
    }

    async function next() {
      if (!toggle.checked) return;
      step = (step + 1) % count;
      let text = null;
      try { text = await run(step); } catch (e) { text = null; }
      if (!toggle.checked) return; // switched off while the step was loading
      caption.innerHTML = `<span class="tour-step">Step ${step + 1} of ${count}</span> ${text || ""}`;
      schedule();
    }

    function setOn(on, { remember = true } = {}) {
      toggle.checked = on;
      status.hidden = !on;
      if (remember) { try { localStorage.setItem(storeKey, on ? "1" : "0"); } catch (e) { /* private mode */ } }
      clearTimeout(timer);
      if (on) { step = -1; next(); } else bar.classList.remove("run");
    }

    toggle.addEventListener("change", () => setOn(toggle.checked));

    // A real click or edit anywhere in the page content (outside the switch) hands control back.
    const stopOnTouch = (e) => {
      if (!toggle.checked || !e.isTrusted || root.contains(e.target)) return;
      if (!e.target.closest("main input, main select, main button")) return;
      setOn(false);
      window.MP.toast({ kind: "ok", title: "Auto tour stopped", text: "You changed a setting, so the page is yours again. Turn the switch back on to resume.", timeout: 5000 });
    };
    document.addEventListener("input", stopOnTouch, true);
    document.addEventListener("change", stopOnTouch, true);
    document.addEventListener("click", (e) => { if (e.target.closest("main button")) stopOnTouch(e); }, true);

    // Hold the tour while the browser tab is in the background.
    document.addEventListener("visibilitychange", schedule);

    let saved = null;
    try { saved = localStorage.getItem(storeKey); } catch (e) { /* private mode */ }
    if (TOUR_PARAM === "1" || (TOUR_PARAM === null && saved === "1")) setOn(true, { remember: false });
  }

  window.MP.tour = tour;
})();
