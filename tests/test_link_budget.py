"""Unit tests for the Part B link-budget and battery model.

Expected values are worked out by hand from the formulas in the brief, so a test
failure means the code no longer matches the brief, not just that it changed.
"""

import math

import numpy as np
import pytest

import link_budget_compare as cli
from lpwan_model import (
    PathLossModel, Scenario, Technology, battery_life_years, coverage_margin_db,
    duty_cycle, evaluate, lora_time_on_air_s, mah_per_cycle, max_coupling_loss_db,
    max_range_km, path_loss_db,
)

PL_8KM = 91.5 + 35 * math.log10(8)  # = 123.1065... dB


# --- Maximum Coupling Loss (step 11) -------------------------------------------

@pytest.mark.parametrize("tx, sens, expected", [
    (23, -129, 152.0),   # NB-IoT
    (23, -125, 148.0),   # LTE-M CE Mode B
    (14, -137, 151.0),   # LoRaWAN SF12
])
def test_mcl_matches_brief(tx, sens, expected):
    assert max_coupling_loss_db(tx, sens) == expected


# --- Path loss and margin (step 12) ----------------------------------------------

def test_path_loss_at_reference_distance_is_pl_d0():
    assert path_loss_db(1.0) == pytest.approx(91.5)


def test_path_loss_at_8km_rural():
    assert path_loss_db(8.0) == pytest.approx(PL_8KM)
    assert path_loss_db(8.0) == pytest.approx(123.11, abs=0.01)


def test_path_loss_grows_10n_db_per_decade():
    model = PathLossModel(exponent=3.5)
    assert path_loss_db(10.0, model) - path_loss_db(1.0, model) == pytest.approx(35.0)


def test_path_loss_vectorised_over_exponent():
    n = np.array([2.5, 3.0, 3.5, 4.0])
    expected = 91.5 + 10 * n * math.log10(8)
    np.testing.assert_allclose(path_loss_db(8.0, exponent=n), expected)


def test_path_loss_rejects_non_positive_distance():
    with pytest.raises(ValueError):
        path_loss_db(0.0)


@pytest.mark.parametrize("mcl, expected", [(152, 28.89), (148, 24.89), (151, 27.89)])
def test_coverage_margins_at_8km(mcl, expected):
    assert float(coverage_margin_db(mcl, PL_8KM)) == pytest.approx(expected, abs=0.01)


def test_max_range_is_where_margin_is_zero():
    for mcl in (140.0, 148.0, 151.0, 152.0):
        d = float(max_range_km(mcl))
        assert path_loss_db(d) == pytest.approx(mcl)


def test_margin_ranking_independent_of_exponent():
    """Lab Task 6: all technologies share PL, so n never changes the ranking."""
    mcls = np.array([152.0, 148.0, 151.0, 140.0])
    rankings = {tuple(np.argsort(-(mcls - path_loss_db(8.0, exponent=n))))
                for n in (2.5, 3.0, 3.5, 4.0)}
    assert len(rankings) == 1


# --- LoRa time on air (Semtech formula) -----------------------------------------

def test_lora_sf12_airtime_for_12_byte_lorawan_uplink():
    # 12 B + 13 B LoRaWAN overhead = 25 B; SF12/125 kHz/CR4/5, LDRO on:
    # Tsym = 32.768 ms, preamble 12.25 Tsym, payload 8 + ceil(196/40)*5 = 33 Tsym
    # -> (12.25 + 33) * 32.768 ms = 1482.752 ms
    assert lora_time_on_air_s(25, sf=12) == pytest.approx(1.482752, abs=1e-6)


def test_lora_sf7_airtime_known_value():
    # 10 B app payload + 13 B = 23 B at SF7/125 kHz -> 61.696 ms
    # (matches the commonly published 61.7 ms for this case)
    assert lora_time_on_air_s(23, sf=7) == pytest.approx(0.061696, abs=1e-6)


def test_lora_ldro_enabled_automatically_only_for_sf11_sf12():
    # SF12, 51 B: LDRO on -> 8 + ceil(404/40)*5 = 63 symbols; off -> 8 + ceil(404/48)*5 = 53.
    # (For 25 B both round to 33 symbols, so a larger payload is needed to see LDRO.)
    t_sym = 4096 / 125_000
    assert lora_time_on_air_s(51, sf=12) == pytest.approx((12.25 + 63) * t_sym)
    assert lora_time_on_air_s(51, sf=12, low_data_rate_optimize=False) == pytest.approx((12.25 + 53) * t_sym)
    # SF7: automatic must equal explicit off.
    assert lora_time_on_air_s(23, sf=7) == lora_time_on_air_s(23, sf=7, low_data_rate_optimize=False)


def test_lora_rejects_invalid_sf():
    with pytest.raises(ValueError):
        lora_time_on_air_s(25, sf=13)


# --- Energy and battery (step 13) ------------------------------------------------

def test_mah_per_cycle_hand_calculation():
    # 220 mA for 2 s + 2.7 uA for 1798 s, over 3600 s/h
    expected = (220 * 2 + 0.0027 * 1798) / 3600
    assert mah_per_cycle(220, 2.0, 2.7, 1800) == pytest.approx(expected)


def test_mah_per_cycle_rejects_active_longer_than_period():
    with pytest.raises(ValueError):
        mah_per_cycle(100, 2000, 1, 1800)


def test_cycles_per_year_for_30_minute_reports():
    assert Scenario().cycles_per_year == pytest.approx(17_520)


def test_battery_life_simple_case():
    # 1 mAh per cycle, 1000 cycles/year, 19000 mAh -> 19 years
    assert battery_life_years(19_000, 1.0, 1_000) == pytest.approx(19.0)


def test_lora_duty_cycle_within_eu868_limit():
    assert duty_cycle(lora_time_on_air_s(25, sf=12), 1800) < 0.01


# --- End-to-end checks against the brief's Expected Observations -----------------

def test_all_three_close_the_link_and_lte_m_has_smallest_margin():
    results = {t.name: evaluate(t) for t in (cli.NB_IOT, cli.LTE_M, cli.LORAWAN)}
    assert all(r.margin_db > 0 for r in results.values())
    assert min(results, key=lambda n: results[n].margin_db) == cli.LTE_M.name


def test_lte_m_has_shortest_battery_life():
    results = {t.name: evaluate(t) for t in (cli.NB_IOT, cli.LTE_M, cli.LORAWAN)}
    assert min(results, key=lambda n: results[n].years) == cli.LTE_M.name


def test_only_lorawan_passes_every_requirement(capsys):
    results = [evaluate(t) for t in (cli.NB_IOT, cli.LTE_M, cli.LORAWAN, cli.REDCAP)]
    passing = cli.print_decision(cli.Report(), results)
    assert passing == [cli.LORAWAN.name]


def test_cli_runs_without_saving(capsys):
    assert cli.main(["--redcap", "--sweep", "--no-save"]) == 0
    out = capsys.readouterr().out
    assert "RECOMMENDATION: LoRaWAN SF12" in out
    assert "Lab Task 6" in out


def test_cli_saves_all_outputs(tmp_path):
    assert cli.main(["--redcap", "--sweep", "--out", str(tmp_path)]) == 0
    for name in ("part_b_output.txt", "part_b_results.csv", "chart_coverage_margin.png",
                 "chart_battery_life.png", "chart_margin_vs_n.png"):
        assert (tmp_path / name).stat().st_size > 0, name


def test_evaluate_uses_custom_technology():
    t = Technology("Test", 20, -120, 100, 1.0, 1.0, "x", False, False)
    r = evaluate(t)
    assert r.mcl_db == 140.0
    assert r.margin_db == pytest.approx(140.0 - PL_8KM)
