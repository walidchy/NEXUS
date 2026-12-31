"""Websites and programs by the names people use for them.

This is a list of names, not of sentences. A site that is missing can still be opened by its address, and a
program that is missing is still found under the name it has in the system's own list.
"""

import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Site:
    id: str
    name: str
    address: str
    # Where its own search box leads. `{}` stands for the words.
    search: str = ""
    also: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Program:
    """A program as the system knows it: the names of its files, its package, and an address of its own if it has one. On a
    Mac the file is the name of the program itself, and the package its identifier."""

    id: str
    name: str
    also: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    package: str = ""
    # What starts it when no list mentions it. Only parts of Windows itself have one.
    start: str = ""
    role: str = ""
    # Where the program itself looks for something. `{}` stands for the words.
    search: str = ""


WEB_SEARCH = "https://www.google.com/search?q={}"

SITES: tuple[Site, ...] = (
    Site("google", "Google", "https://www.google.com/", WEB_SEARCH, ("google search", "gogle", "gougle")),
    Site(
        "youtube",
        "YouTube",
        "https://www.youtube.com/",
        "https://www.youtube.com/results?search_query={}",
        ("you tube", "yt", "youtoub", "utube", "yutub", "youtub"),
    ),
    Site("youtube-music", "YouTube Music", "https://music.youtube.com/", "https://music.youtube.com/search?q={}"),
    Site("gmail", "Gmail", "https://mail.google.com/", "https://mail.google.com/mail/u/0/#search/{}", ("google mail",)),
    Site("drive", "Google Drive", "https://drive.google.com/", "https://drive.google.com/drive/search?q={}"),
    Site(
        "maps",
        "Google Maps",
        "https://www.google.com/maps",
        "https://www.google.com/maps/search/{}",
        ("maps", "gmaps"),
    ),
    Site(
        "translate",
        "Google Translate",
        "https://translate.google.com/",
        "https://translate.google.com/?text={}",
        ("translate", "google traduction", "traduction"),
    ),
    Site("google-calendar", "Google Calendar", "https://calendar.google.com/", also=("google agenda",)),
    Site("google-docs", "Google Docs", "https://docs.google.com/document/"),
    Site("google-sheets", "Google Sheets", "https://docs.google.com/spreadsheets/"),
    Site("google-slides", "Google Slides", "https://docs.google.com/presentation/"),
    Site("google-photos", "Google Photos", "https://photos.google.com/", "https://photos.google.com/search/{}"),
    Site("google-meet", "Google Meet", "https://meet.google.com/"),
    Site("classroom", "Google Classroom", "https://classroom.google.com/", also=("classroom",)),
    Site("colab", "Google Colab", "https://colab.research.google.com/", also=("colab",)),
    Site("scholar", "Google Scholar", "https://scholar.google.com/", "https://scholar.google.com/scholar?q={}"),
    Site("gemini", "Gemini", "https://gemini.google.com/"),
    Site("bing", "Bing", "https://www.bing.com/", "https://www.bing.com/search?q={}"),
    Site("duckduckgo", "DuckDuckGo", "https://duckduckgo.com/", "https://duckduckgo.com/?q={}", ("duck duck go",)),
    Site("chatgpt", "ChatGPT", "https://chatgpt.com/", also=("chat gpt", "openai", "chat gipiti")),
    Site("claude", "Claude", "https://claude.ai/"),
    Site("perplexity", "Perplexity", "https://www.perplexity.ai/", "https://www.perplexity.ai/search?q={}"),
    Site("deepseek", "DeepSeek", "https://chat.deepseek.com/", also=("deep seek",)),
    Site(
        "hugging-face",
        "Hugging Face",
        "https://huggingface.co/",
        "https://huggingface.co/search/full-text?q={}",
        ("huggingface",),
    ),
    Site("github", "GitHub", "https://github.com/", "https://github.com/search?q={}", ("git hub", "guithub")),
    Site("gitlab", "GitLab", "https://gitlab.com/"),
    Site(
        "stack-overflow",
        "Stack Overflow",
        "https://stackoverflow.com/",
        "https://stackoverflow.com/search?q={}",
        ("stackoverflow",),
    ),
    Site("mdn", "MDN", "https://developer.mozilla.org/", "https://developer.mozilla.org/en-US/search?q={}"),
    Site("w3schools", "W3Schools", "https://www.w3schools.com/", also=("w3 schools", "w3school")),
    Site("npm", "npm", "https://www.npmjs.com/", "https://www.npmjs.com/search?q={}"),
    Site("pypi", "PyPI", "https://pypi.org/", "https://pypi.org/search/?q={}"),
    Site("packagist", "Packagist", "https://packagist.org/", "https://packagist.org/?query={}"),
    Site("docker-hub", "Docker Hub", "https://hub.docker.com/", "https://hub.docker.com/search?q={}", ("dockerhub",)),
    Site("vercel", "Vercel", "https://vercel.com/dashboard"),
    Site("netlify", "Netlify", "https://app.netlify.com/"),
    Site("supabase", "Supabase", "https://supabase.com/dashboard"),
    Site("firebase", "Firebase", "https://console.firebase.google.com/"),
    Site("cloudflare", "Cloudflare", "https://dash.cloudflare.com/"),
    Site("aws", "AWS", "https://console.aws.amazon.com/", also=("amazon web services",)),
    Site("azure", "Azure", "https://portal.azure.com/"),
    Site("leetcode", "LeetCode", "https://leetcode.com/", also=("leet code",)),
    Site("hackerrank", "HackerRank", "https://www.hackerrank.com/", also=("hacker rank",)),
    Site("kaggle", "Kaggle", "https://www.kaggle.com/", "https://www.kaggle.com/search?q={}"),
    Site("facebook", "Facebook", "https://www.facebook.com/", "https://www.facebook.com/search/top?q={}", ("fb",)),
    Site("instagram", "Instagram", "https://www.instagram.com/", also=("insta", "ig")),
    Site("whatsapp", "WhatsApp", "https://web.whatsapp.com/", also=("whats app", "whatsapp web", "watsap", "wtsp")),
    Site("messenger", "Messenger", "https://www.messenger.com/"),
    Site("x", "X", "https://x.com/", "https://x.com/search?q={}", ("twitter",)),
    Site("tiktok", "TikTok", "https://www.tiktok.com/", "https://www.tiktok.com/search?q={}", ("tik tok",)),
    Site(
        "linkedin",
        "LinkedIn",
        "https://www.linkedin.com/",
        "https://www.linkedin.com/search/results/all/?keywords={}",
        ("linked in",),
    ),
    Site("reddit", "Reddit", "https://www.reddit.com/", "https://www.reddit.com/search/?q={}"),
    Site("discord", "Discord", "https://discord.com/app"),
    Site("telegram", "Telegram", "https://web.telegram.org/"),
    Site("snapchat", "Snapchat", "https://web.snapchat.com/", also=("snap",)),
    Site("pinterest", "Pinterest", "https://www.pinterest.com/", "https://www.pinterest.com/search/pins/?q={}"),
    Site("twitch", "Twitch", "https://www.twitch.tv/", "https://www.twitch.tv/search?term={}"),
    Site("netflix", "Netflix", "https://www.netflix.com/", "https://www.netflix.com/search?q={}"),
    Site("prime-video", "Prime Video", "https://www.primevideo.com/", also=("amazon prime",)),
    Site("disney", "Disney+", "https://www.disneyplus.com/", also=("disney plus",)),
    Site("shahid", "Shahid", "https://shahid.mbc.net/", also=("chahid",)),
    Site("spotify", "Spotify", "https://open.spotify.com/", "https://open.spotify.com/search/{}"),
    Site("deezer", "Deezer", "https://www.deezer.com/", "https://www.deezer.com/search/{}"),
    Site("soundcloud", "SoundCloud", "https://soundcloud.com/", "https://soundcloud.com/search?q={}"),
    Site("anghami", "Anghami", "https://play.anghami.com/"),
    Site(
        "wikipedia",
        "Wikipedia",
        "https://www.wikipedia.org/",
        "https://en.wikipedia.org/w/index.php?search={}",
        ("wiki", "wikipedia encyclopedia"),
    ),
    Site("amazon", "Amazon", "https://www.amazon.com/", "https://www.amazon.com/s?k={}"),
    Site(
        "aliexpress",
        "AliExpress",
        "https://www.aliexpress.com/",
        "https://www.aliexpress.com/wholesale?SearchText={}",
        ("ali express",),
    ),
    Site("ebay", "eBay", "https://www.ebay.com/", "https://www.ebay.com/sch/i.html?_nkw={}"),
    Site("jumia", "Jumia", "https://www.jumia.ma/", "https://www.jumia.ma/catalog/?q={}"),
    Site("avito", "Avito", "https://www.avito.ma/"),
    Site("hespress", "Hespress", "https://www.hespress.com/", "https://www.hespress.com/?s={}"),
    Site("le360", "Le360", "https://fr.le360.ma/"),
    Site("booking", "Booking", "https://www.booking.com/", "https://www.booking.com/searchresults.html?ss={}"),
    Site("airbnb", "Airbnb", "https://www.airbnb.com/"),
    Site("indeed", "Indeed", "https://www.indeed.com/", "https://www.indeed.com/jobs?q={}"),
    Site("rekrute", "Rekrute", "https://www.rekrute.com/"),
    Site("udemy", "Udemy", "https://www.udemy.com/", "https://www.udemy.com/courses/search/?q={}"),
    Site("coursera", "Coursera", "https://www.coursera.org/", "https://www.coursera.org/search?query={}"),
    Site("khan-academy", "Khan Academy", "https://www.khanacademy.org/"),
    Site("freecodecamp", "freeCodeCamp", "https://www.freecodecamp.org/", also=("free code camp",)),
    Site("figma", "Figma", "https://www.figma.com/"),
    Site("canva", "Canva", "https://www.canva.com/"),
    Site("dribbble", "Dribbble", "https://dribbble.com/", "https://dribbble.com/search/{}", ("dribble",)),
    Site("behance", "Behance", "https://www.behance.net/", "https://www.behance.net/search/projects?search={}"),
    Site("unsplash", "Unsplash", "https://unsplash.com/", "https://unsplash.com/s/photos/{}"),
    Site("notion", "Notion", "https://www.notion.so/"),
    Site("trello", "Trello", "https://trello.com/"),
    Site("slack", "Slack", "https://app.slack.com/"),
    Site("zoom", "Zoom", "https://zoom.us/"),
    Site("teams", "Microsoft Teams", "https://teams.microsoft.com/"),
    Site("outlook", "Outlook", "https://outlook.live.com/mail/", also=("hotmail",)),
    Site("onedrive", "OneDrive", "https://onedrive.live.com/", also=("one drive",)),
    Site("icloud", "iCloud", "https://www.icloud.com/"),
    Site("deepl", "DeepL", "https://www.deepl.com/translator"),
    Site("speedtest", "Speedtest", "https://www.speedtest.net/", also=("speed test",)),
    Site("steam", "Steam", "https://store.steampowered.com/", "https://store.steampowered.com/search/?term={}"),
    Site("chess", "Chess.com", "https://www.chess.com/", also=("chess",)),
    Site("lichess", "Lichess", "https://lichess.org/"),
    Site("imdb", "IMDb", "https://www.imdb.com/", "https://www.imdb.com/find/?q={}"),
    Site("hacker-news", "Hacker News", "https://news.ycombinator.com/", "https://hn.algolia.com/?q={}"),
    Site("product-hunt", "Product Hunt", "https://www.producthunt.com/"),
    Site("bbc", "BBC", "https://www.bbc.com/", "https://www.bbc.co.uk/search?q={}"),
    Site("al-jazeera", "Al Jazeera", "https://www.aljazeera.net/", also=("aljazeera",)),
    Site("bein", "beIN Sports", "https://www.beinsports.com/", also=("bein", "bein sport")),
    Site("sofascore", "SofaScore", "https://www.sofascore.com/", also=("sofa score",)),
)

_EXPLORER = ("explorer", "file manager", "my computer", "this pc", "explorateur", "explorateur de fichiers", "ce pc")

_ON_WINDOWS: tuple[Program, ...] = (
    Program("chrome", "Google Chrome", ("chrome", "chrom", "krom", "crome"), ("chrome.exe",), role="browser"),
    Program("edge", "Microsoft Edge", ("edge", "ms edge"), ("msedge.exe",), role="browser"),
    Program("firefox", "Firefox", ("fire fox", "mozilla", "mozilla firefox"), ("firefox.exe",), role="browser"),
    Program("brave", "Brave", ("brave browser",), ("brave.exe",), role="browser"),
    Program("opera", "Opera", ("opera gx", "opera browser"), ("opera.exe",), role="browser"),
    Program("vivaldi", "Vivaldi", (), ("vivaldi.exe",), role="browser"),
    Program(
        "code",
        "Visual Studio Code",
        ("vs code", "vscode", "visual code", "code", "v s code", "vis code", "visual studio kod", "vs"),
        ("code.exe",),
        role="editor",
    ),
    Program("cursor", "Cursor", (), ("cursor.exe",), role="editor"),
    Program("windsurf", "Windsurf", (), ("windsurf.exe",), role="editor"),
    Program("subl", "Sublime Text", ("sublime",), ("sublime_text.exe",), role="editor"),
    Program("notepad++", "Notepad++", ("notepad plus plus", "notepad plus"), ("notepad++.exe",)),
    Program("visual-studio", "Visual Studio", (), ("devenv.exe",)),
    Program("idea", "IntelliJ IDEA", ("intellij", "idea"), ("idea64.exe",), role="editor"),
    Program("pycharm", "PyCharm", ("py charm",), ("pycharm64.exe",), role="editor"),
    Program("webstorm", "WebStorm", ("web storm",), ("webstorm64.exe",), role="editor"),
    Program("phpstorm", "PhpStorm", ("php storm",), ("phpstorm64.exe",), role="editor"),
    Program("android-studio", "Android Studio", (), ("studio64.exe",), role="editor"),
    Program("github-desktop", "GitHub Desktop", (), ("githubdesktop.exe",)),
    Program("postman", "Postman", (), ("postman.exe",)),
    Program("docker-desktop", "Docker Desktop", (), ("docker desktop.exe",)),
    Program("xampp", "XAMPP Control Panel", ("xampp", "xamp", "xampp control"), ("xampp-control.exe",)),
    Program("wamp", "WampServer", ("wamp", "wampserver64"), ("wampmanager.exe",)),
    Program("laragon", "Laragon", (), ("laragon.exe",)),
    Program("mysql-workbench", "MySQL Workbench", ("workbench",), ("mysqlworkbench.exe",)),
    Program("pgadmin", "pgAdmin", ("pg admin", "pgadmin 4"), ("pgadmin4.exe",)),
    Program("figma-app", "Figma", (), ("figma.exe",)),
    Program("word", "Word", ("microsoft word", "ms word"), ("winword.exe",)),
    Program("excel", "Excel", ("microsoft excel", "ms excel"), ("excel.exe",)),
    Program("powerpoint", "PowerPoint", ("microsoft powerpoint", "power point", "ppt"), ("powerpnt.exe",)),
    Program("outlook-app", "Outlook", ("microsoft outlook",), ("outlook.exe", "olk.exe")),
    Program("onenote", "OneNote", ("one note",), ("onenote.exe",)),
    Program("teams-app", "Microsoft Teams", ("teams",), ("ms-teams.exe", "teams.exe")),
    Program("photoshop", "Adobe Photoshop", ("photoshop",), ("photoshop.exe",)),
    Program("illustrator", "Adobe Illustrator", ("illustrator",), ("illustrator.exe",)),
    Program("premiere", "Adobe Premiere Pro", ("premiere", "premiere pro"), ("adobe premiere pro.exe",)),
    Program("after-effects", "Adobe After Effects", ("after effects",), ("afterfx.exe",)),
    Program("acrobat", "Adobe Acrobat", ("acrobat", "adobe reader", "acrobat reader"), ("acrobat.exe", "acrord32.exe")),
    Program(
        "spotify-app",
        "Spotify",
        ("spotifi",),
        ("spotify.exe",),
        "SpotifyAB.SpotifyMusic",
        search="spotify:search:{}",
    ),
    Program("discord-app", "Discord", (), ("discord.exe",)),
    Program("whatsapp-app", "WhatsApp", ("whats app", "watsap", "wtsp"), ("whatsapp.exe",), "5319275A.WhatsAppDesktop"),
    Program("telegram-app", "Telegram", ("telegram desktop",), ("telegram.exe",)),
    Program("slack-app", "Slack", (), ("slack.exe",)),
    Program("zoom-app", "Zoom", ("zoom workplace",), ("zoom.exe",)),
    Program("steam-app", "Steam", (), ("steam.exe",)),
    Program("epic-games", "Epic Games Launcher", ("epic games", "epic"), ("epicgameslauncher.exe",)),
    Program("vlc", "VLC media player", ("vlc",), ("vlc.exe",)),
    Program("obs", "OBS Studio", ("obs",), ("obs64.exe",)),
    Program("blender", "Blender", (), ("blender.exe", "blender-launcher.exe")),
    Program("audacity", "Audacity", (), ("audacity.exe",)),
    Program("capcut", "CapCut", ("cap cut",), ("capcut.exe",)),
    Program(
        "calculator",
        "Calculator",
        ("calculatrice", "calculette", "calc", "7asiba", "l7asiba", "hassiba"),
        ("calculatorapp.exe", "win32calc.exe", "calc.exe"),
        "Microsoft.WindowsCalculator",
        "calc.exe",
    ),
    Program(
        "notepad", "Notepad", ("bloc-notes", "bloc notes"), ("notepad.exe",), "Microsoft.WindowsNotepad", "notepad.exe"
    ),
    Program("paint", "Paint", ("mspaint", "ms paint"), ("mspaint.exe",), "Microsoft.Paint", "mspaint.exe"),
    Program(
        "settings",
        "Settings",
        ("windows settings", "parametres", "reglages", "parametres windows", "les parametres"),
        ("systemsettings.exe",),
        "windows.immersivecontrolpanel",
        "ms-settings:",
    ),
    Program(
        "explorer",
        "File Explorer",
        _EXPLORER,
        ("explorer.exe",),
        "Microsoft.Windows.Explorer",
        "explorer.exe",
        "shell",
    ),
    Program(
        "task-manager",
        "Task Manager",
        ("gestionnaire des taches", "gestionnaire de taches"),
        ("taskmgr.exe",),
        start="taskmgr.exe",
    ),
    Program(
        "control-panel",
        "Control Panel",
        ("panneau de configuration", "panneau de controle"),
        (),
        "Microsoft.Windows.ControlPanel",
        "control.exe",
    ),
    Program(
        "terminal",
        "Terminal",
        ("windows terminal",),
        ("windowsterminal.exe", "wt.exe"),
        "Microsoft.WindowsTerminal",
        role="shell",
    ),
    Program("cmd", "Command Prompt", ("cmd", "invite de commandes"), ("cmd.exe",), start="cmd.exe", role="shell"),
    Program("powershell", "Windows PowerShell", ("powershell", "power shell"), ("powershell.exe",), role="shell"),
    Program(
        "snipping-tool",
        "Snipping Tool",
        ("outil capture d'ecran", "outil capture", "screenshot tool", "snip"),
        ("snippingtool.exe",),
        "Microsoft.ScreenSketch",
    ),
    Program("camera", "Camera", ("webcam", "appareil photo"), ("windowscamera.exe",), "Microsoft.WindowsCamera"),
    Program("photos", "Photos", ("photo viewer",), ("photos.exe",), "Microsoft.Windows.Photos"),
    Program(
        "clock",
        "Clock",
        ("alarms and clock", "alarmes et horloge", "horloge", "alarms"),
        ("time.exe",),
        "Microsoft.WindowsAlarms",
    ),
    Program(
        "store", "Microsoft Store", ("windows store", "app store"), ("winstore.app.exe",), "Microsoft.WindowsStore"
    ),
    Program(
        "media-player",
        "Media Player",
        ("lecteur multimedia", "groove"),
        ("microsoft.media.player.exe",),
        "Microsoft.ZuneMusic",
    ),
    Program(
        "sticky-notes",
        "Sticky Notes",
        ("pense-betes", "pense betes"),
        ("microsoft.notes.exe",),
        "Microsoft.MicrosoftStickyNotes",
    ),
    Program("copilot", "Copilot", ("microsoft copilot",), ("copilot.exe",), "Microsoft.Copilot"),
)

# The same programs on a Mac: what they are called there, and their identifiers.
_THERE: dict[str, tuple[str, str]] = {
    "chrome": ("Google Chrome", "com.google.Chrome"),
    "edge": ("Microsoft Edge", "com.microsoft.edgemac"),
    "firefox": ("Firefox", "org.mozilla.firefox"),
    "brave": ("Brave Browser", "com.brave.Browser"),
    "opera": ("Opera", "com.operasoftware.Opera"),
    "vivaldi": ("Vivaldi", "com.vivaldi.Vivaldi"),
    "code": ("Code", "com.microsoft.VSCode"),
    "cursor": ("Cursor", "com.todesktop.230313mzl4w4u92"),
    "windsurf": ("Windsurf", "com.exafunction.windsurf"),
    "subl": ("Sublime Text", "com.sublimetext"),
    "idea": ("IntelliJ IDEA", "com.jetbrains.intellij"),
    "pycharm": ("PyCharm", "com.jetbrains.pycharm"),
    "webstorm": ("WebStorm", "com.jetbrains.WebStorm"),
    "phpstorm": ("PhpStorm", "com.jetbrains.PhpStorm"),
    "android-studio": ("Android Studio", "com.google.android.studio"),
    "github-desktop": ("GitHub Desktop", "com.github.GitHubClient"),
    "postman": ("Postman", "com.postmanlabs.mac"),
    "docker-desktop": ("Docker Desktop", "com.docker.docker"),
    "mysql-workbench": ("MySQLWorkbench", "com.oracle.workbench.MySQLWorkbench"),
    "pgadmin": ("pgAdmin 4", "org.pgadmin.pgadmin4"),
    "figma-app": ("Figma", "com.figma.Desktop"),
    "word": ("Microsoft Word", "com.microsoft.Word"),
    "excel": ("Microsoft Excel", "com.microsoft.Excel"),
    "powerpoint": ("Microsoft PowerPoint", "com.microsoft.Powerpoint"),
    "outlook-app": ("Microsoft Outlook", "com.microsoft.Outlook"),
    "onenote": ("Microsoft OneNote", "com.microsoft.onenote.mac"),
    "teams-app": ("Microsoft Teams", "com.microsoft.teams"),
    "photoshop": ("Adobe Photoshop", "com.adobe.Photoshop"),
    "illustrator": ("Adobe Illustrator", "com.adobe.illustrator"),
    "premiere": ("Adobe Premiere Pro", "com.adobe.PremierePro"),
    "after-effects": ("Adobe After Effects", "com.adobe.AfterEffects"),
    "acrobat": ("Adobe Acrobat", "com.adobe.Acrobat"),
    "spotify-app": ("Spotify", "com.spotify.client"),
    "discord-app": ("Discord", "com.hnc.Discord"),
    "whatsapp-app": ("WhatsApp", "net.whatsapp.WhatsApp"),
    "telegram-app": ("Telegram", "ru.keepcoder.Telegram"),
    "slack-app": ("Slack", "com.tinyspeck.slackmacgap"),
    "zoom-app": ("zoom.us", "us.zoom.xos"),
    "steam-app": ("Steam", "com.valvesoftware.steam"),
    "epic-games": ("Epic Games Launcher", "com.epicgames.EpicGamesLauncher"),
    "vlc": ("VLC", "org.videolan.vlc"),
    "obs": ("OBS", "com.obsproject.obs-studio"),
    "blender": ("Blender", "org.blenderfoundation.blender"),
    "audacity": ("Audacity", "org.audacityteam.audacity"),
    "capcut": ("CapCut", "com.lemon.lvoverseas"),
}
# What comes with a Mac. The same names lead there as on Windows, so “open the file explorer” is the Finder.
_OF_A_MAC: tuple[Program, ...] = (
    Program("safari", "Safari", ("safary", "safarie"), ("safari",), "com.apple.Safari", role="browser"),
    Program(
        "calculator",
        "Calculator",
        ("calculatrice", "calculette", "calc", "7asiba", "l7asiba", "hassiba"),
        ("calculator",),
        "com.apple.calculator",
    ),
    Program(
        "notepad", "TextEdit", ("text edit", "notepad", "bloc-notes", "bloc notes"), ("textedit",), "com.apple.TextEdit"
    ),
    Program(
        "settings",
        "System Settings",
        (
            *("settings", "mac settings", "system preferences", "preferences systeme", "reglages systeme"),
            *("parametres", "reglages", "les parametres"),
        ),
        ("system settings", "system preferences"),
        "com.apple.systempreferences",
    ),
    Program("explorer", "Finder", ("file explorer", *_EXPLORER), ("finder",), "com.apple.finder", role="shell"),
    Program(
        "task-manager",
        "Activity Monitor",
        ("task manager", "moniteur d'activite", "gestionnaire des taches", "gestionnaire de taches"),
        ("activity monitor",),
        "com.apple.ActivityMonitor",
    ),
    Program(
        "terminal",
        "Terminal",
        ("mac terminal", "cmd", "command prompt", "invite de commandes"),
        ("terminal",),
        "com.apple.Terminal",
        role="shell",
    ),
    Program("iterm", "iTerm", ("iterm2", "i term"), ("iterm2",), "com.googlecode.iterm2", role="shell"),
    Program(
        "snipping-tool",
        "Screenshot",
        ("snipping tool", "capture d'ecran", "outil capture", "screenshot tool"),
        ("screencaptureui",),
        "com.apple.screenshot.launcher",
    ),
    Program("camera", "Photo Booth", ("camera", "webcam", "appareil photo"), ("photo booth",), "com.apple.PhotoBooth"),
    Program("photos", "Photos", ("photo viewer",), ("photos",), "com.apple.Photos"),
    Program("clock", "Clock", ("horloge", "alarms", "alarms and clock"), ("clock",), "com.apple.clock"),
    Program("store", "App Store", ("mac app store",), ("app store",), "com.apple.AppStore"),
    Program(
        "media-player",
        "QuickTime Player",
        ("quicktime", "media player", "lecteur multimedia"),
        ("quicktime player",),
        "com.apple.QuickTimePlayerX",
    ),
    Program(
        "sticky-notes", "Stickies", ("sticky notes", "pense-betes", "pense betes"), ("stickies",), "com.apple.Stickies"
    ),
    Program("facetime", "FaceTime", ("face time",), ("facetime",), "com.apple.FaceTime"),
    Program("pages", "Pages", (), ("pages",), "com.apple.iWork.Pages"),
    Program("numbers", "Numbers", (), ("numbers",), "com.apple.iWork.Numbers"),
    Program("keynote", "Keynote", ("key note",), ("keynote",), "com.apple.iWork.Keynote"),
    Program("xcode", "Xcode", ("x code",), ("xcode",), "com.apple.dt.Xcode"),
)


def _moved(program: Program) -> Program:
    """A program that is there for both, as a Mac knows it."""
    name, package = _THERE[program.id]
    return replace(program, files=(name.casefold(),), package=package, start="")


def programs_on(system: str) -> tuple[Program, ...]:
    """The programs of a system, by the name Python has for it."""
    if system != "darwin":
        return _ON_WINDOWS
    return (*_OF_A_MAC[:1], *(_moved(program) for program in _ON_WINDOWS if program.id in _THERE), *_OF_A_MAC[1:])


# Whose programs, keys and words these are. The tests sit at a computer with Windows, whichever one they run on.
HERE = os.environ.get("NEXUS_WORDS_OF", sys.platform)
PROGRAMS = programs_on(HERE)

# The addresses that open a program instead of a page. NEXUS writes them itself, and opens no other kind.
OF_A_PROGRAM = tuple(program.search.partition(":")[0] + ":" for program in PROGRAMS if program.search)

# Where something is played by its name.
PLAYERS = frozenset({"youtube", "youtube-music", "spotify", "deezer", "soundcloud", "netflix", "twitch"})
# And where what was found begins to play by itself.
STARTS = frozenset({"youtube", "youtube-music"})

# "my browser", "l'éditeur": the one that is installed, by what it is for.
ROLES: dict[str, tuple[str, ...]] = {
    "browser": ("browser", "web browser", "internet browser", "navigateur", "le navigateur", "lnavigateur", "internet"),
    "editor": ("code editor", "editor", "ide", "editeur", "editeur de code", "l'editeur"),
}


def program_of(file: str, package: str, name: str, among: tuple[Program, ...] = PROGRAMS) -> Program | None:
    """Which program this is, whatever it is called in the language of the system."""
    file, package, name = file.casefold().removesuffix(".exe"), package.casefold(), name.casefold()
    for program in among:
        if program.package and package.startswith(program.package.casefold()):
            return program
        # Many entries of the Start menu are a console with a script. Its file name says nothing about them.
        if file and program.role != "shell" and file in {one.removesuffix(".exe") for one in program.files}:
            return program
    return next((program for program in among if program.name.casefold() == name), None)


class Installed(Protocol):
    """A program as the system lists it."""

    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def file(self) -> str: ...
    @property
    def package(self) -> str: ...


def everyday(installed: Iterable[Installed], among: tuple[Program, ...] = PROGRAMS) -> dict[str, Program]:
    """Which of these people mean by the everyday name of a program, by their id. “Chrome” is Chrome, and not the one for
    testing or the one of next month, where all three are installed."""
    alike: dict[str, list[tuple[Installed, Program]]] = {}
    for app in installed:
        if known := program_of(app.file, app.package, app.name, among):
            alike.setdefault(known.id, []).append((app, known))
    found: dict[str, Program] = {}
    for apps in alike.values():
        itself = [app for app, known in apps if app.name.casefold() == known.name.casefold()]
        itself = itself or [app for app, known in apps if known.package and app.package == known.package]
        found |= {app.id: known for app, known in apps if not itself or app is itself[0]}
    return found


def called(package: str, file: str, among: tuple[Program, ...] = PROGRAMS) -> str:
    """The name by which a program is found again on a Mac. Several run as `Electron`, or as nothing anybody would know, and
    their identifier says who they are."""
    known = program_of("", package, "", among) if package else None
    return known.files[0] if known and known.files else file.casefold()


def site(id: str) -> Site | None:
    return next((site for site in SITES if site.id == id), None)
