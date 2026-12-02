"""MQTT -> browser bridge for the web dashboard.

One paho-mqtt client subscribes to factory/# and keeps a small in-memory state
(latest reading, last 60 readings, statistics, alerts, event log). Every change is
pushed to all open browser tabs through an EventHub, which the Flask /events route
streams as Server-Sent Events.

The bridge is a plain MQTT subscriber, like dashboard_subscriber.py and
alert_subscriber.py: it publishes nothing and does not change their behaviour.
Topics, QoS, threshold and broker come from part_a_mqtt/config.py.
"""

from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from collections import deque
from datetime import datetime

import paho.mqtt.client as mqtt

import config

SUBSCRIPTION = "factory/#"


class EventHub:
    """Fan-out of server-sent events to every connected browser tab."""

    def __init__(self, max_queue: int = 200) -> None:
        self._clients: set[queue.Queue] = set()
        self._lock = threading.Lock()
        self._max_queue = max_queue

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=self._max_queue)
        with self._lock:
            self._clients.add(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            self._clients.discard(q)

    def publish(self, event: str, data: dict) -> None:
        message = format_sse(event, data)
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(message)
            except queue.Full:  # a stalled tab must never block MQTT handling
                pass

    @property
    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)


def format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="milliseconds")


class MqttBridge:
    def __init__(self, hub: EventHub, host: str = config.BROKER_HOST,
                 port: int = config.BROKER_PORT, client_id: str | None = None,
                 history_size: int = 60, max_events: int = 100, max_alerts: int = 50,
                 threshold: float = config.ALERT_THRESHOLD) -> None:
        self.hub = hub
        # Unique per instance: the broker allows one connection per client ID, so two
        # dashboards sharing an ID would keep disconnecting each other (session takeover).
        self.client_id = client_id or f"web-dashboard-{uuid.uuid4().hex[:8]}"
        self.host, self.port = host, port
        self.threshold = threshold
        self._lock = threading.RLock()
        self._client: mqtt.Client | None = None
        self._last_resubscribe = 0.0

        self._seq = 0
        self._connected = False
        self._connected_since: str | None = None
        self._messages = 0
        self._live_readings = 0
        self._retained_seen = False
        self._lwt_seen = False
        self._latest: dict | None = None
        self._last_live_time: str | None = None  # retained re-deliveries never update this
        self._statuses: dict[str, dict] = {}
        self._history: deque[dict] = deque(maxlen=history_size)
        self._stats = {"count": 0, "sum": 0.0, "min": None, "max": None}
        self._alerts: deque[dict] = deque(maxlen=max_alerts)
        self._alerts_total = 0
        self._events: deque[dict] = deque(maxlen=max_events)

    # --- MQTT lifecycle -------------------------------------------------------------------

    def start(self) -> None:
        client = config.make_client(self.client_id)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=1, max_delay=5)
        # connect_async + loop_start: the web app starts even if the broker is down,
        # shows "Disconnected", and connects as soon as the broker is reachable.
        client.connect_async(self.host, self.port, keepalive=config.KEEPALIVE_S)
        client.loop_start()
        self._client = client

    def stop(self) -> None:
        if self._client is not None:
            self._client.disconnect()
            self._client.loop_stop()

    def request_retained(self, min_interval_s: float = 2.0) -> bool:
        """Subscribe again to factory/#. MQTT 3.1.1 (section 3.8.4) requires the broker to
        re-send every matching retained message, so the dashboard behaves like a
        late-joining subscriber (procedure step 9). Rate-limited across tabs."""
        now = time.monotonic()
        with self._lock:
            if not self._connected or self._client is None:
                return False
            if now - self._last_resubscribe < min_interval_s:
                return False
            self._last_resubscribe = now
        self._client.subscribe(SUBSCRIPTION, qos=config.QOS)
        return True

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            self._set_connected(False)
            return
        client.subscribe(SUBSCRIPTION, qos=config.QOS)
        self._set_connected(True)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self._set_connected(False)

    def _on_message(self, client, userdata, message: mqtt.MQTTMessage) -> None:
        self.handle_message(message.topic, message.payload, message.qos, bool(message.retain))

    def _set_connected(self, connected: bool) -> None:
        with self._lock:
            if connected != self._connected:
                self._connected = connected
                self._connected_since = _iso(datetime.now())
            state = self._snapshot_locked()
        self.hub.publish("state", {"state": state, "event": None, "notices": []})

    # --- Message handling (pure logic, unit-tested) --------------------------------------

    def handle_message(self, topic: str, payload: bytes, qos: int, retained: bool,
                       now: datetime | None = None) -> dict:
        text = payload.decode("utf-8", errors="replace")
        stamp = _iso(now or datetime.now())
        notices: list[dict] = []

        with self._lock:
            self._seq += 1
            self._messages += 1
            if retained:
                self._retained_seen = True
            event = {"seq": self._seq, "time": stamp, "topic": topic, "payload": text,
                     "qos": qos, "retained": retained}
            self._events.appendleft(event)

            if mqtt.topic_matches_sub(config.ALERT_STATUS_SUBSCRIPTION, topic):
                self._handle_status(topic, text, stamp, retained, notices)
            elif mqtt.topic_matches_sub(config.ALERT_SUBSCRIPTION, topic):
                self._handle_temperature(topic, text, stamp, retained)

            update = {"state": self._snapshot_locked(), "event": event, "notices": notices}
        self.hub.publish("state", update)
        return update

    def _handle_status(self, topic: str, text: str, stamp: str, retained: bool,
                       notices: list[dict]) -> None:
        value = text.strip().lower()
        if value == "":
            # An empty retained message deletes the stored status on the broker: forget it
            # here too, so the page shows what a newly joining subscriber would get.
            self._statuses.pop(topic, None)
            return
        previous = self._statuses.get(topic, {}).get("value")
        self._statuses[topic] = {"value": value, "time": stamp, "retained": retained}
        device = topic.rsplit("/", 1)[0]
        if value == config.STATUS_OFFLINE and not retained:
            # A live "offline" on a status topic can only come from the broker's LWT:
            # the publisher never sends it itself.
            self._lwt_seen = True
            self._add_alert("critical", f"{device} sensor OFFLINE",
                            "Last Will published by the broker", topic, stamp)
            notices.append({"kind": "lwt", "device": device, "time": stamp})
        elif value == config.STATUS_ONLINE and not retained and previous == config.STATUS_OFFLINE:
            notices.append({"kind": "online", "device": device, "time": stamp})

    def _handle_temperature(self, topic: str, text: str, stamp: str, retained: bool) -> None:
        try:
            value = float(text)
        except ValueError:
            return
        if topic == config.TEMPERATURE_TOPIC:
            # A retained re-delivery repeats a reading we already have: show it as the
            # restored current value, but don't count it again in history/statistics.
            replay = retained and len(self._history) > 0
            self._latest = {"value": value, "time": stamp, "retained": retained}
            if not replay:
                self._history.append({"time": stamp, "value": value, "retained": retained})
                s = self._stats
                s["count"] += 1
                s["sum"] += value
                s["min"] = value if s["min"] is None else min(s["min"], value)
                s["max"] = value if s["max"] is None else max(s["max"], value)
            if not retained:
                self._live_readings += 1
                self._last_live_time = stamp
        if value > self.threshold and not retained:
            self._add_alert("high", f"{topic} = {value:.1f} °C",
                            f"above the {self.threshold:.0f} °C threshold", topic, stamp)

    def _add_alert(self, level: str, title: str, detail: str, topic: str, stamp: str) -> None:
        self._alerts_total += 1
        self._alerts.appendleft({"id": self._alerts_total, "level": level, "title": title,
                                 "detail": detail, "topic": topic, "time": stamp})

    # --- Snapshot -----------------------------------------------------------------------------

    def snapshot(self) -> dict:
        with self._lock:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict:
        s = self._stats
        return {
            "seq": self._seq,
            "server_time": _iso(datetime.now()),
            "broker": {"connected": self._connected, "host": self.host, "port": self.port,
                       "since": self._connected_since, "subscription": SUBSCRIPTION},
            "config": {"threshold": self.threshold,
                       "temperature_topic": config.TEMPERATURE_TOPIC,
                       "status_topic": config.STATUS_TOPIC,
                       "interval_s": config.PUBLISH_INTERVAL_S},
            "status": self._statuses.get(config.STATUS_TOPIC),
            "latest": self._latest,
            "last_live_time": self._last_live_time,
            "history": list(self._history),
            "stats": {"count": s["count"], "min": s["min"], "max": s["max"],
                      "avg": (s["sum"] / s["count"]) if s["count"] else None},
            "messages": self._messages,
            "alerts_total": self._alerts_total,
            "alerts": list(self._alerts),
            "events": list(self._events),
            "steps": {"step8": self._live_readings > 0, "step9": self._retained_seen,
                      "step10": self._lwt_seen},
        }
