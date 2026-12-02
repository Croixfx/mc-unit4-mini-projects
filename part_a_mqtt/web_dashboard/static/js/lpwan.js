/* LPWAN Comparison: all numbers come from /api/lpwan (link_budget_compare.py on the server). */
(function () {
  "use strict";
  const { cssVar, fmtNum, escapeHtml, brokerPill, plugins } = window.MP;
  const $ = (id) => document.getElementById(id);

  const slider = $("n-slider");
  const redcap = $("redcap-toggle");
  const baseline = Number(slider.value);
  let data = null;
  let requestId = 0;

  // Initial state from the URL (?n=4.0&redcap=1) so a view can be shared or screenshotted.
  const params = new URLSearchParams(location.search);
  if (params.has("n")) slider.value = params.get("n");
  if (params.get("redcap") === "1") redcap.checked = true;

  const yes = '<span class="mark yes" aria-hidden="true">&#10003;</span><span class="sr-only">yes</span>';
  const no = '<span class="mark no" aria-hidden="true">&#10007;</span><span class="sr-only">no</span>';
  const okBadge = (ok, yesText = "PASS", noText = "FAIL") =>
    `<span class="badge ${ok ? "ok" : "bad"}">${ok ? yesText : noText}</span>`;

  // ---------- charts ----------
  function barChart(canvas, { unit, digits, target }) {
    return new Chart(canvas, {
      type: "bar",
      data: { labels: [], datasets: [{ data: [], backgroundColor: [], borderRadius: 4, borderSkipped: "start", barPercentage: 0.62, categoryPercentage: 0.9 }] },
      options: {
        indexAxis: "y", responsive: true, maintainAspectRatio: false,
        layout: { padding: { right: 64, top: target ? 20 : 0 } },
        scales: {
          x: { beginAtZero: true, grid: { color: cssVar("--grid") }, title: { display: true, text: unit } },
          y: { grid: { display: false }, ticks: { color: cssVar("--text"), font: { weight: 600 } } },
        },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => `${fmtNum(c.parsed.x, digits)} ${unit}` } },
          valueLabels: { format: (v) => `${v >= 0 && unit === "dB" ? "+" : ""}${fmtNum(v, digits)} ${unit === "dB" ? "dB" : "y"}` },
          targetLine: target || {},
        },
      },
      plugins: [plugins.valueLabels, plugins.targetLine],
    });
  }
  const marginChart = barChart($("margin-chart"), { unit: "dB", digits: 1 });
  const batteryChart = barChart($("battery-chart"), { unit: "years", digits: 1, target: { value: 5, label: "5-year target" } });

  MP.onTheme(() => {
    [marginChart, batteryChart].forEach((c) => {
      c.options.scales.x.grid.color = cssVar("--grid");
      c.options.scales.y.ticks.color = cssVar("--text");
      c.update("none");
    });
  });

  // ---------- render ----------
  function renderScenario(d) {
    const s = d.scenario;
    const facts = [
      ["Sensors", `${s.devices}`, `on ${s.area_km2} km&sup2;`],
      ["Max distance", `${s.distance_km} km`, "sensor to gateway"],
      ["Report", `${s.payload_bytes} B`, `every ${s.interval_min} min`],
      ["Battery", `${s.battery_mah.toLocaleString()} mAh`, `${s.battery_v} V lithium`],
      ["Target life", `${s.target_years} years`, `${Math.round(s.reports_per_year).toLocaleString()} reports/yr`],
      ["LoRa SF12 airtime", `${fmtNum(d.lora.airtime_ms, 0)} ms`, `${fmtNum(d.lora.duty_cycle_pct, 2)}&nbsp;% duty cycle`],
    ];
    $("scenario").innerHTML = facts.map(([l, v, sub]) =>
      `<div class="fact"><div class="fact-label">${l}</div><div class="fact-value">${v} <small>${sub}</small></div></div>`).join("");
    // Scenario facts, not results: neutral styling (green/red is reserved for pass/fail).
    const chip = (text) => `<span class="chip">${text}</span>`;
    $("constraints").innerHTML = `<span class="constraints-label">Constraints</span>` +
      chip(s.cellular_coverage_nearby ? "Cellular coverage nearby" : "No cellular coverage nearby") +
      (s.avoid_per_device_fees ? chip("Avoid per-device fees") : "") +
      chip("Stationary devices");
  }

  function renderFormulas(d) {
    const m = d.model;
    $("pl-formula").innerHTML =
      `PL(${d.scenario.distance_km} km) = ${m.pl_d0_db} + 10 &middot; ${fmtNum(m.exponent, 1)} &middot; log<sub>10</sub>(${d.scenario.distance_km} / ${m.d0_km}) = <span class="res">${fmtNum(m.path_loss_db, 1)} dB</span>`;
    $("results-sub").textContent =
      `Link budget at ${d.scenario.distance_km} km with n = ${fmtNum(m.exponent, 1)} (path loss ${fmtNum(m.path_loss_db, 1)} dB) and estimated battery life`;
    $("margin-sub").textContent = `MCL minus ${fmtNum(m.path_loss_db, 1)} dB path loss at ${d.scenario.distance_km} km (n = ${fmtNum(m.exponent, 1)}); positive means the link closes`;
  }

  function renderTable(d) {
    $("results-rows").innerHTML = d.technologies.map((t) => `
      <tr>
        <td><span class="tech-name"><span class="swatch" style="background:${t.colour}"></span>${escapeHtml(t.name)}</span></td>
        <td class="num">${t.tx_power_dbm}</td>
        <td class="num">${t.sensitivity_dbm}</td>
        <td class="num">${fmtNum(t.mcl_db)}</td>
        <td class="num">${fmtNum(t.path_loss_db)}</td>
        <td class="num"><strong>${t.margin_db >= 0 ? "+" : ""}${fmtNum(t.margin_db)}</strong></td>
        <td class="num">${fmtNum(t.max_range_km)}</td>
        <td class="num">${Math.round(t.mah_per_year).toLocaleString()}</td>
        <td class="num"><strong>${fmtNum(t.years)}</strong></td>
        <td>${okBadge(t.checks.margin, "CLOSES", "FAILS")}</td>
        <td>${okBadge(t.checks.battery, "MEETS", "SHORT")}</td>
        <td>${okBadge(t.overall)}</td>
      </tr>`).join("");
  }

  function renderCharts(d) {
    const names = d.technologies.map((t) => t.name);
    const colours = d.technologies.map((t) => t.colour);
    [[marginChart, d.technologies.map((t) => t.margin_db)], [batteryChart, d.technologies.map((t) => t.years)]]
      .forEach(([chart, values]) => {
        chart.data.labels = names;
        chart.data.datasets[0].data = values;
        chart.data.datasets[0].backgroundColor = colours;
        chart.options.scales.x.suggestedMax = Math.max(...values) * 1.12;
        chart.update();
      });
  }

  function renderRecommendation(d) {
    const best = d.technologies.filter((t) => t.overall);
    const others = d.technologies.filter((t) => !t.overall);
    if (!best.length) {
      $("reco-title").textContent = "No technology meets every requirement";
      $("reco-text").textContent = "";
    } else {
      const b = best[0];
      $("reco-title").textContent = best.map((t) => t.name).join(", ");
      $("reco-text").innerHTML =
        `${escapeHtml(b.name)} closes the ${d.scenario.distance_km} km link with a ${b.margin_db >= 0 ? "+" : ""}${fmtNum(b.margin_db)} dB margin ` +
        `and is estimated at ${fmtNum(b.years)} years on the battery against a ${d.scenario.target_years}-year target` +
        (b.years > 20 ? " (in practice the cell's shelf life, not the radio, is the limit). " : ". ") +
        `It is the only option the farm can deploy on its own: ` +
        (others.length ? `${others.map((t) => escapeHtml(t.name)).join(", ")} also close the link on paper, but they need an operator cell site that does not exist near the farm and carry a recurring fee for each of the ${d.scenario.devices} devices. ` : "") +
        `Coverage margin and battery life alone do not decide this case; infrastructure ownership and cost per device do.`;
    }
    const recoNames = new Set(best.map((t) => t.name));
    const colClass = (t) => (recoNames.has(t.name) ? "reco-col" : "");
    $("matrix-head").innerHTML = `<tr><th>Decision axis (Section 4.3)</th>${d.technologies.map((t) =>
      `<th class="${colClass(t)}"><span class="tech-name" style="justify-content:center"><span class="swatch" style="background:${t.colour}"></span>${escapeHtml(t.name)}</span></th>`).join("")}</tr>`;
    // When every technology has the same reason on an axis, show it once under the axis
    // name instead of repeating it in each column.
    $("matrix-body").innerHTML = d.axes.map((axis, i) => {
      const notes = d.technologies.map((t) => t.axes[i].note);
      const shared = notes.every((n) => n === notes[0]);
      return `<tr><td><strong>${escapeHtml(axis)}</strong>${shared ? `<span class="note">${escapeHtml(notes[0])}</span>` : ""}</td>` +
        d.technologies.map((t) => {
          const a = t.axes[i];
          return `<td class="${colClass(t)}" title="${escapeHtml(a.note)}">${a.ok ? yes : no}${shared ? "" : `<span class="note">${escapeHtml(a.note)}</span>`}</td>`;
        }).join("") + "</tr>";
    }).join("") +
      `<tr><td><strong>Overall</strong></td>${d.technologies.map((t) => `<td class="${colClass(t)}">${okBadge(t.overall)}</td>`).join("")}</tr>`;
  }

  function render(d) {
    data = d;
    renderScenario(d);
    renderFormulas(d);
    renderTable(d);
    renderCharts(d);
    renderRecommendation(d);
  }

  // ---------- data ----------
  async function load() {
    const n = Number(slider.value);
    $("n-value").textContent = n.toFixed(1);
    const query = `n=${n.toFixed(1)}&redcap=${redcap.checked ? 1 : 0}`;
    history.replaceState(null, "", `${location.pathname}?${query}${params.get("theme") ? `&theme=${params.get("theme")}` : ""}`);
    const id = ++requestId;
    document.querySelectorAll(".card").forEach((c) => c.classList.add("updating"));
    try {
      const r = await fetch(`/api/lpwan?${query}`);
      const d = await r.json();
      if (id !== requestId) return null; // a newer slider position is already on its way
      if (!r.ok) throw new Error(d.error || r.statusText);
      render(d);
      return d;
    } catch (e) {
      MP.toast({ kind: "bad", title: "Could not calculate", text: String(e.message || e), timeout: 6000 });
      return null;
    } finally {
      if (id === requestId) document.querySelectorAll(".card").forEach((c) => c.classList.remove("updating"));
    }
  }

  let timer = null;
  slider.addEventListener("input", () => {
    $("n-value").textContent = Number(slider.value).toFixed(1);
    clearTimeout(timer);
    timer = setTimeout(load, 60);
  });
  redcap.addEventListener("change", load);
  $("reset").addEventListener("click", () => { slider.value = baseline; redcap.checked = false; load(); });

  // Broker pill on this page: poll the bridge state (no live stream needed here).
  async function pollBroker() {
    try { brokerPill((await (await fetch("/api/state")).json()).broker); }
    catch (e) { brokerPill(null); }
  }
  pollBroker();
  setInterval(pollBroker, 5000);

  load();

  // ---------- auto tour (optional, off by default) ----------
  // Walks the Lab Task 6 sweep from open line-of-sight to dense clutter, then adds 5G RedCap,
  // then returns to the brief. Captions are built from the server's numbers for each step.
  const TERRAIN = { "2.5": "near line-of-sight", "3.0": "light obstruction", "3.5": "open rural, the brief", "4.0": "dense clutter" };
  const TOUR = [
    { n: 2.5, redcap: false }, { n: 3.0, redcap: false }, { n: 3.5, redcap: false },
    { n: 4.0, redcap: false }, { n: 4.0, redcap: true }, { n: baseline, redcap: false },
  ];
  MP.tour({
    key: "lpwan",
    count: TOUR.length,
    run: async (i) => {
      const t = TOUR[i];
      slider.value = t.n;
      redcap.checked = t.redcap;
      const d = await load();
      if (!d) return null;
      const n = fmtNum(t.n, 1);
      const terrain = TERRAIN[Number(t.n).toFixed(1)] || "";
      const weakest = d.technologies.reduce((a, b) => (b.margin_db < a.margin_db ? b : a));
      const failing = d.technologies.filter((x) => !x.checks.margin).map((x) => escapeHtml(x.name));
      const links = failing.length ? `${failing.join(", ")} lose the link` :
        `every link still closes (tightest: ${escapeHtml(weakest.name)} ${weakest.margin_db >= 0 ? "+" : ""}${fmtNum(weakest.margin_db)} dB)`;
      const reco = d.recommended.length ? `Pick: <strong>${d.recommended.map(escapeHtml).join(", ")}</strong>` : "No technology passes";
      const extra = t.redcap ? "5G RedCap added. " : (i === TOUR.length - 1 ? "Back to the brief. " : "");
      return `${extra}n = ${n}${terrain ? ` (${terrain})` : ""}: path loss ${fmtNum(d.model.path_loss_db, 1)} dB, ${links}. ${reco}.`;
    },
  });
})();
