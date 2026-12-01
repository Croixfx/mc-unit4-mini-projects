"""Live operator dashboard for production line 3 (Mini Project 4.1, step 6).

Subscribes at QoS 1 to:
- factory/line3/temperature
- factory/line3/status
and prints one timestamped line per message.

Messages the broker delivers from its retained store (right after subscribing) are
marked [RETAINED], which is how the late-subscriber demonstration (step 9) shows up:
restart this script and the latest temperature and status appear immediately.

Usage:
    python part_a_mqtt/dashboard_subscriber.py          (Ctrl+C to stop)
"""

from __future__ import annotations

import sys

import paho.mqtt.client as mqtt

import config
from config import log

SOURCE = "dashboard"
TOPICS = [(config.TEMPERATURE_TOPIC, config.QOS), (config.STATUS_TOPIC, config.QOS)]


def on_connect(client: mqtt.Client, userdata, flags, reason_code, properties) -> None:
    if reason_code.is_failure:
        log(SOURCE, f"connection refused: {reason_code}")
        return
    log(SOURCE, f"connected to {config.BROKER_HOST}:{config.BROKER_PORT} "
                f"as '{config.DASHBOARD_CLIENT_ID}'")
    # Subscribing in on_connect restores the subscriptions after a reconnect.
    client.subscribe(TOPICS)
    log(SOURCE, "subscribed to " + ", ".join(f"{t} (QoS {q})" for t, q in TOPICS))


def on_message(client: mqtt.Client, userdata, message: mqtt.MQTTMessage) -> None:
    payload = message.payload.decode("utf-8", errors="replace")
    origin = "[RETAINED]" if message.retain else "[LIVE]    "
    if message.topic == config.TEMPERATURE_TOPIC:
        text = f"TEMPERATURE {payload} C"
    elif message.topic == config.STATUS_TOPIC:
        text = f"STATUS      {payload.upper()}"
    else:
        text = f"{message.topic} = {payload}"
    log(SOURCE, f"{origin} {text}   (topic {message.topic}, QoS {message.qos})")


def on_disconnect(client: mqtt.Client, userdata, flags, reason_code, properties) -> None:
    log(SOURCE, f"disconnected: {reason_code}")


def main() -> int:
    config.open_log("dashboard_subscriber")
    client = config.make_client(config.DASHBOARD_CLIENT_ID)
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
