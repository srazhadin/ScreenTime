"""
Background Screen Time Tracker with User Idle Detection and Process Resolution.
Uses Win32 API (GetLastInputInfo, OpenInputDesktop, QueryFullProcessImageName)
for zero-overhead, highly accurate tracking.
"""

import os
import sys
import time
import threading
import ctypes
from ctypes import wintypes
from datetime import datetime

import psutil
from app.categories import CATEGORIES, get_app_info
from app.icon_extractor import get_app_icon_data_url
from app.audio_detect import is_audio_playing
from app.database import (
    save_activity_batch,
    save_sessions_and_titles,
    get_setting,
    set_setting,
    get_effective_app_limits,
    get_effective_category_limits,
    get_blocked_apps,
    get_downtime_config,
    get_today_category_usage_map,
    get_today_usage_for_limits,
    is_time_in_downtime,
    minutes_until_downtime_start,
    save_focus_session,
    _resolve_app_meta,
)
from app.blocker import sync_all_blocks
from app.rainmeter import sync_rainmeter

# Win32 structures & definitions
class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint),
        ("dwTime", ctypes.c_uint)
    ]

kernel32 = ctypes.windll.kernel32
user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
DESKTOP_READOBJECTS = 0x0001

# Proper 64-bit handle signatures so handles are never truncated and always close cleanly
user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenInputDesktop.restype = wintypes.HDESK
user32.CloseDesktop.argtypes = [wintypes.HDESK]
user32.CloseDesktop.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

# Windows system/lock processes that should NEVER be tracked as user screen time
IGNORED_SYSTEM_PROCESSES = {
    "lockapp.exe",
    "logonui.exe",
    "screensaver.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "searchapp.exe",
    "searchhost.exe",
    "idle.exe",
}


def is_running_as_admin() -> bool:
    try:
        return shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


class ActivityTracker:
    def __init__(self):
        self._running = False
        self._thread = None
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()

        # Configurable idle threshold in seconds (default 60s)
        try:
            self.idle_threshold = int(get_setting("idle_timeout_seconds", "60"))
        except Exception:
            self.idle_threshold = 60

        self.is_paused = (get_setting("pause_tracking", "0") == "1")

        # Current state
        self.current_exe = ""
        self.current_title = ""
        self.current_app_name = ""
        self.current_category = ""
        self.current_icon = None
        self.current_session_seconds = 0
        self.is_idle = False
        self.idle_seconds = 0
        self.smart_afk_active = False
        self.smart_afk_audio = get_setting("smart_afk_audio", "1") == "1"
        raw_afk_apps = get_setting(
            "smart_afk_apps",
            "vlc.exe,mpc-hc64.exe,potplayer64.exe,zoom.exe,discord.exe,teams.exe,ms-teams.exe",
        )
        self.smart_afk_apps = {a.strip().lower() for a in raw_afk_apps.split(",") if a.strip()}
        self.is_admin = is_running_as_admin()

        # Process cache: pid -> (exe_name, exe_path)
        self._pid_cache = {}
        
        # Buffer for batch saving
        self._buffer = []
        self._active_session = None
        self._completed_sessions = []
        self._title_buffer = {}  # (date_str, exe_name, window_title) -> [seconds, last_seen]
        self._last_flush_time = time.time()

        # Wellness, Limits & Notifications
        self._notify_callback = None
        self._blocked_callback = None
        try:
            self.break_reminder_minutes = int(get_setting("break_reminder_minutes", "0") or 0)
        except Exception:
            self.break_reminder_minutes = 0
        try:
            self.daily_goal_minutes = int(get_setting("daily_goal_minutes", "0") or 0)
        except Exception:
            self.daily_goal_minutes = 0
        self.continuous_active_seconds = 0
        self._next_break_alert_at = self.break_reminder_minutes * 60
        self._notified_limits = set()           # (date_str, exe_lower, pct)
        self._notified_category_limits = set()  # (date_str, category_id, pct)
        self._notified_downtime_warn = set()    # (date_str, start_str)
        self._notified_daily_goal = set()       # date_str
        self._last_limit_check_time = 0.0
        self._last_checked_date = datetime.now().strftime("%Y-%m-%d")

        # Focus / Pomodoro & Shield state
        self._focus_lock = threading.Lock()
        self._focus_active = False
        self._focus_paused = False
        self._focus_mode = "work"
        self._focus_label = ""
        self._focus_planned_seconds = 0
        self._focus_remaining_seconds = 0
        self._focus_elapsed_seconds = 0
        self._focus_started_at = ""
        self._focus_blocked_categories: set[str] = set()

        # Lightweight cached live totals (refreshed at most every 5s)
        self._cached_today_date = ""
        self._cached_today_db_seconds = 0
        self._cached_blocked_count = 0
        self._cached_downtime_active = False
        self._cached_today_ts = 0.0

    def set_notify_callback(self, callback):
        self._notify_callback = callback

    def set_blocked_callback(self, callback):
        self._blocked_callback = callback

    def _send_notification(self, title: str, message: str, accent_color: str = "#FF9500"):
        if self._notify_callback:
            try:
                self._notify_callback(title, message, accent_color)
            except TypeError:
                try:
                    self._notify_callback(title, message)
                except Exception:
                    pass
            except Exception:
                pass

    def _on_app_blocked(self, exe_lower: str, app_name: str, limit_min: int, used_sec: int, reason: str = "daily_limit"):
        today_str = datetime.now().strftime("%Y-%m-%d")
        if reason == "daily_limit":
            self._notified_limits.add((today_str, exe_lower, 100))
            self._notified_limits.add((today_str, exe_lower, 80))
        if self._blocked_callback:
            try:
                self._blocked_callback(app_name, exe_lower, limit_min, used_sec, reason)
            except TypeError:
                try:
                    self._blocked_callback(app_name, exe_lower, limit_min, used_sec)
                except Exception:
                    pass
            except Exception:
                pass
        else:
            self._send_notification(
                "Приложение заблокировано",
                f"{app_name}: доступ ограничен правилом Screen Time."
            )

    def _get_unflushed_usage_map(self, date_str: str) -> dict[str, int]:
        extra: dict[str, int] = {}
        with self._lock:
            for r in self._buffer:
                if r.get("date") == date_str and r.get("is_idle", 0) == 0:
                    ex = (r.get("exe_name") or "").lower()
                    if ex:
                        extra[ex] = extra.get(ex, 0) + int(r.get("duration_seconds", 0))
        return extra

    def _active_focus_categories(self) -> set[str]:
        with self._focus_lock:
            if self._focus_active and self._focus_mode == "work":
                return set(self._focus_blocked_categories)
            return set()

    def _trigger_sync_blocks_now(self):
        today_str = datetime.now().strftime("%Y-%m-%d")
        unflushed = self._get_unflushed_usage_map(today_str)
        try:
            blocked = sync_all_blocks(
                today_str,
                on_blocked_event=self._on_app_blocked,
                extra_usage=unflushed,
                focus_blocked_categories=self._active_focus_categories(),
            )
            self._cached_blocked_count = len(blocked)
        except Exception:
            pass

    def get_focus_status(self) -> dict:
        with self._focus_lock:
            return {
                "active": self._focus_active,
                "paused": self._focus_paused,
                "mode": self._focus_mode,
                "label": self._focus_label,
                "planned_seconds": self._focus_planned_seconds,
                "remaining_seconds": self._focus_remaining_seconds,
                "elapsed_seconds": self._focus_elapsed_seconds,
                "blocked_categories": sorted(self._focus_blocked_categories),
            }

    def start_focus_session(
        self,
        minutes: int = 25,
        label: str = "",
        blocked_categories: list[str] | None = None,
        mode: str = "work",
    ) -> dict:
        with self._focus_lock:
            was_active = self._focus_active
        if was_active:
            self.stop_focus_session(completed=False)

        mins = max(1, min(240, int(minutes or 25)))
        clean_mode = "break" if mode == "break" else "work"
        cats = (
            {
                str(c).strip()
                for c in (blocked_categories or [])
                if str(c).strip() in CATEGORIES and str(c).strip() != "system"
            }
            if clean_mode == "work"
            else set()
        )
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._focus_lock:
            self._focus_active = True
            self._focus_paused = False
            self._focus_mode = clean_mode
            self._focus_label = (label or "").strip()[:120]
            self._focus_planned_seconds = mins * 60
            self._focus_remaining_seconds = mins * 60
            self._focus_elapsed_seconds = 0
            self._focus_started_at = now_str
            self._focus_blocked_categories = cats

        if cats:
            self._trigger_sync_blocks_now()
        return self.get_focus_status()

    def toggle_pause_focus(self) -> dict:
        with self._focus_lock:
            if self._focus_active:
                self._focus_paused = not self._focus_paused
        return self.get_focus_status()

    def stop_focus_session(self, completed: bool = False) -> dict:
        snap = None
        with self._focus_lock:
            if self._focus_active:
                snap = {
                    "mode": self._focus_mode,
                    "started_at": self._focus_started_at,
                    "planned_seconds": self._focus_planned_seconds,
                    "elapsed_seconds": self._focus_elapsed_seconds,
                    "label": self._focus_label,
                    "cats": list(self._focus_blocked_categories),
                }
            self._focus_active = False
            self._focus_paused = False
            self._focus_remaining_seconds = 0
            self._focus_elapsed_seconds = 0
            self._focus_blocked_categories = set()

        if snap:
            if snap["mode"] == "work":
                planned_mins = max(1, round(snap["planned_seconds"] / 60.0))
                if completed:
                    actual_mins = max(1, round(snap["elapsed_seconds"] / 60.0))
                else:
                    actual_mins = snap["elapsed_seconds"] // 60
                if completed or actual_mins >= 1:
                    now_dt = datetime.now()
                    try:
                        save_focus_session(
                            date_str=now_dt.strftime("%Y-%m-%d"),
                            started_at=snap["started_at"] or now_dt.strftime("%Y-%m-%d %H:%M:%S"),
                            ended_at=now_dt.strftime("%Y-%m-%d %H:%M:%S"),
                            planned_minutes=planned_mins,
                            actual_minutes=actual_mins,
                            completed=bool(completed),
                            label=snap["label"],
                            blocked_categories=snap["cats"],
                        )
                    except Exception:
                        pass
            if snap["cats"]:
                self._trigger_sync_blocks_now()

        return self.get_focus_status()

    def _tick_focus_one_second(self):
        done = False
        done_mode = "work"
        done_mins = 0
        done_label = ""
        with self._focus_lock:
            if not self._focus_active or self._focus_paused:
                return
            self._focus_remaining_seconds = max(0, self._focus_remaining_seconds - 1)
            self._focus_elapsed_seconds += 1
            if self._focus_remaining_seconds <= 0:
                done = True
                done_mode = self._focus_mode
                done_mins = max(1, self._focus_planned_seconds // 60)
                done_label = self._focus_label

        if done:
            self.stop_focus_session(completed=True)
            if done_mode == "work":
                lbl = f" ({done_label})" if done_label else ""
                self._send_notification(
                    "Фокус-сессия завершена! 🎉",
                    f"Вы сфокусированно поработали {done_mins} мин{lbl}. Focus Shield отключён.",
                    accent_color="#34C759",
                )
            else:
                self._send_notification(
                    "Перерыв завершён",
                    "Время вернуться к сфокусированной работе.",
                    accent_color="#007AFF",
                )

    def set_break_reminder(self, minutes: int):
        self.break_reminder_minutes = max(0, int(minutes))
        set_setting("break_reminder_minutes", str(self.break_reminder_minutes))
        if self.break_reminder_minutes > 0:
            self._next_break_alert_at = self.continuous_active_seconds + self.break_reminder_minutes * 60
        else:
            self._next_break_alert_at = 0

    def set_daily_goal(self, minutes: int):
        self.daily_goal_minutes = max(0, int(minutes))
        set_setting("daily_goal_minutes", str(self.daily_goal_minutes))
        self._notified_daily_goal.clear()

    def clear_limit_notifications_for(self, exe_name: str):
        exe_lower = (exe_name or "").lower().strip()
        self._notified_limits = {k for k in self._notified_limits if k[1] != exe_lower}

    def clear_category_limit_notifications_for(self, category_id: str):
        cat = (category_id or "").strip()
        self._notified_category_limits = {k for k in self._notified_category_limits if k[1] != cat}

    def set_smart_afk(self, audio_enabled: bool, apps_str: str = ""):
        self.smart_afk_audio = bool(audio_enabled)
        set_setting("smart_afk_audio", "1" if self.smart_afk_audio else "0")
        clean_list = [a.strip().lower() for a in (apps_str or "").split(",") if a.strip()]
        self.smart_afk_apps = set(clean_list)
        set_setting("smart_afk_apps", ",".join(clean_list))

    def _check_limits_and_goal(self, date_str: str, exe_name: str = "", app_name: str = ""):
        exe_lower = (exe_name or "").lower().strip()
        limits_map = get_effective_app_limits(date_str)
        cat_limits_map = get_effective_category_limits(date_str)
        dt_cfg = get_downtime_config()
        blocked_map = get_blocked_apps()
        focus_cats = self._active_focus_categories()

        self._cached_downtime_active = is_time_in_downtime(dt_cfg)

        # Downtime 5-minute heads-up warning
        if dt_cfg.get("warn_before"):
            mins_left = minutes_until_downtime_start(dt_cfg)
            dt_key = (date_str, dt_cfg.get("start", ""))
            if mins_left is not None and 1 <= mins_left <= 5 and dt_key not in self._notified_downtime_warn:
                self._notified_downtime_warn.add(dt_key)
                self._send_notification(
                    "Скоро Тихие часы",
                    f"Режим «Тихих часов» начнётся через {mins_left} мин (в {dt_cfg['start']}). Сохраните прогресс.",
                    accent_color="#AF52DE",
                )

        if not limits_map and not cat_limits_map and not blocked_map and not self._cached_downtime_active and not focus_cats and self.daily_goal_minutes <= 0:
            self._cached_blocked_count = 0
            return

        unflushed = self._get_unflushed_usage_map(date_str)
        app_sec, total_sec = get_today_usage_for_limits(date_str, exe_lower if (exe_lower and limits_map.get(exe_lower, 0) > 0) else "")
        if exe_lower:
            app_sec += unflushed.get(exe_lower, 0)
        total_sec += sum(unflushed.values())
        self._cached_today_date = date_str
        self._cached_today_db_seconds = max(0, total_sec - sum(unflushed.values()))
        self._cached_today_ts = time.time()

        # 80% warning for active app individual limit
        limit_min = limits_map.get(exe_lower, 0) if exe_lower else 0
        if limit_min > 0:
            limit_sec = limit_min * 60
            if app_sec < limit_sec and app_sec >= int(limit_sec * 0.8) and (date_str, exe_lower, 80) not in self._notified_limits:
                self._notified_limits.add((date_str, exe_lower, 80))
                rem_min = max(1, (limit_sec - app_sec + 59) // 60)
                self._send_notification(
                    "Скоро лимит времени",
                    f"{app_name or exe_name}: использовано 80% дневного лимита (осталось ~{rem_min} мин).",
                )

        # 80% warning for category limits
        if cat_limits_map:
            cat_usage = get_today_category_usage_map(date_str)
            for ex, sec in unflushed.items():
                _, cid, _ = _resolve_app_meta(ex)
                cat_usage[cid] = cat_usage.get(cid, 0) + sec
            for cid, clim_min in cat_limits_map.items():
                if clim_min <= 0:
                    continue
                clim_sec = clim_min * 60
                c_used = cat_usage.get(cid, 0)
                if c_used < clim_sec and c_used >= int(clim_sec * 0.8) and (date_str, cid, 80) not in self._notified_category_limits:
                    self._notified_category_limits.add((date_str, cid, 80))
                    rem_min = max(1, (clim_sec - c_used + 59) // 60)
                    cat_title = CATEGORIES.get(cid, {}).get("name", cid)
                    self._send_notification(
                        "Скоро лимит категории",
                        f"{cat_title}: использовано 80% лимита (осталось ~{rem_min} мин).",
                    )

        # Synchronize hard blocks (app limits + category limits + downtime + focus shield + midnight reset)
        if limits_map or cat_limits_map or blocked_map or self._cached_downtime_active or focus_cats:
            try:
                blocked_now = sync_all_blocks(
                    date_str,
                    on_blocked_event=self._on_app_blocked,
                    extra_usage=unflushed,
                    focus_blocked_categories=focus_cats,
                )
                self._cached_blocked_count = len(blocked_now)
            except Exception:
                pass
        else:
            self._cached_blocked_count = 0

        if self.daily_goal_minutes > 0 and total_sec >= self.daily_goal_minutes * 60 and date_str not in self._notified_daily_goal:
            self._notified_daily_goal.add(date_str)
            gh = self.daily_goal_minutes // 60
            gm = self.daily_goal_minutes % 60
            goal_str = f"{gh} ч {gm:02d} мин" if gh > 0 else f"{gm} мин"
            self._send_notification(
                "Дневная цель достигнута",
                f"Экранное время за сегодня достигло {goal_str}.",
            )

    def get_idle_time_seconds(self) -> float:
        """Return the number of seconds since the last keyboard or mouse input."""
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if user32.GetLastInputInfo(ctypes.byref(lii)):
            millis = kernel32.GetTickCount() - lii.dwTime
            return max(0.0, millis / 1000.0)
        return 0.0

    def _get_active_window_info(self) -> tuple[str, str, str, bool]:
        """
        Return (exe_name, window_title, exe_path, is_locked).
        Checks interactive input desktop availability and closes the desktop handle cleanly.
        """
        hdesk = user32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
        if not hdesk:
            # Desktop station is locked or switching
            return "", "Экран блокировки Windows", "", True

        # Close desktop handle immediately without calling SetThreadDesktop(hdesk),
        # because CloseDesktop fails with ERROR_BUSY while the thread is still attached to it.
        user32.CloseDesktop(hdesk)

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", "", "", False

        # Window title
        length = user32.GetWindowTextLengthW(hwnd)
        buff = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buff, length + 1)
        title = buff.value.strip()

        # Process ID
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        p_id = pid.value
        if not p_id or p_id <= 0:
            return "", title, "", False

        if p_id in self._pid_cache:
            exe_name, exe_path = self._pid_cache[p_id]
            is_locked = exe_name.lower() in IGNORED_SYSTEM_PROCESSES
            return exe_name, title, exe_path, is_locked

        exe_name = ""
        exe_path = ""

        # 1. Try QueryFullProcessImageNameW (most reliable on Windows)
        try:
            hProc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, p_id)
            if hProc:
                try:
                    path_buff = ctypes.create_unicode_buffer(1024)
                    size = wintypes.DWORD(1024)
                    if kernel32.QueryFullProcessImageNameW(hProc, 0, path_buff, ctypes.byref(size)):
                        exe_path = path_buff.value
                        exe_name = os.path.basename(exe_path)
                finally:
                    kernel32.CloseHandle(hProc)
        except Exception:
            pass

        # 2. Fallback to psutil
        if not exe_name:
            try:
                p = psutil.Process(p_id)
                exe_name = p.name()
                try:
                    exe_path = p.exe()
                except Exception:
                    pass
            except Exception:
                pass

        if exe_name:
            if len(self._pid_cache) > 200:
                self._pid_cache.clear()
            self._pid_cache[p_id] = (exe_name, exe_path)

        is_locked = (exe_name.lower() in IGNORED_SYSTEM_PROCESSES)
        return exe_name, title, exe_path, is_locked

    def _finalize_active_session_locked(self):
        """Move current active session into completed list (caller holds self._lock)."""
        if self._active_session is not None:
            self._active_session["dirty"] = True
            self._completed_sessions.append(self._active_session)
            self._active_session = None

    def reset_state(self):
        """Clear in-memory buffers and active session safely (used when clearing history)."""
        with self._flush_lock:
            with self._lock:
                self._buffer.clear()
                self._completed_sessions.clear()
                self._title_buffer.clear()
                self._active_session = None
                self.current_session_seconds = 0
                self.continuous_active_seconds = 0
                self._next_break_alert_at = self.break_reminder_minutes * 60
                self._notified_limits.clear()
                self._notified_category_limits.clear()
                self._notified_downtime_warn.clear()
                self._notified_daily_goal.clear()
                self._cached_today_ts = 0.0
                self._cached_today_db_seconds = 0
                self._cached_blocked_count = 0
                self._last_flush_time = time.time()

    def _flush_buffer(self):
        with self._flush_lock:
            with self._lock:
                to_save = list(self._buffer)
                self._buffer.clear()

                completed_refs = list(self._completed_sessions)
                self._completed_sessions.clear()

                title_items = list(self._title_buffer.items())
                self._title_buffer.clear()

                active_ref = None
                active_snap = None
                if self._active_session is not None and self._active_session.get("dirty"):
                    self._active_session["dirty"] = False
                    active_ref = self._active_session
                    active_snap = dict(self._active_session)

                self._last_flush_time = time.time()

            if to_save:
                try:
                    save_activity_batch(to_save)
                except Exception as e:
                    print(f"Error saving activity batch: {e}")

            session_refs = list(completed_refs)
            session_snaps = [dict(s) for s in completed_refs]
            if active_ref is not None and active_snap is not None:
                session_refs.append(active_ref)
                session_snaps.append(active_snap)

            title_records = [
                {
                    "date": d,
                    "exe_name": ex,
                    "window_title": wt,
                    "duration_seconds": vals[0],
                    "last_seen": vals[1],
                }
                for (d, ex, wt), vals in title_items
            ]

            if session_snaps or title_records:
                try:
                    inserted_ids = save_sessions_and_titles(session_snaps, title_records)
                    if inserted_ids:
                        with self._lock:
                            for idx, row_id in inserted_ids:
                                if 0 <= idx < len(session_refs):
                                    session_refs[idx]["db_id"] = row_id
                except Exception as e:
                    print(f"Error saving sessions/titles: {e}")

    def _run_loop(self):
        while self._running:
            time.sleep(1.0)
            self._tick_focus_one_second()

            now = datetime.now()
            date_str = now.strftime("%Y-%m-%d")
            if date_str != self._last_checked_date:
                self._last_checked_date = date_str
                try:
                    sync_all_blocks(date_str, focus_blocked_categories=self._active_focus_categories())
                except Exception:
                    pass

            if self.is_paused:
                self.smart_afk_active = False
                self.continuous_active_seconds = 0
                self._next_break_alert_at = self.break_reminder_minutes * 60
                with self._lock:
                    self._finalize_active_session_locked()
                if time.time() - self._last_limit_check_time >= 5.0:
                    self._last_limit_check_time = time.time()
                    self._check_limits_and_goal(date_str)
                continue

            try:
                idle_sec = self.get_idle_time_seconds()
                self.idle_seconds = int(idle_sec)
                
                exe_name, title, exe_path, is_locked = self._get_active_window_info()

                # User is idle if no input for threshold OR workstation is locked/lockapp active
                # Smart AFK: keep counting when watching video / on a call (whitelist or WASAPI audio)
                smart_keep_active = False
                if idle_sec >= self.idle_threshold and not is_locked:
                    exe_l = (exe_name or "").lower()
                    if (exe_l and exe_l in self.smart_afk_apps) or (self.smart_afk_audio and is_audio_playing()):
                        smart_keep_active = True

                self.smart_afk_active = smart_keep_active
                is_user_idle = is_locked or (idle_sec >= self.idle_threshold and not smart_keep_active)
                self.is_idle = is_user_idle

                hour = now.hour
                now_str = now.strftime("%Y-%m-%d %H:%M:%S")

                if is_user_idle:
                    # User is away/idle/locked: Finalize current app session & record idle time
                    if is_locked:
                        self.current_app_name = "Ожидание (Заблокировано)"
                        self.current_title = "Экран блокировки"
                    self.current_session_seconds = 0
                    self.continuous_active_seconds = 0
                    self._next_break_alert_at = self.break_reminder_minutes * 60
                    with self._lock:
                        self._finalize_active_session_locked()
                        self._buffer.append({
                            "date": date_str,
                            "hour": hour,
                            "exe_name": "idle.exe",
                            "app_name": "Ожидание",
                            "category_id": "other",
                            "window_title": "Пользователь отошел (AFK)" if not is_locked else "ПК заблокирован",
                            "duration_seconds": 1,
                            "is_idle": 1,
                        })
                    if time.time() - self._last_limit_check_time >= 5.0:
                        self._last_limit_check_time = time.time()
                        self._check_limits_and_goal(date_str)
                else:
                    # User is active!
                    self.continuous_active_seconds += 1
                    if (
                        self.break_reminder_minutes > 0
                        and self._next_break_alert_at > 0
                        and self.continuous_active_seconds >= self._next_break_alert_at
                    ):
                        mins = self.continuous_active_seconds // 60
                        self._next_break_alert_at += self.break_reminder_minutes * 60
                        self._send_notification(
                            "Пора сделать перерыв",
                            f"Вы активно за ПК уже {mins} мин. Отдохните 20 секунд и разомните глаза."
                        )

                    if exe_name and exe_name.lower() not in IGNORED_SYSTEM_PROCESSES:
                        raw_info = get_app_info(exe_name, title)
                        app_name, category_id, _ = _resolve_app_meta(
                            exe_name, raw_info["name"], raw_info["category_id"]
                        )
                        clean_title = (title or "").strip()[:240]

                        # Check if active window changed
                        if exe_name.lower() == self.current_exe.lower() and self.current_session_seconds > 0:
                            self.current_session_seconds += 1
                            self.current_app_name = app_name
                            self.current_category = category_id
                        else:
                            self.current_exe = exe_name
                            self.current_app_name = app_name
                            self.current_category = category_id
                            self.current_title = title
                            self.current_session_seconds = 1
                            # Preload icon asynchronously to never block tracker loop
                            threading.Thread(
                                target=get_app_icon_data_url,
                                args=(exe_path, exe_name),
                                daemon=True
                            ).start()

                        self.current_title = title

                        with self._lock:
                            self._buffer.append({
                                "date": date_str,
                                "hour": hour,
                                "exe_name": exe_name,
                                "app_name": app_name,
                                "category_id": category_id,
                                "window_title": clean_title,
                                "duration_seconds": 1,
                                "is_idle": 0,
                            })

                            if clean_title:
                                t_key = (date_str, exe_name, clean_title)
                                if t_key in self._title_buffer:
                                    self._title_buffer[t_key][0] += 1
                                    self._title_buffer[t_key][1] = now_str
                                else:
                                    self._title_buffer[t_key] = [1, now_str]

                            if (
                                self._active_session is not None
                                and self._active_session["exe_name"].lower() == exe_name.lower()
                                and self._active_session["date"] == date_str
                            ):
                                self._active_session["duration_seconds"] += 1
                                self._active_session["end_time"] = now_str
                                if clean_title:
                                    self._active_session["window_title"] = clean_title
                                self._active_session["dirty"] = True
                            else:
                                self._finalize_active_session_locked()
                                self._active_session = {
                                    "db_id": None,
                                    "date": date_str,
                                    "exe_name": exe_name,
                                    "app_name": app_name,
                                    "category_id": category_id,
                                    "window_title": clean_title,
                                    "start_time": now_str,
                                    "end_time": now_str,
                                    "duration_seconds": 1,
                                    "dirty": True,
                                }

                        # Check app daily limit, watchdog, and daily goal every 2 seconds
                        if time.time() - self._last_limit_check_time >= 2.0:
                            self._last_limit_check_time = time.time()
                            self._check_limits_and_goal(date_str, exe_name, app_name)

                # Periodic flush every 5 seconds
                if time.time() - self._last_flush_time >= 5.0:
                    self._flush_buffer()

                # Sync live metrics to Rainmeter desktop widget
                try:
                    sync_rainmeter(self)
                except Exception:
                    pass

            except Exception:
                pass

        # Finalize and flush on stop
        with self._lock:
            self._finalize_active_session_locked()
        self._flush_buffer()

    def start(self):
        if self._running:
            return
        try:
            sync_all_blocks(datetime.now().strftime("%Y-%m-%d"))
        except Exception:
            pass
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="ScreenTimeTrackerThread")
        self._thread.start()

    def stop(self):
        self._running = False
        if self._focus_active:
            try:
                self.stop_focus_session(completed=False)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        with self._lock:
            self._finalize_active_session_locked()
        self._flush_buffer()

    def set_pause(self, paused: bool):
        self.is_paused = paused
        set_setting("pause_tracking", "1" if paused else "0")

    def set_idle_threshold(self, seconds: int):
        self.idle_threshold = max(5, int(seconds))
        set_setting("idle_timeout_seconds", str(self.idle_threshold))

    def get_live_status(self) -> dict:
        """Return real-time tracker status for the UI and tray."""
        if self.current_exe and not self.is_idle:
            raw_info = get_app_info(self.current_exe, self.current_title)
            resolved_name, cat_id, cat_meta = _resolve_app_meta(
                self.current_exe, raw_info["name"], raw_info["category_id"]
            )
        else:
            resolved_name = self.current_app_name or "Ожидание"
            cat_id = self.current_category or "other"
            cat_meta = {}

        today_str = datetime.now().strftime("%Y-%m-%d")
        now_ts = time.time()
        if self._cached_today_date != today_str or (now_ts - self._cached_today_ts) >= 5.0:
            try:
                _, db_tot = get_today_usage_for_limits(today_str)
                self._cached_today_db_seconds = int(db_tot or 0)
                self._cached_blocked_count = len(get_blocked_apps())
                self._cached_downtime_active = is_time_in_downtime(get_downtime_config())
                self._cached_today_date = today_str
                self._cached_today_ts = now_ts
            except Exception:
                pass

        unflushed_tot = sum(self._get_unflushed_usage_map(today_str).values())
        today_total_sec = int(self._cached_today_db_seconds + unflushed_tot)

        return {
            "exe": self.current_exe,
            "name": resolved_name,
            "title": self.current_title,
            "category_id": cat_id,
            "category_name": cat_meta.get("name", ""),
            "category_color": cat_meta.get("color", "#8E8E93"),
            "session_seconds": self.current_session_seconds,
            "continuous_active_seconds": self.continuous_active_seconds,
            "break_reminder_minutes": self.break_reminder_minutes,
            "today_total_seconds": today_total_sec,
            "daily_goal_minutes": self.daily_goal_minutes,
            "downtime_active": self._cached_downtime_active,
            "blocked_count": self._cached_blocked_count,
            "focus": self.get_focus_status(),
            "is_idle": self.is_idle,
            "idle_seconds": self.idle_seconds,
            "smart_afk_active": self.smart_afk_active,
            "idle_threshold": self.idle_threshold,
            "is_paused": self.is_paused,
            "is_admin": is_running_as_admin(),
            "icon": None,
        }
