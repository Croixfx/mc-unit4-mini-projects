"""Tests for the optional web dashboard: bridge logic (no broker needed) and Flask routes."""

from datetime import datetime, timedelta

import pytest

import app as dashboard
import config
import link_budget_compare as lbc
from bridge import EventHub, MqttBridge

T0 = datetime(2026, 12, 1, 12, 0, 0)


@pytest.fixture
def bridge():
    return MqttBridge(EventHub())


def send(bridge, topic, payload, retained=False, seconds=0):
    return bridge.handle_message(topic, payload.encode(), 1, retained, now=T0 + timedelta(seconds=seconds))


# --- bridge ---------------------------------------------------------------------

def test_live_readings_build_history_and_stats(bridge):
    for i, v in enumerate(["70.0", "80.0", "90.0"]):
        send(bridge, config.TEMPERATURE_TOPIC, v, seconds=5 * i)
    s = bridge.snapshot()
    assert [p["value"] for p in s["history"]] == [70.0, 80.0, 90.0]
    assert s["stats"] == {"count": 3, "min": 70.0, "max": 90.0, "avg": 80.0}
    assert s["latest"]["value"] == 90.0 and s["latest"]["retained"] is False
    assert s["steps"]["step8"] is True


def test_threshold_alert_only_above_threshold(bridge):
    send(bridge, config.TEMPERATURE_TOPIC, "90.0")      # equal: no alert (strictly above)
    send(bridge, config.TEMPERATURE_TOPIC, "93.5")
    s = bridge.snapshot()
    assert s["alerts_total"] == 1
    assert "93.5" in s["alerts"][0]["title"]


def test_alert_on_other_line_via_wildcard(bridge):
    send(bridge, "factory/line2/temperature", "95.0")
    s = bridge.snapshot()
    assert s["alerts_total"] == 1
    assert s["history"] == []          # only line 3 feeds the chart


def test_retained_replay_is_shown_but_not_double_counted(bridge):
    send(bridge, config.TEMPERATURE_TOPIC, "75.0")
    send(bridge, config.TEMPERATURE_TOPIC, "75.0", retained=True, seconds=1)
    s = bridge.snapshot()
    assert s["stats"]["count"] == 1
    assert s["latest"]["retained"] is True
    assert s["steps"]["step9"] is True
    assert s["events"][0]["retained"] is True


def test_retained_redelivery_does_not_refresh_last_live_time(bridge):
    send(bridge, config.TEMPERATURE_TOPIC, "75.0", seconds=0)
    send(bridge, config.TEMPERATURE_TOPIC, "75.0", retained=True, seconds=60)
    assert bridge.snapshot()["last_live_time"] == (T0).isoformat(timespec="milliseconds")


def test_retained_first_value_seeds_history(bridge):
    send(bridge, config.TEMPERATURE_TOPIC, "88.0", retained=True)
    s = bridge.snapshot()
    assert s["stats"]["count"] == 1 and s["history"][0]["retained"] is True
    assert s["alerts_total"] == 0      # retained values never raise alerts
    assert s["steps"]["step8"] is False


def test_live_offline_is_lwt_with_notice(bridge):
    send(bridge, config.STATUS_TOPIC, "online")
    update = send(bridge, config.STATUS_TOPIC, "offline", seconds=10)
    assert update["notices"][0]["kind"] == "lwt"
    s = update["state"]
    assert s["status"]["value"] == "offline" and s["steps"]["step10"] is True
    assert s["alerts"][0]["level"] == "critical"


def test_retained_offline_restores_status_without_toast(bridge):
    update = send(bridge, config.STATUS_TOPIC, "offline", retained=True)
    assert update["notices"] == []
    assert update["state"]["status"]["retained"] is True
    assert update["state"]["steps"]["step10"] is False


def test_back_online_notice(bridge):
    send(bridge, config.STATUS_TOPIC, "offline")
    update = send(bridge, config.STATUS_TOPIC, "online", seconds=5)
    assert update["notices"][0]["kind"] == "online"


def test_non_numeric_temperature_is_logged_not_parsed(bridge):
    send(bridge, config.TEMPERATURE_TOPIC, "n/a")
    s = bridge.snapshot()
    assert s["messages"] == 1 and s["latest"] is None


def test_history_capped_at_60(bridge):
    for i in range(75):
        send(bridge, config.TEMPERATURE_TOPIC, "70.0", seconds=i)
    assert len(bridge.snapshot()["history"]) == 60


def test_each_bridge_gets_a_unique_client_id():
    # Same ID on two dashboards = broker session takeover, each kicking the other off.
    a, b = MqttBridge(EventHub()), MqttBridge(EventHub())
    assert a.client_id != b.client_id and a.client_id.startswith("web-dashboard-")


def test_hub_delivers_sse_to_subscribers():
    hub = EventHub()
    q = hub.subscribe()
    MqttBridge(hub).handle_message(config.TEMPERATURE_TOPIC, b"71.0", 1, False)
    msg = q.get_nowait()
    assert msg.startswith("event: state\ndata: ") and msg.endswith("\n\n")


# --- Flask --------------------------------------------------------------------------

@pytest.fixture
def client():
    return dashboard.create_app(start_mqtt=False).test_client()


def test_pages_render(client):
    for url in ("/", "/lpwan"):
        r = client.get(url)
        assert r.status_code == 200
        text = r.data.decode()
        assert "Group 3 · UR-CST Mobile Communications · Mini Project 4.1" in text
        assert "Lucide Pascale ISINGIZWE MPUHWE" in text and "Group Leader" in text
        assert text.count('class="team-name"') == 8


def test_chart_js_is_vendored(client):
    r = client.get("/static/vendor/chart.umd.js")
    assert r.status_code == 200 and b"Chart.js v4" in r.data[:200]


def test_api_lpwan_matches_part_b_script(client):
    d = client.get("/api/lpwan?n=3.5&redcap=1").get_json()
    expected = {r.tech.name: r for r in lbc.compare(include_redcap=True)}
    assert [t["name"] for t in d["technologies"]] == list(expected)
    for t in d["technologies"]:
        assert t["margin_db"] == pytest.approx(expected[t["name"]].margin_db)
        assert t["years"] == pytest.approx(expected[t["name"]].years)
        assert len(t["axes"]) == 6
    assert d["recommended"] == ["LoRaWAN SF12"]


def test_api_lpwan_exponent_changes_margin_not_battery(client):
    a = client.get("/api/lpwan?n=2.5").get_json()["technologies"][0]
    b = client.get("/api/lpwan?n=4.0").get_json()["technologies"][0]
    assert a["margin_db"] - b["margin_db"] == pytest.approx(15 * 0.90309, abs=0.01)  # 10*1.5*log10(8)
    assert a["years"] == b["years"]


@pytest.mark.parametrize("query", ["n=abc", "n=9", "n=1.0"])
def test_api_lpwan_rejects_bad_exponent(client, query):
    assert client.get(f"/api/lpwan?{query}").status_code == 400


def test_api_state_and_resubscribe_without_broker(client):
    s = client.get("/api/state").get_json()
    assert s["broker"]["connected"] is False
    assert client.post("/api/resubscribe").get_json() == {"requested": False}


def test_events_stream_starts_with_snapshot(client):
    r = client.get("/events")
    assert r.mimetype == "text/event-stream"
    first = next(r.response)
    text = first.decode() if isinstance(first, bytes) else first
    assert "event: state" in text and '"initial":true' in text
    r.close()
