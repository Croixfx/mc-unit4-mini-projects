"""Late-joining subscribers on demand (Mini Project 4.1, procedure step 9).

Each session is a brand-new MQTT client with its own client ID. It connects, subscribes
to the project's wildcard, records every message it gets with the time since it started
connecting, and disconnects after a few seconds. The page shows that list, which
makes the retained-message rule visible: a client that did not exist when a value was
published still receives it within milliseconds, flagged as retained, without waiting
for the sensor's next reading.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections import OrderedDict
from datetime import datetime

import paho.mqtt.client as mqtt


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="milliseconds")


class LateSubscribers:
    def __init__(self, host: str, port: int, keep: int = 5, client_factory=None):
        self.host, self.port = host, port
        self.keep = keep
        self._make = client_factory or (lambda cid: mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id=cid,
            protocol=mqtt.MQTTv311, clean_session=True))
        self._ids = itertools.count(1)
        self._sessions: OrderedDict[int, dict] = OrderedDict()
        self._lock = threading.Lock()

    def start(self, topic: str, seconds: float = 12.0, project: str | None = None) -> dict:
        n = next(self._ids)
        s = {"id": n, "client_id": f"late-subscriber-{n}", "topic": topic, "seconds": seconds,
             "project": project,
             "state": "connecting", "created": _iso(datetime.now()), "subscribed": None,
             "error": None, "messages": []}
        with self._lock:
            self._sessions[n] = s
            while len(self._sessions) > self.keep:
                self._sessions.popitem(last=False)
        t0 = {"mono": time.monotonic()}        # the moment this client starts to exist

        def on_connect(client, userdata, flags, reason_code, properties):
            if reason_code.is_failure:
                self._finish(s, client, f"connection refused: {reason_code}")
                return
            client.subscribe(topic, qos=1)

        def on_subscribe(client, userdata, mid, reason_codes, properties):
            with self._lock:
                s["subscribed"] = _iso(datetime.now())
                s["state"] = "listening"

        def on_message(client, userdata, msg):
            now = time.monotonic()
            with self._lock:
                s["messages"].append({
                    "after_ms": round((now - t0["mono"]) * 1000),
                    "time": _iso(datetime.now()), "topic": msg.topic,
                    "payload": msg.payload.decode("utf-8", errors="replace"),
                    "retained": bool(msg.retain), "qos": msg.qos})

        client = self._make(s["client_id"])
        client.on_connect, client.on_subscribe, client.on_message = on_connect, on_subscribe, on_message
        try:
            client.connect(self.host, self.port, keepalive=30)
        except OSError as e:
            self._finish(s, None, f"broker not reachable: {e}")
            return self.get(n)
        client.loop_start()
        threading.Timer(seconds, lambda: self._finish(s, client)).start()
        return self.get(n)

    def _finish(self, s: dict, client, error: str | None = None) -> None:
        with self._lock:
            if s["state"] in ("done", "error"):
                return
            s["state"] = "error" if error else "done"
            s["error"] = error
        if client is not None:
            try:
                client.disconnect()
                client.loop_stop()
            except Exception:  # noqa: BLE001 - shutting down a throwaway client
                pass

    def get(self, n: int) -> dict | None:
        with self._lock:
            s = self._sessions.get(n)
            return None if s is None else {**s, "messages": list(s["messages"])}

    def all(self) -> list[dict]:
        with self._lock:
            ids = list(self._sessions)
        return [self.get(n) for n in reversed(ids)]
