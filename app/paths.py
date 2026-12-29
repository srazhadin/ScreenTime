"""
Centralized path resolution for Screen Time.
Supports both development mode (running from source) and frozen Windows executable
installed under Program Files (PyInstaller onedir/onefile).
"""

import os
import sys


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def is_portable() -> bool:
    if "--portable" in sys.argv:
        return True
    if is_frozen():
        exe_path = os.path.abspath(sys.executable)
        exe_dir = os.path.dirname(exe_path)
        if "pocket" in os.path.basename(exe_path).lower():
            return True
        if os.path.exists(os.path.join(exe_dir, "portable.flag")):
            return True
    return False


def get_project_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_resource_dir() -> str:
    """Directory containing bundled read-only assets (ui/, app/icon.ico)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and os.path.isdir(meipass):
            return meipass
        return os.path.dirname(os.path.abspath(sys.executable))
    return get_project_root()


def get_data_dir() -> str:
    """Writable directory for screentime.db, logs, IPC triggers, exports, and VBS blocker."""
    if is_portable():
        base_dir = (
            os.path.dirname(os.path.abspath(sys.executable))
            if is_frozen()
            else get_project_root()
        )
        data_dir = os.path.join(base_dir, "ScreenTime_Data")
        os.makedirs(data_dir, exist_ok=True)
        return data_dir
    local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    data_dir = os.path.join(local_app, "ScreenTime")
    os.makedirs(data_dir, exist_ok=True)
    return data_dir
