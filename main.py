"""
Screen Time Application for Windows
iOS-inspired Screen Time tracker with idle detection, system tray, and autostart.
"""

import os
import sys
import argparse
import threading
import time
import ctypes
import traceback
from datetime import date
import webview
from app.paths import is_frozen, is_portable, get_resource_dir, get_data_dir

DATA_DIR = get_data_dir()
RESOURCE_DIR = get_resource_dir()

# Add logging & IPC paths (writable data dir)
LOG_FILE = os.path.join(DATA_DIR, "screentime.log")
TRIGGER_FILE = os.path.join(DATA_DIR, ".show_trigger")
BLOCKED_ALERT_FILE = os.path.join(DATA_DIR, ".blocked_alert")

def log(msg: str):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass

from app.database import (
    init_db,
    get_setting,
    get_all_app_limits,
    get_blocked_apps,
    get_today_usage_for_limits,
    _resolve_app_meta,
)
from app.tracker import ActivityTracker, is_running_as_admin
from app.tray import TrayManager, enable_uipi_message_filters
from app.notifier import OverlayNotifier
from app.window_effects import apply_win11_window_style
from app.friends_sync import FriendsSyncManager
from app.updater import UpdateManager
from app.api import ScreenTimeApi

UI_DIR = os.path.join(RESOURCE_DIR, "ui")
INDEX_HTML = os.path.join(UI_DIR, "index.html")
ICON_ICO_PATH = os.path.join(RESOURCE_DIR, "app", "icon.ico")
ICON_PNG_PATH = os.path.join(RESOURCE_DIR, "app", "icon.png")
ICON_PATH = ICON_ICO_PATH if os.path.exists(ICON_ICO_PATH) else ICON_PNG_PATH

_mutex_handle = None


def check_single_instance() -> bool:
    """Return True if first instance. If already running, triggers window restore and returns False."""
    global _mutex_handle
    _mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, False, "ScreenTimeSingleInstanceMutex")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        log("Another instance is already running. Signalling window restore...")
        try:
            # 1. Write trigger file so running instance restores immediately
            with open(TRIGGER_FILE, "w", encoding="utf-8") as f:
                f.write(str(time.time()))
        except Exception:
            pass

        try:
            # 2. Also try Win32 ShowWindow
            import win32gui
            import win32con
            hwnd = win32gui.FindWindow(None, "Экранное время")
            if hwnd:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass

        return False
    return True


def elevate_privileges():
    """Request UAC Administrator rights if not currently elevated."""
    if "--no-elevate" in sys.argv or is_portable():
        return
    if not is_running_as_admin():
        if is_frozen():
            args_str = " ".join(f'"{a}"' for a in sys.argv[1:])
        else:
            script = os.path.abspath(sys.argv[0])
            raw_args = [a for a in sys.argv[1:] if a != script]
            args_str = " ".join([f'"{script}"'] + [f'"{a}"' for a in raw_args])
        
        log("Requesting UAC administrator elevation...")
        ret = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            sys.executable,
            args_str,
            None,
            1  # SW_SHOWNORMAL
        )
        if ret > 32:
            sys.exit(0)


def restore_and_show_window(window):
    """Restore and bring pywebview window to foreground reliably."""
    log("restore_and_show_window triggered")
    if not window:
        log("window reference is None")
        return

    # 1. WinForms instance invoke (primary and most reliable)
    try:
        import webview.platforms.winforms as wf
        instance = wf.BrowserView.instances.get(window.uid)
        if instance:
            from System import Action
            from System.Windows.Forms import FormWindowState
            def _restore_form():
                instance.Visible = True
                instance.WindowState = FormWindowState.Normal
                instance.Show()
                instance.BringToFront()
                instance.Activate()
            instance.Invoke(Action(_restore_form))
            apply_win11_window_style(window, theme=get_setting("theme", "dark"))
            log("Restored via WinForms Form.Visible=True and Show()")
            return
    except Exception as e:
        log(f"WinForms restore error: {e}")

    # 2. Native Win32 ShowWindow
    try:
        import win32gui
        import win32con
        hwnd = win32gui.FindWindow(None, "Экранное время")
        if hwnd:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            log(f"Restored via Win32 ShowWindow (hwnd={hwnd})")
    except Exception as e:
        log(f"Win32 restore error: {e}")

    # 3. pywebview internal events
    try:
        window.events.shown.set()
        if window.gui:
            window.gui.show(window.uid)
            window.gui.restore(window.uid)
    except Exception:
        pass


def _run_self_check(out_path: str = ""):
    import pystray
    import psutil
    import tkinter
    from PIL import Image

    assert os.path.isfile(INDEX_HTML), f"Missing UI file: {INDEX_HTML}"
    assert os.path.isfile(ICON_ICO_PATH), f"Missing icon file: {ICON_ICO_PATH}"
    assert os.path.isdir(get_data_dir()), f"Missing data dir: {get_data_dir()}"
    assert webview and pystray and psutil and tkinter and Image
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("SELF_CHECK_OK\n")
    else:
        print("SELF_CHECK_OK")


def _run_cleanup_blocks():
    from app.blocker import unblock_all_managed_apps
    from app.autostart import disable_autostart

    try:
        init_db()
    except Exception:
        pass
    try:
        unblock_all_managed_apps()
    except Exception:
        pass
    try:
        disable_autostart()
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="Screen Time Tracker for Windows")
    parser.add_argument("--minimized", action="store_true", help="Start directly hidden in system tray")
    parser.add_argument("--no-elevate", action="store_true", help="Do not elevate to admin")
    parser.add_argument("--self-check", action="store_true", help="Verify bundled resources and exit")
    parser.add_argument("--self-check-out", default="", help="Optional output file path for --self-check")
    parser.add_argument("--cleanup-blocks", action="store_true", help="Remove managed IFEO locks and autostart")
    args, _ = parser.parse_known_args()

    if args.self_check:
        _run_self_check(args.self_check_out)
        sys.exit(0)

    if args.cleanup_blocks:
        _run_cleanup_blocks()
        sys.exit(0)

    try:
        # Enable UIPI message filters process-wide
        enable_uipi_message_filters()

        log("Starting Screen Time application...")

        # Single instance check
        if not check_single_instance():
            log("Exiting duplicate launcher instance")
            sys.exit(0)

        # Clean old trigger file
        if os.path.exists(TRIGGER_FILE):
            try:
                os.remove(TRIGGER_FILE)
            except Exception:
                pass

        # Ensure administrator privileges
        elevate_privileges()

        # 1. Initialize SQLite Database
        init_db()
        log("Database initialized")

        # 2. Start Background Activity Tracker
        tracker = ActivityTracker()
        tracker.start()
        log("Tracker started")

        window_holder = {"window": None}
        really_quit = [False]

        def on_open_window():
            w = window_holder.get("window")
            if w:
                restore_and_show_window(w)

        notifier = OverlayNotifier()
        notifier.start()
        notifier.set_open_app_callback(on_open_window)

        friends_sync = FriendsSyncManager(tracker, notifier=notifier)
        friends_sync.start()

        updater = None

        def on_quit_app():
            log("Quit requested")
            really_quit[0] = True
            if updater:
                updater.stop()
            friends_sync.stop()
            tracker.stop()
            notifier.stop()
            try:
                tray.stop()
            except Exception:
                pass
            w = window_holder.get("window")
            if w:
                try:
                    w.destroy()
                except Exception:
                    pass
            sys.exit(0)

        # 3. Start System Tray Icon
        tray = TrayManager(tracker, on_open_callback=on_open_window, on_quit_callback=on_quit_app)
        tray.start()
        tracker.set_notify_callback(
            lambda t, m, c="#FF9500": (notifier.show_warning(t, m, accent_color=c), tray.notify(t, m))
        )
        tracker.set_blocked_callback(
            lambda name, exe, lim, used, reason="daily_limit": notifier.show_blocked(name, exe, lim, used, reason=reason)
        )
        log("Tray started")

        # Thread: Periodic tray tooltip update
        def tray_updater():
            while not really_quit[0]:
                time.sleep(2.0)
                tray.update()

        updater_thread = threading.Thread(target=tray_updater, daemon=True, name="TrayUpdaterThread")
        updater_thread.start()

        # Thread: Watch for .show_trigger and .blocked_alert IPC files
        def trigger_watcher():
            while not really_quit[0]:
                time.sleep(0.2)
                if os.path.exists(TRIGGER_FILE):
                    try:
                        os.remove(TRIGGER_FILE)
                    except Exception:
                        pass
                    log("IPC .show_trigger detected! Showing window...")
                    w = window_holder.get("window")
                    if w:
                        restore_and_show_window(w)

                if os.path.exists(BLOCKED_ALERT_FILE):
                    blocked_exe = ""
                    for enc in ("utf-16", "utf-8-sig", "utf-8", "cp1251"):
                        try:
                            with open(BLOCKED_ALERT_FILE, "r", encoding=enc) as bf:
                                blocked_exe = bf.read().strip()
                            if blocked_exe:
                                break
                        except Exception:
                            pass
                    try:
                        os.remove(BLOCKED_ALERT_FILE)
                    except Exception:
                        pass

                    if blocked_exe:
                        exe_clean = os.path.basename(blocked_exe)
                        exe_lower = exe_clean.lower()
                        app_name, _, _ = _resolve_app_meta(exe_clean)
                        blocked_info = get_blocked_apps().get(exe_lower, {})
                        reason = blocked_info.get("reason", "daily_limit")
                        limit_min = int(blocked_info.get("limit_minutes", 0) or get_all_app_limits().get(exe_lower, 0))
                        used_sec, _ = get_today_usage_for_limits(date.today().strftime("%Y-%m-%d"), exe_lower)
                        notifier.show_blocked(app_name, exe_clean, limit_min, used_sec, reason=reason)

        ipc_thread = threading.Thread(target=trigger_watcher, daemon=True, name="IPCWatcherThread")
        ipc_thread.start()

        updater = UpdateManager(notifier=notifier, on_quit_callback=on_quit_app)
        updater.start()

        # 4. Create PyWebview Frameless Desktop Window
        api = ScreenTimeApi(tracker, window_holder, notifier=notifier, friends_sync=friends_sync, updater=updater, on_close_callback=on_quit_app)
        saved_theme = get_setting("theme", "dark")
        bg_by_theme = {
            "amoled": "#000000",
            "aurora": "#0a0d1c",
            "light": "#f2f2f7",
            "dark": "#0b0c10",
        }
        initial_bg = bg_by_theme.get(saved_theme, "#0b0c10")

        window = webview.create_window(
            title="Экранное время",
            url=INDEX_HTML,
            js_api=api,
            width=1080,
            height=780,
            min_size=(820, 560),
            hidden=False,
            frameless=True,
            easy_drag=False,
            shadow=True,
            background_color=initial_bg,
        )
        window_holder["window"] = window

        # 5. Handle Window Close Event (Minimize to Tray)
        def on_closing():
            if really_quit[0]:
                return True
            close_to_tray = (get_setting("close_to_tray", "1") == "1")
            if close_to_tray:
                log("Window closing intercepted -> hiding to tray")
                window.hide()
                return False
            else:
                really_quit[0] = True
                if updater:
                    updater.stop()
                friends_sync.stop()
                tracker.stop()
                tray.stop()
                notifier.stop()
                return True

        window.events.closing += on_closing

        initial_minimized = [args.minimized]

        def on_shown():
            log("Window shown event fired")
            apply_win11_window_style(
                window,
                theme=get_setting("theme", "dark"),
                maximized=bool(api._window_state.get("maximized", False)),
            )
            if initial_minimized[0]:
                initial_minimized[0] = False
                log("Minimizing on startup as requested by --minimized")
                window.hide()

        window.events.shown += on_shown

        # 6. Run pywebview main loop
        log("Starting webview loop...")
        try:
            webview.start(icon=ICON_PATH if os.path.exists(ICON_PATH) else None)
        finally:
            log("Webview loop ended")
            tracker.stop()
            tray.stop()
            notifier.stop()

    except Exception as e:
        err = traceback.format_exc()
        log(f"FATAL ERROR in main: {err}")
        try:
            ctypes.windll.user32.MessageBoxW(0, f"Ошибка запуска Screen Time:\n{e}\n\nСмотрите screentime.log", "Screen Time Error", 0x10)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
