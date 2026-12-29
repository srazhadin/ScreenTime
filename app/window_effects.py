"""
Win32 / DWM / WinForms helpers for custom frameless Windows 11 window chrome:
- Rounded corners & themed border color (DwmSetWindowAttribute)
- Native caption dragging and 8-direction edge/corner resizing
- Work-area aware Maximize / Restore toggle (doesn't cover taskbar)
- Pin Always-On-Top & Compact Mini HUD mode
"""

import ctypes
from ctypes import wintypes

DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2
DWMWA_BORDER_COLOR = 34

WM_NCLBUTTONDOWN = 0x00A1
HTCAPTION = 2

EDGE_TO_HT = {
    "n": 12,
    "s": 15,
    "e": 11,
    "w": 10,
    "ne": 14,
    "nw": 13,
    "se": 17,
    "sw": 16,
}

# Windows COLORREF format: 0x00BBGGRR
THEME_BORDER_COLORS = {
    "dark": 0x00342F2C,
    "amoled": 0x00282828,
    "aurora": 0x00623A32,
    "light": 0x00DAD5D0,
}

_user32 = ctypes.windll.user32
_dwmapi = ctypes.windll.dwmapi


def _dwm_set_attr(hwnd: int, attr: int, value: int):
    try:
        fn = _dwmapi.DwmSetWindowAttribute
        fn.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        fn.restype = ctypes.c_long
        val = ctypes.c_uint32(int(value))
        fn(wintypes.HWND(hwnd), wintypes.DWORD(attr), ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def _get_form(window):
    if window is None:
        return None
    try:
        import webview.platforms.winforms as wf
        return wf.BrowserView.instances.get(window.uid)
    except Exception:
        return None


def _invoke_on_form(form, fn):
    if form is None:
        return
    try:
        if getattr(form, "InvokeRequired", False):
            from System import Action
            form.Invoke(Action(fn))
        else:
            fn()
    except Exception:
        pass


def apply_win11_window_style(window, theme: str = "dark", maximized: bool = False):
    """Apply Windows 11 rounded corners and subtle theme-matched DWM border."""
    form = _get_form(window)
    if form is None:
        return

    def _apply():
        try:
            hwnd = int(form.Handle.ToInt64())
        except Exception:
            hwnd = int(form.Handle.ToInt32())
        if not hwnd:
            return
        corner_pref = DWMWCP_DONOTROUND if maximized else DWMWCP_ROUND
        _dwm_set_attr(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, corner_pref)
        border_color = THEME_BORDER_COLORS.get((theme or "dark").lower(), THEME_BORDER_COLORS["dark"])
        _dwm_set_attr(hwnd, DWMWA_BORDER_COLOR, border_color)

    _invoke_on_form(form, _apply)


def begin_native_drag(window, state: dict):
    """Start native Win32 caption drag, restoring from maximized state if needed."""
    form = _get_form(window)
    if form is None:
        return

    def _drag():
        if state.get("maximized"):
            try:
                from System.Drawing import Rectangle
                from System.Windows.Forms import Cursor, Screen

                wa = Screen.FromControl(form).WorkingArea
                scale = float(getattr(form, "_scale", 1.0) or 1.0)
                saved = state.get("saved_bounds")
                w = int(saved[2]) if saved else int(1080 * scale)
                h = int(saved[3]) if saved else int(780 * scale)
                pos = Cursor.Position
                x = max(wa.Left, min(wa.Right - w, pos.X - w // 2))
                y = wa.Top + 4
                form.Bounds = Rectangle(int(x), int(y), int(w), int(h))
                state["maximized"] = False
                hwnd_val = int(form.Handle.ToInt64())
                _dwm_set_attr(hwnd_val, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
            except Exception:
                state["maximized"] = False

        try:
            hwnd = int(form.Handle.ToInt64())
        except Exception:
            hwnd = int(form.Handle.ToInt32())
        if hwnd:
            _user32.ReleaseCapture()
            _user32.PostMessageW(wintypes.HWND(hwnd), WM_NCLBUTTONDOWN, HTCAPTION, 0)

    _invoke_on_form(form, _drag)


def begin_native_resize(window, edge: str, state: dict):
    """Start native Win32 frame resize on one of the 8 border hit-test edges."""
    if state.get("maximized") or state.get("mini_mode"):
        return
    ht = EDGE_TO_HT.get((edge or "").lower())
    if not ht:
        return
    form = _get_form(window)
    if form is None:
        return

    def _resize():
        try:
            hwnd = int(form.Handle.ToInt64())
        except Exception:
            hwnd = int(form.Handle.ToInt32())
        if hwnd:
            _user32.ReleaseCapture()
            _user32.PostMessageW(wintypes.HWND(hwnd), WM_NCLBUTTONDOWN, ht, 0)

    _invoke_on_form(form, _resize)


def toggle_window_maximize(window, state: dict, theme: str = "dark") -> bool:
    """Toggle work-area maximize/restore without overlapping the Windows taskbar."""
    if state.get("mini_mode"):
        return False
    form = _get_form(window)
    if form is None:
        return bool(state.get("maximized", False))

    def _toggle():
        from System.Drawing import Rectangle
        from System.Windows.Forms import Screen

        wa = Screen.FromControl(form).WorkingArea
        if not state.get("maximized"):
            state["saved_bounds"] = (
                int(form.Location.X),
                int(form.Location.Y),
                int(form.Width),
                int(form.Height),
            )
            form.Bounds = wa
            state["maximized"] = True
            try:
                hwnd = int(form.Handle.ToInt64())
            except Exception:
                hwnd = int(form.Handle.ToInt32())
            if hwnd:
                _dwm_set_attr(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_DONOTROUND)
        else:
            saved = state.get("saved_bounds")
            if saved:
                form.Bounds = Rectangle(int(saved[0]), int(saved[1]), int(saved[2]), int(saved[3]))
            else:
                scale = float(getattr(form, "_scale", 1.0) or 1.0)
                w, h = int(1080 * scale), int(780 * scale)
                x = wa.Left + max(0, (wa.Width - w) // 2)
                y = wa.Top + max(0, (wa.Height - h) // 2)
                form.Bounds = Rectangle(x, y, w, h)
            state["maximized"] = False
            try:
                hwnd = int(form.Handle.ToInt64())
            except Exception:
                hwnd = int(form.Handle.ToInt32())
            if hwnd:
                _dwm_set_attr(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
                border_color = THEME_BORDER_COLORS.get((theme or "dark").lower(), THEME_BORDER_COLORS["dark"])
                _dwm_set_attr(hwnd, DWMWA_BORDER_COLOR, border_color)

    _invoke_on_form(form, _toggle)
    return bool(state.get("maximized", False))


def set_window_topmost(window, on_top: bool, state: dict) -> bool:
    """Pin or unpin window above regular windows."""
    form = _get_form(window)
    if form is None:
        state["on_top"] = bool(on_top)
        return bool(on_top)

    def _pin():
        form.TopMost = bool(on_top)
        state["on_top"] = bool(on_top)

    _invoke_on_form(form, _pin)
    return bool(state.get("on_top", False))


def set_window_mini_mode(window, state: dict, enable: bool, theme: str = "dark") -> bool:
    """Switch between full dashboard and compact floating Mini HUD widget."""
    form = _get_form(window)
    if form is None:
        state["mini_mode"] = bool(enable)
        return bool(enable)

    def _switch():
        from System.Drawing import Rectangle, Size
        from System.Windows.Forms import Screen

        wa = Screen.FromControl(form).WorkingArea
        scale = float(getattr(form, "_scale", 1.0) or 1.0)

        if enable and not state.get("mini_mode"):
            if state.get("maximized"):
                saved = state.get("saved_bounds")
                if saved:
                    form.Bounds = Rectangle(int(saved[0]), int(saved[1]), int(saved[2]), int(saved[3]))
                state["maximized"] = False

            state["pre_mini_bounds"] = (
                int(form.Location.X),
                int(form.Location.Y),
                int(form.Width),
                int(form.Height),
            )
            state["pre_mini_topmost"] = bool(form.TopMost)

            form.MinimumSize = Size(int(310 * scale), int(168 * scale))
            w, h = int(356 * scale), int(196 * scale)
            x = int(wa.Right - w - int(20 * scale))
            y = int(wa.Bottom - h - int(20 * scale))
            form.Bounds = Rectangle(x, y, w, h)
            form.TopMost = True
            state["mini_mode"] = True
            state["on_top"] = True
        elif (not enable) and state.get("mini_mode"):
            form.MinimumSize = Size(int(820 * scale), int(560 * scale))
            prev_top = bool(state.get("pre_mini_topmost", False))
            form.TopMost = prev_top
            state["on_top"] = prev_top

            prev_bounds = state.get("pre_mini_bounds")
            if prev_bounds:
                form.Bounds = Rectangle(
                    int(prev_bounds[0]),
                    int(prev_bounds[1]),
                    int(prev_bounds[2]),
                    int(prev_bounds[3]),
                )
            else:
                w, h = int(1080 * scale), int(780 * scale)
                x = wa.Left + max(0, (wa.Width - w) // 2)
                y = wa.Top + max(0, (wa.Height - h) // 2)
                form.Bounds = Rectangle(x, y, w, h)
            state["mini_mode"] = False

        try:
            hwnd = int(form.Handle.ToInt64())
        except Exception:
            hwnd = int(form.Handle.ToInt32())
        if hwnd:
            _dwm_set_attr(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
            border_color = THEME_BORDER_COLORS.get((theme or "dark").lower(), THEME_BORDER_COLORS["dark"])
            _dwm_set_attr(hwnd, DWMWA_BORDER_COLOR, border_color)

    _invoke_on_form(form, _switch)
    return bool(state.get("mini_mode", False))
