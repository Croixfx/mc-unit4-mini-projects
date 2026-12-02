/* Plant Monitor (Mini Project 4.3): renders the plant1/# state pushed over SSE (/plant/events).
   One card per topic is created the first time that topic is seen, so a sensor that joins
   later appears with no change to this page or the server. */
(function () {
  "use strict";
  const { cssVar, fmtTime, fmtNum, escapeHtml, toast, brokerPill, setPill } = window.MP;
  const $ = (id) => document.getElementById(id);

  let state = null;
  let lastSeq = 0;
  let firstRender = true;
  const cards = new Map();   // topic -> { el, chart }

  const titleCase = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  const lineName = (l) => l.replace(/^line/i, "line ");
  const unitText = (u) => (u ? `&nbsp;${escapeHtml(u)}` : "");

  // ---------- sensor cards ----------
  function createCard(t) {
    const el = document.createElement("article");
    el.className = "card span-3 sensor-card";
    el.dataset.topic = t.topic;
    el.innerHTML = `
      <div class="card-head">
        <div>
          <h2 class="card-title">${escapeHtml(titleCase(t.measurement))} <span class="faint">&middot; ${escapeHtml(lineName(t.line))}</span></h2>
          <div class="card-sub"><code>${escapeHtml(t.topic)}</code></div>
        </div>
        <span class="badges"><span class="badge new-badge" hidden title="First seen while the plant was already running: picked up by the existing wildcard subscription">NEW TOPIC</span><span class="badge neutral origin">waiting</span></span>
      </div>
      <div class="sensor-main">
        <div><span class="sensor-value">--</span><span class="sensor-unit">${unitText(t.unit)}</span></div>
        <span class="sensor-status"><span class="dot" aria-hidden="true"></span><span class="st-text">no status topic</span></span>
      </div>
      <div class="spark-box"><canvas role="img" aria-label="Recent ${escapeHtml(t.topic)} readings"></canvas></div>
      <div class="sensor-foot"><span class="foot-left"></span><span class="foot-right"></span></div>`;
    const chart = new Chart(el.querySelector("canvas"), {
      type: "line",
      data: { labels: [], datasets: [
        { label: titleCase(t.measurement), data: [], borderColor: cssVar("--accent"), borderWidth: 2, tension: 0,
          pointRadius: 2.5, pointHoverRadius: 5, pointBackgroundColor: [], fill: false },
        { label: "Threshold", data: [], borderColor: cssVar("--bad"), borderWidth: 1.5, borderDash: [6, 5],
          pointRadius: 0, pointHoverRadius: 0, fill: false },
      ] },
      options: {
        responsive: true, maintainAspectRatio: false, animation: { duration: 200 },
        interaction: { mode: "index", intersect: false },
        layout: { padding: { top: 4 } },
        scales: {
          x: { display: false },
          y: { grid: { color: cssVar("--grid") }, ticks: { maxTicksLimit: 4 } },
        },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${fmtNum(c.parsed.y, 2)} ${t.unit}` } },
        },
      },
    });
    return { el, chart };
  }

  function renderCards(s) {
    const grid = $("sensor-grid");
    if (!s.topics.length) {
      if (cards.size === 0) return;          // keep the waiting placeholder
    }
    if (cards.size === 0 && s.topics.length) grid.innerHTML = "";
    s.topics.forEach((t) => {
      let c = cards.get(t.topic);
      if (!c) {
        c = createCard(t);
        cards.set(t.topic, c);
        // keep cards in topic order (the server sorts topics)
        const next = [...cards.keys()].sort().find((k) => k > t.topic && cards.get(k).el.isConnected);
        grid.insertBefore(c.el, next ? cards.get(next).el : null);
        if (!firstRender) c.el.classList.add("appear");
      }
      updateCard(c, t);
    });
  }

  function updateCard({ el, chart }, t) {
    const v = t.latest ? t.latest.value : null;
    const th = t.threshold;
    const val = el.querySelector(".sensor-value");
    val.textContent = v === null ? "--" : fmtNum(v, t.measurement === "vibration" ? 2 : 1);
    el.classList.toggle("alerting", !!t.alert);

    const origin = el.querySelector(".origin");
    if (!t.latest) { origin.className = "badge neutral origin"; origin.textContent = "waiting"; }
    else if (t.latest.retained) { origin.className = "badge info origin"; origin.textContent = "RETAINED"; }
    else { origin.className = "badge ok origin"; origin.textContent = "LIVE"; }
    el.querySelector(".new-badge").hidden = !t.new;

    const st = el.querySelector(".sensor-status");
    const status = t.status;
    st.className = "sensor-status " + (!status ? "" : status.value === "online" ? "ok" : status.value === "offline" ? "bad" : "");
    st.querySelector(".st-text").textContent = !status ? "no status topic"
      : `${status.value.toUpperCase()}${status.retained ? " (retained)" : ""}`;

    el.querySelector(".foot-left").innerHTML = t.alert
      ? `<span class="badge bad">ALERT</span> above ${fmtNum(th, th % 1 ? 1 : 0)}${unitText(t.unit)}`
      : th === null || th === undefined ? "no threshold for this measurement"
      : `threshold ${fmtNum(th, th % 1 ? 1 : 0)}${unitText(t.unit)}`;
    el.querySelector(".foot-right").textContent =
      `${t.count} reading${t.count === 1 ? "" : "s"} · ${t.latest ? fmtTime(t.latest.time) : "-"}`;

    const h = t.history;
    chart.data.labels = h.map((p) => fmtTime(p.time));
    chart.data.datasets[0].data = h.map((p) => p.value);
    chart.data.datasets[0].pointBackgroundColor = h.map((p) => (th != null && p.value > th ? cssVar("--bad") : cssVar("--accent")));
    chart.data.datasets[1].data = th == null ? [] : h.map(() => th);
    // Keep the threshold in view so a reading's distance from it is visible.
    if (th != null) {
      const vals = h.map((p) => p.value).concat([th]);
      const lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo) * 0.12 || 1;
      // suggested (not fixed) bounds: Chart.js still rounds the ticks to clean numbers
      chart.options.scales.y.suggestedMin = lo - pad;
      chart.options.scales.y.suggestedMax = hi + pad;
    }
    chart.update();
  }

  // ---------- KPIs, summary, alerts, events ----------
  function renderKpis(s) {
    $("kpi-topics").textContent = s.topics.length;
    const newOnes = s.topics.filter((t) => t.new).length;
    $("kpi-topics-sub").textContent = newOnes
      ? `${newOnes} joined while running · one wildcard subscription`
      : "all from one wildcard subscription";
    $("kpi-online").textContent = s.sensors.online;
    $("kpi-online-of").textContent = `/ ${s.sensors.with_status}`;
    $("kpi-online").parentElement.classList.toggle("bad", s.sensors.online < s.sensors.with_status);
    $("kpi-messages").textContent = s.messages.toLocaleString();
    $("kpi-retained").textContent = `${s.retained_seen.toLocaleString()} delivered from the retained store`;
    $("kpi-alerts").textContent = s.active_alerts;
    $("kpi-alerts").classList.toggle("bad", s.active_alerts > 0);
    $("kpi-alerts-sub").textContent = `${s.alerts_total} alert event${s.alerts_total === 1 ? "" : "s"} this session`;
  }

  function renderSummary(s) {
    const rows = $("summary-rows");
    if (!s.topics.length) { rows.innerHTML = '<tr><td colspan="8" class="empty">No readings yet</td></tr>'; return; }
    rows.innerHTML = s.topics.map((t) => {
      const d = t.measurement === "vibration" ? 2 : 1;
      const state = t.threshold == null ? '<span class="badge neutral">-</span>'
        : t.alert ? '<span class="badge bad">ALERT</span>' : '<span class="badge ok">ok</span>';
      const st = t.status ? `<span class="badge ${t.status.value === "online" ? "ok" : t.status.value === "offline" ? "bad" : "neutral"}">${escapeHtml(t.status.value.toUpperCase())}</span>`
        : '<span class="faint">-</span>';
      return `<tr>
        <td><code>${escapeHtml(t.topic)}</code>${t.new ? ' <span class="badge new-badge">NEW</span>' : ""}</td>
        <td class="num"><strong>${t.latest ? fmtNum(t.latest.value, d) : "--"}</strong> <span class="faint">${escapeHtml(t.unit)}</span></td>
        <td class="num">${fmtNum(t.stats.min, d)}</td>
        <td class="num">${fmtNum(t.stats.max, d)}</td>
        <td class="num">${t.count}</td>
        <td class="num">${t.threshold == null ? "-" : fmtNum(t.threshold, t.threshold % 1 ? 1 : 0)}</td>
        <td>${state}</td><td>${st}</td></tr>`;
    }).join("");
  }

  let alertsShown = -1;
  function renderAlerts(s) {
    const list = $("alert-list");
    $("alerts-count-badge").textContent = s.alerts_total;
    $("alerts-count-badge").className = s.alerts_total ? "badge bad" : "badge neutral";
    // Redraw only when a new alert arrives, so existing items do not replay their animation.
    if (!s.alerts.length || s.alerts_total === alertsShown) return;
    const before = alertsShown;
    alertsShown = s.alerts_total;
    list.innerHTML = s.alerts.map((a) => `
      <li class="alert-item ${a.level}${before >= 0 && a.id > before ? "" : " still"}">
        <span class="a-icon" aria-hidden="true">${a.level === "clear" ? "&#10003;" : "!"}</span>
        <div><div class="a-title">${escapeHtml(a.title)}</div><div class="a-detail">${escapeHtml(a.detail)}</div></div>
        <time datetime="${a.time}">${fmtTime(a.time)}</time>
      </li>`).join("");
  }

  function renderEvents(s, animate) {
    const rows = $("event-rows");
    if (!s.events.length) {
      rows.innerHTML = s.broker.connected
        ? '<tr><td colspan="5" class="empty">Connected. No messages yet. Run <code>scripts\\run_mp4_3_demo.ps1</code>.</td></tr>'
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

  function render(s, animate = true) {
    state = s;
    brokerPill(s.broker);
    renderKpis(s);
    renderCards(s);
    renderSummary(s);
    renderAlerts(s);
    renderEvents(s, animate && !firstRender);
    lastSeq = s.seq;
    firstRender = false;
  }

  MP.onTheme(() => {
    cards.forEach(({ chart }) => {
      chart.data.datasets[0].borderColor = cssVar("--accent");
      chart.data.datasets[1].borderColor = cssVar("--bad");
      chart.options.scales.y.grid.color = cssVar("--grid");
    });
    if (state) render(state, false);
  });

  // ---------- live stream ----------
  const source = new EventSource("/plant/events");
  source.addEventListener("plant", (msg) => {
    const update = JSON.parse(msg.data);
    if (!update.initial && update.state.seq < lastSeq) return;
    render(update.state, !update.initial);
    (update.notices || []).forEach((n) => {
      if (n.kind === "new_topic") {
        toast({ kind: "ok", title: "New topic discovered", text: `${n.topic} started publishing; the existing plant1/# subscription picked it up with no code change.` });
      } else if (n.kind === "offline") {
        toast({ kind: "bad", title: "Sensor offline", text: `${n.topic}/status = "offline" at ${fmtTime(n.time)}. If the sensor was killed, this is its Last Will, published by the broker.`, timeout: 15000 });
      } else if (n.kind === "online") {
        toast({ kind: "ok", title: "Sensor back online", text: `${n.topic} reconnected at ${fmtTime(n.time)}` });
      }   // threshold alerts go to the Alerts card only: a toast for each would be noise
    });
  });
  source.addEventListener("error", () => setPill("bad", "Server unreachable"));

  $("resubscribe").addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try {
      const body = await (await fetch("/api/plant/resubscribe", { method: "POST" })).json();
      if (!body.requested) toast({ kind: "bad", title: "Not connected to the broker", text: "Retained messages can be requested once the broker is reachable.", timeout: 5000 });
    } catch (e) {
      toast({ kind: "bad", title: "Server unreachable", text: String(e), timeout: 5000 });
    } finally {
      setTimeout(() => { btn.disabled = false; }, 600);
    }
  });

  // ---------- S x C vs S + C ----------
  const sS = $("s-slider"), sC = $("c-slider");
  function renderScale() {
    const S = Number(sS.value), C = Number(sC.value);
    $("s-value").textContent = S;
    $("c-value").textContent = C;
    $("flows").textContent = (S * C).toLocaleString();
    $("conns").textContent = (S + C).toLocaleString();
    const ratio = (S * C) / (S + C);
    $("scale-note").textContent = ratio >= 1.05
      ? `Polling needs ${fmtNum(ratio, 1)}× as many links. Every extra consumer adds ${S} polling flows on the sensors' radio links, but only one connection to the broker.`
      : "With one consumer the two are close; the gap grows with every consumer added.";
  }
  [sS, sC].forEach((el) => el.addEventListener("input", renderScale));
  $("scale-live").addEventListener("click", () => {
    // This demo: one sensor process per topic; consumers are the aggregator and this page.
    sS.value = Math.max(1, state ? state.topics.length : 4);
    sC.value = 2;
    renderScale();
  });
  renderScale();
})();
