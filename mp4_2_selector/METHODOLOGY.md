# Mini Project 4.2: Scoring methodology

**Group 3 · CE80762 Mobile Communications · Unit 4**. Tool: `iot_selector.py` · Full results: `results.md`

## 1. Inputs: the six Section 4.3 axes
| Axis | Input | Mapped to |
|---|---|---|
| Data rate | message size and interval (or a level directly) | average bit/s → 0 (< 0.01 bit/s, bytes a day) … 5 (≥ 1 Mbit/s, video) |
| Coverage | category | deep_indoor, wide_area, long_range_rural, short_range |
| Battery | target years on one cell | 0 (recharged daily), <1→1, 1–3→2, 3–5→3, 5–8→4, ≥8→5 |
| Mobility | category | stationary, local, wide_area, global |
| Ownership | preference | carrier, self, either |
| Cost sensitivity | device count × budget | 1 (relaxed) … 5 (severe) |

## 2. Capability matrix (0–5), transcribed from the Unit 4 Decision Summary Table (p. 9)
| | Data rate | Deep indoor / Wide / Rural / Short | Battery | Mobility stat/local/wide/global | Owner | Cost |
|---|---|---|---|---|---|---|
| NB-IoT | 1 *Very low* | **5** / 4 / 3 / 2 *Best (deep indoor)* | 5 *Years* | 5/2/1/0 *None/low* | carrier | 4 *Low* |
| LTE-M | 3 *Low–moderate* | 3 / **5** / 3 / 2 *Good (cellular)* | 3 *Months–years* | 5/5/5/4 *Full cellular* | carrier | 3 *Low–mod.* |
| LoRaWAN | 1 *Very low* | 3 / 2 / **5** / 3 *Long range, gateway-dep.* | 5 *Years* | 5/3/1/0 *Limited* | self | 4 *Low* |
| 5G RedCap | 4 *Moderate* | 3 / **5** / 3 / 2 *Good (cellular)* | 3 *Months–years* | 5/5/5/4 *Full cellular* | carrier | 2 *Moderate* |
| BLE/Zigbee | 3 *Low–moderate* | 1 / 0 / 0 / **5** *Very short (m)* | 3 *Days–years* | 5/4/3/2 *Local, needs relay* | self | 5 *Very low* |

Table wording is in italics. Identical wording always gets an identical score. For example, LTE-M and RedCap
are both "Good (cellular)" and "Months–years", so they score the same on coverage and battery. They differ only in data rate and cost, as in the table.

## 3. Fit per axis and the overall score
- **Data rate:** 5 − 1.5 × shortfall − 0.5 × overkill. A link too slow for the data fails, so a shortfall is penalised heavily. Overkill only costs power and money, so it is penalised lightly.
- **Battery:** 5 − 1.5 × (required level − capability), never below 0. A capability above the target is never penalised.
- **Coverage, mobility:** the matrix value for the requested category.
- **Ownership:** 5 if it matches, 1 if it does not, 3 if "either".
- **Cost:** 5 − max(0, sensitivity − cost capability).
- **Score** = Σ(weightᵢ × fitᵢ) / Σ weightᵢ × 20, on a 0–100 scale. Weights default to 1 and can be changed per scenario (`--weight axis=w`).

## 4. Constraint rules (cases a weighted sum handles poorly, brief step 5)
| Rule | Effect | Source in the notes |
|---|---|---|
| Wide-area/global mobility and NB-IoT or LoRaWAN | −15 | "NB-IoT … handover not optimized"; LoRaWAN "not designed as a cellular-style handover system" |
| Cost sensitivity ≥ 4, self-ownership wanted, self-owned tech | +5 | Factory scenario: "no recurring carrier data charges per sensor" |
| Short-range-only coverage and BLE/Zigbee | +5 | "a local gateway or hub" is enough |
| BLE/Zigbee for any other coverage category | −10 | short-range radios "shift cost into gateway/hub infrastructure" |
| Coverage fit = 0 (cannot reach at all) | **cap at 40** (knock-out) | a link that cannot close cannot be chosen |
| Battery level ≥ 4 and LTE-M/RedCap | warning in the justification | "can tolerate LTE-M's or RedCap's higher power draw" only when recharged |
| No terrestrial coverage on some legs | note: add satellite IoT/NTN | Container scenario: technologies are combined |

## 5. Validation and the new scenario
| Scenario | Top pick (score) | Runner-up | Unit 4 answer | Match |
|---|---|---|---|---|
| Smart water meter | NB-IoT (98.3) | LoRaWAN (78.3) | NB-IoT | yes |
| Shipping container | LTE-M (93.3) + NTN note | 5G RedCap (91.7) | LTE-M (or RedCap) + satellite | yes |
| Factory floor | BLE/Zigbee (100) | LoRaWAN (95.0) | BLE/Zigbee; private LoRaWAN on a larger campus | yes |
| Wearable monitor | BLE/Zigbee (90.0) | LTE-M (81.7) | BLE via phone; LTE-M/RedCap if standalone | yes |
| **New:** Kigali e-moto taxi tracker | LTE-M (100) | 5G RedCap (95.0) | (ours) | — |
| Check: MP 4.1 farm (12 B / 30 min, 8 km) | LoRaWAN (100) | NB-IoT (80.0) | LoRaWAN, as in our MP 4.1 link budget | yes |

The two alternatives the notes mention are reproduced. With `mobility` weighted ×4 (a standalone pendant), the wearable's top pick moves to **LTE-M (87.8)**. In the factory, private LoRaWAN is a close second.

**New scenario (Group 3).** In Kigali, the e-moto taxi fleet has thousands of motorcycles. Each one sends GPS and ride telemetry every few seconds while moving across the city and between districts. The device runs on vehicle power, so battery life is not a constraint. Operators buy connectivity from a mobile operator rather than building a network. The data rate is moderate (level 3), mobility is wide-area, and ownership is carrier. These inputs favour **LTE-M**: it has full cellular handover, enough throughput, and a lower module cost than RedCap. RedCap is a close second and is the upgrade path. NB-IoT and LoRaWAN lose on the handover rule.

**Limitation.** The scores are ordinal judgements taken from the comparison tables, not measurements. A site-specific link budget (Mini Project 4.1) should confirm the final choice.
