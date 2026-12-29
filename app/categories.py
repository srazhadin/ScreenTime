"""
Application category and display name mappings.
iOS Screen Time style category definitions and color palette.
"""

# Apple iOS Screen Time Category Definitions
CATEGORIES = {
    "browsers": {
        "id": "browsers",
        "name": "Браузеры",
        "color": "#007AFF",       # iOS Blue
        "icon": "globe",
    },
    "development": {
        "id": "development",
        "name": "Разработка",
        "color": "#FF9500",       # iOS Orange
        "icon": "code",
    },
    "social": {
        "id": "social",
        "name": "Общение",
        "color": "#34C759",       # iOS Green
        "icon": "chat",
    },
    "entertainment": {
        "id": "entertainment",
        "name": "Медиа и видео",
        "color": "#AF52DE",       # iOS Purple
        "icon": "film",
    },
    "games": {
        "id": "games",
        "name": "Игры",
        "color": "#FF2D55",       # iOS Pink/Red
        "icon": "gamepad",
    },
    "productivity": {
        "id": "productivity",
        "name": "Продуктивность",
        "color": "#5856D6",       # iOS Indigo
        "icon": "briefcase",
    },
    "system": {
        "id": "system",
        "name": "Система и файлы",
        "color": "#8E8E93",       # iOS Gray
        "icon": "cpu",
    },
    "other": {
        "id": "other",
        "name": "Другое",
        "color": "#64D2FF",       # iOS Cyan
        "icon": "grid",
    },
}

# Known applications mapping
KNOWN_APPS = {
    # Browsers
    "chrome.exe": {"name": "Google Chrome", "category": "browsers"},
    "msedge.exe": {"name": "Microsoft Edge", "category": "browsers"},
    "firefox.exe": {"name": "Mozilla Firefox", "category": "browsers"},
    "opera.exe": {"name": "Opera", "category": "browsers"},
    "brave.exe": {"name": "Brave Browser", "category": "browsers"},
    "yandex.exe": {"name": "Яндекс Браузер", "category": "browsers"},
    "vivaldi.exe": {"name": "Vivaldi", "category": "browsers"},
    "arc.exe": {"name": "Arc Browser", "category": "browsers"},
    "tor.exe": {"name": "Tor Browser", "category": "browsers"},

    # Development
    "code.exe": {"name": "Visual Studio Code", "category": "development"},
    "devenv.exe": {"name": "Visual Studio", "category": "development"},
    "pycharm64.exe": {"name": "PyCharm", "category": "development"},
    "idea64.exe": {"name": "IntelliJ IDEA", "category": "development"},
    "webstorm64.exe": {"name": "WebStorm", "category": "development"},
    "rider64.exe": {"name": "JetBrains Rider", "category": "development"},
    "clion64.exe": {"name": "CLion", "category": "development"},
    "sublime_text.exe": {"name": "Sublime Text", "category": "development"},
    "notepad++.exe": {"name": "Notepad++", "category": "development"},
    "windowsterminal.exe": {"name": "Windows Terminal", "category": "development"},
    "wt.exe": {"name": "Windows Terminal", "category": "development"},
    "cmd.exe": {"name": "Командная строка", "category": "development"},
    "powershell.exe": {"name": "PowerShell", "category": "development"},
    "pwsh.exe": {"name": "PowerShell 7", "category": "development"},
    "git-bash.exe": {"name": "Git Bash", "category": "development"},
    "postman.exe": {"name": "Postman", "category": "development"},
    "dbeaver.exe": {"name": "DBeaver", "category": "development"},
    "datagrip64.exe": {"name": "DataGrip", "category": "development"},
    "docker desktop.exe": {"name": "Docker Desktop", "category": "development"},
    "unity.exe": {"name": "Unity Editor", "category": "development"},
    "unrealeditor.exe": {"name": "Unreal Engine", "category": "development"},
    "godot.exe": {"name": "Godot Engine", "category": "development"},
    "antigravity.exe": {"name": "Antigravity", "category": "development"},
    "stabilitymatrix.exe": {"name": "Stability Matrix", "category": "development"},

    # Social & Communication
    "telegram.exe": {"name": "Telegram", "category": "social"},
    "discord.exe": {"name": "Discord", "category": "social"},
    "whatsapp.exe": {"name": "WhatsApp", "category": "social"},
    "whatsapp.root.exe": {"name": "WhatsApp", "category": "social"},
    "slack.exe": {"name": "Slack", "category": "social"},
    "teams.exe": {"name": "Microsoft Teams", "category": "social"},
    "ms-teams.exe": {"name": "Microsoft Teams", "category": "social"},
    "skype.exe": {"name": "Skype", "category": "social"},
    "zoom.exe": {"name": "Zoom", "category": "social"},
    "viber.exe": {"name": "Viber", "category": "social"},
    "vk.exe": {"name": "ВКонтакте", "category": "social"},

    # Media & Entertainment
    "spotify.exe": {"name": "Spotify", "category": "entertainment"},
    "vlc.exe": {"name": "VLC Media Player", "category": "entertainment"},
    "mpc-hc64.exe": {"name": "Media Player Classic", "category": "entertainment"},
    "potplayer64.exe": {"name": "PotPlayer", "category": "entertainment"},
    "netflix.exe": {"name": "Netflix", "category": "entertainment"},
    "yandexmusic.exe": {"name": "Яндекс Музыка", "category": "entertainment"},
    "aimp.exe": {"name": "AIMP", "category": "entertainment"},
    "foobar2000.exe": {"name": "foobar2000", "category": "entertainment"},
    "obs64.exe": {"name": "OBS Studio", "category": "entertainment"},
    "afterfx.exe": {"name": "Adobe After Effects", "category": "entertainment"},
    "premiere.exe": {"name": "Adobe Premiere Pro", "category": "entertainment"},
    "photoshop.exe": {"name": "Adobe Photoshop", "category": "productivity"},
    "illustrator.exe": {"name": "Adobe Illustrator", "category": "productivity"},
    "figma.exe": {"name": "Figma", "category": "productivity"},
    "blender.exe": {"name": "Blender", "category": "productivity"},

    # Productivity & Office
    "notion.exe": {"name": "Notion", "category": "productivity"},
    "obsidian.exe": {"name": "Obsidian", "category": "productivity"},
    "winword.exe": {"name": "Microsoft Word", "category": "productivity"},
    "excel.exe": {"name": "Microsoft Excel", "category": "productivity"},
    "powerpnt.exe": {"name": "Microsoft PowerPoint", "category": "productivity"},
    "outlook.exe": {"name": "Microsoft Outlook", "category": "productivity"},
    "onenote.exe": {"name": "Microsoft OneNote", "category": "productivity"},
    "acrobat.exe": {"name": "Adobe Acrobat", "category": "productivity"},
    "evernote.exe": {"name": "Evernote", "category": "productivity"},
    "trello.exe": {"name": "Trello", "category": "productivity"},
    "todoist.exe": {"name": "Todoist", "category": "productivity"},
    "fusion360.exe": {"name": "Autodesk Fusion", "category": "productivity"},
    "rhino.exe": {"name": "Rhino 3D", "category": "productivity"},
    "gemini.exe": {"name": "Gemini", "category": "productivity"},

    # Games & Launchers
    "steam.exe": {"name": "Steam", "category": "games"},
    "steamwebhelper.exe": {"name": "Steam", "category": "games"},
    "epicgameslauncher.exe": {"name": "Epic Games Launcher", "category": "games"},
    "riotclientservices.exe": {"name": "Riot Games", "category": "games"},
    "leagueclient.exe": {"name": "League of Legends", "category": "games"},
    "valorant.exe": {"name": "Valorant", "category": "games"},
    "cs2.exe": {"name": "Counter-Strike 2", "category": "games"},
    "dota2.exe": {"name": "Dota 2", "category": "games"},
    "gta5.exe": {"name": "GTA V", "category": "games"},
    "minecraft.exe": {"name": "Minecraft", "category": "games"},
    "tlauncher.exe": {"name": "TLauncher Minecraft", "category": "games"},
    "javaw.exe": {"name": "Minecraft / Java Game", "category": "games"},
    "battle.net.exe": {"name": "Battle.net", "category": "games"},
    "genshinimpact.exe": {"name": "Genshin Impact", "category": "games"},
    "beamng.drive.x64.exe": {"name": "BeamNG.drive", "category": "games"},
    "aces.exe": {"name": "War Thunder", "category": "games"},

    # System & Utilities
    "explorer.exe": {"name": "Проводник", "category": "system"},
    "taskmgr.exe": {"name": "Диспетчер задач", "category": "system"},
    "systemsettings.exe": {"name": "Параметры Windows", "category": "system"},
    "control.exe": {"name": "Панель управления", "category": "system"},
    "regedit.exe": {"name": "Редактор реестра", "category": "system"},
    "7zfm.exe": {"name": "7-Zip", "category": "system"},
    "winrar.exe": {"name": "WinRAR", "category": "system"},
    "calc.exe": {"name": "Калькулятор", "category": "system"},
    "calculatorapp.exe": {"name": "Калькулятор", "category": "system"},
    "notepad.exe": {"name": "Блокнот", "category": "system"},
    "snippingtool.exe": {"name": "Ножницы", "category": "system"},
    "rainmeter.exe": {"name": "Rainmeter", "category": "system"},
}


def get_app_info(exe_name: str, window_title: str = "") -> dict:
    """Return friendly name, category, and color for an application."""
    lower_exe = (exe_name or "").lower().strip()
    
    if lower_exe in KNOWN_APPS:
        item = KNOWN_APPS[lower_exe]
        cat_id = item["category"]
        category_meta = CATEGORIES.get(cat_id, CATEGORIES["other"])
        return {
            "exe": lower_exe,
            "name": item["name"],
            "category_id": cat_id,
            "category_name": category_meta["name"],
            "category_color": category_meta["color"],
            "category_icon": category_meta["icon"],
        }

    # Guess category based on keywords in exe name or window title
    clean_name = exe_name.rsplit(".", 1)[0].replace("-", " ").replace("_", " ").title() if exe_name else "Неизвестно"
    
    cat_id = "other"
    lower_title = window_title.lower() if window_title else ""

    if any(k in lower_exe for k in ["browser", "web", "surf", "nav"]):
        cat_id = "browsers"
    elif any(k in lower_exe for k in ["code", "dev", "studio", "term", "edit", "git", "sql"]):
        cat_id = "development"
    elif any(k in lower_exe for k in ["chat", "msg", "talk", "voice", "meet"]):
        cat_id = "social"
    elif any(k in lower_exe for k in ["game", "play", "sim"]):
        cat_id = "games"
    elif any(k in lower_exe for k in ["player", "video", "music", "audio", "stream", "media"]):
        cat_id = "entertainment"
    elif any(k in lower_exe for k in ["office", "doc", "sheet", "pdf", "note", "draw"]):
        cat_id = "productivity"
    elif any(k in lower_exe for k in ["win", "host", "sys", "service", "tray", "mgr"]):
        cat_id = "system"

    category_meta = CATEGORIES.get(cat_id, CATEGORIES["other"])
    return {
        "exe": lower_exe,
        "name": clean_name,
        "category_id": cat_id,
        "category_name": category_meta["name"],
        "category_color": category_meta["color"],
        "category_icon": category_meta["icon"],
    }
