"""Shared fixtures for the monitor test suite.

All fixtures use pytest's monkeypatch and tmp_path to keep tests
isolated and reproducible. No test touches the real state.json,
config.json, or Telegram API.
"""

import sys
from pathlib import Path

import pytest

# Make monitor.py importable from tests/
sys.path.insert(0, str(Path(__file__).parent.parent))

import monitor  # noqa: E402


@pytest.fixture
def temp_state(tmp_path, monkeypatch):
    """Redirect STATE_FILE to a temporary file."""
    state_file = tmp_path / "state.json"
    monkeypatch.setattr(monitor, "STATE_FILE", str(state_file))
    return state_file


@pytest.fixture
def captured_alerts(monkeypatch):
    """Capture Telegram alerts without sending them."""
    alerts = []

    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda config, message: alerts.append(message)
    )

    return alerts
