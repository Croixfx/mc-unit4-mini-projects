"""Mini Project 4.3: late-joining subscriber, to demonstrate retained messages.

Connects after the sensors are already running, subscribes to plant1/#, prints what
arrives for --seconds, then exits. Retained messages arrive immediately on subscribe
and are marked [RETAINED]; anything after that is [LIVE].
"""

from __future__ import annotations

import argparse
import sys
import time

import common
from common import config

NAME = "late_subscriber"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Late subscriber (retained-message demo)")
    p.add_argument("--seconds", type=float, default=3.0, help="how long to listen")
    a = p.parse_args(argv)

    config.open_log(NAME)
    counts = {"retained": 0, "live": 0}
    client = config.make_client("plant1-late-subscriber")

    def on_connect(c, userdata, flags, reason_code, properties):
        c.subscribe(common.AGGREGATOR_SUBSCRIPTION, qos=common.QOS)
        config.log(NAME, f"joined late, subscribed to {common.AGGREGATOR_SUBSCRIPTION}")

    def on_message(c, userdata, msg):
        if not msg.payload:
            return
        kind = "retained" if msg.retain else "live"
        counts[kind] += 1
        config.log(NAME, f"[{kind.upper():<8}] {msg.topic} = {msg.payload.decode()}")

    client.on_connect, client.on_message = on_connect, on_message
    client.connect(config.BROKER_HOST, config.BROKER_PORT)
    client.loop_start()
    time.sleep(a.seconds)
    client.disconnect()
    client.loop_stop()
    config.log(NAME, f"done: {counts['retained']} retained, {counts['live']} live messages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
