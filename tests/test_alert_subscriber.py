"""Alert subscriber routing, incl. Lab Task 1 (factory/line3/+). No broker needed."""

from types import SimpleNamespace

import pytest

import alert_subscriber as alert
import config

USERDATA = {"threshold": 90.0, "topic": config.ALERT_SUBSCRIPTION}


def deliver(topic, payload, retain=False, userdata=USERDATA):
    alert.on_message(None, userdata, SimpleNamespace(topic=topic, payload=payload.encode(), retain=retain))


@pytest.fixture(autouse=True)
def no_log_file(monkeypatch):
    monkeypatch.setattr(config, "_log_file", None)


def test_default_filters_unchanged():
    assert alert.subscription_filters(config.ALERT_SUBSCRIPTION) == ["factory/+/temperature", "factory/+/status"]


def test_line3_wildcard_does_not_double_subscribe_status():
    # factory/line3/+ already matches factory/line3/status; a second status filter would
    # make Mosquitto deliver the LWT twice.
    assert alert.subscription_filters(config.LINE3_SUBSCRIPTION) == ["factory/line3/+"]


def test_temperature_above_threshold_alerts(capsys):
    deliver("factory/line3/temperature", "92.5")
    assert "ALERT factory/line3/temperature = 92.5" in capsys.readouterr().out


def test_temperature_at_threshold_is_silent(capsys):
    deliver("factory/line3/temperature", "90.0")
    assert capsys.readouterr().out == ""


def test_humidity_never_compared_with_temperature_threshold(capsys):
    deliver("factory/line3/humidity", "95.0", userdata={**USERDATA, "topic": config.LINE3_SUBSCRIPTION})
    assert capsys.readouterr().out == ""   # received (logged to file), but no ALERT


def test_lwt_offline_alerts(capsys):
    deliver("factory/line3/status", "offline")
    assert "ALERT factory/line3 sensor OFFLINE" in capsys.readouterr().out
