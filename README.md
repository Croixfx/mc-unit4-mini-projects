# Mini Project 4.1 — MQTT Publish/Subscribe and LPWAN Link-Budget Comparison

[![CI](https://github.com/EngineerFabrice/mqtt-lpwan-mini-project/actions/workflows/ci.yml/badge.svg)](https://github.com/EngineerFabrice/mqtt-lpwan-mini-project/actions/workflows/ci.yml)

**CE80762 Mobile Communications, Unit 4 · Group 3 · UR-CST**

- **Part A:** an MQTT system with one sensor publisher, a dashboard subscriber and an alert
  subscriber. It demonstrates topics and wildcards, QoS 1, a retained message and a Last Will and
  Testament (LWT).
- **Part B:** a link-budget and battery-life comparison of NB-IoT, LTE-M and LoRaWAN for
  200 farm sensors at 8 km. **Recommendation: LoRaWAN (SF12).**

The full write-up, with recorded evidence, results and justification, is
**[`docs/report.md`](docs/report.md)**.

> The brief (Mini Project 4.1) and lecture notes (Unit 4, Sections 4.2–4.4) are course materials
> and are not included in this repository.

## Team — Group 3

| Name |
|---|
| Lucide Pascale ISINGIZWE MPUHWE |
| Fabrice NDAYISABA |
| Jean de la Croix NIYONKURU |
| Fortunee SHIMWAMUBYEYI |
| Lorraine MWIZA NDONGOZI |
| Moise HABIMANA |
| Joseph MUGISHA |
| Pacifique CYUZUZO |

## Quick start (Windows, PowerShell)

Requirements: Python 3.12, and Mosquitto 2.x running on `localhost:1883` (tested with 2.1.4 as a
Windows service).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

.\scripts\run_demo.ps1 -ClearRetained -ClearLogs                     # Part A demo (3 windows)
python part_b_link_budget/link_budget_compare.py --redcap --sweep   # Part B tables + charts
pytest                                                              # tests
```

## Part A — MQTT

`run_demo.ps1` opens the three scripts in separate windows, subscribers first. Each script also
appends its output to `evidence/logs/<script>.log`.

| Procedure step | What to do | What you see |
|---|---|---|
| 8. Normal operation | nothing | the dashboard prints every reading; the alert window prints only `ALERT` lines (above 90.0 °C) |
| 9. Retained message | Ctrl+C in the Dashboard window, then type `& '.venv\Scripts\python.exe' 'part_a_mqtt\dashboard_subscriber.py'` there | the latest temperature and status appear immediately, marked `[RETAINED]` |
| 10. Last Will | `.\scripts\kill_publisher.ps1` | `STATUS OFFLINE` in the dashboard and `ALERT factory/line3 sensor OFFLINE` in the alert window, both published by the broker |

| Script | Role |
|---|---|
| `part_a_mqtt/sensor_publisher.py` | client `line3-temp-sensor`; LWT `offline` (QoS 1, retained); retained `online`; a 60–95 °C reading every 5 s at QoS 1, retained. Options: `--qos`, `--interval`, `--count`, `--retain-first-only` |
| `part_a_mqtt/dashboard_subscriber.py` | temperature + status at QoS 1; one timestamped line per event, `[LIVE]` or `[RETAINED]` |
| `part_a_mqtt/alert_subscriber.py` | `factory/+/temperature` + `factory/+/status`; `ALERT` above the threshold or on `offline`. Options: `--threshold`, `--topic` |
| `part_a_mqtt/config.py` | every shared value (topics, QoS, interval, threshold); broker via `MQTT_HOST` / `MQTT_PORT` |

**Recorded evidence:** `evidence/logs/` and `evidence/screenshots/partA_*.png`, explained in
report §2.4.

## Part B — LPWAN link budget

```powershell
python part_b_link_budget/link_budget_compare.py                   # NB-IoT, LTE-M, LoRaWAN
python part_b_link_budget/link_budget_compare.py --redcap --sweep  # + 5G RedCap, n = 2.5..4.0
```

| Option | Meaning |
|---|---|
| `--redcap` | add 5G RedCap (Lab Task 5) |
| `--sweep` | path-loss exponent n = 2.5, 3.0, 3.5, 4.0 (Lab Task 6) |
| `--out DIR` | output folder (default `evidence/outputs`) |
| `--no-save` | print only |

Outputs in `evidence/outputs/`, ready to copy into the report or slides:
- `part_b_output.txt`: every table, in valid Markdown
- `part_b_results.csv`: all the numbers
- `chart_coverage_margin.png`, `chart_battery_life.png`, `chart_margin_vs_n.png`

The currents and active times are assumptions, because the brief does not give them. Each one is
documented with its source and a confidence level in
[`part_b_link_budget/assumptions.md`](part_b_link_budget/assumptions.md).

## Lab Tasks

| Task | How | Report |
|---|---|---|
| 1. Humidity sensor + `factory/line3/+` | `python part_a_mqtt/alert_subscriber.py --topic factory/line3/+` and `python part_a_mqtt/extensions/humidity_publisher.py` | §2.6 |
| 2. Ungraceful disconnect at QoS 0 / 2 | `python part_a_mqtt/extensions/qos_experiments.py` (uses its own broker on port 1884) | §2.7 |
| 3. Unreliable network, QoS 0 vs 1 | same script; results in `evidence/outputs/lab_tasks_2_3.txt` | §2.7 |
| 4. Shipping container | written answer | §3.8 |
| 5. 5G RedCap | `link_budget_compare.py --redcap` | §3.7 |
| 6. Path-loss exponent sweep | `link_budget_compare.py --sweep` | §3.7 |

## Web dashboard (optional extra)

A browser view of both parts. It is one more MQTT subscriber on `factory/#`: it does not change
the required scripts, and it reuses `config.py` and the Part B functions. It works offline,
because Chart.js is included in the repository.

```powershell
.\scripts\run_dashboard.ps1        # or: python part_a_mqtt/web_dashboard/app.py  ->  http://localhost:5000
```

- **Live Monitor:** sensor ONLINE/OFFLINE with a notification when the LWT arrives, gauge, last
  60 readings, alerts, event log with RETAINED badges, and the mapping to steps 8–10.
- **LPWAN Comparison:** results with pass/fail, formulas, charts, a slider for n, a RedCap toggle,
  and the Section 4.3 decision matrix.
- **Screenshots:** `evidence/screenshots/dashboard_*.png`.

## Tests and CI

```powershell
pytest                                   # 56 unit tests; the MQTT end-to-end test is skipped
$env:RUN_MQTT_INTEGRATION = "1"; pytest  # also runs the end-to-end test against MQTT_HOST:MQTT_PORT
```

**GitHub Actions** (`.github/workflows/ci.yml`) runs on every push:
- it installs Mosquitto on Ubuntu;
- it runs all tests, including the end-to-end test of the three Part A scripts (fan-out,
  retained message, Last Will);
- it runs the Part B command line.

## Project layout

```
part_a_mqtt/            the three required scripts and config.py
  extensions/           Lab Task 1 humidity publisher, Lab Tasks 2-3 QoS experiments
  web_dashboard/        optional Flask dashboard
part_b_link_budget/     link_budget_compare.py, lpwan_model.py, assumptions.md
tests/                  unit tests (Part B maths, alert routing, dashboard) + MQTT end-to-end test
scripts/                run_demo.ps1, kill_publisher.ps1, run_dashboard.ps1
evidence/               logs/, screenshots/, outputs/ (recorded run and generated results)
docs/report.md          the report
```

## Deliverables

| Brief deliverable | Status | Where |
|---|---|---|
| Three Part A scripts | Done | `part_a_mqtt/` |
| Evidence: normal operation | Done | `partA_normal_operation.png`, logs, report §2.4 |
| Evidence: retained message on a late subscriber | Done | `partA_retained_restart.png`, report §2.4 |
| Evidence: LWT on an ungraceful disconnect | Done | `partA_lwt.png` (plus `partA_clean_disconnect.png`), report §2.4 |
| Part B script with comparison table | Done | `link_budget_compare.py`, `evidence/outputs/part_b_output.txt` |
| Justification against the numbers and the Section 4.3 axes | Done | report §3.6 |

The complete Done / Not done checklist is in report §5.
