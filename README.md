# Unit 4 Mini Projects 4.1–4.3: MQTT, LPWAN and IoT Connectivity

[![CI](https://github.com/Croixfx/mc-unit4-mini-projects/actions/workflows/ci.yml/badge.svg)](https://github.com/Croixfx/mc-unit4-mini-projects/actions/workflows/ci.yml)

**CE80762 Mobile Communications, Unit 4 · Group 3 · UR-CST**

## Team — Group 3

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

## Projects

| # | Project | Result | Write-up |
|---|---|---|---|
| 4.1 | MQTT pub/sub + LPWAN link budget | LoRaWAN (SF12) | [Report](docs/report.md) |
| 4.2 | IoT technology selector | 4/4 scenarios match | [Methodology](mp4_2_selector/METHODOLOGY.md) · [Results](mp4_2_selector/results.md) |
| 4.3 | Multi-sensor MQTT dashboard | Recorded run | [Report](mp4_3_dashboard/REPORT_pubsub_vs_request_response.md) · [Logs](evidence/mp4_3/) |

- **4.1:** Part A is one sensor publisher with dashboard and alert subscribers, showing topics,
  wildcards, QoS 1, a retained message and an LWT. Part B compares NB-IoT, LTE-M and LoRaWAN
  for 200 farm sensors at 8 km.
- **4.2:** rule-based, weighted scoring of NB-IoT, LTE-M, LoRaWAN, 5G RedCap and BLE/Zigbee on
  the six Section 4.3 axes.
- **4.3:** 3+ sensors and one `plant1/#` aggregator, with per-topic alerts, a retained message,
  an LWT, and a new topic picked up with no code change.

> The brief and lecture notes (Unit 4) are course materials and are not included here.

## Maintainers

- **Owner:** Jean de la Croix NIYONKURU (jeanniyonkuru29@gmail.com)
- **Contributor:** Fabrice NDAYISABA ([@EngineerFabrice](https://github.com/EngineerFabrice))

## Quick start (Windows, PowerShell)

Requirements: Python 3.12, and Mosquitto 2.x on `localhost:1883` (tested with 2.1.4 as a Windows
service). A step-by-step guide is in [`Unit4_MiniProjects_Guide.txt`](Unit4_MiniProjects_Guide.txt).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

.\scripts\run_demo.ps1 -ClearRetained -ClearLogs                     # 4.1 Part A demo (3 windows)
python part_b_link_budget/link_budget_compare.py --redcap --sweep   # 4.1 Part B tables + charts
python mp4_2_selector/iot_selector.py --all                         # 4.2 ranked scenarios
.\scripts\run_mp4_3_demo.ps1 -ClearRetained -ClearLogs              # 4.3 full timed demo
pytest                                                              # tests
```

## 4.1 Part A — MQTT

`run_demo.ps1` opens the three scripts in separate windows, subscribers first. Each script also
appends its output to `evidence/logs/<script>.log`.

| Step | Do | You see |
|---|---|---|
| 8. Normal operation | nothing | every reading in the dashboard; `ALERT` lines only above 90 °C |
| 9. Retained message | restart the dashboard (below) | latest reading and status at once, marked `[RETAINED]` |
| 10. Last Will | `.\scripts\kill_publisher.ps1` | `OFFLINE` in both windows, published by the broker |

To restart the dashboard for step 9, press Ctrl+C in its window and run:

```powershell
& '.venv\Scripts\python.exe' 'part_a_mqtt\dashboard_subscriber.py'
```

| Script | Role |
|---|---|
| `sensor_publisher.py` | client `line3-temp-sensor`: LWT, retained `online`, a reading every 5 s |
| `dashboard_subscriber.py` | temperature + status, one line per event, `[LIVE]` / `[RETAINED]` |
| `alert_subscriber.py` | `factory/+/temperature` + `factory/+/status`, alerts on threshold or `offline` |
| `config.py` | all shared values; broker via `MQTT_HOST` / `MQTT_PORT` |

All four are in `part_a_mqtt/`. Options: the publisher takes `--qos --interval --count
--retain-first-only`, and the alert subscriber takes `--threshold --topic`.

**Recorded evidence:** `evidence/logs/` and `evidence/screenshots/partA_*.png`, explained in
report §2.4.

## 4.1 Part B — LPWAN link budget

```powershell
python part_b_link_budget/link_budget_compare.py                   # NB-IoT, LTE-M, LoRaWAN
python part_b_link_budget/link_budget_compare.py --redcap --sweep  # + 5G RedCap, n = 2.5..4.0
```

| Option | Meaning |
|---|---|
| `--redcap` | add 5G RedCap (Lab Task 5) |
| `--sweep` | path-loss exponent n = 2.5–4.0 (Lab Task 6) |
| `--out DIR` | output folder (default `evidence/outputs`) |
| `--no-save` | print only |

Outputs in `evidence/outputs/`:
- `part_b_output.txt`: every table, in Markdown
- `part_b_results.csv`: all the numbers
- `chart_coverage_margin.png`, `chart_battery_life.png`, `chart_margin_vs_n.png`

The currents and active times are assumptions, because the brief does not give them. Each one is
documented with its source and a confidence level in
[`assumptions.md`](part_b_link_budget/assumptions.md).

## 4.1 Lab Tasks

| Task | How | Report |
|---|---|---|
| 1. Humidity sensor, `factory/line3/+` | commands below | §2.6 |
| 2. Crash at QoS 0 / 2 | `qos_experiments.py` | §2.7 |
| 3. Outage, QoS 0 vs 1 | `qos_experiments.py` | §2.7 |
| 4. Shipping container | written answer | §3.8 |
| 5. 5G RedCap | `--redcap` | §3.7 |
| 6. Path-loss sweep | `--sweep` | §3.7 |

```powershell
# Task 1
python part_a_mqtt/alert_subscriber.py --topic factory/line3/+
python part_a_mqtt/extensions/humidity_publisher.py
# Tasks 2-3 (runs its own broker on port 1884; results in evidence/outputs/lab_tasks_2_3.txt)
python part_a_mqtt/extensions/qos_experiments.py
```

## 4.2 — IoT connectivity technology selector

No broker needed.

```powershell
python mp4_2_selector/iot_selector.py --all                    # 4 Section 4.3 scenarios + ours
python mp4_2_selector/iot_selector.py --all --only water --only container   # just some scenarios
python mp4_2_selector/iot_selector.py --all --markdown mp4_2_selector/results.md
python mp4_2_selector/iot_selector.py --interactive            # enter a new scenario
python mp4_2_selector/iot_selector.py --msg-bytes 12 --interval-s 1800 --coverage long_range_rural `
    --battery-years 5 --mobility stationary --ownership self --cost 4 --weight battery=2
```

- **Capability matrix:** transcribed from the Unit 4 Decision Summary Table. The table wording is
  quoted next to every value in `iot_selector.py`.
- **Score:** a weighted mean of the per-axis fits (0–100), plus constraint rules (handover penalty,
  self-owned bonus, short-range, a coverage knock-out).
- **Justification:** each ranking line names the axes and rules that drove it.
- **Validation:** all four Section 4.3 scenarios give the notes' top pick. The new Group 3 scenario
  (a Kigali e-moto taxi tracker) and a cross-check against the 4.1 farm (→ LoRaWAN) are also in
  [`results.md`](mp4_2_selector/results.md).

![4.2 selector: smart water meter and shipping container](evidence/screenshots/mp4_2_selector_water_container.png)

More runs: [factory + wearable](evidence/screenshots/mp4_2_selector_factory_wearable.png) ·
[e-moto + 4.1 farm](evidence/screenshots/mp4_2_selector_emoto_farm.png) ·
[custom scenario from options](evidence/screenshots/mp4_2_selector_custom_scenario.png)

## 4.3 — Multi-sensor MQTT monitoring

```powershell
.\scripts\run_mp4_3_demo.ps1 -ClearRetained -ClearLogs     # add -Hidden -StopAtEnd to record unattended
```

The script runs the whole sequence: the aggregator, then 3 sensors, then a new humidity sensor
after 20 s, then a late subscriber, then a hard kill (LWT), then a final summary. Or start the
parts by hand:

```powershell
python mp4_3_dashboard/aggregator.py
python mp4_3_dashboard/sensor.py plant1/lineA/temperature --min 70 --max 95 --interval 3 --lwt --retain
python mp4_3_dashboard/sensor.py plant1/lineA/vibration   --min 2  --max 8  --interval 4
python mp4_3_dashboard/sensor.py plant1/lineB/temperature --min 60 --max 92 --interval 5
python mp4_3_dashboard/sensor.py plant1/lineB/humidity    --min 40 --max 90 --interval 4   # new topic, later
python mp4_3_dashboard/late_subscriber.py                                                 # retained demo
```

| Brief requirement | Evidence in `evidence/mp4_3/` |
|---|---|
| 2–3 publishers, shared hierarchy, QoS 1 | `sensor_*.log` |
| One wildcard aggregator (`plant1/#`) | `aggregator.log`, `readings.csv` |
| Per-topic thresholds | `ALERT` / `CLEAR` lines in `aggregator.log` |
| Retained message, late subscriber | `late_subscriber.log`: 2 `[RETAINED]`, then live |
| LWT on a hard kill | `aggregator.log`: `-> OFFLINE` |
| New topic, no code change | `aggregator.log`: `NEW TOPIC discovered` |
| 500–800-word report | [Report](mp4_3_dashboard/REPORT_pubsub_vs_request_response.md) (about 760 words) |

**Aggregator:** a summary at 13:45:52.02, the sensor's last reading at 52.109, then the broker's
LWT `OFFLINE` at 52.822. The next summary marks the sensor `offline`.

![4.3 aggregator: LWT OFFLINE after the hard kill](evidence/screenshots/mp4_3_aggregator_lwt_offline.png)

**Late subscriber:** exactly 2 `[RETAINED]` messages at once, then live messages only.

![4.3 late subscriber: retained messages](evidence/screenshots/mp4_3_late_subscriber_retained.png)

More: [aggregator picks up the new humidity topic](evidence/screenshots/mp4_3_aggregator_new_topic.png) ·
[the killed sensor's window](evidence/screenshots/mp4_3_sensor_killed.png) ·
[the new humidity sensor](evidence/screenshots/mp4_3_sensor_new_humidity.png)

## Web dashboard (optional extra: all three mini projects)

A browser view of both parts of 4.1. It is one more MQTT subscriber on `factory/#`: it does not
change the required scripts, and it reuses `config.py` and the Part B functions. It works
offline, because Chart.js is included in the repository.

```powershell
.\scripts\run_dashboard.ps1        # or: python part_a_mqtt/web_dashboard/app.py  ->  http://localhost:5000
```

- **Live Monitor:** sensor ONLINE/OFFLINE with a notification when the LWT arrives, gauge, last
  60 readings, alerts, and an event log with RETAINED badges.
- **LPWAN Comparison:** results with pass/fail, formulas, charts, a slider for n, a RedCap toggle,
  and the Section 4.3 decision matrix.
- **Screenshots:** `evidence/screenshots/dashboard_*.png`.

The same app has a tab for each of the other two mini projects, so all three can be presented
from one browser window (`http://localhost:5000/selector` and `/plant`):

- **4.2 Tech Selector:** pick one of the six scenarios or change any input or axis weight; the
  ranking, the rules that fired, the axis-fit table and the Unit 4 answer update at once. Every
  score comes from `iot_selector.py`, so the page and the command line always agree.
- **4.3 Plant Monitor:** a second subscriber with one `plant1/#` subscription. Each topic gets
  a card the first time it appears (the humidity sensor shows up as **NEW TOPIC**), with its own
  threshold, ALERT/CLEAR, sensor status from the LWT, and a summary table. A small calculator
  compares S × C polling flows with S + C MQTT connections. Run it alongside
  `.\scripts\run_mp4_3_demo.ps1`.
- **Demo controls (Live Monitor and Plant Monitor):** buttons that start each sensor script,
  stop it cleanly (Ctrl+C, DISCONNECT, no Last Will) or kill it (no DISCONNECT, the broker
  publishes the Last Will), with LWT / retain / QoS switches and a *Clear retained* button.
  Only the computer running the dashboard can use them, and sensors started this way log to a
  temporary folder, never to `evidence/`.
- **New subscriber (Live Monitor and Plant Monitor):** each click connects a brand-new MQTT
  client (`late-subscriber-1`, `-2`, ...) for 12 s and lists what the broker sends it, with
  timings: retained topics arrive within milliseconds, flagged RETAINED and with the time they
  were really published; topics with nothing retained make it wait for the next reading.
- **Auto tour (LPWAN Comparison and Tech Selector):** an optional switch that steps the page
  through the Lab Task 6 sweep or the six scenarios, one step every 30 s.

![4.2 Tech Selector: shipping container scenario](evidence/screenshots/dashboard_tech_selector.png)

![4.3 Plant Monitor after the temperature sensor was killed](evidence/screenshots/dashboard_plant_monitor_lwt.png)

More: [Plant Monitor while all four sensors run](evidence/screenshots/dashboard_plant_monitor.png)

## Tests and CI

```powershell
pytest                                   # 135 tests, no broker needed
$env:RUN_MQTT_INTEGRATION = "1"; pytest  # all 137, adding the 4.1 and 4.3 end-to-end tests
```

![All tests passing against Mosquitto](evidence/screenshots/tests_full_suite.png)

Per project: [4.2 selector tests](evidence/screenshots/tests_mp4_2_selector.png) ·
[4.3 dashboard tests](evidence/screenshots/tests_mp4_3_dashboard.png)

**GitHub Actions** (`.github/workflows/ci.yml`) runs on every push:
- it installs Mosquitto on Ubuntu;
- it runs all tests, including the 4.1 and 4.3 end-to-end tests against a real broker;
- it runs the 4.1 Part B and 4.2 command lines.

## Project layout

```
part_a_mqtt/            4.1 Part A: the three required scripts and config.py
  extensions/           Lab Task 1 humidity publisher, Lab Tasks 2-3 QoS experiments
  web_dashboard/        optional Flask dashboard
part_b_link_budget/     4.1 Part B: link_budget_compare.py, lpwan_model.py, assumptions.md
mp4_2_selector/         4.2: iot_selector.py, METHODOLOGY.md, results.md
mp4_3_dashboard/        4.3: sensor.py, aggregator.py, late_subscriber.py, common.py, report
tests/                  unit tests for 4.1, 4.2 and 4.3, plus MQTT end-to-end tests
scripts/                run_demo.ps1, kill_publisher.ps1, run_dashboard.ps1, run_mp4_3_demo.ps1
evidence/               logs/, screenshots/, outputs/ (4.1); mp4_3/ (4.3 recorded run)
docs/report.md          the 4.1 report
```

## Deliverables

All deliverables in the brief are done.

| # | Deliverable | Where |
|---|---|---|
| 4.1 | Three Part A scripts | `part_a_mqtt/` |
| 4.1 | Evidence: normal operation, retained, LWT | `evidence/screenshots/partA_*.png`, report §2.4 |
| 4.1 | Part B script and comparison table | `part_b_link_budget/`, `part_b_output.txt` |
| 4.1 | Justification (numbers + Section 4.3 axes) | report §3.6 |
| 4.2 | Selector source code | `iot_selector.py` |
| 4.2 | One-page methodology and weights | `METHODOLOGY.md` |
| 4.2 | Results: 4 Section 4.3 scenarios + a new one | `results.md` |
| 4.3 | Publisher and aggregator/alert scripts | `mp4_3_dashboard/` |
| 4.3 | Sample log: multi-sensor, retained, LWT | `evidence/mp4_3/` |
| 4.3 | Comparison report | `REPORT_pubsub_vs_request_response.md` |

The full 4.1 Done / Not done checklist is in report §5.
