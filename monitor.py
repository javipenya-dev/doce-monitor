#!/usr/bin/env python3
"""Doce Escalones monitor - periodic health checks with Telegram alerts.

Executed by systemd timer (see doce-monitor.timer) approximately every minute.
Reads config.json (token + chat_id), writes state.json (last known state).
"""

import json
import os
import shutil
import ssl
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
STATE_FILE = os.path.join(BASE_DIR, "state.json")

HEALTH_URL = "http://127.0.0.1:8001/health"
HTTPS_URL = "https://127.0.0.1/"
DISKS = {
    "disco_principal": "/",
    "disco_usb": "/mnt/backup-usb",
}

DISK_WARNING = 80
DISK_CRITICAL = 90
MEMORY_WARNING = 15
MEMORY_CRITICAL = 10


# ============================================================
# Configuración y estado
# ============================================================

def load_config():
    """Load telegram token and chat_id. Fails loudly if missing."""
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def load_state():
    """Load last known state. Returns None if file missing or corrupt."""
    if not os.path.exists(STATE_FILE):
        return None
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(f"WARN: could not read {STATE_FILE}: {e}", flush=True)
        return None


def save_state(state):
    """Atomic write: write to .tmp, then os.replace."""
    temporary_file = STATE_FILE + ".tmp"
    with open(temporary_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(temporary_file, STATE_FILE)


# ============================================================
# Comprobaciones
# ============================================================

def check_api():
    """Check the application health endpoint and database connectivity."""
    try:
        req = urllib.request.Request(
            HEALTH_URL,
            headers={"User-Agent": "DoceEscalones-Monitor/1.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))

        healthy = data.get("status") == "ok" and data.get("db") == "ok"
        if healthy:
            return True, "API y PostgreSQL funcionan correctamente"
        return False, f"Estado degradado: {data}"
    except (
        urllib.error.URLError,
        TimeoutError,
        json.JSONDecodeError,
        UnicodeDecodeError,
    ) as e:
        return False, f"{type(e).__name__}: {e}"

def check_nginx():
    """Check local HTTPS availability through Nginx."""
    try:
        req = urllib.request.Request(
            HTTPS_URL,
            headers={"User-Agent": "DoceEscalones-Monitor/1.0"},
        )
        # Local check: no hostname match, no cert validation.
        # This confirms the endpoint responds, NOT that the cert is trusted.
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

        with urllib.request.urlopen(req, timeout=10, context=context) as response:
            status_code = response.status

        if status_code == 200:
            return True, "Nginx y HTTPS funcionan correctamente"
        return False, f"HTTPS devuelve HTTP {status_code}"
    except (
        urllib.error.URLError,
        TimeoutError,
        ssl.SSLError,
        UnicodeDecodeError,
    ) as e:
        return False, f"{type(e).__name__}: {e}"

def check_postgresql():
    """Check PostgreSQL service status and connection readiness."""
    try:
        service = subprocess.run(
            ["systemctl", "is-active", "postgresql@17-main.service"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if service.returncode != 0:
            return False, "Servicio PostgreSQL inactivo"

        readiness = subprocess.run(
            ["pg_isready"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if readiness.returncode != 0:
            return False, (
                "PostgreSQL no acepta conexiones: "
                f"{readiness.stdout.strip()}"
            )
        return True, "PostgreSQL activo y aceptando conexiones"
    except (subprocess.TimeoutExpired, OSError) as e:
        return False, f"{type(e).__name__}: {e}"

def check_disks():
    """Check disk usage and mount availability for configured disks."""
    results = {}
    for name, path in DISKS.items():
        try:
            if not os.path.ismount(path):
                results[name] = (
                    False,
                    "DISCONNECTED",
                    f"El punto de montaje {path} no está montado",
                )
                continue

            usage = shutil.disk_usage(path)
            if usage.total <= 0:
                raise ValueError("Capacidad total del disco no válida")
            percent = round(usage.used / usage.total * 100, 1)
            detail = (
                f"{percent}% ocupado "
                f"({usage.free / (1024 ** 3):.1f} GB libres)"
            )

            if percent >= DISK_CRITICAL:
                status = "CRITICAL"
            elif percent >= DISK_WARNING:
                status = "WARNING"
            else:
                status = "OK"

            results[name] = (True, status, detail)
        except Exception as e:
            results[name] = (False, "ERROR", f"{type(e).__name__}: {e}")
    return results


def check_boot_time():
    """Retrieve the system boot time using uptime."""
    try:
        result = subprocess.run(
            ["uptime", "-s"],
            capture_output=True, text=True, timeout=10, check=True,
        )
        boot_time = result.stdout.strip()
        if not boot_time:
            return False, None, "No se pudo obtener la fecha de arranque"
        return True, boot_time, "Fecha de arranque obtenida correctamente"
    except Exception as e:
        return False, None, f"{type(e).__name__}: {e}"


def check_memory():
    """Check available RAM and swap usage."""
    try:
        values = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                key, value = line.split(":", 1)
                values[key] = int(value.strip().split()[0])

        total = values["MemTotal"]
        available = values["MemAvailable"]
        swap_total = values["SwapTotal"]
        swap_free = values["SwapFree"]

        available_percent = available / total * 100
        available_mb = available / 1024
        swap_used = swap_total - swap_free
        swap_percent = (swap_used / swap_total * 100) if swap_total > 0 else 0

        if available_percent <= MEMORY_CRITICAL:
            status = "CRITICAL"
        elif available_percent <= MEMORY_WARNING:
            status = "WARNING"
        else:
            status = "OK"

        detail = (
            f"{available_percent:.1f}% RAM disponible "
            f"({available_mb:.0f} MiB disponibles). "
            f"Swap utilizada: {swap_percent:.1f}%"
        )
        return True, status, detail
    except Exception as e:
        return False, "ERROR", f"{type(e).__name__}: {e}"


# ============================================================
# Telegram
# ============================================================

def send_telegram(config, message):
    """Send a message via Telegram Bot API. Raises on failure.

    NOTE: Telegram caps messages at 4096 chars. Monitoring alerts are
    short by design; if that changes, split before calling this.
    """
    url = f"https://api.telegram.org/bot{config['bot_token']}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": config["chat_id"],
        "text": message,
    }).encode()
    req = urllib.request.Request(url, data=payload)
    with urllib.request.urlopen(req, timeout=15) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError("Telegram no confirmó el envío")


# ============================================================
# Ciclo principal
# ============================================================

def main():
    """Run all health checks, detect state changes and send alerts."""
    config = load_config()
    previous_state = load_state()

    # --- 1. Ejecutar comprobaciones ---
    checks = {
        "api": check_api(),
        "nginx": check_nginx(),
        "postgresql": check_postgresql(),
    }
    disk_results = check_disks()
    memory_result = check_memory()
    boot_healthy, current_boot_time, boot_detail = check_boot_time()

    current_checks = {}
    current_disks = {}
    current_memory = {}
    messages = []

    now = datetime.now().astimezone().isoformat()

    # --- 2. Detección de reinicios ---
    previous_boot_time = (
        previous_state.get("boot_time") if previous_state else None
    )
    if boot_healthy and previous_boot_time is not None:
        if previous_boot_time != current_boot_time:
            messages.append(
                "🔄 REINICIO DETECTADO: la Raspberry ha arrancado de nuevo.\n"
                f"Arranque anterior: {previous_boot_time}\n"
                f"Arranque actual: {current_boot_time}"
            )

    # --- 3. Registrar API / Nginx / PostgreSQL ---
    for name, (healthy, detail) in checks.items():
        current_checks[name] = {"healthy": healthy, "detail": detail}
        print(
            now, "|", name.upper(), "|",
            "OK" if healthy else "CAÍDO", "|", detail,
            flush=True,
        )

    # --- 4. Registrar discos ---
    for name, (healthy, status, detail) in disk_results.items():
        current_disks[name] = {
            "healthy": healthy,
            "status": status,
            "detail": detail,
        }
        print(now, "|", name.upper(), "|", status, "|", detail, flush=True)

    # --- 5. Registrar memoria ---
    memory_healthy, memory_status, memory_detail = memory_result
    current_memory = {
        "healthy": memory_healthy,
        "status": memory_status,
        "detail": memory_detail,
    }
    print(now, "|", "MEMORIA RAM", "|", memory_status, "|", memory_detail,
          flush=True)

    # --- 6. Registrar boot time (visible en journal) ---
    print(now, "|", "BOOT_TIME", "|",
          "OK" if boot_healthy else "ERROR", "|", boot_detail,
          flush=True)

    # --- 7. Transiciones de servicios ---
    if previous_state is None or "checks" not in previous_state:
        messages.append("ℹ️ Monitor ampliado iniciado.")
        for name, (healthy, detail) in checks.items():
            if not healthy:
                messages.append(
                    f"🚨 ALERTA: {name.upper()} no funciona.\n{detail}"
                )
    else:
        previous_checks = previous_state.get("checks", {})
        for name, (healthy, detail) in checks.items():
            old = previous_checks.get(name)
            if old is None:
                if not healthy:
                    messages.append(
                        f"🚨 ALERTA INICIAL: {name.upper()} no funciona.\n"
                        f"{detail}"
                    )
            elif old.get("healthy") != healthy:
                if healthy:
                    messages.append(
                        f"✅ RECUPERACIÓN: {name.upper()} vuelve a funcionar.\n"
                        f"{detail}"
                    )
                else:
                    messages.append(
                        f"🚨 ALERTA: {name.upper()} ha dejado de funcionar.\n"
                        f"{detail}"
                    )

    # --- 8. Transiciones de discos ---
    previous_disks = (
        previous_state.get("disks", {}) if previous_state else {}
    )
    for name, (healthy, status, detail) in disk_results.items():
        old = previous_disks.get(name)
        label = name.replace("_", " ").upper()

        if old is None:
            if status != "OK":
                messages.append(
                    f"🚨 ALERTA INICIAL: {label}: {status}\n{detail}"
                )
            continue

        old_status = old.get("status", "OK")
        if old_status == status:
            continue

        if status == "WARNING":
            if old_status == "CRITICAL":
                messages.append(
                    f"⚠️ NIVEL CRÍTICO SUPERADO: {label} "
                    f"ha bajado del 90 %, pero sigue por encima del 80 %.\n"
                    f"{detail}"
                )
            elif old_status in ("OK", "DISCONNECTED", "ERROR"):
                messages.append(
                    f"⚠️ AVISO PREVENTIVO: {label} "
                    f"ha alcanzado el {DISK_WARNING} %.\n{detail}"
                )
        elif status == "CRITICAL":
            messages.append(
                f"🚨 ALERTA CRÍTICA: {label} "
                f"ha alcanzado el {DISK_CRITICAL} %.\n{detail}"
            )
        elif status == "DISCONNECTED":
            messages.append(
                f"🚨 ALERTA: {label} está desconectado.\n{detail}"
            )
        elif status == "ERROR":
            messages.append(f"🚨 ERROR al comprobar {label}.\n{detail}")
        elif status == "OK":
            messages.append(
                f"✅ RECUPERACIÓN: {label} vuelve a estado normal.\n{detail}"
            )

    # --- 9. Transiciones de memoria ---
    old_memory = previous_state.get("memory") if previous_state else None
    if old_memory is None:
        if memory_status != "OK":
            messages.append(
                f"🚨 ALERTA INICIAL: MEMORIA RAM: {memory_status}\n"
                f"{memory_detail}"
            )
    else:
        old_memory_status = old_memory.get("status", "OK")
        if old_memory_status != memory_status:
            if memory_status == "WARNING":
                if old_memory_status == "CRITICAL":
                    messages.append(
                        "⚠️ PRESIÓN DE MEMORIA REDUCIDA: "
                        "la RAM ha salido del nivel crítico, "
                        "pero sigue en nivel preventivo.\n"
                        f"{memory_detail}"
                    )
                elif old_memory_status in ("OK", "ERROR"):
                    messages.append(
                        f"⚠️ AVISO PREVENTIVO: la RAM disponible "
                        f"ha bajado al {MEMORY_WARNING}% o menos.\n"
                        f"{memory_detail}"
                    )
            elif memory_status == "CRITICAL":
                messages.append(
                    f"🚨 ALERTA CRÍTICA: la RAM disponible "
                    f"ha bajado al {MEMORY_CRITICAL}% o menos.\n"
                    f"{memory_detail}"
                )
            elif memory_status == "ERROR":
                messages.append(
                    "🚨 ERROR al comprobar la memoria RAM.\n"
                    f"{memory_detail}"
                )
            elif memory_status == "OK":
                messages.append(
                    "✅ RECUPERACIÓN: la memoria RAM vuelve "
                    "a niveles normales.\n"
                    f"{memory_detail}"
                )

    # --- 10. Enviar alertas (con cola de pendientes si Telegram falla) ---
    # IMPORTANTE: la persistencia del estado NUNCA debe depender del éxito
    # de Telegram. Si falla, guardamos los mensajes en state.json y
    # reintentamos en el siguiente ciclo.
    previous_pending = (
        previous_state.get("pending_alerts", []) if previous_state else []
    )
    all_to_send = previous_pending + messages
    pending_out = []

    if all_to_send:
        combined = "\n\n".join(all_to_send)
        try:
            send_telegram(config, combined)
        except Exception as e:
            print(
                f"WARN: Telegram send failed, "
                f"{len(all_to_send)} alert(s) queued: {e}",
                flush=True,
            )
            pending_out = all_to_send

    # --- 11. Guardar estado (SIEMPRE) ---
    # Preservar boot_time anterior si el check falló
    if boot_healthy and current_boot_time:
        boot_time_to_save = current_boot_time
    elif previous_state and previous_state.get("boot_time"):
        boot_time_to_save = previous_state["boot_time"]
    else:
        boot_time_to_save = None

    state = {
        "checks": current_checks,
        "disks": current_disks,
        "memory": current_memory,
        "boot_time": boot_time_to_save,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "pending_alerts": pending_out,
    }
    save_state(state)

    print(
        f"CYCLE COMPLETE | {len(all_to_send)} alert(s) processed, "
        f"{len(pending_out)} pending",
        flush=True,
    )


if __name__ == "__main__":
    main()
