"""Mini Project 4.3: generic simulated sensor publisher.

One independent process per sensor, each with its own topic, range and interval, at QoS 1.

  python mp4_3_dashboard/sensor.py plant1/lineA/temperature --min 70 --max 95 --interval 3 --lwt --retain
  python mp4_3_dashboard/sensor.py plant1/lineA/vibration   --min 2  --max 8  --interval 4
  python mp4_3_dashboard/sensor.py plant1/lineB/temperature --min 60 --max 92 --interval 5

--lwt     registers a Last Will "offline" (QoS 1, retained) on <topic>/status before
          connecting, then publishes a retained "online" there.
--retain  publishes every reading retained, so a late subscriber gets the last value at once.
"""

from __future__ import annotations

import argparse
import random
import sys
import time

import common
from common import config


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Simulated MQTT sensor (Mini Project 4.3)")
    p.add_argument("topic", help="e.g. plant1/lineA/temperature")
    p.add_argument("--min", type=float, required=True, help="lowest simulated value")
    p.add_argument("--max", type=float, required=True, help="highest simulated value")
    p.add_argument("--interval", type=float, default=5.0, help="seconds between readings")
    p.add_argument("--count", type=int, default=0, help="stop cleanly after N readings (0 = run forever)")
    p.add_argument("--lwt", action="store_true", help="register a Last Will on <topic>/status")
    p.add_argument("--retain", action="store_true", help="publish readings retained")
    a = p.parse_args(argv)
    if a.min >= a.max or a.interval <= 0:
        p.error("need --min < --max and --interval > 0")
    return a


def main(argv=None) -> int:
    a = parse_args(argv)
    name = "sensor_" + a.topic.replace("/", "_")
    config.open_log(name)
    client = config.make_client(a.topic.replace("/", "-"))
    status = common.status_topic(a.topic)
    if a.lwt:
        # Registered BEFORE connect: the broker stores it and publishes it if this
        # client vanishes without sending DISCONNECT.
        client.will_set(status, "offline", qos=common.QOS, retain=True)
    client.connect(config.BROKER_HOST, config.BROKER_PORT, keepalive=config.KEEPALIVE_S)
    client.loop_start()
    config.log(name, f"connected to {config.BROKER_HOST}:{config.BROKER_PORT}"
                     f" (LWT {'on ' + status if a.lwt else 'off'}, retain {'on' if a.retain else 'off'})")
    if a.lwt:
        client.publish(status, "online", qos=common.QOS, retain=True).wait_for_publish(5)
        config.log(name, f"published {status} = online (retained)")

    sent = 0
    try:
        while not a.count or sent < a.count:
            value = round(random.uniform(a.min, a.max), 2)
            info = client.publish(a.topic, str(value), qos=common.QOS, retain=a.retain)
            info.wait_for_publish(5)
            sent += 1
            config.log(name, f"published {a.topic} = {value}{' (retained)' if a.retain else ''}")
            time.sleep(a.interval)
    except KeyboardInterrupt:
        pass
    # Clean shutdown: say "offline" ourselves, then DISCONNECT (the broker discards the LWT).
    if a.lwt:
        client.publish(status, "offline", qos=common.QOS, retain=True).wait_for_publish(5)
    client.disconnect()
    client.loop_stop()
    config.log(name, f"clean disconnect after {sent} readings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
