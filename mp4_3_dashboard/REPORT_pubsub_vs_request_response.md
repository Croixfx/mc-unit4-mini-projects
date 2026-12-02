# Mini Project 4.3: Why publish/subscribe scales better than request/response

**Group 3 · CE80762 Mobile Communications · Unit 4**

## The system we built

Three simulated sensors publish into one topic tree: `plant1/lineA/temperature`, `plant1/lineA/vibration` and `plant1/lineB/temperature`. Each sensor is an independent process with its own interval (3, 4 and 5 s), and each publishes at QoS 1. One aggregator subscribes once, to `plant1/#`. It timestamps every message into `readings.csv` and prints the latest value per topic every 15 s. It also raises per-topic alerts against thresholds that differ by measurement: 90 °C for temperature, 7.1 mm/s for vibration and 85 % for humidity. We chose `#` over `plant1/+/+` so that the same single subscription also receives each sensor's status topic, one level deeper (`.../temperature/status`).

The recorded run (logs in `evidence/mp4_3/`, screenshots in `evidence/screenshots/mp4_3_*.png`) demonstrates every required feature:

- **New topic, no code change.** At 13:45:31 we started a fourth sensor, `plant1/lineB/humidity`. One second later the aggregator logged `NEW TOPIC discovered` and included it in the next summary.
- **Retained message.** The line A temperature sensor publishes retained readings and a retained `online` status. A subscriber that joined at 13:45:45.728 received exactly two messages within two milliseconds, both flagged `[RETAINED]`. Everything after that was live.
- **LWT.** We hard-killed the temperature sensor right after its last reading at 13:45:52.109. At 13:45:52.822 the broker published its Last Will, and the aggregator logged `STATUS … -> OFFLINE`. The dead sensor sent nothing.
- **Independent alerting.** Temperature and vibration each raised and cleared their own alerts, without affecting each other.

## Decoupling: who needs to know whom

In a request/response design such as HTTP polling or CoAP GET, every consumer must know the address of every sensor, or of a server that fronts it, and must ask on its own schedule. With S sensors and C consumers, that means up to S × C relationships and polling flows. Every new dashboard, alert service or analytics job adds load on every sensor. That is the worst place to put load, because sensors are the most constrained devices in the system: they have limited CPU and battery, and often sit on an LPWAN link where each radio wake-up shortens battery life.

With MQTT, each sensor keeps one connection to the broker and publishes each reading once. Each consumer keeps one connection and one subscription. The broker does the fan-out.

| Plant size | Polling flows (S × C) | MQTT connections (S + C) |
|---|---|---|
| 4 sensors, 2 consumers (our demo) | 8 | 6 |
| 200 sensors, 5 consumers | 1,000 | 205 |
| 200 sensors, 20 consumers | 4,000 | 220 |

Adding a consumer means one more subscription, while the sensors' code, radio traffic and battery use do not change. Adding a sensor needs no change to any wildcard consumer, as the humidity test showed. Publishers and subscribers are decoupled in **space**: they never learn each other's addresses. They are also decoupled in **time**: thanks to retained messages, they need not be online together.

## How MQTT's features make this dependable

- **QoS levels.** QoS 0 (at most once) is cheapest but loses readings when the link drops. QoS 1 (at least once), which we used, adds a PUBACK and retransmission, so readings arrive but may occasionally be duplicated. A duplicate is harmless for telemetry, because the aggregator just overwrites the latest value. QoS 2 (exactly once) adds a four-step handshake and suits commands where a duplicate would cause harm. In request/response, reliability is negotiated separately for every request (for example, CoAP Confirmable messages), so every consumer pays the cost again.
- **Retained messages.** A new dashboard shows current values immediately instead of an empty screen. With polling, a new consumer has to send its own requests to every sensor before it can show anything, which adds still more load on the devices.
- **Last Will and Testament.** Silence becomes an explicit, retained `offline` event, published once by the broker to every interested subscriber. In request/response, a dead sensor appears only as a timeout, separately in each consumer, and the consumer cannot tell a dead device from a slow network.

## Scaling cost and trade-offs

As consumers are added, polling multiplies traffic on the radio link, while publish/subscribe keeps it constant. Pushed messages also arrive as soon as a reading exists, so latency is not bounded by a polling interval. The trade-offs are real, though:

- The broker is a single point of failure and a bottleneck unless it is clustered.
- MQTT runs over TCP, which costs more on very constrained links than connectionless UDP.
- CoAP remains better for direct one-to-one control ("open valve 3") and for integration with the web.

This is why real deployments often run CoAP or MQTT-SN on the radio link, with a gateway that bridges to MQTT on the platform side.

## Conclusion

For many-to-many telemetry such as plant monitoring, a broker-based publish/subscribe design scales with the number of devices plus the number of consumers, not their product. It keeps load off constrained sensors, and it uses QoS, retained messages and the LWT to deliver reliability, instant state and failure detection. Request/response can match these only with extra work in every consumer.
