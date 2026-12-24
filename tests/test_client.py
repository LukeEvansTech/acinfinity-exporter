"""Tests for the exporter's API client."""

import pytest
import requests
from src.client import ACInfinityClient

from .fakes import FakeSession, raw_reply, reply

LOGIN_OK = {"appId": "tok-1"}


def make_client(**replies) -> tuple[ACInfinityClient, FakeSession]:
    """Return a client wired to a fake session."""
    client = ACInfinityClient("me@example.com", "p" * 30)
    session = FakeSession(**replies)
    client.session = session  # type: ignore[assignment]
    return client, session


def test_authenticate_stores_the_token_and_truncates_the_password():
    """The API only reads the first 25 characters of the password."""
    client, session = make_client(appUserLogin=reply(LOGIN_OK))

    assert client.authenticate() is True
    assert client.token == "tok-1"
    assert session.calls[0][2]["data"] == {
        "appEmail": "me@example.com",
        "appPasswordl": "p" * 25,
    }


@pytest.mark.parametrize(
    "answer",
    [
        reply(code=10001, msg="wrong password"),
        reply({}),
        reply(status=500),
        raw_reply("<html>maintenance</html>"),
        requests.ConnectionError("no route"),
    ],
    ids=["api-error", "no-app-id", "http-500", "not-json", "offline"],
)
def test_authenticate_failure_leaves_no_token(answer):
    """Every kind of failed login returns False."""
    client, _ = make_client(appUserLogin=answer)

    assert client.authenticate() is False
    assert not client.token


def test_get_devices_logs_in_first_and_sends_the_token():
    """The token goes in both the body and the header."""
    client, session = make_client(
        appUserLogin=reply(LOGIN_OK), devInfoListAll=reply([{"devId": "1"}])
    )

    assert client.get_devices() == [{"devId": "1"}]
    assert [call[0] for call in session.calls] == ["appUserLogin", "devInfoListAll"]
    assert session.calls[1][2]["data"] == {"userId": "tok-1"}
    assert session.calls[1][2]["headers"] == {"token": "tok-1"}


def test_get_devices_does_not_ask_for_devices_when_login_fails():
    """No token means no device request."""
    client, session = make_client(appUserLogin=reply(code=10001))

    assert client.get_devices() == []
    assert not session.named("devInfoListAll")


def test_get_devices_renews_an_expired_token():
    """A 401 triggers one login and one retry with the new token."""
    client, session = make_client(
        appUserLogin=reply({"appId": "tok-2"}),
        devInfoListAll=[reply(status=401), reply([{"devId": "1"}])],
    )
    client.token = "tok-old"

    assert client.get_devices() == [{"devId": "1"}]
    assert session.calls[-1][2]["headers"] == {"token": "tok-2"}


@pytest.mark.parametrize(
    "answer",
    [
        reply([{"devId": "1"}], code=500, msg="busy"),
        reply(status=503),
        raw_reply("not json"),
        requests.Timeout("slow"),
        reply(None),
    ],
    ids=["api-error", "http-503", "not-json", "timeout", "null-list"],
)
def test_get_devices_returns_nothing_on_failure(answer):
    """A failed fetch is an empty list, never an exception."""
    client, _ = make_client(devInfoListAll=answer)
    client.token = "tok-1"

    assert client.get_devices() == []


def test_get_devices_gives_up_when_a_fresh_token_is_also_refused():
    """A 401 straight after a login must not log in again and again."""
    client, session = make_client(
        appUserLogin=reply(LOGIN_OK), devInfoListAll=reply(status=401)
    )

    assert client.get_devices() == []
    assert len(session.named("appUserLogin")) == 2
