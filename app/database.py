"""
Database layer for Screen Time tracker.
SQLite database storing hourly and daily application screen time metrics,
timestamped app usage sessions, and per-window/tab title durations.
Configured with WAL mode and high timeout for concurrent access.
"""

import sqlite3
import os
import csv
import hashlib
import secrets
from datetime import datetime, date, timedelta
from app.categories import get_app_info, CATEGORIES, KNOWN_APPS
from app.sites import BROWSER_EXES, extract_site_info
from app.paths import get_data_dir, is_portable

DB_FILE = os.path.join(get_data_dir(), "screentime.db")

IGNORED_DB_EXES = ("lockapp.exe", "logonui.exe", "screensaver.exe")
IGNORED_SESSION_EXES = ("lockapp.exe", "logonui.exe", "screensaver.exe", "idle.exe")

_overrides_cache: dict[str, tuple[str, str]] | None = None


def invalidate_overrides_cache():
    global _overrides_cache
    _overrides_cache = None


def get_connection():
    conn = sqlite3.connect(DB_FILE, timeout=30.0)
    conn.row_factory = sqlite3.Row
    # Enable WAL mode for smooth concurrent reads and writes
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS activity_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        hour INTEGER NOT NULL,
        exe_name TEXT NOT NULL,
        app_name TEXT NOT NULL,
        category_id TEXT NOT NULL,
        window_title TEXT,
        duration_seconds INTEGER NOT NULL,
        is_idle INTEGER NOT NULL DEFAULT 0
    );
    """)

    cur.execute("CREATE INDEX IF NOT EXISTS idx_activity_date ON activity_log(date);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_activity_date_hour ON activity_log(date, hour);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_activity_exe ON activity_log(exe_name);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_activity_category ON activity_log(category_id);")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS app_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        exe_name TEXT NOT NULL,
        app_name TEXT NOT NULL,
        category_id TEXT NOT NULL,
        window_title TEXT DEFAULT '',
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        duration_seconds INTEGER NOT NULL DEFAULT 1
    );
    """)

    cur.execute("CREATE INDEX IF NOT EXISTS idx_sessions_date ON app_sessions(date);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_sessions_exe_date ON app_sessions(LOWER(exe_name), date);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_sessions_start ON app_sessions(start_time);")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS window_title_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        exe_name TEXT NOT NULL,
        window_title TEXT NOT NULL,
        duration_seconds INTEGER NOT NULL DEFAULT 0,
        last_seen TEXT NOT NULL
    );
    """)

    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_title_log_unique ON window_title_log(date, exe_name, window_title);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_title_log_exe_date ON window_title_log(LOWER(exe_name), date);")

    # Clean up any bogus LockApp.exe or LogonUI.exe entries
    cur.execute("DELETE FROM activity_log WHERE LOWER(exe_name) IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe');")
    cur.execute("DELETE FROM app_sessions WHERE LOWER(exe_name) IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe', 'idle.exe');")
    cur.execute("DELETE FROM window_title_log WHERE LOWER(exe_name) IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe', 'idle.exe');")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS app_limits (
        exe_lower TEXT PRIMARY KEY,
        daily_limit_minutes INTEGER NOT NULL,
        weekend_limit_minutes INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
    );
    """)
    cur.execute("PRAGMA table_info(app_limits);")
    if "weekend_limit_minutes" not in {r[1] for r in cur.fetchall()}:
        cur.execute("ALTER TABLE app_limits ADD COLUMN weekend_limit_minutes INTEGER NOT NULL DEFAULT 0;")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS app_overrides (
        exe_lower TEXT PRIMARY KEY,
        custom_name TEXT DEFAULT '',
        custom_category_id TEXT DEFAULT '',
        updated_at TEXT NOT NULL
    );
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS blocked_apps (
        exe_lower TEXT PRIMARY KEY,
        blocked_date TEXT NOT NULL,
        app_name TEXT DEFAULT '',
        limit_minutes INTEGER NOT NULL DEFAULT 0,
        blocked_at TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT 'daily_limit'
    );
    """)

    # Safe column migration for existing databases
    cur.execute("PRAGMA table_info(blocked_apps);")
    cols = {r[1] for r in cur.fetchall()}
    if "reason" not in cols:
        cur.execute("ALTER TABLE blocked_apps ADD COLUMN reason TEXT NOT NULL DEFAULT 'daily_limit';")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS category_limits (
        category_id TEXT PRIMARY KEY,
        daily_limit_minutes INTEGER NOT NULL DEFAULT 0,
        weekend_limit_minutes INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
    );
    """)
    cur.execute("PRAGMA table_info(category_limits);")
    if "weekend_limit_minutes" not in {r[1] for r in cur.fetchall()}:
        cur.execute("ALTER TABLE category_limits ADD COLUMN weekend_limit_minutes INTEGER NOT NULL DEFAULT 0;")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS focus_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        started_at TEXT NOT NULL,
        ended_at TEXT NOT NULL,
        planned_minutes INTEGER NOT NULL,
        actual_minutes INTEGER NOT NULL,
        completed INTEGER NOT NULL DEFAULT 0,
        label TEXT DEFAULT '',
        blocked_categories TEXT DEFAULT ''
    );
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_focus_date ON focus_sessions(date);")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS privacy_rules (
        rule_type TEXT NOT NULL,
        target_id TEXT NOT NULL,
        display_label TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        PRIMARY KEY (rule_type, target_id)
    );
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS eye_exercise_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        mode TEXT NOT NULL,
        duration_seconds INTEGER NOT NULL,
        score INTEGER NOT NULL DEFAULT 0,
        completed INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    );
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_eye_date ON eye_exercise_sessions(date);")

    # Default settings
    default_settings = {
        "idle_timeout_seconds": "60",
        "autostart": "0" if is_portable() else "1",
        "close_to_tray": "1",
        "theme": "dark",
        "pause_tracking": "0",
        "break_reminder_minutes": "0",
        "daily_goal_minutes": "0",
        "downtime_enabled": "0",
        "downtime_start": "23:00",
        "downtime_end": "07:00",
        "downtime_categories": "games,entertainment",
        "downtime_warn_before": "1",
        "downtime_weekend_enabled": "0",
        "downtime_weekend_start": "01:00",
        "downtime_weekend_end": "09:00",
        "pin_hash": "",
        "strict_mode": "0",
        "smart_afk_audio": "1",
        "smart_afk_apps": "vlc.exe,mpc-hc64.exe,potplayer64.exe,zoom.exe,discord.exe,teams.exe,ms-teams.exe",
        "friend_sync_enabled": "1",
        "friend_server_url": "https://screentime-friends.geolabauthkey.workers.dev",
        "friend_id": "",
        "friend_token": "",
        "friend_display_name": "",
        "friend_avatar": "🚀",
        "friend_status_text": "",
        "friend_show_live_app": "1",
        "friend_invisible_mode": "0",
        "friend_hide_from_total": "0",
        "auto_check_updates": "1",
    }

    for k, v in default_settings.items():
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?);", (k, v))

    conn.commit()
    conn.close()
    invalidate_overrides_cache()


def _get_overrides_map() -> dict[str, tuple[str, str]]:
    """Return cached mapping exe_lower -> (custom_name, custom_category_id)."""
    global _overrides_cache
    if _overrides_cache is not None:
        return _overrides_cache
    mapping: dict[str, tuple[str, str]] = {}
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("SELECT exe_lower, custom_name, custom_category_id FROM app_overrides")
        for r in cur.fetchall():
            mapping[r["exe_lower"]] = (r["custom_name"] or "", r["custom_category_id"] or "")
        conn.close()
    except Exception:
        pass
    _overrides_cache = mapping
    return mapping


def _resolve_app_meta(exe_name: str, db_app_name: str = "", db_category_id: str = "") -> tuple[str, str, dict]:
    """Resolve canonical display name and category metadata for an application."""
    lower_exe = (exe_name or "").lower().strip()
    if lower_exe in KNOWN_APPS:
        item = KNOWN_APPS[lower_exe]
        display_name = item["name"]
        cat_id = item["category"]
    else:
        fallback = get_app_info(exe_name)
        display_name = db_app_name or fallback.get("name", exe_name or "Неизвестно")
        cat_id = db_category_id or fallback.get("category_id", "other")

    override = _get_overrides_map().get(lower_exe)
    if override:
        custom_name, custom_cat = override
        if custom_name:
            display_name = custom_name
        if custom_cat in CATEGORIES:
            cat_id = custom_cat

    cat_meta = CATEGORIES.get(cat_id, CATEGORIES["other"])
    return display_name, cat_id, cat_meta


def _is_weekend_date(date_str: str = "") -> bool:
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else date.today()
        return d.weekday() >= 5
    except Exception:
        return date.today().weekday() >= 5


def get_app_limits_full() -> dict[str, dict]:
    """Return mapping exe_lower -> {'weekday': int, 'weekend': int}."""
    limits: dict[str, dict] = {}
    try:
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT exe_lower, daily_limit_minutes, weekend_limit_minutes FROM app_limits")
            has_wknd = True
        except Exception:
            cur.execute("SELECT exe_lower, daily_limit_minutes FROM app_limits")
            has_wknd = False
        for r in cur.fetchall():
            wkday = int(r["daily_limit_minutes"] or 0)
            wknd = int(r["weekend_limit_minutes"] or 0) if has_wknd else 0
            if wkday > 0 or wknd > 0:
                limits[r["exe_lower"]] = {"weekday": wkday, "weekend": wknd}
        conn.close()
    except Exception:
        pass
    return limits


def get_effective_app_limits(date_str: str = "") -> dict[str, int]:
    """Return active {exe_lower: limit_minutes} taking weekday/weekend rules into account."""
    is_wknd = _is_weekend_date(date_str)
    full = get_app_limits_full()
    eff: dict[str, int] = {}
    for exe_lower, info in full.items():
        wkday = info["weekday"]
        wknd = info["weekend"]
        if is_wknd:
            if wknd == -1:
                continue
            val = wknd if wknd > 0 else wkday
        else:
            val = wkday
        if val > 0:
            eff[exe_lower] = val
    return eff


def get_all_app_limits() -> dict[str, int]:
    """Return mapping exe_lower -> effective daily_limit_minutes for today."""
    return get_effective_app_limits()


def set_app_limit(exe_name: str, daily_limit_minutes: int, weekend_limit_minutes: int | None = None):
    """Set or remove weekday/weekend daily time limit (in minutes) for an application."""
    exe_lower = (exe_name or "").lower().strip()
    if not exe_lower:
        return
    mins = max(0, int(daily_limit_minutes or 0))
    conn = get_connection()
    cur = conn.cursor()
    existing_wknd = 0
    try:
        cur.execute("SELECT weekend_limit_minutes FROM app_limits WHERE exe_lower = ?", (exe_lower,))
        row = cur.fetchone()
        if row:
            existing_wknd = int(row["weekend_limit_minutes"] or 0)
    except Exception:
        pass

    wknd = existing_wknd if weekend_limit_minutes is None else int(weekend_limit_minutes)
    if mins <= 0 and wknd <= 0:
        cur.execute("DELETE FROM app_limits WHERE exe_lower = ?", (exe_lower,))
    else:
        cur.execute(
            "INSERT OR REPLACE INTO app_limits (exe_lower, daily_limit_minutes, weekend_limit_minutes, updated_at) VALUES (?, ?, ?, ?)",
            (exe_lower, mins, wknd, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
    conn.commit()
    conn.close()


def get_app_override(exe_name: str) -> dict:
    """Return custom name and category override for exe_name."""
    exe_lower = (exe_name or "").lower().strip()
    ov = _get_overrides_map().get(exe_lower)
    if ov:
        return {"custom_name": ov[0], "custom_category_id": ov[1]}
    return {"custom_name": "", "custom_category_id": ""}


def set_app_override(exe_name: str, custom_name: str = "", custom_category_id: str = ""):
    """Persist custom display name and/or category override for an application."""
    exe_lower = (exe_name or "").lower().strip()
    if not exe_lower:
        return
    clean_name = (custom_name or "").strip()[:80]
    clean_cat = (custom_category_id or "").strip()
    if clean_cat and clean_cat not in CATEGORIES:
        clean_cat = ""

    conn = get_connection()
    cur = conn.cursor()
    if not clean_name and not clean_cat:
        cur.execute("DELETE FROM app_overrides WHERE exe_lower = ?", (exe_lower,))
    else:
        cur.execute(
            "INSERT OR REPLACE INTO app_overrides (exe_lower, custom_name, custom_category_id, updated_at) VALUES (?, ?, ?, ?)",
            (exe_lower, clean_name, clean_cat, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
    conn.commit()
    conn.close()
    invalidate_overrides_cache()


def get_today_usage_for_limits(date_str: str, exe_lower: str = "") -> tuple[int, int]:
    """Return (app_seconds_today, total_active_seconds_today) for threshold notifications."""
    conn = get_connection()
    cur = conn.cursor()
    app_sec = 0
    if exe_lower:
        cur.execute("""
            SELECT COALESCE(SUM(duration_seconds), 0) as sec
            FROM activity_log
            WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) = ?
        """, (date_str, exe_lower))
        app_sec = cur.fetchone()["sec"] or 0

    cur.execute("""
        SELECT COALESCE(SUM(duration_seconds), 0) as sec
        FROM activity_log
        WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
    """, (date_str,))
    total_sec = cur.fetchone()["sec"] or 0
    conn.close()
    return int(app_sec), int(total_sec)


def get_blocked_apps() -> dict[str, dict]:
    """Return mapping exe_lower -> blocked_apps metadata dict."""
    res: dict[str, dict] = {}
    try:
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT exe_lower, blocked_date, app_name, limit_minutes, blocked_at, reason FROM blocked_apps")
            has_reason = True
        except Exception:
            cur.execute("SELECT exe_lower, blocked_date, app_name, limit_minutes, blocked_at FROM blocked_apps")
            has_reason = False
        for r in cur.fetchall():
            res[r["exe_lower"]] = {
                "blocked_date": r["blocked_date"],
                "app_name": r["app_name"],
                "limit_minutes": int(r["limit_minutes"] or 0),
                "blocked_at": r["blocked_at"],
                "reason": (r["reason"] or "daily_limit") if has_reason else "daily_limit",
            }
        conn.close()
    except Exception:
        pass
    return res


def mark_app_blocked(exe_lower: str, blocked_date: str, app_name: str, limit_minutes: int, reason: str = "daily_limit"):
    key = (exe_lower or "").lower().strip()
    if not key:
        return
    clean_reason = (reason or "daily_limit").strip() or "daily_limit"
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO blocked_apps (exe_lower, blocked_date, app_name, limit_minutes, blocked_at, reason) VALUES (?, ?, ?, ?, ?, ?)",
        (key, blocked_date, app_name or key, int(limit_minutes or 0), datetime.now().strftime("%Y-%m-%d %H:%M:%S"), clean_reason),
    )
    conn.commit()
    conn.close()


def unmark_app_blocked(exe_lower: str):
    key = (exe_lower or "").lower().strip()
    if not key:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM blocked_apps WHERE exe_lower = ?", (key,))
    conn.commit()
    conn.close()


def get_today_usage_map(date_str: str) -> dict[str, int]:
    """Return {exe_lower: total_active_seconds} for all apps on date_str."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT LOWER(exe_name) as exe_lower, SUM(duration_seconds) as sec
        FROM activity_log
        WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY LOWER(exe_name)
    """, (date_str,))
    usage = {r["exe_lower"]: int(r["sec"] or 0) for r in cur.fetchall()}
    conn.close()
    return usage


def get_category_limits_full() -> dict[str, dict]:
    """Return mapping category_id -> {'weekday': int, 'weekend': int}."""
    limits: dict[str, dict] = {}
    try:
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT category_id, daily_limit_minutes, weekend_limit_minutes FROM category_limits")
            has_wknd = True
        except Exception:
            cur.execute("SELECT category_id, daily_limit_minutes FROM category_limits")
            has_wknd = False
        for r in cur.fetchall():
            wkday = int(r["daily_limit_minutes"] or 0)
            wknd = int(r["weekend_limit_minutes"] or 0) if has_wknd else 0
            if wkday > 0 or wknd > 0:
                limits[r["category_id"]] = {"weekday": wkday, "weekend": wknd}
        conn.close()
    except Exception:
        pass
    return limits


def get_effective_category_limits(date_str: str = "") -> dict[str, int]:
    """Return active {category_id: limit_minutes} for date_str."""
    is_wknd = _is_weekend_date(date_str)
    full = get_category_limits_full()
    eff: dict[str, int] = {}
    for cid, info in full.items():
        wkday = info["weekday"]
        wknd = info["weekend"]
        if is_wknd:
            if wknd == -1:
                continue
            val = wknd if wknd > 0 else wkday
        else:
            val = wkday
        if val > 0:
            eff[cid] = val
    return eff


def get_all_category_limits() -> dict[str, int]:
    """Return mapping category_id -> effective daily_limit_minutes for today."""
    return get_effective_category_limits()


def set_category_limit(category_id: str, daily_limit_minutes: int, weekend_limit_minutes: int | None = None):
    """Set or remove weekday/weekend daily time limit (in minutes) for a category (except 'system')."""
    cat = (category_id or "").strip()
    if cat not in CATEGORIES or cat == "system":
        return
    mins = max(0, int(daily_limit_minutes or 0))
    conn = get_connection()
    cur = conn.cursor()
    existing_wknd = 0
    try:
        cur.execute("SELECT weekend_limit_minutes FROM category_limits WHERE category_id = ?", (cat,))
        row = cur.fetchone()
        if row:
            existing_wknd = int(row["weekend_limit_minutes"] or 0)
    except Exception:
        pass

    wknd = existing_wknd if weekend_limit_minutes is None else int(weekend_limit_minutes)
    if mins <= 0 and wknd <= 0:
        cur.execute("DELETE FROM category_limits WHERE category_id = ?", (cat,))
    else:
        cur.execute(
            "INSERT OR REPLACE INTO category_limits (category_id, daily_limit_minutes, weekend_limit_minutes, updated_at) VALUES (?, ?, ?, ?)",
            (cat, mins, wknd, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
    conn.commit()
    conn.close()


def get_today_category_usage_map(date_str: str) -> dict[str, int]:
    """Return {category_id: total_active_seconds} resolved with user overrides on date_str."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT LOWER(exe_name) as exe_lower, MAX(exe_name) as exe_name, MAX(app_name) as app_name,
               MAX(category_id) as category_id, SUM(duration_seconds) as sec
        FROM activity_log
        WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY LOWER(exe_name)
    """, (date_str,))
    rows = cur.fetchall()
    conn.close()

    cat_map: dict[str, int] = {}
    for r in rows:
        _, cat_id, _ = _resolve_app_meta(r["exe_name"], r["app_name"], r["category_id"])
        cat_map[cat_id] = cat_map.get(cat_id, 0) + int(r["sec"] or 0)
    return cat_map


def get_known_exes_for_categories(category_ids: set[str]) -> list[str]:
    """Collect all manageable non-protected executables currently belonging to category_ids."""
    if not category_ids:
        return []
    from app.blocker import is_protected_exe

    target_cats = {c for c in category_ids if c in CATEGORIES and c != "system"}
    if not target_cats:
        return []

    ignored = set(IGNORED_DB_EXES) | set(IGNORED_SESSION_EXES)
    candidates: dict[str, tuple[str, str]] = {}

    for exe_k, info in KNOWN_APPS.items():
        candidates[exe_k.lower()] = (info.get("name", ""), info.get("category", "other"))

    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT LOWER(exe_name) as exe_lower, MAX(app_name) as app_name, MAX(category_id) as category_id
            FROM activity_log
            WHERE is_idle = 0
            GROUP BY LOWER(exe_name)
        """)
        for r in cur.fetchall():
            ex = (r["exe_lower"] or "").strip()
            if ex and ex not in candidates:
                candidates[ex] = (r["app_name"] or "", r["category_id"] or "")

        cur.execute("SELECT exe_lower, custom_name, custom_category_id FROM app_overrides")
        for r in cur.fetchall():
            ex = (r["exe_lower"] or "").strip().lower()
            if ex and ex not in candidates:
                candidates[ex] = (r["custom_name"] or "", r["custom_category_id"] or "")
        conn.close()
    except Exception:
        pass

    result: list[str] = []
    for exe_lower, (db_name, db_cat) in candidates.items():
        if not exe_lower.endswith(".exe") or exe_lower in ignored or is_protected_exe(exe_lower):
            continue
        _, resolved_cat, _ = _resolve_app_meta(exe_lower, db_name, db_cat)
        if resolved_cat in target_cats:
            result.append(exe_lower)

    return sorted(set(result))


def _parse_hhmm(val: str, default: str = "23:00") -> tuple[str, int]:
    """Validate HH:MM string and return normalized (HH:MM, minutes_since_midnight)."""
    raw = (val or "").strip()
    parts = raw.split(":")
    if len(parts) == 2:
        try:
            hh = int(parts[0])
            mm = int(parts[1])
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                return f"{hh:02d}:{mm:02d}", hh * 60 + mm
        except ValueError:
            pass
    dh, dm = [int(x) for x in default.split(":")]
    return default, dh * 60 + dm


def get_downtime_config() -> dict:
    """Return Downtime / quiet-hours configuration dictionary (weekday + optional weekend)."""
    enabled = get_setting("downtime_enabled", "0") == "1"
    start_str, _ = _parse_hhmm(get_setting("downtime_start", "23:00"), "23:00")
    end_str, _ = _parse_hhmm(get_setting("downtime_end", "07:00"), "07:00")
    raw_cats = get_setting("downtime_categories", "games,entertainment")
    cats = [c.strip() for c in raw_cats.split(",") if c.strip() in CATEGORIES and c.strip() != "system"]
    warn_before = get_setting("downtime_warn_before", "1") == "1"
    wknd_enabled = get_setting("downtime_weekend_enabled", "0") == "1"
    wknd_start, _ = _parse_hhmm(get_setting("downtime_weekend_start", "01:00"), "01:00")
    wknd_end, _ = _parse_hhmm(get_setting("downtime_weekend_end", "09:00"), "09:00")
    return {
        "enabled": enabled,
        "start": start_str,
        "end": end_str,
        "categories": cats,
        "warn_before": warn_before,
        "weekend_enabled": wknd_enabled,
        "weekend_start": wknd_start,
        "weekend_end": wknd_end,
    }


def save_downtime_config(cfg: dict) -> dict:
    """Validate and persist Downtime / quiet-hours configuration."""
    enabled = bool(cfg.get("enabled", False))
    start_str, _ = _parse_hhmm(str(cfg.get("start", "23:00")), "23:00")
    end_str, _ = _parse_hhmm(str(cfg.get("end", "07:00")), "07:00")
    raw_cats = cfg.get("categories") or []
    cats = sorted({str(c).strip() for c in raw_cats if str(c).strip() in CATEGORIES and str(c).strip() != "system"})
    warn_before = bool(cfg.get("warn_before", True))
    wknd_enabled = bool(cfg.get("weekend_enabled", False))
    wknd_start, _ = _parse_hhmm(str(cfg.get("weekend_start", "01:00")), "01:00")
    wknd_end, _ = _parse_hhmm(str(cfg.get("weekend_end", "09:00")), "09:00")

    set_setting("downtime_enabled", "1" if enabled else "0")
    set_setting("downtime_start", start_str)
    set_setting("downtime_end", end_str)
    set_setting("downtime_categories", ",".join(cats))
    set_setting("downtime_warn_before", "1" if warn_before else "0")
    set_setting("downtime_weekend_enabled", "1" if wknd_enabled else "0")
    set_setting("downtime_weekend_start", wknd_start)
    set_setting("downtime_weekend_end", wknd_end)

    return {
        "enabled": enabled,
        "start": start_str,
        "end": end_str,
        "categories": cats,
        "warn_before": warn_before,
        "weekend_enabled": wknd_enabled,
        "weekend_start": wknd_start,
        "weekend_end": wknd_end,
    }


def _active_downtime_window(cfg: dict, dt: datetime) -> tuple[str, str]:
    if dt.weekday() >= 5 and cfg.get("weekend_enabled"):
        return cfg.get("weekend_start", "01:00"), cfg.get("weekend_end", "09:00")
    return cfg.get("start", "23:00"), cfg.get("end", "07:00")


def is_time_in_downtime(cfg: dict, now_dt: datetime | None = None) -> bool:
    """Return True if now_dt falls within an enabled Downtime window (handles overnight spans)."""
    if not cfg.get("enabled") or not cfg.get("categories"):
        return False
    dt = now_dt or datetime.now()
    w_start, w_end = _active_downtime_window(cfg, dt)
    _, s_min = _parse_hhmm(w_start, "23:00")
    _, e_min = _parse_hhmm(w_end, "07:00")
    if s_min == e_min:
        return False
    now_min = dt.hour * 60 + dt.minute
    if s_min < e_min:
        return s_min <= now_min < e_min
    return now_min >= s_min or now_min < e_min


def minutes_until_downtime_start(cfg: dict, now_dt: datetime | None = None) -> int | None:
    """Return minutes until Downtime starts, or None if disabled / already active."""
    if not cfg.get("enabled") or not cfg.get("categories"):
        return None
    dt = now_dt or datetime.now()
    if is_time_in_downtime(cfg, dt):
        return None
    w_start, w_end = _active_downtime_window(cfg, dt)
    _, s_min = _parse_hhmm(w_start, "23:00")
    _, e_min = _parse_hhmm(w_end, "07:00")
    if s_min == e_min:
        return None
    now_min = dt.hour * 60 + dt.minute
    return (s_min - now_min) % 1440


def save_focus_session(
    date_str: str,
    started_at: str,
    ended_at: str,
    planned_minutes: int,
    actual_minutes: int,
    completed: bool,
    label: str = "",
    blocked_categories: list[str] | set[str] | None = None,
):
    """Persist a completed or ended focus session record."""
    cats_str = ",".join(sorted({c for c in (blocked_categories or []) if c in CATEGORIES and c != "system"}))
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO focus_sessions
        (date, started_at, ended_at, planned_minutes, actual_minutes, completed, label, blocked_categories)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            date_str,
            started_at,
            ended_at,
            int(planned_minutes or 0),
            int(actual_minutes or 0),
            1 if completed else 0,
            (label or "").strip()[:120],
            cats_str,
        ),
    )
    conn.commit()
    conn.close()


def get_focus_history(limit: int = 20) -> dict:
    """Return focus stats summary and recent focus sessions (newest first)."""
    today_str = date.today().strftime("%Y-%m-%d")
    conn = get_connection()
    cur = conn.cursor()

    today_cnt = 0
    today_mins = 0
    total_cnt = 0
    total_mins = 0
    rows = []
    try:
        cur.execute("""
            SELECT
                COUNT(*) as cnt,
                COALESCE(SUM(actual_minutes), 0) as mins
            FROM focus_sessions
            WHERE date = ? AND completed = 1
        """, (today_str,))
        t_row = cur.fetchone()
        today_cnt = int(t_row["cnt"] or 0)
        today_mins = int(t_row["mins"] or 0)

        cur.execute("""
            SELECT
                COUNT(*) as cnt,
                COALESCE(SUM(actual_minutes), 0) as mins
            FROM focus_sessions
            WHERE completed = 1
        """)
        all_row = cur.fetchone()
        total_cnt = int(all_row["cnt"] or 0)
        total_mins = int(all_row["mins"] or 0)

        cur.execute("""
            SELECT id, date, started_at, ended_at, planned_minutes, actual_minutes, completed, label, blocked_categories
            FROM focus_sessions
            ORDER BY id DESC
            LIMIT ?
        """, (int(limit or 20),))
        rows = cur.fetchall()
    except Exception:
        pass
    finally:
        conn.close()

    sessions = []
    for r in rows:
        cats = [c for c in (r["blocked_categories"] or "").split(",") if c]
        sessions.append({
            "id": r["id"],
            "date": r["date"],
            "started_at": r["started_at"],
            "ended_at": r["ended_at"],
            "start_hm": (r["started_at"] or "")[11:16],
            "end_hm": (r["ended_at"] or "")[11:16],
            "planned_minutes": int(r["planned_minutes"] or 0),
            "actual_minutes": int(r["actual_minutes"] or 0),
            "completed": bool(r["completed"]),
            "label": r["label"] or "",
            "blocked_categories": cats,
        })

    return {
        "today_completed_count": today_cnt,
        "today_focus_minutes": today_mins,
        "total_completed_count": total_cnt,
        "total_focus_minutes": total_mins,
        "sessions": sessions,
    }


def get_restrictions_overview(date_str: str = "", focus_blocked_categories: set[str] | None = None) -> dict:
    """Return Downtime, active blocks, category limits, and app limits for Restrictions view."""
    if not date_str:
        date_str = date.today().strftime("%Y-%m-%d")

    dt_cfg = get_downtime_config()
    dt_cfg["is_active"] = is_time_in_downtime(dt_cfg)

    cat_limits_map = get_all_category_limits()
    cat_usage = get_today_category_usage_map(date_str)
    app_limits_map = get_all_app_limits()
    app_usage = get_today_usage_map(date_str)
    blocked_map = get_blocked_apps()

    manageable_cats = ["games", "entertainment", "social", "browsers", "development", "productivity", "other"]
    category_limits = []
    for cid in manageable_cats:
        meta = CATEGORIES.get(cid, CATEGORIES["other"])
        lim_min = int(cat_limits_map.get(cid, 0))
        used_sec = int(cat_usage.get(cid, 0))
        pct = round((used_sec / (lim_min * 60)) * 100, 1) if lim_min > 0 else 0.0
        category_limits.append({
            "id": cid,
            "name": meta["name"],
            "color": meta["color"],
            "daily_limit_minutes": lim_min,
            "today_seconds": used_sec,
            "percent": pct,
            "exceeded": bool(lim_min > 0 and used_sec >= lim_min * 60),
        })

    app_limits = []
    for exe_lower, lim_min in app_limits_map.items():
        used_sec = int(app_usage.get(exe_lower, 0))
        display_name, cat_id, cat_meta = _resolve_app_meta(exe_lower)
        pct = round((used_sec / (lim_min * 60)) * 100, 1) if lim_min > 0 else 0.0
        b_info = blocked_map.get(exe_lower)
        is_blocked = bool(
            (b_info is not None and b_info.get("blocked_date") == date_str)
            or (lim_min > 0 and used_sec >= lim_min * 60)
        )
        app_limits.append({
            "exe": exe_lower,
            "name": display_name,
            "category_id": cat_id,
            "category_name": cat_meta["name"],
            "category_color": cat_meta["color"],
            "daily_limit_minutes": int(lim_min),
            "today_seconds": used_sec,
            "percent": pct,
            "exceeded": bool(lim_min > 0 and used_sec >= lim_min * 60),
            "is_blocked": is_blocked,
        })
    app_limits.sort(key=lambda x: x["percent"], reverse=True)

    currently_blocked = []
    for exe_lower, info in blocked_map.items():
        if info.get("blocked_date") != date_str and info.get("reason") not in ("downtime", "focus_mode"):
            continue
        display_name, cat_id, cat_meta = _resolve_app_meta(exe_lower, info.get("app_name", ""))
        currently_blocked.append({
            "exe": exe_lower,
            "app_name": display_name,
            "category_id": cat_id,
            "category_name": cat_meta["name"],
            "category_color": cat_meta["color"],
            "reason": info.get("reason", "daily_limit"),
            "limit_minutes": int(info.get("limit_minutes", 0)),
            "today_seconds": int(app_usage.get(exe_lower, 0)),
        })
    currently_blocked.sort(key=lambda x: (x["reason"], x["app_name"]))

    return {
        "date": date_str,
        "downtime": dt_cfg,
        "focus_blocked_categories": sorted(focus_blocked_categories or set()),
        "currently_blocked": currently_blocked,
        "category_limits": category_limits,
        "app_limits": app_limits,
    }


def _format_duration_human(total_seconds: int) -> str:
    sec = max(0, int(total_seconds or 0))
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return f"{h} ч {m:02d} мин"
    if m > 0:
        return f"{m} мин"
    return f"{s} сек"


def get_daily_report_text(date_str: str = "") -> str:
    """Build a human-readable Russian summary report for date_str."""
    if not date_str:
        date_str = date.today().strftime("%Y-%m-%d")

    metrics = get_day_metrics(date_str)
    total_sec = int(metrics.get("total_active_seconds", 0))
    idle_sec = int(metrics.get("total_idle_seconds", 0))
    apps = metrics.get("apps", [])

    # Compute day's Focus Score with the same weights as get_analytics_overview
    if total_sec > 0:
        cat_secs = {c["id"]: int(c.get("seconds", 0)) for c in metrics.get("categories", [])}
        prod = cat_secs.get("development", 0) + cat_secs.get("productivity", 0)
        neutral = cat_secs.get("browsers", 0) + cat_secs.get("other", 0) + cat_secs.get("system", 0)
        social = cat_secs.get("social", 0)
        focus_score = min(100, max(0, round(((prod * 1.0 + neutral * 0.5 + social * 0.3) / total_sec) * 100)))
    else:
        focus_score = 0

    focus_cnt = 0
    focus_mins = 0
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) as cnt, COALESCE(SUM(actual_minutes), 0) as mins FROM focus_sessions WHERE date = ? AND completed = 1",
            (date_str,),
        )
        f_row = cur.fetchone()
        focus_cnt = int(f_row["cnt"] or 0)
        focus_mins = int(f_row["mins"] or 0)
        conn.close()
    except Exception:
        pass

    lines = [
        f"Screen Time — Отчёт за {date_str}",
        f"Активное время: {_format_duration_human(total_sec)}",
        f"Ожидание (AFK): {_format_duration_human(idle_sec)}",
        f"Индекс фокуса: {focus_score}%",
        f"Фокус-сессии: {focus_cnt} ({focus_mins} мин)",
    ]
    if apps:
        lines.append("")
        lines.append("Топ приложений:")
        for idx, app_item in enumerate(apps[:5], start=1):
            lines.append(
                f"{idx}. {app_item['name']} — {_format_duration_human(app_item['seconds'])} ({app_item.get('percentage', 0)}%)"
            )
    else:
        lines.append("")
        lines.append("Активность за этот день не зафиксирована.")

    return "\n".join(lines)


def get_setting(key: str, default: str = "") -> str:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row["value"] if row else default


def set_setting(key: str, value: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    conn.commit()
    conn.close()


def save_activity_batch(records: list[dict]):
    """Insert or aggregate a batch of activity records into the database."""
    if not records:
        return

    conn = get_connection()
    cur = conn.cursor()

    for r in records:
        exe_lower = (r.get("exe_name") or "").lower()
        if exe_lower in IGNORED_DB_EXES:
            continue

        cur.execute("""
            SELECT id, duration_seconds FROM activity_log
            WHERE date = ? AND hour = ? AND exe_name = ? AND is_idle = ?
            LIMIT 1
        """, (r["date"], r["hour"], r["exe_name"], r.get("is_idle", 0)))

        row = cur.fetchone()
        if row:
            cur.execute("""
                UPDATE activity_log
                SET duration_seconds = duration_seconds + ?,
                    window_title = ?
                WHERE id = ?
            """, (r["duration_seconds"], r.get("window_title", ""), row["id"]))
        else:
            cur.execute("""
                INSERT INTO activity_log
                (date, hour, exe_name, app_name, category_id, window_title, duration_seconds, is_idle)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                r["date"],
                r["hour"],
                r["exe_name"],
                r["app_name"],
                r["category_id"],
                r.get("window_title", ""),
                r["duration_seconds"],
                r.get("is_idle", 0),
            ))

    conn.commit()
    conn.close()


def save_sessions_and_titles(sessions: list[dict], title_records: list[dict]) -> list[tuple[int, int]]:
    """Persist completed/active timestamped sessions and per-window title durations in one transaction."""
    if not sessions and not title_records:
        return []

    conn = get_connection()
    cur = conn.cursor()
    inserted_ids: list[tuple[int, int]] = []

    for idx, s in enumerate(sessions or []):
        exe_name = s.get("exe_name") or ""
        if not exe_name or exe_name.lower() in IGNORED_SESSION_EXES:
            continue

        clean_title = (s.get("window_title") or "").strip()[:240]
        db_id = s.get("db_id")

        if db_id is not None:
            cur.execute("""
                UPDATE app_sessions
                SET end_time = ?,
                    duration_seconds = ?,
                    window_title = CASE WHEN ? != '' THEN ? ELSE window_title END
                WHERE id = ?
            """, (
                s["end_time"],
                int(s.get("duration_seconds", 1)),
                clean_title,
                clean_title,
                db_id,
            ))
        else:
            cur.execute("""
                INSERT INTO app_sessions
                (date, exe_name, app_name, category_id, window_title, start_time, end_time, duration_seconds)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                s["date"],
                exe_name,
                s["app_name"],
                s["category_id"],
                clean_title,
                s["start_time"],
                s["end_time"],
                int(s.get("duration_seconds", 1)),
            ))
            inserted_ids.append((idx, cur.lastrowid))

    for t in title_records or []:
        exe_name = t.get("exe_name") or ""
        if not exe_name or exe_name.lower() in IGNORED_SESSION_EXES:
            continue

        clean_title = (t.get("window_title") or "").strip()[:240]
        dur = int(t.get("duration_seconds", 0))
        if not clean_title or dur <= 0:
            continue

        cur.execute("""
            INSERT INTO window_title_log (date, exe_name, window_title, duration_seconds, last_seen)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(date, exe_name, window_title)
            DO UPDATE SET
                duration_seconds = duration_seconds + excluded.duration_seconds,
                last_seen = excluded.last_seen
        """, (
            t["date"],
            exe_name,
            clean_title,
            dur,
            t.get("last_seen", ""),
        ))

    conn.commit()
    conn.close()
    return inserted_ids


def get_day_metrics(date_str: str) -> dict:
    """Return comprehensive metrics for a specific day."""
    conn = get_connection()
    cur = conn.cursor()

    # Active apps grouped case-insensitively by exe_name
    cur.execute("""
        SELECT
            MAX(exe_name) as exe_name,
            MAX(app_name) as app_name,
            MAX(category_id) as category_id,
            SUM(duration_seconds) as total_seconds,
            MIN(hour) as min_hour,
            MAX(hour) as max_hour,
            COUNT(DISTINCT hour) as active_hours_count
        FROM activity_log
        WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY LOWER(exe_name)
        ORDER BY total_seconds DESC
    """, (date_str,))
    app_rows = cur.fetchall()

    # Grouped exact session stats for the day
    cur.execute("""
        SELECT
            LOWER(exe_name) as exe_lower,
            COUNT(*) as sessions_count,
            MIN(start_time) as first_start,
            MAX(end_time) as last_end,
            MAX(duration_seconds) as max_session_sec
        FROM app_sessions
        WHERE date = ? AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe', 'idle.exe')
        GROUP BY LOWER(exe_name)
    """, (date_str,))
    session_stats = {r["exe_lower"]: r for r in cur.fetchall()}

    # Total active seconds
    total_active_seconds = sum(r["total_seconds"] for r in app_rows)

    # Total idle seconds
    cur.execute("""
        SELECT COALESCE(SUM(duration_seconds), 0) as idle_seconds
        FROM activity_log
        WHERE date = ? AND is_idle = 1
    """, (date_str,))
    idle_row = cur.fetchone()
    total_idle_seconds = idle_row["idle_seconds"] if idle_row else 0

    # Hourly breakdown: 0 through 23 (resolved consistently)
    hourly_data = {h: {"total": 0, "categories": {}} for h in range(24)}
    cur.execute("""
        SELECT hour, exe_name, category_id, SUM(duration_seconds) as sec
        FROM activity_log
        WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY hour, LOWER(exe_name)
        ORDER BY hour ASC
    """, (date_str,))
    for row in cur.fetchall():
        h = row["hour"]
        _, cat, _ = _resolve_app_meta(row["exe_name"], "", row["category_id"])
        sec = row["sec"]
        if 0 <= h < 24:
            hourly_data[h]["total"] += sec
            hourly_data[h]["categories"][cat] = hourly_data[h]["categories"].get(cat, 0) + sec

    # Load limits once
    limits_map = get_all_app_limits()

    # Prepare apps list and category breakdown consistently
    apps_list = []
    category_totals = {}
    for r in app_rows:
        display_name, cat_id, cat_meta = _resolve_app_meta(r["exe_name"], r["app_name"], r["category_id"])
        sec = r["total_seconds"]
        category_totals[cat_id] = category_totals.get(cat_id, 0) + sec

        exe_lower = r["exe_name"].lower()
        sess = session_stats.get(exe_lower)
        has_exact = sess is not None

        if has_exact:
            first_t = (sess["first_start"] or "")[11:16]
            last_t = (sess["last_end"] or "")[11:16]
            sessions_cnt = sess["sessions_count"]
            max_sess_sec = sess["max_session_sec"] or 0
        else:
            first_t = f"{r['min_hour']:02d}:00"
            last_t = f"{r['max_hour']:02d}:59"
            sessions_cnt = r["active_hours_count"]
            max_sess_sec = 0

        limit_min = limits_map.get(exe_lower, 0)
        limit_pct = round((sec / (limit_min * 60)) * 100, 1) if limit_min > 0 else 0
        limit_exceeded = bool(limit_min > 0 and sec >= limit_min * 60)

        pct = (sec / total_active_seconds * 100) if total_active_seconds > 0 else 0
        apps_list.append({
            "exe": r["exe_name"],
            "name": display_name,
            "category_id": cat_id,
            "category_name": cat_meta["name"],
            "category_color": cat_meta["color"],
            "seconds": sec,
            "percentage": round(pct, 1),
            "sessions_count": sessions_cnt,
            "has_exact_sessions": has_exact,
            "first_time": first_t,
            "last_time": last_t,
            "max_session_seconds": max_sess_sec,
            "active_hours_count": r["active_hours_count"],
            "daily_limit_minutes": limit_min,
            "limit_percent": limit_pct,
            "limit_exceeded": limit_exceeded,
        })

    categories_list = []
    for cat_id, sec in sorted(category_totals.items(), key=lambda x: x[1], reverse=True):
        cat_meta = CATEGORIES.get(cat_id, CATEGORIES["other"])
        pct = (sec / total_active_seconds * 100) if total_active_seconds > 0 else 0
        categories_list.append({
            "id": cat_id,
            "name": cat_meta["name"],
            "color": cat_meta["color"],
            "icon": cat_meta["icon"],
            "seconds": sec,
            "percentage": round(pct, 1),
        })

    # Yesterday total for comparison
    try:
        curr_d = datetime.strptime(date_str, "%Y-%m-%d").date()
        yest_d = (curr_d - timedelta(days=1)).strftime("%Y-%m-%d")
        cur.execute("""
            SELECT COALESCE(SUM(duration_seconds), 0) as sec
            FROM activity_log
            WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        """, (yest_d,))
        yest_sec = cur.fetchone()["sec"]
    except Exception:
        yest_sec = 0

    cur.execute("SELECT value FROM settings WHERE key = 'daily_goal_minutes'")
    goal_row = cur.fetchone()
    try:
        daily_goal_minutes = int(goal_row["value"]) if goal_row else 0
    except Exception:
        daily_goal_minutes = 0

    conn.close()

    # Compare delta
    diff_seconds = total_active_seconds - yest_sec
    diff_percent = round((diff_seconds / yest_sec * 100), 1) if yest_sec > 0 else 0

    return {
        "date": date_str,
        "total_active_seconds": total_active_seconds,
        "total_idle_seconds": total_idle_seconds,
        "yesterday_active_seconds": yest_sec,
        "diff_seconds": diff_seconds,
        "diff_percent": diff_percent,
        "daily_goal_minutes": daily_goal_minutes,
        "hourly": hourly_data,
        "categories": categories_list,
        "apps": apps_list,
        "top_sites": get_top_sites(date_str, "day"),
    }


def get_week_metrics(target_date_str: str) -> dict:
    """Return metrics for the week containing target_date_str (Monday through Sunday)."""
    target_dt = datetime.strptime(target_date_str, "%Y-%m-%d").date()
    monday = target_dt - timedelta(days=target_dt.weekday())

    conn = get_connection()
    cur = conn.cursor()

    day_names = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    full_day_names = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]

    days_data = []
    total_week_active = 0
    total_week_idle = 0
    days_with_activity = 0

    for i in range(7):
        day_date = monday + timedelta(days=i)
        day_str = day_date.strftime("%Y-%m-%d")

        cur.execute("""
            SELECT exe_name, category_id, SUM(duration_seconds) as sec
            FROM activity_log
            WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
            GROUP BY LOWER(exe_name)
        """, (day_str,))
        row_items = cur.fetchall()

        day_active = 0
        cat_breakdown = {}
        for r in row_items:
            _, cat_id, _ = _resolve_app_meta(r["exe_name"], "", r["category_id"])
            day_active += r["sec"]
            cat_breakdown[cat_id] = cat_breakdown.get(cat_id, 0) + r["sec"]

        cur.execute("""
            SELECT COALESCE(SUM(duration_seconds), 0) as idle_sec
            FROM activity_log
            WHERE date = ? AND is_idle = 1
        """, (day_str,))
        day_idle = cur.fetchone()["idle_sec"]

        if day_active > 0:
            days_with_activity += 1

        total_week_active += day_active
        total_week_idle += day_idle

        days_data.append({
            "date": day_str,
            "short_day": day_names[i],
            "full_day": full_day_names[i],
            "day_number": day_date.day,
            "month_name": day_date.strftime("%b"),
            "is_selected": (day_str == target_date_str),
            "is_today": (day_str == date.today().strftime("%Y-%m-%d")),
            "active_seconds": day_active,
            "idle_seconds": day_idle,
            "categories": cat_breakdown,
        })

    # Week top apps grouped case-insensitively
    week_start_str = monday.strftime("%Y-%m-%d")
    week_end_str = (monday + timedelta(days=6)).strftime("%Y-%m-%d")

    cur.execute("""
        SELECT
            MAX(exe_name) as exe_name,
            MAX(app_name) as app_name,
            MAX(category_id) as category_id,
            SUM(duration_seconds) as total_seconds,
            COUNT(DISTINCT date) as active_days,
            COUNT(DISTINCT date || '-' || hour) as active_hours_count
        FROM activity_log
        WHERE date >= ? AND date <= ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY LOWER(exe_name)
        ORDER BY total_seconds DESC
    """, (week_start_str, week_end_str))
    app_rows = cur.fetchall()

    cur.execute("""
        SELECT
            LOWER(exe_name) as exe_lower,
            COUNT(*) as sessions_count,
            MIN(start_time) as first_start,
            MAX(end_time) as last_end,
            MAX(duration_seconds) as max_session_sec
        FROM app_sessions
        WHERE date >= ? AND date <= ? AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe', 'idle.exe')
        GROUP BY LOWER(exe_name)
    """, (week_start_str, week_end_str))
    session_stats = {r["exe_lower"]: r for r in cur.fetchall()}

    apps_list = []
    category_totals = {}
    for r in app_rows:
        display_name, cat_id, cat_meta = _resolve_app_meta(r["exe_name"], r["app_name"], r["category_id"])
        sec = r["total_seconds"]
        category_totals[cat_id] = category_totals.get(cat_id, 0) + sec

        exe_lower = r["exe_name"].lower()
        sess = session_stats.get(exe_lower)
        has_exact = sess is not None

        if has_exact:
            first_t = (sess["first_start"] or "")[11:16]
            last_t = (sess["last_end"] or "")[11:16]
            sessions_cnt = sess["sessions_count"]
            max_sess_sec = sess["max_session_sec"] or 0
        else:
            first_t = ""
            last_t = ""
            sessions_cnt = r["active_hours_count"]
            max_sess_sec = 0

        pct = (sec / total_week_active * 100) if total_week_active > 0 else 0
        apps_list.append({
            "exe": r["exe_name"],
            "name": display_name,
            "category_id": cat_id,
            "category_name": cat_meta["name"],
            "category_color": cat_meta["color"],
            "seconds": sec,
            "percentage": round(pct, 1),
            "sessions_count": sessions_cnt,
            "has_exact_sessions": has_exact,
            "active_days": r["active_days"],
            "first_time": first_t,
            "last_time": last_t,
            "max_session_seconds": max_sess_sec,
            "active_hours_count": r["active_hours_count"],
        })

    categories_list = []
    for cat_id, sec in sorted(category_totals.items(), key=lambda x: x[1], reverse=True):
        cat_meta = CATEGORIES.get(cat_id, CATEGORIES["other"])
        pct = (sec / total_week_active * 100) if total_week_active > 0 else 0
        categories_list.append({
            "id": cat_id,
            "name": cat_meta["name"],
            "color": cat_meta["color"],
            "icon": cat_meta["icon"],
            "seconds": sec,
            "percentage": round(pct, 1),
        })

    conn.close()

    daily_average = int(total_week_active / (days_with_activity if days_with_activity > 0 else 1))

    return {
        "week_start": week_start_str,
        "week_end": week_end_str,
        "target_date": target_date_str,
        "total_active_seconds": total_week_active,
        "total_idle_seconds": total_week_idle,
        "daily_average_seconds": daily_average,
        "days": days_data,
        "categories": categories_list,
        "apps": apps_list,
        "top_sites": get_top_sites(target_date_str, "week"),
    }


def get_app_details(exe_name: str, period: str = "day", target_date_str: str = "") -> dict:
    """Return deep per-application analytics for day, week, or all-time periods."""
    if not target_date_str:
        target_date_str = date.today().strftime("%Y-%m-%d")
    period = period if period in ("day", "week", "all") else "day"
    exe_lower = (exe_name or "").lower().strip()

    target_dt = datetime.strptime(target_date_str, "%Y-%m-%d").date()
    monday = target_dt - timedelta(days=target_dt.weekday())
    sunday = monday + timedelta(days=6)

    if period == "day":
        period_start = target_date_str
        period_end = target_date_str
        prev_start = prev_end = (target_dt - timedelta(days=1)).strftime("%Y-%m-%d")
    elif period == "week":
        period_start = monday.strftime("%Y-%m-%d")
        period_end = sunday.strftime("%Y-%m-%d")
        prev_start = (monday - timedelta(days=7)).strftime("%Y-%m-%d")
        prev_end = (monday - timedelta(days=1)).strftime("%Y-%m-%d")
    else:
        period_start = "0000-01-01"
        period_end = "9999-12-31"
        prev_start = None
        prev_end = None

    conn = get_connection()
    cur = conn.cursor()

    # 1. App identity
    cur.execute("""
        SELECT exe_name, app_name, category_id
        FROM activity_log
        WHERE LOWER(exe_name) = ?
        ORDER BY id DESC
        LIMIT 1
    """, (exe_lower,))
    id_row = cur.fetchone()
    canonical_exe = id_row["exe_name"] if id_row else exe_name
    db_name = id_row["app_name"] if id_row else ""
    db_cat = id_row["category_id"] if id_row else ""
    display_name, cat_id, cat_meta = _resolve_app_meta(canonical_exe, db_name, db_cat)

    # 2. Period totals & share of total screen time
    cur.execute("""
        SELECT COALESCE(SUM(duration_seconds), 0) as sec
        FROM activity_log
        WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date >= ? AND date <= ?
    """, (exe_lower, period_start, period_end))
    period_seconds = cur.fetchone()["sec"]

    cur.execute("""
        SELECT COALESCE(SUM(duration_seconds), 0) as sec
        FROM activity_log
        WHERE is_idle = 0
          AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
          AND date >= ? AND date <= ?
    """, (period_start, period_end))
    total_screen_seconds = cur.fetchone()["sec"]
    share_percent = round((period_seconds / total_screen_seconds) * 100, 1) if total_screen_seconds > 0 else 0.0

    prev_period_seconds = 0
    if prev_start and prev_end:
        cur.execute("""
            SELECT COALESCE(SUM(duration_seconds), 0) as sec
            FROM activity_log
            WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date >= ? AND date <= ?
        """, (exe_lower, prev_start, prev_end))
        prev_period_seconds = cur.fetchone()["sec"]

    diff_seconds = period_seconds - prev_period_seconds
    diff_percent = round((diff_seconds / prev_period_seconds) * 100, 1) if prev_period_seconds > 0 else 0

    # 3. All-time stats for this app
    cur.execute("""
        SELECT
            COALESCE(SUM(duration_seconds), 0) as total_sec,
            COUNT(DISTINCT date) as days_cnt,
            MIN(date) as first_date,
            MAX(date) as last_date
        FROM activity_log
        WHERE LOWER(exe_name) = ? AND is_idle = 0
    """, (exe_lower,))
    all_row = cur.fetchone()
    all_time_seconds = all_row["total_sec"] or 0
    active_days_count = all_row["days_cnt"] or 0
    first_seen_date = all_row["first_date"] or ""
    last_seen_date = all_row["last_date"] or ""

    cur.execute("""
        SELECT date, SUM(duration_seconds) as sec
        FROM activity_log
        WHERE LOWER(exe_name) = ? AND is_idle = 0
        GROUP BY date
        ORDER BY sec DESC
        LIMIT 1
    """, (exe_lower,))
    rec_row = cur.fetchone()
    record_day_date = rec_row["date"] if rec_row else ""
    record_day_seconds = rec_row["sec"] if rec_row else 0
    daily_average_seconds = int(all_time_seconds / active_days_count) if active_days_count > 0 else 0

    # 4. Hourly breakdown for selected period
    hourly = {h: 0 for h in range(24)}
    cur.execute("""
        SELECT hour, SUM(duration_seconds) as sec
        FROM activity_log
        WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date >= ? AND date <= ?
        GROUP BY hour
    """, (exe_lower, period_start, period_end))
    for r in cur.fetchall():
        h = r["hour"]
        if 0 <= h < 24:
            hourly[h] = r["sec"]

    peak_hour = None
    peak_hour_seconds = 0
    for h in range(24):
        if hourly[h] > peak_hour_seconds:
            peak_hour_seconds = hourly[h]
            peak_hour = h

    # 5. Daily chart series + active days list
    day_names = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    full_day_names = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
    today_str = date.today().strftime("%Y-%m-%d")

    daily = []
    if period in ("day", "week"):
        w_start = monday.strftime("%Y-%m-%d")
        w_end = sunday.strftime("%Y-%m-%d")
        cur.execute("""
            SELECT date, SUM(duration_seconds) as sec
            FROM activity_log
            WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date >= ? AND date <= ?
            GROUP BY date
        """, (exe_lower, w_start, w_end))
        day_map = {r["date"]: r["sec"] for r in cur.fetchall()}

        for i in range(7):
            d_obj = monday + timedelta(days=i)
            d_str = d_obj.strftime("%Y-%m-%d")
            daily.append({
                "date": d_str,
                "short_day": day_names[i],
                "full_day": full_day_names[i],
                "short_label": d_obj.strftime("%d.%m"),
                "day_number": d_obj.day,
                "seconds": day_map.get(d_str, 0),
                "is_selected": (d_str == target_date_str),
                "is_today": (d_str == today_str),
            })
    else:
        # Last 14 calendar days ending at max(today, last_seen_date)
        end_dt = date.today()
        if last_seen_date:
            try:
                last_dt = datetime.strptime(last_seen_date, "%Y-%m-%d").date()
                if last_dt > end_dt:
                    end_dt = last_dt
            except Exception:
                pass
        start_14 = end_dt - timedelta(days=13)
        cur.execute("""
            SELECT date, SUM(duration_seconds) as sec
            FROM activity_log
            WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date >= ? AND date <= ?
            GROUP BY date
        """, (exe_lower, start_14.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d")))
        day_map = {r["date"]: r["sec"] for r in cur.fetchall()}

        for i in range(14):
            d_obj = start_14 + timedelta(days=i)
            d_str = d_obj.strftime("%Y-%m-%d")
            daily.append({
                "date": d_str,
                "short_day": day_names[d_obj.weekday()],
                "full_day": full_day_names[d_obj.weekday()],
                "short_label": d_obj.strftime("%d.%m"),
                "day_number": d_obj.day,
                "seconds": day_map.get(d_str, 0),
                "is_selected": (d_str == target_date_str),
                "is_today": (d_str == today_str),
            })

    # Active days list for week & all views
    cur.execute("""
        SELECT
            date,
            SUM(duration_seconds) as sec,
            MIN(hour) as min_hour,
            MAX(hour) as max_hour,
            COUNT(DISTINCT hour) as active_hours_count
        FROM activity_log
        WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date >= ? AND date <= ?
        GROUP BY date
        ORDER BY date DESC
        LIMIT 60
    """, (exe_lower, period_start, period_end))
    active_day_rows = cur.fetchall()

    cur.execute("""
        SELECT
            date,
            COUNT(*) as sessions_count,
            MIN(start_time) as first_start,
            MAX(end_time) as last_end
        FROM app_sessions
        WHERE LOWER(exe_name) = ? AND date >= ? AND date <= ?
        GROUP BY date
    """, (exe_lower, period_start, period_end))
    sess_by_date = {r["date"]: r for r in cur.fetchall()}

    active_days_list = []
    for r in active_day_rows:
        d_str = r["date"]
        sd = sess_by_date.get(d_str)
        if sd:
            active_days_list.append({
                "date": d_str,
                "seconds": r["sec"],
                "sessions_count": sd["sessions_count"],
                "has_exact_sessions": True,
                "first_time": (sd["first_start"] or "")[11:16],
                "last_time": (sd["last_end"] or "")[11:16],
            })
        else:
            active_days_list.append({
                "date": d_str,
                "seconds": r["sec"],
                "sessions_count": r["active_hours_count"],
                "has_exact_sessions": False,
                "first_time": f"{r['min_hour']:02d}:00",
                "last_time": f"{r['max_hour']:02d}:59",
            })

    # 6. Exact sessions + historical hourly fallback
    cur.execute("""
        SELECT
            COUNT(*) as cnt,
            COALESCE(AVG(duration_seconds), 0) as avg_sec,
            COALESCE(MAX(duration_seconds), 0) as max_sec,
            MIN(start_time) as first_st,
            MAX(end_time) as last_et
        FROM app_sessions
        WHERE LOWER(exe_name) = ? AND date >= ? AND date <= ?
    """, (exe_lower, period_start, period_end))
    s_agg = cur.fetchone()
    exact_cnt = s_agg["cnt"] or 0

    sessions_list = []
    if exact_cnt > 0:
        has_exact_sessions = True
        sessions_count = exact_cnt
        avg_session_seconds = int(round(s_agg["avg_sec"] or 0))
        longest_session_seconds = int(s_agg["max_sec"] or 0)
        first_time = (s_agg["first_st"] or "")[11:16]
        last_time = (s_agg["last_et"] or "")[11:16]

        cur.execute("""
            SELECT id, date, window_title, start_time, end_time, duration_seconds
            FROM app_sessions
            WHERE LOWER(exe_name) = ? AND date >= ? AND date <= ?
            ORDER BY start_time DESC
            LIMIT 150
        """, (exe_lower, period_start, period_end))
        for r in cur.fetchall():
            st = r["start_time"] or ""
            et = r["end_time"] or ""
            sessions_list.append({
                "id": r["id"],
                "date": r["date"],
                "start_time": st[11:19],
                "end_time": et[11:19],
                "start_hm": st[11:16],
                "end_hm": et[11:16],
                "duration_seconds": r["duration_seconds"],
                "window_title": r["window_title"] or "",
                "is_hourly_fallback": False,
            })
    else:
        has_exact_sessions = False
        cur.execute("""
            SELECT id, date, hour, window_title, duration_seconds
            FROM activity_log
            WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date >= ? AND date <= ?
            ORDER BY date DESC, hour DESC
            LIMIT 150
        """, (exe_lower, period_start, period_end))
        fb_rows = cur.fetchall()
        sessions_count = len(fb_rows)
        avg_session_seconds = int(round(sum(r["duration_seconds"] for r in fb_rows) / len(fb_rows))) if fb_rows else 0
        longest_session_seconds = max((r["duration_seconds"] for r in fb_rows), default=0)

        if fb_rows:
            min_h = min(r["hour"] for r in fb_rows)
            max_h = max(r["hour"] for r in fb_rows)
            first_time = f"{min_h:02d}:00"
            last_time = f"{max_h:02d}:59"
        else:
            first_time = ""
            last_time = ""

        for r in fb_rows:
            h = r["hour"]
            sessions_list.append({
                "id": r["id"],
                "date": r["date"],
                "start_time": f"{h:02d}:00",
                "end_time": f"{(h + 1) % 24:02d}:00",
                "start_hm": f"{h:02d}:00",
                "end_hm": f"{(h + 1) % 24:02d}:00",
                "duration_seconds": r["duration_seconds"],
                "window_title": r["window_title"] or "",
                "is_hourly_fallback": True,
            })

    # 7. Window titles / tabs breakdown
    cur.execute("""
        SELECT window_title, SUM(duration_seconds) as sec, MAX(last_seen) as last_seen
        FROM window_title_log
        WHERE LOWER(exe_name) = ? AND date >= ? AND date <= ? AND TRIM(window_title) != ''
        GROUP BY window_title
        ORDER BY sec DESC
        LIMIT 25
    """, (exe_lower, period_start, period_end))
    w_rows = cur.fetchall()

    if not w_rows:
        cur.execute("""
            SELECT
                window_title,
                SUM(duration_seconds) as sec,
                MAX(date || ' ' || printf('%02d:00', hour)) as last_seen
            FROM activity_log
            WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date >= ? AND date <= ?
              AND TRIM(COALESCE(window_title, '')) != ''
            GROUP BY window_title
            ORDER BY sec DESC
            LIMIT 25
        """, (exe_lower, period_start, period_end))
        w_rows = cur.fetchall()

    total_w_sec = sum(r["sec"] for r in w_rows)
    windows_list = [
        {
            "title": r["window_title"],
            "seconds": r["sec"],
            "percentage": round((r["sec"] / total_w_sec) * 100, 1) if total_w_sec > 0 else 0.0,
            "last_seen": r["last_seen"] or "",
        }
        for r in w_rows
    ]

    cur.execute("""
        SELECT COALESCE(SUM(duration_seconds), 0) as sec
        FROM activity_log
        WHERE LOWER(exe_name) = ? AND is_idle = 0 AND date = ?
    """, (exe_lower, date.today().strftime("%Y-%m-%d")))
    today_seconds = cur.fetchone()["sec"] or 0

    conn.close()

    from app.blocker import is_protected_exe
    full_limits = get_app_limits_full()
    eff_limits = get_effective_app_limits()
    blocked_map = get_blocked_apps()
    raw_lim = full_limits.get(exe_lower, {"weekday": 0, "weekend": 0})
    daily_limit_minutes = raw_lim["weekday"]
    weekend_limit_minutes = raw_lim["weekend"]
    eff_limit_minutes = eff_limits.get(exe_lower, 0)
    ov = get_app_override(canonical_exe)
    protected = is_protected_exe(canonical_exe)
    blocked_info = blocked_map.get(exe_lower)
    is_blocked = bool(
        not protected
        and ((blocked_info is not None) or (eff_limit_minutes > 0 and today_seconds >= eff_limit_minutes * 60))
    )
    block_reason = blocked_info.get("reason", "daily_limit") if blocked_info else ("daily_limit" if is_blocked else "")

    return {
        "exe": canonical_exe,
        "name": display_name,
        "category_id": cat_id,
        "category_name": cat_meta["name"],
        "category_color": cat_meta["color"],
        "custom_name": ov["custom_name"],
        "custom_category_id": ov["custom_category_id"],
        "daily_limit_minutes": daily_limit_minutes,
        "weekend_limit_minutes": weekend_limit_minutes,
        "today_seconds": today_seconds,
        "is_protected": protected,
        "is_blocked": is_blocked,
        "block_reason": block_reason,
        "period": period,
        "target_date": target_date_str,
        "period_start": period_start,
        "period_end": period_end,
        "period_seconds": period_seconds,
        "total_screen_seconds": total_screen_seconds,
        "share_percent": share_percent,
        "prev_period_seconds": prev_period_seconds,
        "diff_seconds": diff_seconds,
        "diff_percent": diff_percent,
        "all_time_seconds": all_time_seconds,
        "active_days_count": active_days_count,
        "first_seen_date": first_seen_date,
        "last_seen_date": last_seen_date,
        "record_day_date": record_day_date,
        "record_day_seconds": record_day_seconds,
        "daily_average_seconds": daily_average_seconds,
        "peak_hour": peak_hour,
        "peak_hour_seconds": peak_hour_seconds,
        "has_exact_sessions": has_exact_sessions,
        "sessions_count": sessions_count,
        "avg_session_seconds": avg_session_seconds,
        "longest_session_seconds": longest_session_seconds,
        "first_time": first_time,
        "last_time": last_time,
        "hourly": hourly,
        "daily": daily,
        "active_days_list": active_days_list,
        "windows": windows_list,
        "sessions": sessions_list,
    }


def get_day_timeline(date_str: str) -> dict:
    """Return full chronological feed of app usage intervals for a day."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT COUNT(*) as cnt
        FROM app_sessions
        WHERE date = ? AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe', 'idle.exe')
    """, (date_str,))
    total_sessions = cur.fetchone()["cnt"] or 0

    items = []
    first_activity_time = ""
    last_activity_time = ""

    if total_sessions > 0:
        has_exact_sessions = True
        cur.execute("""
            SELECT id, exe_name, app_name, category_id, window_title, start_time, end_time, duration_seconds
            FROM app_sessions
            WHERE date = ? AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe', 'idle.exe')
            ORDER BY start_time DESC
            LIMIT 200
        """, (date_str,))
        rows = cur.fetchall()
        if rows:
            first_activity_time = (rows[-1]["start_time"] or "")[11:16]
            last_activity_time = (rows[0]["end_time"] or "")[11:16]

        for r in rows:
            display_name, cat_id, cat_meta = _resolve_app_meta(r["exe_name"], r["app_name"], r["category_id"])
            st = r["start_time"] or ""
            et = r["end_time"] or ""
            items.append({
                "id": r["id"],
                "exe": r["exe_name"],
                "name": display_name,
                "category_id": cat_id,
                "category_name": cat_meta["name"],
                "category_color": cat_meta["color"],
                "start_time": st[11:19],
                "end_time": et[11:19],
                "start_hm": st[11:16],
                "end_hm": et[11:16],
                "duration_seconds": r["duration_seconds"],
                "window_title": r["window_title"] or "",
                "is_hourly_fallback": False,
            })
    else:
        has_exact_sessions = False
        cur.execute("""
            SELECT id, hour, exe_name, app_name, category_id, window_title, duration_seconds
            FROM activity_log
            WHERE date = ? AND is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
            ORDER BY hour DESC, duration_seconds DESC
            LIMIT 200
        """, (date_str,))
        rows = cur.fetchall()
        total_sessions = len(rows)
        if rows:
            min_h = min(r["hour"] for r in rows)
            max_h = max(r["hour"] for r in rows)
            first_activity_time = f"{min_h:02d}:00"
            last_activity_time = f"{max_h:02d}:59"

        for r in rows:
            display_name, cat_id, cat_meta = _resolve_app_meta(r["exe_name"], r["app_name"], r["category_id"])
            h = r["hour"]
            items.append({
                "id": r["id"],
                "exe": r["exe_name"],
                "name": display_name,
                "category_id": cat_id,
                "category_name": cat_meta["name"],
                "category_color": cat_meta["color"],
                "start_time": f"{h:02d}:00",
                "end_time": f"{(h + 1) % 24:02d}:00",
                "start_hm": f"{h:02d}:00",
                "end_hm": f"{(h + 1) % 24:02d}:00",
                "duration_seconds": r["duration_seconds"],
                "window_title": r["window_title"] or "",
                "is_hourly_fallback": True,
            })

    conn.close()

    return {
        "date": date_str,
        "has_exact_sessions": has_exact_sessions,
        "total_sessions": total_sessions,
        "first_activity_time": first_activity_time,
        "last_activity_time": last_activity_time,
        "items": items,
    }



def get_analytics_overview() -> dict:
    """Return high-level analytics across all recorded days: Focus Score, chronotype, streaks, 42-day heatmap, limits, top apps & insights."""
    conn = get_connection()
    cur = conn.cursor()

    # 1. Per-day totals across all history
    cur.execute("""
        SELECT date, SUM(duration_seconds) as sec
        FROM activity_log
        WHERE is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY date
        ORDER BY date ASC
    """)
    day_rows = cur.fetchall()
    day_map = {r["date"]: int(r["sec"]) for r in day_rows if (r["sec"] or 0) > 0}

    total_all_time_seconds = sum(day_map.values())
    total_days_tracked = len(day_map)
    daily_average_seconds = int(total_all_time_seconds / total_days_tracked) if total_days_tracked > 0 else 0

    sorted_dates = sorted(day_map.keys())
    first_recorded_date = sorted_dates[0] if sorted_dates else ""
    last_recorded_date = sorted_dates[-1] if sorted_dates else ""

    record_day = {"date": "", "seconds": 0}
    if day_map:
        best_date = max(day_map.items(), key=lambda x: x[1])
        record_day = {"date": best_date[0], "seconds": best_date[1]}

    # Streaks & Weekday vs Weekend averages
    active_date_objs = []
    weekday_secs = []
    weekend_secs = []
    for d_str in sorted_dates:
        try:
            d_obj = datetime.strptime(d_str, "%Y-%m-%d").date()
            active_date_objs.append(d_obj)
            sec = day_map[d_str]
            if d_obj.weekday() < 5:
                weekday_secs.append(sec)
            else:
                weekend_secs.append(sec)
        except Exception:
            pass

    active_date_set = set(active_date_objs)
    today_dt = date.today()
    yesterday_dt = today_dt - timedelta(days=1)

    current_streak_days = 0
    probe = today_dt if today_dt in active_date_set else (yesterday_dt if yesterday_dt in active_date_set else None)
    while probe and probe in active_date_set:
        current_streak_days += 1
        probe -= timedelta(days=1)

    longest_streak_days = 0
    run_len = 0
    prev_dt = None
    for d_obj in active_date_objs:
        if prev_dt is not None and (d_obj - prev_dt).days == 1:
            run_len += 1
        else:
            run_len = 1
        if run_len > longest_streak_days:
            longest_streak_days = run_len
        prev_dt = d_obj

    weekday_avg_seconds = int(sum(weekday_secs) / len(weekday_secs)) if weekday_secs else 0
    weekend_avg_seconds = int(sum(weekend_secs) / len(weekend_secs)) if weekend_secs else 0

    # 2. Apps all-time + Focus Score
    cur.execute("""
        SELECT
            MAX(exe_name) as exe_name,
            MAX(app_name) as app_name,
            MAX(category_id) as category_id,
            SUM(duration_seconds) as sec,
            COUNT(DISTINCT date) as active_days
        FROM activity_log
        WHERE is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY LOWER(exe_name)
        ORDER BY sec DESC
    """)
    all_apps_rows = cur.fetchall()

    productive_sec = 0
    leisure_sec = 0
    social_sec = 0
    browsers_sec = 0
    other_sec = 0

    limits_map = get_all_app_limits()
    resolved_apps = []

    for r in all_apps_rows:
        display_name, cat_id, cat_meta = _resolve_app_meta(r["exe_name"], r["app_name"], r["category_id"])
        sec = int(r["sec"] or 0)
        if cat_id in ("development", "productivity"):
            productive_sec += sec
        elif cat_id in ("games", "entertainment"):
            leisure_sec += sec
        elif cat_id == "social":
            social_sec += sec
        elif cat_id == "browsers":
            browsers_sec += sec
        else:
            other_sec += sec

        resolved_apps.append({
            "exe": r["exe_name"],
            "name": display_name,
            "category_id": cat_id,
            "category_name": cat_meta["name"],
            "category_color": cat_meta["color"],
            "seconds": sec,
            "active_days": r["active_days"] or 0,
            "daily_limit_minutes": limits_map.get(r["exe_name"].lower(), 0),
            "percentage": round((sec / total_all_time_seconds) * 100, 1) if total_all_time_seconds > 0 else 0.0,
        })

    top_apps = resolved_apps[:8]

    if total_all_time_seconds > 0:
        weighted_focus = productive_sec * 1.0 + (browsers_sec + other_sec) * 0.5 + social_sec * 0.3
        focus_score = min(100, max(0, round((weighted_focus / total_all_time_seconds) * 100)))
    else:
        focus_score = 0

    if focus_score >= 70:
        focus_label = "Высокий фокус"
    elif focus_score >= 45:
        focus_label = "Сбалансированный ритм"
    else:
        focus_label = "Отдых и развлечения"

    # 3. Chronotype & All-time Hourly Profile
    hourly_all_time = {h: 0 for h in range(24)}
    cur.execute("""
        SELECT hour, SUM(duration_seconds) as sec
        FROM activity_log
        WHERE is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY hour
    """)
    for r in cur.fetchall():
        h = r["hour"]
        if 0 <= h < 24:
            hourly_all_time[h] = int(r["sec"] or 0)

    peak_hour = None
    peak_hour_seconds = 0
    for h in range(24):
        if hourly_all_time[h] > peak_hour_seconds:
            peak_hour_seconds = hourly_all_time[h]
            peak_hour = h

    morning_sec = sum(hourly_all_time[h] for h in range(5, 12))
    day_sec = sum(hourly_all_time[h] for h in range(12, 18))
    evening_sec = sum(hourly_all_time[h] for h in range(18, 22))
    night_sec = sum(hourly_all_time[h] for h in (22, 23, 0, 1, 2, 3, 4))

    total_h_sec = max(1, sum(hourly_all_time.values()))
    if total_all_time_seconds == 0:
        chronotype = {
            "id": "none",
            "emoji": "⏳",
            "title": "Сбор данных",
            "desc": "Как только накопится статистика за несколько часов, здесь определится ваш суточный ритм."
        }
    elif night_sec / total_h_sec >= 0.30:
        chronotype = {
            "id": "owl",
            "emoji": "🦉",
            "title": "Ночная сова",
            "desc": f"{round(night_sec / total_h_sec * 100)}% экранного времени приходится на поздний вечер и ночь (22:00–05:00)."
        }
    elif morning_sec / total_h_sec >= 0.35:
        chronotype = {
            "id": "lark",
            "emoji": "🌅",
            "title": "Жаворонок",
            "desc": f"{round(morning_sec / total_h_sec * 100)}% активности приходится на утренние часы (05:00–12:00)."
        }
    elif evening_sec / total_h_sec >= 0.35:
        chronotype = {
            "id": "evening",
            "emoji": "🌆",
            "title": "Вечерний фокус",
            "desc": f"Пик вашей активности смещён на вечер (18:00–22:00 — {round(evening_sec / total_h_sec * 100)}%)."
        }
    else:
        chronotype = {
            "id": "day",
            "emoji": "☀️",
            "title": "Дневной ритм",
            "desc": f"Основная работа распределена днём (пик в {peak_hour:02d}:00)." if peak_hour is not None else "Равномерный дневной график."
        }

    # 4. 42-day Activity Heatmap (6 Mon-Sun weeks)
    week_sunday = today_dt + timedelta(days=(6 - today_dt.weekday()))
    start_42 = week_sunday - timedelta(days=41)
    max_cell_sec = max([3600] + [day_map.get((start_42 + timedelta(days=i)).strftime("%Y-%m-%d"), 0) for i in range(42)])

    heatmap = []
    for i in range(42):
        d_obj = start_42 + timedelta(days=i)
        d_str = d_obj.strftime("%Y-%m-%d")
        sec = day_map.get(d_str, 0)
        is_future = d_obj > today_dt
        if is_future or sec <= 0:
            level = 0
        else:
            ratio = sec / max_cell_sec
            if ratio < 0.25:
                level = 1
            elif ratio < 0.50:
                level = 2
            elif ratio < 0.75:
                level = 3
            else:
                level = 4
        heatmap.append({
            "date": d_str,
            "day_number": d_obj.day,
            "seconds": sec,
            "level": level,
            "is_today": d_str == today_dt.strftime("%Y-%m-%d"),
            "is_future": is_future,
        })

    # 5. Active Limits Today
    today_str = today_dt.strftime("%Y-%m-%d")
    active_limits = []
    if limits_map:
        cur.execute("""
            SELECT LOWER(exe_name) as exe_lower, MAX(exe_name) as exe_name, MAX(app_name) as app_name, MAX(category_id) as category_id, SUM(duration_seconds) as sec
            FROM activity_log
            WHERE date = ? AND is_idle = 0
            GROUP BY LOWER(exe_name)
        """, (today_str,))
        today_by_exe = {r["exe_lower"]: r for r in cur.fetchall()}

        for exe_lower, limit_min in limits_map.items():
            row = today_by_exe.get(exe_lower)
            today_sec = int(row["sec"]) if row else 0
            raw_exe = row["exe_name"] if row else exe_lower
            raw_name = row["app_name"] if row else ""
            raw_cat = row["category_id"] if row else ""
            display_name, cat_id, cat_meta = _resolve_app_meta(raw_exe, raw_name, raw_cat)
            pct = round((today_sec / (limit_min * 60)) * 100, 1) if limit_min > 0 else 0.0
            active_limits.append({
                "exe": raw_exe,
                "name": display_name,
                "category_id": cat_id,
                "category_name": cat_meta["name"],
                "category_color": cat_meta["color"],
                "daily_limit_minutes": limit_min,
                "today_seconds": today_sec,
                "percent": pct,
                "exceeded": today_sec >= limit_min * 60,
            })
        active_limits.sort(key=lambda x: x["percent"], reverse=True)

    focus_completed_count = 0
    focus_total_minutes = 0
    cat_limits_count = 0
    downtime_enabled = False
    try:
        cur.execute("SELECT COUNT(*) as cnt, COALESCE(SUM(actual_minutes), 0) as mins FROM focus_sessions WHERE completed = 1")
        f_r = cur.fetchone()
        focus_completed_count = int(f_r["cnt"] or 0)
        focus_total_minutes = int(f_r["mins"] or 0)
    except Exception:
        pass
    try:
        cur.execute("SELECT COUNT(*) as cnt FROM category_limits WHERE daily_limit_minutes > 0")
        cat_limits_count = int(cur.fetchone()["cnt"] or 0)
    except Exception:
        pass
    try:
        cur.execute("SELECT value FROM settings WHERE key = 'downtime_enabled'")
        dt_r = cur.fetchone()
        downtime_enabled = bool(dt_r and dt_r["value"] == "1")
    except Exception:
        pass

    conn.close()

    total_hours = total_all_time_seconds / 3600.0
    rules_count = len(limits_map) + cat_limits_count + (1 if downtime_enabled else 0)
    achievements = [
        {
            "id": "streak_3",
            "icon": "🔥",
            "title": "3 дня в ритме",
            "desc": "Трекинг активности 3 дня подряд без пропусков",
            "unlocked": longest_streak_days >= 3,
            "progress_text": f"{min(longest_streak_days, 3)} / 3 дн.",
            "progress_pct": min(100, round((longest_streak_days / 3) * 100)),
        },
        {
            "id": "streak_7",
            "icon": "🏅",
            "title": "Неделя дисциплины",
            "desc": "Серия регулярной работы за ПК от 7 дней",
            "unlocked": longest_streak_days >= 7,
            "progress_text": f"{min(longest_streak_days, 7)} / 7 дн.",
            "progress_pct": min(100, round((longest_streak_days / 7) * 100)),
        },
        {
            "id": "focus_first",
            "icon": "🎯",
            "title": "Первый фокус",
            "desc": "Завершите свою первую Pomodoro-сессию в режиме Фокуса",
            "unlocked": focus_completed_count >= 1,
            "progress_text": f"{min(focus_completed_count, 1)} / 1",
            "progress_pct": 100 if focus_completed_count >= 1 else 0,
        },
        {
            "id": "focus_master_5",
            "icon": "🧠",
            "title": "Мастер концентрации",
            "desc": "Завершите 5 сессий глубокой фокусировки",
            "unlocked": focus_completed_count >= 5,
            "progress_text": f"{min(focus_completed_count, 5)} / 5",
            "progress_pct": min(100, round((focus_completed_count / 5) * 100)),
        },
        {
            "id": "deep_focus_score",
            "icon": "⚡",
            "title": "Высокий индекс",
            "desc": "Достигните индекса фокуса от 70% по истории активности",
            "unlocked": focus_score >= 70 and total_all_time_seconds >= 1800,
            "progress_text": f"{focus_score}% / 70%",
            "progress_pct": min(100, round((focus_score / 70) * 100)),
        },
        {
            "id": "discipline_guard",
            "icon": "🛡️",
            "title": "Цифровой щит",
            "desc": "Настройте хотя бы один лимит приложения, категории или Тихие часы",
            "unlocked": rules_count >= 1,
            "progress_text": f"{rules_count} прав." if rules_count >= 1 else "0 / 1",
            "progress_pct": 100 if rules_count >= 1 else 0,
        },
        {
            "id": "hours_10",
            "icon": "⏱️",
            "title": "10 часов осознанности",
            "desc": "Накопите 10 часов учтённой активной работы",
            "unlocked": total_hours >= 10.0,
            "progress_text": f"{min(total_hours, 10.0):.1f} / 10 ч",
            "progress_pct": min(100, round((total_hours / 10.0) * 100)),
        },
        {
            "id": "hours_50",
            "icon": "🏆",
            "title": "Ветеран статистики",
            "desc": "Накопите 50 часов активной работы в базе данных",
            "unlocked": total_hours >= 50.0,
            "progress_text": f"{min(total_hours, 50.0):.1f} / 50 ч",
            "progress_pct": min(100, round((total_hours / 50.0) * 100)),
        },
    ]

    # 6. Personal Insights
    insights = []
    if peak_hour is not None and peak_hour_seconds > 0:
        insights.append({
            "icon": "⏰",
            "title": f"Самый активный час: {peak_hour:02d}:00",
            "text": f"За всё время в промежутке {peak_hour:02d}:00–{peak_hour:02d}:59 накопилось больше всего активности."
        })

    if weekday_avg_seconds > 0 and weekend_avg_seconds > 0:
        if weekday_avg_seconds > weekend_avg_seconds:
            diff_pct = round(((weekday_avg_seconds - weekend_avg_seconds) / weekend_avg_seconds) * 100)
            insights.append({
                "icon": "📅",
                "title": "Будни интенсивнее выходных",
                "text": f"В будни за компьютером в среднем на {diff_pct}% больше времени, чем в субботу и воскресенье."
            })
        else:
            diff_pct = round(((weekend_avg_seconds - weekday_avg_seconds) / weekday_avg_seconds) * 100)
            insights.append({
                "icon": "🗓️",
                "title": "Выходные активнее буден",
                "text": f"В выходные экранное время в среднем на {diff_pct}% выше, чем в рабочие дни."
            })

    if top_apps:
        top1 = top_apps[0]
        insights.append({
            "icon": "🏆",
            "title": f"Главное приложение: {top1['name']}",
            "text": f"Занимает {top1['percentage']}% от всего учтённого экранного времени ({top1['active_days']} дн.)."
        })

    exceeded_count = sum(1 for item in active_limits if item["exceeded"])
    if exceeded_count > 0:
        insights.append({
            "icon": "⚠️",
            "title": f"Превышено лимитов сегодня: {exceeded_count}",
            "text": "Откройте раздел лимитов ниже, чтобы проверить, в каких приложениях время вышло."
        })
    elif current_streak_days >= 2:
        insights.append({
            "icon": "🔥",
            "title": f"Серия без пропусков: {current_streak_days} дн.",
            "text": f"Личный рекорд непрерывного трекинга: {longest_streak_days} дн."
        })

    return {
        "total_all_time_seconds": total_all_time_seconds,
        "total_days_tracked": total_days_tracked,
        "daily_average_seconds": daily_average_seconds,
        "first_recorded_date": first_recorded_date,
        "last_recorded_date": last_recorded_date,
        "record_day": record_day,
        "current_streak_days": current_streak_days,
        "longest_streak_days": longest_streak_days,
        "weekday_avg_seconds": weekday_avg_seconds,
        "weekend_avg_seconds": weekend_avg_seconds,
        "focus_score": focus_score,
        "focus_label": focus_label,
        "focus_breakdown": {
            "productive_seconds": productive_sec,
            "browsers_other_seconds": browsers_sec + other_sec,
            "social_seconds": social_sec,
            "leisure_seconds": leisure_sec,
        },
        "chronotype": chronotype,
        "peak_hour": peak_hour,
        "peak_hour_seconds": peak_hour_seconds,
        "hourly_all_time": hourly_all_time,
        "heatmap": heatmap,
        "top_apps": top_apps,
        "active_limits": active_limits,
        "insights": insights[:4],
        "achievements": achievements,
        "focus_stats": {
            "completed_sessions": focus_completed_count,
            "total_focus_minutes": focus_total_minutes,
        },
    }


def export_history_csv(output_path: str) -> dict:
    """Export all active screen time history into an Excel-friendly UTF-8-BOM semicolon CSV file."""
    parent = os.path.dirname(os.path.abspath(output_path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT date, hour, exe_name, app_name, category_id, duration_seconds, window_title
        FROM activity_log
        WHERE is_idle = 0 AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        ORDER BY date DESC, hour DESC, duration_seconds DESC
    """)
    rows = cur.fetchall()
    conn.close()

    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Дата", "Час", "Приложение", "Процесс", "Категория", "Длительность (сек)", "Длительность (мин)", "Последнее окно"])
        for r in rows:
            display_name, _, cat_meta = _resolve_app_meta(r["exe_name"], r["app_name"], r["category_id"])
            sec = int(r["duration_seconds"] or 0)
            mins = round(sec / 60.0, 2)
            writer.writerow([
                r["date"],
                f"{int(r['hour']):02d}:00",
                display_name,
                r["exe_name"],
                cat_meta["name"],
                sec,
                mins,
                (r["window_title"] or "").replace("\r", " ").replace("\n", " "),
            ])

    return {
        "status": "ok",
        "path": output_path,
        "filename": os.path.basename(output_path),
        "rows": len(rows),
    }


def get_top_sites(date_str: str = "", period: str = "day") -> list[dict]:
    """Aggregate browser window titles into top websites for day, week, or all-time."""
    if not date_str:
        date_str = date.today().strftime("%Y-%m-%d")

    target_dt = datetime.strptime(date_str, "%Y-%m-%d").date()
    if period == "week":
        monday = target_dt - timedelta(days=target_dt.weekday())
        start_d = monday.strftime("%Y-%m-%d")
        end_d = (monday + timedelta(days=6)).strftime("%Y-%m-%d")
    elif period == "all":
        start_d = "0000-01-01"
        end_d = "9999-12-31"
    else:
        start_d = end_d = date_str

    placeholders = ",".join("?" for _ in BROWSER_EXES)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"""
        SELECT window_title, SUM(duration_seconds) as sec
        FROM window_title_log
        WHERE LOWER(exe_name) IN ({placeholders})
          AND date >= ? AND date <= ?
          AND TRIM(COALESCE(window_title, '')) != ''
        GROUP BY window_title
        """,
        (*sorted(BROWSER_EXES), start_d, end_d),
    )
    rows = cur.fetchall()
    conn.close()

    sites_map: dict[str, dict] = {}
    total_sec = 0
    for r in rows:
        sec = int(r["sec"] or 0)
        if sec <= 0:
            continue
        info = extract_site_info(r["window_title"])
        if not info:
            continue
        total_sec += sec
        sid = info["id"]
        if sid not in sites_map:
            sites_map[sid] = {
                "id": sid,
                "name": info["name"],
                "color": info["color"],
                "seconds": 0,
                "titles_count": 0,
            }
        sites_map[sid]["seconds"] += sec
        sites_map[sid]["titles_count"] += 1

    sites_list = sorted(sites_map.values(), key=lambda x: x["seconds"], reverse=True)[:12]
    for s in sites_list:
        s["percentage"] = round((s["seconds"] / total_sec) * 100, 1) if total_sec > 0 else 0.0
    return sites_list


# ========================================================
# PIN Code & Strict Mode Security
# ========================================================
def _hash_pin(pin: str, salt: str = "") -> str:
    if not salt:
        salt = secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{pin}".encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def get_security_status() -> dict:
    pin_hash = get_setting("pin_hash", "").strip()
    strict_mode = get_setting("strict_mode", "0") == "1"
    return {
        "pin_enabled": bool(pin_hash),
        "strict_mode": strict_mode,
    }


def verify_pin(pin: str) -> bool:
    stored = get_setting("pin_hash", "").strip()
    if not stored or "$" not in stored:
        return False
    salt, expected = stored.split("$", 1)
    candidate = hashlib.sha256(f"{salt}:{(pin or '').strip()}".encode("utf-8")).hexdigest()
    return secrets.compare_digest(candidate, expected)


def set_pin_code(new_pin: str, current_pin: str = "") -> dict:
    """Set, change, or remove (empty new_pin) the 4-6 digit protection PIN."""
    existing = get_setting("pin_hash", "").strip()
    if existing and not verify_pin(current_pin):
        return {"status": "error", "message": "Неверный текущий PIN-код"}

    clean_new = (new_pin or "").strip()
    if not clean_new:
        set_setting("pin_hash", "")
        return {"status": "ok", "pin_enabled": False}

    if not clean_new.isdigit() or not (4 <= len(clean_new) <= 6):
        return {"status": "error", "message": "PIN-код должен состоять из 4–6 цифр"}

    set_setting("pin_hash", _hash_pin(clean_new))
    return {"status": "ok", "pin_enabled": True}


def set_strict_mode(enabled: bool, pin: str = "") -> dict:
    """Enable or disable Strict Mode (disabling requires PIN when PIN is configured)."""
    sec = get_security_status()
    target = bool(enabled)
    if not target and sec["pin_enabled"] and not verify_pin(pin):
        return {"status": "pin_required", "message": "Введите PIN-код для отключения строгого режима"}

    set_setting("strict_mode", "1" if target else "0")
    return {"status": "ok", "strict_mode": target}


# ========================================================
# Database Backup & Merge Import
# ========================================================
def backup_database_file(dest_path: str) -> dict:
    """Create a WAL-consistent online SQLite backup at dest_path."""
    parent = os.path.dirname(os.path.abspath(dest_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    src = get_connection()
    dst = sqlite3.connect(dest_path, timeout=30.0)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return {
        "status": "ok",
        "path": dest_path,
        "filename": os.path.basename(dest_path),
        "size_bytes": os.path.getsize(dest_path) if os.path.exists(dest_path) else 0,
    }


def merge_database_file(src_path: str) -> dict:
    """Validate and merge historical rows from another Screen Time SQLite database."""
    if not src_path or not os.path.isfile(src_path):
        return {"status": "error", "message": "Файл базы данных не найден"}

    try:
        probe = sqlite3.connect(src_path, timeout=10.0)
        tables = {r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        probe.close()
    except Exception as exc:
        return {"status": "error", "message": f"Некорректный файл SQLite: {exc}"}

    if "activity_log" not in tables:
        return {"status": "error", "message": "В выбранном файле нет таблицы activity_log"}

    conn = get_connection()
    cur = conn.cursor()
    imported_activity = 0
    imported_sessions = 0

    try:
        cur.execute("ATTACH DATABASE ? AS imp;", (src_path,))

        cur.execute("""
            INSERT INTO main.activity_log (date, hour, exe_name, app_name, category_id, window_title, duration_seconds, is_idle)
            SELECT s.date, s.hour, s.exe_name, s.app_name, s.category_id, s.window_title, s.duration_seconds, s.is_idle
            FROM imp.activity_log s
            WHERE NOT EXISTS (
                SELECT 1 FROM main.activity_log m
                WHERE m.date = s.date AND m.hour = s.hour
                  AND LOWER(m.exe_name) = LOWER(s.exe_name) AND m.is_idle = s.is_idle
            );
        """)
        imported_activity = max(0, cur.rowcount or 0)

        if "app_sessions" in tables:
            cur.execute("""
                INSERT INTO main.app_sessions (date, exe_name, app_name, category_id, window_title, start_time, end_time, duration_seconds)
                SELECT s.date, s.exe_name, s.app_name, s.category_id, s.window_title, s.start_time, s.end_time, s.duration_seconds
                FROM imp.app_sessions s
                WHERE NOT EXISTS (
                    SELECT 1 FROM main.app_sessions m
                    WHERE m.date = s.date AND LOWER(m.exe_name) = LOWER(s.exe_name) AND m.start_time = s.start_time
                );
            """)
            imported_sessions = max(0, cur.rowcount or 0)

        if "window_title_log" in tables:
            cur.execute("""
                INSERT OR IGNORE INTO main.window_title_log (date, exe_name, window_title, duration_seconds, last_seen)
                SELECT date, exe_name, window_title, duration_seconds, last_seen
                FROM imp.window_title_log;
            """)

        if "app_overrides" in tables:
            cur.execute("""
                INSERT OR IGNORE INTO main.app_overrides (exe_lower, custom_name, custom_category_id, updated_at)
                SELECT exe_lower, custom_name, custom_category_id, updated_at
                FROM imp.app_overrides;
            """)

        if "app_limits" in tables:
            cur.execute("""
                INSERT OR IGNORE INTO main.app_limits (exe_lower, daily_limit_minutes, updated_at)
                SELECT exe_lower, daily_limit_minutes, updated_at
                FROM imp.app_limits;
            """)

        if "category_limits" in tables:
            cur.execute("""
                INSERT OR IGNORE INTO main.category_limits (category_id, daily_limit_minutes, updated_at)
                SELECT category_id, daily_limit_minutes, updated_at
                FROM imp.category_limits;
            """)

        if "focus_sessions" in tables:
            cur.execute("""
                INSERT INTO main.focus_sessions (date, started_at, ended_at, planned_minutes, actual_minutes, completed, label, blocked_categories)
                SELECT s.date, s.started_at, s.ended_at, s.planned_minutes, s.actual_minutes, s.completed, s.label, s.blocked_categories
                FROM imp.focus_sessions s
                WHERE NOT EXISTS (
                    SELECT 1 FROM main.focus_sessions m
                    WHERE m.date = s.date AND m.started_at = s.started_at
                );
            """)

        conn.commit()
    except Exception as exc:
        conn.rollback()
        conn.close()
        return {"status": "error", "message": f"Ошибка импорта: {exc}"}
    finally:
        try:
            cur.execute("DETACH DATABASE imp;")
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

    invalidate_overrides_cache()
    return {
        "status": "ok",
        "imported_activity": imported_activity,
        "imported_sessions": imported_sessions,
        "imported_rows": imported_activity + imported_sessions,
    }


# ========================================================
# Weekly Digest ("Итоги недели")
# ========================================================
def _week_summary_stats(cur, start_str: str, end_str: str) -> dict:
    cur.execute("""
        SELECT
            date,
            MAX(exe_name) as exe_name,
            MAX(app_name) as app_name,
            MAX(category_id) as category_id,
            SUM(duration_seconds) as sec
        FROM activity_log
        WHERE date >= ? AND date <= ? AND is_idle = 0
          AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY date, LOWER(exe_name)
    """, (start_str, end_str))
    rows = cur.fetchall()

    total_sec = 0
    prod_sec = 0
    games_sec = 0
    day_totals: dict[str, dict] = {}
    app_totals: dict[str, int] = {}
    app_names: dict[str, str] = {}

    for r in rows:
        sec = int(r["sec"] or 0)
        d_str = r["date"]
        name, cat_id, _ = _resolve_app_meta(r["exe_name"], r["app_name"], r["category_id"])
        total_sec += sec
        if cat_id in ("development", "productivity"):
            prod_sec += sec
        elif cat_id in ("games", "entertainment"):
            games_sec += sec

        if d_str not in day_totals:
            day_totals[d_str] = {"total": 0, "prod": 0}
        day_totals[d_str]["total"] += sec
        if cat_id in ("development", "productivity"):
            day_totals[d_str]["prod"] += sec

        ex = r["exe_name"].lower()
        app_totals[ex] = app_totals.get(ex, 0) + sec
        app_names[ex] = name

    best_focus_day = {"date": "", "focus_pct": 0, "seconds": 0}
    for d_str, vals in day_totals.items():
        if vals["total"] >= 600:
            pct = round((vals["prod"] / vals["total"]) * 100)
            if pct > best_focus_day["focus_pct"] or (pct == best_focus_day["focus_pct"] and vals["total"] > best_focus_day["seconds"]):
                best_focus_day = {"date": d_str, "focus_pct": pct, "seconds": vals["total"]}

    top_app = {"name": "", "seconds": 0}
    if app_totals:
        top_ex = max(app_totals.items(), key=lambda x: x[1])[0]
        top_app = {"name": app_names.get(top_ex, top_ex), "seconds": app_totals[top_ex]}

    return {
        "total_seconds": total_sec,
        "productive_seconds": prod_sec,
        "games_seconds": games_sec,
        "best_focus_day": best_focus_day,
        "top_app": top_app,
    }


def get_weekly_digest(target_date_str: str = "") -> dict:
    """Return comparison of current Mon-Sun week against previous week."""
    dt = datetime.strptime(target_date_str, "%Y-%m-%d").date() if target_date_str else date.today()
    monday = dt - timedelta(days=dt.weekday())
    sunday = monday + timedelta(days=6)
    prev_monday = monday - timedelta(days=7)
    prev_sunday = monday - timedelta(days=1)

    w_start, w_end = monday.strftime("%Y-%m-%d"), sunday.strftime("%Y-%m-%d")
    pw_start, pw_end = prev_monday.strftime("%Y-%m-%d"), prev_sunday.strftime("%Y-%m-%d")

    conn = get_connection()
    cur = conn.cursor()
    curr = _week_summary_stats(cur, w_start, w_end)
    prev = _week_summary_stats(cur, pw_start, pw_end)

    focus_cnt = 0
    focus_mins = 0
    try:
        cur.execute(
            "SELECT COUNT(*) as cnt, COALESCE(SUM(actual_minutes), 0) as mins FROM focus_sessions WHERE date >= ? AND date <= ? AND completed = 1",
            (w_start, w_end),
        )
        fr = cur.fetchone()
        focus_cnt = int(fr["cnt"] or 0)
        focus_mins = int(fr["mins"] or 0)
    except Exception:
        pass
    conn.close()

    def _pct_delta(now_v: int, old_v: int) -> int:
        if old_v <= 0:
            return 100 if now_v > 0 else 0
        return round(((now_v - old_v) / old_v) * 100)

    diff_seconds = curr["total_seconds"] - prev["total_seconds"]
    diff_percent = _pct_delta(curr["total_seconds"], prev["total_seconds"])
    prod_diff_pct = _pct_delta(curr["productive_seconds"], prev["productive_seconds"])
    games_diff_pct = _pct_delta(curr["games_seconds"], prev["games_seconds"])

    sites = get_top_sites(w_start, "week")
    top_site = {"name": sites[0]["name"], "seconds": sites[0]["seconds"]} if sites else {"name": "", "seconds": 0}

    summary_lines = []
    if prev["total_seconds"] > 0:
        sign = "больше" if diff_seconds > 0 else "меньше"
        summary_lines.append(
            f"На этой неделе экранного времени на {abs(diff_percent)}% {sign}, чем на прошлой ({_format_duration_human(curr['total_seconds'])})."
        )
    else:
        summary_lines.append(
            f"За текущую неделю учтено {_format_duration_human(curr['total_seconds'])} активной работы."
        )

    if curr["top_app"]["name"]:
        summary_lines.append(
            f"Главное приложение недели — {curr['top_app']['name']} ({_format_duration_human(curr['top_app']['seconds'])})."
        )
    if top_site["name"]:
        summary_lines.append(
            f"Самый посещаемый сайт — {top_site['name']} ({_format_duration_human(top_site['seconds'])})."
        )
    if focus_cnt > 0:
        summary_lines.append(
            f"Проведено {focus_cnt} фокус-сессий суммарно на {focus_mins} мин."
        )

    return {
        "week_start": w_start,
        "week_end": w_end,
        "this_week_seconds": curr["total_seconds"],
        "prev_week_seconds": prev["total_seconds"],
        "diff_seconds": diff_seconds,
        "diff_percent": diff_percent,
        "productive_seconds": curr["productive_seconds"],
        "productive_diff_percent": prod_diff_pct,
        "games_seconds": curr["games_seconds"],
        "games_diff_percent": games_diff_pct,
        "best_focus_day": curr["best_focus_day"],
        "focus_sessions_count": focus_cnt,
        "focus_minutes": focus_mins,
        "top_app": curr["top_app"],
        "top_site": top_site,
        "summary_lines": summary_lines,
    }


# ========================================================
# Friends Privacy & Sanitized Snapshot Export (v4.0)
# ========================================================
def get_privacy_rules() -> dict:
    """Return hidden app exes and hidden site IDs/names."""
    apps_set: set[str] = set()
    sites_set: set[str] = set()
    rows: list[dict] = []
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("SELECT rule_type, target_id, display_label, created_at FROM privacy_rules ORDER BY created_at DESC")
        for r in cur.fetchall():
            rtype = (r["rule_type"] or "").strip().lower()
            tid = (r["target_id"] or "").strip().lower()
            if not tid:
                continue
            if rtype == "app":
                apps_set.add(tid)
            elif rtype == "site":
                sites_set.add(tid)
            rows.append({
                "rule_type": rtype,
                "target_id": tid,
                "display_label": r["display_label"] or tid,
                "created_at": r["created_at"],
            })
        conn.close()
    except Exception:
        pass
    return {"apps": apps_set, "sites": sites_set, "rows": rows}


def set_privacy_rule(rule_type: str, target_id: str, hidden: bool, display_label: str = "") -> dict:
    """Hide or unhide an app (exe_lower) or site (site_id or name) from friends."""
    rtype = (rule_type or "").strip().lower()
    if rtype not in ("app", "site"):
        return {"status": "error", "message": "Неверный тип правила"}
    tid = (target_id or "").strip().lower()
    if not tid:
        return {"status": "error", "message": "Пустой идентификатор"}

    label = (display_label or tid).strip()[:80]
    conn = get_connection()
    cur = conn.cursor()
    if hidden:
        cur.execute("""
            INSERT INTO privacy_rules (rule_type, target_id, display_label, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(rule_type, target_id) DO UPDATE SET
                display_label = CASE WHEN ? != '' THEN ? ELSE display_label END
        """, (rtype, tid, label, datetime.now().isoformat(), label, label))
    else:
        cur.execute("DELETE FROM privacy_rules WHERE rule_type = ? AND target_id = ?", (rtype, tid))
    conn.commit()
    conn.close()
    return {"status": "ok", "rule_type": rtype, "target_id": tid, "hidden": bool(hidden)}


def get_privacy_catalog() -> dict:
    """Return known recent apps and sites annotated with is_hidden for the Privacy Center UI."""
    rules = get_privacy_rules()
    hidden_apps = rules["apps"]
    hidden_sites = rules["sites"]

    cutoff = (date.today() - timedelta(days=30)).strftime("%Y-%m-%d")
    apps_list: list[dict] = []
    seen_apps: set[str] = set()

    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT LOWER(exe_name) AS exe_lower,
               MAX(app_name) AS app_name,
               MAX(category_id) AS category_id,
               SUM(duration_seconds) AS total_sec
        FROM activity_log
        WHERE is_idle = 0 AND date >= ? AND LOWER(exe_name) NOT IN ('lockapp.exe', 'logonui.exe', 'screensaver.exe')
        GROUP BY LOWER(exe_name)
        ORDER BY total_sec DESC
        LIMIT 80
    """, (cutoff,))
    for r in cur.fetchall():
        ex = r["exe_lower"]
        if not ex:
            continue
        seen_apps.add(ex)
        name, cat_id, cat_meta = _resolve_app_meta(ex, r["app_name"] or "", r["category_id"] or "")
        apps_list.append({
            "target_id": ex,
            "name": name,
            "category_name": cat_meta["name"],
            "color": cat_meta["color"],
            "seconds": int(r["total_sec"] or 0),
            "is_hidden": ex in hidden_apps,
        })

    # Also include manually added hidden apps not in last 30 days
    for row in rules["rows"]:
        if row["rule_type"] == "app" and row["target_id"] not in seen_apps:
            apps_list.append({
                "target_id": row["target_id"],
                "name": row["display_label"] or row["target_id"],
                "category_name": "Скрыто вручную",
                "color": "#8E8E93",
                "seconds": 0,
                "is_hidden": True,
            })

    # Sites from last 30 days
    sites_map: dict[str, dict] = {}
    placeholders = ",".join("?" for _ in BROWSER_EXES)
    cur.execute(f"""
        SELECT window_title, SUM(duration_seconds) AS total_sec
        FROM window_title_log
        WHERE date >= ? AND LOWER(exe_name) IN ({placeholders})
        GROUP BY window_title
    """, [cutoff] + list(BROWSER_EXES))
    for r in cur.fetchall():
        sec = int(r["total_sec"] or 0)
        if sec <= 0:
            continue
        info = extract_site_info(r["window_title"] or "")
        if not info:
            continue
        sid = info["id"].lower()
        name_lower = info["name"].lower()
        if sid not in sites_map:
            sites_map[sid] = {
                "target_id": sid,
                "name": info["name"],
                "color": info["color"],
                "seconds": 0,
                "is_hidden": (sid in hidden_sites) or (name_lower in hidden_sites),
            }
        sites_map[sid]["seconds"] += sec

    conn.close()

    for row in rules["rows"]:
        if row["rule_type"] == "site" and row["target_id"] not in sites_map:
            # Avoid duplicate if matched by display name
            already = any(s["name"].lower() == row["target_id"] for s in sites_map.values())
            if not already:
                sites_map[row["target_id"]] = {
                    "target_id": row["target_id"],
                    "name": row["display_label"] or row["target_id"],
                    "color": "#8E8E93",
                    "seconds": 0,
                    "is_hidden": True,
                }

    sites_list = sorted(sites_map.values(), key=lambda x: (-int(x["is_hidden"]), -x["seconds"]))

    return {
        "apps": apps_list,
        "sites": sites_list,
        "hide_from_total": get_setting("friend_hide_from_total", "0") == "1",
    }


def _site_is_hidden(site_item: dict, hidden_sites: set[str]) -> bool:
    sid = (site_item.get("id") or "").strip().lower()
    sname = (site_item.get("name") or "").strip().lower()
    if sid in hidden_sites or sname in hidden_sites:
        return True
    for rule in hidden_sites:
        if rule and (rule in sname or rule in sid):
            return True
    return False


def build_sanitized_friend_snapshot(live_status: dict | None = None) -> dict:
    """Build a privacy-filtered snapshot safe to upload for friends."""
    today_str = date.today().strftime("%Y-%m-%d")
    rules = get_privacy_rules()
    hidden_apps = rules["apps"]
    hidden_sites = rules["sites"]

    invisible = get_setting("friend_invisible_mode", "0") == "1"
    show_live_app = get_setting("friend_show_live_app", "1") == "1"
    subtract_hidden = get_setting("friend_hide_from_total", "0") == "1"

    day_m = get_day_metrics(today_str)
    week_m = get_week_metrics(today_str)
    analytics_m = get_analytics_overview()

    # Filter today's apps
    hidden_today_sec = 0
    filtered_apps = []
    for app_item in day_m.get("apps", []):
        ex = (app_item.get("exe") or "").lower()
        if ex in hidden_apps:
            hidden_today_sec += int(app_item.get("seconds") or 0)
            continue
        filtered_apps.append({
            "name": app_item.get("name") or ex,
            "color": app_item.get("color") or app_item.get("category_color") or "#007AFF",
            "seconds": int(app_item.get("seconds") or 0),
        })

    # If subtract_hidden is enabled, subtract hidden apps' week time as well
    hidden_week_sec = 0
    if subtract_hidden and hidden_apps:
        for app_item in week_m.get("apps", []):
            ex = (app_item.get("exe") or "").lower()
            if ex in hidden_apps:
                hidden_week_sec += int(app_item.get("seconds") or 0)

    # Filter today's sites (and exclude browser sites matched by hidden rules)
    filtered_sites = []
    for s_item in day_m.get("top_sites", []):
        if _site_is_hidden(s_item, hidden_sites):
            continue
        filtered_sites.append({
            "name": s_item.get("name") or "",
            "color": s_item.get("color") or "#007AFF",
            "seconds": int(s_item.get("seconds") or 0),
        })

    today_total = max(0, int(day_m.get("total_active_seconds") or 0) - (hidden_today_sec if subtract_hidden else 0))
    week_total = max(0, int(week_m.get("total_active_seconds") or 0) - (hidden_week_sec if subtract_hidden else 0))

    categories_out = [
        {
            "name": c.get("name") or "",
            "color": c.get("color") or "#8E8E93",
            "seconds": int(c.get("seconds") or 0),
        }
        for c in day_m.get("categories", [])[:8]
    ]

    week_days_out = [
        {
            "label": d.get("day_short") or d.get("label") or (d.get("date", "")[-2:]),
            "date": d.get("date") or "",
            "seconds": int(d.get("active_seconds") or d.get("seconds") or 0),
        }
        for d in week_m.get("days", [])[:7]
    ]

    # Determine live status + live app (strictly filtered!)
    live_state_str = "offline"
    live_app_str = ""
    if not invisible:
        st = live_status or {}
        if st.get("focus_active"):
            live_state_str = "focus"
        elif st.get("is_paused"):
            live_state_str = "paused"
        elif st.get("is_idle"):
            live_state_str = "idle"
        else:
            live_state_str = "active"

        if show_live_app:
            active_exe = (st.get("active_app") or "").lower()
            if active_exe and active_exe not in hidden_apps:
                live_app_str = (st.get("active_name") or active_exe)[:48]

    return {
        "today_date": today_str,
        "today_total_seconds": today_total,
        "week_total_seconds": week_total,
        "focus_score": int(analytics_m.get("focus_score") or 0),
        "streak_days": int(analytics_m.get("current_streak_days") or 0),
        "live_status": live_state_str,
        "live_app_name": live_app_str,
        "top_apps": filtered_apps[:10],
        "top_sites": filtered_sites[:8],
        "categories": categories_out,
        "week_days": week_days_out,
    }


# ========================================================
# Eye Care & Rest Mini-Games Progress (v4.4)
# ========================================================
def save_eye_session(mode: str, duration_seconds: int, score: int = 0, completed: bool = True) -> dict:
    """Persist a completed or stopped eye-care exercise / mini-game session."""
    clean_mode = (mode or "full").strip()[:32]
    dur = max(1, int(duration_seconds or 0))
    pts = max(0, int(score or 0))
    comp = 1 if completed else 0
    today_str = date.today().strftime("%Y-%m-%d")
    now_iso = datetime.now().isoformat()

    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO eye_exercise_sessions (date, mode, duration_seconds, score, completed, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (today_str, clean_mode, dur, pts, comp, now_iso))
    conn.commit()
    conn.close()
    return {"status": "ok", "stats": get_eye_stats()}


def get_eye_stats() -> dict:
    """Return today's eye-care count/duration, streak days, best score, and recent sessions."""
    today_str = date.today().strftime("%Y-%m-%d")
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT COUNT(*) AS cnt, COALESCE(SUM(duration_seconds), 0) AS sec
        FROM eye_exercise_sessions
        WHERE date = ? AND completed = 1
    """, (today_str,))
    t_row = cur.fetchone()
    today_count = int(t_row["cnt"] or 0) if t_row else 0
    today_seconds = int(t_row["sec"] or 0) if t_row else 0

    cur.execute("""
        SELECT COUNT(*) AS cnt, COALESCE(MAX(score), 0) AS best
        FROM eye_exercise_sessions
        WHERE completed = 1
    """)
    a_row = cur.fetchone()
    total_sessions = int(a_row["cnt"] or 0) if a_row else 0
    best_score = int(a_row["best"] or 0) if a_row else 0

    cur.execute("""
        SELECT DISTINCT date FROM eye_exercise_sessions
        WHERE completed = 1
        ORDER BY date DESC
    """)
    date_rows = [r["date"] for r in cur.fetchall()]
    streak_days = 0
    if date_rows:
        date_set = set(date_rows)
        cursor_d = date.today()
        if cursor_d.strftime("%Y-%m-%d") not in date_set:
            cursor_d = cursor_d - timedelta(days=1)
        while cursor_d.strftime("%Y-%m-%d") in date_set:
            streak_days += 1
            cursor_d = cursor_d - timedelta(days=1)

    cur.execute("""
        SELECT date, mode, duration_seconds, score, created_at
        FROM eye_exercise_sessions
        WHERE completed = 1
        ORDER BY id DESC
        LIMIT 8
    """)
    recent = [
        {
            "date": r["date"],
            "mode": r["mode"],
            "duration_seconds": int(r["duration_seconds"] or 0),
            "score": int(r["score"] or 0),
            "created_at": r["created_at"],
        }
        for r in cur.fetchall()
    ]
    conn.close()

    return {
        "today_count": today_count,
        "today_seconds": today_seconds,
        "total_sessions": total_sessions,
        "best_score": best_score,
        "streak_days": streak_days,
        "recent": recent,
    }
