/* New subscriber (4.1 step 9, and the same on the 4.3 Plant Monitor): each click connects a
   brand-new MQTT client on the server and lists what the broker sends it, with the time since
   it started connecting. Topics with a retained message arrive within milliseconds; topics
   without one make the new client wait for the sensor's next reading. */
(function () {
  "use strict";
  const { escapeHtml, fmtTime, toast } = window.MP;
  const btn = document.getElementById("late-connect");
  const list = document.getElementById("late-sessions");
  if (!btn || !list) return;
  const project = document.getElementById("late-sub").dataset.project || "4.1";
  const short = (topic) => topic.replace(/^(plant1|factory)\//, "");

  const fmtMs = (ms) => (ms < 1000 ? `+${ms} ms` : `+${(ms / 1000).toFixed(1)} s`);
  const ago = (fromIso, toIso) => {
    const s = (new Date(toIso) - new Date(fromIso)) / 1000;
    return s < 90 ? `${s.toFixed(1)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;
  };

  // Topics whose first message to this client was live: nothing was retained for them.
  function waited(s) {
    const seen = new Set(), out = [];
    s.messages.forEach((m) => {
      if (seen.has(m.topic)) return;
      seen.add(m.topic);
      if (!m.retained) out.push(m);
    });
    return out;
  }

  function summary(s) {
    const ret = s.messages.filter((m) => m.retained);
    if (s.state === "error") return `<p class="late-summary"><span class="badge bad">ERROR</span> ${escapeHtml(s.error)}</p>`;
    if (s.state !== "done") return "";
    if (!s.messages.length) return `<p class="late-summary">Nothing arrived in ${s.seconds} s: nothing is retained and no sensor published. Are the sensors running?</p>`;
    const slow = waited(s);
    const slowTxt = slow.length
      ? ` <strong>Had to wait</strong> (nothing retained): ${slow.map((m) => `${escapeHtml(short(m.topic))} ${fmtMs(m.after_ms)}`).join(", ")}, until the sensor next published.`
      : "";
    if (ret.length) {
      const fast = [...new Set(ret.map((m) => short(m.topic)))];
      return `<p class="late-summary"><strong>Got at once</strong> (retained, within ${Math.max(...ret.map((m) => m.after_ms))} ms of connecting): ` +
        `${fast.map(escapeHtml).join(", ")}, the broker's stored copies, published before this client existed.${slowTxt}</p>`;
    }
    return `<p class="late-summary"><strong>No retained messages</strong>: the broker kept nothing for <code>${escapeHtml(s.topic)}</code>, so a new subscriber starts empty.${slowTxt}</p>`;
  }

  function render(s, el) {
    const firstLive = new Set(waited(s));
    const left = s.state === "listening" && s.subscribed
      ? Math.max(0, Math.ceil(s.seconds - (Date.now() - new Date(s.subscribed)) / 1000)) : null;
    const state = s.state === "listening" ? `<span class="badge info">LISTENING</span> <span class="faint">${left} s left</span>`
      : s.state === "connecting" ? `<span class="badge neutral">CONNECTING</span>`
      : s.state === "done" ? `<span class="badge neutral">DISCONNECTED</span>` : `<span class="badge bad">ERROR</span>`;
    const rows = s.messages.map((m) => `
      <span class="ms">${fmtMs(m.after_ms)}</span>
      <span>${m.retained ? '<span class="badge info">RETAINED</span>' : '<span class="badge ok">LIVE</span>'}</span>
      <code class="tcol">${escapeHtml(m.topic)}</code>
      <span class="payload">${escapeHtml(m.payload)}</span>
      <span class="note faint">${m.retained
        ? (m.published ? `published ${fmtTime(m.published)}, ${ago(m.published, s.subscribed || s.created)} before this client existed` : "published before this client existed")
        : firstLive.has(m) ? "nothing retained for this topic: it had to wait for this reading" : "published just now"}</span>`).join("");
    el.innerHTML = `
      <div class="late-head"><code>${escapeHtml(s.client_id)}</code>
        <span class="faint">new client, subscribed to <code>${escapeHtml(s.topic)}</code>${s.subscribed ? ` at ${fmtTime(s.subscribed)}` : ""}</span>${state}</div>
      ${rows ? `<div class="late-rows">${rows}</div>` : (s.state === "listening" ? '<p class="faint late-summary">Waiting for messages...</p>' : "")}
      ${summary(s)}`;
  }

  async function follow(s) {
    list.querySelector(".late-empty")?.remove();
    list.querySelectorAll(".late-session").forEach((e) => e.classList.add("old"));
    const el = document.createElement("div");
    el.className = "late-session";
    list.prepend(el);
    while (list.querySelectorAll(".late-session").length > 3) list.lastElementChild.remove();
    render(s, el);
    while (s.state === "connecting" || s.state === "listening") {
      await new Promise((r) => setTimeout(r, 300));
      try { s = await (await fetch(`/api/late-subscriber/${s.id}`)).json(); } catch (e) { break; }
      render(s, el);
    }
    btn.disabled = false;
  }

  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      const r = await fetch("/api/late-subscriber", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project }) });
      const s = await r.json();
      if (!r.ok) throw new Error(s.error || r.statusText);
      follow(s);
    } catch (e) {
      btn.disabled = false;
      toast({ kind: "bad", title: "Could not connect a subscriber", text: String(e.message || e), timeout: 6000 });
    }
  });
})();
