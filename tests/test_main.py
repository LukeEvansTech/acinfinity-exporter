"""Tests for the HTTP endpoints and the environment handling."""

import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer

import pytest
from src import metrics
from src.main import MetricsHandler, get_env_var


@pytest.fixture(name="base_url")
def fixture_base_url():
    """Serve the handler on a free loopback port."""
    server = HTTPServer(("127.0.0.1", 0), MetricsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_endpoints(base_url, monkeypatch):
    """/metrics serves the gauges, /health answers, anything else is a 404."""
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    metrics.last_scrape_success.set(1)
    with urllib.request.urlopen(f"{base_url}/metrics") as response:
        assert b"acinfinity_last_scrape_success 1.0" in response.read()
    with urllib.request.urlopen(f"{base_url}/health") as response:
        assert response.read() == b"OK"
    with pytest.raises(urllib.error.HTTPError) as error:
        with urllib.request.urlopen(f"{base_url}/nope"):
            pass
    assert error.value.code == 404


def test_a_missing_required_variable_stops_the_exporter(monkeypatch):
    """Empty counts as missing."""
    monkeypatch.setenv("ACINFINITY_EMAIL", "")
    with pytest.raises(SystemExit) as error:
        get_env_var("ACINFINITY_EMAIL", required=True)
    assert error.value.code == 1


def test_a_default_is_used_for_an_unset_variable(monkeypatch):
    """Optional variables fall back."""
    monkeypatch.delenv("METRICS_PORT", raising=False)
    assert get_env_var("METRICS_PORT", "8000") == "8000"


@pytest.mark.parametrize(
    "stub",
    [
        "HTTPServer.service_actions = stop",
        "ACInfinityClient.authenticate = stop",
    ],
    ids=["while-serving", "while-logging-in"],
)
def test_sigterm_stops_the_exporter(stub):
    """The exporter must exit on SIGTERM instead of waiting to be killed.

    It runs in a child process because the failure is a deadlock. The signal is
    sent from inside the call it should interrupt.
    """
    script = f"""
import os, signal
from http.server import HTTPServer
from src import main
from src.client import ACInfinityClient

ACInfinityClient.authenticate = lambda self: True
ACInfinityClient.get_devices = lambda self: []
stop = lambda self: os.kill(os.getpid(), signal.SIGTERM)
{stub}
main.main()
"""
    env = {
        **os.environ,
        "ACINFINITY_EMAIL": "me@example.com",
        "ACINFINITY_PASSWORD": "x",
        "METRICS_PORT": "0",
        "LOG_LEVEL": "INFO",
    }
    result = subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        timeout=60,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "Exporter stopped" in result.stderr
