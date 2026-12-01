"""Temperature alert service for all lines (Mini Project 4.1, steps 7 and 10).

Subscribes at QoS 1 to the wildcard topic factory/+/temperature ("+" matches any one
level, i.e. any production line) and prints an ALERT line only when a reading is
above the threshold (default 90.0).

It also subscribes to factory/+/status, so it receives the broker-issued LWT and
prints "ALERT factory/<line> sensor OFFLINE" when a sensor drops ungracefully
(step 10: both subscribers receive the LWT). "online" is logged to file only.

Every received reading is still written to evidence/logs/alert_subscriber.log
(file only, not the console), as proof that this subscriber also receives every
reading, while the console shows only alerts, as the brief asks.

Lab Task 1: run with --topic factory/line3/+ to receive temperature AND humidity.
The threshold logic is unchanged and applies to */temperature topics only; other
readings (e.g. humidity in %RH) are logged as received, never compared with 90 C.

Usage:
    python part_a_mqtt/alert_subscriber.py [--threshold 90.0] [--topic factory/+/temperature]
"""

from __future__ import annotations

import argparse
import sys

import paho.mqtt.client as mqtt

import config
from config import log

SOURCE = "alert"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Temperature threshold alert subscriber")
    parser.add_argument("--threshold", type=float, default=config.ALERT_THRESHOLD,
                        help="alert when a reading is above this value (default: %(default)s)")
    parser.add_argument("--topic", default=config.ALERT_SUBSCRIPTION,
                        help="subscription filter (default: %(default)s)")
    return parser.parse_args()


def on_connect(client: mqtt.Client, userdata: dict, flags, reason_code, properties) -> None:
    if reason_code.is_failure:
        log(SOURCE, f"connection refused: {reason_code}")
        return
    log(SOURCE, f"connected to {config.BROKER_HOST}:{config.BROKER_PORT} "
                f"as '{config.ALERT_CLIENT_ID}'")
    filters = subscription_filters(userdata["topic"])
    client.subscribe([(f, config.QOS) for f in filters])
    log(SOURCE, f"subscribed to {' and '.join(filters)} "
                f"(QoS {config.QOS}), threshold {userdata['threshold']:.1f}")


def subscription_filters(topic: str) -> list[str]:
    """The main filter plus factory/+/status, unless the main filter already covers the
    line-3 status topic (e.g. factory/line3/+): Mosquitto delivers one copy per matching
    subscription, so overlapping filters would show the LWT twice."""
    if mqtt.topic_matches_sub(topic, config.STATUS_TOPIC):
        return [topic]
    return [topic, config.ALERT_STATUS_SUBSCRIPTION]


def handle_status(topic: str, payload: str, origin: str) -> None:
    """factory/<line>/status: alert on "offline" (the LWT), log anything else quietly."""
    device = topic.rsplit("/", 1)[0]  # e.g. factory/line3
    if payload.strip().lower() == config.STATUS_OFFLINE:
        log(SOURCE, f"ALERT {device} sensor OFFLINE ({origin})")
    else:
        log(SOURCE, f"status {device} = {payload} ({origin})", console=False)


def on_message(client: mqtt.Client, userdata: dict, message: mqtt.MQTTMessage) -> None:
    payload = message.payload.decode("utf-8", errors="replace")
    origin = "retained" if message.retain else "live"
    # Status is checked first, so a broader temperature filter (e.g. factory/line3/+
    # in Lab Task 1) never tries to parse "online"/"offline" as a number.
    if mqtt.topic_matches_sub(config.ALERT_STATUS_SUBSCRIPTION, message.topic):
        handle_status(message.topic, payload, origin)
        return
    try:
        value = float(payload)
    except ValueError:
        log(SOURCE, f"ignored non-numeric payload '{payload}' on {message.topic}")
        return

    # The threshold is a temperature threshold: only */temperature topics are compared
    # with it. Other measurements arriving via a wider filter (Lab Task 1) are logged.
    if not message.topic.endswith("/temperature"):
        log(SOURCE, f"rcvd  {message.topic} = {value:.1f} ({origin})", console=False)
        return

    if value > userdata["threshold"]:
        log(SOURCE, f"ALERT {message.topic} = {value:.1f} exceeds threshold "
                    f"{userdata['threshold']:.1f} ({origin})")
    else:
        log(SOURCE, f"ok    {message.topic} = {value:.1f} ({origin})", console=False)


def on_disconnect(client: mqtt.Client, userdata, flags, reason_code, properties) -> None:
    log(SOURCE, f"disconnected: {reason_code}")


def main() -> int:
    args = parse_args()
    config.open_log("alert_subscriber")
    client = config.make_client(config.ALERT_CLIENT_ID)
    client.user_data_set({"threshold": args.threshold, "topic": args.topic})
    client.on_connect = on_connect
    client.on_message = on_message
    client.on_disconnect = on_disconnect

    try:
        client.connect(config.BROKER_HOST, config.BROKER_PORT, keepalive=config.KEEPALIVE_S)
    except OSError as exc:
        log(SOURCE, f"cannot reach broker {config.BROKER_HOST}:{config.BROKER_PORT}: {exc}")
        return 1

    try:
        client.loop_forever()
    except KeyboardInterrupt:
        log(SOURCE, "Ctrl+C received, disconnecting")
        client.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
