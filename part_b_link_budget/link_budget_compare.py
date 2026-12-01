"""Part B: LPWAN link-budget and battery-life comparison (Mini Project 4.1, steps 11-14).

Scenario: 200 soil-moisture/temperature sensors on a 25 km2 farm, 12-byte reading every
30 min, max 8 km to the gateway/base station, 5-year target on a 3.6 V 19,000 mAh
lithium battery, no cellular coverage nearby, avoid per-device fees.

Compares NB-IoT, LTE-M (CE Mode B) and LoRaWAN (SF12):
  - Maximum Coupling Loss, path loss at 8 km, coverage margin, max range
  - charge per cycle, annual consumption, estimated battery life
  - requirement checks incl. the Section 4.3 qualitative axes -> recommendation

Options:
  --redcap   add 5G RedCap (Lab Task 5)
  --sweep    path-loss exponent sweep n = 2.5, 3.0, 3.5, 4.0 (Lab Task 6)
  --out DIR  where to save the text output, CSV and PNG charts
             (default: evidence/outputs)
  --no-save  print only

Every energy assumption is documented, with sources, in assumptions.md.

Usage:
    python part_b_link_budget/link_budget_compare.py --redcap --sweep
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

from lpwan_model import (
    PathLossModel, Result, Scenario, Technology, coverage_margin_db, duty_cycle,
    evaluate, lora_time_on_air_s, max_coupling_loss_db, max_range_km, path_loss_db,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = PROJECT_ROOT / "evidence" / "outputs"

SCENARIO = Scenario()
MODEL = PathLossModel()
SWEEP_EXPONENTS = (2.5, 3.0, 3.5, 4.0)

# LoRaWAN PHY payload = 12-byte reading + 13 bytes MAC overhead
# (MHDR 1 + DevAddr 4 + FCtrl 1 + FCnt 2 + FPort 1 + MIC 4).
LORAWAN_OVERHEAD_BYTES = 13
LORA_SF = 12
LORA_PHY_PAYLOAD = SCENARIO.payload_bytes + LORAWAN_OVERHEAD_BYTES
LORA_AIRTIME_S = lora_time_on_air_s(LORA_PHY_PAYLOAD, sf=LORA_SF)
LORA_EU868_DUTY_LIMIT = 0.01        # 1 % per sub-band (ETSI EN 300 220)
LORA_SF12_MAX_APP_PAYLOAD = 51      # bytes at DR0, EU868 (LoRaWAN Regional Parameters)
LORA_UPLINK_CHANNELS = 8            # typical 8-channel gateway

# --- Technology assumptions (see assumptions.md for sources and rationale) ------------
# tx power and sensitivity: given in the brief (step 11), except RedCap (Lab Task 5).
NB_IOT = Technology(
    name="NB-IoT", tx_power_dbm=23, sensitivity_dbm=-129,
    active_current_ma=220, active_time_s=2.0, sleep_current_ua=2.7,
    infrastructure="carrier-owned", per_device_fee=True, needs_cellular_coverage=True)
LTE_M = Technology(
    name="LTE-M (CE-B)", tx_power_dbm=23, sensitivity_dbm=-125,
    active_current_ma=250, active_time_s=3.0, sleep_current_ua=2.7,
    infrastructure="carrier-owned", per_device_fee=True, needs_cellular_coverage=True)
LORAWAN = Technology(
    name="LoRaWAN SF12", tx_power_dbm=14, sensitivity_dbm=-137,
    active_current_ma=45, active_time_s=LORA_AIRTIME_S, sleep_current_ua=1.6,
    infrastructure="self-owned gateways", per_device_fee=False, needs_cellular_coverage=False)
REDCAP = Technology(
    name="5G RedCap", tx_power_dbm=23, sensitivity_dbm=-117,
    active_current_ma=300, active_time_s=2.0, sleep_current_ua=5.0,
    infrastructure="carrier-owned", per_device_fee=True, needs_cellular_coverage=True)

# Fixed chart colour per technology (validated categorical palette, colour-blind safe).
COLOURS = {"NB-IoT": "#257de0", "LTE-M (CE-B)": "#f47230",
           "LoRaWAN SF12": "#00b894", "5G RedCap": "#f2a600"}
TEXT, TEXT_2, GRID = "#1f1f1f", "#5c5c5c", "#e7e7e7"


# --- Output helpers --------------------------------------------------------------------

class Report:
    """Collects lines so the same text goes to the console and to part_b_output.txt."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, text: str = "") -> None:
        print(text)
        self.lines.append(text)

    def table(self, headers: list[str], rows: list[list[str]], align: str | None = None) -> None:
        """Plain-text table; also valid Markdown, so it pastes into the report/slides."""
        align = align or "l" + "r" * (len(headers) - 1)
        widths = [max(len(str(x)) for x in col) for col in zip(headers, *rows)]

        def fmt(cells):
            out = [str(c).ljust(w) if a == "l" else str(c).rjust(w)
                   for c, w, a in zip(cells, widths, align)]
            return "| " + " | ".join(out) + " |"

        self(fmt(headers))
        # Markdown separator: "---:" marks a right-aligned (numeric) column.
        self("| " + " | ".join("-" * (w - 1) + ":" if a == "r" else "-" * w
                               for w, a in zip(widths, align)) + " |")
        for r in rows:
            self(fmt(r))


def yes_no(flag: bool) -> str:
    return "yes" if flag else "NO"


# --- Sections ----------------------------------------------------------------------------

def print_inputs(out: Report, techs: list[Technology]) -> None:
    s = SCENARIO
    out("=" * 78)
    out("MINI PROJECT 4.1 - PART B: LPWAN LINK-BUDGET AND BATTERY-LIFE COMPARISON")
    out("=" * 78)
    out(f"Scenario : {s.devices} sensors, {s.area_km2:g} km2 farm, {s.payload_bytes}-byte reading "
        f"every {s.report_interval_s / 60:g} min, max distance {s.max_distance_km:g} km")
    out(f"Battery  : {s.battery_v:g} V, {s.battery_mah:,.0f} mAh primary lithium, "
        f"target {s.target_years:g} years ({s.cycles_per_year:,.0f} reports/year)")
    out(f"Context  : cellular coverage nearby = {yes_no(s.cellular_coverage_nearby)}, "
        f"avoid per-device fees = {yes_no(s.avoid_per_device_fees)}")
    out(f"Path loss: PL(d) = {MODEL.pl_d0_db} + 10 x n x log10(d / {MODEL.d0_km:g} km), "
        f"n = {MODEL.exponent} (open rural)")
    out(f"LoRa SF12: PHY payload {LORA_PHY_PAYLOAD} B ({s.payload_bytes} B + "
        f"{LORAWAN_OVERHEAD_BYTES} B LoRaWAN overhead), BW 125 kHz, CR 4/5, 8-symbol "
        f"preamble, CRC on, LDRO on -> time on air {LORA_AIRTIME_S * 1000:.1f} ms")
    out()
    out("Assumed radio and energy parameters (sources: part_b_link_budget/assumptions.md)")
    out.table(["Technology", "Tx (dBm)", "Sens. (dBm)", "Active (mA)", "Active (s)", "Sleep (uA)"],
              [[t.name, f"{t.tx_power_dbm:g}", f"{t.sensitivity_dbm:g}",
                f"{t.active_current_ma:g}", f"{t.active_time_s:.3f}", f"{t.sleep_current_ua:g}"]
               for t in techs])
    out()


def print_results(out: Report, results: list[Result]) -> None:
    out(f"1) COVERAGE at {SCENARIO.max_distance_km:g} km "
        f"(path loss {results[0].path_loss_db:.1f} dB)")
    out.table(["Technology", "MCL (dB)", "Path loss (dB)", "Margin (dB)", "Max range (km)",
               "Link closes"],
              [[r.tech.name, f"{r.mcl_db:.1f}", f"{r.path_loss_db:.1f}", f"{r.margin_db:+.1f}",
                f"{r.max_range_km:.1f}", yes_no(r.meets_coverage)] for r in results],
              align="lrrrrl")
    out()
    out("2) BATTERY LIFE")
    out.table(["Technology", "mAh/cycle", "mAh/year", "Years", f">= {SCENARIO.target_years:g} y"],
              [[r.tech.name, f"{r.mah_per_cycle:.5f}", f"{r.mah_per_year:,.0f}",
                f"{r.years:.1f}", yes_no(r.meets_battery)] for r in results],
              align="lrrrl")
    out("   Note: estimates ignore battery self-discharge and derating. Any value far above")
    out("   ~15-20 years means the battery's shelf life, not the radio, sets the real limit.")
    out()


def print_lora_checks(out: Report) -> None:
    dc = duty_cycle(LORA_AIRTIME_S, SCENARIO.report_interval_s)
    # Pure-ALOHA channel load: total airtime offered per second, spread over the channels.
    load = SCENARIO.devices * LORA_AIRTIME_S / SCENARIO.report_interval_s / LORA_UPLINK_CHANNELS
    success = float(np.exp(-2 * load))
    out("3) LoRaWAN FEASIBILITY CHECKS (SF12, EU868)")
    out(f"   Duty cycle per device : {dc * 100:.3f} %  (limit {LORA_EU868_DUTY_LIMIT * 100:g} %) "
        f"-> {'OK' if dc <= LORA_EU868_DUTY_LIMIT else 'EXCEEDED'}")
    out(f"   Payload               : {SCENARIO.payload_bytes} B  (max {LORA_SF12_MAX_APP_PAYLOAD} B "
        f"at SF12/DR0) -> {'OK' if SCENARIO.payload_bytes <= LORA_SF12_MAX_APP_PAYLOAD else 'TOO LARGE'}")
    out(f"   Channel load (ALOHA)  : G = {load:.4f} per channel over {LORA_UPLINK_CHANNELS} channels "
        f"-> ~{success * 100:.1f} % of uplinks collision-free")
    out()


def compare(exponent: float | None = None, include_redcap: bool = False) -> list[Result]:
    """Evaluate the technologies for the scenario; `exponent` overrides n (Lab Task 6)."""
    model = MODEL if exponent is None else replace(MODEL, exponent=exponent)
    techs = [NB_IOT, LTE_M, LORAWAN] + ([REDCAP] if include_redcap else [])
    return [evaluate(t, SCENARIO, model) for t in techs]


def requirement_checks(result: Result, scenario: Scenario = SCENARIO) -> dict[str, bool]:
    """The four pass/fail checks behind the recommendation (used by the CLI and the web UI)."""
    t = result.tech
    return {
        "margin": result.meets_coverage,
        "battery": result.meets_battery,
        "network_exists": (not t.needs_cellular_coverage) or scenario.cellular_coverage_nearby,
        "no_device_fee": (not t.per_device_fee) or (not scenario.avoid_per_device_fees),
    }


DECISION_AXES = ("Data rate", "Range & coverage", "Battery life", "Mobility",
                 "Infrastructure ownership", "Cost per device")


def decision_axes(result: Result, scenario: Scenario = SCENARIO) -> list[dict]:
    """The six Section 4.3 axes for one technology in this scenario: ok flag + short reason."""
    c = requirement_checks(result, scenario)
    t = result.tech
    bits_per_s = scenario.payload_bytes * 8 / scenario.report_interval_s
    return [
        {"axis": "Data rate", "ok": True,
         "note": f"{scenario.payload_bytes} B every {scenario.report_interval_s / 60:g} min "
                 f"(~{bits_per_s:.2f} bit/s) is trivial for every option"},
        {"axis": "Range & coverage", "ok": c["margin"],
         "note": f"{result.margin_db:+.1f} dB margin at {scenario.max_distance_km:g} km"},
        {"axis": "Battery life", "ok": c["battery"],
         "note": f"{result.years:.1f} years vs {scenario.target_years:g}-year target"},
        {"axis": "Mobility", "ok": True,
         "note": "Sensors are stationary, so handover support is not needed"},
        {"axis": "Infrastructure ownership", "ok": c["network_exists"],
         "note": ("Farm installs and owns its gateways" if not t.needs_cellular_coverage
                  else "Needs an operator cell site; there is no cellular coverage nearby")},
        {"axis": "Cost per device", "ok": c["no_device_fee"],
         "note": ("One-off gateway cost, no per-device fee" if not t.per_device_fee
                  else f"Recurring carrier subscription x {scenario.devices} devices")},
    ]


def print_decision(out: Report, results: list[Result]) -> list[str]:
    out("4) REQUIREMENT CHECK (numbers + Section 4.3 decision axes)")
    rows, passing = [], []
    for r in results:
        c = requirement_checks(r)
        coverage_ok, fees_ok = c["network_exists"], c["no_device_fee"]
        checks = list(c.values())
        if all(checks):
            passing.append(r.tech.name)
        rows.append([r.tech.name, yes_no(r.meets_coverage), yes_no(r.meets_battery),
                     yes_no(coverage_ok), yes_no(fees_ok), r.tech.infrastructure,
                     "PASS" if all(checks) else "fail"])
    out.table(["Technology", "Margin > 0", "Battery >= 5 y", "Network exists",
               "No per-device fee", "Infrastructure", "Overall"], rows,
              align="lllllll")
    out("   'Network exists': cellular options need an operator base station within range;")
    out("   the brief states there is no cellular coverage nearby, so their link budget")
    out("   assumes infrastructure that is not there. LoRaWAN gateways can be self-installed.")
    out()
    if passing:
        out(f"RECOMMENDATION: {', '.join(passing)} (meets every numeric and qualitative requirement)")
    else:
        out("RECOMMENDATION: no technology meets every requirement")
    out()
    return passing


def print_sweep(out: Report, techs: list[Technology]) -> None:
    out("5) SENSITIVITY TO THE PATH-LOSS EXPONENT n (Lab Task 6)")
    headers = ["n", "PL @ 8 km (dB)"] + [f"{t.name} margin" for t in techs]
    rows = []
    for n in SWEEP_EXPONENTS:
        pl = path_loss_db(SCENARIO.max_distance_km, MODEL, exponent=n)
        margins = [coverage_margin_db(max_coupling_loss_db(t.tx_power_dbm, t.sensitivity_dbm), pl)
                   for t in techs]
        rows.append([f"{n:.1f}", f"{pl:.1f}"] + [f"{float(m):+.1f}" for m in margins])
    out.table(headers, rows)
    out()
    out("   Max range (km) where margin = 0:")
    rows = [[f"{n:.1f}"] + [f"{float(max_range_km(max_coupling_loss_db(t.tx_power_dbm, t.sensitivity_dbm), MODEL, n)):.1f}"
                            for t in techs] for n in SWEEP_EXPONENTS]
    out.table(["n"] + [t.name for t in techs], rows)
    out("   All technologies share the same path loss, so n shifts every margin by the same")
    out("   amount: the ranking by margin never changes, only the absolute headroom does.")
    out()


# --- Files ---------------------------------------------------------------------------

def save_csv(path: Path, results: list[Result]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["technology", "tx_power_dbm", "sensitivity_dbm", "mcl_db", "path_loss_db",
                    "margin_db", "max_range_km", "active_current_ma", "active_time_s",
                    "sleep_current_ua", "mah_per_cycle", "mah_per_year", "battery_years",
                    "meets_coverage", "meets_battery", "infrastructure", "per_device_fee"])
        for r in results:
            t = r.tech
            w.writerow([t.name, t.tx_power_dbm, t.sensitivity_dbm, round(r.mcl_db, 2),
                        round(r.path_loss_db, 2), round(r.margin_db, 2), round(r.max_range_km, 2),
                        t.active_current_ma, round(t.active_time_s, 4), t.sleep_current_ua,
                        round(r.mah_per_cycle, 6), round(r.mah_per_year, 1), round(r.years, 2),
                        r.meets_coverage, r.meets_battery, t.infrastructure, t.per_device_fee])


def _style(ax, title: str, subtitle: str) -> None:
    ax.set_title(title, loc="left", fontsize=13, fontweight="bold", color=TEXT, pad=22)
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=9.5, color=TEXT_2)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#bdbdbd")
    ax.tick_params(colors=TEXT_2, labelsize=10)
    ax.set_axisbelow(True)


def save_charts(out_dir: Path, results: list[Result], techs: list[Technology], sweep: bool) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    saved = []
    names = [r.tech.name for r in results]
    colours = [COLOURS[n] for n in names]
    y = np.arange(len(names))[::-1]  # first technology on top

    # Chart 1 - coverage margin
    fig, ax = plt.subplots(figsize=(8, 0.75 * len(names) + 1.8), dpi=150)
    margins = [r.margin_db for r in results]
    ax.barh(y, margins, color=colours, height=0.55, edgecolor="white", linewidth=2)
    for yi, m in zip(y, margins):
        ax.text(m + 0.4, yi, f"{m:+.1f} dB", va="center", fontsize=10, color=TEXT)
    ax.axvline(0, color="#7a7a7a", linewidth=1)
    ax.set_yticks(y, names)
    ax.set_xlim(min(0, min(margins)) - 1, max(margins) * 1.18)
    ax.set_xlabel("Coverage margin (dB)  =  MCL - path loss", color=TEXT_2)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    _style(ax, f"Coverage margin at {SCENARIO.max_distance_km:g} km",
           f"Log-distance model, PL(1 km) = {MODEL.pl_d0_db} dB, n = {MODEL.exponent}; "
           "positive = link closes")
    fig.tight_layout()
    path = out_dir / "chart_coverage_margin.png"
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    saved.append(path)

    # Chart 2 - battery life with 5-year target line
    fig, ax = plt.subplots(figsize=(8, 0.75 * len(names) + 1.8), dpi=150)
    years = [r.years for r in results]
    ax.barh(y, years, color=colours, height=0.55, edgecolor="white", linewidth=2)
    for yi, yrs in zip(y, years):
        ax.text(yrs + max(years) * 0.01, yi, f"{yrs:.1f} y", va="center", fontsize=10, color=TEXT)
    ax.axvline(SCENARIO.target_years, color=TEXT, linestyle="--", linewidth=1.2)
    ax.text(SCENARIO.target_years, y.max() + 0.55, f" {SCENARIO.target_years:g}-year target",
            fontsize=9.5, color=TEXT, va="bottom")
    ax.set_yticks(y, names)
    ax.set_xlim(0, max(years) * 1.15)
    ax.set_ylim(-0.6, y.max() + 0.9)
    ax.set_xlabel("Estimated battery life (years)", color=TEXT_2)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    _style(ax, "Estimated battery life",
           f"{SCENARIO.battery_mah:,.0f} mAh, one {SCENARIO.payload_bytes}-byte report every "
           f"{SCENARIO.report_interval_s / 60:g} min; no self-discharge (see assumptions.md)")
    fig.tight_layout()
    path = out_dir / "chart_battery_life.png"
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    saved.append(path)

    # Chart 3 - margin vs path-loss exponent
    if sweep:
        fig, ax = plt.subplots(figsize=(8, 4.8), dpi=150)
        n_line = np.linspace(min(SWEEP_EXPONENTS), max(SWEEP_EXPONENTS), 50)
        pl_line = path_loss_db(SCENARIO.max_distance_km, MODEL, exponent=n_line)
        pl_pts = path_loss_db(SCENARIO.max_distance_km, MODEL, exponent=np.array(SWEEP_EXPONENTS))
        ends = []
        for t in techs:
            mcl = max_coupling_loss_db(t.tx_power_dbm, t.sensitivity_dbm)
            c = COLOURS[t.name]
            ax.plot(n_line, mcl - pl_line, color=c, linewidth=2, label=t.name)
            ax.plot(SWEEP_EXPONENTS, mcl - pl_pts, "o", color=c, markersize=7,
                    markeredgecolor="white", markeredgewidth=2)
            ends.append([float(mcl - pl_line[-1]), t.name])
        # End labels: keep at least MIN_GAP dB apart so close lines don't collide.
        MIN_GAP = 1.8
        ends.sort(reverse=True)
        label_y = [e[0] for e in ends]
        for i in range(1, len(label_y)):
            label_y[i] = min(label_y[i], label_y[i - 1] - MIN_GAP)
        for (value, name), ly in zip(ends, label_y):
            ax.text(n_line[-1] + 0.08, ly, f"{name}  {value:+.1f} dB", va="center",
                    fontsize=9.5, color=TEXT)
        ax.axhline(0, color="#7a7a7a", linewidth=1)
        ax.axvline(MODEL.exponent, color="#bdbdbd", linewidth=1, linestyle=":")
        ax.text(MODEL.exponent, ax.get_ylim()[1], " baseline n = 3.5", fontsize=9,
                color=TEXT_2, va="top")
        ax.set_xticks(SWEEP_EXPONENTS)
        ax.set_xlim(min(SWEEP_EXPONENTS) - 0.1, max(SWEEP_EXPONENTS) + 0.9)
        ax.set_xlabel("Path-loss exponent n  (2.5 near line-of-sight ... 4.0 dense clutter)",
                      color=TEXT_2)
        ax.set_ylabel("Coverage margin at 8 km (dB)", color=TEXT_2)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.legend(loc="upper right", frameon=False, fontsize=9.5)
        _style(ax, "Coverage margin vs path-loss exponent",
               "Parallel lines: n moves every technology's margin equally, so the ranking never changes")
        fig.tight_layout()
        path = out_dir / "chart_margin_vs_n.png"
        fig.savefig(path, facecolor="white")
        plt.close(fig)
        saved.append(path)

    return saved


# --- Main ------------------------------------------------------------------------------

def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="LPWAN link-budget and battery-life comparison")
    p.add_argument("--redcap", action="store_true", help="include 5G RedCap (Lab Task 5)")
    p.add_argument("--sweep", action="store_true",
                   help="sweep path-loss exponent n = 2.5, 3.0, 3.5, 4.0 (Lab Task 6)")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT,
                   help="output folder for txt, csv and charts (default: evidence/outputs)")
    p.add_argument("--no-save", action="store_true", help="print only, write no files")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    results = compare(include_redcap=args.redcap)
    techs = [r.tech for r in results]

    out = Report()
    print_inputs(out, techs)
    print_results(out, results)
    print_lora_checks(out)
    print_decision(out, results)
    if args.sweep:
        print_sweep(out, techs)
    if args.redcap:
        out("RedCap values are representative assumptions (Lab Task 5), not given in the brief.")
        out()

    if not args.no_save:
        args.out.mkdir(parents=True, exist_ok=True)
        txt = args.out / "part_b_output.txt"
        txt.write_text("\n".join(out.lines) + "\n", encoding="utf-8")
        csv_path = args.out / "part_b_results.csv"
        save_csv(csv_path, results)
        charts = save_charts(args.out, results, techs, args.sweep)
        print("Saved:")
        for p in [txt, csv_path, *charts]:
            print(f"  {p.relative_to(PROJECT_ROOT) if p.is_relative_to(PROJECT_ROOT) else p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
