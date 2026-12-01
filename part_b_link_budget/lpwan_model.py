"""Link-budget and battery-life model for Mini Project 4.1, Part B.

Pure functions only (no printing, no files), so every formula can be unit-tested.
All decibel quantities are in dB/dBm, distances in km, currents in mA unless the
name says otherwise (e.g. ``_ua`` for microamps).

Formulas (from the brief, procedure steps 11-13):
    MCL            = P_tx - sensitivity
    PL(d)          = PL(d0) + 10 * n * log10(d / d0)        (log-distance model)
    margin         = MCL - PL(d)
    mAh per cycle  = (I_active * t_active + I_sleep * (T - t_active)) / 3600
    years          = capacity / (mAh per cycle * cycles per year)
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

SECONDS_PER_HOUR = 3600.0
HOURS_PER_YEAR = 365.0 * 24.0  # 8760 h; leap days ignored


# --- Inputs -------------------------------------------------------------------

@dataclass(frozen=True)
class Scenario:
    """Deployment scenario from procedure step 11 (farm soil sensors)."""
    devices: int = 200
    area_km2: float = 25.0
    payload_bytes: int = 12
    report_interval_s: float = 30 * 60.0
    max_distance_km: float = 8.0
    battery_mah: float = 19_000.0
    battery_v: float = 3.6
    target_years: float = 5.0
    cellular_coverage_nearby: bool = False
    avoid_per_device_fees: bool = True

    @property
    def cycles_per_year(self) -> float:
        return HOURS_PER_YEAR * SECONDS_PER_HOUR / self.report_interval_s


@dataclass(frozen=True)
class PathLossModel:
    """Log-distance path loss, procedure step 12."""
    pl_d0_db: float = 91.5   # free-space loss at d0 = 1 km, ~900 MHz
    d0_km: float = 1.0
    exponent: float = 3.5    # open rural terrain


@dataclass(frozen=True)
class Technology:
    """Radio parameters (step 11) and energy-per-cycle assumptions (step 13)."""
    name: str
    tx_power_dbm: float
    sensitivity_dbm: float
    active_current_ma: float   # average current while the radio is active
    active_time_s: float       # radio-active time per report (incl. repetitions)
    sleep_current_ua: float    # device floor current between reports
    infrastructure: str        # Section 4.3 axis: who owns the network
    per_device_fee: bool       # recurring carrier subscription per device?
    needs_cellular_coverage: bool


# --- Link budget ----------------------------------------------------------------

def max_coupling_loss_db(tx_power_dbm: float, sensitivity_dbm: float) -> float:
    """MCL = transmit power - receiver sensitivity (sensitivity is negative)."""
    return tx_power_dbm - sensitivity_dbm


def path_loss_db(distance_km, model: PathLossModel = PathLossModel(), exponent=None):
    """Log-distance path loss. Works on scalars and NumPy arrays (distance or n)."""
    n = model.exponent if exponent is None else exponent
    d = np.asarray(distance_km, dtype=float)
    if np.any(d <= 0):
        raise ValueError("distance must be > 0 km")
    result = model.pl_d0_db + 10.0 * np.asarray(n, dtype=float) * np.log10(d / model.d0_km)
    return float(result) if np.ndim(result) == 0 else result


def coverage_margin_db(mcl_db, path_loss):
    """Positive margin = the link closes with that much spare loss budget."""
    return np.asarray(mcl_db, dtype=float) - np.asarray(path_loss, dtype=float)


def max_range_km(mcl_db: float, model: PathLossModel = PathLossModel(), exponent=None):
    """Distance at which path loss equals MCL (margin = 0): inverse of the PL model."""
    n = model.exponent if exponent is None else exponent
    return model.d0_km * 10.0 ** ((mcl_db - model.pl_d0_db) / (10.0 * np.asarray(n, dtype=float)))


# --- LoRa airtime (Semtech) -----------------------------------------------------------

def lora_time_on_air_s(payload_bytes: int, sf: int = 12, bandwidth_hz: float = 125_000.0,
                       coding_rate: int = 1, preamble_symbols: int = 8,
                       explicit_header: bool = True, crc: bool = True,
                       low_data_rate_optimize: bool | None = None) -> float:
    """Time on air of one LoRa packet, Semtech formula (SX1276/SX1262 datasheets,
    AN1200.13 "LoRa Modem Designer's Guide").

    payload_bytes   PHY payload (for LoRaWAN: application payload + 13 bytes overhead)
    coding_rate     1..4 meaning 4/5..4/8
    low_data_rate_optimize  defaults to ON when the symbol time exceeds 16 ms
                    (SF11 and SF12 at 125 kHz), as LoRaWAN requires.
    """
    if not 6 <= sf <= 12:
        raise ValueError("spreading factor must be 6..12")
    t_sym = (2 ** sf) / bandwidth_hz
    if low_data_rate_optimize is None:
        low_data_rate_optimize = t_sym > 0.016
    de = 1 if low_data_rate_optimize else 0
    ih = 0 if explicit_header else 1
    crc_on = 1 if crc else 0

    t_preamble = (preamble_symbols + 4.25) * t_sym
    numerator = 8 * payload_bytes - 4 * sf + 28 + 16 * crc_on - 20 * ih
    payload_symbols = 8 + max(math.ceil(numerator / (4 * (sf - 2 * de))) * (coding_rate + 4), 0)
    return t_preamble + payload_symbols * t_sym


# --- Energy / battery --------------------------------------------------------------

def mah_per_cycle(active_current_ma: float, active_time_s: float,
                  sleep_current_ua: float, period_s: float) -> float:
    """Charge drawn in one reporting cycle: active burst + sleep for the rest."""
    if active_time_s > period_s:
        raise ValueError("active time cannot exceed the reporting period")
    sleep_ma = sleep_current_ua / 1000.0
    charge_mas = active_current_ma * active_time_s + sleep_ma * (period_s - active_time_s)
    return charge_mas / SECONDS_PER_HOUR


def battery_life_years(capacity_mah: float, mah_cycle: float, cycles_per_year: float) -> float:
    """Capacity divided by annual consumption (no self-discharge, no derating)."""
    return capacity_mah / (mah_cycle * cycles_per_year)


def duty_cycle(active_time_s: float, period_s: float) -> float:
    """Fraction of time transmitting (EU868 LoRaWAN sub-bands limit this to 1%)."""
    return active_time_s / period_s


# --- One-call evaluation ---------------------------------------------------------

@dataclass(frozen=True)
class Result:
    tech: Technology
    mcl_db: float
    path_loss_db: float
    margin_db: float
    max_range_km: float
    mah_per_cycle: float
    mah_per_year: float
    years: float
    meets_coverage: bool
    meets_battery: bool


def evaluate(tech: Technology, scenario: Scenario = Scenario(),
             model: PathLossModel = PathLossModel()) -> Result:
    mcl = max_coupling_loss_db(tech.tx_power_dbm, tech.sensitivity_dbm)
    pl = path_loss_db(scenario.max_distance_km, model)
    margin = float(coverage_margin_db(mcl, pl))
    per_cycle = mah_per_cycle(tech.active_current_ma, tech.active_time_s,
                              tech.sleep_current_ua, scenario.report_interval_s)
    per_year = per_cycle * scenario.cycles_per_year
    years = battery_life_years(scenario.battery_mah, per_cycle, scenario.cycles_per_year)
    return Result(tech=tech, mcl_db=mcl, path_loss_db=pl, margin_db=margin,
                  max_range_km=float(max_range_km(mcl, model)),
                  mah_per_cycle=per_cycle, mah_per_year=per_year, years=years,
                  meets_coverage=margin > 0, meets_battery=years >= scenario.target_years)
