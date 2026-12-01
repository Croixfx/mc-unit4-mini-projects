"""Shared settings and helpers for the Part A MQTT scripts.

Every value the brief fixes (topics, QoS, interval, threshold, client ID) lives here,
so the three scripts stay consistent. Broker host/port can be overridden with the
environment variables MQTT_HOST and MQTT_PORT (e.g. to use test.mosquitto.org).
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import TextIO

import paho.mqtt.client as mqtt

# --- Logs -------------------------------------------------------------------
# Each script appends its output to evidence/logs/<script>.log. MQTT_LOG_DIR
# overrides the folder (used for test runs, so they don't pollute the evidence).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = Path(os.environ.get("MQTT_LOG_DIR", PROJECT_ROOT / "evidence" / "logs"))

# --- Broker -----------------------------------------------------------------
BROKER_HOST = os.environ.get("MQTT_HOST", "localhost")
BROKER_PORT = int(os.environ.get("MQTT_PORT", "1883"))

# Keep-alive in seconds. The broker declares a client dead after 1.5 x keep-alive
# with no traffic, then publishes its LWT. 10 s keeps the LWT demo short (~15 s).
KEEPALIVE_S = 10

# --- Topics (Mini Project 4.1, procedure steps 3-7) -------------------------
TEMPERATURE_TOPIC = "factory/line3/temperature"
STATUS_TOPIC = "factory/line3/status"
ALERT_SUBSCRIPTION = "factory/+/temperature"  # single-level wildcard: any line
ALERT_STATUS_SUBSCRIPTION = "factory/+/status"  # so the alert service sees every LWT

# --- Messaging ----------------------------------------------------------------
QOS = 1  # default for every publish/subscribe in the brief
STATUS_ONLINE = "online"
STATUS_OFFLINE = "offline"

# --- Sensor simulation --------------------------------------------------------
SENSOR_CLIENT_ID = "line3-temp-sensor"
PUBLISH_INTERVAL_S = 5.0
TEMP_MIN = 60.0
TEMP_MAX = 95.0

# --- Lab Task 1: second sensor on the same line -------------------------------
HUMIDITY_TOPIC = "factory/line3/humidity"
HUMIDITY_CLIENT_ID = "line3-humidity-sensor"
HUMIDITY_MIN = 30.0   # %RH
HUMIDITY_MAX = 80.0
LINE3_SUBSCRIPTION = "factory/line3/+"  # every measurement (and status) of line 3

# --- Subscribers --------------------------------------------------------------
DASHBOARD_CLIENT_ID = "line3-dashboard"
ALERT_CLIENT_ID = "factory-alert-service"

# --- Alerting -----------------------------------------------------------------
ALERT_THRESHOLD = 90.0


def make_client(client_id: str) -> mqtt.Client:
    """Create a paho-mqtt 2.x client using the version-2 callback API.

    MQTT 3.1.1 with a clean session: the demo does not rely on persistent sessions,
    only on retained messages and the LWT.
    """
    return mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv311,
        clean_session=True,
    )


def timestamp() -> str:
    """Local time with milliseconds, used as the prefix of every log line."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


_log_file: TextIO | None = None


def open_log(name: str) -> Path:
    """Start appending this script's output to LOG_DIR/<name>.log.

    Appending (not overwriting) keeps every run in one file, e.g. both runs of a
    restarted dashboard, which is exactly the retained-message evidence.
    """
    global _log_file
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / f"{name}.log"
    _log_file = open(path, "a", encoding="utf-8", buffering=1)  # line-buffered
    _log_file.write(f"\n===== {name} started {timestamp()} =====\n")
    return path


def log(source: str, message: str, console: bool = True) -> None:
    """Write one timestamped line to the console and to the open log file.

    console=False writes to the log file only, for evidence lines that the brief
    does not want on screen (e.g. non-alert readings in the alert subscriber).
    """
    line = f"{timestamp()} [{source}] {message}"
    if console:
        print(line, flush=True)
    if _log_file is not None:
        _log_file.write(line + "\n")
