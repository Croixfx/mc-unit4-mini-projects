/* Shared helpers: theme, toasts, broker pill, Chart.js theming and small plugins. */
(function () {
  "use strict";

  const root = document.documentElement;
  const cssVar = (name) => getComputedStyle(root).getPropertyValue(name).trim();

  // ---------- theme ----------
  const themeListeners = [];
  function setTheme(theme) {
    root.setAttribute("data-theme", theme);
    try { localStorage.setItem("mp41-theme", theme); } catch (e) { /* storage may be blocked */ }
    applyChartDefaults();
    themeListeners.forEach((fn) => fn(theme));
  }
  document.getElementById("theme-toggle").addEventListener("click", () => {
    setTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark");
  });

  // ---------- formatting ----------
  const pad = (n) => String(n).padStart(2, "0");
  function fmtTime(iso) {
    if (!iso) return "-";
    const d = new Date(iso);
    return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }
  function fmtNum(v, digits = 1) {
    return v === null || v === undefined || Number.isNaN(v) ? "--" : Number(v).toFixed(digits);
  }
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // ---------- toasts ----------
  function toast({ kind = "ok", title, text, timeout = 9000 }) {
    const box = document.getElementById("toasts");
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.setAttribute("role", kind === "bad" ? "alert" : "status");
    el.innerHTML = `<span class="t-icon" aria-hidden="true">${kind === "bad" ? "!" : "&#10003;"}</span>
      <div><div class="t-title">${escapeHtml(title)}</div><div class="t-text">${escapeHtml(text || "")}</div></div>
      <button type="button" aria-label="Dismiss">&times;</button>`;
    const close = () => { el.classList.add("leaving"); setTimeout(() => el.remove(), 250); };
    el.querySelector("button").addEventListener("click", close);
    box.prepend(el);
    if (timeout) setTimeout(close, timeout);
  }

  // ---------- broker pill ----------
  function setPill(state, label, detail) {
    const pill = document.getElementById("broker-pill");
    pill.classList.remove("ok", "bad");
    if (state) pill.classList.add(state);
    pill.querySelector(".pill-label").textContent = label;
    if (detail !== undefined) pill.querySelector(".pill-detail").textContent = detail;
  }
  function brokerPill(broker) {
    if (!broker) return setPill("bad", "Server unreachable");
    const where = `${broker.host}:${broker.port}`;
    if (broker.connected) setPill("ok", "Broker connected", where);
    else setPill("bad", "Broker disconnected", where);
  }

  // ---------- Chart.js ----------
  function applyChartDefaults() {
    if (!window.Chart) return;
    Chart.defaults.font.family = cssVar("--font");
    Chart.defaults.font.size = 12;
    Chart.defaults.color = cssVar("--text-2");
    Chart.defaults.borderColor = cssVar("--grid");
    Chart.defaults.plugins.tooltip.backgroundColor = cssVar("--text");
    Chart.defaults.plugins.tooltip.titleColor = cssVar("--surface");
    Chart.defaults.plugins.tooltip.bodyColor = cssVar("--surface");
    Chart.defaults.plugins.tooltip.padding = 10;
    Chart.defaults.plugins.tooltip.cornerRadius = 8;
    Chart.defaults.animation.duration = 350;
  }
  applyChartDefaults();

  // Value label at the end of each horizontal bar (text in text colour, never the series colour).
  const valueLabels = {
    id: "valueLabels",
    afterDatasetsDraw(chart, args, opts) {
      const { ctx } = chart;
      const fmt = opts.format || ((v) => v);
      ctx.save();
      ctx.font = `600 12px ${cssVar("--font")}`;
      ctx.fillStyle = cssVar("--text");
      ctx.textBaseline = "middle";
      chart.getDatasetMeta(0).data.forEach((bar, i) => {
        const v = chart.data.datasets[0].data[i];
        ctx.textAlign = v < 0 ? "right" : "left";
        ctx.fillText(fmt(v), bar.x + (v < 0 ? -6 : 6), bar.y);
      });
      ctx.restore();
    },
  };

  // Vertical reference line (e.g. 5-year target) on a horizontal bar chart.
  const targetLine = {
    id: "targetLine",
    afterDatasetsDraw(chart, args, opts) {
      if (opts.value === undefined) return;
      const { ctx, chartArea, scales } = chart;
      const x = scales.x.getPixelForValue(opts.value);
      ctx.save();
      ctx.strokeStyle = cssVar("--text");
      ctx.lineWidth = 1.5;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(x, chartArea.top);
      ctx.lineTo(x, chartArea.bottom);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.font = `600 11.5px ${cssVar("--font")}`;
      ctx.fillStyle = cssVar("--text");
      // Label sits above the plot area (reserved by layout.padding.top), never on a bar.
      ctx.textAlign = "left";
      ctx.textBaseline = "bottom";
      ctx.fillText(opts.label || "", x + 5, chartArea.top - 3);
      ctx.restore();
    },
  };

  window.MP = { cssVar, fmtTime, fmtNum, escapeHtml, toast, setPill, brokerPill,
    onTheme: (fn) => themeListeners.push(fn), plugins: { valueLabels, targetLine } };
})();
