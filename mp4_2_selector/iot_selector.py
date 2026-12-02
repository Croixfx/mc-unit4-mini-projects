"""Mini Project 4.2 - Rule-based IoT connectivity technology selector.

Scores NB-IoT, LTE-M, LoRaWAN, 5G RedCap and BLE/Zigbee against the six Unit 4
Section 4.3 decision axes and prints a ranked recommendation, with a one- or
two-sentence justification naming the axes that drove each result.

Every capability score is transcribed from the Unit 4 lecture notes, Section 4.2 table
("Typical data rate / power / range / mobility") and the Section 4.3 "Decision Summary
Table" (p. 9). The comment above each dict quotes the table wording it encodes, so any
recommendation can be traced back to the notes. See METHODOLOGY.md.

Usage:
  python iot_selector.py --all                       # the 4 Section 4.3 scenarios + ours
  python iot_selector.py --all --markdown results.md # also write the results table
  python iot_selector.py --interactive               # answer six questions
  python iot_selector.py --name "Farm" --msg-bytes 12 --interval-s 1800 \
      --coverage long_range_rural --battery-years 5 --mobility stationary \
      --ownership self --cost 4 --weight battery=2
"""

from __future__ import annotations

import argparse
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

TECHS = ["NB-IoT", "LTE-M", "LoRaWAN", "5G RedCap", "BLE/Zigbee"]
AXES = ["data_rate", "coverage", "battery", "mobility", "ownership", "cost"]

# ---- Capability matrix (0-5) ---------------------------------------------------------
# Data rate. Table: NB-IoT "Very low", LTE-M "Low-moderate", LoRaWAN "Very low",
# RedCap "Moderate", BLE/Zigbee "Low-moderate (short range)".
DATA_RATE = {"NB-IoT": 1, "LTE-M": 3, "LoRaWAN": 1, "5G RedCap": 4, "BLE/Zigbee": 3}

# Coverage depth, per requested coverage category. Table: NB-IoT "Best (deep indoor)",
# LTE-M and RedCap "Good (cellular)" (scored identically), LoRaWAN "Long range,
# gateway-dependent", BLE/Zigbee "Very short (meters)". Axis text: NB-IoT has the best
# deep-indoor penetration; LoRaWAN suits sparse rural areas where one gateway covers km2.
COVERAGE = {
    "deep_indoor":      {"NB-IoT": 5, "LTE-M": 3, "LoRaWAN": 3, "5G RedCap": 3, "BLE/Zigbee": 1},
    "wide_area":        {"NB-IoT": 4, "LTE-M": 5, "LoRaWAN": 2, "5G RedCap": 5, "BLE/Zigbee": 0},
    "long_range_rural": {"NB-IoT": 3, "LTE-M": 3, "LoRaWAN": 5, "5G RedCap": 3, "BLE/Zigbee": 0},
    "short_range":      {"NB-IoT": 2, "LTE-M": 2, "LoRaWAN": 3, "5G RedCap": 2, "BLE/Zigbee": 5},
}

# Battery life. Table: NB-IoT "Years", LTE-M "Months-years", LoRaWAN "Years",
# RedCap "Months-years", BLE/Zigbee "Days-years (use-case dependent)".
# Scale: Years = 5, Months-years = 3, Days-years = 3.
BATTERY = {"NB-IoT": 5, "LTE-M": 3, "LoRaWAN": 5, "5G RedCap": 3, "BLE/Zigbee": 3}

# Mobility, per requested mobility class. Table: NB-IoT "None/low", LTE-M and RedCap
# "Full cellular", LoRaWAN "Limited", BLE/Zigbee "Local only, needs relay".
MOBILITY = {
    "stationary": {"NB-IoT": 5, "LTE-M": 5, "LoRaWAN": 5, "5G RedCap": 5, "BLE/Zigbee": 5},
    "local":      {"NB-IoT": 2, "LTE-M": 5, "LoRaWAN": 3, "5G RedCap": 5, "BLE/Zigbee": 4},
    "wide_area":  {"NB-IoT": 1, "LTE-M": 5, "LoRaWAN": 1, "5G RedCap": 5, "BLE/Zigbee": 3},
    "global":     {"NB-IoT": 0, "LTE-M": 4, "LoRaWAN": 0, "5G RedCap": 4, "BLE/Zigbee": 2},
}

# Infrastructure. Table: NB-IoT, LTE-M, RedCap "Carrier-owned"; LoRaWAN "Usually
# self-owned"; BLE/Zigbee "Fully self-owned".
OWNER = {"NB-IoT": "carrier", "LTE-M": "carrier", "LoRaWAN": "self",
         "5G RedCap": "carrier", "BLE/Zigbee": "self"}

# Relative device cost (5 = cheapest). Table: NB-IoT "Low", LTE-M "Low-moderate",
# LoRaWAN "Low", RedCap "Moderate", BLE/Zigbee "Very low".
COST = {"NB-IoT": 4, "LTE-M": 3, "LoRaWAN": 4, "5G RedCap": 2, "BLE/Zigbee": 5}

DEFAULT_WEIGHTS = {axis: 1.0 for axis in AXES}
COVERAGE_CHOICES = list(COVERAGE)
MOBILITY_CHOICES = list(MOBILITY)
OWNERSHIP_CHOICES = ["carrier", "self", "either"]


# ---- Input mapping onto the same 0-5 scale ---------------------------------------------

def data_rate_level(msg_bytes: float, interval_s: float) -> int:
    """Map message size and interval to the 0-5 data-rate level (average bit rate).

    0: a few bytes a day (< 0.01 bit/s)   1: small readings every few minutes (< 1 bit/s)
    2: < 100 bit/s (e.g. frequent GPS)    3: < 10 kbit/s (bursty telemetry, waveforms)
    4: < 1 Mbit/s (images, audio)         5: >= 1 Mbit/s (video: beyond LPWAN)
    """
    if msg_bytes < 0 or interval_s <= 0:
        raise ValueError("message size must be >= 0 and interval > 0")
    bps = msg_bytes * 8 / interval_s
    for level, limit in enumerate((0.01, 1, 100, 10_000, 1_000_000)):
        if bps < limit:
            return level
    return 5


def battery_level(years: float) -> int:
    """Battery-life target in years -> required level (0 = recharged daily)."""
    if years < 0.1:
        return 0
    if years < 1:
        return 1
    if years < 3:
        return 2
    if years < 5:
        return 3
    if years < 8:
        return 4
    return 5


# ---- Scenario and scoring ---------------------------------------------------------------

@dataclass
class Scenario:
    name: str
    data_rate: int          # 0-5, see data_rate_level()
    coverage: str           # deep_indoor | wide_area | long_range_rural | short_range
    battery_years: float    # target on one battery; 0 = recharged daily
    mobility: str           # stationary | local | wide_area | global
    ownership: str          # carrier | self | either
    cost_sensitivity: int   # 1-5, 5 = severe (many devices, tight budget)
    no_terrestrial_legs: bool = False
    weights: dict = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    expected: str = ""      # Unit 4's answer, for validation (empty for new scenarios)

    def __post_init__(self):
        if self.coverage not in COVERAGE:
            raise ValueError(f"coverage must be one of {COVERAGE_CHOICES}")
        if self.mobility not in MOBILITY:
            raise ValueError(f"mobility must be one of {MOBILITY_CHOICES}")
        if self.ownership not in OWNERSHIP_CHOICES:
            raise ValueError(f"ownership must be one of {OWNERSHIP_CHOICES}")
        if not 0 <= self.data_rate <= 5 or not 1 <= self.cost_sensitivity <= 5:
            raise ValueError("data_rate must be 0-5 and cost_sensitivity 1-5")
        unknown = set(self.weights) - set(AXES)
        if unknown:
            raise ValueError(f"unknown weight axis {sorted(unknown)}; axes are {AXES}")
        self.weights = {**DEFAULT_WEIGHTS, **self.weights}


@dataclass
class Result:
    tech: str
    score: float            # 0-100 after rules
    axis: dict              # per-axis fit, 0-5
    rules: list             # rule adjustments and notes that fired
    why: str                # one/two-sentence justification


def axis_fit(s: Scenario, t: str) -> dict:
    """Fit of technology t to scenario s on each axis, 0 (poor) to 5 (ideal)."""
    gap = s.data_rate - DATA_RATE[t]
    b_gap = battery_level(s.battery_years) - BATTERY[t]
    return {
        # Shortfall is penalised hard (the link cannot carry the data); overkill lightly
        # (it costs power and money but works).
        "data_rate": max(0.0, 5 - 1.5 * max(0, gap) - 0.5 * max(0, -gap)),
        "coverage": float(COVERAGE[s.coverage][t]),
        "battery": max(0.0, 5 - 1.5 * max(0, b_gap)),
        "mobility": float(MOBILITY[s.mobility][t]),
        "ownership": 3.0 if s.ownership == "either" else (5.0 if OWNER[t] == s.ownership else 1.0),
        "cost": float(max(0, 5 - max(0, s.cost_sensitivity - COST[t]))),
    }


def apply_rules(s: Scenario, t: str) -> tuple[float, list]:
    """Constraint rules for cases a weighted sum handles poorly (brief, step 5)."""
    delta, notes = 0.0, []
    if s.mobility in ("wide_area", "global") and t in ("NB-IoT", "LoRaWAN"):
        delta -= 15
        notes.append("-15: no cellular-style handover for moving assets")
    if s.cost_sensitivity >= 4 and s.ownership == "self" and OWNER[t] == "self":
        delta += 5
        notes.append("+5: self-owned, so no per-device fees at this scale")
    if s.coverage == "short_range" and t == "BLE/Zigbee":
        delta += 5
        notes.append("+5: short range only, a local mesh/gateway is enough")
    if s.coverage != "short_range" and t == "BLE/Zigbee":
        delta -= 10
        notes.append("-10: needs a local gateway/relay that cannot cover this area")
    if COVERAGE[s.coverage][t] == 0:
        notes.append("cap 40: cannot physically cover this area (knock-out)")
    if battery_level(s.battery_years) >= 4 and t in ("LTE-M", "5G RedCap"):
        notes.append("note: higher power draw threatens a multi-year battery")
    if s.no_terrestrial_legs and t in ("LTE-M", "5G RedCap"):
        notes.append("note: pair with a satellite IoT/NTN link for legs with no towers")
    return delta, notes


def justify(axis: dict, rules: list) -> str:
    top = sorted(axis, key=axis.get, reverse=True)[:2]
    weak = min(axis, key=axis.get)
    why = f"Strong on {top[0].replace('_', ' ')} and {top[1].replace('_', ' ')}"
    if axis[weak] < 4:
        why += f"; weakest on {weak.replace('_', ' ')} ({axis[weak]:.1f}/5)"
    why += "."
    if rules:
        text = "; ".join(r.split(": ", 1)[1] for r in rules)
        why += " " + text[0].upper() + text[1:] + "."
    return why


def score(s: Scenario) -> list[Result]:
    """Weighted mean of the axis fits x 20 (0-100), plus rule adjustments, ranked."""
    total_w = sum(s.weights.values())
    if total_w <= 0:
        raise ValueError("weights must sum to more than 0")
    results = []
    for t in TECHS:
        axis = axis_fit(s, t)
        base = sum(s.weights[k] * v for k, v in axis.items()) / total_w * 20
        delta, rules = apply_rules(s, t)
        cap = 40.0 if COVERAGE[s.coverage][t] == 0 else 100.0   # knock-out rule
        final = round(min(cap, max(0.0, base + delta)), 1)
        results.append(Result(t, final, axis, rules, justify(axis, rules)))
    # Stable tie-break: the order of TECHS.
    return sorted(results, key=lambda r: -r.score)


# ---- Built-in scenarios -----------------------------------------------------------------

SCENARIOS = [
    Scenario("Smart water meter (basement, 8-10 yr)", data_rate=0, coverage="deep_indoor",
             battery_years=9, mobility="stationary", ownership="carrier", cost_sensitivity=4,
             expected="NB-IoT"),
    Scenario("Fleet-tracked shipping container", data_rate=1, coverage="wide_area",
             battery_years=3, mobility="global", ownership="carrier", cost_sensitivity=2,
             no_terrestrial_legs=True, expected="LTE-M (or RedCap) + satellite NTN"),
    Scenario("Factory-floor sensor network", data_rate=1, coverage="short_range",
             battery_years=3, mobility="stationary", ownership="self", cost_sensitivity=5,
             expected="BLE/Zigbee mesh (private LoRaWAN on a larger campus)"),
    Scenario("Wearable health monitor (recharged nightly)", data_rate=2, coverage="short_range",
             battery_years=0, mobility="wide_area", ownership="either", cost_sensitivity=3,
             expected="BLE via phone (LTE-M/RedCap if standalone)"),
    # New scenario designed by Group 3 (Rwanda): see METHODOLOGY.md.
    Scenario("NEW: Kigali e-moto taxi tracker (GPS + telemetry, vehicle power)", data_rate=3,
             coverage="wide_area", battery_years=0, mobility="wide_area", ownership="carrier",
             cost_sensitivity=3, expected=""),
    # Cross-check against Mini Project 4.1 Part B (200 farm sensors, 8 km, 5 years).
    Scenario("CHECK: MP 4.1 farm (200 soil sensors, 8 km, no cellular)",
             data_rate=data_rate_level(12, 1800), coverage="long_range_rural",
             battery_years=5, mobility="stationary", ownership="self", cost_sensitivity=4,
             expected="LoRaWAN (MP 4.1 link budget)"),
]


# ---- Output -----------------------------------------------------------------------------

def describe(s: Scenario) -> str:
    w = {k: v for k, v in s.weights.items() if v != 1.0}
    return (f"data rate {s.data_rate}/5, coverage {s.coverage}, battery {s.battery_years} y, "
            f"mobility {s.mobility}, ownership {s.ownership}, cost sensitivity "
            f"{s.cost_sensitivity}/5" + (f", weights {w}" if w else ""))


def print_ranking(s: Scenario, out=None) -> None:
    out = out or sys.stdout
    print(f"\n=== {s.name} ===", file=out)
    print(f"    inputs: {describe(s)}", file=out)
    if s.expected:
        print(f"    Unit 4 answer: {s.expected}", file=out)
    for rank, r in enumerate(score(s), 1):
        prefix = f" {rank}. {r.tech:<11}{r.score:6.1f}  "
        lines = textwrap.wrap(r.why, width=90) or [""]
        print(prefix + lines[0], file=out)
        for line in lines[1:]:
            print(" " * len(prefix) + line, file=out)


def markdown(scenarios: list[Scenario]) -> str:
    lines = ["# Mini Project 4.2: results", "",
             "Generated by `python mp4_2_selector/iot_selector.py --all --markdown "
             "mp4_2_selector/results.md`. Scores are 0-100.", "",
             "## Summary", "",
             "| Scenario | Top pick (score) | Runner-up (score) | Unit 4 answer | Match |",
             "|---|---|---|---|---|"]
    for s in scenarios:
        r = score(s)
        match = "-" if not s.expected else ("yes" if r[0].tech.split("/")[0] in s.expected
                                            or r[0].tech in s.expected else "no")
        lines.append(f"| {s.name} | {r[0].tech} ({r[0].score}) | {r[1].tech} ({r[1].score}) "
                     f"| {s.expected or 'new scenario'} | {match} |")
    for s in scenarios:
        lines += ["", f"## {s.name}", "", f"Inputs: {describe(s)}.", "",
                  "| Rank | Technology | Score | " + " | ".join(a.replace("_", " ") for a in AXES)
                  + " | Justification |",
                  "|---|---|---|" + "---|" * len(AXES) + "---|"]
        for rank, r in enumerate(score(s), 1):
            fits = " | ".join(f"{r.axis[a]:.1f}" for a in AXES)
            lines.append(f"| {rank} | {r.tech} | {r.score} | {fits} | {r.why} |")
    return "\n".join(lines) + "\n"


def ask(prompt: str, choices: list[str] | None = None, cast=str):
    while True:
        hint = f" [{'/'.join(choices)}]" if choices else ""
        raw = input(f"{prompt}{hint}: ").strip()
        if choices and raw not in choices:
            print(f"  please type one of: {', '.join(choices)}")
            continue
        try:
            return cast(raw)
        except ValueError:
            print("  please type a number")


def interactive() -> Scenario:
    print("Describe the deployment (Section 4.3 axes).")
    name = ask("Scenario name") or "Custom scenario"
    size = ask("Message size in bytes", cast=float)
    interval = ask("Seconds between messages", cast=float)
    return Scenario(
        name, data_rate=data_rate_level(size, interval),
        coverage=ask("Coverage", COVERAGE_CHOICES),
        battery_years=ask("Battery-life target in years (0 = recharged daily)", cast=float),
        mobility=ask("Mobility", MOBILITY_CHOICES),
        ownership=ask("Infrastructure ownership", OWNERSHIP_CHOICES),
        cost_sensitivity=ask("Cost sensitivity 1 (relaxed) to 5 (severe)", cast=int))


def parse_weights(items: list[str]) -> dict:
    weights = {}
    for item in items:
        axis, _, value = item.partition("=")
        if axis not in AXES or not value:
            raise argparse.ArgumentTypeError(f"--weight expects axis=value with axis in {AXES}")
        weights[axis] = float(value)
    return weights


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--all", action="store_true", help="rank every built-in scenario")
    p.add_argument("--markdown", metavar="FILE", help="with --all: also write a Markdown results table")
    p.add_argument("--only", action="append", default=[], metavar="TEXT",
                   help="with --all: only scenarios whose name contains TEXT (repeatable)")
    p.add_argument("--interactive", action="store_true", help="enter a new scenario at prompts")
    g = p.add_argument_group("a new scenario from flags")
    g.add_argument("--name", default="Custom scenario")
    g.add_argument("--data-rate", type=int, choices=range(6), help="0-5 level directly, or:")
    g.add_argument("--msg-bytes", type=float, help="message size in bytes (with --interval-s)")
    g.add_argument("--interval-s", type=float, help="seconds between messages")
    g.add_argument("--coverage", choices=COVERAGE_CHOICES)
    g.add_argument("--battery-years", type=float)
    g.add_argument("--mobility", choices=MOBILITY_CHOICES)
    g.add_argument("--ownership", choices=OWNERSHIP_CHOICES, default="either")
    g.add_argument("--cost", type=int, choices=range(1, 6), default=3, help="cost sensitivity 1-5")
    g.add_argument("--weight", action="append", default=[], metavar="AXIS=W",
                   help=f"axis weight (default 1), repeatable; axes: {', '.join(AXES)}")
    a = p.parse_args(argv)

    if a.all:
        chosen = [s for s in SCENARIOS
                  if not a.only or any(t.lower() in s.name.lower() for t in a.only)]
        if not chosen:
            p.error(f"no scenario matches {a.only}")
        for s in chosen:
            print_ranking(s)
        if a.markdown:
            Path(a.markdown).write_text(markdown(SCENARIOS), encoding="utf-8")
            print(f"\nwrote {a.markdown}")
        return 0
    if a.interactive:
        print_ranking(interactive())
        return 0
    if a.coverage and a.battery_years is not None and a.mobility:
        if a.data_rate is None:
            if a.msg_bytes is None or a.interval_s is None:
                p.error("give --data-rate, or --msg-bytes with --interval-s")
            a.data_rate = data_rate_level(a.msg_bytes, a.interval_s)
        print_ranking(Scenario(a.name, a.data_rate, a.coverage, a.battery_years, a.mobility,
                               a.ownership, a.cost, weights=parse_weights(a.weight)))
        return 0
    p.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
