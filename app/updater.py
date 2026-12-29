"""
OTA Auto-Update Manager for Screen Time (v4.1.0+).
Checks Cloudflare Worker /api/releases/latest, streams installer with SHA-256 verification,
and launches silent Inno Setup update before exiting cleanly.
"""

import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import certifi

from app.database import get_setting
from app.paths import get_data_dir, is_frozen, is_portable
from app.version import APP_VERSION, is_newer_version

DEFAULT_SERVER_URL = "https://screentime-friends.geolabauthkey.workers.dev"
GITHUB_LATEST_URL = "https://github.com/srazhadin/ScreenTime/releases/latest/download/latest.json"
USER_AGENT = f"ScreenTimeDesktop/{APP_VERSION}"


class UpdateManager:
    def __init__(self, notifier=None, on_quit_callback=None):
        self._notifier = notifier
        self._on_quit_callback = on_quit_callback
        self._stop_event = threading.Event()
        self._thread = None
        self._dl_thread = None
        self._lock = threading.Lock()
        self._ssl_ctx = ssl.create_default_context(cafile=certifi.where())

        self._state = "idle"  # idle | checking | available | up_to_date | downloading | verifying | installing | error
        self._available_update = None
        self._progress_percent = 0
        self._downloaded_bytes = 0
        self._total_bytes = 0
        self._error = ""
        self._notified_version = ""

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="UpdaterThread", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run_loop(self):
        # Wait 12 seconds after startup so UI finishes loading
        if self._stop_event.wait(12.0):
            return
        while not self._stop_event.is_set():
            try:
                if get_setting("auto_check_updates", "1") == "1":
                    self.check_for_updates(notify_if_new=True)
            except Exception as exc:
                self._error = str(exc)
            # Re-check every 6 hours
            if self._stop_event.wait(21600.0):
                break

    def _get_server_url(self) -> str:
        url = (get_setting("friend_server_url", DEFAULT_SERVER_URL) or DEFAULT_SERVER_URL).strip().rstrip("/")
        return url or DEFAULT_SERVER_URL

    def get_status(self) -> dict:
        with self._lock:
            return {
                "current_version": APP_VERSION,
                "is_portable": is_portable(),
                "state": self._state,
                "available_update": self._available_update,
                "progress_percent": self._progress_percent,
                "downloaded_bytes": self._downloaded_bytes,
                "total_bytes": self._total_bytes,
                "error": self._error,
            }

    def _fetch_latest_manifest(self) -> dict | None:
        last_err = None
        for url in (GITHUB_LATEST_URL, f"{self._get_server_url()}/api/releases/latest"):
            req = urllib.request.Request(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=12.0, context=self._ssl_ctx) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                    rel = data.get("release") if isinstance(data, dict) and "release" in data else data
                    if isinstance(rel, dict) and rel.get("version") and rel.get("download_url"):
                        return rel
            except Exception as exc:
                last_err = exc
        if last_err:
            raise last_err
        return None

    def check_for_updates(self, notify_if_new: bool = False) -> dict:
        with self._lock:
            if self._state in ("downloading", "verifying", "installing"):
                return self.get_status()
            self._state = "checking"
            self._error = ""

        try:
            rel = self._fetch_latest_manifest()
        except Exception as exc:
            with self._lock:
                self._state = "error"
                self._error = f"Не удалось проверить обновления: {exc}"
            return self.get_status()

        if rel and rel.get("version") and is_newer_version(rel["version"], APP_VERSION):
            with self._lock:
                self._available_update = rel
                self._state = "available"
                should_notify = notify_if_new and (self._notified_version != rel["version"])
                if should_notify:
                    self._notified_version = rel["version"]

            if should_notify and self._notifier:
                try:
                    self._notifier.show_warning(
                        f"Доступно обновление v{rel['version']}",
                        "Откройте «Экранное время» чтобы обновиться в 1 клик.",
                        accent_color="#34C759",
                    )
                except Exception:
                    pass
        else:
            with self._lock:
                self._available_update = None
                self._state = "up_to_date"

        return self.get_status()

    def verify_installer_sha256(self, file_path: str, expected_sha256: str) -> bool:
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest().lower() == (expected_sha256 or "").strip().lower()

    def start_download_and_install(self) -> dict:
        with self._lock:
            if self._state in ("downloading", "verifying", "installing"):
                return {"status": "already_running", "state": self._state}
            rel = self._available_update
            if not rel or not rel.get("download_url"):
                return {"status": "error", "message": "Нет доступного обновления"}
            self._state = "downloading"
            self._progress_percent = 0
            self._downloaded_bytes = 0
            self._total_bytes = int(rel.get("size_bytes") or 0)
            self._error = ""

        self._dl_thread = threading.Thread(
            target=self._download_and_install_worker,
            args=(dict(rel),),
            name="UpdateDownloadThread",
            daemon=True,
        )
        self._dl_thread.start()
        return {"status": "started"}

    def _download_and_install_worker(self, rel: dict):
        pocket_mode = is_portable() and bool(rel.get("pocket_download_url")) and bool(rel.get("pocket_sha256"))
        dl_url = rel["pocket_download_url"] if pocket_mode else rel["download_url"]
        expected_size = int((rel.get("pocket_size_bytes") if pocket_mode else rel.get("size_bytes")) or 0)
        expected_sha = (rel.get("pocket_sha256") if pocket_mode else rel.get("sha256")) or ""

        updates_dir = os.path.join(get_data_dir(), "updates")
        os.makedirs(updates_dir, exist_ok=True)
        default_name = f"ScreenTime_Pocket_v{rel['version']}.exe" if pocket_mode else f"ScreenTime_Setup_v{rel['version']}.exe"
        raw_name = rel.get("pocket_filename") if pocket_mode else rel.get("filename")
        filename = os.path.basename(raw_name or default_name)
        dest_path = os.path.join(updates_dir, filename)
        tmp_path = dest_path + ".part"

        req = urllib.request.Request(
            dl_url,
            headers={"User-Agent": USER_AGENT},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=180.0, context=self._ssl_ctx) as resp:
                total = int(resp.headers.get("Content-Length") or expected_size or 0)
                downloaded = 0
                with open(tmp_path, "wb") as out_f:
                    while not self._stop_event.is_set():
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out_f.write(chunk)
                        downloaded += len(chunk)
                        pct = int(min(100, (downloaded / total * 100))) if total > 0 else 0
                        with self._lock:
                            self._downloaded_bytes = downloaded
                            self._total_bytes = total
                            self._progress_percent = pct

            if self._stop_event.is_set():
                return

            with self._lock:
                self._state = "verifying"
                self._progress_percent = 100

            if not self.verify_installer_sha256(tmp_path, expected_sha):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
                with self._lock:
                    self._state = "error"
                    self._error = "Ошибка проверки контрольной суммы SHA-256"
                return

            if os.path.exists(dest_path):
                try:
                    os.remove(dest_path)
                except Exception:
                    pass
            os.replace(tmp_path, dest_path)

            with self._lock:
                self._state = "installing"

            if pocket_mode and is_frozen():
                current_exe = os.path.abspath(sys.executable)
                bat_path = os.path.join(tempfile.gettempdir(), "screentime_pocket_update.cmd")
                bat_content = (
                    "@echo off\r\n"
                    "timeout /t 2 /nobreak >nul\r\n"
                    f'move /y "{dest_path}" "{current_exe}" >nul 2>&1\r\n'
                    f'if errorlevel 1 copy /y "{dest_path}" "{current_exe}" >nul\r\n'
                    f'start "" "{current_exe}"\r\n'
                    'del "%~f0"\r\n'
                )
                with open(bat_path, "w", encoding="utf-8") as bf:
                    bf.write(bat_content)
                subprocess.Popen(
                    ["cmd.exe", "/c", bat_path],
                    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW,
                    close_fds=True,
                )
            else:
                # Launch Inno Setup installer silently and auto-relaunch app after install
                subprocess.Popen(
                    [
                        dest_path,
                        "/VERYSILENT",
                        "/SUPPRESSMSGBOXES",
                        "/NORESTART",
                        "/CLOSEAPPLICATIONS",
                        "/FORCECLOSEAPPLICATIONS",
                    ],
                    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                    close_fds=True,
                )

            time.sleep(0.8)
            if self._on_quit_callback:
                self._on_quit_callback()
        except Exception as exc:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except Exception:
                pass
            with self._lock:
                self._state = "error"
                self._error = f"Ошибка загрузки обновления: {exc}"
