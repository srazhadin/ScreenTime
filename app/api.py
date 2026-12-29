"""
JS API exposed to pywebview frontend for Screen Time.
Highly optimized with in-memory caching for 0ms UI latency.
All private properties prefixed with '_' to prevent pywebview from
recursively introspecting complex .NET/WinForms COM objects.
"""

import os
import subprocess
import time
from datetime import datetime, date
from app.database import (
    get_day_metrics,
    get_week_metrics,
    get_app_details,
    get_day_timeline,
    get_analytics_overview,
    get_today_usage_map,
    get_today_category_usage_map,
    get_focus_history,
    get_restrictions_overview,
    get_downtime_config,
    save_downtime_config,
    is_time_in_downtime,
    get_daily_report_text,
    get_weekly_digest,
    get_app_limits_full,
    get_category_limits_full,
    get_security_status,
    verify_pin,
    set_pin_code,
    set_strict_mode,
    backup_database_file,
    merge_database_file,
    get_privacy_rules,
    set_privacy_rule,
    get_privacy_catalog,
    build_sanitized_friend_snapshot,
    save_eye_session,
    get_eye_stats,
    set_app_limit,
    set_category_limit,
    set_app_override,
    export_history_csv,
    invalidate_overrides_cache,
    get_setting,
    set_setting,
    get_connection,
)
from app.blocker import is_protected_exe, sync_all_blocks, unblock_all_managed_apps
from app.categories import CATEGORIES
from app.autostart import is_autostart_enabled, set_autostart
from app.icon_extractor import get_app_icon_data_url
from app.paths import get_data_dir
from app.window_effects import (
    apply_win11_window_style,
    begin_native_drag,
    begin_native_resize,
    toggle_window_maximize,
    set_window_topmost,
    set_window_mini_mode,
)

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ScreenTimeApi:
    def __init__(self, tracker, window_holder, notifier=None, friends_sync=None, updater=None, on_close_callback=None):
        self._tracker = tracker
        self._window_holder = window_holder
        self._notifier = notifier
        self._friends_sync = friends_sync
        self._updater = updater
        self._on_close_callback = on_close_callback
        self._window_state = {
            "maximized": False,
            "on_top": False,
            "mini_mode": False,
            "theme": get_setting("theme", "dark"),
        }
        self._day_cache = {}       # date_str -> (timestamp, data)
        self._week_cache = {}      # date_str -> (timestamp, data)
        self._detail_cache = {}    # (exe_lower, period, date_str) -> (timestamp, data)
        self._timeline_cache = {}  # date_str -> (timestamp, data)
        self._analytics_cache = None  # (timestamp, data)

    def _get_window(self):
        return self._window_holder.get("window")

    def _focus_cats(self) -> set[str]:
        fn = getattr(self._tracker, "_active_focus_categories", None)
        return fn() if callable(fn) else set()

    def _invalidate_all_caches(self):
        self._day_cache.clear()
        self._week_cache.clear()
        self._detail_cache.clear()
        self._timeline_cache.clear()
        self._analytics_cache = None

    def _check_restriction_guard(self, is_weakening: bool, pin: str = "") -> dict | None:
        if not is_weakening:
            return None
        sec = get_security_status()
        if sec["strict_mode"]:
            return {"status": "locked", "message": "Включён строгий режим — ослабление ограничений заблокировано"}
        if sec["pin_enabled"]:
            if not pin or not verify_pin(pin):
                return {"status": "pin_required", "message": "Введите PIN-код для изменения ограничения"}
        return None

    def get_day_data(self, date_str: str = "") -> dict:
        if not date_str:
            date_str = date.today().strftime("%Y-%m-%d")

        now = time.time()
        if date_str in self._day_cache:
            ts, cached_data = self._day_cache[date_str]
            if now - ts < 2.0:
                return cached_data

        if date_str == date.today().strftime("%Y-%m-%d"):
            self._tracker._flush_buffer()

        metrics = get_day_metrics(date_str)

        # Attach app icons only for top 6 apps to keep response instantaneous
        apps = metrics.get("apps", [])
        for idx, app in enumerate(apps):
            if idx < 6:
                app["icon"] = get_app_icon_data_url("", app["exe"])
            else:
                app["icon"] = None

        self._day_cache[date_str] = (now, metrics)
        return metrics

    def get_week_data(self, date_str: str = "") -> dict:
        if not date_str:
            date_str = date.today().strftime("%Y-%m-%d")

        now = time.time()
        if date_str in self._week_cache:
            ts, cached_data = self._week_cache[date_str]
            if now - ts < 2.0:
                return cached_data

        if date_str == date.today().strftime("%Y-%m-%d"):
            self._tracker._flush_buffer()

        metrics = get_week_metrics(date_str)

        apps = metrics.get("apps", [])
        for idx, app in enumerate(apps):
            if idx < 6:
                app["icon"] = get_app_icon_data_url("", app["exe"])
            else:
                app["icon"] = None

        self._week_cache[date_str] = (now, metrics)
        return metrics

    def get_app_details(self, exe_name: str, period: str = "day", date_str: str = "") -> dict:
        if not date_str:
            date_str = date.today().strftime("%Y-%m-%d")
        period = period if period in ("day", "week", "all") else "day"

        now = time.time()
        key = ((exe_name or "").lower().strip(), period, date_str)
        if key in self._detail_cache:
            ts, cached_data = self._detail_cache[key]
            if now - ts < 2.0:
                return cached_data

        if date_str == date.today().strftime("%Y-%m-%d") or period == "all":
            self._tracker._flush_buffer()

        details = get_app_details(exe_name, period, date_str)
        details["icon"] = get_app_icon_data_url("", details.get("exe", exe_name))
        details["is_hidden_from_friends"] = (details.get("exe", exe_name) or "").lower() in get_privacy_rules()["apps"]

        self._detail_cache[key] = (now, details)
        return details

    def get_day_timeline(self, date_str: str = "") -> dict:
        if not date_str:
            date_str = date.today().strftime("%Y-%m-%d")

        now = time.time()
        if date_str in self._timeline_cache:
            ts, cached_data = self._timeline_cache[date_str]
            if now - ts < 2.0:
                return cached_data

        if date_str == date.today().strftime("%Y-%m-%d"):
            self._tracker._flush_buffer()

        timeline = get_day_timeline(date_str)
        for item in timeline.get("items", []):
            item["icon"] = get_app_icon_data_url("", item["exe"])

        self._timeline_cache[date_str] = (now, timeline)
        return timeline

    def get_analytics(self) -> dict:
        now = time.time()
        if self._analytics_cache is not None:
            ts, cached_data = self._analytics_cache
            if now - ts < 5.0:
                return cached_data

        self._tracker._flush_buffer()
        data = get_analytics_overview()

        for app in data.get("top_apps", []):
            app["icon"] = get_app_icon_data_url("", app["exe"])
        for lim in data.get("active_limits", []):
            lim["icon"] = get_app_icon_data_url("", lim["exe"])

        self._analytics_cache = (now, data)
        return data

    def set_app_limit(
        self,
        exe_name: str,
        daily_limit_minutes: int,
        weekend_limit_minutes: int | None = None,
        pin: str = "",
    ) -> dict:
        mins = max(0, int(daily_limit_minutes or 0))
        if mins > 0 and is_protected_exe(exe_name):
            return {"status": "error", "message": "Системный процесс защищён от блокировки"}

        exe_lower = os.path.basename((exe_name or "").strip()).lower()
        today_str = date.today().strftime("%Y-%m-%d")
        old_info = get_app_limits_full().get(exe_lower, {"weekday": 0, "weekend": 0})
        old_wkday = old_info["weekday"]
        old_wknd = old_info["weekend"]
        used_sec = get_today_usage_map(today_str).get(exe_lower, 0)
        currently_exceeded = old_wkday > 0 and used_sec >= old_wkday * 60
        is_weakening = (
            (old_wkday > 0 and (mins == 0 or mins > old_wkday))
            or (weekend_limit_minutes is not None and (weekend_limit_minutes == -1 or (old_wknd > 0 and weekend_limit_minutes > old_wknd)))
            or currently_exceeded
        )
        if currently_exceeded or (old_wkday > 0 and mins < old_wkday and mins == 0):
            guard = self._check_restriction_guard(is_weakening, pin)
            if guard:
                return guard
        elif is_weakening and (get_security_status()["pin_enabled"] or get_security_status()["strict_mode"]):
            # If user tries to remove/raise an active limit while protected
            guard = self._check_restriction_guard(True, pin)
            if guard:
                return guard

        set_app_limit(exe_name, mins, weekend_limit_minutes=weekend_limit_minutes)
        self._tracker._flush_buffer()
        self._tracker.clear_limit_notifications_for(exe_name)

        blocked_set = sync_all_blocks(
            today_str,
            on_blocked_event=self._tracker._on_app_blocked,
            focus_blocked_categories=self._focus_cats(),
        )
        self._invalidate_all_caches()
        return {
            "status": "ok",
            "daily_limit_minutes": mins,
            "is_blocked": exe_lower in blocked_set,
        }

    def extend_app_limit_today(self, exe_name: str, extra_minutes: int = 15, pin: str = "") -> dict:
        exe_lower = os.path.basename((exe_name or "").strip()).lower()
        if not exe_lower:
            return {"status": "error", "message": "Invalid exe"}
        if is_protected_exe(exe_lower):
            return {"status": "error", "message": "Системный процесс защищён от блокировки"}

        guard = self._check_restriction_guard(True, pin)
        if guard:
            return guard

        self._tracker._flush_buffer()
        today_str = date.today().strftime("%Y-%m-%d")
        today_sec = get_today_usage_map(today_str).get(exe_lower, 0)
        new_limit = (today_sec // 60) + max(1, int(extra_minutes or 15)) + 1
        return self.set_app_limit(exe_lower, new_limit, pin=pin)

    def test_notification(self) -> dict:
        if self._notifier:
            self._notifier.show_warning(
                "Проверка уведомлений",
                "Уведомления Screen Time работают! Предупреждения о лимитах и перерывах будут появляться поверх всех окон."
            )
        else:
            self._tracker._send_notification(
                "Проверка уведомлений",
                "Уведомления Screen Time активны."
            )
        return {"status": "ok"}

    def set_app_override(self, exe_name: str, custom_name: str = "", custom_category_id: str = "") -> dict:
        set_app_override(exe_name, custom_name, custom_category_id)
        invalidate_overrides_cache()
        try:
            sync_all_blocks(
                date.today().strftime("%Y-%m-%d"),
                on_blocked_event=self._tracker._on_app_blocked,
                focus_blocked_categories=self._focus_cats(),
            )
        except Exception:
            pass
        self._invalidate_all_caches()
        return {"status": "ok"}

    # --- Focus / Pomodoro API ---
    def start_focus_session(
        self,
        minutes: int = 25,
        label: str = "",
        blocked_categories: list | None = None,
        mode: str = "work",
    ) -> dict:
        status = self._tracker.start_focus_session(
            minutes=minutes,
            label=label,
            blocked_categories=blocked_categories,
            mode=mode,
        )
        self._invalidate_all_caches()
        return status

    def toggle_pause_focus(self) -> dict:
        return self._tracker.toggle_pause_focus()

    def stop_focus_session(self, pin: str = "") -> dict:
        if self._focus_cats():
            guard = self._check_restriction_guard(True, pin)
            if guard:
                return guard
        status = self._tracker.stop_focus_session(completed=False)
        self._invalidate_all_caches()
        return status

    def get_focus_data(self) -> dict:
        return {
            "status": self._tracker.get_focus_status(),
            "history": get_focus_history(20),
        }

    # --- Restrictions, Category Limits & Downtime API ---
    def get_restrictions(self) -> dict:
        self._tracker._flush_buffer()
        today_str = date.today().strftime("%Y-%m-%d")
        data = get_restrictions_overview(today_str, focus_blocked_categories=self._focus_cats())
        for item in data.get("app_limits", []):
            item["icon"] = get_app_icon_data_url("", item["exe"])
        return data

    def set_category_limit(self, category_id: str, daily_limit_minutes: int, pin: str = "") -> dict:
        cat = (category_id or "").strip()
        if cat not in CATEGORIES or cat == "system":
            return {"status": "error", "message": "Категория недоступна для ограничения"}
        mins = max(0, int(daily_limit_minutes or 0))
        old_lim = get_category_limits_full().get(cat, {"weekday": 0}).get("weekday", 0)
        is_weakening = old_lim > 0 and (mins == 0 or mins > old_lim)
        guard = self._check_restriction_guard(is_weakening, pin)
        if guard:
            return guard

        set_category_limit(cat, mins)
        self._tracker._flush_buffer()
        clear_fn = getattr(self._tracker, "clear_category_limit_notifications_for", None)
        if callable(clear_fn):
            clear_fn(cat)
        today_str = date.today().strftime("%Y-%m-%d")
        sync_all_blocks(
            today_str,
            on_blocked_event=self._tracker._on_app_blocked,
            focus_blocked_categories=self._focus_cats(),
        )
        self._invalidate_all_caches()
        return {"status": "ok", "daily_limit_minutes": mins}

    def get_downtime_config(self) -> dict:
        return get_downtime_config()

    def save_downtime_config(self, cfg: dict, pin: str = "") -> dict:
        old_cfg = get_downtime_config()
        new_cfg = cfg or {}
        if is_time_in_downtime(old_cfg):
            old_cats = set(old_cfg.get("categories") or [])
            new_cats = set(new_cfg.get("categories") or [])
            is_weakening = (not bool(new_cfg.get("enabled", False))) or (not old_cats.issubset(new_cats))
            guard = self._check_restriction_guard(is_weakening, pin)
            if guard:
                return guard

        saved = save_downtime_config(new_cfg)
        self._tracker._flush_buffer()
        today_str = date.today().strftime("%Y-%m-%d")
        sync_all_blocks(
            today_str,
            on_blocked_event=self._tracker._on_app_blocked,
            focus_blocked_categories=self._focus_cats(),
        )
        self._invalidate_all_caches()
        return saved

    # --- Security (PIN & Strict Mode) ---
    def get_security_status(self) -> dict:
        return get_security_status()

    def set_pin_code(self, new_pin: str, current_pin: str = "") -> dict:
        return set_pin_code(new_pin, current_pin)

    def verify_pin_code(self, pin: str) -> dict:
        return {"valid": bool(verify_pin(pin))}

    def set_strict_mode(self, enabled: bool, pin: str = "") -> dict:
        return set_strict_mode(enabled, pin)

    # --- Backup / Import & Weekly Digest ---
    def backup_database(self) -> dict:
        try:
            self._tracker._flush_buffer()
            out_dir = os.path.join(get_data_dir(), "backups")
            fname = f"ScreenTime_Backup_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.db"
            out_path = os.path.join(out_dir, fname)
            res = backup_database_file(out_path)
            if os.path.exists(out_path):
                try:
                    subprocess.Popen(["explorer", "/select,", out_path])
                except Exception:
                    pass
            return res
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def import_database(self) -> dict:
        w = self._get_window()
        if not w:
            return {"status": "error", "message": "Окно недоступно"}
        try:
            import webview
            files = w.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=("SQLite Database (*.db)", "All files (*.*)"),
            )
            if not files:
                return {"status": "cancelled"}
            src_path = files[0] if isinstance(files, (list, tuple)) else str(files)
            res = merge_database_file(src_path)
            if res.get("status") == "ok":
                self._invalidate_all_caches()
            return res
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def get_weekly_digest(self) -> dict:
        self._tracker._flush_buffer()
        return get_weekly_digest()

    def get_daily_report_text(self, date_str: str = "") -> dict:
        if not date_str:
            date_str = date.today().strftime("%Y-%m-%d")
        if date_str == date.today().strftime("%Y-%m-%d"):
            self._tracker._flush_buffer()
        return {"status": "ok", "text": get_daily_report_text(date_str)}

    # --- Custom Frameless Window Controls ---
    def start_window_drag(self):
        begin_native_drag(self._get_window(), self._window_state)

    def start_window_resize(self, edge: str):
        begin_native_resize(self._get_window(), edge, self._window_state)

    def toggle_maximize(self) -> dict:
        theme = self._window_state.get("theme", get_setting("theme", "dark"))
        maximized = toggle_window_maximize(self._get_window(), self._window_state, theme=theme)
        return {"maximized": bool(maximized)}

    def toggle_always_on_top(self) -> dict:
        target = not bool(self._window_state.get("on_top", False))
        on_top = set_window_topmost(self._get_window(), target, self._window_state)
        return {"on_top": bool(on_top)}

    def toggle_mini_mode(self, enable: bool | None = None) -> dict:
        target = (not bool(self._window_state.get("mini_mode", False))) if enable is None else bool(enable)
        theme = self._window_state.get("theme", get_setting("theme", "dark"))
        mini = set_window_mini_mode(self._get_window(), self._window_state, target, theme=theme)
        return {
            "mini_mode": bool(mini),
            "on_top": bool(self._window_state.get("on_top", False)),
            "maximized": bool(self._window_state.get("maximized", False)),
        }

    def close_window(self) -> dict:
        w = self._get_window()
        if get_setting("close_to_tray", "1") == "1":
            if w:
                w.hide()
            return {"action": "hidden"}
        if callable(self._on_close_callback):
            self._on_close_callback()
        elif w:
            w.destroy()
        return {"action": "closed"}

    def get_window_state(self) -> dict:
        return {
            "maximized": bool(self._window_state.get("maximized", False)),
            "on_top": bool(self._window_state.get("on_top", False)),
            "mini_mode": bool(self._window_state.get("mini_mode", False)),
        }

    def export_csv(self, open_folder: bool = True) -> dict:
        try:
            self._tracker._flush_buffer()
            out_dir = os.path.join(get_data_dir(), "exports")
            fname = f"screentime_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.csv"
            out_path = os.path.join(out_dir, fname)
            res = export_history_csv(out_path)
            if open_folder and os.path.exists(out_path):
                try:
                    subprocess.Popen(["explorer", "/select,", out_path])
                except Exception:
                    pass
            return res
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def get_live_status(self) -> dict:
        return self._tracker.get_live_status()

    def get_categories(self) -> dict:
        return CATEGORIES

    def get_settings(self) -> dict:
        return {
            "idle_timeout_seconds": self._tracker.idle_threshold,
            "autostart": is_autostart_enabled(),
            "close_to_tray": get_setting("close_to_tray", "1") == "1",
            "theme": get_setting("theme", "dark"),
            "is_paused": self._tracker.is_paused,
            "break_reminder_minutes": self._tracker.break_reminder_minutes,
            "daily_goal_minutes": self._tracker.daily_goal_minutes,
            "smart_afk_audio": getattr(self._tracker, "smart_afk_audio", True),
            "smart_afk_apps": ", ".join(sorted(getattr(self._tracker, "smart_afk_apps", set()))),
            "auto_check_updates": get_setting("auto_check_updates", "1") == "1",
        }

    def save_settings(self, new_settings: dict) -> dict:
        if "idle_timeout_seconds" in new_settings:
            val = int(new_settings["idle_timeout_seconds"])
            self._tracker.set_idle_threshold(val)

        if "smart_afk_audio" in new_settings or "smart_afk_apps" in new_settings:
            audio_en = bool(new_settings.get("smart_afk_audio", getattr(self._tracker, "smart_afk_audio", True)))
            apps_str = str(
                new_settings.get(
                    "smart_afk_apps",
                    ",".join(sorted(getattr(self._tracker, "smart_afk_apps", set()))),
                )
            )
            set_fn = getattr(self._tracker, "set_smart_afk", None)
            if callable(set_fn):
                set_fn(audio_en, apps_str)

        if "autostart" in new_settings:
            enabled = bool(new_settings["autostart"])
            set_autostart(enabled)
            set_setting("autostart", "1" if enabled else "0")

        if "close_to_tray" in new_settings:
            set_setting("close_to_tray", "1" if new_settings["close_to_tray"] else "0")

        if "theme" in new_settings:
            theme_val = str(new_settings["theme"] or "dark")
            set_setting("theme", theme_val)
            self._window_state["theme"] = theme_val
            apply_win11_window_style(
                self._get_window(),
                theme=theme_val,
                maximized=bool(self._window_state.get("maximized", False)),
            )

        if "is_paused" in new_settings:
            self._tracker.set_pause(bool(new_settings["is_paused"]))

        if "break_reminder_minutes" in new_settings:
            self._tracker.set_break_reminder(int(new_settings["break_reminder_minutes"]))

        if "daily_goal_minutes" in new_settings:
            self._tracker.set_daily_goal(int(new_settings["daily_goal_minutes"]))

        if "auto_check_updates" in new_settings:
            set_setting("auto_check_updates", "1" if new_settings["auto_check_updates"] else "0")

        self._invalidate_all_caches()
        return {"status": "ok"}

    def hide_to_tray(self):
        w = self._get_window()
        if w:
            w.hide()

    def minimize_window(self):
        w = self._get_window()
        if w:
            w.minimize()

    def clear_all_data(self) -> dict:
        try:
            unblock_all_managed_apps()
            conn = get_connection()
            cur = conn.cursor()
            cur.execute("DELETE FROM activity_log;")
            cur.execute("DELETE FROM app_sessions;")
            cur.execute("DELETE FROM window_title_log;")
            cur.execute("DELETE FROM blocked_apps;")
            cur.execute("DELETE FROM focus_sessions;")
            conn.commit()
            conn.close()
            self._tracker.reset_state()
            self._invalidate_all_caches()
            return {"status": "ok"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    # ========================================================
    # Friends, Privacy & Cloud Sync (v4.0)
    # ========================================================
    def get_friends_dashboard(self, force_sync: bool = False) -> dict:
        if self._friends_sync:
            return self._friends_sync.get_dashboard(force_sync=bool(force_sync))
        return {
            "status": "offline",
            "online": False,
            "last_sync_ts": 0,
            "last_error": "Сервис синхронизации не запущен",
            "profile": {
                "friend_id": get_setting("friend_id", ""),
                "display_name": get_setting("friend_display_name", "Пользователь") or "Пользователь",
                "avatar": get_setting("friend_avatar", "🚀") or "🚀",
                "status_text": get_setting("friend_status_text", ""),
                "show_live_app": get_setting("friend_show_live_app", "1") == "1",
                "invisible_mode": get_setting("friend_invisible_mode", "0") == "1",
                "hide_from_total": get_setting("friend_hide_from_total", "0") == "1",
                "sync_enabled": get_setting("friend_sync_enabled", "1") == "1",
            },
            "my_snapshot": build_sanitized_friend_snapshot(self._tracker.get_live_status() if self._tracker else None),
            "friends": [],
            "incoming_requests": [],
            "outgoing_requests": [],
            "nudges": [],
        }

    def sync_friends_now(self) -> dict:
        if not self._friends_sync:
            return {"status": "error", "message": "Синхронизация недоступна"}
        return self._friends_sync.sync_now(force_push=True)

    def update_friend_profile(self, cfg: dict) -> dict:
        if not self._friends_sync:
            return {"status": "error", "message": "Синхронизация недоступна"}
        return self._friends_sync.update_profile(cfg or {})

    def send_friend_request(self, target_id: str) -> dict:
        if not self._friends_sync:
            return {"status": "error", "message": "Синхронизация недоступна"}
        return self._friends_sync.send_request(target_id)

    def respond_friend_request(self, requester_id: str, action: str) -> dict:
        if not self._friends_sync:
            return {"status": "error", "message": "Синхронизация недоступна"}
        return self._friends_sync.respond_request(requester_id, action)

    def remove_friend(self, friend_id: str) -> dict:
        if not self._friends_sync:
            return {"status": "error", "message": "Синхронизация недоступна"}
        return self._friends_sync.remove_friend(friend_id)

    def send_friend_nudge(self, to_id: str, emoji: str = "🔥", message: str = "") -> dict:
        if not self._friends_sync:
            return {"status": "error", "message": "Синхронизация недоступна"}
        return self._friends_sync.send_nudge(to_id, emoji, message)

    def get_privacy_catalog(self) -> dict:
        return get_privacy_catalog()

    def toggle_privacy_rule(self, rule_type: str, target_id: str, hidden: bool, display_label: str = "") -> dict:
        res = set_privacy_rule(rule_type, target_id, bool(hidden), display_label)
        self._invalidate_all_caches()
        if res.get("status") == "ok" and self._friends_sync and get_setting("friend_sync_enabled", "1") == "1":
            try:
                self._friends_sync.sync_now(force_push=True)
            except Exception:
                pass
        return res

    def set_friend_privacy_options(self, options: dict) -> dict:
        opts = options or {}
        if "hide_from_total" in opts:
            set_setting("friend_hide_from_total", "1" if opts["hide_from_total"] else "0")
        if "sync_enabled" in opts:
            set_setting("friend_sync_enabled", "1" if opts["sync_enabled"] else "0")
        if self._friends_sync and ("show_live_app" in opts or "invisible_mode" in opts):
            return self._friends_sync.update_profile(opts)
        if self._friends_sync and get_setting("friend_sync_enabled", "1") == "1":
            try:
                self._friends_sync.sync_now(force_push=True)
            except Exception:
                pass
        return {"status": "ok"}

    # ========================================================
    # Automatic OTA Updates (v4.1)
    # ========================================================
    def get_update_status(self) -> dict:
        if self._updater:
            return self._updater.get_status()
        from app.version import APP_VERSION
        return {
            "current_version": APP_VERSION,
            "state": "idle",
            "available_update": None,
            "progress_percent": 0,
            "downloaded_bytes": 0,
            "total_bytes": 0,
            "error": "",
        }

    def check_for_updates(self) -> dict:
        if not self._updater:
            return self.get_update_status()
        return self._updater.check_for_updates(notify_if_new=False)

    def install_available_update(self) -> dict:
        if not self._updater:
            return {"status": "error", "message": "Сервис обновлений недоступен"}
        return self._updater.start_download_and_install()

    # ========================================================
    # Eye Care & Rest Mini-Games (v4.4)
    # ========================================================
    def save_eye_session(self, mode: str, duration_seconds: int, score: int = 0, completed: bool = True) -> dict:
        return save_eye_session(mode, duration_seconds, score, completed)

    def get_eye_stats(self) -> dict:
        return get_eye_stats()
