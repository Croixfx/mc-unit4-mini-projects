"""Unit tests for the Mini Project 4.2 technology selector.

The four Section 4.3 worked scenarios are the brief's validation set (step 6), so each
must keep the top pick the lecture notes give.
"""

import dataclasses

import pytest

import iot_selector as sel


def top(scenario):
    return sel.score(scenario)[0]


def by_name(fragment):
    return next(s for s in sel.SCENARIOS if fragment in s.name)


@pytest.mark.parametrize("fragment, expected", [
    ("water meter", "NB-IoT"),
    ("shipping container", "LTE-M"),
    ("Factory-floor", "BLE/Zigbee"),
    ("Wearable", "BLE/Zigbee"),
    ("MP 4.1 farm", "LoRaWAN"),           # agrees with the MP 4.1 link-budget result
])
def test_section_4_3_top_picks(fragment, expected):
    assert top(by_name(fragment)).tech == expected


def test_container_gets_satellite_note_and_cellular_runner_up():
    ranking = sel.score(by_name("shipping container"))
    assert ranking[1].tech == "5G RedCap"                  # "LTE-M (or RedCap)"
    assert "satellite" in ranking[0].why


def test_factory_runner_up_is_private_lorawan():
    assert sel.score(by_name("Factory-floor"))[1].tech == "LoRaWAN"


def test_standalone_wearable_shifts_to_cellular_when_mobility_weighs_more():
    # Notes: a standalone pendant uses LTE-M/RedCap instead of BLE via a phone.
    heavy = dataclasses.replace(by_name("Wearable"), weights={"mobility": 4})
    assert top(heavy).tech == "LTE-M"


def test_every_ranking_is_complete_sorted_and_in_range():
    for s in sel.SCENARIOS:
        ranking = sel.score(s)
        assert sorted(r.tech for r in ranking) == sorted(sel.TECHS)
        scores = [r.score for r in ranking]
        assert scores == sorted(scores, reverse=True)
        assert all(0 <= x <= 100 for x in scores)
        assert all(r.why for r in ranking)


def test_mobility_rule_penalises_non_handover_techs():
    lora = next(r for r in sel.score(by_name("shipping container")) if r.tech == "LoRaWAN")
    assert any("handover" in note for note in lora.rules)


def test_knock_out_caps_techs_that_cannot_cover_the_area():
    ble = next(r for r in sel.score(by_name("MP 4.1 farm")) if r.tech == "BLE/Zigbee")
    assert ble.score <= 40


@pytest.mark.parametrize("size, interval, level", [
    (4, 86_400, 0),        # a few bytes a day (water meter)
    (12, 1_800, 1),        # MP 4.1 farm: 12 B every 30 min
    (50, 10, 2),           # GPS fix every 10 s
    (2_000, 2, 3),         # bursty telemetry
    (50_000, 1, 4),        # a still image a second
    (500_000, 1, 5),       # video
])
def test_data_rate_level(size, interval, level):
    assert sel.data_rate_level(size, interval) == level


def test_bad_inputs_are_rejected():
    with pytest.raises(ValueError):
        sel.Scenario("x", 1, "underwater", 1, "stationary", "self", 3)
    with pytest.raises(ValueError):
        sel.Scenario("x", 1, "wide_area", 1, "stationary", "self", 3, weights={"speed": 2})
    with pytest.raises(ValueError):
        sel.data_rate_level(10, 0)


def test_cli_custom_scenario(capsys):
    rc = sel.main(["--msg-bytes", "12", "--interval-s", "1800", "--coverage", "long_range_rural",
                   "--battery-years", "5", "--mobility", "stationary", "--ownership", "self",
                   "--cost", "4", "--weight", "battery=2"])
    out = capsys.readouterr().out
    assert rc == 0
    first = next(line for line in out.splitlines() if line.lstrip().startswith("1."))
    assert "LoRaWAN" in first


def test_cli_only_filters_scenarios(capsys):
    assert sel.main(["--all", "--only", "water", "--only", "WEARABLE"]) == 0
    titles = [l for l in capsys.readouterr().out.splitlines() if l.startswith("===")]
    assert len(titles) == 2 and "water meter" in titles[0] and "Wearable" in titles[1]


def test_markdown_has_summary_row_per_scenario():
    md = sel.markdown(sel.SCENARIOS)
    assert md.count("| yes |") == 5          # 4 Section 4.3 scenarios + the MP 4.1 check
