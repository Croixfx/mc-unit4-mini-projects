# Part B — Assumptions and sources

The brief fixes the scenario, the transmit powers, the receiver sensitivities and the path-loss
model. It does **not** give transmit/sleep currents or active times, so those are
**assumptions**. This file records every value used by `link_budget_compare.py`, where it comes
from, and how confident we are in it.

Confidence levels:

- **Brief** — given in the assignment, used as-is.
- **Derived** — calculated from a published formula or standard.
- **Datasheet** — taken from or close to a manufacturer's published figure.
- **Assumption** — engineering judgement within the range published sources suggest; stated so
  that a reader can change it and re-run the script.

## 1. Scenario and link budget (from the brief)

| Quantity | Value | Confidence |
|---|---|---|
| Devices / area | 200 sensors / 25 km² | Brief |
| Payload / interval | 12 bytes every 30 min (17,520 reports/year) | Brief |
| Max sensor–gateway distance | 8 km | Brief |
| Battery | 3.6 V, 19,000 mAh primary lithium; target 5 years | Brief |
| NB-IoT | 23 dBm, −129 dBm → MCL 152 dB | Brief |
| LTE-M (CE Mode B) | 23 dBm, −125 dBm → MCL 148 dB | Brief |
| LoRaWAN SF12 | 14 dBm, −137 dBm → MCL 151 dB | Brief |
| Path loss | PL(d) = 91.5 + 10·n·log10(d / 1 km), n = 3.5 → 123.1 dB at 8 km | Brief |

PL(1 km) = 91.5 dB is the free-space loss at 900 MHz: 20·log10(1 km) + 20·log10(900 MHz) + 32.44
= 91.5 dB.

## 2. Energy model

Per 30-minute cycle the device is either **active** (radio on, including repetitions and
connection signalling) or **asleep** (PSM / sleep floor):

```
mAh per cycle = (I_active × t_active + I_sleep × (1800 s − t_active)) / 3600
years         = 19,000 mAh / (mAh per cycle × 17,520)
```

Not modelled: battery self-discharge and capacity derating, sensor/MCU active energy, LoRaWAN
Class A receive windows, network attach after a reset. Each of these shortens real life; see §5.

## 3. Values per technology

### NB-IoT

| Parameter | Value | Basis | Confidence |
|---|---|---|---|
| Active current | 220 mA | Nordic nRF9160 Product Specification, NB-IoT current at 23 dBm: ~190–225 mA (RMC) in one revision of the modem current table; TX-subframe values are higher. 220 mA is near the top of the RMC range. | Datasheet |
| Active time | 2.0 s | Measured NB-IoT uplink energy is about 0.82 J per packet with default settings in good coverage [arXiv 2004.07127], i.e. ≈ 228 mA·s at 3.6 V. 220 mA × 2.0 s = 440 mA·s ≈ 1.6 J, about twice that, to allow for coverage-enhancement repetitions at 8 km from a cell. | Assumption |
| Sleep current | 2.7 µA | nRF9160 PSM floor current, Nordic Product Specification. | Datasheet |

### LTE-M (CE Mode B)

| Parameter | Value | Basis | Confidence |
|---|---|---|---|
| Active current | 250 mA | Set above NB-IoT, following the brief's statement that LTE-M has the higher transmit current (1.4 MHz carrier and PA operating point). **Caution:** the nRF9160 datasheet lists a Cat-M1 RMC *average* of only ~100–115 mA at 23 dBm, while module datasheets show *peaks* of ~400–450 mA. 250 mA lies between the average and the peak. | Assumption |
| Active time | 3.0 s | CE Mode B relies on heavy repetition (up to 2,048) plus RRC connection signalling, so a longer active time than NB-IoT is assumed. | Assumption |
| Sleep current | 2.7 µA | Same nRF9160 PSM floor (the chip supports both NB-IoT and LTE-M). | Datasheet |

### LoRaWAN, SF12

| Parameter | Value | Basis | Confidence |
|---|---|---|---|
| Time on air | 1.483 s | Semtech formula (SX1276/SX1262 datasheets, AN1200.13 *LoRa Modem Designer's Guide*): SF12, 125 kHz, CR 4/5, 8-symbol preamble, explicit header, CRC on, low-data-rate optimisation on. PHY payload = 12 B reading + 13 B LoRaWAN overhead (MHDR 1 + DevAddr 4 + FCtrl 1 + FCnt 2 + FPort 1 + MIC 4) = 25 B. Tsym = 32.768 ms; (12.25 + 33) symbols → 1,482.75 ms. Unit-tested. | Derived |
| Active current | 45 mA | Semtech SX1262 transmit current at +14 dBm as commonly quoted from the datasheet's TX table. **Verify** against the official datasheet: the SX1261 (low-power PA) needs only ~25 mA at +14 dBm, so 45 mA is the conservative choice. | Datasheet (to verify) |
| Sleep current | 1.6 µA | Seeed Wio-SX1262 module datasheet: ~1.62 µA sleep (module level; the bare SX1262 is 0.16–0.6 µA, but a real device also has an MCU/RTC). | Datasheet |

### 5G RedCap (Lab Task 5, not in the brief)

| Parameter | Value | Basis | Confidence |
|---|---|---|---|
| Tx power | 23 dBm | Standard 3GPP UE power class 3. | Derived |
| Sensitivity | −117 dBm → MCL 140 dB | Representative. Legacy LTE has an MCL of about 140.7 dB (3GPP TR 36.888, the baseline that LTE-M's +15 dB coverage target is set against). RedCap (3GPP TR 38.875, Rel-17) has no coverage enhancement comparable to NB-IoT/LTE-M CE-B, and its single receive antenna costs about 3 dB, so ~140 dB is a fair, slightly generous figure. | Assumption |
| Active current | 300 mA | Higher than LTE-M: up to 20 MHz bandwidth and NR baseband processing. | Assumption |
| Active time | 2.0 s | Higher data rate shortens the payload airtime, but RRC setup and release dominate for a 12-byte report. | Assumption |
| Sleep current | 5 µA | PSM/eDRX floor; RedCap modules are newer and less power-optimised than mature LTE-M/NB-IoT parts. | Assumption |

### LoRaWAN regulatory and capacity checks (EU868)

| Check | Value | Source |
|---|---|---|
| Duty-cycle limit | 1 % per sub-band | ETSI EN 300 220 / LoRaWAN Regional Parameters (EU863-870) |
| Max application payload at SF12 (DR0) | 51 bytes | LoRaWAN Regional Parameters (EU863-870) |
| Gateway uplink channels | 8 | Typical 8-channel gateway (assumption) |
| Collision model | Pure ALOHA, success = e^(−2G) | Standard textbook ALOHA result |

## 4. Results this produces (n = 3.5)

| Technology | Margin at 8 km | Battery life |
|---|---|---|
| NB-IoT | +28.9 dB | 8.8 years |
| LTE-M (CE-B) | +24.9 dB | 5.2 years |
| LoRaWAN SF12 | +27.9 dB | 56.1 years (battery shelf life is the real limit) |
| 5G RedCap | +16.9 dB | 6.4 years |

## 5. Sensitivity of the conclusions to these assumptions

- **Coverage margins depend only on the brief's values**, not on any assumption above (except
  RedCap's sensitivity).
- **Battery life depends strongly on the active-current × active-time product.** Example: with
  the nRF9160's Cat-M1 RMC average (~115 mA) instead of 250 mA, LTE-M rises from 5.2 to about
  11 years and would no longer have the shortest life. The brief's "LTE-M shortest" observation
  therefore holds only if LTE-M's per-report energy really is the highest, as assumed here.
- **The recommendation does not depend on the energy assumptions.** The cellular options fail on
  two requirements that no current figure can change: there is no cellular coverage nearby, and
  they carry per-device subscription fees. LoRaWAN passes every requirement even if its
  per-report energy were 10× higher (it would still last about 6 years).
- **Real LoRaWAN life is limited by the battery itself.** A 56-year estimate means the radio
  barely drains the cell; Li-SOCl₂ self-discharge and shelf life (typically quoted as 10–20 years)
  set the practical limit, which is still well above the 5-year target.

## 6. Sources

- Assignment brief: *Mobile Communications Mini Projects*, Mini Project 4.1 (not in this repo).
- Lecture notes: *CE80762 Unit 4*, Sections 4.2–4.4 (not in this repo).
- Nordic Semiconductor, *nRF9160 Product Specification*, modem current consumption:
  <https://docs.nordicsemi.com/r/bundle/ps_nrf9160/page/_tmp/alta.nrf9160/autodita/application.current/parameters.id_current_modem.html>
- Semtech, *SX1261/2 Data Sheet* and product page:
  <https://www.semtech.com/products/wireless-rf/lora-connect/sx1262>
- Semtech, *AN1200.13 LoRa Modem Designer's Guide* (time-on-air formula); the same formula is in
  the SX1276 and SX1262 datasheets.
- Seeed Studio, *Wio-SX1262 Module Datasheet*:
  <https://www.mouser.lt/pdfDocs/Wio-SX1262module-Datasheet.pdf>
- LoRa Alliance, *LoRaWAN 1.0.x Specification* (frame format, 13-byte overhead) and
  *RP002 LoRaWAN Regional Parameters* (EU868 data rates, payload sizes, duty cycle).
- ETSI EN 300 220 (short-range devices, 863–870 MHz duty-cycle rules).
- Measured NB-IoT energy per packet: *arXiv:2004.07127* — <https://arxiv.org/pdf/2004.07127>
- NB-IoT / LTE-M battery lifetime model with measurements: *arXiv:2106.13286* —
  <https://arxiv.org/pdf/2106.13286>
- 3GPP TR 36.888, *Study on provision of low-cost MTC UEs based on LTE* (LTE MCL baseline).
- 3GPP TR 38.875, *Study on support of reduced capability NR devices* (RedCap).
