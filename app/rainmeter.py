"""
Rainmeter Desktop Widget Integration for Screen Time.
Provides clean, ASCII-safe metrics matching the illustro suite style.
"""

import os
import glob
from datetime import datetime, date
from app.database import get_day_metrics

# Map Russian process names to clean display names for Rainmeter
CLEAN_APP_NAMES = {
    "проводник": "Explorer",
    "диспетчер задач": "Task Manager",
    "командная строка": "CMD",
    "параметры windows": "Settings",
    "панель управления": "Control Panel",
    "калькулятор": "Calculator",
    "блокнот": "Notepad",
    "ножницы": "Snipping Tool",
    "яндекс браузер": "Yandex Browser",
    "яндекс музыка": "Yandex Music",
    "вконтакте": "VK",
    "whatsapp.root": "WhatsApp",
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "antigravity": "Antigravity",
    "режим ожидания": "Idle",
    "ожидание": "Idle",
    "неизвестно": "Unknown",
}

BLOCKED_FROM_TOP = {
    "lockapp.exe",
    "logonui.exe",
    "idle.exe",
    "screensaver.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
}


def sanitize_app_name(name: str) -> str:
    """Return a clean ASCII-safe name for the desktop widget."""
    if not name:
        return "-"
    
    clean = name.strip()
    lower = clean.lower()

    if lower in CLEAN_APP_NAMES:
        return CLEAN_APP_NAMES[lower]

    for k, v in CLEAN_APP_NAMES.items():
        if k in lower:
            return v

    # Remove non-ascii or replace problematic chars
    safe_chars = []
    for ch in clean:
        if ord(ch) < 128:
            safe_chars.append(ch)
        else:
            trans = {
                'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e',
                'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
                'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
                'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch',
                'ы': 'y', 'э': 'e', 'ю': 'yu', 'я': 'ya',
                'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Е': 'E', 'Ё': 'E',
                'Ж': 'Zh', 'З': 'Z', 'И': 'I', 'Й': 'Y', 'К': 'K', 'Л': 'L', 'М': 'M',
                'Н': 'N', 'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T', 'У': 'U',
                'Ф': 'F', 'Х': 'H', 'Ц': 'Ts', 'Ч': 'Ch', 'Ш': 'Sh', 'Щ': 'Sch',
                'Ы': 'Y', 'Э': 'E', 'Ю': 'Yu', 'Я': 'Ya'
            }
            safe_chars.append(trans.get(ch, ''))
            
    res = "".join(safe_chars).strip()
    return res if res else clean.split(".")[0]


def get_rainmeter_data_file() -> str | None:
    """Find the path to the Rainmeter ScreenTime data.txt file."""
    user_profile = os.environ.get("USERPROFILE", r"C:\Users\srazh")
    candidates = [
        os.path.join(user_profile, "OneDrive", "Документы", "Rainmeter", "Skins", "ScreenTime", "@Resources", "data.txt"),
        os.path.join(user_profile, "Documents", "Rainmeter", "Skins", "ScreenTime", "@Resources", "data.txt"),
    ]

    for p in candidates:
        if os.path.exists(os.path.dirname(p)):
            return p

    matches = glob.glob(os.path.join(user_profile, "OneDrive", "*", "Rainmeter", "Skins", "ScreenTime", "@Resources"))
    if matches:
        return os.path.join(matches[0], "data.txt")

    matches2 = glob.glob(os.path.join(user_profile, "*", "Rainmeter", "Skins", "ScreenTime", "@Resources"))
    if matches2:
        return os.path.join(matches2[0], "data.txt")

    return None


def _format_time_short(seconds: int) -> str:
    """Format duration into clean ASCII units (e.g., 45m, 1h 20m)."""
    if not seconds or seconds <= 0:
        return "0m"
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


_last_metrics_cache = None
_last_metrics_time = 0.0


def sync_rainmeter(tracker):
    """Write live metrics to Rainmeter data.txt in clean ASCII format."""
    data_file = get_rainmeter_data_file()
    if not data_file:
        return

    import time
    global _last_metrics_cache, _last_metrics_time

    now_ts = time.time()
    today_str = date.today().strftime("%Y-%m-%d")

    # Refresh metrics from database every 5 seconds to reduce SQLite load
    if _last_metrics_cache is None or (now_ts - _last_metrics_time >= 5.0):
        try:
            _last_metrics_cache = get_day_metrics(today_str)
            _last_metrics_time = now_ts
        except Exception:
            pass

    metrics = _last_metrics_cache or {}
    total_sec = metrics.get("total_active_seconds", 0)
    
    # Filter out lockapp/logonui from apps list
    raw_apps = metrics.get("apps", [])
    apps = [a for a in raw_apps if (a.get("exe") or "").lower() not in BLOCKED_FROM_TOP]

    # Format status
    if tracker.is_paused:
        status_text = "Paused"
    elif tracker.is_idle:
        m = tracker.idle_seconds // 60
        s = tracker.idle_seconds % 60
        if m > 0:
            status_text = f"AFK ({m}m {s}s)"
        else:
            status_text = f"AFK ({s}s)"
    elif tracker.current_app_name:
        raw_name = sanitize_app_name(tracker.current_app_name)
        if raw_name.lower() in ("lockapp", "logonui", "screensaver", "idle", "unknown"):
            status_text = "AFK"
        elif len(raw_name) > 15:
            status_text = raw_name[:14] + "..."
        else:
            status_text = raw_name
    else:
        status_text = "Active"

    # Top 3 apps
    app1_name, app1_time, app1_pct = "-", "-", 0
    app2_name, app2_time, app2_pct = "-", "-", 0
    app3_name, app3_time, app3_pct = "-", "-", 0

    max_sec = apps[0]["seconds"] if apps else 1

    if len(apps) >= 1:
        n1 = sanitize_app_name(apps[0]["name"])
        app1_name = (n1[:14] + "...") if len(n1) > 15 else n1
        app1_time = _format_time_short(apps[0]["seconds"])
        app1_pct = int(min(100, max(0, (apps[0]["seconds"] / max_sec) * 100)))

    if len(apps) >= 2:
        n2 = sanitize_app_name(apps[1]["name"])
        app2_name = (n2[:14] + "...") if len(n2) > 15 else n2
        app2_time = _format_time_short(apps[1]["seconds"])
        app2_pct = int(min(100, max(0, (apps[1]["seconds"] / max_sec) * 100)))

    if len(apps) >= 3:
        n3 = sanitize_app_name(apps[2]["name"])
        app3_name = (n3[:14] + "...") if len(n3) > 15 else n3
        app3_time = _format_time_short(apps[2]["seconds"])
        app3_pct = int(min(100, max(0, (apps[2]["seconds"] / max_sec) * 100)))

    lines = [
        f"TotalToday={_format_time_short(total_sec)}",
        f"Status={status_text}",
        f"App1Name={app1_name}",
        f"App1Time={app1_time}",
        f"App1Pct={app1_pct}",
        f"App2Name={app2_name}",
        f"App2Time={app2_time}",
        f"App2Pct={app2_pct}",
        f"App3Name={app3_name}",
        f"App3Time={app3_time}",
        f"App3Pct={app3_pct}\n"
    ]

    try:
        tmp_file = data_file + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        os.replace(tmp_file, data_file)
    except Exception:
        pass
