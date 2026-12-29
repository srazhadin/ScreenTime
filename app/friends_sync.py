"""
Cloud sync manager for Screen Time v4.0 Friends & Privacy.
Communicates with the Cloudflare Workers + D1 backend using stdlib urllib + certifi TLS,
filtering all snapshots locally via database.build_sanitized_friend_snapshot() before upload.
"""

import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request

import certifi

from app.database import (
    build_sanitized_friend_snapshot,
    get_privacy_catalog,
    get_setting,
    set_setting,
)

DEFAULT_SERVER_URL = "https://screentime-friends.geolabauthkey.workers.dev"
USER_AGENT = "ScreenTimeDesktop/4.0"


class FriendsSyncManager:
    def __init__(self, tracker, notifier=None):
        self._tracker = tracker
        self._notifier = notifier
        self._stop_event = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._ssl_ctx = ssl.create_default_context(cafile=certifi.where())
        self._cached_dashboard = None
        self._last_sync_ts = 0
        self._last_error = ""
        self._sync_in_progress = False

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="FriendsSyncThread", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run_loop(self):
        # Initial quick sync after startup
        time.sleep(2.5)
        while not self._stop_event.is_set():
            try:
                if get_setting("friend_sync_enabled", "1") == "1":
                    self.sync_now(force_push=True)
            except Exception as exc:
                self._last_error = str(exc)
            if self._stop_event.wait(60.0):
                break

    def _get_server_url(self) -> str:
        url = (get_setting("friend_server_url", DEFAULT_SERVER_URL) or DEFAULT_SERVER_URL).strip().rstrip("/")
        return url or DEFAULT_SERVER_URL

    def _http_json(self, method: str, path: str, body: dict | None = None, auth: bool = True, timeout: float = 12.0) -> tuple[int, dict]:
        url = f"{self._get_server_url()}{path}"
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        data_bytes = None
        if body is not None:
            data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        if auth:
            fid = (get_setting("friend_id", "") or "").strip()
            tok = (get_setting("friend_token", "") or "").strip()
            if fid and tok:
                headers["X-Friend-Id"] = fid
                headers["Authorization"] = f"Bearer {tok}"

        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ssl_ctx) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return int(resp.status), (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace") if err.fp else ""
            try:
                parsed = json.loads(raw) if raw else {"error": f"http_{err.code}"}
            except Exception:
                parsed = {"error": f"http_{err.code}", "detail": raw[:200]}
            return int(err.code), parsed
        except Exception as exc:
            return 0, {"error": "network_error", "detail": str(exc)}

    def ensure_registered(self) -> bool:
        fid = (get_setting("friend_id", "") or "").strip()
        tok = (get_setting("friend_token", "") or "").strip()
        if fid and tok:
            return True

        default_name = (get_setting("friend_display_name", "") or "").strip()
        if not default_name:
            try:
                default_name = os.getlogin()
            except Exception:
                default_name = os.environ.get("USERNAME", "Пользователь")
            default_name = (default_name or "Пользователь")[:32]
            set_setting("friend_display_name", default_name)

        avatar = (get_setting("friend_avatar", "🚀") or "🚀").strip()[:8]
        code, data = self._http_json(
            "POST",
            "/api/register",
            {"display_name": default_name, "avatar": avatar},
            auth=False,
        )
        if code in (200, 201) and data.get("friend_id") and data.get("secret_token"):
            set_setting("friend_id", data["friend_id"])
            set_setting("friend_token", data["secret_token"])
            self._last_error = ""
            return True

        self._last_error = data.get("detail") or data.get("error") or "register_failed"
        return False

    def _build_local_profile(self) -> dict:
        return {
            "friend_id": get_setting("friend_id", ""),
            "display_name": get_setting("friend_display_name", "") or "Пользователь",
            "avatar": get_setting("friend_avatar", "🚀") or "🚀",
            "status_text": get_setting("friend_status_text", ""),
            "show_live_app": get_setting("friend_show_live_app", "1") == "1",
            "invisible_mode": get_setting("friend_invisible_mode", "0") == "1",
            "hide_from_total": get_setting("friend_hide_from_total", "0") == "1",
            "sync_enabled": get_setting("friend_sync_enabled", "1") == "1",
        }

    def sync_now(self, force_push: bool = True) -> dict:
        if not self._lock.acquire(blocking=False):
            return self.get_dashboard(force_sync=False)
        try:
            self._sync_in_progress = True
            if not self.ensure_registered():
                return self._build_fallback_dashboard()

            live = None
            try:
                live = self._tracker.get_live_status() if self._tracker else None
            except Exception:
                live = None

            my_snapshot = build_sanitized_friend_snapshot(live)

            if force_push:
                p_code, p_data = self._http_json("POST", "/api/snapshot", my_snapshot, auth=True)
                if p_code == 401:
                    # Re-register cleanly if token/user no longer exists on server
                    set_setting("friend_id", "")
                    set_setting("friend_token", "")
                    if self.ensure_registered():
                        self._http_json("POST", "/api/snapshot", my_snapshot, auth=True)
                elif p_code not in (200, 201):
                    self._last_error = p_data.get("detail") or p_data.get("error") or "push_failed"

            s_code, s_data = self._http_json("GET", "/api/friends/sync", None, auth=True)
            if s_code == 200 and s_data.get("status") == "ok":
                self._last_sync_ts = int(time.time())
                self._last_error = ""
                nudges = s_data.get("nudges") or []
                for n in nudges:
                    self._notify_nudge(n)

                local_prof = self._build_local_profile()
                srv_prof = s_data.get("profile") or {}
                merged_prof = {
                    **local_prof,
                    "friend_id": srv_prof.get("friend_id") or local_prof["friend_id"],
                }

                self._cached_dashboard = {
                    "status": "ok",
                    "online": True,
                    "last_sync_ts": self._last_sync_ts,
                    "last_error": "",
                    "profile": merged_prof,
                    "my_snapshot": my_snapshot,
                    "friends": s_data.get("friends") or [],
                    "incoming_requests": s_data.get("incoming_requests") or [],
                    "outgoing_requests": s_data.get("outgoing_requests") or [],
                    "nudges": nudges,
                }
                return self._cached_dashboard

            self._last_error = s_data.get("detail") or s_data.get("error") or f"sync_http_{s_code}"
            return self._build_fallback_dashboard(my_snapshot=my_snapshot)
        finally:
            self._sync_in_progress = False
            self._lock.release()

    def _notify_nudge(self, nudge: dict):
        if not self._notifier:
            return
        try:
            sender = nudge.get("display_name") or nudge.get("from_id") or "Друг"
            emoji = nudge.get("emoji") or "👋"
            msg = (nudge.get("message") or "").strip()
            body = msg if msg else "Передал(а) привет из Screen Time!"
            self._notifier.show_warning(
                f"{emoji} {sender}",
                body,
                accent_color="#0A84FF",
            )
        except Exception:
            pass

    def _build_fallback_dashboard(self, my_snapshot: dict | None = None) -> dict:
        if my_snapshot is None:
            try:
                live = self._tracker.get_live_status() if self._tracker else None
            except Exception:
                live = None
            my_snapshot = build_sanitized_friend_snapshot(live)

        cached = self._cached_dashboard or {}
        return {
            "status": "offline" if self._last_error else "ok",
            "online": False,
            "last_sync_ts": self._last_sync_ts,
            "last_error": self._last_error,
            "profile": self._build_local_profile(),
            "my_snapshot": my_snapshot,
            "friends": cached.get("friends") or [],
            "incoming_requests": cached.get("incoming_requests") or [],
            "outgoing_requests": cached.get("outgoing_requests") or [],
            "nudges": [],
        }

    def get_dashboard(self, force_sync: bool = False) -> dict:
        if force_sync or self._cached_dashboard is None or (time.time() - self._last_sync_ts) > 45:
            return self.sync_now(force_push=True)
        # Update fresh local snapshot & privacy settings even when returning cached friends list
        try:
            live = self._tracker.get_live_status() if self._tracker else None
        except Exception:
            live = None
        out = dict(self._cached_dashboard)
        out["profile"] = self._build_local_profile()
        out["my_snapshot"] = build_sanitized_friend_snapshot(live)
        return out

    def update_profile(self, cfg: dict) -> dict:
        if "display_name" in cfg:
            val = str(cfg["display_name"] or "").strip()[:32] or "Пользователь"
            set_setting("friend_display_name", val)
        if "avatar" in cfg:
            val = str(cfg["avatar"] or "🚀").strip()[:8] or "🚀"
            set_setting("friend_avatar", val)
        if "status_text" in cfg:
            set_setting("friend_status_text", str(cfg["status_text"] or "").strip()[:60])
        if "show_live_app" in cfg:
            set_setting("friend_show_live_app", "1" if cfg["show_live_app"] else "0")
        if "invisible_mode" in cfg:
            set_setting("friend_invisible_mode", "1" if cfg["invisible_mode"] else "0")
        if "hide_from_total" in cfg:
            set_setting("friend_hide_from_total", "1" if cfg["hide_from_total"] else "0")

        if not self.ensure_registered():
            return {"status": "error", "message": self._last_error or "Нет связи с сервером"}

        payload = {
            "display_name": get_setting("friend_display_name", "Пользователь"),
            "avatar": get_setting("friend_avatar", "🚀"),
            "status_text": get_setting("friend_status_text", ""),
            "show_live_app": get_setting("friend_show_live_app", "1") == "1",
            "invisible_mode": get_setting("friend_invisible_mode", "0") == "1",
        }
        code, data = self._http_json("POST", "/api/profile", payload, auth=True)
        if code == 200:
            self.sync_now(force_push=True)
            return {"status": "ok", "profile": self._build_local_profile()}
        return {"status": "error", "message": data.get("error") or "Не удалось обновить профиль"}

    def send_request(self, target_id: str) -> dict:
        tid = str(target_id or "").strip().upper()
        if not tid:
            return {"status": "error", "message": "Введите ID друга (например, ST-7A9K-4M2P)"}
        if not self.ensure_registered():
            return {"status": "error", "message": "Не удалось подключиться к серверу друзей"}

        code, data = self._http_json("POST", "/api/friends/request", {"target_id": tid}, auth=True)
        if code == 200:
            self.sync_now(force_push=False)
            return {"status": "ok", "result": data.get("status"), "friend": data.get("friend")}
        err = data.get("error", "")
        msg_map = {
            "invalid_target_id": "Неверный ID (или это ваш собственный ID)",
            "user_not_found": "Пользователь с таким ID не найден",
        }
        return {"status": "error", "message": msg_map.get(err, err or "Ошибка отправки заявки")}

    def respond_request(self, requester_id: str, action: str) -> dict:
        if not self.ensure_registered():
            return {"status": "error", "message": "Нет подключения к серверу"}
        code, data = self._http_json(
            "POST",
            "/api/friends/respond",
            {"requester_id": str(requester_id or "").strip().upper(), "action": action},
            auth=True,
        )
        if code == 200:
            self.sync_now(force_push=True)
            return {"status": "ok", "result": data.get("status")}
        return {"status": "error", "message": data.get("error") or "Ошибка обработки заявки"}

    def remove_friend(self, friend_id: str) -> dict:
        if not self.ensure_registered():
            return {"status": "error", "message": "Нет подключения к серверу"}
        code, data = self._http_json(
            "POST",
            "/api/friends/remove",
            {"friend_id": str(friend_id or "").strip().upper()},
            auth=True,
        )
        if code == 200:
            self.sync_now(force_push=False)
            return {"status": "ok"}
        return {"status": "error", "message": data.get("error") or "Не удалось удалить друга"}

    def send_nudge(self, to_id: str, emoji: str = "🔥", message: str = "") -> dict:
        if not self.ensure_registered():
            return {"status": "error", "message": "Нет подключения к серверу"}
        code, data = self._http_json(
            "POST",
            "/api/friends/nudge",
            {
                "to_id": str(to_id or "").strip().upper(),
                "emoji": str(emoji or "👋")[:8],
                "message": str(message or "")[:80],
            },
            auth=True,
        )
        if code == 200:
            return {"status": "ok"}
        if code == 429:
            wait = data.get("retry_after", 60)
            return {"status": "rate_limited", "message": f"Подождите {wait} сек. перед следующей реакцией"}
        return {"status": "error", "message": data.get("error") or "Не удалось отправить реакцию"}
