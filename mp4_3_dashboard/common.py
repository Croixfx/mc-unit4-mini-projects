"""Shared settings for Mini Project 4.3 (multi-sensor monitoring).

Reuses part_a_mqtt/config.py for the paho client factory, broker host/port
(MQTT_HOST / MQTT_PORT), timestamps and log files, so both mini projects behave the
same way. Logs and the CSV go to evidence/mp4_3/ (MQTT_LOG_DIR overrides, for tests).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "part_a_mqtt"))
import config  # noqa: E402  (re-exported: make_client, log, open_log, timestamp, BROKER_*)

config.LOG_DIR = Path(os.environ.get("MQTT_LOG_DIR", ROOT / "evidence" / "mp4_3"))

# Topic hierarchy: <plant>/<line>/<measurement>, and <plant>/<line>/<measurement>/status
# for each sensor's online/offline state (retained, with the LWT).
PLANT = "plant1"
AGGREGATOR_SUBSCRIPTION = f"{PLANT}/#"   # ONE wildcard: every line, measurement and status
QOS = 1
STATUS_SUFFIX = "status"

# Per-measurement thresholds (temperature and vibration differ, as the brief requires).
# A topic not listed here is still logged and summarised, just never alerted on.
THRESHOLDS = {
    "temperature": 90.0,   # degC
    "vibration": 7.1,      # mm/s RMS, ISO 10816 class I "unacceptable" boundary
    "humidity": 85.0,      # %RH
}


def status_topic(topic: str) -> str:
    return f"{topic}/{STATUS_SUFFIX}"


def is_status(topic: str) -> bool:
    return topic.rsplit("/", 1)[-1] == STATUS_SUFFIX


def measurement(topic: str) -> str:
    """'plant1/lineA/temperature' -> 'temperature'."""
    return topic.rsplit("/", 1)[-1]
