"""
Browser website / web-app extraction from recorded window titles.
Groups Chrome, Edge, Firefox, Yandex, Brave, Opera, Vivaldi, and Arc titles
into clean site entries without external network calls or browser extensions.
"""

import hashlib
import re

BROWSER_EXES = {
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "opera.exe",
    "brave.exe",
    "yandex.exe",
    "vivaldi.exe",
    "arc.exe",
    "tor.exe",
}

_UNREAD_RE = re.compile(r"^\(\d+\+?\)\s*")
_BROWSER_SUFFIX_RE = re.compile(
    r"(?:\u200b|\s)*[-—–]\s*(?:"
    r"Google Chrome|Mozilla Firefox|Microsoft Edge|Яндекс\s*Браузер|Yandex Browser|"
    r"Opera(?: GX)?|Brave|Vivaldi|Arc|Tor Browser"
    r")(?:\s*\([^)]*\))?\s*$",
    re.IGNORECASE,
)

_IGNORED_TITLES = {
    "",
    "новая вкладка",
    "new tab",
    "настройки",
    "settings",
    "загрузки",
    "downloads",
    "расширения",
    "extensions",
    "история",
    "history",
    "без имени",
    "untitled",
}

_SITE_RULES = [
    (("youtube",), "youtube", "YouTube", "#FF0000"),
    (("twitch",), "twitch", "Twitch", "#9146FF"),
    (("google таблицы", "google sheets"), "google_sheets", "Google Таблицы", "#34A853"),
    (("google документы", "google docs"), "google_docs", "Google Документы", "#4285F4"),
    (("google презентации", "google slides"), "google_slides", "Google Презентации", "#FBBC04"),
    (("google диск", "google drive"), "google_drive", "Google Диск", "#0F9D58"),
    (("gmail",), "gmail", "Gmail", "#EA4335"),
    (("whatsapp",), "whatsapp_web", "WhatsApp Web", "#25D366"),
    (("telegram",), "telegram_web", "Telegram Web", "#26A5E4"),
    (("threads",), "threads", "Threads", "#A1A1AA"),
    (("instagram",), "instagram", "Instagram", "#E1306C"),
    (("вконтакте", "vk.com", "vk video", "vk клипы"), "vk", "ВКонтакте", "#0077FF"),
    (("github",), "github", "GitHub", "#8B5CF6"),
    (("chatgpt", "openai"), "chatgpt", "ChatGPT", "#10A37F"),
    (("gemini",), "gemini", "Google Gemini", "#4E8CFF"),
    (("claude",), "claude", "Claude", "#D97757"),
    (("reddit",), "reddit", "Reddit", "#FF4500"),
    (("tiktok",), "tiktok", "TikTok", "#FF2D55"),
    (("netflix",), "netflix", "Netflix", "#E50914"),
    (("кинопоиск", "kinopoisk"), "kinopoisk", "Кинопоиск", "#FF6600"),
    (("figma",), "figma", "Figma", "#A259FF"),
    (("notion",), "notion", "Notion", "#9CA3AF"),
    (("stack overflow",), "stackoverflow", "Stack Overflow", "#F48024"),
    (("wikipedia", "википедия"), "wikipedia", "Википедия", "#8E8E93"),
    (("google поиск", "поиск в google", "- google search"), "google_search", "Google Поиск", "#4285F4"),
    (("яндекс", "yandex"), "yandex", "Яндекс", "#FC3F1D"),
    (("localhost", "127.0.0.1"), "localhost", "Localhost (Dev)", "#FF9500"),
]

_FALLBACK_COLORS = [
    "#007AFF",
    "#5856D6",
    "#AF52DE",
    "#34C759",
    "#FF9500",
    "#64D2FF",
    "#FF2D55",
    "#30B0C7",
]


def extract_site_info(window_title: str) -> dict | None:
    """Extract normalized site {id, name, color} from a browser window title."""
    raw = (window_title or "").strip()
    if not raw:
        return None

    clean = _UNREAD_RE.sub("", raw).strip()
    clean = _BROWSER_SUFFIX_RE.sub("", clean).strip()
    clean = clean.replace("\u200b", "").strip()
    if not clean or clean.lower() in _IGNORED_TITLES:
        return None

    lower = clean.lower()
    for patterns, site_id, site_name, color in _SITE_RULES:
        for pat in patterns:
            if pat in lower:
                return {"id": site_id, "name": site_name, "color": color}

    # Fallback: extract concise brand segment from title separators
    brand = ""
    for sep in (" — ", " | ", " • ", " - ", " – "):
        if sep in clean:
            parts = [p.strip() for p in clean.split(sep) if p.strip()]
            if len(parts) >= 2:
                candidate = parts[-1]
                if 2 <= len(candidate) <= 36:
                    brand = candidate
                    break
                first = parts[0]
                if 2 <= len(first) <= 36:
                    brand = first
                    break

    if not brand:
        brand = clean[:32].strip()

    if not brand or brand.lower() in _IGNORED_TITLES:
        return None

    digest = hashlib.md5(brand.lower().encode("utf-8")).hexdigest()
    color = _FALLBACK_COLORS[int(digest[:6], 16) % len(_FALLBACK_COLORS)]
    return {
        "id": f"site_{digest[:10]}",
        "name": brand,
        "color": color,
    }
