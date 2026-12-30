"""Tests for the interval settings of both entry points."""

import threading

import pytest
from src import fan_sync, main
from src.collector import ACInfinityCollector
from src.config import get_interval


@pytest.mark.parametrize(
    "entry_point, client, name",
    [
        (main.main, main.ACInfinityClient, "POLL_INTERVAL"),
        (fan_sync.main, fan_sync.ACInfinityFanSync, "SYNC_INTERVAL"),
    ],
    ids=["exporter", "fan-sync"],
)
@pytest.mark.parametrize("value", ["0", "-1", "1.5", "often"])
def test_a_bad_interval_stops_the_start(
    entry_point, client, name, value, monkeypatch, caplog
):
    """It must stop before the first API call and name the variable."""
    for variable in (
        "ACINFINITY_EMAIL",
        "ACINFINITY_PASSWORD",
        "EXHAUST_CONTROLLER",
        "INTAKE_CONTROLLER",
    ):
        monkeypatch.setenv(variable, variable)
    monkeypatch.setenv(name, value)
    monkeypatch.setattr(client, "authenticate", lambda _self: pytest.fail("API call"))

    with pytest.raises(SystemExit) as error:
        entry_point()

    assert error.value.code == 1
    assert name in caplog.text


@pytest.mark.parametrize("value, expected", [(None, 60), ("", 60), ("5", 5)])
def test_a_valid_or_unset_interval_is_used(value, expected, monkeypatch):
    """Empty counts as unset, as it does for the other variables."""
    monkeypatch.delenv("POLL_INTERVAL", raising=False)
    if value is not None:
        monkeypatch.setenv("POLL_INTERVAL", value)

    assert get_interval("POLL_INTERVAL", 60) == expected


def test_a_long_interval_does_not_delay_the_shutdown(monkeypatch):
    """The wait between two polls ends when the exporter stops."""
    collector = ACInfinityCollector(None, poll_interval=3600)  # type: ignore[arg-type]
    polled = threading.Event()
    monkeypatch.setattr(collector, "collect", polled.set)

    collector.start()
    assert polled.wait(timeout=5)
    collector.stop()

    thread = collector._thread  # pylint: disable=protected-access
    assert thread is not None
    assert not thread.is_alive()
