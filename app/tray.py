"""
System Tray Icon for Screen Time.
Runs quietly in background, responds to clicks and menu commands.
Properly configures Windows UIPI message filters so Explorer mouse clicks are never blocked.
"""

import ctypes
import threading
from PIL import Image, ImageDraw
import pystray
from pystray import MenuItem as item, Menu

user32 = ctypes.windll.user32

# Allow Taskbar / Explorer (medium integrity) to send messages to our elevated process
def enable_uipi_message_filters():
    messages_to_allow = [
        0x004E,  # WM_NOTIFY (Crucial for pystray mouse notifications!)
        0x0400,  # WM_USER
        0x0201,  # WM_LBUTTONDOWN
        0x0202,  # WM_LBUTTONUP
        0x0203,  # WM_LBUTTONDBLCLK
        0x0204,  # WM_RBUTTONDOWN
        0x0205,  # WM_RBUTTONUP
        0x0206,  # WM_RBUTTONDBLCLK
        0x001A,  # WM_SETTINGCHANGE
    ]
    for msg in messages_to_allow:
        try:
            user32.ChangeWindowMessageFilter(msg, 1)  # MSGFLT_ADD = 1
        except Exception:
            pass


def create_tray_image(is_active=True, is_idle=False):
    """Draw a clean iOS Screen Time hourglass / clock icon."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if not is_active:
        bg_color = (142, 142, 147, 255) # Gray for paused
    elif is_idle:
        bg_color = (255, 149, 0, 255)   # Orange for idle
    else:
        bg_color = (88, 86, 214, 255)   # iOS Indigo for active

    # Rounded circle base
    draw.ellipse([4, 4, 60, 60], fill=bg_color)

    # Hourglass icon
    draw.polygon([(20, 18), (44, 18), (32, 32)], fill=(255, 255, 255, 255))
    draw.polygon([(20, 46), (44, 46), (32, 32)], fill=(255, 255, 255, 255))
    draw.line([(18, 18), (46, 18)], fill=(255, 255, 255, 255), width=3)
    draw.line([(18, 46), (46, 46)], fill=(255, 255, 255, 255), width=3)

    return img


class TrayManager:
    def __init__(self, tracker, on_open_callback, on_quit_callback):
        self.tracker = tracker
        self.on_open = on_open_callback
        self.on_quit = on_quit_callback
        self.icon = None
        self._thread = None
        self._last_title = ""
        enable_uipi_message_filters()

    def _get_status_text(self):
        if self.tracker.is_paused:
            return "Трекинг на паузе"
        if self.tracker.is_idle:
            return f"Отошел ({self.tracker.idle_seconds}с)"
        if self.tracker.current_app_name:
            return f"Активно: {self.tracker.current_app_name}"
        return "Экранное время активно"

    def _create_menu(self):
        return Menu(
            item("Открыть Экранное время", self._on_open_clicked, default=True),
            Menu.SEPARATOR,
            item(lambda text: f"Статус: {self._get_status_text()}", None, enabled=False),
            item(
                lambda text: "Возобновить трекинг" if self.tracker.is_paused else "Приостановить трекинг",
                self._on_toggle_pause
            ),
            Menu.SEPARATOR,
            item("Выход", self._on_quit_clicked)
        )

    def _on_open_clicked(self, icon=None, item=None):
        if self.on_open:
            # Execute in background thread so Win32 message loop is never blocked
            threading.Thread(target=self.on_open, daemon=True, name="TrayOpenThread").start()

    def _on_toggle_pause(self, icon=None, item=None):
        self.tracker.set_pause(not self.tracker.is_paused)
        self.update()

    def _on_quit_clicked(self, icon=None, item=None):
        self.stop()
        if self.on_quit:
            self.on_quit()

    def start(self):
        enable_uipi_message_filters()
        img = create_tray_image(not self.tracker.is_paused, self.tracker.is_idle)
        self.icon = pystray.Icon(
            "ScreenTime",
            img,
            "Экранное время Windows",
            menu=self._create_menu()
        )
        self._thread = threading.Thread(target=self.icon.run, daemon=True, name="TrayThread")
        self._thread.start()

    def update(self):
        if self.icon:
            try:
                new_title = f"Screen Time • {self._get_status_text()}"[:127]
                if new_title != self._last_title:
                    self._last_title = new_title
                    self.icon.title = new_title
            except Exception:
                pass

    def notify(self, title: str, message: str):
        """Display a non-blocking native Windows tray notification."""
        if not self.icon:
            return

        def _send():
            try:
                self.icon.notify(message, title)
            except Exception:
                pass

        threading.Thread(target=_send, daemon=True, name="TrayNotifyThread").start()

    def stop(self):
        if self.icon:
            try:
                self.icon.stop()
            except Exception:
                pass
