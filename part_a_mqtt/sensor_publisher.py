"""Simulated temperature sensor for production line 3 (Mini Project 4.1, steps 3-5).

- Registers a Last Will and Testament BEFORE connecting:
  topic factory/line3/status, payload "offline", QoS 1, retain=True.
- Right after each successful connection publishes "online" (retain=True) to the same
  topic, so subscribers always see the current status.
- Every 5 s publishes a random temperature in [60, 95] to factory/line3/temperature
  at QoS 1. Every reading is retained (so the first one is too, as step 5 requires),
  meaning a late subscriber immediately gets the LATEST reading. Use
  --retain-first-only for the literal step-5 behaviour (only reading #1 retained).

Stopping:
- Ctrl+C       -> clean disconnect: the broker discards the LWT (no "offline").
- Hard kill    -> no DISCONNECT packet: the broker publishes the LWT "offline".
  (scripts/kill_publisher.ps1, or Stop-Process -Force)

Usage:
    python part_a_mqtt/sensor_publisher.py [--interval 5] [--qos 1] [--count N]
                                           [--retain-first-only]
"""

from __future__ import annotations

import argparse
import random
import sys
import threading
import time

import paho.mqtt.client as mqtt

import config
from config import log

SOURCE = "sensor"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Line 3 temperature sensor publisher")
    parser.add_argument("--interval", type=float, default=config.PUBLISH_INTERVAL_S,
                        help="seconds between readings (default: %(default)s)")
    parser.add_argument("--qos", type=int, choices=(0, 1, 2), default=config.QOS,
                        help="QoS for readings, status and LWT (default: %(default)s)")
    parser.add_argument("--count", type=int, default=0,
                        help="stop cleanly after N readings (default: run until stopped)")
    parser.add_argument("--retain-first-only", action="store_true",
                        help="retain only the first reading (literal step 5) instead of every "
                             "reading")
    return parser.parse_args()


def on_connect(client: mqtt.Client, userdata: dict, flags, reason_code, properties) -> None:
    if reason_code.is_failure:
        log(SOURCE, f"connection refused: {reason_code}")
        return
    log(SOURCE, f"connected to {config.BROKER_HOST}:{config.BROKER_PORT} "
                f"as '{config.SENSOR_CLIENT_ID}' (keep-alive {config.KEEPALIVE_S} s)")
    # Done in on_connect so the status is restored after an automatic reconnect too.
    client.publish(config.STATUS_TOPIC, config.STATUS_ONLINE, qos=userdata["qos"], retain=True)
    log(SOURCE, f"published '{config.STATUS_ONLINE}' to {config.STATUS_TOPIC} (retain=True)")
    userdata["connected"].set()


def on_disconnect(client: mqtt.Client, userdata: dict, flags, reason_code, properties) -> None:
    log(SOURCE, f"disconnected: {reason_code}")


def read_temperature() -> float:
    """Simulated reading, one decimal place, uniform in [TEMP_MIN, TEMP_MAX]."""
    return round(random.uniform(config.TEMP_MIN, config.TEMP_MAX), 1)


def main() -> int:
    args = parse_args()
    config.open_log("sensor_publisher")

    client = config.make_client(config.SENSOR_CLIENT_ID)
    connected = threading.Event()
    client.user_data_set({"qos": args.qos, "connected": connected})
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect

    # The LWT must be registered before connect(): it travels in the CONNECT packet.
    client.will_set(config.STATUS_TOPIC, config.STATUS_OFFLINE, qos=args.qos, retain=True)
    log(SOURCE, f"LWT registered: '{config.STATUS_OFFLINE}' -> {config.STATUS_TOPIC} "
                f"(QoS {args.qos}, retain=True)")

    try:
        client.connect(config.BROKER_HOST, config.BROKER_PORT, keepalive=config.KEEPALIVE_S)
    except OSError as exc:
        log(SOURCE, f"cannot reach broker {config.BROKER_HOST}:{config.BROKER_PORT}: {exc}")
        return 1

    client.loop_start()  # network thread: sends PINGREQ, handles PUBACK, reconnects

    # connect() returns before the broker's CONNACK. Wait for on_connect so "online"
    # is always published before the first reading.
    if not connected.wait(timeout=10):
        log(SOURCE, "no CONNACK from broker within 10 s")
        client.loop_stop()
        return 1

    sequence = 0
    try:
        while args.count == 0 or sequence < args.count:
            sequence += 1
            value = read_temperature()
            # Default: retain every reading, so the broker always holds the LATEST value
            # (the "last retained reading" of Expected Observations). The first reading
            # is retained either way, which is what step 5 requires.
            retain = sequence == 1 if args.retain_first_only else True
            info = client.publish(config.TEMPERATURE_TOPIC, f"{value:.1f}",
                                  qos=args.qos, retain=retain)
            log(SOURCE, f"#{sequence} published {value:.1f} to {config.TEMPERATURE_TOPIC} "
                        f"(QoS {args.qos}, retain={retain}, mid={info.mid})")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        log(SOURCE, "Ctrl+C received")

    # Clean shutdown: DISCONNECT tells the broker to discard the LWT.
    log(SOURCE, "clean disconnect -> broker will NOT publish the LWT")
    client.disconnect()
    client.loop_stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
