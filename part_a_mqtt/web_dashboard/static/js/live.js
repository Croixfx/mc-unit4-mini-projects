/* Live Monitor: renders server state pushed over Server-Sent Events (/events). */
(function () {
  "use strict";
  const { cssVar, fmtTime, fmtNum, escapeHtml, toast, brokerPill, setPill } = window.MP;
  const $ = (id) => document.getElementById(id);

  let state = null;
  let lastSeq = 0;
  let firstRender = true;
  const GAUGE_MIN = 50, GAUGE_MAX = 100;

  const ICON_OK = '<path d="M5 12.5l4.5 4.5L19 7.5"/>';
  const ICON_BAD = '<path d="M6 6l12 12M18 6L6 18"/>';
  const ICON_UNKNOWN = '<circle cx="12" cy="12" r="1"/>';

  // ---------- charts ----------
  function zoneColour(v, threshold) {
    if (v === null || v === undefined) return cssVar("--border");
    if (v > threshold) return cssVar("--bad");
    if (v >= threshold - 5) return cssVar("--warn-fill");
    return cssVar("--ok-fill");
  }

  // Tick across the arc at the real threshold position (90 sits at 80 % of 50-100).
  const thresholdTick = {
    id: "thresholdTick",
    afterDatasetsDraw(chart) {
      const arc = chart.getDatasetMeta(0).data[0];
      if (!arc || !state) return;
      const f = (state.config.threshold - GAUGE_MIN) / (GAUGE_MAX - GAUGE_MIN);
      const a = Math.PI + f * Math.PI; // arc runs from 9 o'clock (pi) over the top to 3 o'clock
      const { x, y, innerRadius, outerRadius } = arc;
      const ctx = chart.ctx;
      ctx.save();
      ctx.strokeStyle = cssVar("--text");
      ctx.lineWidth = 2.5;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(x + (innerRadius - 5) * Math.cos(a), y + (innerRadius - 5) * Math.sin(a));
      ctx.lineTo(x + (outerRadius + 5) * Math.cos(a), y + (outerRadius + 5) * Math.sin(a));
      ctx.stroke();
      ctx.restore();
    },
  };

  const gauge = new Chart($("gauge"), {
    type: "doughnut",
    data: { datasets: [{ data: [0, 1], backgroundColor: [cssVar("--border"), cssVar("--surface-2")], borderWidth: 0, borderRadius: 6 }] },
    options: {
      responsive: true, maintainAspectRatio: false, rotation: -90, circumference: 180, cutout: "78%",
      layout: { padding: { top: 10, left: 8, right: 8, bottom: 0 } },
      plugins: { legend: { display: false }, tooltip: { enabled: false } },
      animation: { duration: 500 },
    },
    plugins: [thresholdTick],
  });

  const lineChart = new Chart($("line-chart"), {
    type: "line",
    data: {
      labels: [],
      datasets: [
        { label: "Temperature", data: [], borderColor: cssVar("--accent"), backgroundColor: "transparent",
          // tension 0: straight segments, so the line never shows values that were not measured
          borderWidth: 2, tension: 0, pointRadius: 3, pointHoverRadius: 6, pointBackgroundColor: [] },
        { label: "Threshold", data: [], borderColor: cssVar("--bad"), borderWidth: 1.5, borderDash: [6, 5],
          pointRadius: 0, pointHoverRadius: 0, fill: false },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false, animation: { duration: 250 },
      interaction: { mode: "index", intersect: false },
      scales: {
        y: { suggestedMin: 55, suggestedMax: 100, grid: { color: cssVar("--grid") },
             ticks: { callback: (v) => `${v} °C` } },
        x: { ticks: { maxTicksLimit: 8, maxRotation: 0 }, grid: { display: false } },
      },
      plugins: {
        legend: { position: "top", align: "end", labels: { usePointStyle: true, pointStyle: "line", pointStyleWidth: 22 } },
        tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${fmtNum(c.parsed.y)} °C` } },
      },
    },
  });

  MP.onTheme(() => {
    lineChart.data.datasets[0].borderColor = cssVar("--accent");
    lineChart.data.datasets[1].borderColor = cssVar("--bad");
    lineChart.options.scales.y.grid.color = cssVar("--grid");
    if (state) render(state, false);
  });

  // ---------- render ----------
  function originBadge(el, retained, hasValue) {
    if (!hasValue) { el.className = "badge neutral"; el.textContent = "waiting"; return; }
    el.className = retained ? "badge info" : "badge ok";
    el.textContent = retained ? "RETAINED" : "LIVE";
  }

  function renderStatus(s) {
    const st = s.status;
    const badge = $("status-badge");
    const prev = badge.dataset.value;
    let cls = "", text = "UNKNOWN", icon = ICON_UNKNOWN, caption = "Waiting for the first status message";
    if (st && st.value === "online") {
      cls = "ok"; text = "ONLINE"; icon = ICON_OK;
      caption = st.retained ? "Restored from retained message" : "Published by the sensor after connecting";
    } else if (st && st.value === "offline") {
      cls = "bad"; text = "OFFLINE"; icon = ICON_BAD;
      caption = st.retained ? "Restored from retained message (Last Will)" : "Last Will published by the broker";
    } else if (st) {
      text = st.value.toUpperCase();
    }
    badge.className = `status-badge ${cls}`;
    if (prev && prev !== text) { badge.classList.add("flash"); }
    badge.dataset.value = text;
    $("status-text").textContent = text;
    $("status-icon-svg").innerHTML = icon;
    $("status-caption").textContent = caption;
    $("status-time").textContent = st ? fmtTime(st.time) : "-";
    originBadge($("status-origin-badge"), st && st.retained, !!st);
    $("status-origin").hidden = !(st && st.retained);
  }

  function renderTemperature(s) {
    const latest = s.latest, th = s.config.threshold;
    const v = latest ? latest.value : null;
    const colour = zoneColour(v, th);
    const clamped = v === null ? GAUGE_MIN : Math.min(GAUGE_MAX, Math.max(GAUGE_MIN, v));
    gauge.data.datasets[0].data = [clamped - GAUGE_MIN, GAUGE_MAX - clamped];
    gauge.data.datasets[0].backgroundColor = [colour, cssVar("--surface-2")];
    gauge.update();
    $("gauge-value").textContent = fmtNum(v);
    $("gauge-value").style.color = v !== null && v > th ? cssVar("--bad") : "";
    $("gauge-caption").textContent = !latest ? "waiting for data"
      : latest.retained ? "restored from retained message"
      : v > th ? "above threshold" : v >= th - 5 ? "close to threshold" : "normal range";
    originBadge($("temp-origin-badge"), latest && latest.retained, !!latest);

    $("kpi-current").textContent = fmtNum(v);
    $("kpi-current").parentElement.classList.toggle("bad", v !== null && v > th);
    $("kpi-current-sub").textContent = latest
      ? `${latest.retained ? "restored from retained message" : "live"} at ${fmtTime(latest.time)}` : "no reading yet";
    $("kpi-min").textContent = fmtNum(s.stats.min);
    $("kpi-avg").textContent = fmtNum(s.stats.avg);
    $("kpi-max").textContent = fmtNum(s.stats.max);
    $("kpi-count").textContent = `${s.stats.count} reading${s.stats.count === 1 ? "" : "s"} this session`;
    $("kpi-messages").textContent = s.messages.toLocaleString();
    $("kpi-alerts").textContent = s.alerts_total.toLocaleString();
    $("kpi-alerts").classList.toggle("bad", s.alerts_total > 0);

    const h = s.history;
    lineChart.data.labels = h.map((p) => fmtTime(p.time));
    lineChart.data.datasets[0].data = h.map((p) => p.value);
    lineChart.data.datasets[0].pointBackgroundColor = h.map((p) => (p.value > th ? cssVar("--bad") : cssVar("--accent")));
    lineChart.data.datasets[1].data = h.map(() => th);
    lineChart.update();
    $("line-empty").style.display = h.length ? "none" : "grid";
  }

  function renderAlerts(s) {
    const list = $("alert-list");
    $("alerts-count-badge").textContent = s.alerts_total;
    $("alerts-count-badge").className = s.alerts_total ? "badge bad" : "badge neutral";
    if (!s.alerts.length) {
      list.innerHTML = `<li class="empty-state">
        <span class="empty-icon" aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span>
        <span class="empty-title">All clear</span>
        <span class="empty-text">Readings above ${fmtNum(s.config.threshold, 0)}&nbsp;&deg;C and Last Will messages appear here.</span></li>`;
      return;
    }
    list.innerHTML = s.alerts.map((a) => `
      <li class="alert-item ${a.level}">
        <span class="a-icon" aria-hidden="true">!</span>
        <div><div class="a-title">${escapeHtml(a.title)}</div><div class="a-detail">${escapeHtml(a.detail)}</div></div>
        <time datetime="${a.time}">${fmtTime(a.time)}</time>
      </li>`).join("");
  }

  function renderEvents(s, animate) {
    const rows = $("event-rows");
    if (!s.events.length) {
      rows.innerHTML = s.broker.connected
        ? '<tr><td colspan="5" class="empty">Connected. No messages yet. Start <code>sensor_publisher.py</code>.</td></tr>'
        : '<tr><td colspan="5" class="empty"><span class="spinner"></span>Waiting for the broker connection...</td></tr>';
      return;
    }
    rows.innerHTML = s.events.map((e) => `
      <tr class="${animate && e.seq > lastSeq ? "new" : ""}">
        <td class="time">${fmtTime(e.time)}</td>
        <td><code>${escapeHtml(e.topic)}</code></td>
        <td class="num"><code>${escapeHtml(e.payload)}</code></td>
        <td><span class="badge neutral">QoS ${e.qos}</span></td>
        <td>${e.retained ? '<span class="badge info" title="Delivered from the broker\'s retained store">RETAINED</span>'
                         : '<span class="badge ok">LIVE</span>'}</td>
      </tr>`).join("");
  }

  function renderSteps(s) {
    [["step8", s.steps.step8], ["step9", s.steps.step9], ["step10", s.steps.step10]].forEach(([id, done]) => {
      const li = $(id);
      li.classList.toggle("done", done);
      const b = li.querySelector(".step-state");
      b.className = `badge ${done ? "ok" : "neutral"} step-state`;
      b.textContent = done ? "observed" : "waiting";
    });
  }

  function render(s, animate = true) {
    state = s;
    brokerPill(s.broker);
    renderStatus(s);
    renderTemperature(s);
    renderAlerts(s);
    renderEvents(s, animate && !firstRender);
    renderSteps(s);
    lastSeq = s.seq;
    firstRender = false;
    tickAge();
  }

  // "Last reading 3 s ago": age of the last LIVE reading (a retained re-delivery is not
  // new data). Amber when older than 3 publish intervals.
  function tickAge() {
    const el = $("last-reading-age");
    if (!state || !state.last_live_time) {
      el.textContent = state && state.latest ? "none live yet (retained only)" : "-";
      return;
    }
    const age = Math.max(0, Math.round((Date.now() - new Date(state.last_live_time).getTime()) / 1000));
    const stale = age > 3 * state.config.interval_s;
    el.innerHTML = stale ? `<span class="badge warn">${age} s ago - no new data</span>` : `${age} s ago`;
  }
  setInterval(tickAge, 1000);

  // ---------- live stream ----------
  const source = new EventSource("/events");
  source.addEventListener("state", (msg) => {
    const update = JSON.parse(msg.data);
    if (!update.initial && update.state.seq < lastSeq) return; // stale, out of order
    render(update.state, !update.initial);
    (update.notices || []).forEach((n) => {
      if (n.kind === "lwt") {
        toast({ kind: "bad", title: "Sensor offline - Last Will published by the broker",
                text: `${n.device}/status = "offline" at ${fmtTime(n.time)}. The publisher sent nothing: the broker detected the dropped connection.`,
                timeout: 15000 });
      } else if (n.kind === "online") {
        toast({ kind: "ok", title: "Sensor back online", text: `${n.device} reconnected at ${fmtTime(n.time)}` });
      }
    });
  });
  source.addEventListener("error", () => setPill("bad", "Server unreachable"));

  // ---------- re-request retained ----------
  $("resubscribe").addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try {
      const r = await fetch("/api/resubscribe", { method: "POST" });
      const body = await r.json();
      if (!body.requested) toast({ kind: "bad", title: "Not connected to the broker", text: "Retained messages can be requested once the broker is reachable.", timeout: 5000 });
    } catch (e) {
      toast({ kind: "bad", title: "Server unreachable", text: String(e), timeout: 5000 });
    } finally {
      setTimeout(() => { btn.disabled = false; }, 600);
    }
  });
})();
