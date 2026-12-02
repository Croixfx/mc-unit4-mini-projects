/* Demo controls: start, cleanly stop or hard-kill the project's sensor scripts from the page.
   The server runs only its fixed list of scripts (demo_control.py) and only for requests
   from this computer. The live cards elsewhere on the page show what the broker delivers. */
(function () {
  "use strict";
  const { escapeHtml, toast } = window.MP;
  const box = document.getElementById("demo-controls");
  if (!box) return;
  const project = box.dataset.project;
  const rowsEl = box.querySelector(".demo-rows");
  const rows = new Map();   // id -> { el, data }
  let enabled = true;

  function fmtUptime(s) {
    if (s == null) return "";
    const m = Math.floor(s / 60), r = s % 60;
    return m ? `${m}m ${String(r).padStart(2, "0")}s` : `${r}s`;
  }

  function intervalInput(o) {
    return `<label class="demo-opt" title="Seconds between readings">Every
      <select data-opt="interval">${[5, 10, 15, 30].map((v) => `<option value="${v}"${Number(o.interval) === v ? " selected" : ""}>${v} s</option>`).join("")}</select></label>`;
  }

  function optionInputs(s) {
    const o = s.options;
    if ("qos" in s.defaults) {
      return intervalInput(o) + `
        <label class="demo-opt">QoS
          <select data-opt="qos">${[0, 1, 2].map((q) => `<option value="${q}"${o.qos === q ? " selected" : ""}>${q}</option>`).join("")}</select>
        </label>
        <label class="switch demo-opt" title="Off: every reading is retained (late subscribers get the latest). On: only reading #1 is retained (literal step 5).">
          <input type="checkbox" data-opt="retain_first_only"${o.retain_first_only ? " checked" : ""}>
          <span class="switch-track" aria-hidden="true"></span><span>Retain first only</span>
        </label>
        <span class="faint demo-opt">LWT always on</span>`;
    }
    return intervalInput(o) + ["lwt", "retain"].map((name) => `
      <label class="switch demo-opt" title="${name === "lwt"
        ? "Register a Last Will: the broker publishes 'offline' to <topic>/status if this sensor vanishes"
        : "Publish readings with retain: the broker keeps the latest one for late subscribers"}">
        <input type="checkbox" data-opt="${name}"${o[name] ? " checked" : ""}>
        <span class="switch-track" aria-hidden="true"></span><span>${name === "lwt" ? "LWT" : "Retain"}</span>
      </label>`).join("");
  }

  function createRow(s) {
    const el = document.createElement("div");
    el.className = "demo-row";
    el.innerHTML = `
      <div class="demo-name">
        <span class="demo-dot" aria-hidden="true"></span>
        <div><strong>${escapeHtml(s.label)}</strong>
          <div class="faint"><code>${escapeHtml(s.topic)}</code>${s.note ? ` &middot; ${escapeHtml(s.note)}` : ""}</div></div>
      </div>
      <div class="demo-opts">${optionInputs(s)}</div>
      <div class="demo-state"></div>
      <div class="demo-actions">
        <button class="btn btn-sm" data-act="start" type="button">Start</button>
        <button class="btn btn-sm" data-act="stop" type="button" title="Like Ctrl+C: the sensor sends DISCONNECT, so the broker discards its Last Will">Stop</button>
        <button class="btn btn-sm btn-danger" data-act="kill" type="button">Kill</button>
      </div>`;
    el.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", () => act(s.id, b.dataset.act)));
    rowsEl.appendChild(el);
    return el;
  }

  function readOptions(el) {
    const o = {};
    el.querySelectorAll("[data-opt]").forEach((i) => { o[i.dataset.opt] = i.type === "checkbox" ? i.checked : i.value; });
    return o;
  }

  function updateRow(s) {
    let row = rows.get(s.id);
    if (!row) { row = { el: createRow(s) }; rows.set(s.id, row); }
    row.data = s;
    const el = row.el, running = s.state !== "stopped";
    el.dataset.state = s.state;
    el.querySelectorAll("[data-opt]").forEach((i) => {
      i.disabled = running || !enabled;
      if (running) { // show the options it is actually running with
        const v = s.options[i.dataset.opt];
        if (i.type === "checkbox") i.checked = !!v; else i.value = String(v);
      }
    });
    const st = el.querySelector(".demo-state");
    if (s.state === "running") st.innerHTML = `<span class="badge ok">RUNNING</span> <span class="faint">${fmtUptime(s.uptime_s)}</span>`;
    else if (s.state === "stopping") st.innerHTML = `<span class="badge warn">STOPPING</span>`;
    else st.innerHTML = `<span class="badge neutral">STOPPED</span>${s.last_exit ? ` <span class="faint">${escapeHtml(s.last_exit.how)}</span>` : ""}`;
    el.querySelector('[data-act="start"]').disabled = running || !enabled;
    el.querySelector('[data-act="stop"]').disabled = s.state !== "running" || !enabled;
    const kill = el.querySelector('[data-act="kill"]');
    kill.disabled = !running || !enabled;
    const hasLwt = "qos" in s.defaults || s.options.lwt;
    kill.textContent = hasLwt ? "Kill (LWT)" : "Kill";
    kill.title = hasLwt
      ? "Force-kill: no DISCONNECT, so the broker publishes the Last Will 'offline'"
      : "Force-kill. This sensor has no Last Will, so nobody is told it died: its card just goes quiet";
  }

  async function refresh() {
    try {
      const d = await (await fetch(`/api/demo?project=${project}`)).json();
      enabled = d.enabled;
      box.classList.toggle("demo-disabled", !enabled);
      d.sensors.forEach(updateRow);
      const logs = box.querySelector(".demo-logdir");
      if (logs) logs.textContent = d.log_dir;
      box.querySelectorAll("[data-bulk]").forEach((b) => { b.disabled = !enabled; });
    } catch (e) { /* server restarting: try again on the next tick */ }
  }

  async function post(url, body) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || r.statusText);
    return d;
  }

  async function act(id, action) {
    const row = rows.get(id);
    try {
      await post(`/api/demo/${id}/${action}`, action === "start" ? readOptions(row.el) : {});
      if (action === "kill") {
        const lwt = "qos" in row.data.defaults || row.data.options.lwt;
        toast({ kind: "bad", title: `${row.data.label} killed`, text: lwt ? "No DISCONNECT was sent, so the broker publishes its Last Will: watch the status turn OFFLINE." : "It had no Last Will, so the broker tells nobody: the readings simply stop.", timeout: 6000 });
      } else if (action === "stop") {
        toast({ kind: "ok", title: `${row.data.label} stopping cleanly`, text: "It sends DISCONNECT after its current reading, so the broker discards the Last Will.", timeout: 5000 });
      }
    } catch (e) {
      toast({ kind: "bad", title: `Could not ${action} ${row.data.label}`, text: String(e.message || e), timeout: 6000 });
    }
    refresh();
    setTimeout(refresh, 1500);
  }

  box.querySelectorAll("[data-bulk]").forEach((b) => b.addEventListener("click", async () => {
    const what = b.dataset.bulk;
    if (what === "clear") {
      try {
        const d = await post("/api/demo/clear-retained", { project });
        const kept = d.kept.length ? ` Kept the "online" status of ${d.kept.map((t) => t.replace(/\/status$/, "").split("/").slice(-2).join("/")).join(", ")}: still running, and it announces itself only when it connects.` : "";
        toast({ kind: "ok", title: "Retained messages cleared", text: `Empty retained messages sent to ${d.cleared.length} topics: the broker deletes what it kept. Press Re-request retained: a late subscriber now gets nothing until a sensor publishes again.${kept}`, timeout: 9000 });
      } catch (e) {
        toast({ kind: "bad", title: "Could not clear retained", text: String(e.message || e), timeout: 6000 });
      }
      return;
    }
    for (const [id, row] of rows) {
      const s = row.data;
      if (what === "start-all" && s.state === "stopped") await post(`/api/demo/${id}/start`, readOptions(row.el)).catch(() => {});
      if (what === "stop-all" && s.state === "running") await post(`/api/demo/${id}/stop`).catch(() => {});
    }
    refresh();
    setTimeout(refresh, 1500);
  }));

  refresh();
  setInterval(refresh, 2000);
})();
