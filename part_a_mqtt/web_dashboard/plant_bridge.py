"""MQTT -> browser bridge for the Mini Project 4.3 Plant Monitor page.

One paho-mqtt client subscribes ONCE to plant1/# (like mp4_3_dashboard/aggregator.py)
and keeps, per topic: the latest value, a short history, a reading count and an alert
state. Sensor status topics (<topic>/status) are tracked separately. Every change is
pushed to the open Plant Monitor tabs through its own EventHub (Server-Sent Events).

Thresholds, topic layout and helpers come from mp4_3_dashboard/common.py, so this page
and the command-line aggregator always apply the same rules:
- ALERT when a topic's value crosses above its threshold, CLEAR when it drops back;
- a topic first seen while the system is already running is flagged NEW: it was picked
  up by the existing wildcard subscription with no code change.

Like the 4.1 bridge it only subscribes; it publishes nothing.
"""

from __future__ import annotations

import time
import threading
import uuid
from collections import deque
from datetime import datetime

import paho.mqtt.client as mqtt

import common  # mp4_3_dashboard/common.py (thresholds, topic helpers, config)
from bridge import EventHub, _iso
from common import config

SUBSCRIPTION = common.AGGREGATOR_SUBSCRIPTION      # plant1/#
UNITS = {"temperature": "°C", "vibration": "mm/s", "humidity": "%RH"}
# A topic whose first LIVE reading arrives this long after the plant's first live reading
# appeared while the plant was running (the "new sensor" case of the brief). Retained
# replays are ignored here: they are old values, not a sensor joining.
NEW_TOPIC_GRACE_S = 8.0


class PlantBridge:
    def __init__(self, hub: EventHub, host: str = config.BROKER_HOST,
                 port: int = config.BROKER_PORT, client_id: str | None = None,
                 history_size: int = 40, max_events: int = 100, max_alerts: int = 50,
                 thresholds: dict | None = None) -> None:
        self.hub = hub
        self.client_id = client_id or f"web-plant-{uuid.uuid4().hex[:8]}"
        self.host, self.port = host, port
        self.thresholds = thresholds or common.THRESHOLDS
        self.history_size = history_size
        self._lock = threading.RLock()
        self._client: mqtt.Client | None = None
        self._last_resubscribe = 0.0

        self._seq = 0
        self._connected = False
        self._connected_since: str | None = None
        self._first_live: datetime | None = None
        self._messages = 0
        self._retained_seen = 0
        self._topics: dict[str, dict] = {}
        self._statuses: dict[str, dict] = {}
        self._alerts: deque[dict] = deque(maxlen=max_alerts)
        self._alerts_total = 0
        self._events: deque[dict] = deque(maxlen=max_events)

    # --- MQTT lifecycle (same pattern as bridge.MqttBridge) ----------------------------------

    def start(self) -> None:
        client = config.make_client(self.client_id)
        client.on_connect = self._on_connect
        client.on_disconnect = lambda *a: self._set_connected(False)
        client.on_message = lambda c, u, m: self.handle_message(
            m.topic, m.payload, m.qos, bool(m.retain))
        client.reconnect_delay_set(min_delay=1, max_delay=5)
        client.connect_async(self.host, self.port, keepalive=config.KEEPALIVE_S)
        client.loop_start()
        self._client = client

    def stop(self) -> None:
        if self._client is not None:
            self._client.disconnect()
            self._client.loop_stop()

    def request_retained(self, min_interval_s: float = 2.0) -> bool:
        """Subscribe again: the broker re-sends every retained plant1/# message, so the
        page behaves like the late subscriber of the brief. Rate-limited across tabs."""
        now = time.monotonic()
        with self._lock:
            if not self._connected or self._client is None:
                return False
            if now - self._last_resubscribe < min_interval_s:
                return False
            self._last_resubscribe = now
        self._client.subscribe(SUBSCRIPTION, qos=common.QOS)
        return True

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            self._set_connected(False)
            return
        client.subscribe(SUBSCRIPTION, qos=common.QOS)
        self._set_connected(True)

    def _set_connected(self, connected: bool) -> None:
        with self._lock:
            if connected != self._connected:
                self._connected = connected
                self._connected_since = _iso(datetime.now())
            state = self._snapshot_locked()
        self.hub.publish("plant", {"state": state, "event": None, "notices": []})

    # --- Message handling (pure logic, unit-tested) ------------------------------------------

    def handle_message(self, topic: str, payload: bytes, qos: int, retained: bool,
                       now: datetime | None = None) -> dict:
        text = payload.decode("utf-8", errors="replace").strip()
        now = now or datetime.now()
        stamp = _iso(now)
        notices: list[dict] = []

        with self._lock:
            if text == "":
                # An empty retained message deletes what the broker kept for this topic. For a
                # status topic, forget the status too, so the card matches what a newly
                # joining subscriber would see. Readings stay on the chart (they did happen).
                forgot = (common.is_status(topic) and
                          self._statuses.pop(topic.rsplit("/", 1)[0], None) is not None)
                update = {"state": self._snapshot_locked(), "event": None, "notices": []}
                if not forgot:
                    return update
        if text == "":
            self.hub.publish("plant", update)
            return update

        with self._lock:
            self._seq += 1
            self._messages += 1
            if retained:
                self._retained_seen += 1
            event = {"seq": self._seq, "time": stamp, "topic": topic, "payload": text,
                     "qos": qos, "retained": retained}
            self._events.appendleft(event)

            if common.is_status(topic):
                self._handle_status(topic, text.lower(), stamp, retained, notices)
            else:
                self._handle_reading(topic, text, now, stamp, retained, notices)

            update = {"state": self._snapshot_locked(), "event": event, "notices": notices}
        self.hub.publish("plant", update)
        return update

    def _handle_status(self, topic: str, value: str, stamp: str, retained: bool,
                       notices: list[dict]) -> None:
        sensor = topic.rsplit("/", 1)[0]
        previous = self._statuses.get(sensor, {}).get("value")
        self._statuses[sensor] = {"value": value, "time": stamp, "retained": retained}
        if retained:
            return
        if value == config.STATUS_OFFLINE and previous != config.STATUS_OFFLINE:
            # The sensor's own clean shutdown also says "offline"; a hard kill makes the
            # broker publish the same text as the Last Will. Subscribers cannot tell the
            # two apart, so the wording covers both.
            self._add_alert("critical", f"{sensor} OFFLINE",
                            "status -> offline (Last Will if the sensor died)", sensor, stamp)
            notices.append({"kind": "offline", "topic": sensor, "time": stamp})
        elif value == config.STATUS_ONLINE and previous == config.STATUS_OFFLINE:
            notices.append({"kind": "online", "topic": sensor, "time": stamp})

    def _handle_reading(self, topic: str, text: str, now: datetime, stamp: str,
                        retained: bool, notices: list[dict]) -> None:
        try:
            value = float(text)
        except ValueError:
            return                                # logged in the event table, not charted
        if not retained and self._first_live is None:
            self._first_live = now
        t = self._topics.get(topic)
        if t is None:
            late = (not retained and
                    (now - self._first_live).total_seconds() >= NEW_TOPIC_GRACE_S)
            meas = common.measurement(topic)
            t = self._topics[topic] = {
                "topic": topic, "measurement": meas, "line": topic.split("/")[1]
                if topic.count("/") >= 2 else "", "unit": UNITS.get(meas, ""),
                "threshold": self.thresholds.get(meas), "first_seen": stamp,
                "new": late, "count": 0, "latest": None, "alert": False,
                "history": deque(maxlen=self.history_size),
                "stats": {"min": None, "max": None, "sum": 0.0},
            }
            if late:
                notices.append({"kind": "new_topic", "topic": topic, "time": stamp})
        # A retained re-delivery of a value we already hold is shown, not counted twice.
        replay = retained and t["count"] > 0
        t["latest"] = {"value": value, "time": stamp, "retained": retained}
        if not replay:
            t["count"] += 1
            t["history"].append({"time": stamp, "value": value, "retained": retained})
            s = t["stats"]
            s["sum"] += value
            s["min"] = value if s["min"] is None else min(s["min"], value)
            s["max"] = value if s["max"] is None else max(s["max"], value)

        limit = t["threshold"]
        if limit is None or retained:            # retained values never change alert state
            return
        unit = f" {t['unit']}" if t["unit"] else ""
        if value > limit and not t["alert"]:
            t["alert"] = True
            self._add_alert("high", f"{topic} = {value:g}{unit}",
                            f"ALERT: above the {limit:g}{unit} threshold", topic, stamp)
            notices.append({"kind": "alert", "topic": topic, "value": value, "time": stamp})
        elif value <= limit and t["alert"]:
            t["alert"] = False
            self._add_alert("clear", f"{topic} = {value:g}{unit}",
                            f"CLEAR: back at or below {limit:g}{unit}", topic, stamp)

    def _add_alert(self, level: str, title: str, detail: str, topic: str, stamp: str) -> None:
        self._alerts_total += 1
        self._alerts.appendleft({"id": self._alerts_total, "level": level, "title": title,
                                 "detail": detail, "topic": topic, "time": stamp})

    # --- Snapshot ------------------------------------------------------------------------------

    def snapshot(self) -> dict:
        with self._lock:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict:
        topics = []
        for name in sorted(self._topics):
            t = self._topics[name]
            s = t["stats"]
            status = self._statuses.get(name)
            topics.append({
                **{k: v for k, v in t.items() if k not in ("history", "stats")},
                "history": list(t["history"]),
                "stats": {"min": s["min"], "max": s["max"],
                          "avg": s["sum"] / t["count"] if t["count"] else None},
                "status": status,
            })
        sensors_with_status = len(self._statuses)
        online = sum(1 for s in self._statuses.values() if s["value"] == config.STATUS_ONLINE)
        return {
            "seq": self._seq,
            "server_time": _iso(datetime.now()),
            "broker": {"connected": self._connected, "host": self.host, "port": self.port,
                       "since": self._connected_since, "subscription": SUBSCRIPTION},
            "thresholds": self.thresholds,
            "units": UNITS,
            "topics": topics,
            "statuses": {k: dict(v) for k, v in self._statuses.items()},
            "sensors": {"with_status": sensors_with_status, "online": online},
            "messages": self._messages,
            "retained_seen": self._retained_seen,
            "active_alerts": sum(1 for t in self._topics.values() if t["alert"]),
            "alerts_total": self._alerts_total,
            "alerts": list(self._alerts),
            "events": list(self._events),
        }
