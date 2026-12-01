"""End-to-end test of the three Part A scripts against a real broker.

Opt-in: runs only when RUN_MQTT_INTEGRATION=1 (set in CI, where a throwaway Mosquitto is
installed), so a local `pytest` never publishes to someone's demo broker. The broker is
MQTT_HOST/MQTT_PORT (default localhost:1883).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import config

pytestmark = pytest.mark.skipif(os.environ.get("RUN_MQTT_INTEGRATION") != "1",
                                reason="set RUN_MQTT_INTEGRATION=1 to run against a real broker")

PART_A = Path(__file__).resolve().parent.parent / "part_a_mqtt"


def wait_for(predicate, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.1)
    return False


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


@pytest.fixture
def demo(tmp_path):
    env = dict(os.environ, MQTT_LOG_DIR=str(tmp_path))
    procs = []

    def start(script, *args):
        p = subprocess.Popen([sys.executable, str(PART_A / script), *args], env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(p)
        return p

    # Start from an empty retained store, as run_demo.ps1 -ClearRetained does.
    c = config.make_client("integration-cleaner")
    c.connect(config.BROKER_HOST, config.BROKER_PORT)
    c.loop_start()
    for topic in (config.TEMPERATURE_TOPIC, config.STATUS_TOPIC):
        c.publish(topic, b"", qos=1, retain=True).wait_for_publish(5)
    c.disconnect()
    c.loop_stop()

    yield start, tmp_path
    for p in procs:
        if p.poll() is None:
            p.kill()
            p.wait()


def test_fan_out_retained_and_last_will(demo):
    start, logs = demo
    dash_log, alert_log = logs / "dashboard_subscriber.log", logs / "alert_subscriber.log"
    pub_log = logs / "sensor_publisher.log"

    start("dashboard_subscriber.py")
    start("alert_subscriber.py")
    assert wait_for(lambda: "subscribed" in read(dash_log) and "subscribed" in read(alert_log))

    # Step 8: one publisher, three readings, clean exit -> both subscribers get all three.
    pub = start("sensor_publisher.py", "--count", "3", "--interval", "0.3")
    pub.wait(timeout=20)
    assert wait_for(lambda: read(dash_log).count("[LIVE]     TEMPERATURE") == 3)
    assert wait_for(lambda: len([l for l in read(alert_log).splitlines()
                                 if "factory/line3/temperature =" in l]) == 3)
    assert "STATUS      OFFLINE" not in read(dash_log)          # clean disconnect: no LWT

    # Step 9: a late subscriber gets the retained reading and status at once.
    late = start("dashboard_subscriber.py")
    assert wait_for(lambda: read(dash_log).count("[RETAINED]") >= 2)
    late.kill()

    # Step 10: hard kill -> broker publishes the LWT to both subscribers.
    pub = start("sensor_publisher.py", "--interval", "0.3")
    assert wait_for(lambda: read(pub_log).count(" published ") >= 6)   # 3 earlier + new ones
    pub.kill()
    assert wait_for(lambda: "STATUS      OFFLINE" in read(dash_log), timeout=20)
    assert wait_for(lambda: "sensor OFFLINE" in read(alert_log), timeout=20)
