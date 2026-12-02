"""Mini Project 4.3 tests.

Unit tests drive Aggregator.handle() directly (no broker). The end-to-end test runs the
real scripts against a broker and is opt-in, like test_integration_mqtt.py: it runs only
when RUN_MQTT_INTEGRATION=1.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import common
from aggregator import Aggregator
from common import config

MP43 = Path(__file__).resolve().parent.parent / "mp4_3_dashboard"


# --- Unit tests: aggregation and per-topic alerting ------------------------------------

@pytest.fixture
def agg(tmp_path):
    a = Aggregator(tmp_path / "readings.csv")
    yield a
    a._csv_file.close()


def test_thresholds_differ_per_measurement():
    assert common.THRESHOLDS["temperature"] != common.THRESHOLDS["vibration"]


def test_alert_on_crossing_and_clear_independently_per_topic(agg, capsys):
    agg.handle("plant1/lineA/temperature", "95.0", False)   # crosses 90 -> ALERT
    agg.handle("plant1/lineA/temperature", "96.0", False)   # still above -> no repeat
    agg.handle("plant1/lineA/vibration", "5.0", False)      # below 7.1 -> nothing
    agg.handle("plant1/lineA/vibration", "7.5", False)      # crosses 7.1 -> ALERT
    agg.handle("plant1/lineA/temperature", "80.0", False)   # back below -> CLEAR
    out = capsys.readouterr().out
    assert out.count("ALERT  plant1/lineA/temperature") == 1
    assert out.count("ALERT  plant1/lineA/vibration = 7.5 > 7.1") == 1
    assert "CLEAR  plant1/lineA/temperature = 80.0" in out
    assert agg.in_alert == {"plant1/lineA/vibration"}


def test_new_topic_is_discovered_and_summarised(agg, capsys):
    agg.handle("plant1/lineB/humidity", "50", False)
    agg.handle("plant1/lineC/pressure", "1.2", False)       # no threshold: logged, not alerted
    out = capsys.readouterr().out
    assert "NEW TOPIC discovered: plant1/lineB/humidity" in out
    assert "NEW TOPIC discovered: plant1/lineC/pressure" in out
    summary = "\n".join(agg.summary_lines())
    assert "plant1/lineB/humidity" in summary and "plant1/lineC/pressure" in summary


def test_status_and_bad_payloads_do_not_crash(agg, capsys):
    agg.handle("plant1/lineA/temperature/status", "offline", True)
    agg.handle("plant1/lineA/temperature", "not-a-number", False)
    agg.handle("plant1/lineA/temperature", "", True)          # retained-clear message
    out = capsys.readouterr().out
    assert "STATUS plant1/lineA/temperature/status -> OFFLINE [RETAINED]" in out
    assert "non-numeric payload" in out
    assert agg.latest == {}


def test_every_message_is_stored_in_csv(agg, tmp_path):
    agg.handle("plant1/lineA/temperature", "71.5", False)
    agg.handle("plant1/lineA/temperature/status", "online", True)
    agg._csv_file.flush()
    rows = (tmp_path / "readings.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "timestamp,topic,payload,retained"
    assert rows[1].endswith(",plant1/lineA/temperature,71.5,0")
    assert rows[2].endswith(",plant1/lineA/temperature/status,online,1")


# --- End-to-end against a real broker ---------------------------------------------------

integration = pytest.mark.skipif(os.environ.get("RUN_MQTT_INTEGRATION") != "1",
                                 reason="set RUN_MQTT_INTEGRATION=1 to run against a real broker")

TEMP_A = "plant1/lineA/temperature"
VIB_A = "plant1/lineA/vibration"
HUM_B = "plant1/lineB/humidity"


def wait_for(predicate, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.1)
    return False


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


@integration
def test_wildcard_retained_lwt_and_new_topic_end_to_end(tmp_path):
    env = dict(os.environ, MQTT_LOG_DIR=str(tmp_path))
    procs = []

    def start(script, *args):
        p = subprocess.Popen([sys.executable, str(MP43 / script), *args], env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(p)
        return p

    # Clean retained state for the topics used here.
    c = config.make_client("mp43-test-cleaner")
    c.connect(config.BROKER_HOST, config.BROKER_PORT)
    c.loop_start()
    for t in (TEMP_A, common.status_topic(TEMP_A), VIB_A, HUM_B):
        c.publish(t, b"", qos=1, retain=True).wait_for_publish(5)
    c.disconnect()
    c.loop_stop()

    agg_log, late_log = tmp_path / "aggregator.log", tmp_path / "late_subscriber.log"
    try:
        start("aggregator.py", "--summary-s", "2")
        assert wait_for(lambda: "subscribed to plant1/#" in read(agg_log))

        # Temperature always above 90 (alerts), with LWT and retained readings.
        temp = start("sensor.py", TEMP_A, "--min", "91", "--max", "95", "--interval", "0.3",
                     "--lwt", "--retain")
        start("sensor.py", VIB_A, "--min", "7.2", "--max", "8", "--interval", "0.3")
        assert wait_for(lambda: f"NEW TOPIC discovered: {TEMP_A}" in read(agg_log))
        assert wait_for(lambda: f"NEW TOPIC discovered: {VIB_A}" in read(agg_log))
        assert wait_for(lambda: f"ALERT  {TEMP_A}" in read(agg_log))
        assert wait_for(lambda: f"ALERT  {VIB_A}" in read(agg_log))
        assert f"STATUS {common.status_topic(TEMP_A)} -> ONLINE" in read(agg_log)

        # A topic that did not exist when the aggregator started: no code change.
        start("sensor.py", HUM_B, "--min", "40", "--max", "60", "--interval", "0.3", "--count", "3")
        assert wait_for(lambda: f"NEW TOPIC discovered: {HUM_B}" in read(agg_log))

        # Late subscriber: retained temperature + status arrive at once, flagged retained.
        late = start("late_subscriber.py", "--seconds", "1")
        late.wait(timeout=15)
        log = read(late_log)
        assert f"[RETAINED] {TEMP_A} = " in log
        assert f"[RETAINED] {common.status_topic(TEMP_A)} = online" in log
        assert f"[RETAINED] {VIB_A}" not in log        # vibration is not retained

        # Hard kill: the broker publishes the LWT.
        temp.kill()
        assert wait_for(lambda: f"STATUS {common.status_topic(TEMP_A)} -> OFFLINE" in read(agg_log),
                        timeout=20)
        assert wait_for(lambda: "---- summary" in read(agg_log))
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
                p.wait()
