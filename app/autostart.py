"""
Windows Autostart Manager:
Uses Windows Task Scheduler (/RL HIGHEST for Administrator privileges without UAC prompt on logon)
with fallback to HKCU Run registry key.
"""

import os
import sys
import subprocess
import winreg
from app.paths import is_frozen

TASK_NAME = "ScreenTimeTracker"
REG_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_NAME = "ScreenTimeTracker"


def _get_launch_command() -> tuple[str, str]:
    """Return runner path and script arguments."""
    if is_frozen():
        return os.path.abspath(sys.executable), "--minimized"

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    run_pyw = os.path.join(base_dir, "run.pyw")
    main_py = os.path.join(base_dir, "main.py")

    target_script = run_pyw if os.path.exists(run_pyw) else main_py
    
    python_exe = sys.executable
    dirname = os.path.dirname(python_exe)
    pythonw = os.path.join(dirname, "pythonw.exe")
    if os.path.exists(pythonw):
        runner = pythonw
    else:
        runner = python_exe

    return runner, f'"{target_script}" --minimized'


def is_autostart_enabled() -> bool:
    # 1. Check Task Scheduler
    try:
        res = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        if res.returncode == 0:
            return True
    except Exception:
        pass

    # 2. Check HKCU Run registry
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_REG_NAME)
            return bool(val)
    except Exception:
        return False


def enable_autostart() -> bool:
    runner, script_args = _get_launch_command()
    full_cmd = f'"{runner}" {script_args}'

    # 1. Try Task Scheduler with /RL HIGHEST (Runs as Administrator without UAC on logon)
    try:
        cmd = [
            "schtasks", "/Create",
            "/TN", TASK_NAME,
            "/TR", full_cmd,
            "/SC", "ONLOGON",
            "/RL", "HIGHEST",
            "/F"
        ]
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        if res.returncode == 0:
            return True
    except Exception as e:
        print(f"Task Scheduler create error: {e}")

    # 2. Fallback to HKCU Registry
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, APP_REG_NAME, 0, winreg.REG_SZ, full_cmd)
        return True
    except Exception as e:
        print(f"Registry create error: {e}")
        return False


def disable_autostart() -> bool:
    success = False
    # 1. Delete from Task Scheduler
    try:
        res = subprocess.run(
            ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        if res.returncode == 0:
            success = True
    except Exception:
        pass

    # 2. Delete from Registry
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP_REG_NAME)
        success = True
    except FileNotFoundError:
        success = True
    except Exception:
        pass

    return success


def set_autostart(enabled: bool) -> bool:
    if enabled:
        return enable_autostart()
    else:
        return disable_autostart()
