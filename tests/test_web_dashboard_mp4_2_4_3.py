"""Tests for the 4.2 (Tech Selector) and 4.3 (Plant Monitor) pages of the web dashboard.

The plant bridge is tested without a broker (handle_message with injected times), and
the selector API is checked against iot_selector.score() so the page and the command-line
tool can never disagree.
"""

from datetime import datetime, timedelta

import pytest

import app as dashboard
import common
import iot_selector as sel
from bridge import EventHub
from plant_bridge import NEW_TOPIC_GRACE_S, PlantBridge

T0 = datetime(2026, 12, 2, 13, 45, 0)
TEMP_A = "plant1/lineA/temperature"
VIB_A = "plant1/lineA/vibration"
HUM_B = "plant1/lineB/humidity"


@pytest.fixture
def plant():
    return PlantBridge(EventHub())


def send(bridge, topic, payload, retained=False, seconds=0.0):
    return bridge.handle_message(topic, payload.encode(), 1, retained,
                                 now=T0 + timedelta(seconds=seconds))


def topic(state, name):
    return next(t for t in state["topics"] if t["topic"] == name)


# --- plant bridge -------------------------------------------------------------------------

def test_every_topic_arrives_through_one_wildcard(plant):
    send(plant, TEMP_A, "71.0")
    send(plant, VIB_A, "3.2", seconds=1)
    send(plant, "plant1/lineB/temperature", "65.0", seconds=2)
    s = plant.snapshot()
    assert s["broker"]["subscription"] == "plant1/#"
    assert [t["topic"] for t in s["topics"]] == sorted([TEMP_A, VIB_A, "plant1/lineB/temperature"])
    assert topic(s, VIB_A)["unit"] == "mm/s" and topic(s, TEMP_A)["line"] == "lineA"


def test_topic_joining_later_is_flagged_new(plant):
    send(plant, TEMP_A, "71.0")
    early = send(plant, VIB_A, "3.0", seconds=1)
    late = send(plant, HUM_B, "60.0", seconds=NEW_TOPIC_GRACE_S + 12)
    assert early["notices"] == []
    assert late["notices"] == [{"kind": "new_topic", "topic": HUM_B, "time": late["event"]["time"]}]
    s = late["state"]
    assert topic(s, HUM_B)["new"] is True and topic(s, VIB_A)["new"] is False


def test_leftover_retained_values_do_not_make_sensors_look_new(plant):
    # Dashboard starts and receives last run's retained value; the sensors start later.
    send(plant, TEMP_A, "88.0", retained=True)
    send(plant, VIB_A, "3.0", seconds=60)
    send(plant, TEMP_A, "71.0", seconds=61)
    s = plant.snapshot()
    assert not any(t["new"] for t in s["topics"])


def test_thresholds_differ_per_measurement(plant):
    send(plant, TEMP_A, "8.0")        # far below 90 degC
    send(plant, VIB_A, "8.0")         # above 7.1 mm/s
    s = plant.snapshot()
    assert topic(s, TEMP_A)["alert"] is False and topic(s, VIB_A)["alert"] is True
    assert topic(s, VIB_A)["threshold"] == common.THRESHOLDS["vibration"]
    assert s["active_alerts"] == 1


def test_alert_fires_once_then_clears(plant):
    send(plant, TEMP_A, "91.0")
    send(plant, TEMP_A, "93.0", seconds=3)   # still above: no second ALERT
    send(plant, TEMP_A, "80.0", seconds=6)   # back below: CLEAR
    s = plant.snapshot()
    assert [a["level"] for a in s["alerts"]] == ["clear", "high"]
    assert topic(s, TEMP_A)["alert"] is False and s["active_alerts"] == 0


def test_retained_reading_is_shown_not_counted_and_never_alerts(plant):
    send(plant, TEMP_A, "95.0", retained=True)
    s = plant.snapshot()
    t = topic(s, TEMP_A)
    assert t["latest"]["retained"] is True and t["count"] == 1
    assert t["alert"] is False and s["alerts_total"] == 0
    send(plant, TEMP_A, "95.0", retained=True, seconds=20)   # re-subscribe replay
    assert topic(plant.snapshot(), TEMP_A)["count"] == 1
    assert plant.snapshot()["retained_seen"] == 2


def test_status_topic_attaches_to_its_sensor_and_offline_alerts(plant):
    send(plant, TEMP_A + "/status", "online", retained=True)
    send(plant, TEMP_A, "70.0", seconds=1)
    update = send(plant, TEMP_A + "/status", "offline", seconds=20)
    assert update["notices"][0] == {"kind": "offline", "topic": TEMP_A, "time": update["event"]["time"]}
    s = update["state"]
    assert topic(s, TEMP_A)["status"]["value"] == "offline"
    assert s["sensors"] == {"with_status": 1, "online": 0}
    assert s["alerts"][0]["level"] == "critical"
    # status messages never become readings or cards of their own
    assert [t["topic"] for t in s["topics"]] == [TEMP_A]


def test_retained_offline_restores_without_alert(plant):
    update = send(plant, TEMP_A + "/status", "offline", retained=True)
    assert update["notices"] == [] and update["state"]["alerts_total"] == 0


def test_non_numeric_and_empty_payloads_are_safe(plant):
    send(plant, TEMP_A, "n/a")
    send(plant, TEMP_A, "", retained=True)   # how a retained message is cleared
    s = plant.snapshot()
    assert s["topics"] == [] and s["messages"] == 1


def test_history_capped(plant):
    for i in range(60):
        send(plant, TEMP_A, "70.0", seconds=i)
    t = topic(plant.snapshot(), TEMP_A)
    assert len(t["history"]) == 40 and t["count"] == 60


def test_plant_hub_gets_its_own_event_name():
    hub = EventHub()
    q = hub.subscribe()
    PlantBridge(hub).handle_message(TEMP_A, b"71.0", 1, False)
    assert q.get_nowait().startswith("event: plant\n")


# --- Flask routes -------------------------------------------------------------------------

@pytest.fixture
def client():
    return dashboard.create_app(start_mqtt=False).test_client()


@pytest.mark.parametrize("url, project", [("/", "4.1"), ("/lpwan", "4.1"),
                                          ("/selector", "4.2"), ("/plant", "4.3")])
def test_every_page_renders_with_its_project_and_all_tabs(client, url, project):
    text = client.get(url).data.decode()
    assert f"Group 3 · UR-CST Mobile Communications · Mini Project {project}" in text
    for href in ('href="/"', 'href="/lpwan"', 'href="/selector"', 'href="/plant"'):
        assert href in text
    assert text.count('aria-current="page"') == 1
    assert text.count('class="team-name"') == 8


@pytest.mark.parametrize("i", range(len(sel.SCENARIOS)))
def test_api_selector_presets_match_cli_scores(client, i):
    d = client.get(f"/api/selector?preset={i}").get_json()
    expected = sel.score(sel.SCENARIOS[i])
    assert [(r["tech"], r["score"]) for r in d["results"]] == [(r.tech, r.score) for r in expected]
    assert d["scenario"]["name"] == sel.SCENARIOS[i].name


def test_api_selector_unit4_scenarios_all_match(client):
    for i, s in enumerate(sel.SCENARIOS):
        d = client.get(f"/api/selector?preset={i}").get_json()
        assert d["match"] is (None if not s.expected else True), s.name


def test_api_selector_custom_from_message_size(client):
    q = ("msg_bytes=12&interval_s=1800&coverage=long_range_rural&battery_years=5"
         "&mobility=stationary&ownership=self&cost=4")
    d = client.get(f"/api/selector?{q}").get_json()
    assert d["scenario"]["data_rate"] == sel.data_rate_level(12, 1800)
    assert d["results"][0]["tech"] == "LoRaWAN" and d["match"] is None


def test_api_selector_weights_change_the_ranking(client):
    base = ("data_rate=2&coverage=short_range&battery_years=0&mobility=wide_area"
            "&ownership=either&cost=3")
    plain = client.get(f"/api/selector?{base}").get_json()
    mobile = client.get(f"/api/selector?{base}&w_mobility=4").get_json()
    assert plain["results"][0]["tech"] == "BLE/Zigbee"
    assert mobile["results"][0]["tech"] == "LTE-M"


@pytest.mark.parametrize("query", [
    "preset=99", "preset=x", "coverage=short_range&battery_years=1&mobility=stationary",
    "data_rate=9&coverage=short_range&battery_years=1&mobility=stationary",
    "data_rate=1&coverage=moon&battery_years=1&mobility=stationary",
    "data_rate=1&coverage=short_range&battery_years=1&mobility=stationary&w_cost=99",
    "data_rate=1&coverage=short_range&battery_years=abc&mobility=stationary",
])
def test_api_selector_rejects_bad_input(client, query):
    r = client.get(f"/api/selector?{query}")
    assert r.status_code == 400 and "error" in r.get_json()


def test_api_plant_state_and_resubscribe_without_broker(client):
    s = client.get("/api/plant/state").get_json()
    assert s["broker"]["connected"] is False and s["topics"] == []
    assert client.post("/api/plant/resubscribe").get_json() == {"requested": False}


def test_plant_events_stream_starts_with_snapshot(client):
    r = client.get("/plant/events")
    assert r.mimetype == "text/event-stream"
    first = next(r.response)
    text = first.decode() if isinstance(first, bytes) else first
    assert "event: plant" in text and '"initial":true' in text
    r.close()


@pytest.mark.parametrize("path", ["/lpwan", "/selector"])
def test_calculator_pages_offer_the_auto_tour(client, path):
    html = client.get(path).get_data(as_text=True)
    assert 'id="tour"' in html
    assert "js/tour.js" in html
    assert client.get("/static/js/tour.js").status_code == 200
