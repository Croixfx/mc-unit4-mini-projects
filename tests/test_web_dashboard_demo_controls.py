"""Demo controls (start / clean stop / hard kill from the web page). No broker needed:
the process tests run a dummy script instead of a sensor."""

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "part_a_mqtt" / "web_dashboard"
for p in (DASH, ROOT / "part_a_mqtt"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import app as dashboard  # noqa: E402
import demo_control  # noqa: E402
from demo_control import SPECS, DemoControl, Spec  # noqa: E402


@pytest.fixture
def client():
    return dashboard.create_app(start_mqtt=False).test_client()


def test_specs_match_the_powershell_demos():
    assert SPECS["a_temp"].topic == "plant1/lineA/temperature"
    assert SPECS["a_temp"].options == {"interval": 10, "lwt": True, "retain": True}
    assert SPECS["b_hum"].topic == "plant1/lineB/humidity"
    assert SPECS["line3"].script == "part_a_mqtt/sensor_publisher.py"


def test_command_only_adds_known_flags(tmp_path):
    dc = DemoControl(ROOT, python="py", log_dir=tmp_path)
    cmd = dc.command(SPECS["a_vib"], dc.clean_options(SPECS["a_vib"], {"lwt": "on", "retain": False, "evil": "x"}))
    assert cmd[:3] == ["py", "-u", "-c"]
    assert cmd[4].endswith("sensor.py")
    assert "--lwt" in cmd and "--retain" not in cmd and "x" not in cmd
    cmd = dc.command(SPECS["line3"], dc.clean_options(SPECS["line3"], {"qos": "2", "retain_first_only": True}))
    assert cmd[-3:] == ["--qos", "2", "--retain-first-only"]


def test_web_sensors_report_every_10_s_by_default(tmp_path):
    dc = DemoControl(ROOT, python="py", log_dir=tmp_path)
    for spec in SPECS.values():
        cmd = dc.command(spec, dc.clean_options(spec, {}))
        assert cmd[cmd.index("--interval") + 1] == "10"
    cmd = dc.command(SPECS["a_vib"], dc.clean_options(SPECS["a_vib"], {"interval": "30"}))
    assert cmd[cmd.index("--interval") + 1] == "30"
    with pytest.raises(ValueError):
        dc.clean_options(SPECS["a_vib"], {"interval": 1})


def test_bad_qos_is_rejected():
    with pytest.raises(ValueError):
        DemoControl.clean_options(SPECS["line3"], {"qos": 5})


def test_retained_topics_per_project():
    dc = DemoControl(ROOT)
    assert dc.retained_topics("4.1") == ["factory/line3/status", "factory/line3/temperature"]
    t43 = dc.retained_topics("4.3")
    assert "plant1/lineA/temperature/status" in t43 and len(t43) == 8


def test_status_lists_each_project(client):
    d = client.get("/api/demo?project=4.3").get_json()
    assert d["enabled"] is True
    assert [s["id"] for s in d["sensors"]] == ["a_temp", "a_vib", "b_temp", "b_hum"]
    assert all(s["state"] == "stopped" for s in d["sensors"])
    assert "evidence" not in d["log_dir"]
    assert [s["id"] for s in client.get("/api/demo?project=4.1").get_json()["sensors"]] == ["line3"]


def test_controls_refuse_other_computers(client):
    env = {"REMOTE_ADDR": "192.168.1.50"}
    assert client.post("/api/demo/a_temp/start", environ_base=env).status_code == 403
    assert client.post("/api/demo/clear-retained", json={"project": "4.3"}, environ_base=env).status_code == 403
    assert client.get("/api/demo", environ_base=env).get_json()["enabled"] is False


def test_unknown_sensor_action_and_bad_input(client):
    assert client.post("/api/demo/nope/start").status_code == 404
    assert client.post("/api/demo/a_temp/explode").status_code == 404
    assert client.post("/api/demo/line3/start", json={"qos": 9}).status_code == 400
    assert client.post("/api/demo/a_temp/stop").status_code == 409   # not running
    assert client.post("/api/demo/clear-retained", json={"project": "9.9"}).status_code == 400


def test_pages_show_the_controls(client):
    for path, project in (("/", "4.1"), ("/plant", "4.3")):
        html = client.get(path).get_data(as_text=True)
        assert f'data-project="{project}"' in html and "js/demo_controls.js" in html


# ---- real processes, with a dummy script in place of a sensor ---------------------------

DUMMY = """
import sys, time
out = sys.argv[1]
open(out, "w").write("started")
try:
    while True:
        time.sleep(0.1)
except KeyboardInterrupt:
    open(out, "w").write("clean")
"""


@pytest.fixture
def dummy(tmp_path, monkeypatch):
    script = tmp_path / "dummy.py"
    script.write_text(DUMMY)
    marker = tmp_path / "marker.txt"
    spec = Spec("dummy", "4.3", "dummy", "test/dummy", str(script), (str(marker),), {})
    monkeypatch.setitem(demo_control.SPECS, "dummy", spec)
    dc = DemoControl(tmp_path, python=sys.executable, log_dir=tmp_path / "logs")
    yield dc, marker
    dc.shutdown()


def _wait(pred, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.1)
    return False


def test_clean_stop_raises_keyboardinterrupt(dummy):
    dc, marker = dummy
    assert dc.start("dummy")["state"] == "running"
    assert _wait(lambda: marker.exists() and marker.read_text() == "started")
    with pytest.raises(RuntimeError):
        dc.start("dummy")                      # already running
    dc.stop("dummy")
    assert _wait(lambda: dc.status()["sensors"][-1]["state"] == "stopped")
    assert marker.read_text() == "clean"
    assert "cleanly" in dc.status_of("dummy")["last_exit"]["how"]


def test_clean_stop_does_not_wait_for_a_long_sleep(tmp_path, monkeypatch):
    script = tmp_path / "sleepy.py"
    script.write_text(DUMMY.replace("time.sleep(0.1)", "time.sleep(30)"))
    marker = tmp_path / "marker.txt"
    monkeypatch.setitem(demo_control.SPECS, "sleepy",
                        Spec("sleepy", "4.3", "sleepy", "test/sleepy", str(script), (str(marker),), {}))
    dc = DemoControl(tmp_path, python=sys.executable, log_dir=tmp_path / "logs")
    try:
        dc.start("sleepy")
        assert _wait(lambda: marker.exists())
        t0 = time.time()
        dc.stop("sleepy")
        assert _wait(lambda: dc.status()["sensors"][-1]["state"] == "stopped", timeout=8)
        assert time.time() - t0 < 5 and marker.read_text() == "clean"
    finally:
        dc.shutdown()


def test_kill_gives_no_clean_shutdown(dummy):
    dc, marker = dummy
    dc.start("dummy")
    assert _wait(lambda: marker.exists() and marker.read_text() == "started")
    dc.kill("dummy")
    assert _wait(lambda: dc.status()["sensors"][-1]["state"] == "stopped")
    assert marker.read_text() == "started"     # the except-branch never ran
    assert "killed" in dc.status_of("dummy")["last_exit"]["how"]


# ---- Clear retained must not strand a running sensor without a status ------------------

def test_clear_retained_keeps_the_status_of_online_sensors(monkeypatch, tmp_path):
    import paho.mqtt.publish as publish
    sent = []
    monkeypatch.setattr(publish, "multiple", lambda msgs, **kw: sent.extend(m["topic"] for m in msgs))
    dc = DemoControl(ROOT, log_dir=tmp_path)
    monkeypatch.setattr(dc, "running_status_topics", lambda: {"plant1/lineA/temperature/status"})
    online_elsewhere = {"plant1/lineB/temperature/status"}       # e.g. started from PowerShell
    out = dc.clear_retained("4.3", lambda t: t in online_elsewhere)
    assert sorted(out["kept"]) == ["plant1/lineA/temperature/status", "plant1/lineB/temperature/status"]
    assert "plant1/lineA/temperature" in out["cleared"]               # readings are cleared
    assert "plant1/lineA/vibration/status" in out["cleared"]
    assert set(sent) == set(out["cleared"])
    assert not set(sent) & set(out["kept"])


def test_deleted_retained_status_is_forgotten_by_both_pages():
    from bridge import EventHub, MqttBridge
    from plant_bridge import PlantBridge
    live = MqttBridge(EventHub())
    live.handle_message("factory/line3/status", b"online", 1, True)
    assert live.snapshot()["status"]["value"] == "online"
    live.handle_message("factory/line3/status", b"", 1, False)    # Clear retained
    assert live.snapshot()["status"] is None

    plant = PlantBridge(EventHub())
    plant.handle_message("plant1/lineA/temperature", b"80", 1, False)
    plant.handle_message("plant1/lineA/temperature/status", b"online", 1, False)
    assert "plant1/lineA/temperature" in plant.snapshot()["statuses"]
    plant.handle_message("plant1/lineA/temperature/status", b"", 1, False)
    assert "plant1/lineA/temperature" not in plant.snapshot()["statuses"]
    assert plant.snapshot()["topics"][0]["count"] == 1               # readings stay
