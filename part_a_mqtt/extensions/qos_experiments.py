"""Lab Tasks 2 and 3: QoS behaviour under a publisher crash and a network/broker outage.

Runs its OWN Mosquitto instance on a separate port (default 1884), so the broker that
the demo uses (localhost:1883, e.g. the Windows service) is never stopped or touched.
The publisher under test is the real part_a_mqtt/sensor_publisher.py, started with
--qos 0/1/2; a counting subscriber runs inside this script at the same QoS.

Lab Task 2 - ungraceful disconnect at QoS 0 / 1 / 2:
  A) sensor_publisher.py is hard-killed as soon as it logs a reading; was that final
     reading received?
  B) a minimal client calls publish() and crashes (os._exit) immediately, or 50 ms later;
     this isolates the case "message accepted by publish() but not yet on the wire".

Lab Task 3 - unreliable network at QoS 0 vs QoS 1:
  sensor_publisher.py publishes every 0.5 s; mid-run the broker process is killed and
  restarted 3 s later (both clients must reconnect). Readings received vs published.

Usage:
    python part_a_mqtt/extensions/qos_experiments.py [--port 1884] [--trials 10]
Output: printed and saved to evidence/outputs/lab_tasks_2_3.txt
"""

from __future__ import annotations

import argparse
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

PART_A = Path(__file__).resolve().parent.parent
ROOT = PART_A.parent
sys.path.insert(0, str(PART_A))

import paho.mqtt.client as mqtt  # noqa: E402

import config  # noqa: E402

DEFAULT_MOSQUITTO = r"C:\Program Files\mosquitto\mosquitto.exe" if os.name == "nt" else "mosquitto"
CRASH_TOPIC = "lab/crash"

# Minimal "crash right after publish()" client, run in its own process.
CRASH_CLIENT = r"""
import os, sys, threading, time
import paho.mqtt.client as mqtt
port, qos, payload, delay = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], float(sys.argv[4])
ready = threading.Event()
c = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id="crash-" + payload)
c.on_connect = lambda *a: ready.set()
c.connect("localhost", port, keepalive=10)
c.loop_start()
ready.wait(5)
c.publish("lab/crash", payload, qos=qos)
if delay:
    time.sleep(delay)
os._exit(1)            # crash: no DISCONNECT, no flush, no retry
"""


# --- helpers --------------------------------------------------------------------------

def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


class Broker:
    """A private Mosquitto process on `port` that this script may stop and restart."""

    def __init__(self, exe: str, port: int) -> None:
        self.exe, self.port, self.proc = exe, port, None

    def start(self) -> None:
        self.proc = subprocess.Popen([self.exe, "-p", str(self.port)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if not port_free(self.port):
                return
            time.sleep(0.1)
        raise RuntimeError(f"broker did not start on port {self.port}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()


class Counter:
    """Counting subscriber (same role as the dashboard), reconnects and re-subscribes."""

    def __init__(self, port: int, topics: list[str], qos: int) -> None:
        self.messages: list[str] = []
        self.lock = threading.Lock()
        self.connected = threading.Event()
        self.c = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                             client_id=f"lab-counter-q{qos}-{os.getpid()}")
        self.c.reconnect_delay_set(min_delay=1, max_delay=2)

        def on_connect(c, u, f, rc, p):
            c.subscribe([(t, qos) for t in topics])
            self.connected.set()

        def on_message(c, u, m):
            with self.lock:
                self.messages.append(f"{m.topic} {m.payload.decode()}")

        self.c.on_connect, self.c.on_message = on_connect, on_message
        self.c.connect_async("localhost", port, keepalive=10)
        self.c.loop_start()
        if not self.connected.wait(5):
            raise RuntimeError("counter could not connect")
        time.sleep(0.2)

    def values(self, topic: str) -> list[str]:
        with self.lock:
            return [m.split(" ", 1)[1] for m in self.messages if m.startswith(topic + " ")]

    def close(self) -> None:
        self.c.disconnect()
        self.c.loop_stop()


def start_publisher(port: int, qos: int, interval: float, count: int, log_dir: str) -> subprocess.Popen:
    env = dict(os.environ, MQTT_PORT=str(port), MQTT_LOG_DIR=log_dir)
    args = [sys.executable, str(PART_A / "sensor_publisher.py"), "--qos", str(qos),
            "--interval", str(interval)] + (["--count", str(count)] if count else [])
    return subprocess.Popen(args, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def clear_retained(port: int) -> None:
    """Delete the retained reading left by a previous trial (an empty retained message)."""
    c = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id="lab-clear")
    c.connect("localhost", port, keepalive=10)
    c.loop_start()
    c.publish(config.TEMPERATURE_TOPIC, b"", qos=1, retain=True).wait_for_publish(5)
    c.disconnect()
    c.loop_stop()


def published(log_dir: str) -> list[str]:
    path = Path(log_dir) / "sensor_publisher.log"
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    return re.findall(r"#\d+ published ([\d.]+) to", text)


# --- Lab Task 2 -------------------------------------------------------------------------

def task2_kill_real_publisher(port: int, qos: int, trials: int) -> tuple[int, int]:
    """Kill sensor_publisher.py right after it logs a reading. Returns (final received, trials)."""
    got = 0
    for t in range(trials):
        clear_retained(port)
        counter = Counter(port, [config.TEMPERATURE_TOPIC], qos)
        with tempfile.TemporaryDirectory() as log_dir:
            pub = start_publisher(port, qos, interval=0.2, count=0, log_dir=log_dir)
            target = 3 + t % 3                     # vary which reading is the last one
            while len(published(log_dir)) < target:
                time.sleep(0.002)
            pub.kill()                             # hard kill, within ~2 ms of the log line
            pub.wait()
            last = published(log_dir)[-1]
            time.sleep(1.0)
            vals = counter.values(config.TEMPERATURE_TOPIC)
            got += int(bool(vals) and vals[-1] == last)   # last message received = last published
        counter.close()
    return got, trials


def task2_crash_after_publish(port: int, qos: int, trials: int, delay: float) -> tuple[int, int]:
    """publish() then os._exit after `delay` s. Returns (received, trials)."""
    counter = Counter(port, [CRASH_TOPIC], qos)
    for t in range(trials):
        payload = f"q{qos}-d{int(delay * 1000)}-t{t}"
        subprocess.run([sys.executable, "-c", CRASH_CLIENT, str(port), str(qos), payload, str(delay)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    time.sleep(1.0)
    received = len(set(counter.values(CRASH_TOPIC)))
    counter.close()
    return received, trials


# --- Lab Task 3 -------------------------------------------------------------------------

def task3_outage(broker: Broker, qos: int, count: int = 40, interval: float = 0.5,
                 outage_at: float = 5.0, outage_s: float = 3.0) -> dict:
    clear_retained(broker.port)
    counter = Counter(broker.port, [config.TEMPERATURE_TOPIC], qos)
    with tempfile.TemporaryDirectory() as log_dir:
        pub = start_publisher(broker.port, qos, interval, count, log_dir)
        time.sleep(outage_at)
        broker.stop()                      # network/broker failure
        time.sleep(outage_s)
        broker.start()                     # back again; clients reconnect on their own
        pub.wait(timeout=count * interval + 60)
        time.sleep(2.0)
        sent = published(log_dir)
    vals = counter.values(config.TEMPERATURE_TOPIC)
    counter.close()
    # QoS 1 is at-least-once: a duplicate would inflate "received", so count readings
    # matched in order against what the publisher logged.
    matched, i = 0, 0
    for v in vals:
        while i < len(sent) and sent[i] != v:
            i += 1
        if i < len(sent):
            matched += 1
            i += 1
    return {"published": len(sent), "received": matched, "lost": len(sent) - matched,
            "deliveries": len(vals)}


# --- main -----------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Lab Tasks 2 and 3 (QoS experiments)")
    ap.add_argument("--port", type=int, default=1884, help="private broker port (default 1884)")
    ap.add_argument("--mosquitto", default=DEFAULT_MOSQUITTO, help="mosquitto executable")
    ap.add_argument("--trials", type=int, default=10, help="trials per case (default 10)")
    ap.add_argument("--out", type=Path, default=ROOT / "evidence" / "outputs" / "lab_tasks_2_3.txt")
    args = ap.parse_args()

    if not port_free(args.port):
        print(f"Port {args.port} is in use; choose a free port with --port.")
        return 1

    lines: list[str] = []

    def out(s: str = "") -> None:
        print(s, flush=True)
        lines.append(s)

    broker = Broker(args.mosquitto, args.port)
    broker.start()
    try:
        out(f"LAB TASKS 2-3 - QoS experiments on a private Mosquitto instance, port {args.port}")
        out(f"Run: {time.strftime('%Y-%m-%d %H:%M:%S')}, {args.trials} trials per case")
        out()
        out("LAB TASK 2A - sensor_publisher.py hard-killed right after logging a reading")
        out("| QoS | final reading received |")
        out("| --- | ---------------------: |")
        for q in (0, 1, 2):
            got, n = task2_kill_real_publisher(args.port, q, args.trials)
            out(f"| {q}   | {got}/{n} |")
        out()
        out("LAB TASK 2B - minimal client: publish(), then crash after the given delay")
        out("| QoS | crash immediately | crash after 50 ms |")
        out("| --- | ----------------: | ----------------: |")
        for q in (0, 1, 2):
            a, n = task2_crash_after_publish(args.port, q, args.trials, 0.0)
            b, _ = task2_crash_after_publish(args.port, q, args.trials, 0.05)
            out(f"| {q}   | {a}/{n} | {b}/{n} |")
        out()
        out("LAB TASK 3 - broker killed 5 s into a 40-reading run (0.5 s interval), back after 3 s")
        out("| QoS | published | received | lost | deliveries incl. duplicates |")
        out("| --- | --------: | -------: | ---: | --------------------------: |")
        for q in (0, 1):
            r = task3_outage(broker, q)
            out(f"| {q}   | {r['published']} | {r['received']} | {r['lost']} | {r['deliveries']} |")
    finally:
        broker.stop()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
