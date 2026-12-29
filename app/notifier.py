"""
Native Windows Topmost Overlay Notifier for Screen Time.
Runs in an isolated Tkinter UI thread so alerts and block screens render reliably
on Windows 11 (even for Microsoft Store Python and fullscreen apps) without
blocking pywebview or stealing keyboard focus on warnings.
"""

import ctypes
import queue
import threading
import time
import tkinter as tk
import winsound

user32 = ctypes.windll.user32

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = -1
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040


def _get_window_long(hwnd, index):
    if hasattr(user32, "GetWindowLongPtrW"):
        return user32.GetWindowLongPtrW(hwnd, index)
    return user32.GetWindowLongW(hwnd, index)


def _set_window_long(hwnd, index, val):
    if hasattr(user32, "SetWindowLongPtrW"):
        return user32.SetWindowLongPtrW(hwnd, index, val)
    return user32.SetWindowLongW(hwnd, index, val)


def _apply_topmost_noactivate(win: tk.Toplevel, x: int, y: int, w: int, h: int, noactivate: bool = True):
    """Apply WS_EX_TOPMOST | WS_EX_TOOLWINDOW (and optionally WS_EX_NOACTIVATE) via Win32 API."""
    try:
        win.update_idletasks()
        raw_id = win.winfo_id()
        parent_id = user32.GetParent(raw_id)
        hwnd = parent_id if parent_id else raw_id
        if hwnd:
            ex_style = _get_window_long(hwnd, GWL_EXSTYLE)
            new_style = ex_style | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
            if noactivate:
                new_style |= WS_EX_NOACTIVATE
            _set_window_long(hwnd, GWL_EXSTYLE, new_style)
            flags = SWP_SHOWWINDOW | (SWP_NOACTIVATE if noactivate else 0)
            user32.SetWindowPos(hwnd, HWND_TOPMOST, int(x), int(y), int(w), int(h), flags)
    except Exception:
        pass


def _format_duration_ru(total_seconds: int) -> str:
    sec = max(0, int(total_seconds or 0))
    h = sec // 3600
    m = (sec % 3600) // 60
    if h > 0:
        return f"{h} ч {m:02d} мин"
    if m > 0:
        return f"{m} мин"
    return f"{sec} сек"


class OverlayNotifier:
    def __init__(self):
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._running = False
        self._root: tk.Tk | None = None
        self._warning_win: tk.Toplevel | None = None
        self._blocked_win: tk.Toplevel | None = None
        self._warning_after_id = None
        self._open_app_callback = None
        self._last_blocked_shown: dict[str, float] = {}

    def set_open_app_callback(self, callback):
        self._open_app_callback = callback

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._ui_loop, daemon=True, name="NotifierUIThread")
        self._thread.start()

    def stop(self):
        self._running = False
        try:
            self._queue.put(("stop", None))
        except Exception:
            pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def show_warning(self, title: str, message: str, accent_color: str = "#FF9500", duration_ms: int = 8000):
        if not self._running:
            self.start()
        self._queue.put(("warning", {
            "title": str(title or "Screen Time"),
            "message": str(message or ""),
            "accent_color": str(accent_color or "#FF9500"),
            "duration_ms": int(duration_ms or 8000),
        }))

    def show_blocked(
        self,
        app_name: str,
        exe_name: str,
        limit_minutes: int,
        used_seconds: int,
        reason: str = "daily_limit",
    ):
        exe_key = (exe_name or "").lower().strip()
        now = time.time()
        if exe_key and (now - self._last_blocked_shown.get(exe_key, 0.0) < 2.0):
            return
        if exe_key:
            self._last_blocked_shown[exe_key] = now

        if not self._running:
            self.start()
        self._queue.put(("blocked", {
            "app_name": str(app_name or exe_name or "Приложение"),
            "exe_name": str(exe_name or ""),
            "limit_minutes": int(limit_minutes or 0),
            "used_seconds": int(used_seconds or 0),
            "reason": str(reason or "daily_limit"),
        }))

    def _ui_loop(self):
        try:
            self._root = tk.Tk()
            self._root.withdraw()
            self._root.attributes("-alpha", 0.0)
            self._root.after(120, self._poll_queue)
            self._root.mainloop()
        except Exception:
            pass
        finally:
            self._root = None
            self._warning_win = None
            self._blocked_win = None

    def _poll_queue(self):
        if not self._running or not self._root:
            try:
                if self._root:
                    self._root.destroy()
            except Exception:
                pass
            return

        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "stop":
                    self._close_warning()
                    self._close_blocked()
                    try:
                        self._root.quit()
                        self._root.destroy()
                    except Exception:
                        pass
                    return
                elif kind == "warning":
                    self._render_warning(payload)
                elif kind == "blocked":
                    self._render_blocked(payload)
        except queue.Empty:
            pass
        except Exception:
            pass

        if self._running and self._root:
            self._root.after(120, self._poll_queue)

    def _close_warning(self):
        if self._root and self._warning_after_id:
            try:
                self._root.after_cancel(self._warning_after_id)
            except Exception:
                pass
            self._warning_after_id = None
        if self._warning_win:
            try:
                self._warning_win.destroy()
            except Exception:
                pass
            self._warning_win = None

    def _close_blocked(self):
        if self._blocked_win:
            try:
                self._blocked_win.destroy()
            except Exception:
                pass
            self._blocked_win = None

    def _render_warning(self, data: dict):
        if not self._root:
            return
        self._close_warning()

        win = tk.Toplevel(self._root)
        self._warning_win = win
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#2c2c34")

        w, h = 384, 108
        sw = win.winfo_screenwidth()
        x = max(16, sw - w - 20)
        y = 24
        win.geometry(f"{w}x{h}+{x}+{y}")

        # Outer border container
        card = tk.Frame(win, bg="#1c1c22", bd=0, highlightthickness=1, highlightbackground="#3a3a44")
        card.pack(fill="both", expand=True)

        # Left accent stripe
        stripe = tk.Frame(card, bg=data["accent_color"], width=5)
        stripe.pack(side="left", fill="y")

        body = tk.Frame(card, bg="#1c1c22", padx=12, pady=10)
        body.pack(side="left", fill="both", expand=True)

        top_row = tk.Frame(body, bg="#1c1c22")
        top_row.pack(fill="x")

        title_lbl = tk.Label(
            top_row,
            text=data["title"],
            font=("Segoe UI", 11, "bold"),
            fg="#FFFFFF",
            bg="#1c1c22",
            anchor="w",
        )
        title_lbl.pack(side="left", fill="x", expand=True)

        close_btn = tk.Button(
            top_row,
            text="×",
            font=("Segoe UI", 12, "bold"),
            fg="#8E8E93",
            bg="#1c1c22",
            activeforeground="#FFFFFF",
            activebackground="#2c2c36",
            bd=0,
            cursor="hand2",
            command=self._close_warning,
            padx=4,
            pady=0,
        )
        close_btn.pack(side="right")

        msg_lbl = tk.Label(
            body,
            text=data["message"],
            font=("Segoe UI", 9),
            fg="#D1D1D6",
            bg="#1c1c22",
            justify="left",
            anchor="nw",
            wraplength=330,
        )
        msg_lbl.pack(fill="both", expand=True, pady=(4, 0))

        _apply_topmost_noactivate(win, x, y, w, h, noactivate=True)

        try:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass

        self._warning_after_id = self._root.after(data["duration_ms"], self._close_warning)

    def _render_blocked(self, data: dict):
        if not self._root:
            return
        self._close_blocked()

        win = tk.Toplevel(self._root)
        self._blocked_win = win
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        reason = data.get("reason", "daily_limit")
        app_name = data["app_name"]
        limit_mins = int(data.get("limit_minutes", 0) or 0)
        if reason == "focus_mode":
            icon_char = "🎯"
            accent = "#5856D6"
            head_text = "Режим фокуса активен"
            desc_text = f"«{app_name}» временно заблокировано Focus Shield до окончания фокус-сессии."
        elif reason == "downtime":
            icon_char = "🌙"
            accent = "#AF52DE"
            head_text = "Тихие часы активны"
            desc_text = f"«{app_name}» заблокировано по расписанию «Тихих часов»."
        elif reason == "category_limit":
            icon_char = "⏳"
            accent = "#FF453A"
            head_text = "Лимит категории исчерпан"
            desc_text = f"Достигнут общий дневной лимит категории ({limit_mins} мин). «{app_name}» недоступно до 00:00."
        else:
            icon_char = "⏳"
            accent = "#FF453A"
            head_text = "Время вышло"
            limit_str = _format_duration_ru(limit_mins * 60)
            desc_text = f"Дневной лимит ({limit_str}) исчерпан.\nПриложение заблокировано до 00:00."

        win.configure(bg=accent)
        w, h = 440, 276
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        x = max(16, (sw - w) // 2)
        y = max(16, (sh - h) // 2)
        win.geometry(f"{w}x{h}+{x}+{y}")

        card = tk.Frame(win, bg="#18181d", bd=0, highlightthickness=2, highlightbackground=accent)
        card.pack(fill="both", expand=True)

        inner = tk.Frame(card, bg="#18181d", padx=24, pady=20)
        inner.pack(fill="both", expand=True)

        icon_lbl = tk.Label(inner, text=icon_char, font=("Segoe UI Emoji", 26), fg=accent, bg="#18181d")
        icon_lbl.pack(pady=(0, 4))

        head_lbl = tk.Label(inner, text=head_text, font=("Segoe UI", 15, "bold"), fg="#FFFFFF", bg="#18181d")
        head_lbl.pack()

        app_lbl = tk.Label(
            inner,
            text=f"{app_name}  ({data['exe_name']})" if data["exe_name"] else app_name,
            font=("Segoe UI", 10, "bold"),
            fg="#FF9F0A",
            bg="#18181d",
        )
        app_lbl.pack(pady=(4, 8))

        desc_lbl = tk.Label(
            inner,
            text=desc_text,
            font=("Segoe UI", 10),
            fg="#D1D1D6",
            bg="#18181d",
            justify="center",
            wraplength=380,
        )
        desc_lbl.pack(pady=(0, 16))

        btn_row = tk.Frame(inner, bg="#18181d")
        btn_row.pack(fill="x", pady=(4, 0))

        def _on_open_st():
            self._close_blocked()
            if self._open_app_callback:
                threading.Thread(target=self._open_app_callback, daemon=True).start()

        open_btn = tk.Button(
            btn_row,
            text="Открыть Screen Time",
            font=("Segoe UI", 10, "bold"),
            fg="#FFFFFF",
            bg="#007AFF",
            activeforeground="#FFFFFF",
            activebackground="#0062CC",
            bd=0,
            cursor="hand2",
            padx=14,
            pady=7,
            command=_on_open_st,
        )
        open_btn.pack(side="left", expand=True, fill="x", padx=(0, 6))

        ok_btn = tk.Button(
            btn_row,
            text="Понятно",
            font=("Segoe UI", 10, "bold"),
            fg="#FFFFFF",
            bg="#2c2c34",
            activeforeground="#FFFFFF",
            activebackground="#3a3a44",
            bd=0,
            cursor="hand2",
            padx=14,
            pady=7,
            command=self._close_blocked,
        )
        ok_btn.pack(side="right", expand=True, fill="x", padx=(6, 0))

        _apply_topmost_noactivate(win, x, y, w, h, noactivate=False)

        try:
            winsound.MessageBeep(winsound.MB_ICONHAND)
        except Exception:
            pass
