"""Tests for the fan sync controller, the only code that changes a device."""

from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from src.fan_sync import ACInfinityFanSync, FanConfig, SyncConfig, main

from .fakes import FakeSession, raw_reply, reply

SETTINGS = {"modeSetid": "m-9", "offSpead": 0, "devHt": 90, "notNeeded": "x"}


def device(dev_id, name, speed, port=1):
    """Build a controller with one fan."""
    ports = [{"port": port, "speak": speed}]
    return {"devId": dev_id, "devName": name, "deviceInfo": {"ports": ports}}


def make_sync(exhaust=10, intake=1, **replies):
    """Return a logged-in fan sync wired to a fake session."""
    config = SyncConfig(
        exhaust=FanConfig("Main", 1), intake=FanConfig("Comms", 2), intake_ratio=0.8
    )
    sync = ACInfinityFanSync("me@example.com", "secret", config)
    devices = [device("11", "Main", exhaust), device("22", "Comms", intake, port=2)]
    session = FakeSession(
        **{
            "appUserLogin": reply({"appId": "tok-2"}),
            "devInfoListAll": reply(devices),
            "getdevModeSettingList": reply(SETTINGS),
            "addDevMode": reply(),
            **replies,
        }
    )
    sync.session = session  # type: ignore[assignment]
    sync.token = "tok-1"
    return sync, session


def test_sync_sets_the_intake_to_the_ratio_of_the_exhaust():
    """Exhaust 10 at 80% must switch the intake port, and only it, to 8."""
    sync, session = make_sync(exhaust=10, intake=1)

    assert sync.sync_once() is True
    (call,) = session.named("addDevMode")
    sent = {key: value[0] for key, value in parse_qs(urlsplit(call[1]).query).items()}
    assert sent == {
        "devId": "22",
        "port": "2",
        "atType": "2",
        "onSpead": "8",
        "speak": "8",
        "modeSetid": "m-9",
        "offSpead": "0",
        "devHt": "90",
    }
    assert call[2]["headers"] == {"token": "tok-1"}


def test_sync_writes_nothing_when_the_intake_is_already_right():
    """No write when there is no change."""
    sync, session = make_sync(exhaust=10, intake=8)

    assert sync.sync_once() is True
    assert not session.named("addDevMode")


@pytest.mark.parametrize(
    "devices",
    [
        [],
        [device("22", "Comms", 1, port=2)],
        [device("11", "Main", 10)],
        [device("11", "Main", 10, port=4), device("22", "Comms", 1, port=2)],
    ],
    ids=["no-devices", "no-exhaust", "no-intake", "wrong-exhaust-port"],
)
def test_sync_writes_nothing_when_it_cannot_read_the_fans(devices):
    """An incomplete picture must not move a fan."""
    sync, session = make_sync(devInfoListAll=reply(devices))

    assert sync.sync_once() is False
    assert not session.named("addDevMode")


@pytest.mark.parametrize(
    "answer",
    [reply(code=500), reply({}), raw_reply("oops"), requests.Timeout("slow")],
    ids=["api-error", "empty", "not-json", "timeout"],
)
def test_sync_writes_nothing_without_the_current_settings(answer):
    """The write replaces the port's settings, so it needs them first."""
    sync, session = make_sync(getdevModeSettingList=answer)

    assert sync.sync_once() is False
    assert not session.named("addDevMode")


@pytest.mark.parametrize(
    "answer",
    [reply(code=999999), reply(status=500), requests.ConnectionError("down")],
    ids=["api-error", "http-500", "offline"],
)
def test_a_rejected_write_is_reported(answer):
    """The API reports failure in the body as well as in the status."""
    sync, _ = make_sync(addDevMode=answer)

    assert sync.sync_once() is False


def test_an_expired_token_is_renewed_and_the_write_repeated():
    """A 401 on the write triggers one login and one retry."""
    sync, session = make_sync(addDevMode=[reply(status=401), reply()])

    assert sync.sync_once() is True
    assert session.named("addDevMode")[-1][2]["headers"] == {"token": "tok-2"}


@pytest.mark.parametrize(
    "exhaust, ratio, limits, expected",
    [
        (4, 0.85, (0, 10), 3),
        (7, 0.85, (0, 10), 6),
        (0, 0.85, (0, 10), 0),
        (10, 1.5, (0, 10), 10),
        (1, 0.1, (2, 10), 2),
        (10, 0.9, (0, 6), 6),
    ],
)
def test_intake_speed_is_rounded_and_clamped(exhaust, ratio, limits, expected):
    """The speed must stay inside the configured limits."""
    sync, _ = make_sync()
    sync.sync_config.intake_ratio = ratio
    sync.sync_config.min_speed, sync.sync_config.max_speed = limits

    assert sync.calculate_intake_speed(exhaust) == expected


def test_the_loop_survives_a_failing_cycle(monkeypatch):
    """One bad cycle must not end the service."""
    sync, _ = make_sync()
    cycles = []

    def failing_cycle():
        cycles.append(1)
        if len(cycles) == 2:
            sync.stop()
        raise ValueError("bad payload")

    monkeypatch.setattr(sync, "sync_once", failing_cycle)
    monkeypatch.setattr("src.fan_sync.time.sleep", lambda _seconds: None)

    sync.run(interval=1)

    assert len(cycles) == 2


def test_reading_gives_up_when_a_fresh_token_is_also_refused():
    """A 401 straight after a login must not log in again and again."""
    sync, session = make_sync(devInfoListAll=reply(status=401))

    assert sync.sync_once() is False
    assert len(session.named("appUserLogin")) == 1


def test_writing_gives_up_when_a_fresh_token_is_also_refused():
    """The same for the write, which would otherwise be sent repeatedly."""
    sync, session = make_sync(addDevMode=reply(status=401))

    assert sync.sync_once() is False
    assert len(session.named("addDevMode")) == 2


@pytest.mark.parametrize(
    "devices, exhaust, intake, written",
    [
        ([device("11", "Main", 10)], ("Main", 1), ("Main", 1), None),
        (
            [device("11", "Main", 10), device("11", "Comms", 10)],
            ("Main", 1),
            ("Comms", 1),
            None,
        ),
        (
            [device("11", "Main", 10), device("22", "Comms", 1)],
            ("Main", 1),
            ("Comms", 1),
            ("22", "1"),
        ),
        ([device("11", "Main", 10)], ("Main", 1), ("Main", 2), ("11", "2")),
    ],
    ids=["same-port", "two-names-one-device", "two-controllers", "two-ports"],
)
def test_the_exhaust_fan_is_never_the_one_that_is_set(
    devices, exhaust, intake, written
):
    """Syncing a fan to itself would slow it down on every cycle."""
    sync, session = make_sync(devInfoListAll=reply(devices))
    sync.sync_config.exhaust = FanConfig(*exhaust)
    sync.sync_config.intake = FanConfig(*intake)

    assert sync.sync_once() is (written is not None)
    sent = [parse_qs(urlsplit(url).query) for _, url, _ in session.named("addDevMode")]
    targets = [(query["devId"][0], query["port"][0]) for query in sent]
    assert targets == ([written] if written else [])


@pytest.mark.parametrize(
    "intake, intake_port, starts",
    [("Main", None, False), ("Main", "2", True), ("Comms", None, True)],
    ids=["same-port", "two-ports", "two-controllers"],
)
def test_start_is_refused_when_both_fans_are_one_port(
    intake, intake_port, starts, monkeypatch, caplog
):
    """Both ports default to 1, so one controller name used twice is enough."""
    for name, value in {
        "ACINFINITY_EMAIL": "me@example.com",
        "ACINFINITY_PASSWORD": "secret",
        "EXHAUST_CONTROLLER": "Main",
        "INTAKE_CONTROLLER": intake,
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("EXHAUST_PORT", raising=False)
    monkeypatch.delenv("INTAKE_PORT", raising=False)
    if intake_port:
        monkeypatch.setenv("INTAKE_PORT", intake_port)
    logins = []
    # A refused login ends main() here in the cases that may start.
    monkeypatch.setattr(
        ACInfinityFanSync, "authenticate", lambda _self: logins.append(1)
    )

    with pytest.raises(SystemExit):
        main()

    assert bool(logins) is starts
    assert ("INTAKE_PORT" in caplog.text) is not starts
