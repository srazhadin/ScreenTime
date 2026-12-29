"""
Windows executable icon extractor and caching.
Extracts native high-resolution icons for Windows processes and converts them to base64 PNG data URLs.
"""

import os
import io
import base64
import ctypes
from ctypes import wintypes
from PIL import Image
import win32gui
import win32ui

class SHFILEINFO(ctypes.Structure):
    _fields_ = [
        ('hIcon', wintypes.HICON),
        ('iIcon', ctypes.c_int),
        ('dwAttributes', wintypes.DWORD),
        ('szDisplayName', wintypes.WCHAR * 260),
        ('szTypeName', wintypes.WCHAR * 80),
    ]

_icon_cache: dict[str, str | None] = {}


def _hicon_to_base64_png(hicon: int, size: int = 36) -> str | None:
    try:
        hdc_screen = win32gui.GetDC(0)
        hdc = win32ui.CreateDCFromHandle(hdc_screen)
        hmemdc = hdc.CreateCompatibleDC()
        hbmp = win32ui.CreateBitmap()
        hbmp.CreateCompatibleBitmap(hdc, size, size)
        hmemdc.SelectObject(hbmp)
        
        # DI_NORMAL = 0x0003
        win32gui.DrawIconEx(hmemdc.GetSafeHdc(), 0, 0, hicon, size, size, 0, 0, 3)
        
        bmpinfo = hbmp.GetInfo()
        bmpstr = hbmp.GetBitmapBits(True)
        img = Image.frombuffer('RGBA', (bmpinfo['bmWidth'], bmpinfo['bmHeight']), bmpstr, 'raw', 'BGRA', 0, 1)
        
        # Cleanup GDI handles
        win32gui.ReleaseDC(0, hdc_screen)
        hmemdc.DeleteDC()
        win32gui.DeleteObject(hbmp.GetHandle())

        # Save to buffer
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception:
        return None


def get_app_icon_data_url(exe_path: str, exe_name: str = "") -> str | None:
    """Extract icon for given exe path or fallback, return base64 data URI."""
    name_key = exe_name.lower().strip() if exe_name else ""
    path_key = exe_path.lower().strip() if exe_path else ""

    if path_key and path_key in _icon_cache:
        return _icon_cache[path_key]
    if name_key and name_key in _icon_cache:
        return _icon_cache[name_key]

    target = None
    if path_key and os.path.exists(path_key):
        target = path_key
    elif name_key:
        system32_path = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "System32", name_key)
        windir_path = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), name_key)
        if os.path.exists(system32_path):
            target = system32_path
        elif os.path.exists(windir_path):
            target = windir_path

    if not target:
        if path_key:
            _icon_cache[path_key] = None
        if name_key:
            _icon_cache[name_key] = None
        return None

    try:
        sfi = SHFILEINFO()
        # SHGFI_ICON = 0x100, SHGFI_LARGEICON = 0x0
        res = ctypes.windll.shell32.SHGetFileInfoW(target, 0, ctypes.byref(sfi), ctypes.sizeof(sfi), 0x100)
        if res and sfi.hIcon:
            data_url = _hicon_to_base64_png(sfi.hIcon, 36)
            ctypes.windll.user32.DestroyIcon(sfi.hIcon)
            if data_url:
                if path_key:
                    _icon_cache[path_key] = data_url
                if name_key:
                    _icon_cache[name_key] = data_url
                return data_url
    except Exception:
        pass

    if path_key:
        _icon_cache[path_key] = None
    if name_key:
        _icon_cache[name_key] = None
    return None
