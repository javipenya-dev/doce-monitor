"""Tests for the Raspberry Pi monitoring functions."""

import subprocess
import json
import monitor


def test_check_boot_time_success(monkeypatch):
    """A successful uptime command returns the boot timestamp."""

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout="2026-12-02 08:30:00\n",
            stderr=""
        )

    monkeypatch.setattr(monitor.subprocess, "run", fake_run)

    healthy, boot_time, detail = monitor.check_boot_time()

    assert healthy is True
    assert boot_time == "2026-12-02 08:30:00"
    assert detail == "Fecha de arranque obtenida correctamente"


def test_check_boot_time_command_error(monkeypatch):
    """A failed uptime command is handled without raising an exception."""

    def fake_run(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0])

    monkeypatch.setattr(monitor.subprocess, "run", fake_run)

    healthy, boot_time, detail = monitor.check_boot_time()

    assert healthy is False
    assert boot_time is None
    assert detail.startswith("CalledProcessError:")

def test_check_memory_ok(monkeypatch):
    """Sufficient available RAM returns OK."""

    meminfo = (
        "MemTotal:       1000000 kB\n"
        "MemAvailable:    500000 kB\n"
        "SwapTotal:       100000 kB\n"
        "SwapFree:        100000 kB\n"
    )

    monkeypatch.setattr(
        "builtins.open",
        lambda *args, **kwargs: __import__("io").StringIO(meminfo)
    )

    healthy, status, detail = monitor.check_memory()

    assert healthy is True
    assert status == "OK"
    assert "50.0% RAM disponible" in detail


def test_check_memory_warning(monkeypatch):
    """Low available RAM returns WARNING."""

    meminfo = (
        "MemTotal:       1000000 kB\n"
        "MemAvailable:    150000 kB\n"
        "SwapTotal:       100000 kB\n"
        "SwapFree:        100000 kB\n"
    )

    monkeypatch.setattr(
        "builtins.open",
        lambda *args, **kwargs: __import__("io").StringIO(meminfo)
    )

    healthy, status, detail = monitor.check_memory()

    assert healthy is True
    assert status == "WARNING"
    assert "15.0% RAM disponible" in detail


def test_check_memory_critical(monkeypatch):
    """Critically low available RAM returns CRITICAL."""

    meminfo = (
        "MemTotal:       1000000 kB\n"
        "MemAvailable:    100000 kB\n"
        "SwapTotal:       100000 kB\n"
        "SwapFree:        50000 kB\n"
    )

    monkeypatch.setattr(
        "builtins.open",
        lambda *args, **kwargs: __import__("io").StringIO(meminfo)
    )

    healthy, status, detail = monitor.check_memory()

    assert healthy is True
    assert status == "CRITICAL"
    assert "10.0% RAM disponible" in detail
    assert "50.0%" in detail

def test_check_memory_read_error(monkeypatch):
    """A failure reading meminfo returns an error status."""

    def fake_open(*args, **kwargs):
        raise PermissionError("Acceso denegado")

    monkeypatch.setattr("builtins.open", fake_open)

    healthy, status, detail = monitor.check_memory()

    assert healthy is False
    assert status == "ERROR"
    assert detail.startswith("PermissionError:")

def test_check_disks_ok(monkeypatch):
    """A disk with 50% usage returns OK."""

    monkeypatch.setattr(
        monitor,
        "DISKS",
        {"disco_principal": "/"}
    )
    monkeypatch.setattr(monitor.os.path, "ismount", lambda path: True)
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda path: monitor.shutil._ntuple_diskusage(
            1000, 500, 500
        )
    )

    results = monitor.check_disks()

    assert results["disco_principal"][0] is True
    assert results["disco_principal"][1] == "OK"
    assert "50.0% ocupado" in results["disco_principal"][2]


def test_check_disks_warning(monkeypatch):
    """A disk with 85% usage returns WARNING."""

    monkeypatch.setattr(
        monitor,
        "DISKS",
        {"disco_principal": "/"}
    )
    monkeypatch.setattr(monitor.os.path, "ismount", lambda path: True)
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda path: monitor.shutil._ntuple_diskusage(
            1000, 850, 150
        )
    )

    results = monitor.check_disks()

    assert results["disco_principal"][0] is True
    assert results["disco_principal"][1] == "WARNING"


def test_check_disks_critical(monkeypatch):
    """A disk with 95% usage returns CRITICAL."""

    monkeypatch.setattr(
        monitor,
        "DISKS",
        {"disco_principal": "/"}
    )
    monkeypatch.setattr(monitor.os.path, "ismount", lambda path: True)
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda path: monitor.shutil._ntuple_diskusage(
            1000, 950, 50
        )
    )

    results = monitor.check_disks()

    assert results["disco_principal"][0] is True
    assert results["disco_principal"][1] == "CRITICAL"


def test_check_disks_disconnected(monkeypatch):
    """An unmounted disk returns DISCONNECTED."""

    monkeypatch.setattr(
        monitor,
        "DISKS",
        {"disco_usb": "/mnt/backup-usb"}
    )
    monkeypatch.setattr(monitor.os.path, "ismount", lambda path: False)

    results = monitor.check_disks()

    assert results["disco_usb"][0] is False
    assert results["disco_usb"][1] == "DISCONNECTED"
    assert "no está montado" in results["disco_usb"][2]

def test_check_disks_error(monkeypatch):
    """A disk usage error returns ERROR."""

    monkeypatch.setattr(
        monitor,
        "DISKS",
        {"disco_principal": "/"}
    )
    monkeypatch.setattr(monitor.os.path, "ismount", lambda path: True)

    def fake_disk_usage(path):
        raise OSError("Error de lectura")

    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        fake_disk_usage
    )

    results = monitor.check_disks()

    assert results["disco_principal"][0] is False
    assert results["disco_principal"][1] == "ERROR"
    assert results["disco_principal"][2].startswith("OSError:")

def test_main_initial_healthy_run(
    monkeypatch, temp_state, captured_alerts
):
    """A healthy initial run saves state and sends only startup info."""

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (True, "API funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (True, "2026-12-02 08:30:00", "Arranque correcto")
    )

    monitor.main()

    assert len(captured_alerts) == 1
    assert "Monitor ampliado iniciado" in captured_alerts[0]
    assert "🚨" not in captured_alerts[0]

    state = json.loads(temp_state.read_text())

    assert state["checks"]["api"]["healthy"] is True
    assert state["checks"]["nginx"]["healthy"] is True
    assert state["checks"]["postgresql"]["healthy"] is True
    assert state["disks"]["disco_principal"]["status"] == "OK"
    assert state["memory"]["status"] == "OK"
    assert state["boot_time"] == "2026-12-02 08:30:00"
    assert state["pending_alerts"] == []

def test_main_detects_api_failure(
    monkeypatch, temp_state, captured_alerts
):
    """A service failure generates an alert only on state transition."""

    previous_state = {
        "checks": {
            "api": {"healthy": True, "detail": "API funcionando"},
            "nginx": {"healthy": True, "detail": "Nginx funcionando"},
            "postgresql": {
                "healthy": True,
                "detail": "PostgreSQL funcionando"
            },
        },
        "disks": {
            "disco_principal": {"status": "OK"},
            "disco_usb": {"status": "OK"},
        },
        "memory": {"status": "OK"},
        "boot_time": "2026-12-02 08:30:00",
        "pending_alerts": [],
    }

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )
    monkeypatch.setattr(
        monitor, "load_state",
        lambda: previous_state
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (False, "Connection refused")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (True, "2026-12-02 08:30:00", "Arranque correcto")
    )

    monitor.main()

    assert len(captured_alerts) == 1
    assert "ALERTA: API ha dejado de funcionar" in captured_alerts[0]
    assert "Connection refused" in captured_alerts[0]
    assert "RECUPERACIÓN" not in captured_alerts[0]

    state = json.loads(temp_state.read_text())
    assert state["checks"]["api"]["healthy"] is False

def test_main_does_not_repeat_api_failure(
    monkeypatch, temp_state, captured_alerts
):
    """A persistent service failure does not generate repeated alerts."""

    previous_state = {
        "checks": {
            "api": {"healthy": False, "detail": "Connection refused"},
            "nginx": {"healthy": True, "detail": "Nginx funcionando"},
            "postgresql": {
                "healthy": True,
                "detail": "PostgreSQL funcionando"
            },
        },
        "disks": {
            "disco_principal": {"status": "OK"},
            "disco_usb": {"status": "OK"},
        },
        "memory": {"status": "OK"},
        "boot_time": "2026-12-02 08:30:00",
        "pending_alerts": [],
    }

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )
    monkeypatch.setattr(
        monitor, "load_state",
        lambda: previous_state
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (False, "Connection refused")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (True, "2026-12-02 08:30:00", "Arranque correcto")
    )

    monitor.main()

    assert captured_alerts == []

    state = json.loads(temp_state.read_text())
    assert state["checks"]["api"]["healthy"] is False
    assert state["pending_alerts"] == []

def test_main_detects_api_recovery(
    monkeypatch, temp_state, captured_alerts
):
    """A recovered service generates a recovery notification."""

    previous_state = {
        "checks": {
            "api": {"healthy": False, "detail": "Connection refused"},
            "nginx": {"healthy": True, "detail": "Nginx funcionando"},
            "postgresql": {
                "healthy": True,
                "detail": "PostgreSQL funcionando"
            },
        },
        "disks": {
            "disco_principal": {"status": "OK"},
            "disco_usb": {"status": "OK"},
        },
        "memory": {"status": "OK"},
        "boot_time": "2026-12-02 08:30:00",
        "pending_alerts": [],
    }

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )
    monkeypatch.setattr(
        monitor, "load_state",
        lambda: previous_state
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (True, "API funcionando correctamente")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (True, "2026-12-02 08:30:00", "Arranque correcto")
    )

    monitor.main()

    assert len(captured_alerts) == 1
    assert "RECUPERACIÓN: API vuelve a funcionar" in captured_alerts[0]
    assert "API funcionando correctamente" in captured_alerts[0]

    state = json.loads(temp_state.read_text())
    assert state["checks"]["api"]["healthy"] is True

def test_main_detects_reboot(
    monkeypatch, temp_state, captured_alerts
):
    """A changed boot time generates a reboot notification."""

    previous_state = {
        "checks": {
            "api": {"healthy": True, "detail": "API funcionando"},
            "nginx": {"healthy": True, "detail": "Nginx funcionando"},
            "postgresql": {
                "healthy": True,
                "detail": "PostgreSQL funcionando"
            },
        },
        "disks": {
            "disco_principal": {"status": "OK"},
            "disco_usb": {"status": "OK"},
        },
        "memory": {"status": "OK"},
        "boot_time": "2026-12-01 08:30:00",
        "pending_alerts": [],
    }

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )
    monkeypatch.setattr(
        monitor, "load_state",
        lambda: previous_state
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (True, "API funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (
            True,
            "2026-12-02 08:30:00",
            "Arranque correcto"
        )
    )

    monitor.main()

    assert len(captured_alerts) == 1
    assert "REINICIO DETECTADO" in captured_alerts[0]
    assert "2026-12-01 08:30:00" in captured_alerts[0]
    assert "2026-12-02 08:30:00" in captured_alerts[0]

    state = json.loads(temp_state.read_text())
    assert state["boot_time"] == "2026-12-02 08:30:00"

def test_main_preserves_alerts_when_telegram_fails(
    monkeypatch, temp_state
):
    """Failed Telegram delivery keeps alerts pending for retry."""

    previous_state = {
        "checks": {
            "api": {"healthy": True, "detail": "API funcionando"},
            "nginx": {"healthy": True, "detail": "Nginx funcionando"},
            "postgresql": {
                "healthy": True,
                "detail": "PostgreSQL funcionando"
            },
        },
        "disks": {
            "disco_principal": {"status": "OK"},
            "disco_usb": {"status": "OK"},
        },
        "memory": {"status": "OK"},
        "boot_time": "2026-12-02 08:30:00",
        "pending_alerts": [],
    }

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )
    monkeypatch.setattr(
        monitor, "load_state",
        lambda: previous_state
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (False, "Connection refused")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (True, "2026-12-02 08:30:00", "Arranque correcto")
    )

    def fail_telegram(config, message):
        raise ConnectionError("Telegram no disponible")

    monkeypatch.setattr(
        monitor, "send_telegram", fail_telegram
    )

    monitor.main()

    state = json.loads(temp_state.read_text())

    assert state["checks"]["api"]["healthy"] is False
    assert len(state["pending_alerts"]) == 1
    assert "API ha dejado de funcionar" in state["pending_alerts"][0]
    assert "Connection refused" in state["pending_alerts"][0]

def test_main_retries_pending_alerts(
    monkeypatch, temp_state, captured_alerts
):
    """Pending alerts are sent again when Telegram recovers."""

    pending_message = (
        "🚨 ALERTA: API ha dejado de funcionar.\n"
        "Connection refused"
    )

    previous_state = {
        "checks": {
            "api": {"healthy": False, "detail": "Connection refused"},
            "nginx": {"healthy": True, "detail": "Nginx funcionando"},
            "postgresql": {
                "healthy": True,
                "detail": "PostgreSQL funcionando"
            },
        },
        "disks": {
            "disco_principal": {"status": "OK"},
            "disco_usb": {"status": "OK"},
        },
        "memory": {"status": "OK"},
        "boot_time": "2026-12-02 08:30:00",
        "pending_alerts": [pending_message],
    }

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )
    monkeypatch.setattr(
        monitor, "load_state",
        lambda: previous_state
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (True, "API funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (True, "2026-12-02 08:30:00", "Arranque correcto")
    )

    monitor.main()

    assert len(captured_alerts) == 1
    assert pending_message in captured_alerts[0]

    state = json.loads(temp_state.read_text())
    assert state["pending_alerts"] == []
    assert state["checks"]["api"]["healthy"] is True

def test_main_preserves_previous_boot_time_on_error(
    monkeypatch, temp_state, captured_alerts
):
    """A failed boot-time check preserves the previous boot time."""

    previous_boot_time = "2026-12-01 08:30:00"

    previous_state = {
        "checks": {
            "api": {"healthy": True, "detail": "API funcionando"},
            "nginx": {"healthy": True, "detail": "Nginx funcionando"},
            "postgresql": {
                "healthy": True,
                "detail": "PostgreSQL funcionando"
            },
        },
        "disks": {
            "disco_principal": {"status": "OK"},
            "disco_usb": {"status": "OK"},
        },
        "memory": {"status": "OK"},
        "boot_time": previous_boot_time,
        "pending_alerts": [],
    }

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )
    monkeypatch.setattr(
        monitor, "load_state",
        lambda: previous_state
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (True, "API funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (False, None, "Timeout consultando uptime")
    )

    monitor.main()

    state = json.loads(temp_state.read_text())

    assert state["boot_time"] == previous_boot_time
    assert not captured_alerts

def test_main_does_not_report_reboot_without_change(
    monkeypatch, temp_state, captured_alerts
):
    """An unchanged boot time must not generate a reboot alert."""

    boot_time = "2026-12-02 08:30:00"

    previous_state = {
        "checks": {
            "api": {"healthy": True, "detail": "API funcionando"},
            "nginx": {"healthy": True, "detail": "Nginx funcionando"},
            "postgresql": {
                "healthy": True,
                "detail": "PostgreSQL funcionando"
            },
        },
        "disks": {
            "disco_principal": {"status": "OK"},
            "disco_usb": {"status": "OK"},
        },
        "memory": {"status": "OK"},
        "boot_time": boot_time,
        "pending_alerts": [],
    }

    monkeypatch.setattr(
        monitor, "load_config",
        lambda: {"token": "test", "chat_id": "test"}
    )
    monkeypatch.setattr(
        monitor, "load_state",
        lambda: previous_state
    )

    monkeypatch.setattr(
        monitor, "check_api",
        lambda: (True, "API funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_nginx",
        lambda: (True, "Nginx funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_postgresql",
        lambda: (True, "PostgreSQL funcionando")
    )
    monkeypatch.setattr(
        monitor, "check_disks",
        lambda: {
            "disco_principal": (True, "OK", "50% ocupado"),
            "disco_usb": (True, "OK", "40% ocupado"),
        }
    )
    monkeypatch.setattr(
        monitor, "check_memory",
        lambda: (True, "OK", "50% RAM disponible")
    )
    monkeypatch.setattr(
        monitor, "check_boot_time",
        lambda: (True, boot_time, "Arranque correcto")
    )

    monitor.main()

    assert captured_alerts == []

    state = json.loads(temp_state.read_text())
    assert state["boot_time"] == boot_time

def test_load_state_missing_file(temp_state):
    """A missing state file returns None."""

    assert monitor.load_state() is None

def test_load_state_corrupt_file(temp_state, capsys):
    """A corrupt state file returns None and prints a warning."""

    temp_state.write_text("{invalid json")

    result = monitor.load_state()

    captured = capsys.readouterr()

    assert result is None
    assert "WARN: could not read" in captured.out
