"""
Centralized path resolution for Screen Time.
Supports both development mode (running from source) and frozen Windows executable
installed under Program Files (PyInstaller onedir/onefile).
"""

import os
import sys


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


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
    local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    data_dir = os.path.join(local_app, "ScreenTime")
    os.makedirs(data_dir, exist_ok=True)
    return data_dir
