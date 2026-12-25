"""Tests for the HTTP endpoints and the environment handling."""

import http.client
import os
import socket
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest
from src import metrics
from src.main import MetricsHandler, create_server, get_env_var


@pytest.fixture(name="port")
def fixture_port():
    """Run the exporter's server on a free loopback port."""
    server = create_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_port
    server.shutdown()
    server.server_close()


@pytest.fixture(name="base_url")
def fixture_base_url(port):
    """Return the address of the running server."""
    return f"http://127.0.0.1:{port}"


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


def test_health_answers_while_another_connection_is_idle(port):
    """Each connection has its own thread."""
    with socket.create_connection(("127.0.0.1", port), timeout=5):
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            client.request("GET", "/health")
            response = client.getresponse()
            assert response.status == 200
            assert response.read() == b"OK"
        finally:
            client.close()


def test_an_idle_connection_is_closed(port, monkeypatch):
    """The server ends a connection that sends nothing within the timeout."""
    assert MetricsHandler.timeout == 10
    monkeypatch.setattr(MetricsHandler, "timeout", 0.2)
    with socket.create_connection(("127.0.0.1", port), timeout=5) as idle:
        assert idle.recv(1) == b""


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
