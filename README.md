# Doce Monitor

[![CI](https://github.com/javipenya-dev/doce-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/javipenya-dev/doce-monitor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![systemd](https://img.shields.io/badge/systemd-oneshot-orange)

A lightweight Linux infrastructure monitoring tool built with Python, systemd and Telegram notifications.

Doce Monitor periodically checks the health of a self-hosted application and its underlying services. It detects service failures, resource issues and system reboots, and sends Telegram alerts when relevant state changes occur.

The project focuses on reliability, testability and operational awareness.

## Features

- Application health monitoring through an HTTP health endpoint.
- Local HTTPS availability checks for Nginx.
- PostgreSQL service and connection checks.
- Disk usage and mount availability monitoring.
- RAM and swap usage monitoring.
- System reboot detection.
- Telegram notifications for failures and recoveries.
- Alert deduplication to avoid repeated notifications.
- Persistent state between executions.
- Pending notification retry when Telegram delivery fails.
- Atomic state file updates.
- Automated tests using pytest.
- Periodic execution through systemd timers.

## Architecture

The monitor runs as a systemd oneshot service, triggered periodically by a systemd timer.

```text
              systemd timer
                    |
                    v
          systemd oneshot service
                    |
                    v
                monitor.py
                    |
          +---------+---------+
          |         |         |
          v         v         v
        FastAPI   Nginx   PostgreSQL
          |         |         |
          +---------+---------+
                    |
                    v
           System resource checks
           - Disk usage and mounts
           - RAM and swap
           - System boot time
                    |
                    v
              State management
                state.json
                    |
                    v
              Telegram Bot API
```

Each execution performs the configured checks, compares the results with the previously stored state and processes new alerts or recoveries.

## Monitored components

| Component       | Check                         | Behaviour                                      |
|-----------------|-------------------------------|------------------------------------------------|
| Application API | HTTP health endpoint          | Checks API and database health                 |
| Nginx           | Local HTTPS endpoint          | Checks HTTP availability                       |
| PostgreSQL      | systemd and `pg_isready`      | Checks service and connection readiness        |
| Main disk       | Filesystem usage              | Warning at 80%, critical at 90%                |
| USB backup disk | Mount and filesystem usage    | Detects disconnection and usage thresholds     |
| Memory          | `/proc/meminfo`               | Warning at 15% available, critical at 10%      |
| Swap            | `/proc/meminfo`               | Reports swap usage                             |
| System uptime   | `uptime -s`                   | Detects system reboots                         |

## Alert handling

The monitor stores the last known state in `state.json`.

- Alerts are generated when a monitored condition changes.
- Recovery notifications are sent when a previously failing check returns to normal.
- Unchanged conditions do not generate repeated notifications.
- If Telegram delivery fails, pending alerts are retained for a later execution.
- State updates use a temporary file followed by an atomic rename.

This allows the monitor to run independently on each timer execution without requiring a permanently running Python process.

## Requirements

- Linux system with systemd.
- Python 3.10 or newer.
- Access to the monitored application and its local services.
- Telegram bot and Telegram chat ID.
- `pg_isready` and the appropriate PostgreSQL systemd service.
- Permissions to read system resource information and execute the required system commands.

The current implementation uses these default local endpoints and service configuration:

- API health endpoint: `http://127.0.0.1:8001/health`
- Nginx HTTPS endpoint: `https://127.0.0.1/`
- PostgreSQL systemd unit: `postgresql@17-main.service`
- Disk mount points: `/` and `/mnt/backup-usb`

Adapt these values in `monitor.py` to match your environment.

## Configuration

Create your local configuration file from the example:

```bash
cp config.example.json config.json
chmod 600 config.json
```

Edit `config.json` with your own Telegram credentials:

```json
{
    "bot_token": "YOUR_TELEGRAM_BOT_TOKEN",
    "chat_id": "YOUR_TELEGRAM_CHAT_ID"
}
```

Never commit `config.json` or publish your bot token.

The example file contains placeholders only. The monitor also creates and maintains `state.json` at runtime.

## Running manually

Run the monitor with Python:

```bash
python3 monitor.py
```

The script writes execution information to standard output. When run by systemd, this output is available through the journal.
## Example output

A successful monitoring cycle produces output similar to the following (captured from the running system):

```text
API | OK | API y PostgreSQL funcionan correctamente
NGINX | OK | Nginx y HTTPS funcionan correctamente
POSTGRESQL | OK | PostgreSQL activo y aceptando conexiones
DISCO_PRINCIPAL | OK | 34.3% ocupado (17.1 GB libres)
DISCO_USB | OK | 0.0% ocupado (1953.1 GB libres)
MEMORIA RAM | OK | 68.4% RAM disponible (1262 MiB disponibles). Swap utilizada: 0.0%
BOOT_TIME | OK | Fecha de arranque obtenida correctamente
CYCLE COMPLETE | 0 alert(s) processed, 0 pending
```


## systemd deployment

Example service and timer unit files are provided in the `systemd/` directory.

Before installing them, review and adapt:

- `User` and `Group` to the dedicated account used to run the monitor.
- `WorkingDirectory` and `ExecStart` to the installation directory.
- File ownership and permissions so the service account can read `config.json` and write `state.json`.

The supplied templates use `/opt/doce-monitor` and a dedicated `monitor` account as examples.

After adapting and installing the unit files under `/etc/systemd/system/`:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now doce-monitor.timer
```

Check the timer:

```bash
systemctl list-timers --all | grep doce-monitor
```

Inspect service logs:

```bash
journalctl -u doce-monitor.service -n 50 --no-pager
```

The service is configured as a oneshot process. Therefore, seeing it as `inactive (dead)` after a successful execution is expected. The timer starts it again at the next scheduled interval.

## Development and testing

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install development dependencies:

```bash
pip install -r requirements-dev.txt
```

Run the test suite:

```bash
pytest -v
```

Run static analysis:

```bash
pylint monitor.py tests
```

Tests use isolated temporary files and mocked dependencies. They do not send Telegram messages or interact with the production services.

## Project structure

```text
doce-monitor/
├── .github/
│   └── workflows/
├── docs/
├── systemd/
│   ├── doce-monitor.service
│   └── doce-monitor.timer
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   └── test_monitor.py
├── .gitignore
├── LICENSE
├── config.example.json
├── monitor.py
├── README.md
└── requirements-dev.txt
```

## Current limitations

- The monitored endpoints and service names are configured in the Python source.
- The Nginx HTTPS check verifies endpoint availability but does not validate certificate trust or hostname.
- The PostgreSQL systemd unit is currently specific to PostgreSQL 17.
- Disk mount points and alert thresholds are currently configured in the source code.
- The monitor is designed for local Linux infrastructure rather than distributed monitoring.

## Security

- Telegram credentials are stored outside version control.
- Runtime state is excluded from the repository.
- The example configuration contains placeholders only.
- The systemd service should run with the minimum permissions required.
- Operational and security incidents are documented in [Incident Log](docs/incidents.md).

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.
