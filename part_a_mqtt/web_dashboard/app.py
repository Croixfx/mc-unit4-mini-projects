"""Web dashboard for Mini Project 4.1 (optional extra, not one of the required scripts).

    python part_a_mqtt/web_dashboard/app.py          ->  http://localhost:5000

Page 1  /          Live Monitor        (4.1 Part A, procedure steps 8-10)
Page 2  /lpwan     LPWAN Comparison    (4.1 Part B, steps 11-14, Lab Tasks 5 and 6)
Page 3  /selector  Technology Selector (Mini Project 4.2)
Page 4  /plant     Plant Monitor       (Mini Project 4.3, subscribes to plant1/#)

Data sources (nothing is duplicated):
- MQTT topics, QoS, threshold, broker: part_a_mqtt/config.py
- Link budget and battery maths:      part_b_link_budget/link_budget_compare.py
- Technology scores and rules:        mp4_2_selector/iot_selector.py
- 4.3 thresholds and topic helpers:   mp4_3_dashboard/common.py

Demo controls (Live Monitor and Plant Monitor): buttons that start, cleanly stop or
hard-kill the project's own sensor scripts (demo_control.py). Only requests from this
computer may use them.

Works offline: Chart.js is vendored in static/vendor, no external fonts or CDNs.
"""

from __future__ import annotations

import argparse
import atexit
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART_A = HERE.parent
ROOT = PART_A.parent
for path in (HERE, PART_A, ROOT / "part_b_link_budget", ROOT / "mp4_2_selector",
             ROOT / "mp4_3_dashboard"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import queue  # noqa: E402

from flask import Flask, Response, jsonify, render_template, request, stream_with_context  # noqa: E402

import config  # noqa: E402
import iot_selector as sel  # noqa: E402
import link_budget_compare as lbc  # noqa: E402
from bridge import SUBSCRIPTION as FACTORY_SUBSCRIPTION, EventHub, MqttBridge, format_sse  # noqa: E402
from demo_control import SPECS as DEMO_SPECS, DemoControl  # noqa: E402
from late_subscribers import LateSubscribers  # noqa: E402
from plant_bridge import SUBSCRIPTION as PLANT_SUBSCRIPTION, PlantBridge, common  # noqa: E402

# Footer. Names and roles only (no registration numbers in this public repo).
GROUP = "Group 3"
COURSE_LINE = "Group 3 · UR-CST Mobile Communications · {project}"
# Which mini project each page belongs to (header, tab title and footer).
PAGE_PROJECT = {"live": "Mini Project 4.1", "lpwan": "Mini Project 4.1",
                "selector": "Mini Project 4.2", "plant": "Mini Project 4.3"}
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


# ---- Mini Project 4.2 -------------------------------------------------------------------

# Same colour per technology as the LPWAN page; BLE/Zigbee gets the fifth palette slot.
SELECTOR_COLOURS = {"NB-IoT": lbc.COLOURS["NB-IoT"], "LTE-M": lbc.COLOURS["LTE-M (CE-B)"],
                    "LoRaWAN": lbc.COLOURS["LoRaWAN SF12"], "5G RedCap": lbc.COLOURS["5G RedCap"],
                    "BLE/Zigbee": "#8e5bd6"}
SELECTOR_LABELS = {
    "data_rate": ["0: a few bytes a day", "1: small readings every few minutes",
                  "2: < 100 bit/s (frequent GPS)", "3: < 10 kbit/s (bursty telemetry)",
                  "4: < 1 Mbit/s (images, audio)", "5: >= 1 Mbit/s (video)"],
    "coverage": {"deep_indoor": "Deep indoor (basements)", "wide_area": "Wide area (national)",
                 "long_range_rural": "Long range, rural", "short_range": "Short range (one site)"},
    "mobility": {"stationary": "Stationary", "local": "Local (moves on one site)",
                 "wide_area": "Wide area (city / country)", "global": "Global (crosses borders)"},
    "ownership": {"carrier": "Operator network", "self": "Own network", "either": "No preference"},
    "axes": {"data_rate": "Data rate", "coverage": "Coverage", "battery": "Battery",
             "mobility": "Mobility", "ownership": "Ownership", "cost": "Cost"},
}
WEIGHT_MAX = 5.0


def scenario_dict(s: "sel.Scenario") -> dict:
    return {"name": s.name, "data_rate": s.data_rate, "coverage": s.coverage,
            "battery_years": s.battery_years, "mobility": s.mobility, "ownership": s.ownership,
            "cost_sensitivity": s.cost_sensitivity, "no_terrestrial_legs": s.no_terrestrial_legs,
            "weights": dict(s.weights), "expected": s.expected}


def scenario_from_args(args) -> "sel.Scenario":
    """A Scenario from query parameters (raises ValueError with a readable message)."""
    if "preset" in args:
        try:
            return sel.SCENARIOS[int(args["preset"])]
        except (ValueError, IndexError):
            raise ValueError(f"preset must be 0-{len(sel.SCENARIOS) - 1}") from None
    if "data_rate" in args:
        data_rate = int(args["data_rate"])
    elif "msg_bytes" in args and "interval_s" in args:
        data_rate = sel.data_rate_level(float(args["msg_bytes"]), float(args["interval_s"]))
    else:
        raise ValueError("give data_rate, or msg_bytes with interval_s")
    weights = {}
    for axis in sel.AXES:
        if f"w_{axis}" in args:
            w = float(args[f"w_{axis}"])
            if not 0 <= w <= WEIGHT_MAX:
                raise ValueError(f"weights must be between 0 and {WEIGHT_MAX:g}")
            weights[axis] = w
    battery = float(args.get("battery_years", 0))
    if not 0 <= battery <= 30:
        raise ValueError("battery_years must be between 0 and 30")
    return sel.Scenario(
        name=(args.get("name") or "Custom scenario")[:80], data_rate=data_rate,
        coverage=args.get("coverage", ""), battery_years=battery,
        mobility=args.get("mobility", ""), ownership=args.get("ownership", "either"),
        cost_sensitivity=int(args.get("cost", 3)),
        no_terrestrial_legs=args.get("no_terrestrial", "0").lower() in ("1", "true", "on"),
        weights=weights)


def selector_payload(s: "sel.Scenario") -> dict:
    """4.2 ranking as JSON, computed by iot_selector.score() (single source of truth)."""
    results = sel.score(s)
    top = results[0].tech
    match = None
    if s.expected:
        match = top in s.expected or top.split("/")[0] in s.expected
    return {
        "scenario": scenario_dict(s),
        "battery_level": sel.battery_level(s.battery_years),
        "results": [{"rank": i, "tech": r.tech, "score": r.score, "axis": r.axis,
                     "rules": r.rules, "why": r.why,
                     # the justification without the rule text (the page shows rules as chips)
                     "summary": sel.justify(r.axis, []), "owner": sel.OWNER[r.tech],
                     "colour": SELECTOR_COLOURS[r.tech]} for i, r in enumerate(results, 1)],
        "match": match,
        "axes": sel.AXES,
    }


def create_app(start_mqtt: bool = True) -> Flask:
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config["JSON_SORT_KEYS"] = False

    hub = EventHub()
    bridge = MqttBridge(hub)
    app.extensions["bridge"] = bridge
    app.extensions["hub"] = hub
    # Mini Project 4.3: a second, independent subscriber (plant1/#) with its own stream.
    plant_hub = EventHub()
    plant = PlantBridge(plant_hub)
    app.extensions["plant"] = plant
    app.extensions["plant_hub"] = plant_hub
    if start_mqtt:
        bridge.start()
        plant.start()
    demo = DemoControl(ROOT, broker=(config.BROKER_HOST, config.BROKER_PORT))
    app.extensions["demo"] = demo
    atexit.register(demo.shutdown)
    late = LateSubscribers(config.BROKER_HOST, config.BROKER_PORT)
    app.extensions["late"] = late

    @app.context_processor
    def inject_globals():
        page = request.endpoint or ""
        page = {"plant_page": "plant"}.get(page, page)
        project = PAGE_PROJECT.get(page, "Mini Projects 4.1-4.3")
        return {"team": TEAM, "group": GROUP, "project": project,
                "course_line": COURSE_LINE.format(project=project),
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

    def sse(event_hub: EventHub, event: str, snapshot: dict, on_open) -> Response:
        q = event_hub.subscribe()
        initial = format_sse(event, {"state": snapshot, "event": None,
                                     "notices": [], "initial": True})
        # A new page acts as a late-joining subscriber: ask the broker to re-send the
        # retained messages (they arrive flagged as retained).
        on_open()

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
                event_hub.unsubscribe(q)

        return Response(stream(), mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/events")
    def events():
        return sse(hub, "state", bridge.snapshot(), bridge.request_retained)

    # ---- Mini Project 4.2 ------------------------------------------------------------

    @app.get("/selector")
    def selector():
        return render_template("selector.html", page="selector",
                               presets=[s.name for s in sel.SCENARIOS],
                               labels=SELECTOR_LABELS, axes=sel.AXES, weight_max=WEIGHT_MAX)

    @app.get("/api/selector")
    def api_selector():
        try:
            return jsonify(selector_payload(scenario_from_args(request.args)))
        except (ValueError, TypeError) as e:
            return jsonify({"error": str(e)}), 400

    # ---- Mini Project 4.3 ------------------------------------------------------------

    @app.get("/plant")
    def plant_page():
        return render_template("plant.html", page="plant", thresholds=plant.thresholds,
                               units=plant.snapshot()["units"])

    @app.get("/api/plant/state")
    def api_plant_state():
        return jsonify(plant.snapshot())

    @app.post("/api/plant/resubscribe")
    def api_plant_resubscribe():
        return jsonify({"requested": plant.request_retained(min_interval_s=0.5)})

    @app.get("/plant/events")
    def plant_events():
        return sse(plant_hub, "plant", plant.snapshot(), plant.request_retained)

    # ---- Demo controls (4.1 publisher, 4.3 plant sensors) -------------------------------

    LOCAL = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}

    def local_only():
        # Starting and killing processes is for the presenter's own laptop only, even when
        # the dashboard is served to other devices with --host 0.0.0.0.
        if request.remote_addr not in LOCAL:
            return jsonify({"error": "demo controls work only from the computer running "
                                     "the dashboard"}), 403
        return None

    @app.get("/api/demo")
    def api_demo():
        project = request.args.get("project")
        out = demo.status(project if project in ("4.1", "4.3") else None)
        out["enabled"] = request.remote_addr in LOCAL
        return jsonify(out)

    @app.post("/api/demo/<sid>/<action>")
    def api_demo_action(sid: str, action: str):
        denied = local_only()
        if denied:
            return denied
        if sid not in DEMO_SPECS or action not in ("start", "stop", "kill"):
            return jsonify({"error": "unknown sensor or action"}), 404
        try:
            if action == "start":
                result = demo.start(sid, request.get_json(silent=True) or {})
            else:
                result = getattr(demo, action)(sid)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        except RuntimeError as e:
            return jsonify({"error": str(e)}), 409
        return jsonify(result)

    # ---- 4.1 step 9: a brand-new subscriber on demand ----------------------------------

    def annotate_late(session: dict) -> dict:
        """Say when each retained value was really published, from the dashboard's own
        live history (the retained copy itself carries no timestamp)."""
        plant_view = session.get("project") == "4.3"
        snap = plant.snapshot() if plant_view else bridge.snapshot()
        for m in session["messages"]:
            if not m["retained"]:
                continue
            when = None
            payload = m["payload"].strip()
            if plant_view:
                if common.is_status(m["topic"]):
                    st = snap["statuses"].get(m["topic"].rsplit("/", 1)[0]) or {}
                    if not st.get("retained") and st.get("value") == payload.lower():
                        when = st.get("time")
                else:
                    t = next((t for t in snap["topics"] if t["topic"] == m["topic"]), None)
                    try:
                        value = float(payload)
                    except ValueError:
                        value = None
                    for h in reversed(t["history"] if t else []):
                        if not h["retained"] and h["value"] == value:
                            when = h["time"]
                            break
            elif m["topic"] == config.TEMPERATURE_TOPIC:
                for h in reversed(snap["history"]):
                    if not h["retained"] and f"{h['value']:.1f}" == payload:
                        when = h["time"]
                        break
            elif m["topic"] == config.STATUS_TOPIC:
                st = snap["status"] or {}
                if not st.get("retained") and st.get("value") == payload.lower():
                    when = st.get("time")
            if when and when < session["created"]:
                m["published"] = when
        return session

    LATE_TOPICS = {"4.1": FACTORY_SUBSCRIPTION, "4.3": PLANT_SUBSCRIPTION}

    @app.post("/api/late-subscriber")
    def api_late_start():
        denied = local_only()
        if denied:
            return denied
        project = (request.get_json(silent=True) or {}).get("project", "4.1")
        if project not in LATE_TOPICS:
            return jsonify({"error": "project must be 4.1 or 4.3"}), 400
        return jsonify(annotate_late(late.start(LATE_TOPICS[project], seconds=12, project=project)))

    @app.get("/api/late-subscriber/<int:n>")
    def api_late_get(n: int):
        session = late.get(n)
        if session is None:
            return jsonify({"error": "unknown subscriber"}), 404
        return jsonify(annotate_late(session))

    @app.post("/api/demo/clear-retained")
    def api_demo_clear_retained():
        denied = local_only()
        if denied:
            return denied
        project = (request.get_json(silent=True) or {}).get("project")

        def still_online(topic: str) -> bool:
            # Also covers sensors started from PowerShell, which this server did not start.
            if topic == config.STATUS_TOPIC:
                return (bridge.snapshot().get("status") or {}).get("value") == config.STATUS_ONLINE
            st = plant.snapshot()["statuses"].get(topic.rsplit("/", 1)[0]) or {}
            return st.get("value") == config.STATUS_ONLINE

        try:
            return jsonify(demo.clear_retained(project, still_online))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        except OSError as e:
            return jsonify({"error": f"broker not reachable: {e}"}), 503

    return app


def main() -> int:
    parser = argparse.ArgumentParser(description="Unit 4 web dashboard (Mini Projects 4.1-4.3)")
    parser.add_argument("--host", default="127.0.0.1", help="interface (default: %(default)s)")
    parser.add_argument("--port", type=int, default=5000, help="HTTP port (default: %(default)s)")
    args = parser.parse_args()
    app = create_app()
    print(f"Dashboard: http://localhost:{args.port}  (MQTT broker {config.BROKER_HOST}:"
          f"{config.BROKER_PORT}, subscribed to factory/# and plant1/#)\n"
          f"  4.1: /  and /lpwan   4.2: /selector   4.3: /plant   Ctrl+C to stop.", flush=True)
    app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
