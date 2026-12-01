"""Lab Task 1: a second sensor on line 3 publishing humidity.

Publishes a simulated relative humidity (30-80 %RH) to factory/line3/humidity every
5 s at QoS 1, retained, as client "line3-humidity-sensor". It needs no change to the
existing scripts: run the alert subscriber with the wider filter to receive both
readings,

    python part_a_mqtt/alert_subscriber.py --topic factory/line3/+
    python part_a_mqtt/extensions/humidity_publisher.py

It deliberately registers no Last Will: factory/line3/status belongs to the
temperature sensor, and a second LWT on it would make one sensor's crash look
like the other's.

Usage:
    python part_a_mqtt/extensions/humidity_publisher.py [--interval 5] [--count N]
"""

from __future__ import annotations

import argparse
import random
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # part_a_mqtt/config.py

import config  # noqa: E402
from config import log  # noqa: E402

SOURCE = "humidity"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Line 3 humidity sensor (Lab Task 1)")
    p.add_argument("--interval", type=float, default=config.PUBLISH_INTERVAL_S,
                   help="seconds between readings (default: %(default)s)")
    p.add_argument("--count", type=int, default=0,
                   help="stop cleanly after N readings (default: run until stopped)")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    config.open_log("humidity_publisher")
    client = config.make_client(config.HUMIDITY_CLIENT_ID)
    connected = threading.Event()

    def on_connect(c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log(SOURCE, f"connection refused: {reason_code}")
            return
        log(SOURCE, f"connected to {config.BROKER_HOST}:{config.BROKER_PORT} "
                    f"as '{config.HUMIDITY_CLIENT_ID}'")
        connected.set()

    client.on_connect = on_connect
    try:
        client.connect(config.BROKER_HOST, config.BROKER_PORT, keepalive=config.KEEPALIVE_S)
    except OSError as exc:
        log(SOURCE, f"cannot reach broker {config.BROKER_HOST}:{config.BROKER_PORT}: {exc}")
        return 1
    client.loop_start()
    if not connected.wait(timeout=10):
        log(SOURCE, "no CONNACK from broker within 10 s")
        client.loop_stop()
        return 1

    sequence = 0
    try:
        while args.count == 0 or sequence < args.count:
            sequence += 1
            value = round(random.uniform(config.HUMIDITY_MIN, config.HUMIDITY_MAX), 1)
            info = client.publish(config.HUMIDITY_TOPIC, f"{value:.1f}", qos=config.QOS, retain=True)
            log(SOURCE, f"#{sequence} published {value:.1f} %RH to {config.HUMIDITY_TOPIC} "
                        f"(QoS {config.QOS}, retain=True, mid={info.mid})")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        log(SOURCE, "Ctrl+C received")
    client.disconnect()
    client.loop_stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
