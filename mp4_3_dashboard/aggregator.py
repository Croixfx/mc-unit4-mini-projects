"""Mini Project 4.3: aggregator/logger with ONE wildcard subscription and per-topic alerts.

- Subscribes once, to plant1/# (QoS 1). Every line, measurement and status topic arrives,
  including topics that did not exist when it started, with no code change.
- Timestamps and stores every message in evidence/mp4_3/readings.csv.
- Keeps the latest value per topic in memory and prints a summary every --summary-s.
- Alerts per topic, with a threshold per measurement type (common.THRESHOLDS): ALERT when
  a topic's value crosses above its threshold, CLEAR when it drops back below.
"""

from __future__ import annotations

import argparse
import csv
import sys
import threading

import common
from common import config

NAME = "aggregator"


class Aggregator:
    def __init__(self, csv_path, thresholds=None):
        self.thresholds = thresholds or common.THRESHOLDS
        self.latest: dict[str, tuple[str, float, int]] = {}   # topic -> (time, value, count)
        self.status: dict[str, str] = {}
        self.in_alert: set[str] = set()
        self.lock = threading.Lock()
        new = not csv_path.exists()
        self._csv_file = open(csv_path, "a", newline="", encoding="utf-8")
        self._csv = csv.writer(self._csv_file)
        if new:
            self._csv.writerow(["timestamp", "topic", "payload", "retained"])

    def handle(self, topic: str, payload: str, retained: bool) -> None:
        ts = config.timestamp()
        tag = " [RETAINED]" if retained else ""
        if payload == "":                     # an empty retained message clears a topic
            return
        self._csv.writerow([ts, topic, payload, int(retained)])
        self._csv_file.flush()

        if common.is_status(topic):
            self.status[topic] = payload
            config.log(NAME, f"STATUS {topic} -> {payload.upper()}{tag}")
            return
        try:
            value = float(payload)
        except ValueError:
            config.log(NAME, f"WARN   {topic}: non-numeric payload {payload!r} ignored")
            return

        with self.lock:
            if topic not in self.latest:
                config.log(NAME, f"NEW TOPIC discovered: {topic}{tag}")
            count = self.latest.get(topic, ("", 0.0, 0))[2] + 1
            self.latest[topic] = (ts, value, count)
        config.log(NAME, f"READING {topic} = {value}{tag}", console=False)

        limit = self.thresholds.get(common.measurement(topic))
        if limit is None:
            return
        if value > limit and topic not in self.in_alert:
            self.in_alert.add(topic)
            config.log(NAME, f"ALERT  {topic} = {value} > {limit}{tag}")
        elif value <= limit and topic in self.in_alert:
            self.in_alert.discard(topic)
            config.log(NAME, f"CLEAR  {topic} = {value} <= {limit}")

    def summary_lines(self) -> list[str]:
        with self.lock:
            rows = sorted(self.latest.items())
        lines = [f"---- summary: latest value per topic ({len(rows)} topics) ----"]
        for topic, (ts, value, count) in rows:
            limit = self.thresholds.get(common.measurement(topic))
            state = "ALERT" if topic in self.in_alert else ("ok" if limit is not None else "-")
            lines.append(f"   {topic:<28} {value:>8.2f}  n={count:<4} {state:<5} at {ts}")
        for topic, s in sorted(self.status.items()):
            lines.append(f"   {topic:<28} {s}")
        return lines


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Wildcard aggregator (Mini Project 4.3)")
    p.add_argument("--summary-s", type=float, default=15.0, help="seconds between summaries")
    a = p.parse_args(argv)

    config.open_log(NAME)
    agg = Aggregator(config.LOG_DIR / "readings.csv")
    client = config.make_client("plant1-aggregator")

    def on_connect(c, userdata, flags, reason_code, properties):
        c.subscribe(common.AGGREGATOR_SUBSCRIPTION, qos=common.QOS)
        config.log(NAME, f"connected, subscribed to {common.AGGREGATOR_SUBSCRIPTION} "
                         f"(thresholds {agg.thresholds})")

    def on_message(c, userdata, msg):
        agg.handle(msg.topic, msg.payload.decode("utf-8", errors="replace"), bool(msg.retain))

    client.on_connect, client.on_message = on_connect, on_message
    client.connect(config.BROKER_HOST, config.BROKER_PORT, keepalive=config.KEEPALIVE_S)

    stop = threading.Event()

    def summaries():
        while not stop.wait(a.summary_s):
            for line in agg.summary_lines():
                config.log(NAME, line)

    threading.Thread(target=summaries, daemon=True).start()
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        stop.set()
        client.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
