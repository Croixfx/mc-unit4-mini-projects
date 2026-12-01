# Mini Project 4.1 — MQTT Publish/Subscribe Simulation and LPWAN Link-Budget Comparison

**CE80762 Mobile Communications — Unit 4** · **Group 3** · UR-CST · Submitted Wednesday 2 December 2026

| Name | Role |
|---|---|
| Lucide Pascale ISINGIZWE MPUHWE | Group Leader |
| Fabrice NDAYISABA | Technical Implementation Lead |
| Jean de la Croix NIYONKURU | Technical Implementation Lead |
| Fortunee SHIMWAMUBYEYI | Project presentation |
| Lorraine MWIZA NDONGOZI | Unit 4 presentation |
| Moise HABIMANA | Member |
| Joseph MUGISHA | Member |
| Pacifique CYUZUZO | Member |

Repository: <https://github.com/EngineerFabrice/mqtt-lpwan-mini-project>

---

## 1. Summary

**Part A** builds an MQTT system with one simulated temperature sensor and two independent
subscribers. It demonstrates topics and wildcards, QoS 1, a retained message and a Last Will and
Testament (LWT) on a local Mosquitto 2.1.4 broker.

**Part B** compares NB-IoT, LTE-M and LoRaWAN for 200 farm sensors at up to 8 km. It uses a
link budget (Maximum Coupling Loss against log-distance path loss) and an energy budget (battery
life on 19,000 mAh), then weighs the results against the Section 4.3 decision axes.

**Recommendation: LoRaWAN (SF12).** All three technologies close the 8 km link, and all three
meet the 5-year battery target on paper. LoRaWAN is the only one that does not depend on cellular
coverage, which the farm does not have, and does not charge a recurring fee for each of the
200 devices.

### Deliverables

| Brief requirement | Where |
|---|---|
| Three Part A scripts | `part_a_mqtt/sensor_publisher.py`, `dashboard_subscriber.py`, `alert_subscriber.py` |
| Evidence: normal operation, retained message on a late subscriber, LWT on ungraceful disconnect | §2.4, `evidence/logs/`, `evidence/screenshots/` |
| Part B script with comparison table | `part_b_link_budget/link_budget_compare.py`, output in `evidence/outputs/part_b_output.txt` |
| Justification against the numbers and the Section 4.3 axes | §3.6 |
| Lab Task 1 (humidity sensor, `factory/line3/+`) | §2.6 |
| Lab Tasks 2 and 3 (QoS under a crash, under an outage) | §2.7 |
| Lab Task 4 (shipping container, written answer) | §3.8 |
| Lab Task 5 (5G RedCap) and Lab Task 6 (path-loss exponent) | §3.7 |

---

## 2. Part A — MQTT publish/subscribe

### 2.1 Design

| Item | Value | Brief |
|---|---|---|
| Broker | Mosquitto 2.1.4, `localhost:1883`, Windows service | step 2 |
| Publisher client ID | `line3-temp-sensor` | step 3 |
| Readings | random 60–95 °C every 5 s → `factory/line3/temperature`, QoS 1 | step 3 |
| Last Will | `factory/line3/status` = `offline`, QoS 1, retain, registered **before** connecting | step 4 |
| Status on connect | `online`, retained, published as soon as the connection is confirmed | step 4 |
| Retained reading | every reading is retained (so the first one is too) — see §2.5 | step 5 |
| Dashboard subscriber | `factory/line3/temperature` + `factory/line3/status`, QoS 1, timestamped lines | step 6 |
| Alert subscriber | `factory/+/temperature`, QoS 1, prints `ALERT` only above 90.0 °C | step 7 |
| Keep-alive | 10 s (broker gives up after 1.5 × 10 = 15 s of silence) | step 10 |

```
                     factory/line3/temperature (QoS 1, retained)
 sensor_publisher ──► factory/line3/status  ("online" retained; LWT "offline")
 (line3-temp-sensor)          │
                              ▼
                     ┌──────────────────┐
                     │  Mosquitto broker │  stores the retained messages and the LWT
                     └──────────────────┘
                 ┌────────────┴─────────────┐
                 ▼                          ▼
   dashboard_subscriber.py         alert_subscriber.py
   line3/temperature, line3/status factory/+/temperature, factory/+/status
   prints every event              prints ALERT above 90 °C or on "offline"
```

The publisher never addresses a subscriber, and neither subscriber knows the publisher exists.
The broker fans each publish out to every matching subscription. That is the decoupling Section
4.4 describes.

### 2.2 Implementation notes

- **Shared configuration.** `part_a_mqtt/config.py` holds every value the brief fixes (topics,
  QoS, interval, range, threshold, client ID), so the three scripts cannot drift apart. The
  broker can be changed with `MQTT_HOST` and `MQTT_PORT`.
- **paho-mqtt 2.2** is used with the version-2 callback API and MQTT 3.1.1.
- **`online` before the first reading.** `connect()` returns before the broker's CONNACK, so the
  publisher waits for `on_connect` before it starts publishing readings. Without this, our first
  test sent reading #1 before `online`.
- **Subscriptions are made in `on_connect`,** so they are restored automatically after a
  reconnect.
- **Logs.** Each script appends its timestamped output to `evidence/logs/<script>.log`.
- **Alert subscriber evidence.** Its console shows only alerts, as the brief asks. Every non-alert
  reading is still written to its log file, which proves that it receives every reading too.

### 2.3 How to run

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt
.\scripts\run_demo.ps1 -ClearRetained -ClearLogs   # dashboard, alert, then publisher, each in its own window
# step 9: Ctrl+C in the Dashboard window, then restart it there:
#         & '.venv\Scripts\python.exe' 'part_a_mqtt\dashboard_subscriber.py'
.\scripts\kill_publisher.ps1                       # step 10: hard kill
```

### 2.4 Evidence

**Recorded run:** 1 December 2026, 16:38–16:43, on Windows 11 with Mosquitto 2.1.4 on
`localhost:1883`. It was started with `.\scripts\run_demo.ps1 -ClearRetained -ClearLogs`, so the
broker had no retained messages and the logs were empty.

- **Order:** the dashboard subscriber started at 16:38:56, the alert subscriber at 16:38:58, then
  the publisher at 16:39:00.
- **Logs:** `evidence/logs/`. All excerpts below are copied unedited; `...` marks omitted lines,
  and `<-` notes at the end of a line are ours.
- **Screenshots:** full-screen captures (1920 × 1080) with the three windows stacked
  Dashboard / Alert / Sensor from top to bottom.

**Whole run, cross-checked across the three logs:**

| Check | Result |
|---|---|
| Readings published (two publisher runs) | 41 |
| Received by `alert_subscriber.py` | 41 of 41 |
| Received by `dashboard_subscriber.py` | 40 live + 1 retained. The only reading it did not receive live, #36, was published while the dashboard was stopped for step 9, and it received that reading as retained on restart. |
| Readings above 90 °C | 2 (93.2 and 94.9) |
| `ALERT` lines for temperature | 2, exactly those two. 90.0 °C (reading #38) correctly raised no alert, because the threshold is strictly "above". |
| Last Will deliveries | 1 per subscriber, only after the hard kill |

#### Normal operation (procedure step 8)

Both subscribers receive every reading from a single publish, in the same millisecond. Only the
alert subscriber reacts, and only when a value is above 90 °C.

![Normal operation: dashboard, alert subscriber and publisher](../evidence/screenshots/partA_normal_operation.png)

*Reading #30 (93.2 °C, 16:41:25.678) appears in all three windows; the alert window shows
nothing else on its console.*

`sensor_publisher.log`:

```text
2026-12-01 16:39:00.613 [sensor] LWT registered: 'offline' -> factory/line3/status (QoS 1, retain=True)
2026-12-01 16:39:00.618 [sensor] connected to localhost:1883 as 'line3-temp-sensor' (keep-alive 10 s)
2026-12-01 16:39:00.618 [sensor] published 'online' to factory/line3/status (retain=True)
2026-12-01 16:39:00.618 [sensor] #1 published 75.8 to factory/line3/temperature (QoS 1, retain=True, mid=2)
...
2026-12-01 16:41:20.676 [sensor] #29 published 66.9 to factory/line3/temperature (QoS 1, retain=True, mid=30)
2026-12-01 16:41:25.678 [sensor] #30 published 93.2 to factory/line3/temperature (QoS 1, retain=True, mid=31)
2026-12-01 16:41:30.680 [sensor] #31 published 80.4 to factory/line3/temperature (QoS 1, retain=True, mid=32)
```

`dashboard_subscriber.log`:

```text
2026-12-01 16:38:56.763 [dashboard] subscribed to factory/line3/temperature (QoS 1), factory/line3/status (QoS 1)
2026-12-01 16:39:00.618 [dashboard] [LIVE]     STATUS      ONLINE   (topic factory/line3/status, QoS 1)
2026-12-01 16:39:00.618 [dashboard] [LIVE]     TEMPERATURE 75.8 C   (topic factory/line3/temperature, QoS 1)
...
2026-12-01 16:41:20.676 [dashboard] [LIVE]     TEMPERATURE 66.9 C   (topic factory/line3/temperature, QoS 1)
2026-12-01 16:41:25.678 [dashboard] [LIVE]     TEMPERATURE 93.2 C   (topic factory/line3/temperature, QoS 1)
2026-12-01 16:41:30.680 [dashboard] [LIVE]     TEMPERATURE 80.4 C   (topic factory/line3/temperature, QoS 1)
```

`alert_subscriber.log`. Only `ALERT` lines are printed on the console; `ok` lines go to the file
only, as proof that every reading arrived:

```text
2026-12-01 16:38:58.514 [alert] subscribed to factory/+/temperature and factory/+/status (QoS 1), threshold 90.0
2026-12-01 16:39:00.618 [alert] ok    factory/line3/temperature = 75.8 (live)
...
2026-12-01 16:41:20.676 [alert] ok    factory/line3/temperature = 66.9 (live)
2026-12-01 16:41:25.678 [alert] ALERT factory/line3/temperature = 93.2 exceeds threshold 90.0 (live)
2026-12-01 16:41:30.680 [alert] ok    factory/line3/temperature = 80.4 (live)
```

#### Retained message on a late subscriber (procedure step 9)

The dashboard was stopped with Ctrl+C at 16:41:52.698 while the publisher kept running. Reading
#36 (84.0 °C) was published at 16:41:55.691 while no dashboard was connected. The dashboard was
restarted at 16:41:56.365. **In the same millisecond as its subscription (16:41:56.373)** the
broker delivered the stored reading 84.0 °C and the stored status ONLINE, both marked
`[RETAINED]`. That was about 4.3 s before the next reading (#37 at 16:42:00.693).

![Retained message: restarted dashboard receives the last temperature and status at once](../evidence/screenshots/partA_retained_restart.png)

`dashboard_subscriber.log`:

```text
2026-12-01 16:41:50.689 [dashboard] [LIVE]     TEMPERATURE 88.7 C   (topic factory/line3/temperature, QoS 1)
2026-12-01 16:41:52.698 [dashboard] Ctrl+C received, disconnecting
2026-12-01 16:41:52.698 [dashboard] disconnected: Normal disconnection

===== dashboard_subscriber started 2026-12-01 16:41:56.365 =====
2026-12-01 16:41:56.373 [dashboard] connected to localhost:1883 as 'line3-dashboard'
2026-12-01 16:41:56.373 [dashboard] subscribed to factory/line3/temperature (QoS 1), factory/line3/status (QoS 1)
2026-12-01 16:41:56.373 [dashboard] [RETAINED] TEMPERATURE 84.0 C   (topic factory/line3/temperature, QoS 1)
2026-12-01 16:41:56.373 [dashboard] [RETAINED] STATUS      ONLINE   (topic factory/line3/status, QoS 1)
2026-12-01 16:42:00.693 [dashboard] [LIVE]     TEMPERATURE 94.9 C   (topic factory/line3/temperature, QoS 1)
```

`sensor_publisher.log` (the reading the dashboard missed while it was stopped):

```text
2026-12-01 16:41:55.691 [sensor] #36 published 84.0 to factory/line3/temperature (QoS 1, retain=True, mid=37)
```

Because every reading is retained (§2.5), the restarted dashboard received the **latest** value,
exactly the one it had missed, not a stale first reading.

#### Last Will on an ungraceful disconnect (procedure step 10)

`kill_publisher.ps1` force-killed the publisher, so it never sent an MQTT DISCONNECT. The broker
published the retained `offline` Last Will on its behalf, and **both** subscribers received it
8 ms after the kill command, although the publisher sent nothing.

![Last Will: OFFLINE in both subscriber windows after the hard kill](../evidence/screenshots/partA_lwt.png)

```text
2026-12-01 16:42:10.694  sensor_publisher.py hard-killed (no MQTT DISCONNECT sent).        <- kill_publisher.ps1
2026-12-01 16:42:10.696 [sensor] #39 published 64.4 to factory/line3/temperature (QoS 1, retain=True, mid=40)   <- last line, no disconnect
2026-12-01 16:42:10.702 [dashboard] [LIVE]     STATUS      OFFLINE   (topic factory/line3/status, QoS 1)
2026-12-01 16:42:10.702 [alert] ALERT factory/line3 sensor OFFLINE (live)
```

The kill timestamp is taken just before the processes are stopped, so reading #39 still went out
2 ms later, while the kill was taking effect. The publisher log ends there with no
`clean disconnect` line, and its window drops straight to the prompt. The Last Will arrived after
8 ms, not after the 15 s keep-alive timeout; §2.5 explains why on Windows.

#### Clean disconnect: no Last Will (Expected Observations)

As a control, the publisher was restarted and then stopped with a clean Ctrl+C, which sends an
MQTT DISCONNECT. The broker discarded the Last Will: **no `offline` reached either subscriber**
during the following 8 s, or until both subscribers were stopped 24 s later. The status stays
`online`.

![Clean disconnect: no OFFLINE in either subscriber](../evidence/screenshots/partA_clean_disconnect.png)

```text
2026-12-01 16:42:33.707 [sensor] published 'online' to factory/line3/status (retain=True)
2026-12-01 16:42:38.710 [sensor] #2 published 76.9 to factory/line3/temperature (QoS 1, retain=True, mid=3)
2026-12-01 16:42:38.710 [dashboard] [LIVE]     TEMPERATURE 76.9 C   (topic factory/line3/temperature, QoS 1)
2026-12-01 16:42:38.710 [alert] ok    factory/line3/temperature = 76.9 (live)
2026-12-01 16:42:40.305 [sensor] Ctrl+C received
2026-12-01 16:42:40.305 [sensor] clean disconnect -> broker will NOT publish the LWT
2026-12-01 16:42:40.306 [sensor] disconnected: Normal disconnection
2026-12-01 16:43:04.936 [dashboard] Ctrl+C received, disconnecting   <- next dashboard line: no OFFLINE in between
2026-12-01 16:43:07.955 [alert] Ctrl+C received, disconnecting       <- next alert line: no OFFLINE in between
```

Together, the last two subsections reproduce the Expected Observation that an ungraceful
termination triggers the Last Will, while a clean disconnect does not.

#### Web dashboard (optional extra)

An optional browser dashboard (`part_a_mqtt/web_dashboard/`) shows the same three behaviours live.
It is one more subscriber on `factory/#`, and it does not change the required scripts.

| | |
|---|---|
| Live view during normal operation | `evidence/screenshots/dashboard_live_monitor.png` |
| LWT received: status OFFLINE and notification | `evidence/screenshots/dashboard_lwt_offline.png` |

### 2.5 Design decisions and observations

- **Retained readings.** The publisher retains every temperature reading, not only the first.
  This still satisfies procedure step 5 (the first reading is retained) and matches the Expected
  Observations, where a restarted dashboard shows the *last* retained reading rather than a stale
  first one. The literal behaviour is available with `--retain-first-only`.
- **The alert subscriber also subscribes to `factory/+/status`.** Step 7 subscribes it only to
  `factory/+/temperature`, but step 10 expects *both* subscribers to receive the LWT. It now
  prints `ALERT factory/line3 sensor OFFLINE` on a live `offline`. That is exactly the "explicit
  offline event that the alerting service can act on" in Section 4.4.
- **Ungraceful disconnect on Windows.** Killing the publisher with `Stop-Process -Force` ends the
  process, and Windows closes its TCP socket. The broker sees the connection drop without an MQTT
  DISCONNECT packet and publishes the LWT **immediately**, rather than after the keep-alive timer
  expires (1.5 × keep-alive = 15 s here), as described in procedure step 10. Both are ungraceful
  disconnects and both trigger the LWT. The keep-alive path is the one seen when the network
  disappears silently (power loss, radio failure) and no socket close ever reaches the broker.
- **Retain flag on live delivery.** A subscriber that is already connected receives retained
  messages with `retain = 0`. Only a subscriber that joins later sees `retain = 1`. This is
  standard MQTT behaviour, and it is how the logs tell `[LIVE]` and `[RETAINED]` apart.
- **One client ID per connection.** The broker allows one connection per client ID. Two clients
  with the same ID keep disconnecting each other. We hit this with two copies of the web
  dashboard, so each dashboard instance now generates a unique ID.

### 2.6 Lab Task 1: second sensor and the `factory/line3/+` filter

A second publisher, `part_a_mqtt/extensions/humidity_publisher.py` (client
`line3-humidity-sensor`), sends 30–80 %RH to `factory/line3/humidity` every 5 s at QoS 1. The
alert subscriber is started with the wider filter, and no other code needs to change:

```powershell
python part_a_mqtt/alert_subscriber.py --topic factory/line3/+
python part_a_mqtt/extensions/humidity_publisher.py
```

- **Threshold logic unchanged.** The 90 °C threshold is compared only with `*/temperature`
  topics. Humidity is received and logged, but never compared with a temperature threshold:
  95 %RH would otherwise have raised a false "ALERT".
- **No duplicate status.** `factory/line3/+` already matches `factory/line3/status`. Mosquitto 2
  delivers one copy per matching subscription, so the subscriber does not add the separate
  `factory/+/status` filter in this mode. Otherwise the Last Will would arrive twice.
- **No Last Will on the humidity sensor.** `factory/line3/status` belongs to the temperature
  sensor, and a second Last Will on that topic would make one sensor's crash look like the
  other's.

Test run on a separate broker instance (port 1884, so the recorded demo on 1883 was not
disturbed), from the alert subscriber's log:

```text
2026-12-01 16:19:53.202 [alert] subscribed to factory/line3/+ (QoS 1), threshold 90.0
2026-12-01 16:19:55.199 [alert] rcvd  factory/line3/humidity = 75.9 (live)
2026-12-01 16:19:55.213 [alert] status factory/line3 = online (live)
2026-12-01 16:19:55.213 [alert] ok    factory/line3/temperature = 61.6 (live)
2026-12-01 16:19:56.202 [alert] rcvd  factory/line3/humidity = 53.5 (live)
2026-12-01 16:19:56.216 [alert] ok    factory/line3/temperature = 84.9 (live)
...
2026-12-01 16:20:01.236 [alert] rcvd  factory/line3/humidity = 53.1 (live)
2026-12-01 16:20:01.237 [alert] ok    factory/line3/temperature = 89.7 (live)
```

One subscription delivers both measurements and the status of line 3. All 8 humidity and 8
temperature readings arrived. The alert path for temperatures above 90 °C, and the guarantee
that humidity never alerts, are covered by `tests/test_alert_subscriber.py`.

### 2.7 Lab Tasks 2 and 3: QoS under a crash and under an outage

`part_a_mqtt/extensions/qos_experiments.py` automates both tasks. It runs its **own** Mosquitto
instance on port 1884, because Task 3 has to kill the broker, and the demo broker on 1883 must
not be touched. The publisher under test is the real `sensor_publisher.py` with
`--qos 0|1|2`. A counting subscriber uses the same QoS, and leftover retained messages are cleared
before every trial. Measured on 1 December 2026, 10 trials per case; full output in
`evidence/outputs/lab_tasks_2_3.txt`.

**Lab Task 2: the reading sent just before an ungraceful disconnect**

| QoS | A. `sensor_publisher.py` hard-killed right after it logs a reading | B. client crashes immediately after `publish()` | B. client crashes 50 ms after `publish()` |
|---|---:|---:|---:|
| 0 | 10/10 | 3/10 | 10/10 |
| 1 | 10/10 | 4/10 | 10/10 |
| 2 | 10/10 | **0/10** | 10/10 |

- **A:** by the time the publisher logs a reading, the packet is already in the operating system's
  TCP buffer. The OS delivers it even though the process is killed, so the final reading arrived
  at every QoS.
- **B, immediate crash:** `publish()` only queues the message for paho's network thread. If the
  process dies first, the message is lost **at any QoS**. QoS retries (re-sending a PUBLISH until
  it is acknowledged) need a living client with its session, and a crashed client with a clean
  session cannot retry. **QoS 2 lost every message.** MQTT 3.1.1 lets the broker forward a QoS 2
  message only once the exactly-once handshake has gone far enough, and Mosquitto forwards it on
  the publisher's PUBREL. A publisher that crashes mid-handshake never sends PUBREL, so the
  message is never delivered.
- **Conclusion:** QoS protects delivery *between* live endpoints. It cannot save a reading that a
  crashing device never sent. That is why the LWT matters: it turns the crash itself into a
  delivered `offline` event.

**Lab Task 3: unreliable network (broker killed 5 s into a 40-reading run at 0.5 s intervals,
restarted 3 s later)**

| QoS | Published | Received | Lost | Deliveries incl. duplicates |
|---|---:|---:|---:|---:|
| 0 | 40 | 34 | **6** | 34 |
| 1 | 40 | 40 | **0** | 40 |

- **QoS 0:** a reading published while the connection is down is simply dropped
  (fire-and-forget). 6 readings match the 3 s outage plus the reconnect time at 0.5 s per
  reading.
- **QoS 1:** paho keeps unacknowledged QoS 1 messages and sends them after reconnecting, so
  nothing was lost. No duplicates arrived in this run, though at-least-once delivery allows them.
- **Caveat:** both clients use clean sessions, and the broker runs without persistence. QoS 1
  worked here because the subscriber reconnected before the publisher's queued messages were
  flushed. A subscriber that came back later would have missed them. A persistent subscriber
  session (`clean_session=False`) plus broker persistence is the robust design for a real outage.

---

## 3. Part B — LPWAN link-budget comparison

### 3.1 Scenario (procedure step 11)

200 soil-moisture/temperature sensors on a 25 km² farm. Each sends a 12-byte reading every
30 minutes (17,520 reports per year) over at most 8 km to the gateway or base station. The target
is 5 years on a 3.6 V, 19,000 mAh primary lithium battery. There is **no cellular coverage
nearby**, and the farm prefers to **avoid per-device fees** at 200-unit scale.

### 3.2 Method

| Quantity | Formula |
|---|---|
| Maximum Coupling Loss | MCL = P<sub>tx</sub> − receiver sensitivity |
| Path loss (log-distance) | PL(d) = PL(d<sub>0</sub>) + 10 · n · log<sub>10</sub>(d / d<sub>0</sub>), PL(1 km) = 91.5 dB, n = 3.5 |
| Coverage margin | margin = MCL − PL(8 km) |
| Charge per report | (I<sub>active</sub> · t<sub>active</sub> + I<sub>sleep</sub> · (1800 s − t<sub>active</sub>)) / 3600 |
| Battery life | 19,000 mAh / (mAh per report × 17,520) |

**Path loss at 8 km:** 91.5 + 10 × 3.5 × log<sub>10</sub>(8) = 91.5 + 31.6 = **123.1 dB**.
(91.5 dB is the free-space loss at 1 km and 900 MHz.)

**LoRa SF12 time on air** (Semtech formula). The PHY payload is the 12-byte reading plus 13 bytes
of LoRaWAN overhead (MHDR 1 + DevAddr 4 + FCtrl 1 + FCnt 2 + FPort 1 + MIC 4) = 25 bytes, sent at
125 kHz, CR 4/5, with an 8-symbol preamble, CRC on and low-data-rate optimisation on.

- Symbol time T<sub>sym</sub> = 2<sup>12</sup> / 125,000 = 32.768 ms
- Preamble = (8 + 4.25) × 32.768 = 401.4 ms
- Payload symbols = 8 + ⌈(8·25 − 4·12 + 28 + 16) / (4·(12 − 2))⌉ × 5 = 8 + ⌈196/40⌉ × 5 = 33 → 1,081.3 ms
- **Time on air = 1,482.8 ms**

### 3.3 Assumptions

The brief gives transmit powers and sensitivities. It does not give currents or active times, so
those are assumptions. Each one is documented with its source and a confidence level in
[`part_b_link_budget/assumptions.md`](../part_b_link_budget/assumptions.md).

| Technology | Tx (dBm) | Sens. (dBm) | Active (mA) | Active (s) | Sleep (µA) |
|---|---:|---:|---:|---:|---:|
| NB-IoT | 23 | −129 | 220 | 2.000 | 2.7 |
| LTE-M (CE Mode B) | 23 | −125 | 250 | 3.000 | 2.7 |
| LoRaWAN SF12 | 14 | −137 | 45 | 1.483 | 1.6 |

- **NB-IoT and LTE-M sleep current (2.7 µA)** is the PSM floor from the nRF9160 datasheet.
- **NB-IoT's 2 s active time** is about twice the measured energy of an NB-IoT uplink in good
  coverage. The extra allows for coverage-enhancement repetitions.
- **LTE-M's 250 mA and 3 s** are our assumption, following the brief's statement that LTE-M has
  the higher transmit current. See §3.8 for how much this matters.

### 3.4 Results (n = 3.5, 8 km)

| Technology | MCL (dB) | Path loss (dB) | Margin (dB) | Max range (km) | mAh / year | Battery (years) |
|---|---:|---:|---:|---:|---:|---:|
| NB-IoT | 152.0 | 123.1 | **+28.9** | 53.5 | 2,165 | **8.8** |
| LTE-M (CE-B) | 148.0 | 123.1 | **+24.9** | 41.1 | 3,674 | **5.2** |
| LoRaWAN SF12 | 151.0 | 123.1 | **+27.9** | 50.1 | 339 | **56.1** |

![Coverage margin at 8 km](../evidence/outputs/chart_coverage_margin.png)

![Estimated battery life with the 5-year target](../evidence/outputs/chart_battery_life.png)

**LoRaWAN feasibility checks (EU868):**
- Duty cycle per device is 0.082 % against a 1 % limit.
- The 12-byte payload is within the 51-byte maximum at SF12.
- With 200 devices on an 8-channel gateway, the pure-ALOHA load is G = 0.021 per channel, so about
  96 % of uplinks are collision-free.

### 3.5 Comparison with the brief's Expected Observations

| Expected observation | Our result |
|---|---|
| All three close the link with a positive margin | Yes: +28.9, +24.9 and +27.9 dB |
| NB-IoT and LoRaWAN deepest, LTE-M smallest | Yes |
| Battery life diverges more than margin; LTE-M shortest | Yes: margins span 4 dB, battery life spans 5.2 to 56.1 years; LTE-M is shortest |
| Battery life and coverage margin do not favour the same technology | Yes: NB-IoT has the best margin, LoRaWAN the best battery life |

### 3.6 Justification for the recommendation (procedure step 14)

The numbers alone do not separate the candidates. NB-IoT, LTE-M (CE Mode B) and LoRaWAN SF12 all
close the 8 km rural link with 25–29 dB of margin, and all three exceed the 5-year battery target
under our assumptions. NB-IoT meets it comfortably (8.8 years) and LTE-M only just (5.2 years),
while LoRaWAN, at about 56 years, is limited in practice by the battery's shelf life rather than
by its radio. The
Section 4.3 decision axes settle the choice. On **infrastructure ownership**, NB-IoT and LTE-M are
carrier services, and the brief states there is no cellular coverage near the farm, so their link
budgets assume a base station that does not exist. LoRaWAN gateways can be bought and installed by
the farm itself. On **cost per device**, the cellular options carry a recurring subscription for
each of the 200 sensors, which the farm wants to avoid, while LoRaWAN needs only a one-off gateway
investment. **Data rate** (12 bytes per 30 minutes) and **mobility** (stationary sensors) do not
favour any option. **LoRaWAN is therefore the recommended technology**, with SF12 giving
comfortable margin at 8 km. Its duty cycle (0.08 %) and its channel load for 200 devices are well
within EU868 limits.

### 3.7 Lab Tasks 5 and 6

**Lab Task 5: 5G RedCap** (`--redcap`). We used representative values: 23 dBm and −117 dBm,
giving an MCL of 140 dB, comparable to legacy LTE. Active current is 300 mA for 2 s and sleep is
5 µA. RedCap closes the link with +16.9 dB and lasts about 6.4 years. Like NB-IoT and LTE-M, it
needs operator coverage and per-device subscriptions, so it does not change the recommendation.

**Lab Task 6: path-loss exponent** (`--sweep`)

| n | PL @ 8 km (dB) | NB-IoT | LTE-M (CE-B) | LoRaWAN SF12 | 5G RedCap |
|---|---:|---:|---:|---:|---:|
| 2.5 (near line-of-sight) | 114.1 | +37.9 | +33.9 | +36.9 | +25.9 |
| 3.0 | 118.6 | +33.4 | +29.4 | +32.4 | +21.4 |
| 3.5 (open rural, brief) | 123.1 | +28.9 | +24.9 | +27.9 | +16.9 |
| 4.0 (dense clutter) | 127.6 | +24.4 | +20.4 | +23.4 | +12.4 |

![Coverage margin vs path-loss exponent](../evidence/outputs/chart_margin_vs_n.png)

Raising n from 2.5 to 4.0 adds 13.5 dB of path loss at 8 km, so every margin falls by the same
13.5 dB. The maximum range falls from 240 km to 31 km for LoRaWAN, for example. Because all
technologies face the same path loss, **the ranking by margin never changes**, and every option
still closes the link at n = 4.0. The recommendation is therefore not sensitive to this
assumption: it rests on infrastructure ownership and cost, which do not depend on n.

### 3.8 Lab Task 4: fleet-tracked shipping container (written answer)

**Scenario** (Section 4.3, scenario 2). A container needs periodic location updates, ideally with
shock and temperature telemetry, across a multi-country journey by truck, rail and open ocean.
At sea there is no terrestrial cellular coverage at all.

**Recommended design.** Follow the unit's reasoning and combine technologies rather than pick
one:

| Leg | Technology | Why (Section 4.3 axes) |
|---|---|---|
| Truck and rail, across borders | **LTE-M** (or **5G RedCap** where deployed) | full cellular mobility and handover; roaming agreements across countries and carriers; low-to-moderate data rate is enough for location and telemetry |
| Ocean crossing | **NB-IoT-class satellite IoT / NTN** messaging (3GPP Rel-17 non-terrestrial networks, Section 4.5) | the only link available where no tower exists; low-rate messaging suits periodic position reports |
| Ruled out | LoRaWAN, short-range radios | no gateways along a global route; limited mobility; no handover |

**Why a single-distance link budget cannot justify this choice.** Part B worked because the farm
has one fixed geometry: stationary sensors, a known maximum distance of 8 km, and one terrestrial
path-loss model. None of that holds for a container:

1. **There is no single distance.** The container moves continuously. Its distance to the
   nearest cell varies from metres in a port to "no cell at all" mid-ocean. A margin at one
   distance says nothing about coverage along the route.
2. **At sea there is no terrestrial base station at any distance,** so a terrestrial link budget
   is undefined there. Even a huge margin for LTE-M is meaningless without a tower.
3. **The satellite leg needs a different model.** The step-12 model (log-distance, n = 3.5 from
   a 1 km reference over rural ground) describes a terrestrial path. A satellite link is
   essentially free-space propagation over hundreds of km (LEO) to about 36,000 km (GEO). It
   depends on satellite antenna gain, elevation angle, Doppler shift and extended timing advance.
   Each segment needs its own budget.
4. **The deciding axes are not in a link budget.**
   - Mobility and handover, roaming across carriers, and coverage availability over time
     (including satellite pass windows for LEO) decide this case.
   - Infrastructure is carrier- and satellite-operator-provided, so cost per device is a
     subscription. That is acceptable for one high-value asset, unlike 200 cheap farm sensors.
5. **Energy depends on which link is in use,** so a single battery estimate is wrong too.
   Satellite transmissions cost more energy per message than terrestrial ones. The truck leg may
   even supply vehicle power.

Coverage *availability along the route* and *mobility*, not coverage *margin at a distance*,
are what justify LTE-M/RedCap plus satellite IoT here.

### 3.9 Limitations

- **The battery result for LTE-M depends on our current assumption.** With the nRF9160's Cat-M1
  average current (~115 mA) instead of 250 mA, LTE-M would last about 11 years and would no longer
  be the shortest. The recommendation does not change, because it rests on coverage availability
  and fees.
- **Not modelled:** battery self-discharge and derating, sensor and MCU energy, and LoRaWAN Class A
  receive windows (about 3 % extra energy per report). Each of these shortens real battery life.
- **A single-distance, single-exponent link budget ignores** shadowing, fading margins, antenna
  gains and gateway placement. Real LoRaWAN coverage depends entirely on where the farm puts its
  gateways.
- All six Lab Tasks are covered: Lab Task 1 in §2.6, Lab Tasks 2–3 in §2.7, Lab Task 4 in §3.8,
  Lab Tasks 5–6 in §3.7.

---

## 4. Testing and reproducibility

- **57 automated tests** (`pytest`): 56 unit tests plus 1 end-to-end MQTT test.
  - The Part B formulas are checked against values worked out by hand, including the LoRa time on
    air (1,482.752 ms for 25 bytes at SF12, and a second known SF7 case).
  - The ranking and recommendation are checked against the brief's Expected Observations.
  - The alert subscriber's routing is tested, including Lab Task 1.
  - The dashboard's message handling and web API are tested.
- **End-to-end test** (`tests/test_integration_mqtt.py`): it runs the three real Part A scripts
  against a real broker and checks fan-out to both subscribers, no LWT on a clean exit, retained
  delivery to a late subscriber, and the LWT reaching both subscribers after a hard kill. It
  runs only when `RUN_MQTT_INTEGRATION=1`, so a local `pytest` never publishes to a demo broker.
- **Continuous integration:** GitHub Actions (`.github/workflows/ci.yml`) installs Mosquitto on
  Ubuntu and runs all 57 tests and the Part B command line on every push.
- **Regenerating outputs:**
  - Part B: `python part_b_link_budget/link_budget_compare.py --redcap --sweep` (text, CSV and three
    charts in `evidence/outputs/`).
  - Lab Tasks 2–3: `python part_a_mqtt/extensions/qos_experiments.py`.
- **Pinned versions:** Python 3.12, paho-mqtt 2.2.0, NumPy 2.5.5, Matplotlib 3.11.2,
  Flask 3.1.3, pytest 9.2.0.

## 5. Final checklist

**Done**

| Item | Where |
|---|---|
| Three Part A scripts with topics, QoS 1, retained messages and LWT exactly as in procedure steps 3–7 | `part_a_mqtt/` |
| Evidence of normal operation, the retained message on a late subscriber and the LWT on an ungraceful disconnect, from one recorded run, cross-checked across the three logs | §2.4, `evidence/logs/`, `evidence/screenshots/partA_*.png` |
| Control: a clean disconnect sends no LWT | §2.4, `partA_clean_disconnect.png` |
| Part B script: MCL, path loss, margins, battery life, comparison table | `part_b_link_budget/`, §3.4 |
| Justification against the numbers and all six Section 4.3 axes | §3.6 |
| Assumptions documented with sources and confidence levels | `part_b_link_budget/assumptions.md` |
| Lab Tasks 1–6 | §2.6, §2.7, §3.7, §3.8 |
| Results checked against every Expected Observation | §3.5 (Part B), §2.4 (Part A) |
| Tests, end-to-end MQTT test, CI | §4 |
| Optional web dashboard | `part_a_mqtt/web_dashboard/`, §2.4 |

**Not done or open**

| Item | Status |
|---|---|
| LWT through the **keep-alive timeout** (no socket close, e.g. a pulled network cable) | Explained (§2.5), not demonstrated. On Windows a killed process always closes its socket, so the LWT arrived in 8 ms instead of about 15 s. |
| Some datasheet values | The SX1262 transmit current at +14 dBm and the 3GPP TR 36.888 / 38.875 figures are cited but were not checked against the original documents (marked in `assumptions.md`). They do not affect the recommendation. |
| Battery model | No self-discharge, MCU energy or LoRaWAN receive windows (§3.9). LTE-M's place as shortest-lived depends on its assumed current. |
| Lab Task 4 | Written analysis only; no second link-budget calculation for the satellite leg. |
| Lab Tasks 2–3 | One measured run of 10 trials per case. The "crash immediately" counts vary between runs by nature. |
| PDF version of this report | Not produced here; this Markdown converts directly. |

## 6. References

- CE80762 *Mobile Communications*, Unit 4 lecture notes, Sections 4.2–4.4, and *Mini Projects*,
  Mini Project 4.1 (course materials, not included in the repository).
- OASIS, *MQTT Version 3.1.1* (retained messages §3.3.1.3, Will message §3.1.2.5, subscription
  replacement §3.8.4).
- Semtech, *SX1261/2 Data Sheet* and *AN1200.13 LoRa Modem Designer's Guide* (time-on-air formula).
- LoRa Alliance, *LoRaWAN 1.0.x Specification* and *RP002 Regional Parameters* (EU868).
- Nordic Semiconductor, *nRF9160 Product Specification*, modem current consumption.
- *arXiv:2004.07127* (measured NB-IoT energy per packet); *arXiv:2106.13286* (NB-IoT and LTE-M
  battery lifetime model).
- 3GPP TR 36.888 (low-cost MTC / LTE coverage baseline); 3GPP TR 38.875 (NR RedCap).
- Full source list with confidence levels: `part_b_link_budget/assumptions.md`.
