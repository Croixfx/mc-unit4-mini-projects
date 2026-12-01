"""Web dashboard for Mini Project 4.1 (optional extra, not one of the required scripts).

    python part_a_mqtt/web_dashboard/app.py          ->  http://localhost:5000

Page 1  /        Live Monitor     (Part A, procedure steps 8-10)
Page 2  /lpwan   LPWAN Comparison (Part B, steps 11-14, Lab Tasks 5 and 6)

Data sources (nothing is duplicated):
- MQTT topics, QoS, threshold, broker: part_a_mqtt/config.py
- Link budget and battery maths:      part_b_link_budget/link_budget_compare.py

Works offline: Chart.js is vendored in static/vendor, no external fonts or CDNs.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART_A = HERE.parent
ROOT = PART_A.parent
for path in (HERE, PART_A, ROOT / "part_b_link_budget"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import queue  # noqa: E402

from flask import Flask, Response, jsonify, render_template, request, stream_with_context  # noqa: E402

import config  # noqa: E402
import link_budget_compare as lbc  # noqa: E402
from bridge import EventHub, MqttBridge, format_sse  # noqa: E402

# Footer. Names and roles only (no registration numbers in this public repo).
GROUP = "Group 3"
COURSE_LINE = "Group 3 · UR-CST Mobile Communications · Mini Project 4.1"
TEAM = [
    ("Lucide Pascale ISINGIZWE MPUHWE", "Group Leader"),
    ("Fabrice NDAYISABA", "Technical Implementation Lead"),
    ("Jean de la Croix NIYONKURU", "Technical Implementation Lead"),
    ("Fortunee SHIMWAMUBYEYI", "Project presentation"),
    ("Lorraine MWIZA NDONGOZI", "Unit 4 presentation"),
    ("Moise HABIMANA", "Member"),
    ("Joseph MUGISHA", "Member"),
    ("Pacifique CYUZUZO", "Member"),
]

N_MIN, N_MAX = 2.0, 4.5          # accepted by the API
SLIDER_MIN, SLIDER_MAX = 2.5, 4.0  # offered by the UI (Lab Task 6 range)
KEEPALIVE_COMMENT_S = 15


def lpwan_payload(exponent: float, include_redcap: bool) -> dict:
    """Part B results as JSON, computed by link_budget_compare (single source of truth)."""
    results = lbc.compare(exponent=exponent, include_redcap=include_redcap)
    s, m = lbc.SCENARIO, lbc.MODEL
    techs = []
    for r in results:
        t = r.tech
        checks = lbc.requirement_checks(r)
        techs.append({
            "name": t.name, "colour": lbc.COLOURS.get(t.name, "#888888"),
            "tx_power_dbm": t.tx_power_dbm, "sensitivity_dbm": t.sensitivity_dbm,
            "mcl_db": r.mcl_db, "path_loss_db": r.path_loss_db, "margin_db": r.margin_db,
            "max_range_km": r.max_range_km,
            "active_current_ma": t.active_current_ma, "active_time_s": t.active_time_s,
            "sleep_current_ua": t.sleep_current_ua,
            "mah_per_cycle": r.mah_per_cycle, "mah_per_year": r.mah_per_year, "years": r.years,
            "infrastructure": t.infrastructure, "per_device_fee": t.per_device_fee,
            "checks": checks, "overall": all(checks.values()),
            "axes": lbc.decision_axes(r),
        })
    return {
        "scenario": {
            "devices": s.devices, "area_km2": s.area_km2, "payload_bytes": s.payload_bytes,
            "interval_min": s.report_interval_s / 60, "distance_km": s.max_distance_km,
            "battery_mah": s.battery_mah, "battery_v": s.battery_v,
            "target_years": s.target_years, "reports_per_year": s.cycles_per_year,
            "cellular_coverage_nearby": s.cellular_coverage_nearby,
            "avoid_per_device_fees": s.avoid_per_device_fees,
        },
        "model": {"pl_d0_db": m.pl_d0_db, "d0_km": m.d0_km, "exponent": exponent,
                  "baseline_exponent": m.exponent,
                  "path_loss_db": results[0].path_loss_db},
        "lora": {"airtime_ms": lbc.LORA_AIRTIME_S * 1000, "phy_payload": lbc.LORA_PHY_PAYLOAD,
                 "overhead_bytes": lbc.LORAWAN_OVERHEAD_BYTES,
                 "duty_cycle_pct": lbc.duty_cycle(lbc.LORA_AIRTIME_S, s.report_interval_s) * 100,
                 "duty_limit_pct": lbc.LORA_EU868_DUTY_LIMIT * 100},
        "axes": list(lbc.DECISION_AXES),
        "technologies": techs,
        "recommended": [t["name"] for t in techs if t["overall"]],
    }


def create_app(start_mqtt: bool = True) -> Flask:
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config["JSON_SORT_KEYS"] = False

    hub = EventHub()
    bridge = MqttBridge(hub)
    app.extensions["bridge"] = bridge
    app.extensions["hub"] = hub
    if start_mqtt:
        bridge.start()

    @app.context_processor
    def inject_globals():
        return {"team": TEAM, "group": GROUP, "course_line": COURSE_LINE,
                "broker": f"{config.BROKER_HOST}:{config.BROKER_PORT}"}

    @app.get("/")
    def live():
        return render_template("live.html", page="live",
                               threshold=config.ALERT_THRESHOLD,
                               temperature_topic=config.TEMPERATURE_TOPIC,
                               status_topic=config.STATUS_TOPIC)

    @app.get("/lpwan")
    def lpwan():
        return render_template("lpwan.html", page="lpwan",
                               slider_min=SLIDER_MIN, slider_max=SLIDER_MAX,
                               baseline_n=lbc.MODEL.exponent)

    @app.get("/api/state")
    def api_state():
        return jsonify(bridge.snapshot())

    @app.post("/api/resubscribe")
    def api_resubscribe():
        return jsonify({"requested": bridge.request_retained(min_interval_s=0.5)})

    @app.get("/api/lpwan")
    def api_lpwan():
        try:
            n = float(request.args.get("n", lbc.MODEL.exponent))
        except ValueError:
            return jsonify({"error": "n must be a number"}), 400
        if not N_MIN <= n <= N_MAX:
            return jsonify({"error": f"n must be between {N_MIN} and {N_MAX}"}), 400
        redcap = request.args.get("redcap", "0").lower() in ("1", "true", "yes", "on")
        return jsonify(lpwan_payload(n, redcap))

    @app.get("/events")
    def events():
        q = hub.subscribe()
        initial = format_sse("state", {"state": bridge.snapshot(), "event": None,
                                       "notices": [], "initial": True})
        # A new page acts as a late-joining subscriber: ask the broker to re-send the
        # retained temperature and status (they arrive flagged as retained).
        bridge.request_retained()

        @stream_with_context
        def stream():
            try:
                yield "retry: 2000\n\n" + initial
                while True:
                    try:
                        yield q.get(timeout=KEEPALIVE_COMMENT_S)
                    except queue.Empty:
                        yield ": keep-alive\n\n"
            finally:
                hub.unsubscribe(q)

        return Response(stream(), mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


def main() -> int:
    parser = argparse.ArgumentParser(description="Mini Project 4.1 web dashboard")
    parser.add_argument("--host", default="127.0.0.1", help="interface (default: %(default)s)")
    parser.add_argument("--port", type=int, default=5000, help="HTTP port (default: %(default)s)")
    args = parser.parse_args()
    app = create_app()
    print(f"Dashboard: http://localhost:{args.port}  (MQTT broker {config.BROKER_HOST}:"
          f"{config.BROKER_PORT}, subscribed to factory/#). Ctrl+C to stop.", flush=True)
    app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
