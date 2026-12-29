"""
OS-level (Image File Execution Options) + Runtime Process Blocker for Screen Time.
When an application hits 100% of its daily limit:
  1. Terminates running instances immediately via psutil.
  2. Installs a safe HKLM IFEO Debugger stub (app/blocked_launch.vbs) so ANY launch
     method (Shortcut, Explorer, Start Menu, Steam/Epic, CMD, PowerShell, Win+R)
     is intercepted by the Windows loader and never starts until midnight or limit increase.
"""

import os
import winreg
from datetime import date
import psutil
from app.paths import is_frozen, get_data_dir

IFEO_BASE = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
DEBUGGER_MARKER = "blocked_launch.vbs"

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = get_data_dir()
VBS_PATH = os.path.join(DATA_DIR, DEBUGGER_MARKER) if is_frozen() else os.path.join(APP_DIR, DEBUGGER_MARKER)
BLOCKED_ALERT_FILE = os.path.join(DATA_DIR, ".blocked_alert")
WSCRIPT_PATH = r"C:\Windows\System32\wscript.exe"

# Critical Windows, Shell, and Python processes that MUST NEVER be blocked or killed
PROTECTED_EXES = {
    "explorer.exe",
    "svchost.exe",
    "csrss.exe",
    "winlogon.exe",
    "wininit.exe",
    "lsass.exe",
    "services.exe",
    "smss.exe",
    "dwm.exe",
    "taskmgr.exe",
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "conhost.exe",
    "regedit.exe",
    "mmc.exe",
    "systemsettings.exe",
    "control.exe",
    "lockapp.exe",
    "logonui.exe",
    "sihost.exe",
    "taskhostw.exe",
    "rundll32.exe",
    "msiexec.exe",
    "python.exe",
    "pythonw.exe",
    "python3.12.exe",
    "pythonw3.12.exe",
    "wscript.exe",
    "cscript.exe",
    "runtimebroker.exe",
    "searchhost.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "applicationframehost.exe",
    "ctfmon.exe",
    "fontdrvhost.exe",
    "audiodg.exe",
    "spoolsv.exe",
    "idle.exe",
    "searchapp.exe",
    "screentime.exe",
}


def _normalize_exe(exe_name: str) -> str:
    return os.path.basename((exe_name or "").strip()).lower()


def is_protected_exe(exe_name: str) -> bool:
    exe_lower = _normalize_exe(exe_name)
    if not exe_lower:
        return True
    return exe_lower in PROTECTED_EXES


def ensure_blocked_vbs() -> str:
    """Create or update app/blocked_launch.vbs in UTF-16 LE BOM so Cyrillic renders cleanly."""
    alert_escaped = BLOCKED_ALERT_FILE.replace('"', '""')
    vbs_content = (
        'On Error Resume Next\r\n'
        'Dim fso, exeName, arg0, alertPath, f, i\r\n'
        'Set fso = CreateObject("Scripting.FileSystemObject")\r\n'
        'exeName = "Приложение"\r\n'
        'If WScript.Arguments.Count > 0 Then\r\n'
        '    arg0 = WScript.Arguments(0)\r\n'
        '    If Len(arg0) > 0 Then exeName = fso.GetFileName(arg0)\r\n'
        'End If\r\n'
        f'alertPath = "{alert_escaped}"\r\n'
        'Set f = fso.CreateTextFile(alertPath, True, True)\r\n'
        'If Err.Number = 0 Then\r\n'
        '    f.Write exeName\r\n'
        '    f.Close\r\n'
        '    For i = 1 To 7\r\n'
        '        WScript.Sleep 100\r\n'
        '        If Not fso.FileExists(alertPath) Then\r\n'
        '            WScript.Quit 0\r\n'
        '        End If\r\n'
        '    Next\r\n'
        '    fso.DeleteFile alertPath, True\r\n'
        'End If\r\n'
        'MsgBox "Приложение """ & exeName & """ заблокировано — дневной лимит экранного времени исчерпан (до 00:00).", 4096 + 48, "Screen Time — Время вышло"\r\n'
    )
    need_write = True
    if os.path.exists(VBS_PATH):
        try:
            with open(VBS_PATH, "r", encoding="utf-16") as existing:
                if existing.read() == vbs_content:
                    need_write = False
        except Exception:
            pass
    if need_write:
        os.makedirs(os.path.dirname(VBS_PATH), exist_ok=True)
        with open(VBS_PATH, "w", encoding="utf-16") as f:
            f.write(vbs_content)
    return VBS_PATH


def get_debugger_command() -> str:
    wscript = WSCRIPT_PATH if os.path.exists(WSCRIPT_PATH) else "wscript.exe"
    return f'{wscript} //nologo "{VBS_PATH}"'


def block_exe_ifeo(exe_name: str) -> bool:
    """Register HKLM IFEO Debugger intercept for exe_name. Requires Admin privileges."""
    exe_lower = _normalize_exe(exe_name)
    if not exe_lower.endswith(".exe") or is_protected_exe(exe_lower):
        return False

    try:
        ensure_blocked_vbs()
        cmd = get_debugger_command()
        subkey = f"{IFEO_BASE}\\{exe_lower}"
        key = winreg.CreateKeyEx(
            winreg.HKEY_LOCAL_MACHINE,
            subkey,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY,
        )
        try:
            winreg.SetValueEx(key, "Debugger", 0, winreg.REG_SZ, cmd)
        finally:
            winreg.CloseKey(key)
        return True
    except PermissionError:
        return False
    except Exception:
        return False


def unblock_exe_ifeo(exe_name: str) -> bool:
    """Remove Screen Time's IFEO Debugger value if present (never deletes foreign keys)."""
    exe_lower = _normalize_exe(exe_name)
    if not exe_lower:
        return False

    subkey = f"{IFEO_BASE}\\{exe_lower}"
    try:
        key = winreg.OpenKeyEx(
            winreg.HKEY_LOCAL_MACHINE,
            subkey,
            0,
            winreg.KEY_READ | winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY,
        )
    except FileNotFoundError:
        return True
    except PermissionError:
        return False
    except Exception:
        return False

    try:
        try:
            val, _ = winreg.QueryValueEx(key, "Debugger")
        except FileNotFoundError:
            return True

        if isinstance(val, str) and DEBUGGER_MARKER in val:
            winreg.DeleteValue(key, "Debugger")
            try:
                num_subkeys, num_vals, _ = winreg.QueryInfoKey(key)
                if num_subkeys == 0 and num_vals == 0:
                    winreg.CloseKey(key)
                    key = None
                    winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, subkey, winreg.KEY_WOW64_64KEY, 0)
            except Exception:
                pass
        return True
    except PermissionError:
        return False
    except Exception:
        return False
    finally:
        if key is not None:
            try:
                winreg.CloseKey(key)
            except Exception:
                pass


def is_exe_blocked_ifeo(exe_name: str) -> bool:
    exe_lower = _normalize_exe(exe_name)
    if not exe_lower:
        return False
    subkey = f"{IFEO_BASE}\\{exe_lower}"
    try:
        key = winreg.OpenKeyEx(
            winreg.HKEY_LOCAL_MACHINE,
            subkey,
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        )
        try:
            val, _ = winreg.QueryValueEx(key, "Debugger")
            return isinstance(val, str) and DEBUGGER_MARKER in val
        finally:
            winreg.CloseKey(key)
    except Exception:
        return False


def _kill_matching_processes_batch(exe_names: set[str]) -> dict[str, int]:
    """Terminate all running non-protected processes in exe_names using a single psutil scan."""
    clean_targets = {
        _normalize_exe(e)
        for e in exe_names
        if e and not is_protected_exe(e)
    }
    if not clean_targets:
        return {}

    own_pid = os.getpid()
    killed_counts: dict[str, int] = {}
    targets: list[psutil.Process] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if proc.info["pid"] == own_pid:
                continue
            pname = (proc.info["name"] or "").lower()
            if pname in clean_targets:
                proc.terminate()
                targets.append(proc)
                killed_counts[pname] = killed_counts.get(pname, 0) + 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        except Exception:
            pass

    if targets:
        _, alive = psutil.wait_procs(targets, timeout=1.2)
        for proc in alive:
            try:
                proc.kill()
            except Exception:
                pass

    return killed_counts


def terminate_exe_processes(exe_name: str) -> int:
    """Terminate all running processes matching exe_name (never touches protected processes)."""
    exe_lower = _normalize_exe(exe_name)
    if not exe_lower or is_protected_exe(exe_lower):
        return 0
    return _kill_matching_processes_batch({exe_lower}).get(exe_lower, 0)


_DEFAULT_TERMINATE_FN = terminate_exe_processes


def sync_all_blocks(
    date_str: str | None = None,
    on_blocked_event=None,
    extra_usage: dict[str, int] | None = None,
    focus_blocked_categories: set[str] | None = None,
) -> set[str]:
    """
    Synchronize IFEO registry locks, DB `blocked_apps` state, and running processes
    against individual app limits, category limits, Downtime schedule, and Focus Shield.
    """
    from app.database import (
        get_effective_app_limits,
        get_effective_category_limits,
        get_blocked_apps,
        get_downtime_config,
        get_known_exes_for_categories,
        get_today_category_usage_map,
        get_today_usage_map,
        is_time_in_downtime,
        mark_app_blocked,
        unmark_app_blocked,
        _resolve_app_meta,
    )

    if not date_str:
        date_str = date.today().strftime("%Y-%m-%d")

    limits = get_effective_app_limits(date_str)
    cat_limits = get_effective_category_limits(date_str)
    dt_cfg = get_downtime_config()
    currently_blocked = get_blocked_apps()
    usage = get_today_usage_map(date_str)
    cat_usage = get_today_category_usage_map(date_str) if cat_limits else {}

    if extra_usage:
        for ex, sec in extra_usage.items():
            k = _normalize_exe(ex)
            if not k:
                continue
            add_sec = int(sec or 0)
            usage[k] = usage.get(k, 0) + add_sec
            if cat_limits:
                _, cid, _ = _resolve_app_meta(k)
                cat_usage[cid] = cat_usage.get(cid, 0) + add_sec

    # Build desired active blocks: exe_lower -> (reason, limit_minutes, used_seconds)
    desired: dict[str, tuple[str, int, int]] = {}

    # 1. Individual app daily limits
    for exe_lower, limit_min in limits.items():
        if limit_min <= 0 or is_protected_exe(exe_lower):
            continue
        used_sec = usage.get(exe_lower, 0)
        if used_sec >= limit_min * 60:
            desired[exe_lower] = ("daily_limit", int(limit_min), int(used_sec))

    # 2. Whole-category daily limits
    for cat_id, cat_lim_min in cat_limits.items():
        if cat_lim_min <= 0:
            continue
        cat_used_sec = cat_usage.get(cat_id, 0)
        if cat_used_sec >= cat_lim_min * 60:
            for exe_lower in get_known_exes_for_categories({cat_id}):
                if not is_protected_exe(exe_lower) and exe_lower not in desired:
                    desired[exe_lower] = ("category_limit", int(cat_lim_min), int(cat_used_sec))

    # 3. Downtime schedule ("Тихие часы")
    if is_time_in_downtime(dt_cfg):
        dt_cats = set(dt_cfg.get("categories") or [])
        for exe_lower in get_known_exes_for_categories(dt_cats):
            if not is_protected_exe(exe_lower) and exe_lower not in desired:
                desired[exe_lower] = ("downtime", 0, int(usage.get(exe_lower, 0)))

    # 4. Active Focus Shield categories
    if focus_blocked_categories:
        for exe_lower in get_known_exes_for_categories(set(focus_blocked_categories)):
            if not is_protected_exe(exe_lower) and exe_lower not in desired:
                desired[exe_lower] = ("focus_mode", 0, int(usage.get(exe_lower, 0)))

    # Unblock expired / lifted / reset-at-midnight apps
    for exe_lower, info in currently_blocked.items():
        stale_date = info.get("blocked_date") != date_str
        if exe_lower not in desired or stale_date:
            if exe_lower not in desired:
                unblock_exe_ifeo(exe_lower)
                unmark_app_blocked(exe_lower)
            elif stale_date and info.get("reason", "daily_limit") in ("daily_limit", "category_limit"):
                unblock_exe_ifeo(exe_lower)
                unmark_app_blocked(exe_lower)

    # Terminate running targets (single-pass batch in production; delegates to monkeypatched fn in tests)
    killed_map: dict[str, int] = {}
    if desired:
        if terminate_exe_processes is _DEFAULT_TERMINATE_FN:
            killed_map = _kill_matching_processes_batch(set(desired.keys()))
        else:
            for exe_lower in desired:
                killed_map[exe_lower] = terminate_exe_processes(exe_lower)

    # Enforce IFEO + DB state + notifications
    blocked_now: set[str] = set()
    for exe_lower, (reason, limit_min, used_sec) in desired.items():
        if not is_exe_blocked_ifeo(exe_lower):
            block_exe_ifeo(exe_lower)
        killed = killed_map.get(exe_lower, 0)
        app_name, _, _ = _resolve_app_meta(exe_lower)
        prev = currently_blocked.get(exe_lower)
        was_blocked_same = (
            prev is not None
            and prev.get("blocked_date") == date_str
            and prev.get("reason", "daily_limit") == reason
        )
        mark_app_blocked(exe_lower, date_str, app_name, limit_min, reason=reason)
        blocked_now.add(exe_lower)
        if (not was_blocked_same or killed > 0) and on_blocked_event:
            try:
                on_blocked_event(exe_lower, app_name, limit_min, used_sec, reason)
            except TypeError:
                try:
                    on_blocked_event(exe_lower, app_name, limit_min, used_sec)
                except Exception:
                    pass
            except Exception:
                pass

    return blocked_now


def unblock_all_managed_apps():
    """Remove all IFEO locks managed by Screen Time."""
    from app.database import get_blocked_apps, get_all_app_limits, unmark_app_blocked

    exes = set(get_blocked_apps().keys()) | set(get_all_app_limits().keys())
    for exe_lower in exes:
        unblock_exe_ifeo(exe_lower)
        unmark_app_blocked(exe_lower)
