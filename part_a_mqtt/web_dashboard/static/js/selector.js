/* Technology Selector (Mini Project 4.2): every number comes from /api/selector,
   which calls iot_selector.score() on the server. */
(function () {
  "use strict";
  const { cssVar, fmtNum, escapeHtml, brokerPill, plugins, toast } = window.MP;
  const $ = (id) => document.getElementById(id);
  const L = window.SELECTOR_LABELS;
  const AXES = window.SELECTOR_AXES;   // method order (JSON object keys arrive sorted)
  const FIELDS = ["data_rate", "coverage", "mobility", "battery_years", "ownership", "cost"];

  let requestId = 0;
  let presetName = "";

  // ---------- chart ----------
  const chart = new Chart($("score-chart"), {
    type: "bar",
    data: { labels: [], datasets: [{ data: [], backgroundColor: [], borderRadius: 4, borderSkipped: "start", barPercentage: 0.66, categoryPercentage: 0.9 }] },
    options: {
      indexAxis: "y", responsive: true, maintainAspectRatio: false,
      layout: { padding: { right: 48 } },
      scales: {
        x: { min: 0, max: 100, grid: { color: cssVar("--grid") }, title: { display: true, text: "score (0-100)" } },
        y: { grid: { display: false }, ticks: { color: cssVar("--text"), font: { weight: 600 } } },
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (c) => `score ${fmtNum(c.parsed.x, 1)} / 100` } },
        valueLabels: { format: (v) => fmtNum(v, 1) },
      },
    },
    plugins: [plugins.valueLabels],
  });
  MP.onTheme(() => {
    chart.options.scales.x.grid.color = cssVar("--grid");
    chart.options.scales.y.ticks.color = cssVar("--text");
    chart.update("none");
  });

  // ---------- form <-> query ----------
  function formQuery(extra = {}) {
    const q = new URLSearchParams();
    q.set("name", $("preset").value === "custom" ? "Custom scenario" : `Custom (from: ${presetName})`);
    FIELDS.forEach((f) => q.set(f, $(f).value));
    q.set("no_terrestrial", $("no_terrestrial").checked ? "1" : "0");
    AXES.forEach((a) => q.set(`w_${a}`, $(`w_${a}`).value));
    Object.entries(extra).forEach(([k, v]) => { if (v === null) q.delete(k); else q.set(k, v); });
    return q;
  }

  function fillForm(s) {
    $("data_rate").value = s.data_rate;
    $("coverage").value = s.coverage;
    $("mobility").value = s.mobility;
    $("battery_years").value = s.battery_years;
    $("ownership").value = s.ownership;
    $("cost").value = s.cost_sensitivity;
    $("cost-value").textContent = s.cost_sensitivity;
    $("no_terrestrial").checked = !!s.no_terrestrial_legs;
    AXES.forEach((a) => { $(`w_${a}`).value = s.weights[a]; });
    renderWeightLabels();
  }

  function renderWeightLabels() {
    document.querySelectorAll(".weight").forEach((w) => {
      const v = Number(w.querySelector("input").value);
      w.querySelector(".w-value").textContent = v % 1 ? v.toFixed(1) : String(v);
      w.classList.toggle("changed", v !== 1);
    });
  }

  // ---------- render ----------
  function ruleChip(rule) {
    const [head, ...rest] = rule.split(": ");
    const text = rest.join(": ");
    const kind = head.startsWith("+") ? "ok" : head.startsWith("-") || head.startsWith("cap") ? "bad" : "neutral";
    return `<span class="rule ${kind}"><strong>${escapeHtml(head)}</strong> ${escapeHtml(text)}</span>`;
  }

  function render(d) {
    const r = d.results, top = r[0], second = r[1];
    $("reco-title").textContent = top.tech;
    $("reco-score").textContent = `${fmtNum(top.score, 1)} / 100`;
    $("reco-score").className = "badge info";
    const gap = top.score - second.score;
    $("reco-text").innerHTML = `${escapeHtml(top.why)} ` +
      (gap < 5 ? `<strong>Close call:</strong> ${escapeHtml(second.tech)} is only ${fmtNum(gap, 1)} points behind, so the weights decide it.`
               : `${escapeHtml(second.tech)} is next, ${fmtNum(gap, 1)} points behind.`);

    chart.data.labels = r.map((x) => x.tech);
    chart.data.datasets[0].data = r.map((x) => x.score);
    chart.data.datasets[0].backgroundColor = r.map((x) => x.colour);
    chart.update();

    const exp = $("expected");
    if (d.scenario.expected) {
      exp.hidden = false;
      exp.innerHTML = `<span class="faint">Unit 4 answer for this case:</span> <strong>${escapeHtml(d.scenario.expected)}</strong> ` +
        (d.match ? '<span class="badge ok">MATCHES</span>' : '<span class="badge warn">DIFFERS</span>');
    } else {
      exp.hidden = false;
      exp.innerHTML = '<span class="faint">No Unit 4 reference answer for this scenario: the ranking stands on the six axes alone.</span>';
    }

    $("ranking").innerHTML = r.map((x) => `
      <li class="rank-item${x.rank === 1 ? " top" : ""}">
        <span class="rank-num">${x.rank}</span>
        <div class="rank-body">
          <div class="rank-head">
            <span class="tech-name"><span class="swatch" style="background:${x.colour}"></span>${escapeHtml(x.tech)}</span>
            <span class="rank-score">${fmtNum(x.score, 1)}</span>
            <span class="faint">${x.owner === "self" ? "self-owned network" : "operator network"}</span>
          </div>
          <div class="rank-why">${escapeHtml(x.summary)}</div>
          ${x.rules.length ? `<div class="rules">${x.rules.map(ruleChip).join("")}</div>` : ""}
        </div>
      </li>`).join("");

    $("fit-head").innerHTML = `<tr><th>Technology</th>${AXES.map((a) => {
      const w = Number(d.scenario.weights[a]);
      return `<th class="num">${escapeHtml(L.axes[a])}${w !== 1 ? `<br><span class="faint">weight ${w}</span>` : ""}</th>`;
    }).join("")}<th class="num">Score</th></tr>`;
    // Sequential shading, one hue: stronger = better fit. The number is always printed.
    $("fit-body").innerHTML = r.map((x) => `<tr>
      <td><span class="tech-name"><span class="swatch" style="background:${x.colour}"></span>${escapeHtml(x.tech)}</span></td>
      ${AXES.map((a) => {
        const v = x.axis[a];
        return `<td class="num fit-cell" style="--fit:${(v / 5).toFixed(2)}">${fmtNum(v, 1)}</td>`;
      }).join("")}
      <td class="num"><strong>${fmtNum(x.score, 1)}</strong></td></tr>`).join("");
  }

  // ---------- data ----------
  async function load(query, { fill = false } = {}) {
    const id = ++requestId;
    document.querySelectorAll(".card").forEach((c) => c.classList.add("updating"));
    try {
      const r = await fetch(`/api/selector?${query}`);
      const d = await r.json();
      if (id !== requestId) return null;
      if (!r.ok) throw new Error(d.error || r.statusText);
      if (fill) fillForm(d.scenario);
      render(d);
      const theme = new URLSearchParams(location.search).get("theme");
      history.replaceState(null, "", `${location.pathname}?${query}${theme ? `&theme=${theme}` : ""}`);
      return d;
    } catch (e) {
      toast({ kind: "bad", title: "Could not score this scenario", text: String(e.message || e), timeout: 6000 });
      return null;
    } finally {
      if (id === requestId) document.querySelectorAll(".card").forEach((c) => c.classList.remove("updating"));
    }
  }

  function loadPreset(i) {
    $("preset").value = String(i);
    presetName = $("preset").selectedOptions[0].textContent;
    return load(`preset=${i}`, { fill: true });
  }

  function onEdit() {
    $("cost-value").textContent = $("cost").value;
    renderWeightLabels();
    if ($("preset").value !== "custom") $("preset").value = "custom";
    load(formQuery().toString());
  }

  let timer = null;
  const debounced = () => { clearTimeout(timer); timer = setTimeout(onEdit, 80); };

  $("preset").addEventListener("change", () => {
    if ($("preset").value !== "custom") loadPreset($("preset").value);
    else onEdit();
  });
  ["data_rate", "coverage", "mobility", "ownership", "no_terrestrial"].forEach((f) => $(f).addEventListener("change", onEdit));
  ["battery_years", "cost"].forEach((f) => $(f).addEventListener("input", debounced));
  document.querySelectorAll(".weight input").forEach((el) => el.addEventListener("input", debounced));
  $("reset-weights").addEventListener("click", () => {
    AXES.forEach((a) => { $(`w_${a}`).value = 1; });
    onEdit();
  });
  $("calc").addEventListener("click", async () => {
    const b = $("msg_bytes").value, s = $("interval_s").value;
    if (b === "" || s === "") {
      toast({ kind: "bad", title: "Enter both values", text: "Message size in bytes and seconds between messages.", timeout: 5000 });
      return;
    }
    $("preset").value = "custom";
    const d = await load(formQuery({ data_rate: null, msg_bytes: b, interval_s: s }).toString());
    if (d) {
      $("data_rate").value = d.scenario.data_rate;
      const bps = (Number(b) * 8) / Number(s);
      toast({ kind: "ok", title: `Data rate level ${d.scenario.data_rate}`, text: `${b} B every ${s} s = ${bps < 1 ? bps.toPrecision(2) : fmtNum(bps, 0)} bit/s on average.`, timeout: 5000 });
    }
  });

  // Broker pill: same as the LPWAN page (this page itself needs no broker).
  async function pollBroker() {
    try { brokerPill((await (await fetch("/api/state")).json()).broker); }
    catch (e) { brokerPill(null); }
  }
  pollBroker();
  setInterval(pollBroker, 5000);

  // Initial state from the URL, so a view can be shared or screenshotted.
  const params = new URLSearchParams(location.search);
  params.delete("theme");
  if (params.has("coverage")) {
    $("preset").value = "custom";
    load(params.toString(), { fill: true });
  } else {
    loadPreset(params.has("preset") ? params.get("preset") : 0);
  }

  // ---------- auto tour (optional, off by default) ----------
  // Steps through the built-in scenarios with default weights; the caption names the winner
  // and whether it matches the Unit 4 answer.
  const presetCount = $("preset").options.length - 1; // last option is "Custom scenario"
  MP.tour({
    key: "selector",
    count: presetCount,
    run: async (i) => {
      const d = await loadPreset(i);
      if (!d) return null;
      const top = d.results[0];
      const verdict = d.scenario.expected
        ? (d.match ? ' <span class="badge ok">MATCHES UNIT 4</span>' : ' <span class="badge warn">DIFFERS FROM UNIT 4</span>')
        : ' <span class="faint">(new case, no Unit 4 answer)</span>';
      return `${escapeHtml(presetName)} &rarr; <strong>${escapeHtml(top.tech)}</strong> (${fmtNum(top.score, 1)})${verdict}`;
    },
  });
})();
