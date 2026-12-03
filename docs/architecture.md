# Architecture and Technical Decisions

## 1. Purpose

Doce Monitor is a lightweight monitoring script for a self-hosted application running on a Linux system. It is designed to execute periodically, inspect application and host health, detect relevant state changes, and deliver notifications through Telegram.

The monitor is intentionally implemented as a short-lived process rather than a continuously running daemon.

## 2. Execution model: systemd timer and oneshot service

A systemd timer starts `doce-monitor.service` periodically. The service uses `Type=oneshot`, runs `monitor.py`, and exits after completing one monitoring cycle.

This design was chosen because:

- The checks are periodic and do not require a permanently running Python process.
- systemd provides scheduling, service execution and journal-based logging.
- The timer can start a new monitoring cycle after the previous one has completed.

A oneshot service normally appears as `inactive (dead)` after a successful run. The timer is responsible for starting it again.

The unit files in `systemd/` are deployment templates. Their example account and installation paths must be adapted before use.

## 3. Monitoring boundaries

The current implementation checks the following local resources and services:

- **Application API:** requests `http://127.0.0.1:8001/health` and evaluates the API and database status reported by the endpoint.
- **Nginx:** requests `https://127.0.0.1/` to check local HTTPS availability. Certificate verification is disabled in this check, so it does not validate certificate trust or hostname.
- **PostgreSQL:** checks the `postgresql@17-main.service` systemd unit and runs `pg_isready`.
- **Filesystems:** checks the `/` and `/mnt/backup-usb` mount points and their usage. Warning and critical thresholds are 80% and 90%.
- **Memory:** reads `/proc/meminfo` and calculates available memory. Warning is triggered at 15% available and critical at 10%. Swap usage is also reported.
- **Boot time:** obtains the system boot time using `uptime -s` and compares it with the previously stored value to detect a reboot.

These endpoints, service names, mount points and thresholds are currently configured in the Python source. They are environment-specific and may need adaptation on another host.

## 4. State persistence and alert transitions

The monitor stores its previous execution state in `state.json`. This allows separate oneshot executions to compare current results with earlier results.

The state is used to support:

- Notifications when a monitored condition changes.
- Recovery notifications when a failing check returns to normal.
- Suppression of repeated notifications for an unchanged condition.
- Detection of a system reboot by comparing boot-time values.
- Retention of pending notifications when Telegram delivery fails.

State updates are written to a temporary file and then committed using `os.replace`. This atomic replacement reduces the risk of leaving a partially written state file if the process is interrupted during an update.

The runtime state file is local operational data and is excluded from version control.

## 5. Notification delivery

Telegram is used as the notification channel. The bot token and destination chat ID are read from the local `config.json` file.

If sending a notification fails, the monitor retains the pending alert information in its state so that a later execution can retry delivery. This avoids silently discarding an alert solely because Telegram was temporarily unavailable.

Credentials are not part of the repository. `config.example.json` contains placeholder values only, while `config.json` is excluded by `.gitignore` and should have restrictive file permissions.

## 6. Configuration and portability

The paths to `config.json` and `state.json` are derived from the directory containing `monitor.py`, rather than being tied to one user's home directory.

This makes the project easier to move between installation directories. The service account must still have permission to read the configuration file and create or update the state file.

Other environment-specific values, including service names, endpoints and mount points, remain configured in the source code.

## 7. Testing strategy

The test suite uses `pytest`, temporary directories and mocked dependencies to exercise monitor behaviour without relying on live production services.

The tests cover resource checks, state loading, monitoring cycles, alert transitions, reboot detection and notification failure/retry behaviour.

Tests are designed not to read the production `config.json`, modify the real `state.json`, or send Telegram messages.

## 8. Operational logging

When run by systemd, the monitor's standard output and error streams are available through the system journal. For example:

```
journalctl -u doce-monitor.service -n 50 --no-pager
```

The timer and service can be inspected independently:

```
systemctl status doce-monitor.timer --no-pager
systemctl status doce-monitor.service --no-pager
```

## 9. Current limitations

- The monitor targets a single Linux host and its local services.
- The Nginx check verifies endpoint availability, not TLS certificate validity.
- The PostgreSQL systemd unit is specific to the current PostgreSQL 17 cluster naming.
- Endpoints, mount points and thresholds are configured in the source rather than an external settings file.
- The health endpoint and the explicit PostgreSQL check overlap: the former evaluates the application's reported API/database health, while the latter independently checks the local PostgreSQL service and readiness command.
