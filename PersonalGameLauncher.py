import io
import html
import os
import re
import sys
import time
import json
import csv
import math
import hashlib
import unicodedata
import difflib
import random
import tempfile
import urllib.parse
import urllib.request
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog
import customtkinter as ctk
from pathlib import Path
from tkinter import messagebox
from PIL import Image, ImageDraw, ImageFont, ImageTk
import mutagen


def read_music_metadata(audio_path: Path, music_root: Path) -> dict:
    """Read common audio tags while retaining a usable fallback for every track."""
    tags = {}
    try:
        audio = mutagen.File(str(audio_path), easy=True)
        if audio is not None and audio.tags:
            for key in ("title", "artist", "album", "genre"):
                value = audio.tags.get(key)
                if isinstance(value, (list, tuple)):
                    value = value[0] if value else None
                if value is not None:
                    if isinstance(value, bytes):
                        value = value.decode("utf-8", errors="replace")
                    value = str(value).strip()
                    if value:
                        tags[key] = value
    except Exception:
        # A malformed or unsupported tag must never exclude the audio file.
        pass

    parent_fallback = (
        audio_path.parent.name
        if audio_path.parent != music_root
        else "Unknown Album"
    )

    title = tags.get("title") or audio_path.stem
    artist = tags.get("artist") or "Unknown Artist"
    album = tags.get("album") or parent_fallback
    genre = tags.get("genre") or "Unknown"

    return {
        "title": title,
        "artist": artist,
        "album": album,
        "genre": genre,
    }


# Locate and validate the portable GameVault installation.
def resolve_portable_root() -> Path:
    launch_path = Path(
        sys.executable if getattr(sys, "frozen", False) else __file__
    ).resolve()

    for candidate in launch_path.parents:
        marker_path = candidate / "GameVault.portable.json"

        if not marker_path.is_file():
            continue

        try:
            marker_data = json.loads(marker_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise RuntimeError(
                f"GameVault portable marker could not be read: {marker_path}"
            ) from exc

        if not isinstance(marker_data, dict):
            raise RuntimeError("GameVault portable marker is not a JSON object.")

        installation_id = str(marker_data.get("installation_id", ""))
        valid_id = (
            len(installation_id) == 36
            and installation_id[8] == "-"
            and installation_id[13] == "-"
            and installation_id[18] == "-"
            and installation_id[23] == "-"
            and all(
                char in "0123456789abcdefABCDEF"
                for index, char in enumerate(installation_id)
                if index not in (8, 13, 18, 23)
            )
        )

        if (
            marker_data.get("product") != "GameVault"
            or marker_data.get("format_version") != 1
            or marker_data.get("layout") != "portable-root"
            or not valid_id
            or not (candidate / "Games").is_dir()
        ):
            raise RuntimeError(
                f"Invalid GameVault portable installation marker: {marker_path}"
            )

        return candidate

    raise RuntimeError(
        "GameVault portable installation could not be located. "
        "No host-PC fallback will be used."
    )


HDD_ROOT = resolve_portable_root()
HDD_GAMES = HDD_ROOT / "Games"
HDD_EMU = HDD_GAMES / "Emulation"
HDD_SAVES = HDD_GAMES / "Games Saved Files"
HDD_ART = HDD_GAMES / "_artwork"
MANUAL_ARTWORK_ROOT = HDD_GAMES / "_GameVault" / "Artwork" / "Manual"
MANUAL_ARTWORK_STATE_FILE = MANUAL_ARTWORK_ROOT / "Artwork-Overrides.json"
HDD_MEDIA = HDD_ROOT / "Entertainment"
VLC_EXE = HDD_MEDIA / "VLC" / "vlc.exe"

HOST_BASE = Path("D:/Games") if Path("D:/").exists() else Path("C:/Games")
HOST_GOG_INSTALL = HOST_BASE / "GOG"
STATE_FILE = HDD_GAMES / "_gamevault_portable_state.json"
GAME_CATALOG_FILE = HDD_GAMES / "_GameVault" / "Catalog" / "Game-Catalogue.json"

USER_PROFILE = Path(os.environ.get("USERPROFILE", Path.home()))
LOCAL_APPDATA = Path(os.environ.get("LOCALAPPDATA", USER_PROFILE / "AppData" / "Local"))
LOCALLOW_APPDATA = USER_PROFILE / "AppData" / "LocalLow"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

EMULATOR_MAP = {
    "PS2":  {"emu": "Emulators/PCSX2/pcsx2-qt.exe", "args": ["-batch", "-fullscreen", "{rom}"], "libretro": "Sony - PlayStation 2"},
    "GC":   {"emu": "Emulators/Dolphin/Dolphin.exe", "args": ["-b", "-e", "{rom}"], "libretro": "Nintendo - GameCube"},
    "Wii":  {"emu": "Emulators/Dolphin/Dolphin.exe", "args": ["-b", "-e", "{rom}"], "libretro": "Nintendo - Wii"},
    "PSP":  {"emu": "Emulators/PPSSPP/PPSSPPWindows64.exe", "args": ["--fullscreen", "{rom}"], "libretro": "Sony - PlayStation Portable"},
    "NDS":  {"emu": "Emulators/melonDS/melonDS.exe", "args": ["-f", "{rom}"], "libretro": "Nintendo - Nintendo DS"},
    "PSX":  {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/swanstation_libretro.dll", "{rom}"], "libretro": "Sony - PlayStation"},
    "DC":   {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/flycast_libretro.dll", "{rom}"], "libretro": "Sega - Dreamcast"},
    "N64":  {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/mupen64plus_next_libretro.dll", "{rom}"], "libretro": "Nintendo - Nintendo 64"},
    "SNES": {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/snes9x_libretro.dll", "{rom}"], "libretro": "Nintendo - Super Nintendo Entertainment System"},
    "NES":  {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/mesen_libretro.dll", "{rom}"], "libretro": "Nintendo - Nintendo Entertainment System"},
    "GBA":  {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/mgba_libretro.dll", "{rom}"], "libretro": "Nintendo - Game Boy Advance"},
    "MD":   {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/genesis_plus_gx_libretro.dll", "{rom}"], "libretro": "Sega - Mega Drive - Genesis"},
    "MAME": {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/mame_libretro.dll", "{rom}"], "libretro": "MAME"},
    "NEO":  {"emu": "Emulators/RetroArch/retroarch.exe", "args": ["-f", "-L", "cores/fbneo_libretro.dll", "{rom}"], "libretro": "SNK - Neo Geo"},
}

SAVE_ROUTES = {
    "A Plague Tale Innocence": [
        (HDD_SAVES / "Folder 1/My Games/A Plague Tale Innocence", USER_PROFILE / "Documents/My Games/A Plague Tale Innocence")
    ],
    "BioShock Remastered": [
        (HDD_SAVES / "Folder 1/BioshockHD/Bioshock", USER_PROFILE / "Documents/BioshockHD/Bioshock")
    ],
    "BioShock 2 Remastered": [
        (HDD_SAVES / "Folder 1/BioshockHD/Bioshock2", USER_PROFILE / "Documents/BioshockHD/Bioshock2")
    ],
    "BioShock Infinite": [
        (HDD_SAVES / "Folder 1/My Games/BioShock Infinite", USER_PROFILE / "Documents/My Games/BioShock Infinite")
    ],
    "Dishonored": [
        (HDD_SAVES / "Folder 1/My Games/Dishonored", USER_PROFILE / "Documents/My Games/Dishonored")
    ],
    "Dishonored 2": [
        (HDD_SAVES / "Folder 2/Arkane Studios/Dishonored2", USER_PROFILE / "Saved Games/Arkane Studios/Dishonored2"),
        (HDD_SAVES / "Folder 4/Arkane Studios/Dishonored2", LOCAL_APPDATA / "Arkane Studios/Dishonored2"),
    ],
    "Prey": [
        (HDD_SAVES / "Folder 2/Arkane Studios/Prey", USER_PROFILE / "Saved Games/Arkane Studios/Prey")
    ],
    "Shadow of Mordor": [
        (HDD_SAVES / "Folder 1/WB Games/Shadow of Mordor", USER_PROFILE / "Documents/WB Games/Shadow of Mordor")
    ],
    "Brothers - A Tale of Two Sons": [
        (HDD_SAVES / "Folder 1/My Games/Brothers - A Tale of Two Sons", USER_PROFILE / "Documents/My Games/Brothers - A Tale of Two Sons")
    ],
    "Lake": [
        (HDD_SAVES / "Amazon/Lake", LOCALLOW_APPDATA / "Gamious/Lake")
    ],
    "Caravan SandWitch": [
        (HDD_SAVES / "Amazon/Caravan SandWitch", LOCAL_APPDATA / "CaravanSandWitch/Saved/SaveGames")
    ],
    "Breathedge": [
        (HDD_SAVES / "Amazon/Breathedge", LOCAL_APPDATA / "Breathedge/Saved/SaveGames")
    ],
    "GYLT": [
        (HDD_SAVES / "Amazon/GYLT", LOCAL_APPDATA / "GYLT/Saved/SaveGames")
    ],
    "In Sound Mind": [
        (HDD_SAVES / "Amazon/In Sound Mind", LOCALLOW_APPDATA / "We Create Stuff/In Sound Mind")
    ],
    "Max - The Curse of Brotherhood": [
        (HDD_SAVES / "Amazon/Max - The Curse of Brotherhood", LOCALLOW_APPDATA / "Press Play/Max_ The Curse of Brotherhood")
    ],
    "The Simpsons: Hit & Run": [
        (HDD_SAVES / "PC Mod/The Simpsons Hit and Run", USER_PROFILE / "Documents/My Games/Lucas' Simpsons Hit & Run Mod Launcher/Saved Games")
    ],
}

CATEGORY_PALETTE = {
    "GOG":      ("#3b1d5e", "#7c3aed"),
    "Amazon":   ("#0f3d4c", "#0284c7"),
    "PC Mod":   ("#5c3a0a", "#d97706"),
    "Xbox 360": ("#14452f", "#16a34a"),
    "PS2":      ("#172554", "#2563eb"),
    "PSX":      ("#1e293b", "#475569"),
    "PSP":      ("#1e1b4b", "#4f46e5"),
    "GC":       ("#311042", "#9333ea"),
    "Wii":      ("#164e63", "#06b6d4"),
    "NDS":      ("#4c1d95", "#8b5cf6"),
    "MOVIES":   ("#5c1919", "#dc2626"),
    "TV":       ("#4a1d3f", "#db2777"),
    "MUSIC":    ("#064e3b", "#059669"),
}

ROM_EXTENSIONS = {
    ".iso", ".chd", ".cso", ".rvz", ".gcz", ".wbfs", ".wad",
    ".nds", ".3ds", ".n64", ".z64", ".v64", ".sfc", ".smc", ".smd",
    ".nes", ".gba", ".gb", ".gbc", ".md", ".gen", ".bin", ".cue", ".zip", ".7z",
    ".gdi", ".cdi", ".gcm", ".pbp", ".xex"
}

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".webm", ".ts"}
AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".wav", ".ogg", ".aac", ".wma", ".opus"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

IGNORE_EXES = {
    "unitycrashhandler64.exe", "unitycrashhandler32.exe", "unins000.exe",
    "dxsetup.exe", "vcredist_x64.exe", "ue4prereqsetup_x64.exe", "crashreportclient.exe"
}


def is_ignored_folder(folder: Path) -> bool:
    name = folder.name
    return name.startswith("_") or name.startswith(".") or name.lower() in {"system volume information", "$recycle.bin"}




ROM_COLLECTION_FOLDERS = {
    "battletoads", "bomberman", "castlevania", "contra", "donkey kong",
    "double dragon", "kunio-kun (mostly sports)", "mario", "mega man",
    "ninja gaiden", "play this game two player!", "racing", "sports",
    "tetris", "tmnt", "zapper", "zelda",
}


def rom_clean_title(value: str) -> str:
    """Remove common ROM region, track, and disc suffixes without changing source files."""
    title = str(value or "").strip()
    title = re.sub(
        r"(?i)\s*[\(\[]\s*(?:track|disc|disk|cd|part)\s*0*\d+[^)\]]*[\)\]]",
        " ",
        title,
    )
    title = re.sub(
        r"(?i)[\s._-]+(?:track|disc|disk|cd|part)[\s._-]*0*\d+$",
        "",
        title,
    )
    region_pattern = re.compile(
        r"(?i)\s*[\(\[]\s*(?:usa|u\.?s\.?a\.?|u|europe|eu|e|japan|jp|j|"
        r"world|w|pal|ntsc|psn|en(?:\s*,\s*(?:fr|de|es|it|nl|pt|ja|ko|zh))+|"
        r"rev(?:ision)?(?:\s+[a-z0-9.]+)?|v\d+(?:\.\d+)*)(?:[^)\]]*)[\)\]]\s*$"
    )
    previous = None
    while previous != title:
        previous = title
        title = region_pattern.sub("", title).strip()
    title = re.sub(r"[\[\]]", " ", title)
    title = re.sub(r"\s+", " ", title)
    return title.strip()


def rom_group_key(path: Path) -> str:
    title = rom_clean_title(path.stem).casefold()
    return re.sub(r"[^a-z0-9]+", " ", title).strip() or "__unnamed_game__"


def rom_file_groups(files):
    groups = {}
    for path in sorted(files, key=lambda item: item.name.casefold()):
        groups.setdefault(rom_group_key(path), []).append(path)
    return list(groups.values())


def rom_choose_primary_file(files) -> Path:
    """Choose a launch descriptor, preferring CUE files and disc one."""
    files = list(files)
    cue_files = sorted(
        (path for path in files if path.suffix.lower() == ".cue"),
        key=lambda path: path.name.casefold(),
    )
    if cue_files:
        return cue_files[0]

    extension_priority = {
        ".chd": 0, ".iso": 1, ".cso": 2, ".rvz": 3, ".gcz": 4,
        ".wbfs": 5, ".wad": 6, ".zip": 7, ".7z": 8, ".nds": 9,
        ".3ds": 10, ".n64": 11, ".z64": 12, ".v64": 13, ".sfc": 14,
        ".smc": 15, ".nes": 16, ".gba": 17, ".gb": 18, ".gbc": 19,
        ".md": 20, ".gen": 21, ".smd": 22, ".gdi": 23, ".cdi": 24,
        ".gcm": 25, ".pbp": 26, ".bin": 27, ".xex": 28,
    }

    def sort_key(path):
        match = re.search(
            r"(?i)\b(?:disc|disk|cd|part)[\s._-]*0*(\d+)\b",
            path.stem,
        )
        disc_number = int(match.group(1)) if match else 0
        return (
            disc_number if disc_number else 0,
            extension_priority.get(path.suffix.lower(), 99),
            path.name.casefold(),
        )

    return sorted(files, key=sort_key)[0]


def scan_rom_system_directory(system_root: Path, system: str, extensions=None):
    """Discover one entry per game folder or per ROM inside known collection folders."""
    allowed_extensions = set(extensions or ROM_EXTENSIONS)
    targets = {}

    def ignored_rom_path(path):
        if is_ignored_folder(path):
            return True
        try:
            relative_parts = path.relative_to(system_root).parts
        except Exception:
            return True
        lowered = [part.casefold() for part in relative_parts]
        if "bios" in lowered:
            return True
        if system.casefold() == "psp" and lowered and lowered[0] == "psp":
            return True
        if any(part in {"saves", "savedata", "save data", "states", "state", "cheats"} for part in lowered):
            return True
        return False

    def collect_rom_files(folder):
        found = []
        for current, directory_names, filenames in os.walk(folder):
            current_path = Path(current)
            directory_names[:] = sorted(
                name for name in directory_names
                if not ignored_rom_path(current_path / name)
            )
            for filename in filenames:
                path = current_path / filename
                if (
                    not ignored_rom_path(path)
                    and path.suffix.lower() in allowed_extensions
                    and path.is_file()
                ):
                    found.append(path)
        return sorted(found, key=lambda path: str(path).casefold())

    def emit_game(title, files, game_folder):
        title = str(title or "").strip()
        if not title or not files:
            return
        primary = rom_choose_primary_file(files)
        # Preserve the former ROM-filename-derived ID so existing approved artwork
        # manifests and cache files continue to match after folder-based discovery.
        legacy_slug = (
            re.sub(r"[^a-z0-9]+", "-", primary.stem.casefold()).strip("-")
            or re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")
            or "game"
        )
        title_slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-") or "game"
        prefix = "x360" if system.casefold() == "xbox 360" else f"emu-{system.casefold()}"
        generic_rom_names = {"default", "game", "game iso", "disc 1", "disc 2", "disk 1", "disk 2"}
        item_id = f"{prefix}-{title_slug if primary.stem.casefold() in generic_rom_names else legacy_slug}"
        existing = targets.get(item_id)
        if existing and artwork_provider_normalize_title(existing.get("title", "")) != artwork_provider_normalize_title(title):
            item_id = f"{prefix}-{title_slug}"
            existing = targets.get(item_id)
            if existing and artwork_provider_normalize_title(existing.get("title", "")) != artwork_provider_normalize_title(title):
                path_digest = hashlib.md5(str(game_folder).casefold().encode("utf-8")).hexdigest()[:8]
                item_id = f"{prefix}-{title_slug}-{path_digest}"
        source_paths = sorted({str(path) for path in files}, key=str.casefold)
        size_bytes = sum(path.stat().st_size for path in files if path.is_file())
        item = {
            "id": item_id,
            "kind": "game",
            "title": title,
            "category": system,
            "system": system,
            "mode": "emu_hdd",
            "rom_path": str(primary),
            "rom_paths": source_paths,
            "folder_path": str(game_folder),
            "source_path": str(game_folder),
            "source_paths": source_paths,
            "launch_action": "PLAY",
            "artwork_key": f"{system.casefold()}:{title_slug}",
            "size_gb": round(size_bytes / (1024 ** 3), 2),
        }
        existing = targets.get(item_id)
        if existing:
            merged = sorted(
                set(existing.get("rom_paths", [])) | set(source_paths),
                key=str.casefold,
            )
            existing["rom_paths"] = merged
            existing["source_paths"] = merged
            existing["size_gb"] = round(
                sum(Path(path).stat().st_size for path in merged if Path(path).is_file())
                / (1024 ** 3),
                2,
            )
        else:
            targets[item_id] = item

    def emit_collection_files(files, folder):
        for group in rom_file_groups(files):
            primary = rom_choose_primary_file(group)
            title = rom_clean_title(primary.stem)
            emit_game(title, group, folder)

    def walk(folder, is_root=False):
        if not is_root and ignored_rom_path(folder):
            return

        immediate_files = [
            path for path in sorted(folder.iterdir(), key=lambda item: item.name.casefold())
            if path.is_file()
            and not ignored_rom_path(path)
            and path.suffix.lower() in allowed_extensions
        ]
        child_dirs = [
            path for path in sorted(folder.iterdir(), key=lambda item: item.name.casefold())
            if path.is_dir() and not ignored_rom_path(path)
        ]

        if is_root:
            if immediate_files:
                emit_collection_files(immediate_files, folder)
            for child in child_dirs:
                walk(child)
            return

        collection_folder = folder.name.casefold() in ROM_COLLECTION_FOLDERS
        all_files = collect_rom_files(folder)
        groups = rom_file_groups(all_files)

        # A normal game folder with one logical ROM group is one game, even when
        # that group contains multiple discs or tracks in nested subfolders.
        disc_folder_pattern = re.compile(
            r"(?i)^(?:disc|disk|cd|part)[\s._-]*\d+$"
        )
        named_disc_folder_pattern = re.compile(
            rf"(?i)^{re.escape(folder.name)}[\s._-]+"
            r"(?:disc|disk|cd|part)[\s._-]*\d+$"
        )
        disc_subfolders_only = bool(child_dirs) and all(
            disc_folder_pattern.fullmatch(child.name)
            or named_disc_folder_pattern.fullmatch(child.name)
            for child in child_dirs
        )
        can_be_game_folder = bool(immediate_files) or disc_subfolders_only
        if groups and len(groups) == 1 and not collection_folder and can_be_game_folder:
            group = groups[0]
            cue_files = [path for path in group if path.suffix.lower() == ".cue"]
            # The CUE title is the best source for multi-track games and corrects
            # folder typos; otherwise the deliberately named game folder wins.
            title = rom_clean_title(cue_files[0].stem) if cue_files else folder.name
            emit_game(title or folder.name, group, folder)
            return

        if groups and len(groups) > 1 and not collection_folder and can_be_game_folder:
            # Special case: an opaque Mega Drive dump name alongside a
            # correctly named ROM in its game folder. Do not merge ordinary
            # folders containing multiple distinct game titles.
            folder_key = rom_group_key(Path(folder.name))
            has_named_folder_rom = any(
                rom_group_key(path) == folder_key for path in immediate_files
            )
            has_opaque_md_dump = any(
                re.fullmatch(r"(?i)md\d+[a-z0-9]*", path.stem)
                for path in immediate_files
            )
            if has_named_folder_rom and has_opaque_md_dump:
                emit_game(folder.name, immediate_files, folder)
            else:
                emit_collection_files(all_files, folder)
            return

        if immediate_files:
            emit_collection_files(immediate_files, folder)
        for child in child_dirs:
            walk(child)

    walk(system_root, is_root=True)
    return sorted(
        targets.values(),
        key=lambda item: (item["category"].casefold(), item["title"].casefold(), item["id"]),
    )


def emulation_system_filter_matches(item: dict, selected_system=None) -> bool:
    """Match an emulation catalogue item, optionally restricting it to one system."""
    if item.get("mode") != "emu_hdd" or item.get("system") == "Xbox 360":
        return False
    return selected_system is None or item.get("system") == selected_system


def scan_emulation_game_targets():
    """Shared discovery source for the launcher catalogue and artwork search."""
    targets = []
    roms_root = HDD_EMU / "ROMs"
    if roms_root.is_dir():
        for system_root in sorted(roms_root.iterdir(), key=lambda path: path.name.casefold()):
            if (
                system_root.is_dir()
                and system_root.name in EMULATOR_MAP
                and not is_ignored_folder(system_root)
            ):
                targets.extend(scan_rom_system_directory(system_root, system_root.name))

    xbox_root = HDD_EMU / "Xbox 360" / "Xbox 360 ISO"
    if xbox_root.is_dir():
        targets.extend(
            scan_rom_system_directory(xbox_root, "Xbox 360", extensions={".iso", ".xex"})
        )

    unique = {}
    for item in targets:
        unique[item["id"]] = item
    return sorted(
        unique.values(),
        key=lambda item: (item["category"].casefold(), item["title"].casefold(), item["id"]),
    )


def load_game_catalog_ids(path: Path):
    """Return the previous catalogue IDs, or None when no valid baseline exists."""
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != 1 or not isinstance(payload.get("games"), list):
            return None
        return {
            str(item.get("id", "")).strip()
            for item in payload["games"]
            if isinstance(item, dict) and str(item.get("id", "")).strip()
        }
    except Exception:
        return None


def write_game_catalog_snapshot(path: Path, drive_root: Path, items) -> bool:
    """Persist a portable, reviewable master list without modifying game files."""
    records = []
    for item in items:
        if item.get("kind") != "game":
            continue
        title = str(item.get("title", "")).strip()
        item_id = str(item.get("id", "")).strip()
        if not title or not item_id:
            continue
        category = str(item.get("category", "")).strip()
        mode = str(item.get("mode", "")).strip()
        source_paths = item.get("source_paths") or item.get("rom_paths") or []
        if not source_paths:
            source = (
                item.get("source_path") or item.get("folder_path")
                or item.get("rom_path") or item.get("play_dir") or ""
            )
            source_paths = [source] if source else []
        artwork_key = str(item.get("artwork_key", "")).strip()
        if not artwork_key:
            slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")
            artwork_key = f"{category.casefold()}:{slug}"
        records.append({
            "id": item_id,
            "title": title,
            "category": category,
            "system": str(item.get("system", "")).strip(),
            "source_path": str(
                item.get("source_path") or item.get("folder_path")
                or item.get("rom_path") or item.get("play_dir") or ""
            ),
            "source_paths": sorted({str(value) for value in source_paths if value}),
            "launch_action": str(
                item.get("launch_action") or ("INSTALL" if mode == "install_host" else "PLAY")
            ),
            "artwork_key": artwork_key,
        })
    records.sort(key=lambda item: (item["category"].casefold(), item["title"].casefold(), item["id"]))
    payload = {
        "schema_version": 1,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "drive_root": str(drive_root),
        "game_count": len(records),
        "games": records,
    }
    temporary = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, path)
        return True
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except Exception:
            pass
        return False


def get_folder_size_gb(folder: Path) -> float:
    if not folder.exists():
        return 0.0
    total = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    return round(total / (1024 ** 3), 2)


# Verified portable executables, relative to each game folder on the detected HDD.
PORTABLE_GAME_EXES = {
    "Amazon": {
        "Adios": r"Adios\Binaries\Win64\Adios-Win64-Shipping.exe",
        "Breathedge": r"Breathedge\Binaries\Win64\Breathedge-Win64-Shipping.exe",
        "Brothers - A Tale of Two Sons": r"Binaries\Win32\Brothers.exe",
        "Caravan SandWitch": r"CaravanSandWitch\Binaries\Win64\CaravanSandWitch-Win64-Shipping.exe",
        "GYLT": r"Gylt\Binaries\Win64\Gylt-Win64-Shipping.exe",
        "In Sound Mind": "In Sound Mind.exe",
        "Kiborg": r"Kiborg\Binaries\Win64\Kiborg-Win64-Shipping.exe",
        "Lake": "Lake.exe",
        "Max - The Curse of Brotherhood": "max_build_DRM_0.4.exe",
        "Shattered - Tale of the Forgotten King": r"ShatteredTOTFK\Binaries\Win64\ShatteredTOTFK-Win64-Shipping.exe",
        "Warhammer 40 000 - Space Marine": "SpaceMarine.exe",
    },
    "GOG": {
        "BioShock 2 Remastered": r"Build\Final\Bioshock2HD.exe",
        "BioShock Infinite Complete Edition": r"Binaries\Win32\BioShockInfinite.exe",
        "BioShock Remastered": r"Build\Final\BioshockHD.exe",
        "Dishonored": r"Binaries\Win32\Dishonored.exe",
        "Dishonored 2": "Dishonored2.exe",
        "Middle-earth Shadow of Mordor": r"x64\ShadowOfMordor.exe",
        "Prey": r"Binaries\Danielle\x64-GOG\Release\Prey.exe",
    },
}


def portable_launch_folder(game: dict) -> Path:
    if game.get("mode") == "emu_hdd":
        return HDD_EMU / "Xbox 360" / "Xbox 360 ISO" if game.get("system") == "Xbox 360" else HDD_EMU / "ROMs" / game["system"]
    if game.get("mode") == "install_host":
        return Path(game["folder_path"])
    return Path(game["play_dir"])


def portable_launch_override(game: dict, state: dict, key: str, suffixes: set) -> Path | None:
    saved = state.get(game["id"], {}).get(key)
    if not saved:
        return None
    folder = portable_launch_folder(game).resolve()
    relative = Path(saved)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Manual launch selection must be a relative HDD path.")
    target = (folder / relative).resolve()
    target.relative_to(folder)
    target.relative_to(HDD_GAMES.resolve())
    if not target.is_file() or target.suffix.casefold() not in suffixes:
        raise FileNotFoundError(f"Saved launch file is missing or invalid: {target}")
    return target


def portable_game_launch_spec(game: dict):
    """Return verified HDD executable, arguments and working directory."""
    if game.get("mode") != "direct_hdd":
        return None
    category = game.get("category")
    title = game.get("title")
    relative = PORTABLE_GAME_EXES.get(category, {}).get(title)
    if not relative:
        return None
    folder = Path(game["play_dir"])
    # Reject a stale catalogue entry pointing outside this HDD's Games tree.
    try:
        folder.resolve().relative_to(HDD_GAMES.resolve())
    except ValueError:
        raise ValueError(f"Portable game folder is outside the detected HDD: {folder}")
    executable = folder / relative
    if not executable.is_file():
        raise FileNotFoundError(f"Verified portable executable missing: {executable}")
    if executable.resolve().is_relative_to(HDD_GAMES.resolve()) is False:
        raise ValueError(f"Portable executable resolves outside the HDD: {executable}")
    args = ["PCStore=NoStore"] if category == "Amazon" and title == "Caravan SandWitch" else []
    work_dir = folder if args else executable.parent
    return executable, args, work_dir


def gog_executable_candidates(folder: Path) -> list[Path]:
    """Use patterns learned from seven verified GOG games, not file size alone."""
    blocked = ("setup", "install", "unins", "crash", "report", "config", "settings",
               "redist", "vcredist", "dxsetup", "launcher", "benchmark", "support",
               "unitycrash", "ue4prereq", "notification", "helper", "updater")
    try:
        return [p for p in folder.rglob("*.exe") if p.is_file()
                and not any(word in p.stem.casefold() for word in blocked)
                and p.resolve().is_relative_to(folder.resolve())]
    except OSError:
        return []


def detect_gog_executable(folder: Path) -> str:
    """Conservative auto-choice; ambiguous candidates require user selection."""
    candidates = gog_executable_candidates(folder)
    if not candidates:
        return ""
    title = re.sub(r"[^a-z0-9]", "", folder.name.casefold())
    def score(p):
        stem = re.sub(r"[^a-z0-9]", "", p.stem.casefold())
        parts = [part.casefold() for part in p.relative_to(folder).parts[:-1]]
        result = 0
        if stem == title:
            result += 12
        elif len(stem) >= 5 and (stem in title or title in stem):
            result += 7
        if any(part in {"binaries", "win32", "win64", "x64", "x86",
                        "build", "final", "release", "x64-gog"} for part in parts):
            result += 3
        return result
    ranked = sorted(((score(p), p) for p in candidates), key=lambda x: -x[0])
    if ranked[0][0] < 7 or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 4):
        return ""
    return str(ranked[0][1].relative_to(folder))


def gog_game_executable(game: dict, state: dict) -> str:
    folder = Path(game["play_dir"])
    saved = state.get(game["id"], {}).get("executable")
    if saved:
        path = Path(saved)
        if not path.is_absolute() and (folder / path).is_file():
            try:
                (folder / path).resolve().relative_to(folder.resolve())
                return str(path)
            except ValueError:
                pass
        return ""  # Do not silently replace a missing manual selection.
    verified = PORTABLE_GAME_EXES["GOG"].get(game["title"])
    if verified:
        return verified if (folder / verified).is_file() else ""
    return detect_gog_executable(folder)


def guess_main_exe(game_dir: Path) -> str:
    exes = [
        f for f in game_dir.rglob("*.exe")
        if f.name.lower() not in IGNORE_EXES and not f.name.lower().startswith("unins")
    ]
    if not exes:
        return ""
    folder_clean = "".join(c.lower() for c in game_dir.name if c.isalnum())
    for exe in exes:
        exe_clean = "".join(c.lower() for c in exe.stem if c.isalnum())
        if folder_clean and (folder_clean in exe_clean or exe_clean in folder_clean):
            return str(exe.relative_to(game_dir))
    largest = max(exes, key=lambda f: f.stat().st_size)
    return str(largest.relative_to(game_dir))


def resolve_portable_lnk(lnk_path: Path, current_hdd_root: Path) -> tuple[str, str, str]:
    """Resolve an HDD shortcut without rewriting unrelated drive paths or arguments."""
    # Escape single quotes in the PowerShell literal (including apostrophes
    # in directory names); do not interpolate executable code from a path.
    quoted_path = str(lnk_path).replace("'", "''")
    ps_script = (
        "$sh = New-Object -ComObject WScript.Shell; "
        f"$sc = $sh.CreateShortcut('{quoted_path}'); "
        "[PSCustomObject]@{ Target = $sc.TargetPath; Args = $sc.Arguments; "
        "WorkDir = $sc.WorkingDirectory } | ConvertTo-Json -Compress"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=True,
    )
    info = json.loads(res.stdout.strip())
    if not isinstance(info, dict):
        raise ValueError("Shortcut metadata is invalid")

    # Portable shortcuts may refer to an old drive letter, but only paths
    # rooted under the known Games directory may be remapped to this HDD.
    # Never redirect arbitrary C:\\ or other host paths to the portable disk.
    import ntpath

    root = str(current_hdd_root).rstrip("\\/")
    games_root = Path(root) / "Games"

    def resolve_game_path(raw_path: str) -> str:
        raw_path = str(raw_path or "").strip().strip('"')
        if not raw_path:
            return ""
        normalized = raw_path.replace("/", "\\")
        drive, tail = ntpath.splitdrive(normalized)
        if not drive or not re.match(r"^[A-Za-z]:$", drive):
            raise ValueError("Shortcut must use an absolute drive-letter path")
        parts = [part for part in tail.split("\\") if part]
        if not parts or parts[0].casefold() != "games":
            raise ValueError("Shortcut points outside the portable Games directory")
        if any(part in (".", "..") for part in parts):
            raise ValueError("Shortcut contains an unsafe path segment")
        candidate = games_root.joinpath(*parts[1:])
        try:
            candidate.resolve().relative_to(games_root.resolve())
        except ValueError as exc:
            raise ValueError("Shortcut escapes the portable Games directory") from exc
        return str(candidate)

    target_exe = resolve_game_path(info.get("Target", ""))
    if not target_exe:
        raise ValueError("Shortcut has no target")
    raw_work_dir = info.get("WorkDir", "")
    work_dir = resolve_game_path(raw_work_dir) if raw_work_dir else str(Path(target_exe).parent)
    # Arguments are application data, not drive mappings. Rewriting them
    # could corrupt flags, URLs, or host-PC file paths.
    args = str(info.get("Args") or "").strip()
    return target_exe, args, work_dir


def extract_embedded_audio_art(audio_path: Path) -> Image.Image | None:
    """Extracts embedded cover art directly from MP3 (ID3), FLAC, M4A (MP4), or OGG/Opus tags."""
    try:
        audio = mutagen.File(str(audio_path))
        if audio is None:
            return None

        # 1. MP3 / ID3 (APIC or PIC frames)
        if hasattr(audio, "tags") and audio.tags:
            for key in audio.tags.keys():
                if key.startswith("APIC") or key.startswith("PIC"):
                    frame = audio.tags[key]
                    if hasattr(frame, "data") and frame.data:
                        return Image.open(io.BytesIO(frame.data)).convert("RGB")

            # 2. M4A / MP4 (covr atom)
            if "covr" in audio.tags and audio.tags["covr"]:
                return Image.open(io.BytesIO(bytes(audio.tags["covr"][0]))).convert("RGB")

        # 3. FLAC native pictures
        if hasattr(audio, "pictures") and audio.pictures:
            return Image.open(io.BytesIO(audio.pictures[0].data)).convert("RGB")
    except Exception:
        pass
    return None


def clean_search_title(raw: str) -> str:
    s = re.sub(r"\(\d{4}\)", "", raw)
    s = re.sub(r"\(.*?\)|\[.*?\]", "", s)
    s = s.replace("Offline Installer", "").replace("— Season", "").replace("Season", "")
    s = re.sub(r"^([^,-]+),\s*The\b", r"The \1", s)
    return re.sub(r"\s+", " ", s).strip()



# Provider network preferences live beside the portable GameVault configuration.
# Turning a provider off never removes its cache, manifests, or approvals.
ARTWORK_PROVIDER_SETTINGS_FILE = HDD_GAMES / "_GameVault" / "Config" / "Artwork-Providers.json"
ARTWORK_PROVIDER_DEFAULTS = {
    "GOG": True, "TheGamesDB": False, "Libretro": True,
    "x360db": True, "TMDB": True,
}


def artwork_provider_settings():
    values = dict(ARTWORK_PROVIDER_DEFAULTS)
    try:
        if ARTWORK_PROVIDER_SETTINGS_FILE.is_file():
            with ARTWORK_PROVIDER_SETTINGS_FILE.open("r", encoding="utf-8") as stream:
                stored = json.load(stream)
            if isinstance(stored, dict):
                for provider in values:
                    if type(stored.get(provider)) is bool:
                        values[provider] = stored[provider]
    except (OSError, ValueError, TypeError):
        pass
    return values


def artwork_provider_enabled(provider):
    return artwork_provider_settings().get(provider, False)


def artwork_provider_set_enabled(provider, enabled):
    if provider not in ARTWORK_PROVIDER_DEFAULTS or type(enabled) is not bool:
        return False
    settings = artwork_provider_settings()
    settings[provider] = enabled
    target = ARTWORK_PROVIDER_SETTINGS_FILE
    temporary = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=str(target.parent), suffix=".tmp",
                                         delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(settings, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(str(temporary), str(target))
        return True
    except OSError:
        return False
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


# Portable TheGamesDB approved-artwork integration.
TGDB_CONFIG_DIR = HDD_GAMES / "_GameVault" / "Config"
TGDB_APPROVAL_FILE = TGDB_CONFIG_DIR / "Artwork-Candidate-Selection.csv"
TGDB_KEY_FILE = TGDB_CONFIG_DIR / "thegamesdb.key"
TGDB_IMAGE_BASE = "https://cdn.thegamesdb.net/images/medium/"
TGDB_API_BASE = "https://api.thegamesdb.net/v1.1"
TGDB_MIN_REQUEST_INTERVAL = 1.5
TGDB_LAST_REQUEST_AT = 0.0
TGDB_CANDIDATE_DIR = HDD_GAMES / "_GameVault" / "Artwork" / "Candidates" / "TheGamesDB"
TGDB_REVIEW_DIR = HDD_GAMES / "_GameVault" / "Artwork" / "Reviews"
TGDB_REVIEW_MANIFEST_FILE = TGDB_REVIEW_DIR / "TheGamesDB-Artwork-Candidates.csv"
TGDB_REVIEW_FIELDS = (
    "GameVaultItemID", "MediaType", "GameVaultTitle", "GameVaultCategory",
    "SearchTitle", "PlatformID", "TheGamesDBGameID", "CandidateTitle",
    "ReleaseDate", "ArtworkFile", "CandidateImage", "SelectionStatus",
    "ReviewReason",
)

# One portable inventory drives all game-artwork searches. This is metadata only;
# game files and the existing candidate/approval stores are never modified here.
GAME_ARTWORK_INVENTORY_FILE = (
    HDD_GAMES / "_GameVault" / "Metadata" / "Game-Artwork-Inventory.csv"
)
GAME_ARTWORK_INVENTORY_FIELDS = (
    "GameVaultItemID", "GameTitle", "Source", "Platform", "FolderPath",
    "LaunchAction", "ArtworkProvider", "TheGamesDBPlatformID",
    "TheGamesDBGameID", "ArtworkIdentity", "ArtworkStatus",
)

# Additional game-artwork providers. Each provider has an isolated candidate,
# review, and approval store; neither provider writes into TheGamesDB records.
ART_PROVIDER_FIELDS = (
    "GameVaultItemID", "MediaType", "GameVaultTitle", "GameVaultCategory",
    "SearchTitle", "ProviderGameID", "CandidateTitle", "ReleaseDate",
    "ArtworkURL", "CandidateImage", "SelectionStatus", "ReviewReason",
)
LIBRETRO_CANDIDATE_DIR = HDD_GAMES / "_GameVault" / "Artwork" / "Candidates" / "Libretro"
LIBRETRO_REVIEW_MANIFEST_FILE = TGDB_REVIEW_DIR / "Libretro-Artwork-Candidates.csv"
LIBRETRO_APPROVAL_FILE = TGDB_CONFIG_DIR / "Libretro-Artwork-Selection.csv"
LIBRETRO_METADATA_DIR = HDD_GAMES / "_GameVault" / "Metadata" / "Libretro"
X360DB_CANDIDATE_DIR = HDD_GAMES / "_GameVault" / "Artwork" / "Candidates" / "x360db"
X360DB_REVIEW_MANIFEST_FILE = TGDB_REVIEW_DIR / "x360db-Artwork-Candidates.csv"
X360DB_APPROVAL_FILE = TGDB_CONFIG_DIR / "x360db-Artwork-Selection.csv"
X360DB_METADATA_DIR = HDD_GAMES / "_GameVault" / "Metadata" / "x360db"
X360DB_INDEX_URL = "https://raw.githubusercontent.com/xenia-manager/x360db/main/games.json"
GOG_CANDIDATE_DIR = HDD_GAMES / "_GameVault" / "Artwork" / "Candidates" / "GOG"
GOG_REVIEW_MANIFEST_FILE = TGDB_REVIEW_DIR / "GOG-Artwork-Candidates.csv"
GOG_APPROVAL_FILE = TGDB_CONFIG_DIR / "GOG-Artwork-Selection.csv"
GOG_CATALOG_URL = "https://catalog.gog.com/v1/catalog"
ART_PROVIDER_CACHE_TTL = 30 * 24 * 60 * 60

# Explicit repository-title aliases for known regional/catalogue naming differences.
# Keys are normalized GameVault titles; values are exact canonical Libretro title names.
# Keep this deliberately small: no fuzzy or substring matching is performed.
LIBRETRO_TITLE_ALIASES = {
    "NES": {
        "ninja gaiden ii": ("Ninja Gaiden II: The Dark Sword of Chaos",),
        "ninja gaiden iii": ("Ninja Gaiden III: The Ancient Ship of Doom",),
    },
}

LIBRETRO_SYSTEM_REPOS = {
    "PS2": "Sony_-_PlayStation_2",
    "GC": "Nintendo_-_GameCube",
    "Wii": "Nintendo_-_Wii",
    "PSP": "Sony_-_PlayStation_Portable",
    "NDS": "Nintendo_-_Nintendo_DS",
    "PSX": "Sony_-_PlayStation",
    "DC": "Sega_-_Dreamcast",
    "N64": "Nintendo_-_Nintendo_64",
    "SNES": "Nintendo_-_Super_Nintendo_Entertainment_System",
    "NES": "Nintendo_-_Nintendo_Entertainment_System",
    "GBA": "Nintendo_-_Game_Boy_Advance",
    "MD": "Sega_-_Mega_Drive_-_Genesis",
    "MAME": "MAME",
    "NEO": "SNK_-_Neo_Geo",
}

# Portable TMDB movie and TV artwork integration.
TMDB_CONFIG_DIR = HDD_GAMES / "_GameVault" / "Config"
TMDB_KEY_FILE = TMDB_CONFIG_DIR / "tmdb.key"
TMDB_METADATA_DIR = HDD_GAMES / "_GameVault" / "Metadata" / "TMDB"
TMDB_CANDIDATE_DIR = HDD_GAMES / "_GameVault" / "Artwork" / "Candidates" / "TMDB"
TMDB_REVIEW_DIR = HDD_GAMES / "_GameVault" / "Artwork" / "Reviews"
TMDB_APPROVAL_FILE = TMDB_CONFIG_DIR / "TMDB-Artwork-Selection.csv"
TMDB_CONFIG_CACHE_FILE = TMDB_METADATA_DIR / "Configuration.json"
TMDB_REVIEW_MANIFEST_FILE = TMDB_REVIEW_DIR / "TMDB-Artwork-Candidates.csv"
TMDB_MANIFEST_FIELDS = (
    "GameVaultItemID",
    "MediaType",
    "GameVaultTitle",
    "SearchTitle",
    "TMDB_ID",
    "CandidateTitle",
    "ReleaseDate",
    "PosterPath",
    "LocalImage",
    "SelectionStatus",
    "ReviewReason",
)


TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_CACHE_VERSION = 1
TMDB_CACHE_TTL_SECONDS = 30 * 24 * 60 * 60
TMDB_CONFIG_TTL_SECONDS = 24 * 60 * 60
TMDB_RETRY_SECONDS = 15 * 60


def tmdb_normalize_title(value: str) -> str:
    value = re.sub(r"(?i)\s*Offline Installer\s*", " ", str(value or ""))
    value = re.sub(r"\s*\((?:19|20)\d{2}\)\s*$", " ", value)
    value = re.sub(r"(?i)\s*[—–-]\s*Season\s+\d+\s*$", " ", value)
    value = re.sub(r"(?i)\s+Season\s+\d+\s*$", " ", value)
    value = re.sub(r"(?i)\s+S\d{1,2}\s*$", " ", value)
    value = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", value)
    # Treat accented and unaccented spellings as equivalent (e.g. à -> a).
    # NFKD separates combining marks; remove those marks before ASCII matching.
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(
        char for char in value
        if not unicodedata.combining(char)
    )
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def tmdb_extract_year(value: str):
    match = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", str(value or ""))
    return int(match.group(1)) if match else None


def tmdb_tv_search_title(item: dict) -> str:
    explicit = str(item.get("tv_show_title", "")).strip()
    if explicit:
        return explicit

    title = str(item.get("title", "")).strip()
    title = re.sub(r"(?i)\s*[—–-]\s*Season\s+\d+\s*$", "", title)
    title = re.sub(r"(?i)\s+Season\s+\d+\s*$", "", title)
    title = re.sub(r"(?i)\s+S\d{1,2}\s*$", "", title)
    return title.strip()



def tmdb_title_is_relevant(search_title: str, candidate_title: str,
                           release_date: str = "") -> bool:
    """
    Conservative poster matching: normalized titles must be identical.
    Fuzzy/sub-string matches are deliberately disabled because they can admit
    documentaries, making-of features, sequels, and similarly named works.
    """
    wanted = tmdb_normalize_title(search_title)
    found = tmdb_normalize_title(candidate_title)
    if not wanted or not found or wanted != found:
        return False

    expected_year = tmdb_extract_year(search_title)
    actual_year = tmdb_extract_year(release_date)
    # When both years are known, allow at most a one-year metadata discrepancy.
    if expected_year and actual_year and abs(expected_year - actual_year) > 1:
        return False
    return True

def tmdb_candidate_rejection_reason(search_title: str, candidate_title: str,
                                    release_date: str = "") -> str:
    """Explain why a pending TMDB candidate fails the active title/year rules."""
    if tmdb_title_is_relevant(search_title, candidate_title, release_date):
        return ""

    wanted = tmdb_normalize_title(search_title)
    found = tmdb_normalize_title(candidate_title)
    if not wanted or not found or wanted != found:
        return "Title mismatch: candidate title is not an exact normalized title match."

    expected_year = tmdb_extract_year(search_title)
    actual_year = tmdb_extract_year(release_date)
    if expected_year and actual_year and abs(expected_year - actual_year) > 1:
        return (
            f"Year mismatch: requested year {expected_year}, "
            f"candidate release year {actual_year}."
        )

    return "Does not satisfy the current TMDB matching rules."


def tmdb_pending_revalidation_plan(records):
    """Return proposed rejections for pending TMDB rows without modifying them."""
    plan = []
    for index, record in enumerate(records):
        status = str(record.get("SelectionStatus", "")).strip().upper()
        if status not in ("", "PENDING"):
            continue

        search_title = (
            str(record.get("SearchTitle", "") or "").strip()
            or str(record.get("GameVaultTitle", "") or "").strip()
        )
        candidate_title = (
            str(record.get("CandidateTitle", "") or "").strip()
            or str(record.get("GameVaultTitle", "") or "").strip()
        )
        release_date = str(record.get("ReleaseDate", "") or "").strip()
        reason = tmdb_candidate_rejection_reason(
            search_title, candidate_title, release_date
        )
        if reason:
            plan.append({
                "index": index,
                "title": str(record.get("GameVaultTitle", "") or search_title),
                "candidate_title": candidate_title,
                "reason": reason,
            })
    return plan


def tmdb_cache_identity(media_type: str, title: str, year=None) -> str:
    identity = "|".join((
        str(media_type).casefold(),
        tmdb_normalize_title(title),
        str(year or ""),
    ))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def tmdb_write_json_atomic(path: Path, data: dict) -> bool:
    temp_path = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix="gamevault-tmdb-",
            suffix=".tmp",
            dir=str(path.parent),
            delete=False
        ) as temp_file:
            temp_path = Path(temp_file.name)
            json.dump(data, temp_file, ensure_ascii=False, indent=2)

        temp_path.replace(path)
        temp_path = None
        return True

    except Exception:
        return False

    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


def tmdb_search_with_status(media_type: str, title: str, year=None):
    """Return (status, results); SUCCESS includes a valid empty result list."""
    media_type = str(media_type or "").strip().lower()
    if media_type not in {"movie", "tv"}:
        return "INVALID_INPUT", []

    title = str(title or "").strip()
    if not title:
        return "INVALID_INPUT", []

    if year is None:
        year = tmdb_extract_year(title)

    if not tmdb_normalize_title(title):
        return "INVALID_INPUT", []

    identity = tmdb_cache_identity(media_type, title, year)
    cache_dir = TMDB_METADATA_DIR / media_type.capitalize()
    cache_file = cache_dir / f"{identity}.json"
    status_file = TMDB_METADATA_DIR / "Search-Status" / f"{identity}.json"
    now = time.time()

    try:
        if cache_file.is_file():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            cached_at = float(cached.get("cached_at", 0))
            if (
                cached.get("cache_version") == TMDB_CACHE_VERSION
                and 0 <= now - cached_at < TMDB_CACHE_TTL_SECONDS
                and isinstance(cached.get("results"), list)
            ):
                return "SUCCESS", cached["results"]
    except Exception:
        pass

    try:
        if status_file.is_file():
            status = json.loads(status_file.read_text(encoding="utf-8"))
            if now < float(status.get("retry_after", 0)):
                return "DEFERRED", []
    except Exception:
        pass

    token = None
    try:
        if not TMDB_KEY_FILE.is_file():
            return "TOKEN_MISSING", []

        token = TMDB_KEY_FILE.read_text(encoding="utf-8-sig").strip()
        if not token:
            return "TOKEN_MISSING", []
        if any(char.isspace() for char in token):
            return "TOKEN_INVALID", []

        search_title = re.sub(
            r"\s*\((?:19|20)\d{2}\)\s*$", "", title
        ).strip()
        params = {"query": search_title}

        if year:
            if media_type == "movie":
                params["year"] = str(year)
            else:
                params["first_air_date_year"] = str(year)

        url = (
            f"{TMDB_API_BASE}/search/{media_type}?"
            f"{urllib.parse.urlencode(params)}"
        )

        request = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": "GameVault/2.1",
            },
        )

        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))

        results = payload.get("results", [])
        if not isinstance(results, list):
            raise ValueError("TMDB returned an invalid results structure.")

        cache_data = {
            "cache_version": TMDB_CACHE_VERSION,
            "cached_at": time.time(),
            "media_type": media_type,
            "query": title,
            "year": year,
            "results": results,
        }

        if not tmdb_write_json_atomic(cache_file, cache_data):
            raise OSError("Could not save TMDB search cache.")

        try:
            status_file.unlink(missing_ok=True)
        except Exception:
            pass

        return "SUCCESS", results

    except Exception as exc:
        error_record = {
            "retry_after": time.time() + TMDB_RETRY_SECONDS,
            "error_type": type(exc).__name__,
            "error_message": str(exc)[:500],
            "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        http_status = getattr(exc, "code", None)
        if http_status is not None:
            error_record["http_status"] = int(http_status)
        tmdb_write_json_atomic(status_file, error_record)
        return "ERROR", []

    finally:
        token = None


def tmdb_search(media_type: str, title: str, year=None):
    """Compatibility wrapper retaining the original list-returning interface."""
    status, results = tmdb_search_with_status(media_type, title, year)
    return results if status == "SUCCESS" else []


def tmdb_valid_image_configuration(configuration):
    if not isinstance(configuration, dict):
        return False
    images = configuration.get("images")
    if not isinstance(images, dict):
        return False
    base_url = str(images.get("secure_base_url", "")).strip()
    sizes = images.get("poster_sizes")
    return (
        base_url.startswith("https://")
        and isinstance(sizes, list)
        and bool(sizes)
    )


def tmdb_get_image_configuration():
    """Get TMDB image configuration, using a 24-hour HDD cache."""
    cached_configuration = None

    try:
        if TMDB_CONFIG_CACHE_FILE.is_file():
            cached = json.loads(
                TMDB_CONFIG_CACHE_FILE.read_text(encoding="utf-8")
            )
            configuration = cached.get("configuration")
            if tmdb_valid_image_configuration(configuration):
                cached_configuration = configuration
                cached_at = float(cached.get("cached_at", 0))
                if 0 <= time.time() - cached_at < TMDB_CONFIG_TTL_SECONDS:
                    return configuration
    except Exception:
        pass

    token = None
    try:
        if not TMDB_KEY_FILE.is_file():
            return cached_configuration

        token = TMDB_KEY_FILE.read_text(encoding="utf-8-sig").strip()
        if not token or any(char.isspace() for char in token):
            return cached_configuration

        request = urllib.request.Request(
            f"{TMDB_API_BASE}/configuration",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": "GameVault/2.1",
            },
        )

        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))

        if not tmdb_valid_image_configuration(payload):
            return cached_configuration

        tmdb_write_json_atomic(TMDB_CONFIG_CACHE_FILE, {
            "cached_at": time.time(),
            "configuration": payload,
        })
        return payload

    except Exception:
        return cached_configuration

    finally:
        token = None


def tmdb_image_url(poster_path: str):
    poster_path = str(poster_path or "").strip()
    if not poster_path.startswith("/") or ".." in poster_path:
        return None

    configuration = tmdb_get_image_configuration()
    if not tmdb_valid_image_configuration(configuration):
        return None

    images = configuration["images"]
    sizes = images["poster_sizes"]

    if "w500" in sizes:
        selected_size = "w500"
    else:
        numeric_sizes = [
            (int(match.group(1)), size)
            for size in sizes
            for match in [re.fullmatch(r"w(\d+)", str(size))]
            if match
        ]
        if numeric_sizes:
            selected_size = max(numeric_sizes)[1]
        elif "original" in sizes:
            selected_size = "original"
        else:
            return None

    base_url = images["secure_base_url"].rstrip("/") + "/"
    return (
        base_url
        + urllib.parse.quote(selected_size, safe="")
        + "/"
        + urllib.parse.quote(poster_path.lstrip("/"), safe="/")
    )

def tmdb_safe_filename(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*]', "_", str(value or ""))
    value = re.sub(r"\s+", " ", value).strip(" .")
    return value[:100] or "untitled"


def tmdb_download_candidate(
    media_type: str,
    tmdb_id,
    title: str,
    poster_path: str
):
    media_type = str(media_type or "").strip().lower()
    if media_type not in {"movie", "tv"}:
        return None

    if not str(tmdb_id or "").isdigit():
        return None

    poster_path = str(poster_path or "").strip()
    if not poster_path.startswith("/") or ".." in poster_path:
        return None

    folder = TMDB_CANDIDATE_DIR / (
        "Movies" if media_type == "movie" else "TV"
    )

    filename = (
        f"{media_type}-{tmdb_id}-"
        f"{tmdb_safe_filename(title)}.jpg"
    )
    dest_path = folder / filename

    if tgdb_valid_image(dest_path):
        return dest_path

    url = tmdb_image_url(poster_path)
    if not url:
        return None

    temp_path = None
    try:
        folder.mkdir(parents=True, exist_ok=True)

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "GameVault/2.1"}
        )

        with urllib.request.urlopen(request, timeout=25) as response:
            data = response.read()

        if len(data) <= 1500:
            return None

        with tempfile.NamedTemporaryFile(
            prefix="gamevault-tmdb-image-",
            suffix=".tmp",
            dir=str(folder),
            delete=False
        ) as temp_file:
            temp_path = Path(temp_file.name)
            temp_file.write(data)

        if not tgdb_valid_image(temp_path):
            return None

        if tgdb_valid_image(dest_path):
            return dest_path

        temp_path.replace(dest_path)
        temp_path = None

        return dest_path if tgdb_valid_image(dest_path) else None

    except Exception:
        return None

    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


def tgdb_normalize_title(value: str) -> str:
    value = re.sub(r"(?i)\s*Offline Installer\s*", " ", str(value or ""))
    value = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", value)
    value = value.casefold()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def tgdb_platform_id(item: dict):
    category = str(item.get("category", "")).strip()
    system = str(item.get("system", "")).strip()

    mapping = {
        "Amazon": 1,
        "GOG": 1,
        "PC Mod": 1,
        "Xbox 360": 15,
        "PS2": 11,
        "PSP": 13,
        "PSX": 10,
        "SNES": 6,
        "NES": 7,
        "MD": 36,
    }
    return mapping.get(category) or mapping.get(system)

def tgdb_game_matches_item(item: dict, game: dict) -> bool:
    """Require an exact normalized title AND an explicit matching TGDB platform."""
    if not isinstance(item, dict) or not isinstance(game, dict):
        return False
    expected_platform = tgdb_platform_id(item)
    if expected_platform is None:
        return False
    if str(game.get("platform", "")).strip() != str(expected_platform):
        return False
    wanted_title = tgdb_normalize_title(item.get("title", ""))
    candidate_title = tgdb_normalize_title(game.get("game_title", ""))
    return bool(wanted_title and candidate_title and wanted_title == candidate_title)


def tgdb_valid_image(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size <= 1500:
            return False
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            return (
                image.format in ("JPEG", "PNG", "WEBP")
                and image.width >= 32
                and image.height >= 32
            )
    except Exception:
        return False




def tgdb_title_is_relevant(search_title: str, candidate_title: str) -> bool:
    wanted = tgdb_normalize_title(search_title)
    found = tgdb_normalize_title(candidate_title)
    if not wanted or not found:
        return False
    if wanted == found:
        return True
    wanted_tokens = set(wanted.split())
    found_tokens = set(found.split())
    overlap = len(wanted_tokens & found_tokens) / max(1, len(wanted_tokens | found_tokens))
    ratio = difflib.SequenceMatcher(None, wanted, found).ratio()
    return ratio >= 0.78 and overlap >= 0.75


def tgdb_read_review_records():
    if not TGDB_REVIEW_MANIFEST_FILE.exists():
        return True, []
    try:
        with TGDB_REVIEW_MANIFEST_FILE.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames:
                return False, []
            return True, [dict(row) for row in reader]
    except Exception:
        return False, []


def tgdb_write_csv_atomic(path: Path, records, fieldnames) -> bool:
    temp_path = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8-sig", newline="",
            prefix="gamevault-tgdb-", suffix=".tmp",
            dir=str(path.parent), delete=False
        ) as stream:
            temp_path = Path(stream.name)
            writer = csv.DictWriter(
                stream, fieldnames=list(fieldnames),
                extrasaction="ignore", lineterminator="\r\n"
            )
            writer.writeheader()
            for row in records:
                writer.writerow({field: row.get(field, "") for field in fieldnames})
        os.replace(str(temp_path), str(path))
        temp_path = None
        return True
    except Exception:
        return False
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


def tgdb_candidate_key(record: dict):
    return (
        str(record.get("GameVaultItemID", "")).strip(),
        str(record.get("TheGamesDBGameID", "")).strip(),
        str(record.get("ArtworkFile", "")).strip(),
    )


def tgdb_candidate_path(record: dict):
    relative = str(record.get("CandidateImage", "") or "").strip()
    if not relative or Path(relative).is_absolute():
        return None
    try:
        root = TGDB_CANDIDATE_DIR.resolve()
        path = (root / relative).resolve()
        path.relative_to(root)
        return path if tgdb_valid_image(path) else None
    except Exception:
        return None


def tgdb_merge_review_records(new_records) -> bool:
    ok, existing = tgdb_read_review_records()
    if not ok:
        return False
    merged = list(existing)
    positions = {tgdb_candidate_key(row): i for i, row in enumerate(merged)}
    for incoming in new_records:
        row = {field: str(incoming.get(field, "") or "") for field in TGDB_REVIEW_FIELDS}
        if not row["GameVaultItemID"] or not row["TheGamesDBGameID"].isdigit():
            continue
        if not row["ArtworkFile"].startswith("boxart/front/"):
            continue
        image = row["CandidateImage"]
        if not image or Path(image).is_absolute() or tgdb_candidate_path(row) is None:
            continue
        if not row["SelectionStatus"]:
            row["SelectionStatus"] = "PENDING"
        key = tgdb_candidate_key(row)
        if key in positions:
            old = merged[positions[key]]
            for field in TGDB_REVIEW_FIELDS:
                if field not in ("SelectionStatus", "ReviewReason") and row.get(field):
                    old[field] = row[field]
            merged[positions[key]] = old
        else:
            positions[key] = len(merged)
            merged.append(row)
    return tgdb_write_csv_atomic(
        TGDB_REVIEW_MANIFEST_FILE, merged, TGDB_REVIEW_FIELDS
    )


def tgdb_recovery_records_from_payload(targets, candidate_files, payload):
    """Rebuild review rows from existing candidate images and authoritative TGDB metadata."""
    games = payload.get("data", {}).get("games", [])
    boxart = payload.get("include", {}).get("boxart", {})
    image_data = boxart.get("data", {})
    games_by_id = {
        str(game.get("id", "")).strip(): game
        for game in games if isinstance(game, dict)
    }
    records = []
    for image_path in candidate_files:
        match = re.match(r"^(\d+)-(.+)\.jpg$", image_path.name, re.IGNORECASE)
        if not match:
            continue
        game_id, filename_title = match.groups()
        game = games_by_id.get(game_id)
        if not game:
            continue
        candidate_title = str(game.get("game_title", "")).strip()
        if not candidate_title or tgdb_normalize_title(filename_title) != tgdb_normalize_title(candidate_title):
            continue
        game_platform = str(game.get("platform", "")).strip()
        platform_matches = [
            item for item in targets
            if tgdb_game_matches_item(item, game)
        ]
        if len(platform_matches) != 1:
            continue
        item = platform_matches[0]
        front_images = [
            image for image in image_data.get(game_id, [])
            if isinstance(image, dict)
            and str(image.get("type", "")).casefold() == "boxart"
            and str(image.get("side", "")).casefold() == "front"
            and str(image.get("filename", "")).startswith("boxart/front/")
            and ".." not in Path(str(image.get("filename", ""))).parts
        ]
        relative_image = image_path.name
        for image in front_images[:1]:
            records.append({
                "GameVaultItemID": str(item.get("id", "")),
                "MediaType": "GAMES",
                "GameVaultTitle": str(item.get("title", "")),
                "GameVaultCategory": str(item.get("category", "")),
                "SearchTitle": str(item.get("title", "")),
                "PlatformID": game_platform,
                "TheGamesDBGameID": game_id,
                "CandidateTitle": candidate_title,
                "ReleaseDate": str(game.get("release_date", "") or ""),
                "ArtworkFile": str(image.get("filename", "")),
                "CandidateImage": relative_image,
                "SelectionStatus": "PENDING",
                "ReviewReason": "",
            })
    return records


def tgdb_recover_existing_candidate_queue():
    """Rebuild the TGDB review manifest from already-downloaded images; never downloads images."""
    if not TGDB_KEY_FILE.is_file():
        raise RuntimeError("TheGamesDB API key file is missing.")
    api_key = TGDB_KEY_FILE.read_text(encoding="utf-8-sig").strip()
    if not api_key or any(char.isspace() for char in api_key):
        raise RuntimeError("TheGamesDB API key is empty or invalid.")

    candidate_files = sorted(
        path for path in TGDB_CANDIDATE_DIR.iterdir()
        if path.is_file() and tgdb_valid_image(path)
    ) if TGDB_CANDIDATE_DIR.is_dir() else []
    ids = sorted({
        match.group(1)
        for path in candidate_files
        if (match := re.match(r"^(\d+)-.+\.jpg$", path.name, re.IGNORECASE))
    })
    if not ids:
        raise RuntimeError("No valid existing TheGamesDB candidate images were found.")

    combined = {"data": {"games": []}, "include": {"boxart": {"data": {}}}}
    endpoint = TGDB_API_BASE.replace("/v1.1", "/v1") + "/Games/ByGameID"
    for offset in range(0, len(ids), 35):
        batch = ids[offset:offset + 35]
        params = {"apikey": api_key, "id": ",".join(batch), "include": "boxart,platform"}
        url = endpoint + "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 GameVault/2.1"}
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, dict) or str(payload.get("status", "")).casefold() != "success":
            raise RuntimeError("TheGamesDB did not return a successful metadata response.")
        combined["data"]["games"].extend(payload.get("data", {}).get("games", []))
        batch_images = payload.get("include", {}).get("boxart", {}).get("data", {})
        combined["include"]["boxart"]["data"].update(batch_images)

    targets = tgdb_scan_allowed_game_targets()
    recovered = tgdb_recovery_records_from_payload(targets, candidate_files, combined)
    if not recovered:
        raise RuntimeError(
            "No candidate records could be matched safely. The existing images and manifest were left unchanged."
        )

    # Recover the one row from the malformed literal-separator CSV, if present.
    existing = []
    if TGDB_REVIEW_MANIFEST_FILE.is_file():
        raw = TGDB_REVIEW_MANIFEST_FILE.read_text(encoding="utf-8-sig")
        if "\\r\\n" in raw and "\r\n" not in raw:
            raw = raw.replace("\\r\\n", "\n")
        reader = csv.DictReader(io.StringIO(raw))
        if tuple(reader.fieldnames or ()) == tuple(TGDB_REVIEW_FIELDS):
            existing = [dict(row) for row in reader]

    merged = []
    positions = {}
    for row in existing + recovered:
        normalized = {field: str(row.get(field, "") or "") for field in TGDB_REVIEW_FIELDS}
        if not normalized["GameVaultItemID"] or not normalized["TheGamesDBGameID"].isdigit():
            continue
        if not normalized["ArtworkFile"].startswith("boxart/front/"):
            continue
        if tgdb_candidate_path(normalized) is None:
            continue
        key = tgdb_candidate_key(normalized)
        if key in positions:
            old = merged[positions[key]]
            # Existing explicit decisions always win over reconstructed PENDING rows.
            if str(old.get("SelectionStatus", "")).upper() in ("SELECTED", "REJECTED"):
                continue
            if str(normalized.get("SelectionStatus", "")).upper() in ("SELECTED", "REJECTED"):
                merged[positions[key]] = normalized
        else:
            positions[key] = len(merged)
            merged.append(normalized)

    if not merged:
        raise RuntimeError("No valid rows remained after validating the candidate images.")

    backup_path = None
    if TGDB_REVIEW_MANIFEST_FILE.exists():
        backup_dir = TGDB_REVIEW_DIR / "Backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup_path = backup_dir / f"TheGamesDB-Artwork-Candidates-pre-recovery-{stamp}.csv"
        shutil.copy2(TGDB_REVIEW_MANIFEST_FILE, backup_path)

    if not tgdb_write_csv_atomic(TGDB_REVIEW_MANIFEST_FILE, merged, TGDB_REVIEW_FIELDS):
        raise RuntimeError("Could not write the recovered manifest.")
    ok, verified = tgdb_read_review_records()
    if not ok or len(verified) != len(merged) or any(tgdb_candidate_path(row) is None for row in verified):
        if backup_path and backup_path.is_file():
            shutil.copy2(backup_path, TGDB_REVIEW_MANIFEST_FILE)
        raise RuntimeError("The recovered manifest failed verification; the original was restored.")
    return {
        "images_checked": len(candidate_files),
        "records_recovered": len(verified),
        "unique_games": len({row["GameVaultItemID"] for row in verified}),
        "backup": str(backup_path) if backup_path else "",
    }


TGDB_QUOTA_EXHAUSTED_THIS_SESSION = False


def tgdb_search_and_stage(item: dict, error_details=None):
    """Search TheGamesDB only; download front-boxart candidates into the review area."""
    global TGDB_LAST_REQUEST_AT, TGDB_QUOTA_EXHAUSTED_THIS_SESSION
    def note(message):
        if error_details is not None:
            error_details.append(str(message)[:300])
    if not artwork_provider_enabled("TheGamesDB"):
        return "DISABLED", 0, 0, 0
    if TGDB_QUOTA_EXHAUSTED_THIS_SESSION:
        note("TheGamesDB HTTP 429: quota/rate limit reached; remaining requests skipped this session.")
        return "QUOTA_EXHAUSTED", 0, 0, 0
    if not TGDB_KEY_FILE.is_file():
        note("TheGamesDB API key file is missing.")
        return "TOKEN_MISSING", 0, 0, 0
    try:
        api_key = TGDB_KEY_FILE.read_text(encoding="utf-8-sig").strip()
    except Exception as exc:
        note(f"Could not read TheGamesDB API key: {type(exc).__name__}: {exc}")
        return "TOKEN_ERROR", 0, 0, 0
    if not api_key or any(ch.isspace() for ch in api_key):
        note("TheGamesDB API key is blank or contains whitespace.")
        return "TOKEN_INVALID", 0, 0, 0

    title = str(item.get("title", "")).strip()
    if not title:
        return "INVALID_INPUT", 0, 0, 0

    params = {
        "apikey": api_key,
        "name": title,
        "include": "boxart,platform",
        "page": "1",
    }
    platform_id = tgdb_platform_id(item)
    if platform_id is None:
        note(f"No TheGamesDB platform mapping is configured for {item.get('category', '')} / {item.get('system', '')}.")
        return "UNSUPPORTED_PLATFORM", 0, 0, 0
    params["filter[platform]"] = str(platform_id)

    url = TGDB_API_BASE + "/Games/ByGameName?" + urllib.parse.urlencode(params)
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 GameVault/2.1"}
        )
        # TheGamesDB can throttle bursts. Space requests and retry temporary
        # 429/503 responses with bounded backoff; never retry bad input or auth errors.
        for attempt in range(3):
            elapsed = time.monotonic() - TGDB_LAST_REQUEST_AT
            if elapsed < TGDB_MIN_REQUEST_INTERVAL:
                time.sleep(TGDB_MIN_REQUEST_INTERVAL - elapsed)
            try:
                with urllib.request.urlopen(request, timeout=25) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                TGDB_LAST_REQUEST_AT = time.monotonic()
                break
            except Exception as request_exc:
                TGDB_LAST_REQUEST_AT = time.monotonic()
                status_code = getattr(request_exc, "code", None)
                if status_code == 429:
                    TGDB_QUOTA_EXHAUSTED_THIS_SESSION = True
                    note("TheGamesDB HTTP 429: stopping requests for this session; no retry.")
                    raise
                if status_code != 503 or attempt >= 2:
                    raise
                retry_after = ""
                headers = getattr(request_exc, "headers", None)
                if headers is not None:
                    retry_after = str(headers.get("Retry-After", "") or "").strip()
                try:
                    delay = max(1.0, min(60.0, float(retry_after)))
                except (TypeError, ValueError):
                    delay = (5.0, 15.0)[attempt]
                note(
                    f"TheGamesDB rate limit (HTTP {status_code}); "
                    f"retrying after {delay:g}s ({attempt + 1}/2)."
                )
                time.sleep(delay)
    except Exception as exc:
        note(f"TheGamesDB request failed: {type(exc).__name__}: {exc}")
        return "API_ERROR", 0, 0, 0

    if not isinstance(payload, dict) or str(payload.get("status", "")).casefold() != "success":
        note(f"TheGamesDB returned an unsuccessful or invalid response: {str(payload)[:220]}")
        return "API_ERROR", 0, 0, 0

    games = payload.get("data", {}).get("games", [])
    boxart = payload.get("include", {}).get("boxart", {})
    base_urls = boxart.get("base_url", {})
    image_base = str(base_urls.get("medium") or base_urls.get("original") or TGDB_IMAGE_BASE)
    image_data = boxart.get("data", {})
    candidates = []
    matched = 0
    staged = 0
    download_errors = 0

    # Use only the first exact-title, exact-platform game record with a valid
    # front cover. Do not stage regional/subtitle variants or other platforms.
    selected_game = next((
        game for game in (games if isinstance(games, list) else [])
        if str(game.get("id", "")).strip().isdigit()
        and tgdb_game_matches_item(item, game)
        and any(
            isinstance(img, dict)
            and str(img.get("type", "")).casefold() == "boxart"
            and str(img.get("side", "")).casefold() == "front"
            and str(img.get("filename", "")).startswith("boxart/front/")
            and ".." not in Path(str(img.get("filename", ""))).parts
            for img in image_data.get(str(game.get("id", "")).strip(), [])
        )
    ), None)
    if selected_game is not None:
        game = selected_game
        game_id = str(game.get("id", "")).strip()
        candidate_title = str(game.get("game_title", "")).strip()
        images = image_data.get(game_id, [])
        front_images = [
            img for img in images
            if isinstance(img, dict)
            and str(img.get("type", "")).casefold() == "boxart"
            and str(img.get("side", "")).casefold() == "front"
            and str(img.get("filename", "")).startswith("boxart/front/")
            and ".." not in Path(str(img.get("filename", ""))).parts
        ][:1]
        for image in front_images:
            matched += 1
            artwork_file = str(image["filename"])
            safe_title = re.sub(r"[^a-zA-Z0-9._-]+", "-", candidate_title).strip("-")[:70] or "game"
            destination = TGDB_CANDIDATE_DIR / f"{game_id}-{safe_title}.jpg"
            local_image = ""
            if not tgdb_valid_image(destination):
                temp_path = None
                try:
                    TGDB_CANDIDATE_DIR.mkdir(parents=True, exist_ok=True)
                    image_url = image_base.rstrip("/") + "/" + urllib.parse.quote(artwork_file, safe="/")
                    image_request = urllib.request.Request(
                        image_url, headers={"User-Agent": "Mozilla/5.0 GameVault/2.1"}
                    )
                    with urllib.request.urlopen(image_request, timeout=25) as response:
                        data = response.read()
                    if len(data) <= 1500:
                        raise ValueError("Image response too small")
                    with tempfile.NamedTemporaryFile(
                        prefix="gamevault-tgdb-candidate-", suffix=".tmp",
                        dir=str(TGDB_CANDIDATE_DIR), delete=False
                    ) as stream:
                        temp_path = Path(stream.name)
                        stream.write(data)
                    if not tgdb_valid_image(temp_path):
                        raise ValueError("Invalid image")
                    if not tgdb_valid_image(destination):
                        temp_path.replace(destination)
                        temp_path = None
                except Exception as exc:
                    note(f"TheGamesDB image download failed for {candidate_title}: {type(exc).__name__}: {exc}")
                finally:
                    if temp_path is not None:
                        try:
                            temp_path.unlink(missing_ok=True)
                        except Exception:
                            pass
            if tgdb_valid_image(destination):
                local_image = destination.resolve().relative_to(
                    TGDB_CANDIDATE_DIR.resolve()
                ).as_posix()
                staged += 1
            else:
                download_errors += 1
                note(f"TheGamesDB image download/validation failed for {candidate_title} ({artwork_file})")
            if local_image:
                candidates.append({
                    "GameVaultItemID": str(item["id"]),
                    "MediaType": "GAMES",
                    "GameVaultTitle": title,
                    "GameVaultCategory": str(item.get("category", "")),
                    "SearchTitle": title,
                    "PlatformID": str(platform_id or game.get("platform", "")),
                    "TheGamesDBGameID": game_id,
                    "CandidateTitle": candidate_title,
                    "ReleaseDate": str(game.get("release_date", "") or ""),
                    "ArtworkFile": artwork_file,
                    "CandidateImage": local_image,
                    "SelectionStatus": "PENDING",
                    "ReviewReason": "",
                })

    if candidates and not tgdb_merge_review_records(candidates):
        note("TheGamesDB review manifest could not be updated.")
        return "MANIFEST_ERROR", matched, staged, download_errors
    return ("CANDIDATES" if candidates else "EMPTY"), matched, staged, download_errors


def tgdb_set_review_decision(candidate: dict, decision: str, reason: str = "") -> str:
    decision = str(decision or "").strip().upper()
    if decision not in ("SELECTED", "REJECTED"):
        return "INVALID_DECISION"
    ok, review_rows = tgdb_read_review_records()
    if not ok:
        return "REVIEW_READ_ERROR"
    key = tgdb_candidate_key(candidate)
    matches = [i for i, row in enumerate(review_rows) if tgdb_candidate_key(row) == key]
    if len(matches) != 1:
        return "CANDIDATE_MISSING_OR_AMBIGUOUS"
    row = dict(review_rows[matches[0]])
    if decision == "SELECTED" and tgdb_candidate_path(row) is None:
        return "CANDIDATE_IMAGE_INVALID"
    row["SelectionStatus"] = decision
    row["ReviewReason"] = "" if decision == "SELECTED" else str(reason or "").strip()
    review_rows[matches[0]] = row

    approval_rows = []
    approval_fields = []
    if TGDB_APPROVAL_FILE.exists():
        try:
            with TGDB_APPROVAL_FILE.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                approval_fields = list(reader.fieldnames or [])
                approval_rows = [dict(r) for r in reader]
        except Exception:
            return "APPROVAL_READ_ERROR"

    required_fields = [
        "GameVaultItemID", "GameVaultCategory", "GameVaultTitle",
        "PlatformID", "TheGamesDBGameID", "ArtworkFile",
        "SelectionStatus", "ReviewReason",
    ]
    for field in required_fields:
        if field not in approval_fields:
            approval_fields.append(field)
    if not approval_fields:
        approval_fields = required_fields

    identity = (
        str(row.get("GameVaultCategory", "")).casefold(),
        str(row.get("PlatformID", "")),
        tgdb_normalize_title(row.get("GameVaultTitle", "")),
    )
    if decision == "SELECTED":
        superseded_ids = set()
        for old in approval_rows:
            old_identity = (
                str(old.get("GameVaultCategory", "")).casefold(),
                str(old.get("PlatformID", "")),
                tgdb_normalize_title(old.get("GameVaultTitle", "")),
            )
            if old_identity == identity and str(old.get("SelectionStatus", "")).upper() == "SELECTED":
                old["SelectionStatus"] = "SUPERSEDED"
                superseded_ids.add((
                    str(old.get("TheGamesDBGameID", "")),
                    str(old.get("ArtworkFile", "")),
                ))
        for review_row in review_rows:
            if (
                str(review_row.get("GameVaultCategory", "")).casefold() == identity[0]
                and str(review_row.get("PlatformID", "")) == identity[1]
                and tgdb_normalize_title(review_row.get("GameVaultTitle", "")) == identity[2]
                and tgdb_candidate_key(review_row) != key
                and str(review_row.get("SelectionStatus", "")).upper() in ("", "PENDING", "SELECTED")
            ):
                review_row["SelectionStatus"] = "SUPERSEDED"
        approval_rows.append({
            "GameVaultItemID": row.get("GameVaultItemID", ""),
            "GameVaultCategory": row.get("GameVaultCategory", ""),
            "GameVaultTitle": row.get("GameVaultTitle", ""),
            "PlatformID": row.get("PlatformID", ""),
            "TheGamesDBGameID": row.get("TheGamesDBGameID", ""),
            "ArtworkFile": row.get("ArtworkFile", ""),
            "SelectionStatus": "SELECTED",
            "ReviewReason": "",
        })
    else:
        for old in approval_rows:
            if (
                str(old.get("TheGamesDBGameID", "")) == str(row.get("TheGamesDBGameID", ""))
                and str(old.get("ArtworkFile", "")) == str(row.get("ArtworkFile", ""))
                and str(old.get("SelectionStatus", "")).upper() == "SELECTED"
            ):
                old["SelectionStatus"] = "REJECTED"
                old["ReviewReason"] = row["ReviewReason"]

    old_review = TGDB_REVIEW_MANIFEST_FILE.read_bytes() if TGDB_REVIEW_MANIFEST_FILE.exists() else None
    old_approval = TGDB_APPROVAL_FILE.read_bytes() if TGDB_APPROVAL_FILE.exists() else None
    if not tgdb_write_csv_atomic(TGDB_REVIEW_MANIFEST_FILE, review_rows, TGDB_REVIEW_FIELDS):
        return "REVIEW_WRITE_ERROR"
    if not tgdb_write_csv_atomic(TGDB_APPROVAL_FILE, approval_rows, approval_fields):
        try:
            if old_review is None:
                TGDB_REVIEW_MANIFEST_FILE.unlink(missing_ok=True)
            else:
                TGDB_REVIEW_MANIFEST_FILE.write_bytes(old_review)
            if old_approval is None:
                TGDB_APPROVAL_FILE.unlink(missing_ok=True)
            else:
                TGDB_APPROVAL_FILE.write_bytes(old_approval)
        except Exception:
            return "ROLLBACK_ERROR"
        return "APPROVAL_WRITE_ERROR"
    return "OK"


def copy_artwork_to_cache(source_path: Path, dest_path: Path) -> bool:
    """Atomically replace cached artwork with the explicitly approved candidate."""
    temp_path = None
    try:
        if not tgdb_valid_image(source_path):
            return False
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix="gamevault-selected-art-", suffix=".tmp",
            dir=str(dest_path.parent), delete=False
        ) as stream:
            temp_path = Path(stream.name)
            with Path(source_path).open("rb") as source:
                shutil.copyfileobj(source, stream)
        if not tgdb_valid_image(temp_path):
            return False
        os.replace(str(temp_path), str(dest_path))
        temp_path = None
        return tgdb_valid_image(dest_path)
    except Exception:
        return False
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


def game_artwork_inventory_roots():
    """The six and only six approved game-artwork source directories."""
    return {
        "Amazon": HDD_GAMES / "Amazon Games",
        "ROMs": HDD_GAMES / "Emulation" / "ROMs",
        "The Simpsons Hit and Run": HDD_GAMES / "Emulation" / "The Simpsons Hit and Run",
        "Xbox 360": HDD_GAMES / "Emulation" / "Xbox 360" / "Xbox 360 ISO",
        "GOG": HDD_GAMES / "GOG",
        "GOG Offline Installer": HDD_GAMES / "GOG Offline Installer",
    }


def game_artwork_inventory_filter_group(rows, group=None):
    """Return only inventory rows belonging to the requested fetch menu group."""
    source_groups = {
        "PC": {"Amazon", "GOG", "GOG Offline Installer", "The Simpsons Hit and Run"},
        "ROMs": {"ROMs"},
        "Xbox 360": {"Xbox 360"},
    }
    if group is None:
        return list(rows)
    if group not in source_groups:
        raise ValueError("Unknown game artwork fetch group: " + str(group))
    allowed_sources = source_groups[group]
    return [row for row in rows if str(row.get("Source", "")).strip() in allowed_sources]


def game_artwork_inventory_source(item, roots):
    folder = Path(str(item.get("folder_path") or item.get("source_path") or ""))
    for source, root in roots.items():
        try:
            folder.resolve().relative_to(Path(root).resolve())
            return source
        except Exception:
            continue
    return ""


def game_artwork_inventory_provider(item, source):
    system = str(item.get("system", "") or "").strip()
    if source == "Xbox 360" or system.casefold() == "xbox 360":
        return "x360db"
    if source == "ROMs" and system in LIBRETRO_SYSTEM_REPOS:
        return "Libretro"
    if source in ("Amazon", "GOG", "GOG Offline Installer", "The Simpsons Hit and Run"):
        return "GOG"
    return ""


def game_artwork_inventory_records(targets, roots, approved_ids=None):
    """Build deterministic rows from known GameVault catalogue identities."""
    approved_ids = set(approved_ids or ())
    records = []
    seen = set()
    for item in targets:
        if not isinstance(item, dict) or item.get("kind", "game") != "game":
            continue
        item_id = str(item.get("id", "") or "").strip()
        title = str(item.get("title", "") or "").strip()
        folder_path = str(item.get("folder_path") or item.get("source_path") or "").strip()
        source = game_artwork_inventory_source(item, roots)
        provider = game_artwork_inventory_provider(item, source)
        if not item_id or not title or not folder_path or not source or not provider:
            continue
        identity_key = (item_id, folder_path.casefold())
        if identity_key in seen:
            continue
        seen.add(identity_key)
        category = (
            "Amazon" if source == "Amazon"
            else "GOG" if source in ("GOG", "GOG Offline Installer")
            else "PC Mod" if source == "The Simpsons Hit and Run"
            else "Xbox 360" if source == "Xbox 360"
            else str(item.get("category", "") or item.get("system", ""))
        )
        platform = str(item.get("system", "") or (
            "PC" if source in ("Amazon", "GOG", "GOG Offline Installer", "The Simpsons Hit and Run")
            else "Xbox 360" if source == "Xbox 360"
            else item.get("category", "")
        )).strip()
        if source == "ROMs" and not platform:
            continue
        artwork_identity = f"{provider}|{category.casefold()}|{artwork_provider_normalize_title(title)}"
        approval_identity = f"{provider}|{category.casefold()}|{artwork_provider_normalize_title(title)}"
        is_approved = (item_id in approved_ids or approval_identity in approved_ids
                       or (provider == "GOG" and f"TheGamesDB|{category.casefold()}|{artwork_provider_normalize_title(title)}" in approved_ids))
        launch_action = str(item.get("launch_action", "") or "").upper()
        if launch_action not in ("PLAY", "INSTALL"):
            launch_action = "INSTALL" if source == "GOG Offline Installer" else "PLAY"
        records.append({
            "GameVaultItemID": item_id,
            "GameTitle": title,
            "Source": source,
            "Platform": platform,
            "FolderPath": folder_path,
            "LaunchAction": launch_action,
            "ArtworkProvider": provider,
            "TheGamesDBPlatformID": (
                str(tgdb_platform_id({"category": category, "system": platform}) or "")
                if provider == "TheGamesDB" else ""
            ),
            "TheGamesDBGameID": "",
            "ArtworkIdentity": artwork_identity,
            "ArtworkStatus": "APPROVED" if is_approved else "PENDING",
        })
    records.sort(key=lambda row: (
        row["Source"].casefold(), row["Platform"].casefold(),
        row["GameTitle"].casefold(), row["FolderPath"].casefold(),
        row["LaunchAction"],
    ))
    return records


def game_artwork_inventory_write(path, records):
    fields = GAME_ARTWORK_INVENTORY_FIELDS
    return tgdb_write_csv_atomic(path, records, fields)


def game_artwork_inventory_read(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != tuple(GAME_ARTWORK_INVENTORY_FIELDS):
                return False, []
            return True, [dict(row) for row in reader]
    except FileNotFoundError:
        return True, []
    except Exception:
        return False, []


def game_artwork_inventory_update(path, item_id, status, game_ids=None):
    ok, rows = game_artwork_inventory_read(path)
    if not ok:
        return False
    changed = False
    game_ids = [str(value).strip() for value in (game_ids or []) if str(value).strip()]
    for row in rows:
        if str(row.get("GameVaultItemID", "")).strip() != str(item_id).strip():
            continue
        row["ArtworkStatus"] = str(status or "PENDING").upper()
        if game_ids:
            row["TheGamesDBGameID"] = ";".join(sorted(set(game_ids)))
        changed = True
    return game_artwork_inventory_write(path, rows) if changed else True



def tgdb_scan_allowed_game_targets():
    """Discover known catalogue identities from the six approved roots only."""
    targets = {}
    roots = game_artwork_inventory_roots()

    amazon_root = roots["Amazon"]
    if amazon_root.is_dir():
        container = amazon_root / "Library" if (amazon_root / "Library").is_dir() else amazon_root
        for folder in sorted(container.iterdir(), key=lambda path: path.name.casefold()):
            if not folder.is_dir() or is_ignored_folder(folder):
                continue
            title = folder.name.strip()
            slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-") or "game"
            item = {
                "id": f"amz-{slug}", "kind": "game", "title": title,
                "category": "Amazon", "folder_path": str(folder),
                "source_path": str(folder), "launch_action": "PLAY",
            }
            targets[(item["id"], str(folder))] = item

    for root_name, prefix, action in (
        ("GOG", "gog", "PLAY"),
        ("GOG Offline Installer", "gog-install", "INSTALL"),
    ):
        root = roots[root_name]
        if not root.is_dir():
            continue
        for folder in sorted(root.iterdir(), key=lambda path: path.name.casefold()):
            if not folder.is_dir() or is_ignored_folder(folder):
                continue
            title = folder.name.replace(" Offline Installer", "").strip()
            if not title:
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-") or "game"
            item = {
                "id": f"{prefix}-{slug}", "kind": "game", "title": title,
                "category": "GOG", "folder_path": str(folder),
                "source_path": str(folder), "launch_action": action,
            }
            targets[(item["id"], str(folder))] = item

    roms_root = roots["ROMs"]
    if roms_root.is_dir():
        for item in scan_emulation_game_targets():
            path = str(item.get("source_path") or item.get("folder_path") or "")
            try:
                Path(path).resolve().relative_to(roms_root.resolve())
                targets[(item["id"], path)] = dict(item)
            except Exception:
                pass

    for item in scan_emulation_game_targets():
        if str(item.get("system", "")).casefold() == "xbox 360":
            path = str(item.get("source_path") or item.get("folder_path") or "")
            targets[(item["id"], path)] = dict(item)

    simpsons_root = roots["The Simpsons Hit and Run"]
    if simpsons_root.is_dir():
        item = {
            "id": "pc-simpsons-hit-and-run", "kind": "game",
            "title": "The Simpsons: Hit & Run", "category": "PC Mod",
            "folder_path": str(simpsons_root), "source_path": str(simpsons_root),
            "launch_action": "PLAY",
        }
        targets[(item["id"], str(simpsons_root))] = item

    return sorted(
        targets.values(),
        key=lambda item: (
            str(item.get("category", "")).casefold(),
            str(item.get("title", "")).casefold(),
            str(item.get("source_path", "")).casefold(),
        ),
    )

def tgdb_game_target_breakdown(targets):
    """Count scan targets by storefront and individual emulation system."""
    counts = {}
    for item in targets:
        category = str(item.get("category", "") or "").strip()
        system = str(item.get("system", "") or "").strip()
        if system.casefold() == "xbox 360" or category.casefold() == "xbox 360":
            label = "Xbox 360"
        elif system:
            label = f"Emulation — {system}"
        elif category.casefold() == "emulation":
            label = "Emulation — Unclassified"
        else:
            label = category or "Other"
        counts[label] = counts.get(label, 0) + 1
    return dict(sorted(counts.items(), key=lambda pair: pair[0].casefold()))



def artwork_provider_config(provider):
    configs = {
        "Libretro": (LIBRETRO_CANDIDATE_DIR, LIBRETRO_REVIEW_MANIFEST_FILE, LIBRETRO_APPROVAL_FILE),
        "x360db": (X360DB_CANDIDATE_DIR, X360DB_REVIEW_MANIFEST_FILE, X360DB_APPROVAL_FILE),
        "GOG": (GOG_CANDIDATE_DIR, GOG_REVIEW_MANIFEST_FILE, GOG_APPROVAL_FILE),
    }
    return configs.get(str(provider or "").strip())


def artwork_provider_normalize_title(value):
    value = unicodedata.normalize("NFKD", str(value or "").casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def libretro_base_title(value):
    value = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(value or ""))
    return artwork_provider_normalize_title(value)


def libretro_candidate_matches(item, entries):
    """Return one deterministic best filename match for the ROM title."""
    wanted = artwork_provider_normalize_title(item.get("title", ""))
    if not wanted:
        return []
    usable = [
        entry for entry in entries
        if isinstance(entry, dict)
        and str(entry.get("name", "")).lower().endswith(".png")
        and str(entry.get("type", "file")).lower() == "file"
    ]
    exact = [
        entry for entry in usable
        if artwork_provider_normalize_title(Path(str(entry.get("name", "")).strip()).stem) == wanted
    ]
    if exact:
        matches = exact
    else:
        # Apply only explicitly reviewed aliases for the current ROM system.
        # Comparing normalized complete titles avoids unrelated substring hits.
        system = str(item.get("system", "") or "").strip()
        alias_titles = globals().get("LIBRETRO_TITLE_ALIASES", {}).get(system, {}).get(wanted, ())
        alias_keys = {libretro_base_title(title) for title in alias_titles}
        alias_matches = [
            entry for entry in usable
            if libretro_base_title(Path(str(entry.get("name", "")).strip()).stem) in alias_keys
        ] if alias_keys else []
        if alias_matches:
            matches = alias_matches
        else:
            base = libretro_base_title(item.get("title", ""))
            if not base:
                return []
            matches = [
                entry for entry in usable
                if libretro_base_title(Path(str(entry.get("name", "")).strip()).stem) == base
            ]

    # Libretro often stores multiple dump/revision/region variants for one ROM.
    # Keep review manageable: stage only the first filename in stable lexical
    # order. This is not an approval; the user still chooses the artwork.
    return sorted(
        matches,
        key=lambda entry: str(entry.get("name", "")).strip().casefold(),
    )[:1]


def x360db_candidate_matches(item, entries):
    """Match Xbox 360 entries by full normalized title; never use fuzzy matching."""
    wanted = artwork_provider_normalize_title(item.get("title", ""))
    if not wanted:
        return []
    return [
        entry for entry in entries
        if isinstance(entry, dict)
        and artwork_provider_normalize_title(entry.get("title", "")) == wanted
        and str(entry.get("id", "")).strip()
        and str(entry.get("boxart", "") or "").strip().lower().startswith(("http://", "https://"))
    ]


def provider_candidate_key(record):
    return (
        str(record.get("GameVaultItemID", "")).strip(),
        str(record.get("ProviderGameID", "")).strip(),
        str(record.get("ArtworkURL", "")).strip(),
    )


def provider_read_review_records(provider):
    config = artwork_provider_config(provider)
    if not config:
        return False, []
    manifest = config[1]
    if not manifest.exists():
        return True, []
    try:
        with manifest.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != tuple(ART_PROVIDER_FIELDS):
                return False, []
            return True, [dict(row) for row in reader]
    except Exception:
        return False, []


def provider_candidate_path(provider, record):
    config = artwork_provider_config(provider)
    if not config:
        return None
    root = config[0]
    relative = str(record.get("CandidateImage", "") or "").strip()
    if not relative or Path(relative).is_absolute():
        return None
    try:
        resolved_root = root.resolve()
        path = (resolved_root / relative).resolve()
        path.relative_to(resolved_root)
        return path if tgdb_valid_image(path) else None
    except Exception:
        return None


def provider_merge_review_records(provider, incoming_records, item=None):
    config = artwork_provider_config(provider)
    if not config:
        return False
    ok, existing = provider_read_review_records(provider)
    if not ok:
        return False
    merged = list(existing)
    positions = {provider_candidate_key(row): index for index, row in enumerate(merged)}
    for incoming in incoming_records:
        row = {field: str(incoming.get(field, "") or "") for field in ART_PROVIDER_FIELDS}
        if not row["GameVaultItemID"] or not row["ProviderGameID"] or not row["ArtworkURL"]:
            continue
        if provider_candidate_path(provider, row) is None:
            continue
        if not row["SelectionStatus"]:
            row["SelectionStatus"] = "PENDING"
        key = provider_candidate_key(row)
        if key in positions:
            old = merged[positions[key]]
            for field in ART_PROVIDER_FIELDS:
                if field not in ("SelectionStatus", "ReviewReason") and row.get(field):
                    old[field] = row[field]
            # Explicit re-fetch after rejecting the displayed cover can
            # reopen a different image for review, never auto-approve it.
            if item is not None and (manual_artwork_is_rejected(item) or manual_artwork_is_reset(item)):
                old["SelectionStatus"] = "PENDING"
                old["ReviewReason"] = ""
        else:
            positions[key] = len(merged)
            merged.append(row)
    return tgdb_write_csv_atomic(config[1], merged, ART_PROVIDER_FIELDS)


def provider_set_review_decision(provider, candidate, decision, reason=""):
    config = artwork_provider_config(provider)
    if not config:
        return "UNKNOWN_PROVIDER"
    decision = str(decision or "").strip().upper()
    if decision not in ("SELECTED", "REJECTED"):
        return "INVALID_DECISION"
    ok, rows = provider_read_review_records(provider)
    if not ok:
        return "REVIEW_READ_ERROR"
    key = provider_candidate_key(candidate)
    matches = [index for index, row in enumerate(rows) if provider_candidate_key(row) == key]
    if len(matches) != 1:
        return "CANDIDATE_MISSING_OR_AMBIGUOUS"
    row = dict(rows[matches[0]])
    if decision == "SELECTED" and provider_candidate_path(provider, row) is None:
        return "CANDIDATE_IMAGE_INVALID"
    row["SelectionStatus"] = decision
    row["ReviewReason"] = "" if decision == "SELECTED" else str(reason or "").strip()
    rows[matches[0]] = row

    approval_file = config[2]
    approval_fields = list(ART_PROVIDER_FIELDS)
    approval_rows = []
    if approval_file.exists():
        try:
            with approval_file.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                approval_rows = [dict(value) for value in reader]
                if reader.fieldnames:
                    approval_fields = list(reader.fieldnames)
                    for field in ART_PROVIDER_FIELDS:
                        if field not in approval_fields:
                            approval_fields.append(field)
        except Exception:
            return "APPROVAL_READ_ERROR"

    identity = str(row.get("GameVaultItemID", "")).strip()
    if decision == "SELECTED":
        for old in approval_rows:
            if str(old.get("GameVaultItemID", "")).strip() == identity and str(old.get("SelectionStatus", "")).upper() == "SELECTED":
                old["SelectionStatus"] = "SUPERSEDED"
        for other in rows:
            if (
                str(other.get("GameVaultItemID", "")).strip() == identity
                and provider_candidate_key(other) != key
                and str(other.get("SelectionStatus", "")).upper() in ("", "PENDING", "SELECTED")
            ):
                other["SelectionStatus"] = "SUPERSEDED"
        approval_rows.append({
            **{field: row.get(field, "") for field in ART_PROVIDER_FIELDS},
            "SelectionStatus": "SELECTED",
            "ReviewReason": "",
        })

    old_review = config[1].read_bytes() if config[1].exists() else None
    old_approval = approval_file.read_bytes() if approval_file.exists() else None
    if not tgdb_write_csv_atomic(config[1], rows, ART_PROVIDER_FIELDS):
        return "REVIEW_WRITE_ERROR"
    if not tgdb_write_csv_atomic(approval_file, approval_rows, approval_fields):
        try:
            if old_review is None:
                config[1].unlink(missing_ok=True)
            else:
                config[1].write_bytes(old_review)
            if old_approval is None:
                approval_file.unlink(missing_ok=True)
            else:
                approval_file.write_bytes(old_approval)
        except Exception:
            return "ROLLBACK_ERROR"
        return "APPROVAL_WRITE_ERROR"
    return "OK"


def artwork_provider_cached_json(path, url, ttl=ART_PROVIDER_CACHE_TTL):
    path = Path(path)
    if path.is_file():
        try:
            if time.time() - path.stat().st_mtime < ttl:
                with path.open("r", encoding="utf-8") as stream:
                    return json.load(stream)
        except Exception:
            pass
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 GameVault/2.1"}
    )
    with urllib.request.urlopen(request, timeout=40) as response:
        payload = json.loads(response.read().decode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="",
            prefix="gamevault-art-provider-", suffix=".tmp",
            dir=str(path.parent), delete=False
        ) as stream:
            temp_path = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False)
        os.replace(str(temp_path), str(path))
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return payload


GOG_VERIFIED_TITLE_ALIASES = {
    # Verified Windows game: BioShock Infinite Complete Edition, product 1752654506.
    "bioshock infinite": {
        "id": "1752654506",
        "titles": ("BioShock Infinite Complete Edition",),
    },
    # Verified GOG Windows game catalogue entry for the base Dishonored title.
    "dishonored": {
        "id": "1701063787",
        "titles": ("Dishonored - Definitive Edition",),
    },
    # Confirmed against GOG's catalogue: product 1213504814.
    "middle earth shadow of mordor": {
        "id": "1213504814",
        "titles": ("Middle-earth: Shadow of Mordor Game of the Year Edition",),
    },
}

GOG_VERIFIED_PRODUCT_IDS = {
    # GOG DB lists this as the Windows game product; not the package 1891344864.
    "the outer worlds spacer s choice edition": "1986509485",
}


def gog_search_queries(title):
    """Search GOG using the actual library title; no per-game IDs or aliases."""
    return [str(title or "").strip()]


def gog_normalize_title(value):
    """Ignore punctuation and trademark marks when comparing catalogue titles."""
    return artwork_provider_normalize_title(str(value or "").replace("™", "").replace("®", ""))


def gog_catalog_matches(item, products):
    """One exact match, otherwise up to three closely related Windows games for review."""
    import difflib

    wanted = gog_normalize_title(item.get("title", ""))
    if not wanted or not isinstance(products, list):
        return []
    exact, alternatives = [], []
    wanted_words = wanted.split()
    for product in products:
        if not isinstance(product, dict) or product.get("productType") != "game":
            continue
        systems = product.get("operatingSystems", [])
        if not isinstance(systems, list) or "windows" not in [str(v).casefold() for v in systems]:
            continue
        title = str(product.get("title", "")).strip()
        game_id = str(product.get("id", "") or "").strip()
        normalized = gog_normalize_title(title)
        url = str(product.get("coverVertical", "") or "").strip()
        parsed = urllib.parse.urlsplit(url)
        if (not game_id or not normalized or parsed.scheme != "https" or
                not parsed.netloc or parsed.username or parsed.password):
            continue
        candidate = {"id": game_id, "title": title, "download_url": url}
        if normalized == wanted:
            exact.append(candidate)
            continue
        # Require the full requested game name as a word-prefix. This accepts
        # editions but rejects similarly named sequels and unrelated titles.
        words = normalized.split()
        if len(words) <= len(wanted_words) or words[:len(wanted_words)] != wanted_words:
            continue
        suffix = words[len(wanted_words):]
        if any(word in suffix for word in ("dlc", "soundtrack", "season", "pass", "upgrade", "pack")):
            continue
        similarity = difflib.SequenceMatcher(None, wanted, normalized).ratio()
        alternatives.append((similarity, len(suffix), candidate))
    if exact:
        return exact[:1]
    alternatives.sort(key=lambda row: (-row[0], row[1], row[2]["title"].casefold()))
    seen = set()
    result = []
    for _, _, candidate in alternatives:
        if candidate["id"] in seen:
            continue
        seen.add(candidate["id"])
        result.append(candidate)
        if len(result) == 3:
            break
    return result


def gog_verified_mafia_ii_page_match(item, error_details=None):
    """Fallback to the user's exact GOG product page, not unrelated search hits."""
    if gog_normalize_title(item.get("title", "")) != "mafia ii definitive edition":
        return []
    url = "https://www.gog.com/en/game/mafia_ii_definitive_edition"
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 GameVault/2.1"}
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            page = response.read().decode("utf-8", errors="replace")
        metadata = {}
        for tag in re.findall(r"<meta\\b[^>]*>", page, flags=re.IGNORECASE):
            attributes = dict(
                (key.casefold(), html.unescape(value))
                for key, value in re.findall(
                    r"""([a-zA-Z_:][-a-zA-Z0-9_:]*)\s*=\s*["']([^"']*)["']""",
                    tag,
                )
            )
            key = attributes.get("property") or attributes.get("name")
            if key:
                metadata[key.casefold()] = attributes.get("content", "")
        page_title = metadata.get("og:title", "")
        image_url = metadata.get("og:image", "")
        if "mafia ii definitive edition" not in gog_normalize_title(page_title):
            return []
        parsed = urllib.parse.urlsplit(image_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            return []
        return [{"id": "gog-mafia-ii-definitive-edition-page",
                 "title": "Mafia II: Definitive Edition",
                 "download_url": image_url}]
    except Exception as exc:
        if error_details is not None:
            error_details.append(f"GOG Mafia II product page failed: {type(exc).__name__}: {exc}")
        return []


def gog_fetch_and_stage(item, error_details=None):
    """GOG candidate downloads enter the existing approval queue, never the live cache."""
    title = str(item.get("title", "") or "").strip()
    if not title:
        return "EMPTY", 0, 0
    try:
        matches = []
        for query in gog_search_queries(title):
            params = urllib.parse.urlencode({"query": query, "limit": 50})
            request = urllib.request.Request(
                GOG_CATALOG_URL + "?" + params,
                headers={"User-Agent": "Mozilla/5.0 GameVault/2.1", "Accept": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            products = payload.get("products", []) if isinstance(payload, dict) else []
            if not isinstance(products, list):
                raise ValueError("Invalid GOG products response")
            matches = gog_catalog_matches(item, products)
            if matches:
                break
    except Exception as exc:
        if error_details is not None:
            error_details.append(f"GOG catalogue request failed: {type(exc).__name__}: {exc}")
        return "API_ERROR", 0, 0
    if not matches:
        matches = gog_verified_mafia_ii_page_match(item, error_details)
    if not matches:
        return "EMPTY", 0, 0
    records = provider_build_records("GOG", item, matches, error_details)
    if records and not provider_merge_review_records("GOG", records, item=item):
        return "MANIFEST_ERROR", len(matches), 0
    return ("CANDIDATES" if records else "DOWNLOAD_ERROR"), len(matches), len(records)


def libretro_cdn_folder(repo):
    """Convert the Libretro repository name to its public thumbnail playlist folder."""
    return str(repo or "").replace("_-_", " - ").replace("_", " ")


def libretro_direct_candidate_entries(item, repo):
    """Build exact-name thumbnail CDN URLs without using GitHub's rate-limited API."""
    title = str(item.get("title", "")).strip()
    if not title:
        return []
    safe_name = re.sub(r"[&*/:<>?\\|]", "_", title).strip()
    if not safe_name:
        return []
    folder = urllib.parse.quote(libretro_cdn_folder(repo), safe="-")
    filename = urllib.parse.quote(safe_name + ".png", safe="()'!._-")
    return [{
        "name": safe_name + ".png",
        "type": "file",
        "download_url": (
            f"https://thumbnails.libretro.com/{folder}/Named_Boxarts/{filename}"
        ),
    }]


def libretro_boxart_index(repo):
    """Read the official Libretro per-system GitHub tree; the thumbnail CDN is unavailable."""
    cache_path = LIBRETRO_METADATA_DIR / f"{repo}-GitHub-Named_Boxarts.json"
    if cache_path.is_file():
        try:
            if time.time() - cache_path.stat().st_mtime < 7 * 24 * 60 * 60:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(cached, list):
                    return cached
        except Exception:
            pass

    # One cached tree request per console repository, rather than one API call per game.
    # Artwork itself is downloaded from the official repository's raw file URLs.
    url = (
        "https://api.github.com/repos/libretro-thumbnails/"
        + urllib.parse.quote(str(repo), safe="-_")
        + "/git/trees/master?recursive=1"
    )
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "GameVault/2.1",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))

    tree = payload.get("tree", []) if isinstance(payload, dict) else []
    if not isinstance(tree, list):
        raise RuntimeError("Libretro GitHub returned an invalid repository tree.")
    if payload.get("truncated"):
        raise RuntimeError(f"Libretro GitHub tree was truncated for {repo}; refusing an incomplete index.")

    entries = []
    for node in tree:
        if not isinstance(node, dict) or node.get("type") != "blob":
            continue
        path = str(node.get("path", "")).strip()
        if not path.startswith("Named_Boxarts/"):
            continue
        name = path.rsplit("/", 1)[-1]
        if Path(name).suffix.lower() != ".png":
            continue
        raw_path = urllib.parse.quote(path, safe="/()'!._-")
        entries.append({
            "name": name,
            "type": "file",
            "download_url": (
                f"https://raw.githubusercontent.com/libretro-thumbnails/{repo}/master/{raw_path}"
            ),
        })

    if not entries:
        raise RuntimeError(f"Libretro GitHub repository {repo} returned no Named_Boxarts PNG files.")

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="",
            prefix="gamevault-libretro-github-", suffix=".tmp",
            dir=str(cache_path.parent), delete=False
        ) as stream:
            temp_path = Path(stream.name)
            json.dump(entries, stream, ensure_ascii=False)
        os.replace(str(temp_path), str(cache_path))
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return entries




def provider_build_records(provider, item, matches, error_details=None):
    """Download provider matches into an isolated candidate folder and build review rows."""
    def note(message):
        if error_details is not None:
            error_details.append(str(message)[:300])
    config = artwork_provider_config(provider)
    if not config or not isinstance(item, dict) or not isinstance(matches, list):
        return []

    candidate_root = config[0]
    item_id = str(item.get("id", "") or "").strip()
    title = str(item.get("title", "") or "").strip()
    if not item_id or not title:
        return []

    candidate_root.mkdir(parents=True, exist_ok=True)
    records = []
    seen = set()

    for match in matches:
        if not isinstance(match, dict):
            continue

        artwork_url = str(
            match.get("download_url", "") or match.get("boxart", "") or ""
        ).strip()
        if not artwork_url.lower().startswith(("https://", "http://")):
            continue

        provider_game_id = str(match.get("id", "") or "").strip()
        candidate_title = str(
            match.get("title", "") or match.get("name", "") or title
        ).strip()
        if not provider_game_id:
            provider_game_id = hashlib.sha256(
                artwork_url.encode("utf-8")
            ).hexdigest()[:20]

        identity = (provider_game_id, artwork_url)
        if identity in seen:
            continue
        seen.add(identity)

        safe_title = re.sub(
            r"[^a-zA-Z0-9._-]+", "-", candidate_title
        ).strip("-")[:70] or "game"
        safe_provider_id = re.sub(
            r"[^a-zA-Z0-9._-]+", "-", provider_game_id
        ).strip("-")[:40] or "candidate"
        url_hash = hashlib.sha256(artwork_url.encode("utf-8")).hexdigest()[:12]
        destination = candidate_root / (
            f"{safe_provider_id}-{safe_title}-{url_hash}.img"
        )

        if not tgdb_valid_image(destination):
            temp_path = None
            try:
                request = urllib.request.Request(
                    artwork_url,
                    headers={"User-Agent": "Mozilla/5.0 GameVault/2.1"},
                )
                with urllib.request.urlopen(request, timeout=30) as response:
                    data = response.read()
                if not data:
                    continue

                with tempfile.NamedTemporaryFile(
                    prefix="gamevault-provider-candidate-",
                    suffix=".tmp",
                    dir=str(candidate_root),
                    delete=False,
                ) as stream:
                    temp_path = Path(stream.name)
                    stream.write(data)

                if not tgdb_valid_image(temp_path):
                    note(f"{provider} returned a non-image or undersized response: {artwork_url}")
                    continue

                if not tgdb_valid_image(destination):
                    os.replace(str(temp_path), str(destination))
                    temp_path = None
            except Exception as exc:
                note(f"{provider} image download failed ({artwork_url}): {type(exc).__name__}: {exc}")
                continue
            finally:
                if temp_path is not None:
                    try:
                        temp_path.unlink(missing_ok=True)
                    except Exception:
                        pass

        if not tgdb_valid_image(destination):
            note(f"{provider} candidate file failed image validation: {destination.name}")
            continue

        # A rejected image must never be presented again as a new proposal.
        record_lookup = globals().get("manual_artwork_record")
        rejected = record_lookup(item) if callable(record_lookup) else None
        if isinstance(rejected, dict) and rejected.get("status") == "REJECTED":
            fingerprint = str(rejected.get("rejected_sha256", "")).strip()
            if fingerprint:
                digest = hashlib.sha256(destination.read_bytes()).hexdigest()
                if digest == fingerprint:
                    continue

        try:
            relative_image = destination.resolve().relative_to(
                candidate_root.resolve()
            ).as_posix()
        except Exception:
            continue

        records.append({
            "GameVaultItemID": item_id,
            "MediaType": "GAMES",
            "GameVaultTitle": title,
            "GameVaultCategory": str(item.get("category", "") or ""),
            "SearchTitle": title,
            "ProviderGameID": provider_game_id,
            "CandidateTitle": candidate_title,
            "ReleaseDate": str(
                match.get("release_date", "") or match.get("date", "") or ""
            ),
            "ArtworkURL": artwork_url,
            "CandidateImage": relative_image,
            "SelectionStatus": "PENDING",
            "ReviewReason": "",
        })

    return records


def libretro_fetch_and_stage(item, error_details=None):
    system = str(item.get("system", "")).strip()
    repo = LIBRETRO_SYSTEM_REPOS.get(system)
    if not repo:
        return "UNSUPPORTED", 0, 0
    index_error = ""
    try:
        entries = libretro_boxart_index(repo)
        if not isinstance(entries, list):
            entries = []
    except Exception as exc:
        entries = []
        index_error = str(exc)
        if error_details is not None:
            error_details.append(f"Libretro GitHub artwork index request failed for {repo}: {type(exc).__name__}: {exc}")
    # Never manufacture a match from a guessed URL. Only filenames returned by
    # the official GitHub artwork tree are eligible for matching and download.
    matches = libretro_candidate_matches(item, entries)
    if not matches:
        return ("CDN_ERROR" if index_error and not entries else "EMPTY"), 0, 0
    records = provider_build_records("Libretro", item, matches, error_details)
    # An indexed ROM-dump filename can point to a missing/invalid image.
    # Only on download failure, try other actual indexed files for the same
    # complete base game title on the same console. Never guess URLs.
    if not records:
        original_names = {str(match.get("name", "")) for match in matches}
        base = libretro_base_title(item.get("title", ""))
        alternatives = sorted(
            (entry for entry in entries
             if isinstance(entry, dict)
             and str(entry.get("type", "file")).lower() == "file"
             and str(entry.get("name", "")).lower().endswith(".png")
             and str(entry.get("name", "")) not in original_names
             and libretro_base_title(Path(str(entry.get("name", ""))).stem) == base),
            key=lambda entry: str(entry.get("name", "")).casefold(),
        )
        for alternative in alternatives[:6]:
            fallback_records = provider_build_records("Libretro", item, [alternative], error_details)
            if fallback_records:
                records = fallback_records
                break
    if records and not provider_merge_review_records("Libretro", records, item=item):
        return "MANIFEST_ERROR", len(matches), 0
    if not records and error_details is not None and not error_details:
        error_details.append("Libretro matched directory entries but could not stage a valid image.")
    return ("CANDIDATES" if records else "DOWNLOAD_ERROR"), len(matches), len(records)


def x360db_fetch_and_stage(item, error_details=None):
    try:
        entries = artwork_provider_cached_json(
            X360DB_METADATA_DIR / "games.json", X360DB_INDEX_URL
        )
        if not isinstance(entries, list):
            return "API_ERROR", 0, 0
        matches = x360db_candidate_matches(item, entries)
        if not matches:
            return "EMPTY", 0, 0
        records = provider_build_records("x360db", item, matches, error_details)
        if records and not provider_merge_review_records("x360db", records, item=item):
            return "MANIFEST_ERROR", len(matches), 0
        return ("CANDIDATES" if records else "DOWNLOAD_ERROR"), len(matches), len(records)
    except Exception as exc:
        if error_details is not None:
            error_details.append(f"x360db index/request failed: {type(exc).__name__}: {exc}")
        return "API_ERROR", 0, 0



def provider_approved_record(provider, item):
    config = artwork_provider_config(provider)
    if not config or not config[2].is_file():
        return None
    try:
        with config[2].open("r", encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
    except Exception:
        return None
    matches = [
        row for row in rows
        if str(row.get("SelectionStatus", "")).strip().upper() == "SELECTED"
        and str(row.get("GameVaultItemID", "")).strip() == str(item.get("id", "")).strip()
        and str(row.get("ArtworkURL", "")).strip()
    ]
    return matches[0] if len(matches) == 1 else None


def unused_artwork_cleanup_plan():
    """Find unreferenced or rejected provider candidate images; never touch live artwork."""
    sources = (
        (TMDB_CANDIDATE_DIR, TMDB_REVIEW_MANIFEST_FILE, "LocalImage"),
        (TGDB_CANDIDATE_DIR, TGDB_REVIEW_MANIFEST_FILE, "CandidateImage"),
        (LIBRETRO_CANDIDATE_DIR, LIBRETRO_REVIEW_MANIFEST_FILE, "CandidateImage"),
        (X360DB_CANDIDATE_DIR, X360DB_REVIEW_MANIFEST_FILE, "CandidateImage"),
        (GOG_CANDIDATE_DIR, GOG_REVIEW_MANIFEST_FILE, "CandidateImage"),
    )
    protected, roots = set(), []
    for root, manifest, field in sources:
        root = root.resolve()
        roots.append(root)
        if not manifest.is_file():
            continue
        try:
            with manifest.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                if not reader.fieldnames or field not in reader.fieldnames or "SelectionStatus" not in reader.fieldnames:
                    raise ValueError("Missing required manifest fields")
                rows = list(reader)
        except Exception as exc:
            raise RuntimeError(f"Cannot safely read artwork manifest {manifest}: {exc}") from exc
        for row in rows:
            if str(row.get("SelectionStatus", "")).strip().upper() in ("REJECTED", "DISCARDED"):
                continue
            relative = str(row.get(field, "") or "").strip()
            if not relative:
                continue
            if Path(relative).is_absolute():
                raise RuntimeError(f"Unsafe path in {manifest}")
            path = (root / relative).resolve()
            try:
                path.relative_to(root)
            except ValueError as exc:
                raise RuntimeError(f"Unsafe path in {manifest}") from exc
            protected.add(path)
    unused = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".img"):
                continue
            resolved = path.resolve()
            if resolved not in protected:
                unused.append(resolved)
    return sorted(set(unused), key=str)


def pc_artwork_same_title(item, row):
    """Share PC artwork decisions across providers and GOG play/install entries."""
    if str(item.get("category", "")).casefold() not in ("amazon", "gog", "pc mod"):
        return False
    return (
        str(row.get("GameVaultCategory", "")).strip().casefold()
        == str(item.get("category", "")).strip().casefold()
        and artwork_provider_normalize_title(row.get("GameVaultTitle", ""))
        == artwork_provider_normalize_title(item.get("title", ""))
    )


def pc_artwork_existing(item):
    """Return (state, provider, record); never reinterpret an arbitrary cache image as approved."""
    if manual_artwork_is_selected(item):
        return "MANUAL", "", None
    if manual_artwork_is_reset(item):
        return "", "", None
    for provider in ("GOG", "TheGamesDB"):
        approved = (
            provider_approved_record(provider, item) if provider == "GOG"
            else tgdb_approved_record(item)
        )
        if approved is None and provider == "GOG":
            ok, rows = provider_read_review_records("GOG")
            if ok:
                approved = next((row for row in rows
                    if str(row.get("SelectionStatus", "")).upper() == "SELECTED"
                    and pc_artwork_same_title(item, row)), None)
        if approved is not None:
            return "APPROVED", provider, approved
    for provider in ("GOG", "TheGamesDB"):
        ok, rows = (
            provider_read_review_records("GOG") if provider == "GOG"
            else tgdb_read_review_records()
        )
        if not ok:
            return "ERROR", provider, None
        for row in rows:
            if str(row.get("SelectionStatus", "")).strip().upper() not in ("", "PENDING"):
                continue
            if not pc_artwork_same_title(item, row):
                continue
            candidate = (
                provider_candidate_path("GOG", row) if provider == "GOG"
                else tgdb_candidate_path(row)
            )
            if candidate is not None:
                return "PENDING", provider, row
    return "", "", None


def tmdb_scan_movies_and_tv_targets():
    """Scan only Entertainment/Movies and Entertainment/TV Shows."""
    targets = []
    movies_root = HDD_MEDIA / "Movies"
    if movies_root.is_dir():
        for language in sorted(movies_root.iterdir()):
            if not language.is_dir() or is_ignored_folder(language):
                continue
            for movie_dir in sorted(language.iterdir()):
                if not movie_dir.is_dir() or is_ignored_folder(movie_dir):
                    continue
                if not any(
                    f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS
                    for f in movie_dir.rglob("*")
                    if not any(p.startswith("_") or p.startswith(".") for p in f.relative_to(movie_dir).parts)
                ):
                    continue
                slug = re.sub(r"[^a-z0-9]+", "-", movie_dir.name.lower()).strip("-") or "movie"
                targets.append({
                    "id": f"mov-{slug}", "kind": "media", "media_type": "MOVIES",
                    "category": language.name, "title": movie_dir.name,
                    "folder_path": str(movie_dir),
                })

    tv_root = HDD_MEDIA / "TV Shows"
    if tv_root.is_dir():
        for show_dir in sorted(tv_root.iterdir()):
            if not show_dir.is_dir() or is_ignored_folder(show_dir):
                continue
            has_video = any(
                f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS
                for f in show_dir.rglob("*")
                if not any(p.startswith("_") or p.startswith(".") for p in f.relative_to(show_dir).parts)
            )
            if not has_video:
                continue
            show_identity = hashlib.sha256(
                tmdb_normalize_title(show_dir.name).encode("utf-8")
            ).hexdigest()[:20]
            targets.append({
                "id": f"tv-show-{show_identity}", "kind": "media", "media_type": "TV",
                "category": "TV Show", "title": show_dir.name,
                "tv_show_title": show_dir.name, "folder_path": str(show_dir),
            })
    return targets


def tgdb_approved_record(item: dict):
    platform_id = tgdb_platform_id(item)
    if platform_id is None or not TGDB_APPROVAL_FILE.is_file():
        return None

    wanted_category = str(item.get("category", "")).strip().casefold()
    wanted_title = tgdb_normalize_title(item.get("title", ""))

    if not wanted_title:
        return None

    try:
        with TGDB_APPROVAL_FILE.open("r", encoding="utf-8-sig", newline="") as stream:
            records = list(csv.DictReader(stream))
    except Exception:
        return None

    matches = []
    for record in records:
        if str(record.get("SelectionStatus", "")).strip().upper() != "SELECTED":
            continue
        if str(record.get("GameVaultCategory", "")).strip().casefold() != wanted_category:
            continue
        if str(record.get("PlatformID", "")).strip() != str(platform_id):
            continue
        if tgdb_normalize_title(record.get("GameVaultTitle", "")) != wanted_title:
            continue
        if not str(record.get("TheGamesDBGameID", "")).strip().isdigit():
            continue
        if not str(record.get("ArtworkFile", "")).strip().startswith("boxart/front/"):
            continue
        matches.append(record)

    # Ambiguous matches are deliberately not auto-approved.
    return matches[0] if len(matches) == 1 else None


def fetch_thegamesdb_approved_cover(item: dict, dest_path: Path) -> bool:
    if item.get("kind") != "game" or item.get("media_type") == "MUSIC":
        return False

    if tgdb_valid_image(dest_path):
        return True

    record = tgdb_approved_record(item)
    if record is None:
        return False

    try:
        artwork_file = record["ArtworkFile"].strip()
        if ".." in Path(artwork_file).parts or "\\" in artwork_file:
            return False

        url = TGDB_IMAGE_BASE + urllib.parse.quote(artwork_file, safe="/")
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 GameVault/2.1"}
        )

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None

        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = response.read()

            if len(data) <= 1500:
                return False

            with tempfile.NamedTemporaryFile(
                prefix="gamevault-tgdb-",
                suffix=".tmp",
                dir=str(dest_path.parent),
                delete=False
            ) as temp_file:
                temp_path = Path(temp_file.name)
                temp_file.write(data)

            if not tgdb_valid_image(temp_path):
                return False

            # Never replace a valid existing image.
            if tgdb_valid_image(dest_path):
                return True

            temp_path.replace(dest_path)
            temp_path = None
            return tgdb_valid_image(dest_path)

        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except Exception:
                    pass

    except Exception:
        return False



def tmdb_read_csv_records(path: Path):
    """Return (success, records); a missing manifest is a valid empty manifest."""
    if not path.exists():
        return True, []

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames:
                return False, []
            return True, [dict(row) for row in reader]
    except Exception:
        return False, []


def archive_and_clear_artwork_review_queue():
    """
    Back up both review manifests and candidate folders, verify every copied
    file, then reset only the active review manifests. Approval manifests,
    artwork cache, metadata, and candidate source folders are never modified.
    """
    stamp = time.strftime("%Y%m%d-%H%M%S")
    archive_root = (
        HDD_GAMES / "_GameVault" / "Artwork" / "Review-Archives"
        / f"Review-Queue-{stamp}"
    )
    sources = (
        (TMDB_REVIEW_MANIFEST_FILE, archive_root / "TMDB-Artwork-Candidates.csv"),
        (TGDB_REVIEW_MANIFEST_FILE, archive_root / "TheGamesDB-Artwork-Candidates.csv"),
        (LIBRETRO_REVIEW_MANIFEST_FILE, archive_root / "Libretro-Artwork-Candidates.csv"),
        (X360DB_REVIEW_MANIFEST_FILE, archive_root / "x360db-Artwork-Candidates.csv"),
        (GOG_REVIEW_MANIFEST_FILE, archive_root / "GOG-Artwork-Candidates.csv"),
        (TMDB_CANDIDATE_DIR, archive_root / "Candidates" / "TMDB"),
        (TGDB_CANDIDATE_DIR, archive_root / "Candidates" / "TheGamesDB"),
        (LIBRETRO_CANDIDATE_DIR, archive_root / "Candidates" / "Libretro"),
        (X360DB_CANDIDATE_DIR, archive_root / "Candidates" / "x360db"),
        (GOG_CANDIDATE_DIR, archive_root / "Candidates" / "GOG"),
    )
    copied = []
    try:
        archive_root.mkdir(parents=True, exist_ok=False)
        for source, destination in sources:
            if not source.exists():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                shutil.copy2(source, destination)
            copied.append((source, destination))

        def file_digest(path):
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            return digest.hexdigest()

        for source, destination in copied:
            if source.is_dir():
                source_files = sorted(p.relative_to(source) for p in source.rglob("*") if p.is_file())
                backup_files = sorted(p.relative_to(destination) for p in destination.rglob("*") if p.is_file())
                if source_files != backup_files:
                    raise RuntimeError(f"Backup file list verification failed: {source.name}")
                for relative in source_files:
                    if file_digest(source / relative) != file_digest(destination / relative):
                        raise RuntimeError(f"Backup verification failed: {relative}")
            elif file_digest(source) != file_digest(destination):
                raise RuntimeError(f"Backup verification failed: {source.name}")

        tmdb_ok, tmdb_rows = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
        tgdb_ok, tgdb_rows = tgdb_read_review_records()
        libretro_ok, libretro_rows = provider_read_review_records("Libretro")
        x360db_ok, x360db_rows = provider_read_review_records("x360db")
        gog_ok, gog_rows = provider_read_review_records("GOG")
        if not tmdb_ok or not tgdb_ok or not libretro_ok or not x360db_ok or not gog_ok:
            raise RuntimeError("A review manifest could not be read; nothing was cleared.")

        # Remove only pending/undecided review rows. Preserve every SELECTED,
        # REJECTED, or otherwise explicitly decided record in the live manifests.
        tmdb_kept = [
            row for row in tmdb_rows
            if str(row.get("SelectionStatus", "")).strip().upper()
            not in ("", "PENDING")
        ]
        tgdb_kept = [
            row for row in tgdb_rows
            if str(row.get("SelectionStatus", "")).strip().upper()
            not in ("", "PENDING")
        ]
        libretro_kept = [
            row for row in libretro_rows
            if str(row.get("SelectionStatus", "")).strip().upper() not in ("", "PENDING")
        ]
        gog_kept = [row for row in gog_rows if str(row.get("SelectionStatus", "")).strip().upper() not in ("", "PENDING")]
        x360db_kept = [
            row for row in x360db_rows
            if str(row.get("SelectionStatus", "")).strip().upper() not in ("", "PENDING")
        ]
        tmdb_had_file = TMDB_REVIEW_MANIFEST_FILE.exists()
        tgdb_had_file = TGDB_REVIEW_MANIFEST_FILE.exists()
        libretro_had_file = LIBRETRO_REVIEW_MANIFEST_FILE.exists()
        x360db_had_file = X360DB_REVIEW_MANIFEST_FILE.exists()
        gog_had_file = GOG_REVIEW_MANIFEST_FILE.exists()
        if not tmdb_write_csv_atomic(TMDB_REVIEW_MANIFEST_FILE, tmdb_kept, TMDB_MANIFEST_FIELDS):
            raise RuntimeError("Could not clear pending TMDB rows.")
        write_specs = (
            (TGDB_REVIEW_MANIFEST_FILE, tgdb_kept, TGDB_REVIEW_FIELDS),
            (LIBRETRO_REVIEW_MANIFEST_FILE, libretro_kept, ART_PROVIDER_FIELDS),
            (X360DB_REVIEW_MANIFEST_FILE, x360db_kept, ART_PROVIDER_FIELDS),
            (GOG_REVIEW_MANIFEST_FILE, gog_kept, ART_PROVIDER_FIELDS),
        )
        if not all(tgdb_write_csv_atomic(path, rows, fields) for path, rows, fields in write_specs):
            restore_specs = (
                (TMDB_REVIEW_MANIFEST_FILE, archive_root / "TMDB-Artwork-Candidates.csv", tmdb_had_file),
                (TGDB_REVIEW_MANIFEST_FILE, archive_root / "TheGamesDB-Artwork-Candidates.csv", tgdb_had_file),
                (LIBRETRO_REVIEW_MANIFEST_FILE, archive_root / "Libretro-Artwork-Candidates.csv", libretro_had_file),
                (X360DB_REVIEW_MANIFEST_FILE, archive_root / "x360db-Artwork-Candidates.csv", x360db_had_file),
                (GOG_REVIEW_MANIFEST_FILE, archive_root / "GOG-Artwork-Candidates.csv", gog_had_file),
            )
            for original, backup, existed in restore_specs:
                if existed and backup.is_file():
                    shutil.copy2(backup, original)
                elif not existed:
                    original.unlink(missing_ok=True)
            raise RuntimeError("Could not clear one or more pending manifests; original manifests were restored.")

        return True, str(archive_root), (
            "Review queue cleared. Both original manifests and candidate folders "
            "were backed up and SHA-256 verified. Approved artwork and caches were untouched."
        )
    except Exception as exc:
        return False, str(archive_root), f"Cleanup stopped safely: {exc}"


def tmdb_write_csv_atomic(path: Path, records, fieldnames=None) -> bool:
    """Write a CSV atomically without leaving a partially written manifest."""
    temp_path = None
    fields = tuple(fieldnames or TMDB_MANIFEST_FIELDS)

    try:
        path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8-sig",
            newline="",
            prefix="gamevault-tmdb-",
            suffix=".tmp",
            dir=str(path.parent),
            delete=False,
        ) as stream:
            temp_path = Path(stream.name)
            writer = csv.DictWriter(
                stream,
                fieldnames=fields,
                extrasaction="ignore",
                lineterminator="\r\n",
            )
            writer.writeheader()
            for record in records:
                writer.writerow({
                    field: record.get(field, "")
                    for field in fields
                })

        os.replace(str(temp_path), str(path))
        temp_path = None
        return True

    except Exception:
        return False

    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


def tmdb_artwork_identity(item: dict) -> str:
    """Return a stable artwork identity; all seasons of a TV show share one."""
    media_type = str(item.get("media_type", "")).strip().upper()
    item_id = str(item.get("id", "")).strip()

    if media_type != "TV":
        return item_id

    show_title = tmdb_tv_search_title(item)
    normalized_title = tmdb_normalize_title(show_title)
    if not normalized_title:
        return item_id

    digest = hashlib.sha256(
        normalized_title.encode("utf-8")
    ).hexdigest()[:20]

    return f"tv-show-{digest}"


def tmdb_candidate_record_key(record: dict):
    return (
        str(record.get("MediaType", "")).strip().casefold(),
        str(record.get("GameVaultItemID", "")).strip(),
        str(record.get("TMDB_ID", "")).strip(),
        str(record.get("PosterPath", "")).strip(),
    )


def tmdb_merge_candidate_records(new_records) -> bool:
    """Append new candidates while retaining every existing review decision."""
    success, existing = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
    if not success:
        return False

    merged = list(existing)
    positions = {}

    for index, record in enumerate(merged):
        key = tmdb_candidate_record_key(record)
        if key not in positions:
            positions[key] = index

    for incoming in new_records:
        record = {
            field: str(incoming.get(field, "") or "")
            for field in TMDB_MANIFEST_FIELDS
        }

        media_type = record["MediaType"].strip().upper()
        tmdb_id = record["TMDB_ID"].strip()
        poster_path = record["PosterPath"].strip()
        item_id = record["GameVaultItemID"].strip()

        if media_type not in ("MOVIES", "TV"):
            continue
        if not item_id or not tmdb_id.isdigit():
            continue
        if not poster_path.startswith("/") or ".." in Path(poster_path).parts:
            continue

        local_image = record["LocalImage"].strip()
        if local_image:
            try:
                candidate_root = TMDB_CANDIDATE_DIR.resolve()
                candidate_path = (candidate_root / local_image).resolve()
                candidate_path.relative_to(candidate_root)

                if Path(local_image).is_absolute():
                    continue
                if not tgdb_valid_image(candidate_path):
                    continue
            except Exception:
                continue

        if not record["SelectionStatus"].strip():
            record["SelectionStatus"] = "PENDING"

        key = tmdb_candidate_record_key(record)
        if key in positions:
            index = positions[key]
            previous = merged[index]

            # Refresh descriptive metadata, never overwrite a user's decision.
            for field in TMDB_MANIFEST_FIELDS:
                if field not in ("SelectionStatus", "ReviewReason"):
                    if record.get(field):
                        previous[field] = record[field]

            merged[index] = previous
        else:
            positions[key] = len(merged)
            merged.append(record)

    return tmdb_write_csv_atomic(
        TMDB_REVIEW_MANIFEST_FILE,
        merged,
        TMDB_MANIFEST_FIELDS,
    )


def tmdb_approved_record(item: dict):
    """Return one unambiguous selected candidate for this artwork identity."""
    if item.get("media_type") not in ("MOVIES", "TV"):
        return None

    item_id = tmdb_artwork_identity(item)
    media_type = str(item.get("media_type", "")).strip().upper()
    if not item_id:
        return None

    success, records = tmdb_read_csv_records(TMDB_APPROVAL_FILE)
    if not success:
        return None

    matches = []
    for record in records:
        if str(record.get("SelectionStatus", "")).strip().upper() != "SELECTED":
            continue
        if str(record.get("GameVaultItemID", "")).strip() != item_id:
            continue
        if str(record.get("MediaType", "")).strip().upper() != media_type:
            continue
        if not str(record.get("TMDB_ID", "")).strip().isdigit():
            continue

        poster_path = str(record.get("PosterPath", "")).strip()
        if not poster_path.startswith("/") or ".." in Path(poster_path).parts:
            continue

        local_image = str(record.get("LocalImage", "")).strip()
        if not local_image:
            continue

        try:
            candidate_root = TMDB_CANDIDATE_DIR.resolve()
            candidate_path = (candidate_root / local_image).resolve()
            candidate_path.relative_to(candidate_root)
        except Exception:
            continue

        if not tgdb_valid_image(candidate_path):
            continue

        matches.append(record)

    # Duplicate selected rows are ambiguous and must not be auto-resolved.
    return matches[0] if len(matches) == 1 else None


def tmdb_approved_image_path(item: dict):
    record = tmdb_approved_record(item)
    if record is None:
        return None

    try:
        candidate_root = TMDB_CANDIDATE_DIR.resolve()
        candidate_path = (candidate_root / str(record["LocalImage"]).strip()).resolve()
        candidate_path.relative_to(candidate_root)
        return candidate_path if tgdb_valid_image(candidate_path) else None
    except Exception:
        return None


def tmdb_copy_approved_to_cache(item: dict, dest_path: Path) -> bool:
    """Atomically copy the explicitly approved TMDB image into the normal cache."""
    source_path = tmdb_approved_image_path(item)
    if source_path is None:
        return False

    temp_path = None
    try:
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(
            prefix="gamevault-tmdb-approved-",
            suffix=".tmp",
            dir=str(dest_path.parent),
            delete=False
        ) as temp_file:
            temp_path = Path(temp_file.name)
            with source_path.open("rb") as source_file:
                shutil.copyfileobj(source_file, temp_file)

        if not tgdb_valid_image(temp_path):
            return False

        temp_path.replace(dest_path)
        temp_path = None
        return tgdb_valid_image(dest_path)

    except Exception:
        return False

    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass




def _tmdb_prepare_manifest_temp(path: Path, records):
    """Prepare a complete manifest beside its destination without replacing it."""
    temp_path = None
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8-sig",
            newline="",
            prefix="gamevault-review-",
            suffix=".tmp",
            dir=str(path.parent),
            delete=False,
        ) as stream:
            temp_path = Path(stream.name)
            writer = csv.DictWriter(
                stream,
                fieldnames=TMDB_MANIFEST_FIELDS,
                extrasaction="ignore",
                lineterminator="\r\n",
            )
            writer.writeheader()
            for record in records:
                writer.writerow({
                    field: record.get(field, "")
                    for field in TMDB_MANIFEST_FIELDS
                })
        return temp_path
    except Exception:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass
        return None


def _tmdb_restore_manifest(path: Path, original_bytes):
    """Restore the exact previous file state after a failed paired update."""
    path = Path(path)
    if original_bytes is None:
        try:
            path.unlink(missing_ok=True)
            return True
        except Exception:
            return False

    temp_path = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix="gamevault-review-rollback-",
            suffix=".tmp",
            dir=str(path.parent),
            delete=False,
        ) as stream:
            temp_path = Path(stream.name)
            stream.write(original_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(str(temp_path), str(path))
        temp_path = None
        return path.read_bytes() == original_bytes
    except Exception:
        return False
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


def tmdb_commit_review_manifests(review_records, approval_records):
    """Commit both manifests, rolling back the first if the second fails."""
    review_path = Path(TMDB_REVIEW_MANIFEST_FILE)
    approval_path = Path(TMDB_APPROVAL_FILE)
    review_temp = None
    approval_temp = None

    try:
        review_original = review_path.read_bytes() if review_path.is_file() else None
        approval_original = approval_path.read_bytes() if approval_path.is_file() else None

        review_temp = _tmdb_prepare_manifest_temp(review_path, review_records)
        if review_temp is None:
            return "ERROR"

        approval_temp = _tmdb_prepare_manifest_temp(approval_path, approval_records)
        if approval_temp is None:
            return "ERROR"

        os.replace(str(review_temp), str(review_path))
        review_temp = None

        try:
            os.replace(str(approval_temp), str(approval_path))
            approval_temp = None
        except Exception:
            if _tmdb_restore_manifest(review_path, review_original):
                return "ERROR_ROLLED_BACK"
            return "PARTIAL_FAILURE"

        return "OK"

    except Exception:
        return "ERROR"

    finally:
        for temp_path in (review_temp, approval_temp):
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except Exception:
                    pass


def tmdb_set_review_decision(candidate: dict, decision: str,
                             reason: str = "") -> str:
    """Persist an explicit Select or Reject decision; never promote artwork."""
    decision = str(decision or "").strip().upper()
    if decision not in ("SELECTED", "REJECTED"):
        return "INVALID_DECISION"

    media_type = str(candidate.get("MediaType", "")).strip().upper()
    item_id = str(candidate.get("GameVaultItemID", "")).strip()
    tmdb_id = str(candidate.get("TMDB_ID", "")).strip()
    poster_path = str(candidate.get("PosterPath", "")).strip()

    if media_type not in ("MOVIES", "TV") or not item_id or not tmdb_id.isdigit():
        return "INVALID_CANDIDATE"
    if not poster_path.startswith("/") or "\\" in poster_path or ".." in Path(poster_path).parts:
        return "INVALID_CANDIDATE"

    success, review_records = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
    if not success:
        return "REVIEW_READ_ERROR"

    success, approval_records = tmdb_read_csv_records(TMDB_APPROVAL_FILE)
    if not success:
        return "APPROVAL_READ_ERROR"

    target_key = tmdb_candidate_record_key(candidate)
    review_matches = [
        index for index, row in enumerate(review_records)
        if tmdb_candidate_record_key(row) == target_key
    ]
    if len(review_matches) != 1:
        return "CANDIDATE_MISSING_OR_AMBIGUOUS"

    candidate_row = dict(review_records[review_matches[0]])

    if decision == "SELECTED":
        local_image = str(candidate_row.get("LocalImage", "")).strip()
        if not local_image or Path(local_image).is_absolute():
            return "CANDIDATE_IMAGE_MISSING"

        try:
            candidate_root = Path(TMDB_CANDIDATE_DIR).resolve()
            image_path = (candidate_root / local_image).resolve()
            image_path.relative_to(candidate_root)
            if not tgdb_valid_image(image_path):
                return "CANDIDATE_IMAGE_INVALID"
            candidate_row["LocalImage"] = image_path.relative_to(candidate_root).as_posix()
        except Exception:
            return "CANDIDATE_IMAGE_INVALID"

    # Keep review history: the previously active choice becomes SUPERSEDED.
    previous_selected_keys = set()
    for row in approval_records:
        if (
            str(row.get("SelectionStatus", "")).strip().upper() == "SELECTED"
            and str(row.get("GameVaultItemID", "")).strip() == item_id
            and str(row.get("MediaType", "")).strip().upper() == media_type
        ):
            previous_selected_keys.add(tmdb_candidate_record_key(row))
            if decision == "SELECTED":
                row["SelectionStatus"] = "SUPERSEDED"

    if decision == "SELECTED":
        for row in review_records:
            if tmdb_candidate_record_key(row) in previous_selected_keys:
                if tmdb_candidate_record_key(row) != target_key:
                    row["SelectionStatus"] = "SUPERSEDED"

        candidate_row["SelectionStatus"] = "SELECTED"
        candidate_row["ReviewReason"] = ""
        approval_records.append(dict(candidate_row))
    else:
        candidate_row["SelectionStatus"] = "REJECTED"
        candidate_row["ReviewReason"] = str(reason or "").strip()

        # If this exact candidate was the active approval, deactivate it.
        for row in approval_records:
            if (
                tmdb_candidate_record_key(row) == target_key
                and str(row.get("SelectionStatus", "")).strip().upper() == "SELECTED"
            ):
                row["SelectionStatus"] = "REJECTED"
                row["ReviewReason"] = candidate_row["ReviewReason"]

    review_records[review_matches[0]] = candidate_row

    result = tmdb_commit_review_manifests(review_records, approval_records)
    if result == "OK" and decision == "SELECTED":
        manual_artwork_clear_rejection({
            "id": item_id, "media_type": media_type,
            "title": candidate_row.get("GameVaultTitle", ""),
            "tv_show_title": candidate_row.get("GameVaultTitle", ""),
        })
    return result

def tmdb_selected_record(item: dict):
    """Return approval state without requiring its downloaded image to exist."""
    media_type = str(item.get("media_type", "")).strip().upper()
    if media_type not in ("MOVIES", "TV"):
        return "NONE", None
    item_id = tmdb_artwork_identity(item)
    if not item_id:
        return "NONE", None
    success, records = tmdb_read_csv_records(TMDB_APPROVAL_FILE)
    if not success:
        return "ERROR", None
    matches = [
        r for r in records
        if str(r.get("SelectionStatus", "")).strip().upper() == "SELECTED"
        and str(r.get("GameVaultItemID", "")).strip() == item_id
        and str(r.get("MediaType", "")).strip().upper() == media_type
    ]
    if not matches:
        return "NONE", None
    if len(matches) != 1:
        return "AMBIGUOUS", None
    record = matches[0]
    tmdb_id = str(record.get("TMDB_ID", "")).strip()
    poster_path = str(record.get("PosterPath", "")).strip()
    if (not tmdb_id.isdigit() or not poster_path.startswith("/")
            or "\\" in poster_path or ".." in Path(poster_path).parts):
        return "INVALID", None
    return "SELECTED", record


def tmdb_approved_candidate_path(record: dict):
    """Resolve a selected image only when it remains inside the candidate folder."""
    # Pending review records use CandidateImage; approved records use LocalImage.
    local_image = str(
        record.get("LocalImage", "") or record.get("CandidateImage", "")
    ).strip()
    if not local_image:
        return None
    try:
        root = TMDB_CANDIDATE_DIR.resolve()
        path = (root / local_image).resolve()
        path.relative_to(root)
        return path if tgdb_valid_image(path) else None
    except Exception:
        return None


def tmdb_update_approval_local_image(item: dict, approved_record: dict,
                                     candidate_path: Path) -> bool:
    """Update only the matching selected approval row after a successful download."""
    success, records = tmdb_read_csv_records(TMDB_APPROVAL_FILE)
    if not success:
        return False
    media_type = str(item.get("media_type", "")).strip().upper()
    item_id = tmdb_artwork_identity(item)
    tmdb_id = str(approved_record.get("TMDB_ID", "")).strip()
    poster_path = str(approved_record.get("PosterPath", "")).strip()
    matches = [
        i for i, r in enumerate(records)
        if str(r.get("SelectionStatus", "")).strip().upper() == "SELECTED"
        and str(r.get("GameVaultItemID", "")).strip() == item_id
        and str(r.get("MediaType", "")).strip().upper() == media_type
        and str(r.get("TMDB_ID", "")).strip() == tmdb_id
        and str(r.get("PosterPath", "")).strip() == poster_path
    ]
    if len(matches) != 1:
        return False
    try:
        root = TMDB_CANDIDATE_DIR.resolve()
        path = Path(candidate_path).resolve()
        path.relative_to(root)
        if not tgdb_valid_image(path):
            return False
        records[matches[0]]["LocalImage"] = path.relative_to(root).as_posix()
    except Exception:
        return False
    return tmdb_write_csv_atomic(TMDB_APPROVAL_FILE, records, TMDB_MANIFEST_FIELDS)


def tmdb_copy_image_to_cache(source_path: Path, dest_path: Path) -> bool:
    """Atomically copy a validated approved image into the normal artwork cache."""
    temp_path = None
    try:
        source_path = Path(source_path)
        if not tgdb_valid_image(source_path):
            return False
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix="gamevault-tmdb-approved-", suffix=".tmp",
            dir=str(dest_path.parent), delete=False
        ) as temp_file:
            temp_path = Path(temp_file.name)
            with source_path.open("rb") as source_file:
                shutil.copyfileobj(source_file, temp_file)
        if not tgdb_valid_image(temp_path):
            return False
        temp_path.replace(dest_path)
        temp_path = None
        return tgdb_valid_image(dest_path)
    except Exception:
        return False
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


def tmdb_fetch_or_stage(item: dict, dest_path: Path) -> str:
    """Return APPROVED, CANDIDATES, EMPTY, or a non-fallback error status."""
    media_type = str(item.get("media_type", "")).strip().upper()
    if media_type not in ("MOVIES", "TV"):
        return "INVALID_MEDIA"

    # A rejected tile must not silently restore its previously selected image.
    approval_status, approved = tmdb_selected_record(item)
    if manual_artwork_is_rejected(item):
        approval_status, approved = "NONE", None

    if approval_status != "NONE":
        if approval_status != "SELECTED":
            return "APPROVED_" + str(approval_status)

        approved_path = tmdb_approved_candidate_path(approved)

        if approved_path is None:
            tmdb_type = "tv" if media_type == "TV" else "movie"
            approved_title = (
                str(approved.get("CandidateTitle") or "").strip()
                or str(approved.get("SearchTitle") or "").strip()
                or str(item.get("title") or "").strip()
            )
            downloaded_path = tmdb_download_candidate(
                tmdb_type, approved.get("TMDB_ID"),
                approved_title, approved.get("PosterPath")
            )
            if downloaded_path is None:
                return "APPROVED_ERROR"

            try:
                candidate_root = TMDB_CANDIDATE_DIR.resolve()
                approved_path = Path(downloaded_path).resolve()
                approved_path.relative_to(candidate_root)
                if not tgdb_valid_image(approved_path):
                    return "APPROVED_ERROR"
            except Exception:
                return "APPROVED_ERROR"

            if not tmdb_update_approval_local_image(item, approved, approved_path):
                return "APPROVED_MANIFEST_ERROR"

        if tmdb_copy_image_to_cache(approved_path, dest_path):
            return "APPROVED"
        return "APPROVED_ERROR"

    if media_type == "TV":
        search_title = tmdb_tv_search_title(item)
        tmdb_type = "tv"
    else:
        search_title = str(item.get("title", "")).strip()
        tmdb_type = "movie"

    if not search_title:
        return "INVALID_INPUT"

    status, results = tmdb_search_with_status(tmdb_type, search_title)
    if status != "SUCCESS":
        return str(status or "ERROR")

    artwork_identity = tmdb_artwork_identity(item)
    gamevault_title = (
        tmdb_tv_search_title(item)
        if media_type == "TV"
        else str(item.get("title", "")).strip()
    )

    candidate_records = []

    for result in results:
        if not isinstance(result, dict):
            continue

        tmdb_id = str(result.get("id", "")).strip()
        poster_path = str(result.get("poster_path", "")).strip()

        if not tmdb_id.isdigit():
            continue
        if not poster_path.startswith("/"):
            continue
        if ".." in Path(poster_path).parts:
            continue

        candidate_title = str(
            result.get("title") or result.get("name") or search_title
        ).strip()
        release_date = str(
            result.get("release_date") or result.get("first_air_date") or ""
        )
        if not tmdb_title_is_relevant(gamevault_title, candidate_title, release_date):
            continue

        downloaded_path = tmdb_download_candidate(
            tmdb_type,
            tmdb_id,
            candidate_title,
            poster_path,
        )

        local_image = ""
        if downloaded_path is not None:
            try:
                candidate_root = TMDB_CANDIDATE_DIR.resolve()
                resolved_path = Path(downloaded_path).resolve()
                resolved_path.relative_to(candidate_root)
                if tgdb_valid_image(resolved_path):
                    local_image = resolved_path.relative_to(
                        candidate_root
                    ).as_posix()
            except Exception:
                local_image = ""

        candidate_records.append({
            "GameVaultItemID": artwork_identity,
            "MediaType": media_type,
            "GameVaultTitle": gamevault_title,
            "SearchTitle": search_title,
            "TMDB_ID": tmdb_id,
            "CandidateTitle": candidate_title,
            "ReleaseDate": release_date,
            "PosterPath": poster_path,
            "LocalImage": local_image,
            "SelectionStatus": "PENDING",
            "ReviewReason": "",
        })

    # A successful search with no poster candidates is the only TMDB
    # outcome that permits the existing fallback providers to run.
    if not candidate_records:
        return "EMPTY"

    if not tmdb_merge_candidate_records(candidate_records):
        return "MANIFEST_ERROR"

    # Candidates are for review only. Never select or promote them here.
    return "CANDIDATES"


def fetch_online_cover(item: dict, dest_path: Path) -> bool:
    """Restore only a previously user-selected image; never perform a new search here."""
    if item.get("media_type") == "MUSIC":
        return False
    if item.get("kind") == "game":
        return fetch_thegamesdb_approved_cover(item, dest_path)
    if item.get("media_type") in ("MOVIES", "TV"):
        status, _record = tmdb_selected_record(item)
        if status == "SELECTED":
            return tmdb_fetch_or_stage(item, dest_path) == "APPROVED"
    return False


def crop_and_resize_poster(im: Image.Image, width: int, height: int) -> Image.Image:
    """Contain game cover artwork within the card without losing its edges."""
    if im.width <= 0 or im.height <= 0:
        return Image.new("RGB", (width, height), "#101018")
    fitted = im.copy()
    fitted.thumbnail((width, height), Image.Resampling.LANCZOS)
    result = Image.new("RGB", (width, height), "#101018")
    result.paste(fitted, ((width - fitted.width) // 2, (height - fitted.height) // 2))
    return result




def manual_artwork_identity(item: dict) -> str:
    """Stable per-game/movie identity; TV seasons share their show's artwork."""
    media_type = str(item.get("media_type", "")).strip().upper()
    if media_type == "MUSIC":
        return ""
    if media_type == "TV":
        return tmdb_artwork_identity(item)
    return str(item.get("id", "")).strip()


def manual_artwork_read_state():
    try:
        if not MANUAL_ARTWORK_STATE_FILE.is_file():
            return {"schema_version": 1, "items": {}}
        payload = json.loads(MANUAL_ARTWORK_STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), dict):
            return {"schema_version": 1, "items": {}}
        return {"schema_version": 1, "items": payload["items"]}
    except Exception:
        return None


def manual_artwork_write_state(state) -> bool:
    temp_path = None
    try:
        MANUAL_ARTWORK_ROOT.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", prefix="artwork-overrides-",
            suffix=".tmp", dir=str(MANUAL_ARTWORK_ROOT), delete=False
        ) as stream:
            temp_path = Path(stream.name)
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(str(temp_path), str(MANUAL_ARTWORK_STATE_FILE))
        temp_path = None
        return True
    except Exception:
        return False
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


def manual_artwork_record(item: dict):
    identity = manual_artwork_identity(item)
    if not identity:
        return None
    state = manual_artwork_read_state()
    if state is None:
        return None
    record = state["items"].get(identity)
    return dict(record) if isinstance(record, dict) else None


def manual_artwork_is_selected(item: dict) -> bool:
    record = manual_artwork_record(item)
    return bool(record and record.get("status") == "MANUAL" and manual_artwork_path(item))


def manual_artwork_is_rejected(item: dict) -> bool:
    record = manual_artwork_record(item)
    return bool(record and record.get("status") == "REJECTED")


def manual_artwork_path(item: dict):
    record = manual_artwork_record(item)
    if not record or record.get("status") != "MANUAL":
        return None
    relative = str(record.get("path", "")).strip()
    if not relative or Path(relative).is_absolute():
        return None
    try:
        root = MANUAL_ARTWORK_ROOT.resolve()
        candidate = (root / relative).resolve()
        candidate.relative_to(root)
        return candidate if tgdb_valid_image(candidate) else None
    except Exception:
        return None


def manual_artwork_set(item: dict, source_path) -> bool:
    """Copy a user-selected image into the portable manual-artwork store."""
    identity = manual_artwork_identity(item)
    source = Path(source_path)
    if not identity or str(item.get("media_type", "")).upper() == "MUSIC":
        return False
    if source.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"} or not tgdb_valid_image(source):
        return False
    state = manual_artwork_read_state()
    if state is None:
        return False
    try:
        MANUAL_ARTWORK_ROOT.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
        extension = ".jpg" if source.suffix.lower() == ".jpeg" else source.suffix.lower()
        destination = MANUAL_ARTWORK_ROOT / f"{digest}-{time.time_ns()}{extension}"
        shutil.copy2(source, destination)
        if not tgdb_valid_image(destination):
            destination.unlink(missing_ok=True)
            return False
        previous = state["items"].get(identity, {})
        history = list(previous.get("history", [])) if isinstance(previous, dict) else []
        previous_path = manual_artwork_path(item)
        if previous_path is None:
            cached = HDD_ART / f"{item.get('id', '')}.jpg"
            if tgdb_valid_image(cached):
                previous_path = cached
        if previous_path is not None and previous_path.is_file():
            try:
                history_copy = MANUAL_ARTWORK_ROOT / f"{digest}-history-{time.time_ns()}{previous_path.suffix.lower()}"
                shutil.copy2(previous_path, history_copy)
                history.append({"path": history_copy.name})
            except Exception:
                pass
        state["items"][identity] = {
            "status": "MANUAL",
            "path": destination.name,
            "history": history[-20:],
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if not manual_artwork_write_state(state):
            destination.unlink(missing_ok=True)
            return False
        return True
    except Exception:
        return False


def manual_artwork_reject(item: dict) -> bool:
    """Reject the current displayed image by fingerprint; retain all source files."""
    identity = manual_artwork_identity(item)
    if not identity or str(item.get("media_type", "")).upper() == "MUSIC":
        return False
    state = manual_artwork_read_state()
    if state is None:
        return False
    current = manual_artwork_path(item)
    if current is None:
        current = HDD_ART / f"{item.get('id', '')}.jpg"
        if not current.is_file() and item.get("folder_path"):
            try:
                folder = Path(item["folder_path"])
                if folder.is_dir():
                    local_images = [
                        path for path in folder.iterdir()
                        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
                    ]
                    if local_images:
                        current = local_images[0]
            except Exception:
                pass
    # Suppress the provider cache too when rejecting a manual override, so the
    # previously displayed image cannot immediately reappear underneath it.
    cache_path = HDD_ART / f"{item.get('id', '')}.jpg"
    if cache_path.is_file():
        current = cache_path
    fingerprint = ""
    try:
        if current.is_file():
            digest = hashlib.sha256()
            with current.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            fingerprint = digest.hexdigest()
    except Exception:
        return False
    previous = state["items"].get(identity, {})
    state["items"][identity] = {
        "status": "REJECTED",
        "path": str(previous.get("path", "")) if isinstance(previous, dict) else "",
        "history": list(previous.get("history", [])) if isinstance(previous, dict) else [],
        "rejected_sha256": fingerprint,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    return manual_artwork_write_state(state)


def manual_artwork_reset_display(item: dict) -> bool:
    """Temporarily hide artwork and request review on the next explicit fetch."""
    identity = manual_artwork_identity(item)
    if not identity or str(item.get("media_type", "")).upper() == "MUSIC":
        return False
    state = manual_artwork_read_state()
    if state is None:
        return False
    previous = state["items"].get(identity, {})
    state["items"][identity] = {
        "status": "RESET",
        "path": str(previous.get("path", "")) if isinstance(previous, dict) else "",
        "history": list(previous.get("history", [])) if isinstance(previous, dict) else [],
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    return manual_artwork_write_state(state)


def manual_artwork_is_reset(item: dict) -> bool:
    record = manual_artwork_record(item)
    return bool(record and record.get("status") == "RESET")


def manual_artwork_rejected_cache_matches(item: dict, cache_path: Path) -> bool:
    record = manual_artwork_record(item)
    if not record or record.get("status") != "REJECTED":
        return False
    expected = str(record.get("rejected_sha256", "")).strip()
    if not expected or not cache_path.is_file():
        return False
    try:
        digest = hashlib.sha256()
        with cache_path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest() == expected
    except Exception:
        return False


def manual_artwork_clear_rejection(item: dict) -> bool:
    identity = manual_artwork_identity(item)
    state = manual_artwork_read_state()
    if not identity or state is None:
        return False
    if identity not in state["items"]:
        return True
    state["items"].pop(identity, None)
    return manual_artwork_write_state(state)




def manual_artwork_restore_previous(item: dict) -> bool:
    identity = manual_artwork_identity(item)
    state = manual_artwork_read_state()
    if not identity or state is None:
        return False
    record = state["items"].get(identity)
    if not isinstance(record, dict):
        return False
    history = list(record.get("history", []))
    while history:
        previous = history.pop()
        relative = str(previous.get("path", "")).strip() if isinstance(previous, dict) else ""
        if not relative or Path(relative).is_absolute():
            continue
        try:
            root = MANUAL_ARTWORK_ROOT.resolve()
            candidate = (root / relative).resolve()
            candidate.relative_to(root)
            if not tgdb_valid_image(candidate):
                continue
            record["status"] = "MANUAL"
            record["path"] = candidate.name
            record["history"] = history
            record["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            state["items"][identity] = record
            return manual_artwork_write_state(state)
        except Exception:
            continue
    return False


def build_poster_image(item: dict, width: int, height: int) -> Image.Image:
    # 1. For Music tracks: read embedded tag artwork directly from the audio file
    if item.get("media_type") == "MUSIC":
        embedded = extract_embedded_audio_art(Path(item["target_path"]))
        if embedded is not None:
            # Square/album-friendly crop (keep center of square cover art)
            side = min(embedded.width, embedded.height)
            left = (embedded.width - side) // 2
            top = (embedded.height - side) // 2
            sq = embedded.crop((left, top, left + side, top + side))
            return sq.resize((width, height), Image.Resampling.LANCZOS)

    # 2. Manual artwork always takes priority over provider artwork.
    manual_path = manual_artwork_path(item)
    if manual_path is not None:
        try:
            with Image.open(manual_path) as im:
                return crop_and_resize_poster(im.convert("RGB"), width, height)
        except Exception:
            pass

    # 3. Cached artwork, unless this exact image was explicitly rejected.
    art_file = HDD_ART / f"{item['id']}.jpg"
    # Portable GOG entries share the already-approved offline-installer cover
    # without moving or duplicating artwork or altering manual override records.
    if item.get("category") == "GOG" and item.get("mode") == "direct_hdd":
        shared_id = "gog-install-" + re.sub(r"[^a-z0-9]+", "-", item["title"].lower()).strip("-")
        shared_item = dict(item, id=shared_id)
        shared_manual = manual_artwork_path(shared_item)
        if shared_manual is not None:
            try:
                with Image.open(shared_manual) as im:
                    return crop_and_resize_poster(im.convert("RGB"), width, height)
            except Exception:
                pass
        shared_cache = HDD_ART / f"{shared_id}.jpg"
        if shared_cache.is_file() and not (
            manual_artwork_is_reset(shared_item)
            or manual_artwork_rejected_cache_matches(shared_item, shared_cache)
        ):
            art_file = shared_cache
    rejected_cache = manual_artwork_rejected_cache_matches(item, art_file) or manual_artwork_is_reset(item)
    if not rejected_cache and not art_file.exists() and item.get("folder_path") and item.get("media_type") != "MUSIC":
        folder = Path(item["folder_path"])
        if folder.exists():
            imgs = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS]
            if imgs:
                HDD_ART.mkdir(parents=True, exist_ok=True)
                try:
                    with Image.open(imgs[0]) as im:
                        im.convert("RGB").save(art_file, "JPEG", quality=88)
                except Exception:
                    pass

    if art_file.exists() and not rejected_cache:
        try:
            with Image.open(art_file) as im:
                return crop_and_resize_poster(im.convert("RGB"), width, height)
        except Exception:
            art_file.unlink(missing_ok=True)

    # 4. Stylized gradient fallback poster
    cat_key = item.get("media_type") if item["kind"] == "media" else item.get("category", "GOG")
    c1, c2 = CATEGORY_PALETTE.get(cat_key, ("#1e293b", "#3b82f6"))

    img = Image.new("RGB", (width, height), c1)
    draw = ImageDraw.Draw(img)

    r1, g1, b1 = tuple(int(c1.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
    r2, g2, b2 = tuple(int(c2.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(r1 * (1 - t) + r2 * t * 0.65)
        g = int(g1 * (1 - t) + g2 * t * 0.65)
        b = int(b1 * (1 - t) + b2 * t * 0.65)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    draw.polygon([(0, int(height * 0.72)), (width, int(height * 0.55)), (width, height), (0, height)], fill=(15, 17, 23))

    try:
        title_font = ImageFont.truetype("segoeui.ttf", max(13, width // 13))
        badge_font = ImageFont.truetype("segoeuib.ttf", max(10, width // 18))
    except Exception:
        title_font = ImageFont.load_default()
        badge_font = ImageFont.load_default()

    words = item["title"].split()
    lines, cur = [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if len(test) <= 16:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    y_text = int(height * 0.25)
    for line in lines[:5]:
        draw.text((14, y_text), line, fill="#f8fafc", font=title_font)
        y_text += max(19, width // 9)

    tag = item.get("category", item.get("media_type", "")).upper()
    draw.text((14, height - 26), tag, fill="#94a3b8", font=badge_font)
    return img


class PortableStorefrontHub(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"GameVault Storefront — {HDD_ROOT}")
        self.geometry("1380x840")
        self.configure(fg_color="#121212")

        HDD_ART.mkdir(parents=True, exist_ok=True)
        self.app_state = self.load_app_state()
        self.catalog = []
        self.music_groups = {"albums": [], "artists": [], "genres": []}
        self.music_view = "songs"
        self.selected_music_group = None
        self.emulation_system_filter = None
        self.gog_view = "play"
        self.filtered_items = []
        self.active_filter = "ALL_GAMES"
        self.search_query = ""
        self.tile_width = 185
        self.photo_cache = {}
        self.hitboxes = []
        self.artwork_hitboxes = []
        self.active_sessions = set()
        self._redraw_pending = False
        self.art_job_active = False
        self._artwork_stop_event = threading.Event()
        self.artwork_fetch_cancellable = False
        self.scan_active = False

        self.build_ui()
        self.rescan_all()

    def load_app_state(self) -> dict:
        backup_file = STATE_FILE.with_name(STATE_FILE.name + ".bak")
        for candidate in (STATE_FILE, backup_file):
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError, UnicodeError):
                continue
        return {}

    def save_app_state(self):
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        backup_file = STATE_FILE.with_name(STATE_FILE.name + ".bak")
        temp_path = None
        try:
            # Only back up valid prior state; never overwrite a good backup
            # with a truncated or malformed primary file.
            if STATE_FILE.is_file():
                try:
                    previous = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                    if isinstance(previous, dict):
                        shutil.copy2(STATE_FILE, backup_file)
                except (OSError, ValueError, UnicodeError):
                    pass

            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=STATE_FILE.parent,
                prefix=STATE_FILE.name + ".", suffix=".tmp", delete=False
            ) as handle:
                temp_path = Path(handle.name)
                json.dump(self.app_state, handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())

            os.replace(temp_path, STATE_FILE)
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def build_ui(self):
        sidebar = ctk.CTkFrame(self, width=230, corner_radius=0, fg_color="#18181c")
        sidebar.pack(fill="y", side="left")
        sidebar.pack_propagate(False)

        brand_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_frame.pack(fill="x", padx=18, pady=(20, 14))
        ctk.CTkLabel(
            brand_frame, text="GAMEVAULT", font=ctk.CTkFont(size=22, weight="bold"), text_color="#ffffff"
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand_frame, text=f"Portable Drive ({HDD_ROOT})", font=ctk.CTkFont(size=11), text_color="#4ade80"
        ).pack(anchor="w")

        sidebar_content = ctk.CTkScrollableFrame(
            sidebar, fg_color="transparent", corner_radius=0,
            scrollbar_button_color="#3f3f46", scrollbar_button_hover_color="#52525b",
        )
        sidebar_content.pack(fill="both", expand=True)

        ctk.CTkLabel(
            sidebar_content, text="GAMES LIBRARY", font=ctk.CTkFont(size=11, weight="bold"), text_color="#71717a"
        ).pack(anchor="w", padx=20, pady=(8, 4))

        self.nav_buttons = {}
        game_navs = [
            ("❖  All Games", "ALL_GAMES"),
            ("◉  GOG (Install/Play)", "GOG"),
            ("▶  Amazon Games", "Amazon"),
            ("★  PC Mods", "PC Mod"),
            ("◈  Emulation", "EMU"),
            ("🎮  Xbox 360", "X360"),
        ]
        for label, key in game_navs:
            btn = ctk.CTkButton(
                sidebar_content,
                text=label,
                anchor="w",
                height=36,
                corner_radius=8,
                font=ctk.CTkFont(size=13, weight="bold"),
                fg_color="#2a2a32" if key == "ALL_GAMES" else "transparent",
                hover_color="#27272f",
                text_color="#ffffff" if key == "ALL_GAMES" else "#a1a1aa",
                command=lambda k=key: self.set_filter(k),
            )
            btn.pack(fill="x", padx=12, pady=2)
            self.nav_buttons[key] = btn

        ctk.CTkLabel(
            sidebar_content, text="ENTERTAINMENT (VLC)", font=ctk.CTkFont(size=11, weight="bold"), text_color="#71717a"
        ).pack(anchor="w", padx=20, pady=(16, 4))

        media_navs = [
            ("🎬  Movies", "MOVIES"),
            ("📺  TV Shows", "TV"),
            ("🎵  Music", "MUSIC"),
            ("\U0001F5BC  Review Artwork", "REVIEW_ARTWORK"),
            ("⚙  Artwork Providers", "ARTWORK_PROVIDERS"),
        ]
        for label, key in media_navs:
            btn = ctk.CTkButton(
                sidebar_content,
                text=label,
                anchor="w",
                height=36,
                corner_radius=8,
                font=ctk.CTkFont(size=13, weight="bold"),
                fg_color="transparent",
                hover_color="#27272f",
                text_color="#a1a1aa",
                command=lambda k=key: self.set_filter(k),
            )
            btn.pack(fill="x", padx=12, pady=2)
            self.nav_buttons[key] = btn

        bottom_tools = ctk.CTkFrame(sidebar, fg_color="transparent")
        bottom_tools.pack(side="bottom", fill="x", padx=12, pady=14)

        self.art_btn_games = ctk.CTkButton(
            bottom_tools,
            text="🎮 Fetch Game Artwork",
            height=34,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            command=self.show_game_artwork_menu,
        )
        self.art_btn_games.pack(fill="x", pady=(0, 6))

        self.art_btn_stop = ctk.CTkButton(
            bottom_tools, text="⏹ Stop Fetch", height=32,
            fg_color="#991b1b", hover_color="#7f1d1d",
            state="disabled", command=self.stop_artwork_fetch,
        )
        self.art_btn_stop.pack(fill="x", pady=(0, 6))

        self.art_btn_media = ctk.CTkButton(
            bottom_tools,
            text="🎬 Fetch Movies & TV Artwork",
            height=34,
            fg_color="#7c3aed",
            hover_color="#6d28d9",
            command=self.start_fetch_media_artwork,
        )
        self.art_btn_media.pack(fill="x", pady=(0, 6))

        if VLC_EXE.exists():
            ctk.CTkButton(
                bottom_tools,
                text="▶ Open VLC Player",
                height=32,
                fg_color="#ea580c",
                hover_color="#c2410c",
                command=lambda: subprocess.Popen([str(VLC_EXE)], cwd=str(VLC_EXE.parent)),
            ).pack(fill="x")

        main_panel = ctk.CTkFrame(self, fg_color="#121212", corner_radius=0)
        main_panel.pack(fill="both", expand=True, side="right")

        topbar = ctk.CTkFrame(main_panel, height=62, fg_color="#121212", corner_radius=0)
        topbar.pack(fill="x", padx=22, pady=(12, 4))

        self.section_title = ctk.CTkLabel(
            topbar, text="All Games", font=ctk.CTkFont(size=24, weight="bold"), text_color="#ffffff"
        )
        self.section_title.pack(side="left")

        self.count_badge = ctk.CTkLabel(
            topbar, text="", font=ctk.CTkFont(size=13), text_color="#71717a"
        )
        self.count_badge.pack(side="left", padx=12, pady=(6, 0))

        self.scan_btn = ctk.CTkButton(
            topbar, text="↻ Scan Library", width=116, height=34,
            fg_color="#27272a", hover_color="#3f3f46", command=self.rescan_all
        )
        self.scan_btn.pack(side="right", padx=(8, 0))

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.on_search())
        ctk.CTkEntry(
            topbar,
            placeholder_text="🔍  Search library...",
            width=240,
            height=34,
            corner_radius=17,
            fg_color="#202024",
            border_color="#2e2e36",
            textvariable=self.search_var,
        ).pack(side="right")

        slider_bar = ctk.CTkFrame(main_panel, height=34, fg_color="#18181c", corner_radius=8)
        slider_bar.pack(fill="x", padx=22, pady=(4, 8))
        self.slider_bar = slider_bar

        ctk.CTkLabel(
            slider_bar, text="Tile Zoom:", font=ctk.CTkFont(size=12), text_color="#a1a1aa"
        ).pack(side="left", padx=(14, 8))

        self.zoom_slider = ctk.CTkSlider(
            slider_bar,
            from_=145,
            to=235,
            number_of_steps=6,
            width=180,
            progress_color="#16a34a",
            command=self.on_zoom_change,
        )
        self.zoom_slider.set(self.tile_width)
        self.zoom_slider.pack(side="left", pady=8)

        ctk.CTkLabel(
            slider_bar,
            text="Save Sync Temporarily Disabled • Music uses embedded tag artwork",
            font=ctk.CTkFont(size=11),
            text_color="#4ade80",
        ).pack(side="right", padx=14)

        self.emulation_nav_frame = ctk.CTkFrame(main_panel, fg_color="#18181c", corner_radius=8)
        self.emulation_tab_buttons = {}
        for system in EMULATOR_MAP:
            button = ctk.CTkButton(
                self.emulation_nav_frame, text=system, width=62, height=32,
                fg_color="#14532d" if system == self.emulation_system_filter else "#27272a",
                hover_color="#166534", text_color="#ffffff",
                command=lambda value=system: self.set_emulation_system(value),
            )
            button.pack(side="left", padx=(5, 1), pady=7)
            self.emulation_tab_buttons[system] = button

        self.gog_nav_frame = ctk.CTkFrame(main_panel, fg_color="#18181c", corner_radius=8)
        self.gog_tab_buttons = {}
        for label, value in (("▶ Play", "play"), ("⬇ Install", "install")):
            button = ctk.CTkButton(
                self.gog_nav_frame, text=label, width=126, height=32,
                fg_color="#14532d" if value == self.gog_view else "#27272a",
                hover_color="#166534", text_color="#ffffff",
                command=lambda selected=value: self.set_gog_view(selected),
            )
            button.pack(side="left", padx=(8, 2), pady=7)
            self.gog_tab_buttons[value] = button

        self.music_nav_frame = ctk.CTkFrame(main_panel, fg_color="#18181c", corner_radius=8)
        self.music_tab_buttons = {}
        music_tabs = [
            ("Albums", "albums"),
            ("Genres", "genres"),
            ("Artists", "artists"),
            ("Songs", "songs"),
        ]
        for label, key in music_tabs:
            button = ctk.CTkButton(
                self.music_nav_frame, text=label, width=88, height=32,
                fg_color="#14532d" if key == "songs" else "#27272a",
                hover_color="#166534", text_color="#ffffff",
                command=lambda value=key: self.set_music_view(value),
            )
            button.pack(side="left", padx=(8, 2), pady=7)
            self.music_tab_buttons[key] = button

        self.music_shuffle_all_btn = ctk.CTkButton(
            self.music_nav_frame, text="Shuffle All Songs", width=142, height=32,
            fg_color="#047857", hover_color="#065f46",
            command=self.shuffle_all_music,
        )
        self.music_shuffle_all_btn.pack(side="right", padx=(4, 8), pady=7)

        self.music_shuffle_selected_btn = ctk.CTkButton(
            self.music_nav_frame, text="Shuffle Selected", width=150, height=32,
            fg_color="#0f766e", hover_color="#115e59",
            command=self.shuffle_selected_music,
        )
        self.music_show_all_btn = ctk.CTkButton(
            self.music_nav_frame, text="Show All Songs", width=120, height=32,
            fg_color="#27272a", hover_color="#3f3f46",
            command=self.clear_music_selection,
        )

        footer = ctk.CTkFrame(main_panel, height=30, corner_radius=0, fg_color="#18181c")
        self.footer = footer
        self.footer.pack(fill="x", side="bottom")

        self.status_label = ctk.CTkLabel(footer, text="Ready", font=ctk.CTkFont(size=12), text_color="#a1a1aa")
        self.status_label.pack(side="left", padx=18)

        ctk.CTkLabel(
            footer,
            text=f"Host GOG Install Target: {HOST_GOG_INSTALL}",
            font=ctk.CTkFont(size=12),
            text_color="#71717a",
        ).pack(side="right", padx=18)

        canvas_wrap = ctk.CTkFrame(main_panel, fg_color="#121212", corner_radius=0)
        canvas_wrap.pack(fill="both", expand=True, padx=16, pady=4)
        self.canvas_wrap = canvas_wrap
        self.review_frame = ctk.CTkScrollableFrame(main_panel, fg_color="#121212", corner_radius=0)
        self.providers_frame = ctk.CTkScrollableFrame(main_panel, fg_color="#121212", corner_radius=0)
        self.build_artwork_providers_page()
        self.review_photo_refs = []
        self.review_card_widgets = {}
        self.review_group_widgets = {}
        self.review_group_card_counts = {}
        self.review_count_label = None
        self.review_empty_label = None

        self.canvas = tk.Canvas(canvas_wrap, bg="#121212", highlightthickness=0, bd=0)
        self.v_scroll = ctk.CTkScrollbar(canvas_wrap, orientation="vertical", command=self._on_scrollbar)
        self.canvas.configure(yscrollcommand=self.v_scroll.set)

        self.v_scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.canvas.bind("<Configure>", lambda e: self.schedule_redraw())
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Button-3>", self._on_canvas_right_click)
        self.canvas.bind("<Double-Button-1>", self._on_canvas_double_click)
        self.canvas.bind("<Motion>", self._on_canvas_motion)

    def _on_scrollbar(self, *args):
        self.canvas.yview(*args)
        self.schedule_redraw()

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)) * 2, "units")
        self.schedule_redraw()

    def schedule_redraw(self):
        if not self._redraw_pending:
            self._redraw_pending = True
            self.after(12, self._draw_visible_tiles)

    def on_zoom_change(self, val):
        new_w = int(val)
        if new_w != self.tile_width:
            self.tile_width = new_w
            self.schedule_redraw()

    def build_artwork_providers_page(self):
        ctk.CTkLabel(self.providers_frame, text="Artwork Providers",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w", padx=16, pady=(18, 4))
        ctk.CTkLabel(
            self.providers_frame,
            text="Disable network requests without deleting downloaded artwork, approvals or review history.",
            text_color="#a1a1aa", wraplength=700, justify="left"
        ).pack(anchor="w", padx=16, pady=(0, 12))
        self.provider_switches = {}
        for provider, description in (
            ("GOG", "GOG catalogue artwork"),
            ("TheGamesDB", "Amazon and fallback PC artwork (disabled by default)"),
            ("Libretro", "Retro ROM artwork"),
            ("x360db", "Xbox 360 artwork"),
            ("TMDB", "Movies and TV artwork"),
        ):
            line = ctk.CTkFrame(self.providers_frame, fg_color="#202025", corner_radius=8)
            line.pack(fill="x", padx=16, pady=4)
            ctk.CTkLabel(line, text=provider + " — " + description,
                         font=ctk.CTkFont(size=14)).pack(side="left", padx=14, pady=12)
            toggle = ctk.CTkSwitch(
                line, text="", width=48,
                command=lambda p=provider: self._save_artwork_provider_switch(p),
            )
            toggle.pack(side="right", padx=14)
            self.provider_switches[provider] = toggle

    def refresh_artwork_providers_page(self):
        settings = artwork_provider_settings()
        for provider, toggle in self.provider_switches.items():
            if settings[provider]:
                toggle.select()
            else:
                toggle.deselect()

    def _save_artwork_provider_switch(self, provider):
        enabled = bool(self.provider_switches[provider].get())
        if not artwork_provider_set_enabled(provider, enabled):
            self.refresh_artwork_providers_page()
            messagebox.showerror("Provider Settings", "Could not save provider settings.")
            return
        self.set_status(f"{provider} network requests {'enabled' if enabled else 'disabled'}.")

    def set_filter(self, key: str):
        self.active_filter = key

        # Review Artwork occupies the main content area, not the library canvas.
        self.slider_bar.pack_forget()
        self.music_nav_frame.pack_forget()
        self.emulation_nav_frame.pack_forget()
        self.gog_nav_frame.pack_forget()
        self.canvas_wrap.pack_forget()
        self.review_frame.pack_forget()
        self.providers_frame.pack_forget()

        if key == "ARTWORK_PROVIDERS":
            self.section_title.configure(text="Artwork Providers")
            for k, btn in self.nav_buttons.items():
                active = k == key
                btn.configure(fg_color="#2a2a32" if active else "transparent",
                              text_color="#ffffff" if active else "#a1a1aa")
            self.refresh_artwork_providers_page()
            self.providers_frame.pack(fill="both", expand=True, padx=16, pady=4, before=self.footer)
            return

        if key == "REVIEW_ARTWORK":
            self.section_title.configure(text="Review Artwork")
            for k, btn in self.nav_buttons.items():
                active = (k == key)
                btn.configure(
                    fg_color="#2a2a32" if active else "transparent",
                    text_color="#ffffff" if active else "#a1a1aa",
                )
            self.review_frame.pack(
                fill="both", expand=True, padx=16, pady=4, before=self.footer
            )
            self.refresh_review_artwork()
            return

        # Restore the original content order: slider, music tabs, library canvas.
        self.slider_bar.pack(fill="x", padx=22, pady=(4, 8), before=self.footer)

        if key == "GOG":
            self._update_gog_controls()
            self.gog_nav_frame.pack(
                fill="x", padx=22, pady=(0, 8), before=self.footer
            )

        if key == "EMU":
            self.emulation_system_filter = None
            self._update_emulation_controls()
            self.emulation_nav_frame.pack(
                fill="x", padx=22, pady=(0, 8), before=self.footer
            )

        if key == "MUSIC":
            self.music_view = "songs"
            self.selected_music_group = None
            self.music_nav_frame.pack(
                fill="x", padx=22, pady=(0, 8), before=self.footer
            )
            self._update_music_controls()

        self.canvas_wrap.pack(
            fill="both", expand=True, padx=16, pady=4, before=self.footer
        )

        titles = {
            "ALL_GAMES": "All Games",
            "GOG": "GOG Library (Install/Play)",
            "Amazon": "Amazon Games",
            "PC Mod": "PC Mods",
            "EMU": "Emulation Library",
            "X360": "Xbox 360 Library",
            "MOVIES": "Movies",
            "TV": "TV Shows",
            "MUSIC": "Music Library",
        }
        self.section_title.configure(text=titles.get(key, "Library"))

        for k, btn in self.nav_buttons.items():
            active = (k == key)
            btn.configure(
                fg_color="#2a2a32" if active else "transparent",
                text_color="#ffffff" if active else "#a1a1aa",
            )

        self.canvas.yview_moveto(0.0)
        self.apply_filter_and_draw()


    def set_gog_view(self, view: str):
        if view not in {"play", "install"}:
            return
        self.gog_view = view
        self._update_gog_controls()
        self.canvas.yview_moveto(0.0)
        self.apply_filter_and_draw()

    def _update_gog_controls(self):
        counts = {
            "play": sum(item.get("category") == "GOG" and item.get("mode") == "direct_hdd"
                        for item in self.catalog),
            "install": sum(item.get("category") == "GOG" and item.get("mode") == "install_host"
                           for item in self.catalog),
        }
        for view, button in self.gog_tab_buttons.items():
            button.configure(
                text=f"{'▶ Play' if view == 'play' else '⬇ Install'} ({counts[view]})",
                fg_color="#14532d" if view == self.gog_view else "#27272a",
                hover_color="#166534" if view == self.gog_view else "#3f3f46",
            )

    def set_emulation_system(self, system: str):
        if system not in EMULATOR_MAP:
            return
        self.emulation_system_filter = system
        self._update_emulation_controls()
        self.canvas.yview_moveto(0.0)
        self.apply_filter_and_draw()

    def _update_emulation_controls(self):
        for system, button in self.emulation_tab_buttons.items():
            active = system == self.emulation_system_filter
            button.configure(
                fg_color="#14532d" if active else "#27272a",
                hover_color="#166534" if active else "#3f3f46",
            )

    def _update_music_controls(self):
        if self.active_filter != "MUSIC":
            return
        labels = {
            "albums": "Shuffle All Albums",
            "genres": "Shuffle All Genres",
            "artists": "Shuffle All Artists",
            "songs": "Shuffle All Songs",
        }
        self.music_shuffle_all_btn.configure(text=labels.get(self.music_view, "Shuffle All Songs"))
        for key, button in self.music_tab_buttons.items():
            active = key == self.music_view
            button.configure(
                fg_color="#14532d" if active else "#27272a",
                hover_color="#166534" if active else "#3f3f46",
            )

        if self.selected_music_group:
            group_type = self.selected_music_group.get("group_type", "collection")
            selected_labels = {
                "album": "Shuffle Selected Album",
                "artist": "Shuffle Selected Artist",
                "genre": "Shuffle Selected Genre",
            }
            self.music_shuffle_selected_btn.configure(
                text=selected_labels.get(group_type, "Shuffle Selected")
            )
            if not self.music_shuffle_selected_btn.winfo_manager():
                self.music_shuffle_selected_btn.pack(side="right", padx=(4, 4), pady=7)
            if not self.music_show_all_btn.winfo_manager():
                self.music_show_all_btn.pack(side="right", padx=(4, 4), pady=7)
        else:
            self.music_shuffle_selected_btn.pack_forget()
            self.music_show_all_btn.pack_forget()

    def set_music_view(self, view: str):
        if view not in {"albums", "genres", "artists", "songs"}:
            return
        self.music_view = view
        self.selected_music_group = None
        self._update_music_controls()
        self.section_title.configure(text={
            "albums": "Music • Albums",
            "genres": "Music • Genres",
            "artists": "Music • Artists",
            "songs": "Music • Songs",
        }[view])
        self.canvas.yview_moveto(0.0)
        self.apply_filter_and_draw()

    def open_music_group(self, group: dict):
        self.selected_music_group = group
        self.music_view = "songs"
        self._update_music_controls()
        self.section_title.configure(text=f"Music • {group.get('title', 'Collection')}")
        self.canvas.yview_moveto(0.0)
        self.apply_filter_and_draw()

    def clear_music_selection(self):
        self.selected_music_group = None
        self.music_view = "songs"
        self._update_music_controls()
        self.section_title.configure(text="Music • Songs")
        self.canvas.yview_moveto(0.0)
        self.apply_filter_and_draw()

    def _music_tracks_for_shuffle(self):
        if self.selected_music_group:
            return list(self.selected_music_group.get("tracks", []))
        if self.music_view == "songs":
            return [item for item in self.catalog if item.get("media_type") == "MUSIC"]
        groups = list(self.music_groups.get(self.music_view, []))
        random.shuffle(groups)
        tracks = []
        for group in groups:
            tracks.extend(group.get("tracks", []))
        return tracks

    def shuffle_all_music(self):
        self.selected_music_group = None
        self._update_music_controls()
        tracks = self._music_tracks_for_shuffle()
        self._launch_music_playlist(tracks, f"all {self.music_view}")

    def shuffle_selected_music(self):
        if not self.selected_music_group:
            return
        tracks = list(self.selected_music_group.get("tracks", []))
        self._launch_music_playlist(tracks, self.selected_music_group.get("title", "selected collection"))

    def _launch_music_playlist(self, tracks: list, label: str):
        tracks = [
            track for track in tracks
            if track.get("target_path") and Path(track["target_path"]).is_file()
        ]
        if not tracks:
            self.set_status("No playable music tracks were found for this selection.")
            return
        if not VLC_EXE.is_file():
            messagebox.showerror("Portable VLC Missing", f"Could not find portable VLC at:\n{VLC_EXE}")
            return

        random.shuffle(tracks)

        try:
            fd, playlist_name = tempfile.mkstemp(
                prefix="GameVault-Music-",
                suffix=".m3u",
            )
            playlist_path = Path(playlist_name)

            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as playlist:
                playlist.write("#EXTM3U\n")
                for track in tracks:
                    # VLC 3.0.24 on this PC requires native Windows paths here.
                    playlist.write(str(Path(track["target_path"])) + "\n")

            self._stop_gamevault_vlc()

            self.vlc_process = subprocess.Popen(
                [
                    str(VLC_EXE),
                    "--no-one-instance",
                    "--playlist-autostart",
                    str(playlist_path),
                ],
                cwd=str(VLC_EXE.parent),
            )

            self.set_status(
                f"Shuffling {len(tracks)} tracks from {label} in Portable VLC"
            )

        except Exception as exc:
            messagebox.showerror("Music Shuffle Failed", str(exc))
            self.set_status(f"Music shuffle failed: {exc}")


    def on_search(self):
        self.search_query = self.search_var.get().strip().lower()
        self.canvas.yview_moveto(0.0)
        self.apply_filter_and_draw()

    def rescan_all(self):
        if self.scan_active:
            return
        self.scan_active = True
        if hasattr(self, "scan_btn"):
            self.scan_btn.configure(state="disabled", text="⏳ Scanning...")
        try:
            previous_ids = load_game_catalog_ids(GAME_CATALOG_FILE)
            self.photo_cache.clear()
            self.catalog = self.build_full_catalog()
            game_items = [item for item in self.catalog if item.get("kind") == "game"]
            catalogue_saved = write_game_catalog_snapshot(
                GAME_CATALOG_FILE, HDD_ROOT, game_items
            )
            newly_detected = (
                [item for item in game_items if item.get("id") not in previous_ids]
                if previous_ids is not None else []
            )
            self.music_groups = self.build_music_groups()
            games_cnt = len(game_items)
            songs_cnt = sum(1 for i in self.catalog if i.get("media_type") == "MUSIC")
            status = (
                f"Library loaded: {games_cnt} games • {songs_cnt} music tracks from {HDD_ROOT}"
            )
            if not catalogue_saved:
                status += " • Master catalogue could not be saved"
            elif previous_ids is None:
                status += " • Master catalogue baseline created"
            elif newly_detected:
                status += f" • {len(newly_detected)} new game(s) detected; artwork search queued"
            status += (
                " (music artwork is embedded in tags; music is never scanned or fetched for artwork)"
            )
            self.set_status(status)
            self.apply_filter_and_draw()
            if newly_detected and catalogue_saved:
                self.after(
                    350,
                    lambda discovered=[dict(item) for item in newly_detected]:
                        self._auto_fetch_new_game_artwork(discovered),
                )
        except Exception as exc:
            self.set_status(f"Library scan failed: {exc}")
        finally:
            self.scan_active = False
            if hasattr(self, "scan_btn"):
                self.scan_btn.configure(state="normal", text="↻ Scan Library")

    def _auto_fetch_new_game_artwork(self, newly_detected):
        if not newly_detected:
            return
        if self.art_job_active:
            pending = getattr(self, "_deferred_new_game_artwork", [])
            merged = {item.get("id"): item for item in pending if item.get("id")}
            merged.update({
                item.get("id"): item for item in newly_detected if item.get("id")
            })
            self._deferred_new_game_artwork = list(merged.values())
            return

        target_by_id = {
            item.get("id"): item
            for item in tgdb_scan_allowed_game_targets()
            if item.get("id")
        }
        new_ids = {item.get("id") for item in newly_detected}
        targets = [
            target_by_id[item_id]
            for item_id in sorted(new_ids)
            if item_id in target_by_id
        ]
        if not targets:
            self.set_status(
                f"Detected {len(new_ids)} new game(s); no supported artwork target was found."
            )
            return
        self.set_status(
            f"Automatically searching artwork for {len(targets)} newly discovered game(s)..."
        )
        self.start_fetch_game_artwork(targets=targets, automatic=True)

    def _archive_and_clear_review_queue(self):
        if self.art_job_active:
            messagebox.showwarning(
                "Artwork fetch is running",
                "Wait for the current artwork fetch to finish before clearing the review queue.",
            )
            return
        confirmed = messagebox.askyesno(
            "Archive and clear artwork review queue",
            "This will first create and verify a backup of both review manifests "
            "and both provider candidate folders. Only after verification will "
            "the active review manifests be reset. Approved artwork, approval "
            "records, the artwork cache, and source candidate folders will remain untouched.\\n\\n"
            "Continue?",
            icon="warning",
        )
        if not confirmed:
            return
        success, archive_path, detail = archive_and_clear_artwork_review_queue()
        if success:
            messagebox.showinfo(
                "Artwork review queue cleared",
                f"{detail}\\n\\nBackup location:\\n{archive_path}",
            )
            self.refresh_review_artwork()
        else:
            messagebox.showerror(
                "Artwork review queue was not cleared",
                f"{detail}\\n\\nCheck the backup folder before retrying.",
            )

    def _cleanup_unused_artwork(self):
        if self.art_job_active:
            messagebox.showwarning("Artwork fetch running", "Wait until artwork fetching finishes.")
            return
        try:
            paths = unused_artwork_cleanup_plan()
            total = sum(path.stat().st_size for path in paths)
        except Exception as exc:
            messagebox.showerror("Artwork cleanup unavailable", str(exc))
            return
        if not paths:
            messagebox.showinfo("Unused artwork", "No safely removable candidate images found.")
            return
        if not messagebox.askyesno(
            "Clean Up Unused Artwork",
            f"Delete {len(paths)} unused/rejected candidate image(s) "
            f"({total / 1048576:.2f} MB)?\\n\\n"
            "Approved, pending, manual, cached and restoration artwork stays untouched. "
            "Review history is retained.\\n\\nContinue?",
            icon="warning",
        ):
            return
        removed, freed = 0, 0
        for path in paths:
            try:
                size = path.stat().st_size
                path.unlink()
                removed += 1
                freed += size
            except OSError:
                pass
        messagebox.showinfo(
            "Artwork cleanup complete",
            f"Removed {removed} candidate image(s); freed {freed / 1048576:.2f} MB.",
        )
        self.refresh_review_artwork()

    def refresh_review_artwork(self):
        """Read-only combined review queue for TheGamesDB and TMDB candidates."""
        for child in self.review_frame.winfo_children():
            child.destroy()
        self.review_photo_refs = []
        self.review_card_widgets = {}
        self.review_group_widgets = {}
        self.review_group_card_counts = {}
        self.review_count_label = None
        self.review_empty_label = None

        heading = ctk.CTkFrame(self.review_frame, fg_color="transparent")
        heading.pack(fill="x", padx=12, pady=(12, 4))
        ctk.CTkLabel(
            heading, text="Artwork Review Queue",
            font=ctk.CTkFont(size=22, weight="bold"), text_color="#ffffff",
        ).pack(anchor="w")
        # Keep the action buttons on their own line instead of squeezing the
        # heading and candidate counts into the same horizontal row.
        actions = ctk.CTkFrame(self.review_frame, fg_color="transparent")
        actions.pack(fill="x", padx=12, pady=(0, 4))
        ctk.CTkButton(
            actions,
            text="Archive & Clear Pending Queue",
            width=220,
            height=30,
            fg_color="#7c4a24",
            hover_color="#995d2d",
            command=self._archive_and_clear_review_queue,
        ).pack(side="right")
        ctk.CTkButton(
            actions,
            text="Revalidate TMDB Pending",
            width=190,
            height=30,
            fg_color="#66521f",
            hover_color="#806828",
            command=self._revalidate_tmdb_pending_candidates,
        ).pack(side="right", padx=(0, 8))
        self.review_recover_button = ctk.CTkButton(
            actions,
            text="Recover Existing Game Candidates",
            width=225,
            height=30,
            fg_color="#245b46",
            hover_color="#2d7358",
            command=self._recover_tgdb_candidate_queue,
        )
        self.review_recover_button.pack(side="right", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="Clean Up Unused Artwork",
            width=195, height=30,
            fg_color="#34506b", hover_color="#426783",
            command=self._cleanup_unused_artwork,
        ).pack(side="right", padx=(0, 8))

        tmdb_ok, tmdb_rows = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
        tgdb_ok, tgdb_rows = tgdb_read_review_records()
        libretro_ok, libretro_rows = provider_read_review_records("Libretro")
        x360db_ok, x360db_rows = provider_read_review_records("x360db")
        gog_ok, gog_rows = provider_read_review_records("GOG")
        if not tmdb_ok or not tgdb_ok or not libretro_ok or not x360db_ok or not gog_ok:
            ctk.CTkLabel(
                self.review_frame,
                text="Could not read one of the artwork review manifests. No changes were made.",
                text_color="#ff7777", wraplength=850,
            ).pack(anchor="w", padx=14, pady=12)
            return

        pending = []
        for row in tmdb_rows:
            if str(row.get("SelectionStatus", "")).strip().upper() in ("", "PENDING"):
                record = dict(row)
                record["Provider"] = "TMDB"
                pending.append(record)
        for row in tgdb_rows:
            if str(row.get("SelectionStatus", "")).strip().upper() in ("", "PENDING"):
                record = dict(row)
                record["Provider"] = "TheGamesDB"
                pending.append(record)
        for provider, rows in (("Libretro", libretro_rows), ("x360db", x360db_rows), ("GOG", gog_rows)):
            for row in rows:
                if str(row.get("SelectionStatus", "")).strip().upper() in ("", "PENDING"):
                    record = dict(row)
                    record["Provider"] = provider
                    pending.append(record)

        pending.sort(key=lambda r: (
            str(r.get("Provider", "")),
            str(r.get("MediaType", "")),
            str(r.get("GameVaultTitle", "")).casefold(),
            str(r.get("CandidateTitle", "")).casefold(),
        ))
        self.review_count_label = ctk.CTkLabel(
            self.review_frame,
            text=f"{len(pending)} pending candidate(s)  •  "
                 f"TMDB: {sum(1 for r in pending if r['Provider'] == 'TMDB')}  •  "
                 f"TheGamesDB: {sum(1 for r in pending if r['Provider'] == 'TheGamesDB')}  •  "
                 f"Libretro: {sum(1 for r in pending if r['Provider'] == 'Libretro')}  •  "
                 f"x360db: {sum(1 for r in pending if r['Provider'] == 'x360db')}  •  "
                 f"GOG: {sum(1 for r in pending if r['Provider'] == 'GOG')}",
            text_color="#a1a1aa", font=ctk.CTkFont(size=13),
        )
        self.review_count_label.pack(anchor="w", padx=14, pady=(0, 8))

        if not pending:
            self.review_empty_label = ctk.CTkLabel(
                self.review_frame,
                text="There are no pending artwork candidates to review.",
                text_color="#b8b8c0", font=ctk.CTkFont(size=15),
            )
            self.review_empty_label.pack(anchor="w", padx=14, pady=18)
            return

        groups = {}
        for record in pending:
            group_key = (
                record["Provider"],
                str(record.get("MediaType", "")).upper(),
                str(record.get("GameVaultItemID", "")),
            )
            groups.setdefault(group_key, []).append(record)

        for (provider, media_type, item_id), candidates in groups.items():
            title = next(
                (str(r.get("GameVaultTitle", "")).strip() for r in candidates
                 if str(r.get("GameVaultTitle", "")).strip()),
                item_id or "Unknown title",
            )
            group = ctk.CTkFrame(self.review_frame, fg_color="#19191f", corner_radius=10)
            group.pack(fill="x", padx=12, pady=8)
            self.review_group_widgets[group_key] = group
            self.review_group_card_counts[group_key] = 0
            ctk.CTkLabel(
                group,
                text=f"{title}  |  {media_type}  |  {provider}  |  {len(candidates)} candidate(s)",
                font=ctk.CTkFont(size=16, weight="bold"),
                text_color="#ffffff", anchor="w",
            ).pack(fill="x", padx=12, pady=(10, 6))

            for record in candidates:
                card = ctk.CTkFrame(group, fg_color="#24242c", corner_radius=8)
                card.pack(fill="x", padx=10, pady=6)
                card_key = self._review_artwork_ui_key(record)
                self.review_card_widgets[card_key] = {
                    "widget": card,
                    "group_key": group_key,
                    "photo": None,
                }
                self.review_group_card_counts[group_key] += 1
                content = ctk.CTkFrame(card, fg_color="transparent")
                content.pack(fill="x", padx=10, pady=10)

                if provider == "TMDB":
                    poster_path = tmdb_approved_candidate_path(record)
                elif provider == "TheGamesDB":
                    poster_path = tgdb_candidate_path(record)
                else:
                    poster_path = provider_candidate_path(provider, record)

                if poster_path:
                    try:
                        poster_image = Image.open(poster_path).convert("RGB")
                        poster_image.thumbnail((150, 220))
                        poster_photo = ImageTk.PhotoImage(poster_image, master=content)
                        self.review_card_widgets[card_key]["photo"] = poster_photo
                        self.review_photo_refs.append(poster_photo)
                        ctk.CTkLabel(content, text="", image=poster_photo).pack(
                            side="left", padx=(0, 14), anchor="n"
                        )
                    except Exception:
                        poster_path = None

                details = ctk.CTkFrame(content, fg_color="transparent")
                details.pack(side="left", fill="both", expand=True, anchor="n")
                candidate_title = str(
                    record.get("CandidateTitle") or record.get("SearchTitle")
                    or record.get("GameVaultTitle") or "Untitled candidate"
                ).strip()
                release_date = str(record.get("ReleaseDate", "") or "")
                release_year = release_date[:4] if len(release_date) >= 4 else "Unknown"

                ctk.CTkLabel(
                    details, text=candidate_title,
                    font=ctk.CTkFont(size=15, weight="bold"),
                    text_color="#ffffff", anchor="w", wraplength=650,
                ).pack(fill="x", anchor="w", pady=(2, 7))

                if provider == "TMDB":
                    ref_line = f"TMDB ID: {record.get('TMDB_ID', 'Unknown')}"
                    artwork_line = f"Poster path: {record.get('PosterPath', 'Unknown')}"
                elif provider == "TheGamesDB":
                    ref_line = (
                        f"TheGamesDB ID: {record.get('TheGamesDBGameID', 'Unknown')}  •  "
                        f"Platform ID: {record.get('PlatformID', 'Unknown')}"
                    )
                    artwork_line = f"Artwork file: {record.get('ArtworkFile', 'Unknown')}"
                else:
                    ref_line = f"{provider} reference: {record.get('ProviderGameID', 'Unknown')}"
                    artwork_line = f"Artwork URL: {record.get('ArtworkURL', 'Unknown')}"

                for line in (
                    f"Provider: {provider}",
                    f"GameVault title: {record.get('GameVaultTitle', '')}",
                    f"Category / platform: {record.get('GameVaultCategory', record.get('MediaType', ''))}",
                    f"Release year: {release_year}",
                    ref_line,
                    artwork_line,
                    f"Local candidate: {'Available' if poster_path else 'Missing or invalid'}",
                ):
                    ctk.CTkLabel(
                        details, text=line, text_color="#b8b8c0",
                        anchor="w", wraplength=680,
                    ).pack(fill="x", anchor="w", pady=2)

                actions = ctk.CTkFrame(details, fg_color="transparent")
                actions.pack(fill="x", anchor="w", pady=(10, 0))
                ctk.CTkButton(
                    actions, text="Select", width=110,
                    state="normal" if poster_path else "disabled",
                    fg_color="#245c42", hover_color="#307653",
                    command=lambda r=dict(record): self._review_artwork_decision(r, "SELECTED"),
                ).pack(side="left", padx=(0, 8))
                ctk.CTkButton(
                    actions, text="Reject", width=110,
                    fg_color="#633333", hover_color="#804444",
                    command=lambda r=dict(record): self._prompt_reject_artwork(r),
                ).pack(side="left")

    def _revalidate_tmdb_pending_candidates(self):
        """Preview and explicitly confirm rejections for invalid pending TMDB rows."""
        if self.art_job_active:
            messagebox.showwarning(
                "Artwork fetch is running",
                "Wait for the current artwork fetch to finish before revalidating pending TMDB candidates.",
            )
            return

        read_ok, rows = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
        if not read_ok:
            messagebox.showerror(
                "TMDB Revalidation",
                "The TMDB review manifest could not be read. No changes were made.",
            )
            return

        plan = tmdb_pending_revalidation_plan(rows)
        if not plan:
            messagebox.showinfo(
                "TMDB Revalidation",
                "No pending TMDB candidates failed the current title/year matching rules. "
                "The manifest was not changed.",
            )
            return

        preview_lines = [
            f"• {entry['title']} → {entry['candidate_title']}: {entry['reason']}"
            for entry in plan[:8]
        ]
        if len(plan) > 8:
            preview_lines.append(f"• ...and {len(plan) - 8} more candidate(s)")

        prompt = (
            f"Found {len(plan)} pending TMDB candidate(s) that fail the current matching rules.\n\n"
            + "\n".join(preview_lines)
            + "\n\nIf you continue, only these pending rows will be marked REJECTED "
              "with the reason shown. Existing SELECTED/REJECTED rows, all other manifest "
              "fields, candidate image files, approval records, and artwork cache will remain untouched.\n\n"
              "Apply these rejections?"
        )
        if not messagebox.askyesno(
            "Review TMDB revalidation results",
            prompt,
            icon="warning",
        ):
            return

        original_bytes = (
            TMDB_REVIEW_MANIFEST_FILE.read_bytes()
            if TMDB_REVIEW_MANIFEST_FILE.is_file()
            else None
        )
        # Abort if another action changed the manifest after the preview was built.
        snapshot_ok, snapshot_rows = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
        if not snapshot_ok or snapshot_rows != rows:
            messagebox.showwarning(
                "TMDB Revalidation",
                "The TMDB review manifest changed while the preview was open. "
                "No changes were made; refresh the review queue and try again.",
            )
            return

        updated_rows = [dict(row) for row in rows]
        changed = {}
        for entry in plan:
            index = entry["index"]
            updated_rows[index]["SelectionStatus"] = "REJECTED"
            updated_rows[index]["ReviewReason"] = entry["reason"]
            changed[index] = entry["reason"]

        if not tmdb_write_csv_atomic(
            TMDB_REVIEW_MANIFEST_FILE,
            updated_rows,
            TMDB_MANIFEST_FIELDS,
        ):
            messagebox.showerror(
                "TMDB Revalidation",
                "The updated TMDB manifest could not be saved. No candidate images were changed.",
            )
            return

        verify_ok, verified_rows = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
        verified = verify_ok and len(verified_rows) == len(rows)
        if verified:
            for index, before in enumerate(rows):
                after = verified_rows[index]
                for field in TMDB_MANIFEST_FIELDS:
                    if index in changed and field in ("SelectionStatus", "ReviewReason"):
                        continue
                    if str(after.get(field, "")) != str(before.get(field, "")):
                        verified = False
                        break
                if not verified:
                    break
                if index in changed and (
                    str(after.get("SelectionStatus", "")).strip().upper() != "REJECTED"
                    or str(after.get("ReviewReason", "")) != changed[index]
                ):
                    verified = False
                    break

        if not verified:
            restored = _tmdb_restore_manifest(
                TMDB_REVIEW_MANIFEST_FILE, original_bytes
            )
            messagebox.showerror(
                "TMDB Revalidation",
                "Manifest verification failed after saving. "
                + (
                    "The original manifest was restored."
                    if restored
                    else "Automatic restoration also failed; preserve the current manifest and inspect it before proceeding."
                )
                + " No image files or approval records were touched.",
            )
            return

        self.refresh_review_artwork()
        self.set_status(
            f"TMDB pending revalidation complete — {len(plan)} invalid candidate(s) marked REJECTED. "
            "Candidate images and approval records were preserved."
        )
        messagebox.showinfo(
            "TMDB Revalidation Complete",
            f"Successfully revalidated the pending TMDB queue.\n\n"
            f"Marked REJECTED: {len(plan)}\n"
            "Selected/rejected records already present: unchanged\n"
            "Candidate images: preserved\n"
            "Approval manifest and artwork cache: untouched",
        )

    def _prompt_reject_artwork(self, candidate):
        dialog = ctk.CTkInputDialog(
            text="Optional: enter a reason for rejecting this artwork.",
            title="Reject Artwork",
        )
        reason = dialog.get_input()
        if reason is None:
            return
        self._review_artwork_decision(candidate, "REJECTED", reason.strip())

    def _apply_selected_artwork(self, candidate):
        provider = str(candidate.get("Provider", "TMDB"))
        source = (
            tmdb_approved_candidate_path(candidate)
            if provider == "TMDB"
            else tgdb_candidate_path(candidate)
            if provider == "TheGamesDB"
            else provider_candidate_path(provider, candidate)
        )
        if source is None:
            return False

        if provider in ("TheGamesDB", "Libretro", "x360db", "GOG"):
            item_id = str(candidate.get("GameVaultItemID", "")).strip()
            if not item_id:
                return False
            title = str(candidate.get("GameVaultTitle", "")).strip()
            category = str(candidate.get("GameVaultCategory", "")).strip().casefold()
            identity = (
                f"{provider}|{category}|"
                f"{artwork_provider_normalize_title(title)}"
            )
            inventory_ok, inventory_rows = game_artwork_inventory_read(
                GAME_ARTWORK_INVENTORY_FILE
            )
            target_ids = {item_id}
            if inventory_ok:
                target_ids.update(
                    str(row.get("GameVaultItemID", "")).strip()
                    for row in inventory_rows
                    if str(row.get("ArtworkIdentity", "")) == identity
                    and str(row.get("ArtworkProvider", "")) == provider
                )
            applied = False
            for target_id in sorted(value for value in target_ids if value):
                if copy_artwork_to_cache(source, HDD_ART / f"{target_id}.jpg"):
                    applied = True
                    self.photo_cache = {
                        key: value for key, value in self.photo_cache.items()
                        if key[0] != target_id
                    }
                    game_artwork_inventory_update(
                        GAME_ARTWORK_INVENTORY_FILE, target_id, "APPROVED"
                    )
            if applied:
                for target_id in sorted(value for value in target_ids if value):
                    manual_artwork_clear_rejection({
                        "id": target_id, "media_type": "GAMES",
                        "kind": "game", "title": title,
                    })
                self.schedule_redraw()
            return applied

        media_type = str(candidate.get("MediaType", "")).strip().upper()
        identity = str(candidate.get("GameVaultItemID", "")).strip()
        matching_items = [
            item for item in self.catalog
            if item.get("media_type") == media_type
            and tmdb_artwork_identity(item) == identity
        ]
        applied = False
        for item in matching_items:
            if copy_artwork_to_cache(source, HDD_ART / f"{item['id']}.jpg"):
                applied = True
                self.photo_cache = {
                    key: value for key, value in self.photo_cache.items()
                    if key[0] != item["id"]
                }
        return applied

    def _review_artwork_ui_key(self, record):
        provider = str(record.get("Provider", "TMDB")).strip()
        if provider == "TheGamesDB":
            return ("TheGamesDB",) + tgdb_candidate_key(record)
        if provider in ("Libretro", "x360db", "GOG"):
            return (provider,) + provider_candidate_key(record)
        return ("TMDB",) + tmdb_candidate_record_key(record)

    def _sync_review_artwork_pending_ui(self):
        """Remove decided cards in place without rebuilding posters or groups."""
        tmdb_ok, tmdb_rows = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
        tgdb_ok, tgdb_rows = tgdb_read_review_records()
        libretro_ok, libretro_rows = provider_read_review_records("Libretro")
        x360db_ok, x360db_rows = provider_read_review_records("x360db")
        gog_ok, gog_rows = provider_read_review_records("GOG")
        if not tmdb_ok or not tgdb_ok or not libretro_ok or not x360db_ok or not gog_ok:
            return

        pending_keys = set()
        pending_tmdb = pending_tgdb = pending_libretro = pending_x360db = pending_gog = 0
        for row in tmdb_rows:
            if str(row.get("SelectionStatus", "")).strip().upper() in ("", "PENDING"):
                pending_keys.add(("TMDB",) + tmdb_candidate_record_key(row))
                pending_tmdb += 1
        for row in tgdb_rows:
            if str(row.get("SelectionStatus", "")).strip().upper() in ("", "PENDING"):
                pending_keys.add(("TheGamesDB",) + tgdb_candidate_key(row))
                pending_tgdb += 1
        for provider, rows in (("Libretro", libretro_rows), ("x360db", x360db_rows), ("GOG", gog_rows)):
            for row in rows:
                if str(row.get("SelectionStatus", "")).strip().upper() in ("", "PENDING"):
                    pending_keys.add((provider,) + provider_candidate_key(row))
                    if provider == "Libretro":
                        pending_libretro += 1
                    elif provider == "GOG":
                        pending_gog += 1
                    else:
                        pending_x360db += 1

        for card_key, entry in list(self.review_card_widgets.items()):
            if card_key in pending_keys:
                continue
            try:
                entry["widget"].destroy()
            except Exception:
                pass
            photo = entry.get("photo")
            if photo in self.review_photo_refs:
                self.review_photo_refs.remove(photo)
            group_key = entry.get("group_key")
            self.review_group_card_counts[group_key] = max(
                0, self.review_group_card_counts.get(group_key, 0) - 1
            )
            self.review_card_widgets.pop(card_key, None)
            if self.review_group_card_counts[group_key] == 0:
                group = self.review_group_widgets.pop(group_key, None)
                if group is not None:
                    try:
                        group.destroy()
                    except Exception:
                        pass
                self.review_group_card_counts.pop(group_key, None)

        total_pending = pending_tmdb + pending_tgdb + pending_libretro + pending_x360db + pending_gog
        if self.review_count_label is not None:
            self.review_count_label.configure(
                text=f"{total_pending} pending candidate(s)  •  "
                     f"TMDB: {pending_tmdb}  •  TheGamesDB: {pending_tgdb}  •  "
                     f"Libretro: {pending_libretro}  •  x360db: {pending_x360db}  •  GOG: {pending_gog}"
            )
        if total_pending == 0 and self.review_empty_label is None:
            self.review_empty_label = ctk.CTkLabel(
                self.review_frame,
                text="There are no pending artwork candidates to review.",
                text_color="#b8b8c0", font=ctk.CTkFont(size=15),
            )
            self.review_empty_label.pack(anchor="w", padx=14, pady=18)
        elif total_pending > 0 and self.review_empty_label is not None:
            self.review_empty_label.destroy()
            self.review_empty_label = None


    def _review_artwork_decision(self, candidate, decision, reason=""):
        provider = str(candidate.get("Provider", "TMDB"))
        result = (
            tmdb_set_review_decision(candidate, decision, reason)
            if provider == "TMDB"
            else tgdb_set_review_decision(candidate, decision, reason)
            if provider == "TheGamesDB"
            else provider_set_review_decision(provider, candidate, decision, reason)
        )
        if result != "OK":
            messagebox.showerror(
                "Artwork Review",
                f"The review decision was not saved.\n\nResult: {result}",
            )
            return
        if decision == "SELECTED":
            if not self._apply_selected_artwork(candidate):
                messagebox.showwarning(
                    "Artwork Review",
                    "The selection was saved, but the image could not be copied into the artwork cache. "
                    "The selected candidate remains available for recovery.",
                )
        self._sync_review_artwork_pending_ui()

    def stop_artwork_fetch(self):
        """Request a safe stop after the current artwork request finishes."""
        if not self.art_job_active or not self.artwork_fetch_cancellable or self._artwork_stop_event.is_set():
            return
        self._artwork_stop_event.set()
        self.art_btn_stop.configure(state="disabled", text="⏳ Stopping...")
        self.set_status("Stop requested — the current artwork request will finish, then no new items will be fetched.")

    def _set_artwork_job_buttons(self, active, provider=""):
        self.art_job_active = bool(active)
        if active:
            self.art_btn_games.configure(
                state="disabled",
                text="⏳ Fetching Games..." if provider == "TheGamesDB" else "🎮 Fetch Game Artwork",
            )
            self.art_btn_media.configure(
                state="disabled",
                text="⏳ Fetch Movies & TV..." if provider == "TMDB" else "🎬 Fetch Movies & TV Artwork",
            )
            self.art_btn_stop.configure(state="normal" if self.artwork_fetch_cancellable else "disabled", text="⏹ Stop Fetch")
        else:
            self.artwork_fetch_cancellable = False
            self.art_btn_games.configure(state="normal", text="🎮 Fetch Game Artwork")
            self.art_btn_media.configure(state="normal", text="🎬 Fetch Movies & TV Artwork")
            self.art_btn_stop.configure(state="disabled", text="⏹ Stop Fetch")

    def _recover_tgdb_candidate_queue(self):
        if self.art_job_active:
            messagebox.showinfo("Artwork Recovery", "Another artwork operation is already running.")
            return
        if not messagebox.askyesno(
            "Recover Existing Game Artwork",
            "Rebuild the TheGamesDB review list from the existing images already on the HDD?\n\n"
            "This does not download images, change artwork approvals, or touch Movies & TV decisions. "
            "The current broken manifest will be backed up before replacement."
        ):
            return
        self._set_artwork_job_buttons(True, "TheGamesDB")
        if getattr(self, "review_recover_button", None):
            self.review_recover_button.configure(state="disabled", text="Recovering...")
        threading.Thread(target=self._recover_tgdb_candidate_queue_worker, daemon=True).start()

    def _recover_tgdb_candidate_queue_worker(self):
        try:
            result = tgdb_recover_existing_candidate_queue()
            self.set_status(
                f"Game artwork recovery complete — checked {result['images_checked']} existing images, "
                f"recovered {result['records_recovered']} review candidates across "
                f"{result['unique_games']} games. No images were downloaded."
            )
        except Exception as exc:
            self.set_status(f"Game artwork recovery stopped safely: {exc}")
        finally:
            self.after(0, lambda: self._set_artwork_job_buttons(False))
            self.after(0, self.refresh_review_artwork)
            self.after(0, self.schedule_redraw)

    def show_game_artwork_menu(self):
        """Show the three isolated game-artwork fetch groups."""
        if self.art_job_active:
            return
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="PC", command=lambda: self.start_fetch_game_artwork(group="PC"))
        menu.add_command(label="ROMs", command=lambda: self.start_fetch_game_artwork(group="ROMs"))
        menu.add_command(label="Xbox 360", command=lambda: self.start_fetch_game_artwork(group="Xbox 360"))
        self._game_artwork_menu = menu
        try:
            menu.tk_popup(
                self.art_btn_games.winfo_rootx(),
                self.art_btn_games.winfo_rooty() + self.art_btn_games.winfo_height(),
            )
        finally:
            menu.grab_release()

    def start_fetch_game_artwork(self, targets=None, automatic=False, group=None):
        if self.art_job_active:
            return
        if group not in (None, "PC", "ROMs", "Xbox 360"):
            raise ValueError("Unknown game artwork fetch group: " + str(group))
        self._pending_game_artwork_targets = list(targets) if targets is not None else None
        self._game_artwork_group = group
        self._game_artwork_automatic = bool(automatic)
        self._artwork_stop_event.clear()
        self.artwork_fetch_cancellable = True
        self._set_artwork_job_buttons(True, "TheGamesDB")
        self.set_status(
            "Starting artwork search for newly discovered games..."
            if automatic
            else (f"Starting {group} game-artwork fetch..." if group else "Starting full game-artwork fetch...")
        )
        threading.Thread(target=self._fetch_game_artwork_worker, args=(group,), daemon=True).start()

    def _fetch_game_artwork_worker(self, group=None):
        scanned = matched = staged = no_results = download_errors = api_errors = 0
        provider_counts = {"TheGamesDB": 0, "Libretro": 0, "x360db": 0, "GOG": 0}
        try:
            requested_targets = self._pending_game_artwork_targets
            self._pending_game_artwork_targets = None
            discovered_targets = tgdb_scan_allowed_game_targets()

            approved_ids = set()
            for approval_path in (TGDB_APPROVAL_FILE, LIBRETRO_APPROVAL_FILE, X360DB_APPROVAL_FILE, GOG_APPROVAL_FILE):
                if not approval_path.is_file():
                    continue
                try:
                    with approval_path.open("r", encoding="utf-8-sig", newline="") as stream:
                        approval_rows = list(csv.DictReader(stream))
                    for approval in approval_rows:
                        if str(approval.get("SelectionStatus", "")).strip().upper() != "SELECTED":
                            continue
                        approved_id = str(approval.get("GameVaultItemID", "")).strip()
                        if approved_id:
                            approved_ids.add(approved_id)
                        if approval_path in (TGDB_APPROVAL_FILE, GOG_APPROVAL_FILE):
                            approved_title = artwork_provider_normalize_title(approval.get("GameVaultTitle", ""))
                            approved_platform = str(approval.get("GameVaultCategory", "")).strip().casefold()
                            if approved_title and approved_platform:
                                approved_ids.add(f"{'GOG' if approval_path == GOG_APPROVAL_FILE else 'TheGamesDB'}|{approved_platform}|{approved_title}")
                except Exception:
                    continue

            inventory = game_artwork_inventory_records(
                discovered_targets, game_artwork_inventory_roots(), approved_ids
            )
            if not game_artwork_inventory_write(GAME_ARTWORK_INVENTORY_FILE, inventory):
                raise RuntimeError(f"Could not safely write game artwork inventory: {GAME_ARTWORK_INVENTORY_FILE}")
            inventory_ok, inventory_rows = game_artwork_inventory_read(GAME_ARTWORK_INVENTORY_FILE)
            if not inventory_ok:
                raise RuntimeError("Game artwork inventory failed read-back verification.")
            inventory_rows = game_artwork_inventory_filter_group(inventory_rows, group)

            requested_ids = (
                {str(item.get("id", "")).strip() for item in requested_targets}
                if requested_targets is not None else None
            )
            targets = []
            for row in inventory_rows:
                if requested_ids is not None and row["GameVaultItemID"] not in requested_ids:
                    continue
                source = row["Source"]
                category = (
                    "Amazon" if source == "Amazon"
                    else "GOG" if source in ("GOG", "GOG Offline Installer")
                    else "PC Mod" if source == "The Simpsons Hit and Run"
                    else "Xbox 360" if source == "Xbox 360"
                    else "Emulation"
                )
                targets.append({
                    "id": row["GameVaultItemID"],
                    "kind": "game",
                    "title": row["GameTitle"],
                    "category": category,
                    "system": row["Platform"] if source in ("ROMs", "Xbox 360") else "",
                    "folder_path": row["FolderPath"],
                    "source_path": row["FolderPath"],
                    "launch_action": row["LaunchAction"],
                    "provider": row["ArtworkProvider"],
                    "artwork_key": row["ArtworkIdentity"],
                })

            scanned = len(targets)
            target_breakdown = tgdb_game_target_breakdown(targets)
            scan_error_details = []
            processed = 0
            for index, item in enumerate(targets, 1):
                if self._artwork_stop_event.is_set():
                    break
                processed = index
                self.after(0, lambda i=index, n=scanned:
                    self.art_btn_games.configure(text=f"⏳ {group or 'Games'} {i}/{n}"))
                provider = item["provider"]
                provider_counts[provider] += 1

                if manual_artwork_is_selected(item):
                    game_artwork_inventory_update(
                        GAME_ARTWORK_INVENTORY_FILE, item["id"], "MANUAL"
                    )
                    continue
                rejected_artwork = manual_artwork_is_rejected(item)
                if provider == "GOG":
                    state, existing_provider, existing_record = pc_artwork_existing(item)
                    if state == "ERROR":
                        api_errors += 1
                        scan_error_details.append("Could not read existing PC artwork review manifest.")
                        continue
                    if state == "MANUAL" or (state == "PENDING" and not rejected_artwork and not manual_artwork_is_reset(item)):
                        game_artwork_inventory_update(
                            GAME_ARTWORK_INVENTORY_FILE, item["id"],
                            "MANUAL" if state == "MANUAL" else "PENDING"
                        )
                        continue
                    if state == "" and not rejected_artwork and not manual_artwork_is_reset(item) and tgdb_valid_image(HDD_ART / f"{item['id']}.jpg"):
                        # Preserve an existing valid poster without declaring it approved.
                        game_artwork_inventory_update(
                            GAME_ARTWORK_INVENTORY_FILE, item["id"], "EXISTING"
                        )
                        continue
                    if state == "APPROVED" and not rejected_artwork and not manual_artwork_is_reset(item):
                        cache_image = HDD_ART / f"{item['id']}.jpg"
                        if existing_provider == "TheGamesDB":
                            restored = fetch_thegamesdb_approved_cover(item, cache_image)
                        else:
                            candidate = provider_candidate_path("GOG", existing_record)
                            restored = tgdb_valid_image(cache_image) or (
                                candidate is not None and copy_artwork_to_cache(candidate, cache_image)
                            )
                        if not restored:
                            download_errors += 1
                        game_artwork_inventory_update(
                            GAME_ARTWORK_INVENTORY_FILE, item["id"], "APPROVED"
                        )
                        continue
                if provider == "TheGamesDB":
                    approved_record = None if rejected_artwork else tgdb_approved_record(item)
                    if approved_record is not None:
                        if not fetch_thegamesdb_approved_cover(item, HDD_ART / f"{item['id']}.jpg"):
                            download_errors += 1
                        game_artwork_inventory_update(
                            GAME_ARTWORK_INVENTORY_FILE, item["id"], "APPROVED",
                            [approved_record.get("TheGamesDBGameID", "")],
                        )
                        continue
                    review_ok, review_rows = tgdb_read_review_records()
                    if not rejected_artwork and review_ok and any(
                        str(row.get("GameVaultCategory", "")).strip().casefold()
                        == str(item.get("category", "")).strip().casefold()
                        and tgdb_normalize_title(row.get("GameVaultTitle", ""))
                        == tgdb_normalize_title(item.get("title", ""))
                        and str(row.get("PlatformID", "")).strip()
                        == str(tgdb_platform_id(item) or "")
                        and str(row.get("SelectionStatus", "")).strip().upper() in ("", "PENDING")
                        and tgdb_candidate_path(row) is not None
                        for row in review_rows
                    ):
                        game_artwork_inventory_update(GAME_ARTWORK_INVENTORY_FILE, item["id"], "PENDING")
                        continue
                    item_errors = []
                    status, found, saved, failed = tgdb_search_and_stage(item, item_errors)
                else:
                    approved_record = None if (rejected_artwork or manual_artwork_is_reset(item)) else provider_approved_record(provider, item)
                    if approved_record is not None:
                        cache_image = HDD_ART / f"{item['id']}.jpg"
                        approved_image = provider_candidate_path(provider, approved_record)
                        restored = tgdb_valid_image(cache_image) or (
                            approved_image is not None and copy_artwork_to_cache(approved_image, cache_image)
                        )
                        if not restored:
                            download_errors += 1
                        game_artwork_inventory_update(GAME_ARTWORK_INVENTORY_FILE, item["id"], "APPROVED")
                        continue
                    review_ok, review_rows = provider_read_review_records(provider)
                    if not rejected_artwork and not manual_artwork_is_reset(item) and review_ok and any(
                        str(row.get("GameVaultItemID", "")).strip() == item["id"]
                        and str(row.get("SelectionStatus", "")).strip().upper() in ("", "PENDING")
                        and provider_candidate_path(provider, row) is not None
                        for row in review_rows
                    ):
                        game_artwork_inventory_update(GAME_ARTWORK_INVENTORY_FILE, item["id"], "PENDING")
                        continue
                    if not artwork_provider_enabled(provider):
                        game_artwork_inventory_update(GAME_ARTWORK_INVENTORY_FILE, item["id"], "DISABLED")
                        continue
                    item_errors = []
                    status, found, saved = (
                        x360db_fetch_and_stage(item, item_errors)
                        if provider == "x360db"
                        else gog_fetch_and_stage(item, item_errors)
                        if provider == "GOG"
                        else libretro_fetch_and_stage(item, item_errors)
                    )
                    failed = 1 if status == "DOWNLOAD_ERROR" else 0
                    if provider == "GOG" and status == "EMPTY" and artwork_provider_enabled("TheGamesDB"):
                        # A confirmed GOG no-match is the only reason to try TheGamesDB.
                        # API errors and failed downloads must never trigger fallback.
                        provider_counts["TheGamesDB"] += 1
                        fallback_status, fallback_found, fallback_saved, fallback_failed = (
                            tgdb_search_and_stage(item, item_errors)
                        )
                        status, found, saved, failed = (
                            fallback_status, fallback_found, fallback_saved, fallback_failed
                        )

                scan_error_details.extend(item_errors)
                matched += found
                staged += saved
                download_errors += failed
                staged_ids = []
                if provider == "TheGamesDB":
                    read_ok, candidate_rows = tgdb_read_review_records()
                    if read_ok:
                        staged_ids = [
                            row.get("TheGamesDBGameID", "")
                            for row in candidate_rows
                            if str(row.get("GameVaultCategory", "")).strip().casefold()
                            == str(item.get("category", "")).strip().casefold()
                            and tgdb_normalize_title(row.get("GameVaultTitle", ""))
                            == tgdb_normalize_title(item.get("title", ""))
                            and str(row.get("PlatformID", "")).strip()
                            == str(tgdb_platform_id(item) or "")
                        ]
                inventory_status = (
                    "PENDING" if saved or status == "CANDIDATES"
                    else "NOT_FOUND" if status == "EMPTY"
                    else "ERROR"
                )
                game_artwork_inventory_update(
                    GAME_ARTWORK_INVENTORY_FILE, item["id"], inventory_status, staged_ids
                )
                if status == "EMPTY":
                    no_results += 1
                elif status in (
                    "API_ERROR", "TOKEN_MISSING", "TOKEN_ERROR", "TOKEN_INVALID",
                    "CDN_ERROR", "UNSUPPORTED", "UNSUPPORTED_PLATFORM", "MANIFEST_ERROR", "ERROR", "QUOTA_EXHAUSTED",
                ):
                    api_errors += 1
                self.set_status(
                    f"{provider} • {index}/{scanned}: {item['title']} • {saved} candidate image(s) staged"
                )

            breakdown_text = "\n".join(
                f"  {label}: {count}" for label, count in target_breakdown.items()
            ) or "  No game targets found"
            stopped_early = self._artwork_stop_event.is_set()
            summary_text = (
                (f"FETCH STOPPED BY USER after {processed}/{scanned} targets.\n\n" if stopped_early else "")
                + f"Fetch group: {group or 'All'}\nScan targets: {scanned}\n\n"
                f"By library / system:\n{breakdown_text}\n\n"
                f"Artwork results:\n"
                f"  Matched: {matched}\n"
                f"  Candidate images staged: {staged}\n"
                f"  No results: {no_results}\n"
                f"  Download errors: {download_errors}\n"
                f"  Provider / API / manifest errors: {api_errors}\n\n"
                f"Provider workload:\n"
                f"  TheGamesDB: {provider_counts['TheGamesDB']}\n"
                f"  Libretro: {provider_counts['Libretro']}\n"
                f"  x360db: {provider_counts['x360db']}\n"
                f"  GOG: {provider_counts['GOG']}\n\n"
                + ("Recent error details:\n" + "\n".join(f"  • {entry}" for entry in scan_error_details[:8]) + "\n\n" if scan_error_details else "")
                + "Review candidates before selecting."
            )
            self.set_status(
                f"{group or 'Game'} artwork fetch {'stopped' if stopped_early else 'complete'} — processed {processed}/{scanned} targets, {matched} matched, {staged} staged. See scan breakdown."
            )
            self.after(
                0,
                lambda summary=summary_text: messagebox.showinfo(
                    "Game Artwork Scan Summary", summary
                ),
            )
        except Exception as exc:
            self.set_status(f"Game artwork fetch stopped: {exc}")
        finally:
            self.after(0, lambda: self._set_artwork_job_buttons(False))
            self.after(0, self.refresh_review_artwork)
            self.after(0, self.schedule_redraw)
            deferred = getattr(self, "_deferred_new_game_artwork", [])
            self._deferred_new_game_artwork = []
            if deferred and not self._artwork_stop_event.is_set():
                self.after(
                    350,
                    lambda discovered=[dict(item) for item in deferred]:
                        self._auto_fetch_new_game_artwork(discovered),
                )


    def start_fetch_media_artwork(self):
        if self.art_job_active:
            return
        self._artwork_stop_event.clear()
        self.artwork_fetch_cancellable = True
        self._set_artwork_job_buttons(True, "TMDB")
        self.set_status(
            "Starting TMDB media-artwork scan • Movies and TV Shows only • Music is excluded"
        )
        threading.Thread(target=self._fetch_media_artwork_worker, daemon=True).start()

    def _fetch_media_artwork_worker(self):
        scanned = matched = staged = no_results = download_errors = 0
        api_errors = approval_errors = manifest_errors = other_errors = 0
        status_counts = {}
        error_details = []
        try:
            targets = tmdb_scan_movies_and_tv_targets()
            scanned = len(targets)
            processed = 0
            for index, item in enumerate(targets, 1):
                if self._artwork_stop_event.is_set():
                    break
                processed = index
                self.after(0, lambda i=index, n=scanned, title=item["title"]:
                    self.art_btn_media.configure(text=f"⏳ Media {i}/{n}"))
                if manual_artwork_is_selected(item):
                    status = "MANUAL"
                else:
                    status = tmdb_fetch_or_stage(item, HDD_ART / f"{item['id']}.jpg")
                status_counts[status] = status_counts.get(status, 0) + 1

                if status == "CANDIDATES":
                    after_ok, after_rows = tmdb_read_csv_records(TMDB_REVIEW_MANIFEST_FILE)
                    if not after_ok:
                        manifest_errors += 1
                        error_details.append({
                            "title": item.get("title", ""),
                            "media_type": item.get("media_type", ""),
                            "status": "MANIFEST_READ_ERROR",
                            "detail": "Could not read the TMDB candidate manifest after staging."
                        })
                    else:
                        identity = tmdb_artwork_identity(item)
                        rows = [
                            row for row in after_rows
                            if str(row.get("GameVaultItemID", "")) == identity
                            and str(row.get("MediaType", "")).upper() == item["media_type"]
                            and str(row.get("SelectionStatus", "")).upper() in ("", "PENDING")
                        ]
                        if rows:
                            matched += 1
                        for row in rows:
                            image_path = tmdb_approved_candidate_path(row)
                            if image_path:
                                staged += 1
                            else:
                                download_errors += 1
                                error_details.append({
                                    "title": item.get("title", ""),
                                    "media_type": item.get("media_type", ""),
                                    "status": "STAGED_IMAGE_MISSING",
                                    "detail": str(row.get("CandidateTitle", ""))
                                })
                elif status == "APPROVED":
                    matched += 1
                    staged += 1
                elif status == "EMPTY":
                    no_results += 1
                elif status.startswith("APPROVED_"):
                    approval_errors += 1
                    error_details.append({
                        "title": item.get("title", ""),
                        "media_type": item.get("media_type", ""),
                        "status": status,
                        "detail": "Previously selected artwork could not be restored or its approval state needs attention."
                    })
                elif status == "MANIFEST_ERROR":
                    manifest_errors += 1
                    error_details.append({
                        "title": item.get("title", ""),
                        "media_type": item.get("media_type", ""),
                        "status": status,
                        "detail": "TMDB candidate manifest could not be safely updated."
                    })
                else:
                    api_errors += 1
                    media_type = str(item.get("media_type", "")).upper()
                    tmdb_type = "tv" if media_type == "TV" else "movie"
                    search_title = (
                        tmdb_tv_search_title(item)
                        if media_type == "TV"
                        else str(item.get("title", "")).strip()
                    )
                    search_year = tmdb_extract_year(search_title)
                    search_identity = tmdb_cache_identity(
                        tmdb_type, search_title, search_year
                    )
                    status_file = (
                        TMDB_METADATA_DIR / "Search-Status"
                        / f"{search_identity}.json"
                    )
                    diagnostic = {
                        "title": item.get("title", ""),
                        "media_type": media_type,
                        "status": status,
                        "detail": "TMDB search/API or input status; see diagnostic fields.",
                    }
                    try:
                        if status_file.is_file():
                            saved_status = json.loads(
                                status_file.read_text(encoding="utf-8")
                            )
                            retry_after = float(saved_status.get("retry_after", 0))
                            diagnostic["error_type"] = saved_status.get(
                                "error_type", ""
                            )
                            diagnostic["error_message"] = saved_status.get(
                                "error_message", ""
                            )
                            if saved_status.get("http_status") is not None:
                                diagnostic["http_status"] = saved_status.get(
                                    "http_status"
                                )
                            if saved_status.get("recorded_at"):
                                diagnostic["recorded_at"] = saved_status.get(
                                    "recorded_at"
                                )
                            diagnostic["retry_after_epoch"] = retry_after
                            diagnostic["retry_in_seconds"] = max(
                                0, int(retry_after - time.time())
                            )
                            if status == "DEFERRED":
                                diagnostic["detail"] = (
                                    "Search postponed by the saved retry window; "
                                    "the original failure is shown in error fields."
                                )
                    except Exception as diagnostic_exc:
                        diagnostic["diagnostic_read_error"] = (
                            f"{type(diagnostic_exc).__name__}: "
                            f"{str(diagnostic_exc)[:200]}"
                        )
                    error_details.append(diagnostic)
                self.set_status(
                    f"TMDB • {index}/{scanned}: {item['title']} • status {status}"
                )

            stopped_early = self._artwork_stop_event.is_set()
            report = {
                "provider": "TMDB",
                "stopped_by_user": stopped_early,
                "processed": processed,
                "scanned": scanned,
                "matched": matched,
                "staged": staged,
                "no_results": no_results,
                "download_errors": download_errors,
                "api_errors": api_errors,
                "approval_errors": approval_errors,
                "manifest_errors": manifest_errors,
                "other_errors": other_errors,
                "status_counts": status_counts,
                "errors": error_details,
                "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            report_path = TMDB_METADATA_DIR / "Last-Artwork-Fetch-Report.json"
            report_saved = tmdb_write_json_atomic(report_path, report)
            error_summary = (
                f"API/search errors {api_errors}, approval errors {approval_errors}, "
                f"manifest errors {manifest_errors}, download errors {download_errors}"
            )
            self.set_status(
                f"Movies & TV artwork fetch {'stopped' if stopped_early else 'complete'} — processed {processed}/{scanned}, matched {matched}, "
                f"staged {staged}, no results {no_results}; {error_summary}. "
                f"Diagnostic report {'saved' if report_saved else 'FAILED'}: {report_path}"
            )
        except Exception as exc:
            self.set_status(f"Movies & TV artwork fetch stopped: {exc}")
        finally:
            self.after(0, lambda: self._set_artwork_job_buttons(False))
            self.after(0, self.refresh_review_artwork)
            self.after(0, self.schedule_redraw)

    def build_full_catalog(self) -> list[dict]:
        items = []

        gog_backup = HDD_GAMES / "GOG Offline Installer"
        if gog_backup.exists():
            for folder in sorted(gog_backup.iterdir()):
                if folder.is_dir() and not is_ignored_folder(folder):
                    setups = list(folder.glob("setup_*.exe"))
                    if setups:
                        title = folder.name.replace(" Offline Installer", "").strip()
                        gid = f"gog-install-{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')}"
                        items.append({
                            "id": gid,
                            "kind": "game",
                            "title": title,
                            "category": "GOG",
                            "mode": "install_host",
                            "installer_path": str(setups[0]),
                            "play_dir": str(HOST_GOG_INSTALL / title),
                            "folder_path": str(folder),
                            "size_gb": get_folder_size_gb(folder),
                        })

        gog_portable_dir = HDD_GAMES / "GOG"
        if gog_portable_dir.is_dir():
            for folder in sorted(gog_portable_dir.iterdir()):
                if folder.is_dir() and not is_ignored_folder(folder):
                    title = folder.name.strip()
                    gid = f"gog-portable-{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')}"
                    items.append({
                        "id": gid, "kind": "game", "title": title,
                        "category": "GOG", "mode": "direct_hdd",
                        "play_dir": str(folder), "folder_path": str(folder),
                        "size_gb": get_folder_size_gb(folder),
                    })

        amz_dir = HDD_GAMES / "Amazon Games" / "Library"
        if amz_dir.exists():
            for folder in sorted(amz_dir.iterdir()):
                if folder.is_dir() and not is_ignored_folder(folder):
                    title = folder.name.strip()
                    gid = f"amz-{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')}"
                    items.append({
                        "id": gid,
                        "kind": "game",
                        "title": title,
                        "category": "Amazon",
                        "mode": "direct_hdd",
                        "play_dir": str(folder),
                        "folder_path": str(folder),
                        "size_gb": get_folder_size_gb(folder),
                    })

        simpsons_dir = HDD_EMU / "The Simpsons Hit and Run"
        if not simpsons_dir.exists():
            simpsons_dir = HDD_GAMES / "The Simpsons Hit and Run"
        if simpsons_dir.exists():
            items.append({
                "id": "pc-simpsons-hit-and-run",
                "kind": "game",
                "title": "The Simpsons: Hit & Run",
                "category": "PC Mod",
                "mode": "direct_hdd",
                "play_dir": str(simpsons_dir),
                "folder_path": str(simpsons_dir),
                "custom_exe": "The Simpsons Hit and Run.lnk",
                "size_gb": get_folder_size_gb(simpsons_dir),
            })

        # The launcher catalogue and artwork queue share this single ROM discovery source.
        items.extend(scan_emulation_game_targets())

        movies_root = HDD_MEDIA / "Movies"
        if movies_root.exists():
            for lang_dir in sorted(movies_root.iterdir()):
                if lang_dir.is_dir() and not is_ignored_folder(lang_dir):
                    for movie_dir in sorted(lang_dir.iterdir()):
                        if movie_dir.is_dir() and not is_ignored_folder(movie_dir):
                            vids = [f for f in movie_dir.rglob("*") if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS]
                            if vids:
                                main_vid = max(vids, key=lambda f: f.stat().st_size)
                                items.append({
                                    "id": f"mov-{re.sub(r'[^a-z0-9]+', '-', movie_dir.name.lower()).strip('-')}",
                                    "kind": "media",
                                    "media_type": "MOVIES",
                                    "category": lang_dir.name,
                                    "title": movie_dir.name,
                                    "subtext": f"{lang_dir.name} • {round(main_vid.stat().st_size / (1024**3), 2)} GB",
                                    "target_path": str(main_vid),
                                    "folder_path": str(movie_dir),
                                    "fullscreen": True,
                                })

        tv_root = HDD_MEDIA / "TV Shows"
        if tv_root.exists():
            for show_dir in sorted(tv_root.iterdir()):
                if show_dir.is_dir() and not is_ignored_folder(show_dir):
                    seasons = [d for d in sorted(show_dir.iterdir()) if d.is_dir() and not is_ignored_folder(d)]
                    targets = seasons if seasons else [show_dir]
                    for t_dir in targets:
                        eps = [f for f in t_dir.rglob("*") if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS]
                        if eps:
                            label = f"{show_dir.name} — {t_dir.name}" if t_dir != show_dir else show_dir.name
                            items.append({
                                "id": f"tv-{re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')}",
                                "kind": "media",
                                "media_type": "TV",
                                "tv_show_title": show_dir.name,
                                "category": "TV Show",
                                "title": label,
                                "subtext": f"{len(eps)} Episodes",
                                "target_path": str(t_dir),
                                "folder_path": str(t_dir),
                                "fullscreen": True,
                            })

        # Music -> retain every audio file and read its embedded metadata.
        music_root = HDD_MEDIA / "Music"
        if music_root.exists():
            audio_files = [
                f for f in music_root.rglob("*")
                if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
            ]
            audio_files.sort(key=lambda f: f.stem.lower())

            for f in audio_files:
                rel_parts = f.relative_to(music_root).parts
                top_cat = rel_parts[0] if len(rel_parts) > 1 else "Music"
                parent_name = f.parent.name if f.parent != music_root else top_cat
                sub = f"{top_cat} ? {parent_name}" if parent_name != top_cat else f"{top_cat} ? Loose Track"

                metadata = read_music_metadata(f, music_root)
                digest = hashlib.md5(str(f).encode("utf-8")).hexdigest()[:12]

                search_text = " ".join((
                    metadata["title"],
                    metadata["artist"],
                    metadata["album"],
                    metadata["genre"],
                    sub,
                )).casefold()

                items.append({
                    "id": f"song-{digest}",
                    "kind": "media",
                    "media_type": "MUSIC",
                    "category": top_cat,
                    "title": metadata["title"],
                    "artist": metadata["artist"],
                    "album": metadata["album"],
                    "genre": metadata["genre"],
                    "search_text": search_text,
                    "subtext": f"{metadata['artist']} ? {metadata['album']}",
                    "target_path": str(f),
                    "folder_path": str(f.parent),
                    "fullscreen": False,
                })

        return items

    def build_music_groups(self) -> dict:
        tracks = [
            item for item in self.catalog
            if item.get("media_type") == "MUSIC"
        ]

        album_map = {}
        artist_map = {}
        genre_map = {}

        for track in tracks:
            artist = track.get("artist") or "Unknown Artist"
            album = track.get("album") or "Unknown Album"
            genre = track.get("genre") or "Unknown"

            album_key = (artist.casefold(), album.casefold())
            artist_key = artist.casefold()
            genre_key = genre.casefold()

            album_map.setdefault(album_key, {
                "artist": artist,
                "album": album,
                "tracks": [],
            })["tracks"].append(track)

            artist_map.setdefault(artist_key, {
                "artist": artist,
                "tracks": [],
            })["tracks"].append(track)

            genre_map.setdefault(genre_key, {
                "genre": genre,
                "tracks": [],
            })["tracks"].append(track)

        albums = []
        for group in album_map.values():
            representative = group["tracks"][0]
            digest = hashlib.md5(
                (group["artist"] + "|" + group["album"]).encode("utf-8")
            ).hexdigest()[:12]
            albums.append({
                "id": f"album-{digest}",
                "group_type": "album",
                "title": group["album"],
                "artist": group["artist"],
                "subtext": f"{group['artist']} ? {len(group['tracks'])} tracks",
                "tracks": group["tracks"],
                "target_path": representative["target_path"],
                "folder_path": representative["folder_path"],
            })

        artists = []
        for group in artist_map.values():
            representative = group["tracks"][0]
            digest = hashlib.md5(group["artist"].encode("utf-8")).hexdigest()[:12]
            artists.append({
                "id": f"artist-{digest}",
                "group_type": "artist",
                "title": group["artist"],
                "artist": group["artist"],
                "subtext": f"{len(group['tracks'])} tracks",
                "tracks": group["tracks"],
                "target_path": representative["target_path"],
                "folder_path": representative["folder_path"],
            })

        genres = []
        for group in genre_map.values():
            representative = group["tracks"][0]
            digest = hashlib.md5(group["genre"].encode("utf-8")).hexdigest()[:12]
            genres.append({
                "id": f"genre-{digest}",
                "group_type": "genre",
                "title": group["genre"],
                "subtext": f"{len(group['tracks'])} tracks",
                "tracks": group["tracks"],
                "target_path": representative["target_path"],
                "folder_path": representative["folder_path"],
            })

        albums.sort(key=lambda item: (item["artist"].casefold(), item["title"].casefold()))
        artists.sort(key=lambda item: item["title"].casefold())
        genres.sort(key=lambda item: item["title"].casefold())

        return {
            "albums": albums,
            "artists": artists,
            "genres": genres,
        }

    def is_ready_to_play(self, game: dict) -> bool:
        if game.get("mode") == "install_host":
            return False
        if game.get("category") == "GOG" and game.get("mode") == "direct_hdd":
            return bool(gog_game_executable(game, self.app_state))
        if game["mode"] in {"direct_hdd", "emu_hdd"}:
            return True
        install_dir = Path(game["play_dir"])
        return install_dir.exists() and any(install_dir.iterdir())

    def get_photo_image(self, item: dict, w: int, h: int) -> ImageTk.PhotoImage:
        cache_key = (item["id"], w, h)
        if cache_key not in self.photo_cache:
            if len(self.photo_cache) > 150:
                self.photo_cache.clear()
            pil_img = build_poster_image(item, w, h)
            self.photo_cache[cache_key] = ImageTk.PhotoImage(pil_img)
        return self.photo_cache[cache_key]

    def apply_filter_and_draw(self):
        filtered = []
        if self.active_filter == "MUSIC":
            if self.music_view == "songs":
                source_items = (
                    list(self.selected_music_group.get("tracks", []))
                    if self.selected_music_group
                    else [item for item in self.catalog if item.get("media_type") == "MUSIC"]
                )
            else:
                source_items = []
                for group in self.music_groups.get(self.music_view, []):
                    searchable = " ".join(
                        [group.get("title", ""), group.get("subtext", ""), group.get("artist", "")]
                        + [track.get("search_text", "") for track in group.get("tracks", [])]
                    ).casefold()
                    if self.search_query and self.search_query not in searchable:
                        continue
                    card = dict(group)
                    card.update({
                        "search_text": searchable,
                        "kind": "media",
                        "media_type": "MUSIC",
                        "category": "MUSIC",
                    })
                    source_items.append(card)

            for item in source_items:
                if self.search_query:
                    searchable = item.get("search_text", "") or (
                        item.get("title", "") + " " + item.get("subtext", "")
                    ).casefold()
                    if self.search_query not in searchable:
                        continue
                filtered.append(item)
        else:
            for item in self.catalog:
                if self.search_query:
                    q = self.search_query
                    searchable = item.get("search_text", "") or (
                        item["title"] + " " + item.get("subtext", "")
                    ).casefold()
                    if q not in searchable:
                        continue
                is_media = item["kind"] == "media"
                if self.active_filter in {"MOVIES", "TV"}:
                    if not is_media or item["media_type"] != self.active_filter:
                        continue
                else:
                    if is_media:
                        continue
                    if self.active_filter == "EMU" and not emulation_system_filter_matches(
                        item, self.emulation_system_filter
                    ):
                        continue
                    if self.active_filter == "X360" and not (
                        item.get("mode") == "emu_hdd" and item.get("system") == "Xbox 360"
                    ):
                        continue
                    if self.active_filter in {"GOG", "Amazon", "PC Mod"} and item["category"] != self.active_filter:
                        continue
                    if self.active_filter == "GOG":
                        expected_mode = "direct_hdd" if self.gog_view == "play" else "install_host"
                        if item.get("mode") != expected_mode:
                            continue
                filtered.append(item)

        self.filtered_items = filtered
        self.count_badge.configure(text=f"({len(filtered)})")
        self.schedule_redraw()

    def _draw_visible_tiles(self):
        self._redraw_pending = False
        self.canvas.delete("all")
        self.hitboxes.clear()
        self.artwork_hitboxes.clear()

        view_w = max(400, self.canvas.winfo_width())
        view_h = max(300, self.canvas.winfo_height())

        poster_w = self.tile_width
        # Square 1:1 album covers for Music, vertical 3:4 posters for Games/Movies/TV
        is_music_tab = (self.active_filter == "MUSIC")
        poster_h = poster_w if is_music_tab else int(poster_w * 1.38)
        card_w = poster_w + 14
        card_h = poster_h + 88
        gap_x = 16
        gap_y = 18

        cols = max(1, (view_w - gap_x) // (card_w + gap_x))
        total_items = len(self.filtered_items)
        total_rows = math.ceil(total_items / cols) if total_items else 1
        total_h = max(view_h, total_rows * (card_h + gap_y) + gap_y)

        self.canvas.configure(scrollregion=(0, 0, view_w, total_h))

        y_top = self.canvas.canvasy(0)
        y_bot = y_top + view_h

        first_row = max(0, int((y_top - gap_y) // (card_h + gap_y)))
        last_row = min(total_rows - 1, int((y_bot) // (card_h + gap_y)) + 1)

        for r in range(first_row, last_row + 1):
            for c in range(cols):
                idx = r * cols + c
                if idx >= total_items:
                    break
                item = self.filtered_items[idx]
                x = gap_x + c * (card_w + gap_x)
                y = gap_y + r * (card_h + gap_y)
                self._draw_single_card(item, x, y, card_w, card_h, poster_w, poster_h)

    def _draw_single_card(self, item: dict, x: int, y: int, card_w: int, card_h: int, poster_w: int, poster_h: int):
        is_media = item["kind"] == "media"
        is_music = item.get("media_type") == "MUSIC"
        is_music_group = is_music and bool(item.get("group_type"))
        self.canvas.create_rectangle(x, y, x + card_w, y + card_h, fill="#18181c", outline="#24242b", width=1)

        px = x + 7
        py = y + 7
        photo = self.get_photo_image(item, poster_w, poster_h)
        self.canvas.create_image(px, py, anchor="nw", image=photo)
        if not is_music:
            self.artwork_hitboxes.append((px, py, px + poster_w, py + poster_h, item))
        if is_music_group:
            self.hitboxes.append((px, py, px + poster_w, py + poster_h, "browse_group", item))
        elif is_music:
            self.hitboxes.append((px, py, px + poster_w, py + poster_h, "song", item))
        else:
            self.hitboxes.append((px, py, px + poster_w, py + poster_h, "primary", item))

        ty = py + poster_h + 7
        title = item["title"]
        max_chars = max(14, poster_w // 8)
        if len(title) > max_chars:
            title = title[:max_chars - 1].rstrip() + "…"
        self.canvas.create_text(
            px, ty, anchor="nw", text=title, fill="#f4f4f5", font=("Segoe UI", 10, "bold")
        )

        sy = ty + 19
        sub = item["subtext"] if is_media else f"{item['category']} • {item['size_gb']} GB"
        if len(sub) > max_chars + 4:
            sub = sub[:max_chars + 3].rstrip() + "…"
        self.canvas.create_text(
            px, sy, anchor="nw", text=sub, fill="#71717a", font=("Segoe UI", 8)
        )

        by = sy + 18
        bh = 25
        if is_media and is_music_group:
            self.canvas.create_rectangle(px, by, px + poster_w, by + bh, fill="#047857", outline="")
            self.canvas.create_text(
                px + poster_w // 2, by + bh // 2,
                text="Browse Tracks", fill="#ffffff", font=("Segoe UI", 9, "bold")
            )
            self.hitboxes.append((px, by, px + poster_w, by + bh, "browse_group", item))
        elif is_media and is_music:
            self.canvas.create_rectangle(px, by, px + poster_w, by + bh, fill="#27272a", outline="")
            self.canvas.create_text(
                px + poster_w // 2, by + bh // 2,
                text="Double-click to Play", fill="#d4d4d8", font=("Segoe UI", 9, "bold")
            )
            self.hitboxes.append((px, by, px + poster_w, by + bh, "song", item))
        elif is_media:
            bw = poster_w - 36
            self.canvas.create_rectangle(px, by, px + bw, by + bh, fill="#ea580c", outline="")
            self.canvas.create_text(px + bw // 2, by + bh // 2, text="▶ VLC", fill="#ffffff", font=("Segoe UI", 9, "bold"))
            self.hitboxes.append((px, by, px + bw, by + bh, "primary", item))

            fx = px + bw + 4
            self.canvas.create_rectangle(fx, by, px + poster_w, by + bh, fill="#27272a", outline="")
            self.canvas.create_text(fx + 16, by + bh // 2, text="📂", fill="#ffffff", font=("Segoe UI", 9))
            self.hitboxes.append((fx, by, px + poster_w, by + bh, "folder", item))
        else:
            ready = self.is_ready_to_play(item) if item.get("mode") != "install_host" else False
            mode = item["mode"]
            if mode == "install_host":
                self.canvas.create_rectangle(px, by, px + poster_w, by + bh, fill="#2563eb", outline="")
                self.canvas.create_text(
                    px + poster_w // 2, by + bh // 2, text="⬇ Run Installer",
                    fill="#ffffff", font=("Segoe UI", 9, "bold")
                )
                self.hitboxes.append((px, by, px + poster_w, by + bh, "run_installer", item))
            elif mode == "direct_hdd" and item.get("category") == "GOG" and not ready:
                self.canvas.create_rectangle(px, by, px + poster_w, by + bh, fill="#2563eb", outline="")
                self.canvas.create_text(px + poster_w // 2, by + bh // 2, text="Select Game EXE", fill="#ffffff", font=("Segoe UI", 9, "bold"))
                self.hitboxes.append((px, by, px + poster_w, by + bh, "select_gog_exe", item))
            elif mode in {"emu_hdd", "direct_hdd"}:
                btn_color = "#16a34a"
                self.canvas.create_rectangle(px, by, px + poster_w, by + bh, fill=btn_color, outline="")
                self.canvas.create_text(px + poster_w // 2, by + bh // 2, text="▶ Launch", fill="#ffffff", font=("Segoe UI", 9, "bold"))
                self.hitboxes.append((px, by, px + poster_w, by + bh, "primary", item))
            elif ready:
                bw = poster_w - 36
                self.canvas.create_rectangle(px, by, px + bw, by + bh, fill="#16a34a", outline="")
                self.canvas.create_text(px + bw // 2, by + bh // 2, text="▶ Launch", fill="#ffffff", font=("Segoe UI", 9, "bold"))
                self.hitboxes.append((px, by, px + bw, by + bh, "primary", item))

                ux = px + bw + 4
                self.canvas.create_rectangle(ux, by, px + poster_w, by + bh, fill="#3f3f46", outline="")
                self.canvas.create_text(ux + 16, by + bh // 2, text="🗑", fill="#ffffff", font=("Segoe UI", 9))
                self.hitboxes.append((ux, by, px + poster_w, by + bh, "uninstall", item))
            else:
                self.canvas.create_rectangle(px, by, px + poster_w, by + bh, fill="#2563eb", outline="")
                self.canvas.create_text(
                    px + poster_w // 2, by + bh // 2, text=f"⬇ Install ({HOST_BASE.drive})", fill="#ffffff", font=("Segoe UI", 9, "bold")
                )
                self.hitboxes.append((px, by, px + poster_w, by + bh, "primary", item))

        if is_music:
            card_action = "browse_group" if is_music_group else "song"
            self.hitboxes.append((x, y, x + card_w, y + card_h, card_action, item))


    def _on_canvas_right_click(self, event):
        if self.active_filter == "MUSIC":
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        for x1, y1, x2, y2, item in reversed(self.artwork_hitboxes):
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                menu = tk.Menu(self, tearoff=0)
                if item.get("mode") in ("direct_hdd", "emu_hdd", "install_host"):
                    kind = ("Installer EXE" if item.get("mode") == "install_host" else
                            "Game File" if item.get("system") == "Xbox 360" else
                            "ROM File" if item.get("mode") == "emu_hdd" else "Game EXE")
                    key = "executable" if item.get("mode") == "direct_hdd" else "launch_file"
                    current = self.app_state.get(item["id"], {}).get(key)
                    if not current:
                        current = str(item.get("installer_path") or item.get("rom_path") or item.get("custom_exe") or "(automatic)")
                    menu.add_command(label=f"{kind}: {current}", state="disabled")
                    menu.add_command(label="Change Game EXE..." if kind == "Game EXE" else f"Change {kind}...", command=lambda selected=dict(item): self.select_launch_file(selected))
                    menu.add_command(label="Reset Launch Path", command=lambda selected=dict(item): self.reset_launch_path(selected))
                    menu.add_separator()
                menu.add_command(
                    label="Change Artwork...",
                    command=lambda selected=dict(item): self._change_item_artwork(selected),
                )
                menu.add_command(
                    label="Remove Artwork",
                    command=lambda selected=dict(item): self._reset_item_artwork_display(selected),
                )
                menu.add_command(
                    label="Restore Previous Artwork",
                    command=lambda selected=dict(item): self._restore_item_artwork(selected),
                )
                menu.add_command(
                    label="Retry Artwork Fetch",
                    command=lambda selected=dict(item): self._retry_item_artwork(selected),
                )
                try:
                    menu.tk_popup(event.x_root, event.y_root)
                finally:
                    menu.grab_release()
                return

    def _change_item_artwork(self, item):
        if str(item.get("media_type", "")).upper() == "MUSIC":
            return
        selected = filedialog.askopenfilename(
            title=f"Choose artwork for {item.get('title', 'item')}",
            filetypes=[
                ("Image files", "*.jpg *.jpeg *.png *.webp"),
                ("All files", "*.*"),
            ],
        )
        if not selected:
            return
        if not manual_artwork_set(item, selected):
            messagebox.showerror(
                "Artwork Not Changed",
                "The selected file is not a supported, valid image, or GameVault could not save it.",
            )
            return
        self.photo_cache.clear()
        self.schedule_redraw()
        self.set_status(f"Manual artwork saved for '{item.get('title', 'item')}'.")

    def _mark_item_artwork_incorrect(self, item):
        if not manual_artwork_reject(item):
            messagebox.showerror(
                "Artwork Not Rejected",
                "GameVault could not safely record this artwork rejection.",
            )
            return
        self.photo_cache.clear()
        self.schedule_redraw()
        self.set_status(
            f"Artwork marked incorrect for '{item.get('title', 'item')}'. "
            "The original image file was preserved."
        )

    def _reset_item_artwork_display(self, item):
        if not manual_artwork_reset_display(item):
            messagebox.showerror(
                "Artwork Reset Failed",
                "GameVault could not save the artwork reset state.",
            )
            return
        self.photo_cache.clear()
        self.schedule_redraw()
        self.set_status(
            f"Artwork removed for '{item.get('title', 'item')}'. "
            "Run Fetch Cover Art to find and review the artwork again."
        )

    def _restore_item_artwork(self, item):
        if not manual_artwork_restore_previous(item):
            messagebox.showinfo(
                "No Previous Artwork",
                "There is no saved previous artwork available for this item.",
            )
            return
        self.photo_cache.clear()
        self.schedule_redraw()
        self.set_status(f"Previous artwork restored for '{item.get('title', 'item')}'.")

    def _retry_item_artwork(self, item):
        if self.art_job_active:
            messagebox.showwarning(
                "Artwork Fetch Running",
                "Wait for the current artwork fetch to finish before retrying one item.",
            )
            return
        if item.get("kind") == "game":
            targets = {
                str(target.get("id", "")): target
                for target in tgdb_scan_allowed_game_targets()
            }
            target = targets.get(str(item.get("id", "")))
            if target is None and item.get("category") == "GOG" and item.get("mode") == "direct_hdd":
                shared_id = "gog-install-" + re.sub(r"[^a-z0-9]+", "-", item["title"].lower()).strip("-")
                target = targets.get(shared_id)
            if target is None:
                messagebox.showwarning(
                    "Artwork Retry Unavailable",
                    "No supported artwork provider target was found for this game.",
                )
                return
            if not manual_artwork_reset_display(target):
                messagebox.showerror("Retry Not Started", "Could not reset artwork for a fresh review.")
                return
            self.start_fetch_game_artwork(targets=[target])
            return
        if not manual_artwork_reset_display(item):
            messagebox.showerror("Retry Not Started", "Could not reset artwork for a fresh review.")
            return
        if item.get("media_type") in ("MOVIES", "TV"):
            threading.Thread(
                target=self._retry_single_media_artwork_worker,
                args=(dict(item),),
                daemon=True,
            ).start()
            return
        messagebox.showwarning(
            "Artwork Retry Unavailable",
            "This item does not have an automatic artwork provider.",
        )

    def _retry_single_media_artwork_worker(self, item):
        self.art_job_active = True
        self._artwork_stop_event.clear()
        self._set_artwork_job_buttons(True, "TMDB")
        try:
            if manual_artwork_is_selected(item):
                status = "MANUAL"
            else:
                status = tmdb_fetch_or_stage(item, HDD_ART / f"{item['id']}.jpg")
            self.set_status(
                f"TMDB retry for '{item.get('title', 'item')}' finished with status {status}."
            )
        except Exception as exc:
            self.set_status(f"TMDB retry failed for '{item.get('title', 'item')}': {exc}")
        finally:
            self.art_job_active = False
            self.after(0, lambda: self._set_artwork_job_buttons(False))
            self.after(0, self.refresh_review_artwork)
            self.after(0, self.schedule_redraw)

    def _on_canvas_motion(self, event):
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        hovering = any(x1 <= cx <= x2 and y1 <= cy <= y2 for x1, y1, x2, y2, _, _ in self.hitboxes)
        self.canvas.configure(cursor="hand2" if hovering else "")

    def _on_canvas_click(self, event):
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        for x1, y1, x2, y2, action, item in self.hitboxes:
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                if action == "folder":
                    os.startfile(item["folder_path"])
                elif action == "uninstall":
                    self.uninstall_gog(item)
                elif action == "run_installer":
                    self.start_install_gog(item)
                elif action == "select_gog_exe":
                    self.select_gog_executable(item)
                elif action == "browse_group":
                    self.open_music_group(item)
                elif action == "song":
                    pass
                elif item["kind"] == "media":
                    self.play_in_vlc(item)
                elif item.get("mode") == "install_host":
                    self.start_install_gog(item)
                elif self.is_ready_to_play(item):
                    self.play_game(item)
                else:
                    self.start_install_gog(item)
                break

    def _on_canvas_double_click(self, event):
        if self.active_filter != "MUSIC":
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        for x1, y1, x2, y2, action, item in self.hitboxes:
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                if item.get("media_type") == "MUSIC" and not item.get("group_type"):
                    self.play_in_vlc(item)
                elif action == "browse_group":
                    self.open_music_group(item)
                break

    def restore_saves_to_host(self, title: str) -> int:
        # Temporarily disabled until every save route is verified.
        return 0
    def backup_saves_to_hdd(self, title: str) -> int:
        # Temporarily disabled until every save route is verified.
        return 0
    def _stop_gamevault_vlc(self):
        process = getattr(self, "vlc_process", None)

        if process is None:
            return

        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
        except Exception:
            pass
        finally:
            self.vlc_process = None

    def play_in_vlc(self, media: dict):
        target = media["target_path"]

        if VLC_EXE.is_file():
            try:
                self._stop_gamevault_vlc()

                args = [str(VLC_EXE), "--no-one-instance"]
                if media.get("fullscreen"):
                    args.append("--fullscreen")
                args.append(target)

                self.vlc_process = subprocess.Popen(
                    args,
                    cwd=str(VLC_EXE.parent),
                )

                self.set_status(f"Playing '{media['title']}' in Portable VLC")

            except Exception as exc:
                messagebox.showerror("Music Playback Failed", str(exc))
                self.set_status(f"Music playback failed: {exc}")
        else:
            os.startfile(target)


    def select_launch_file(self, game: dict):
        folder = portable_launch_folder(game)
        mode = game.get("mode")
        suffixes = ({".iso", ".xex"} if game.get("system") == "Xbox 360" else
                    set(ROM_EXTENSIONS) if mode == "emu_hdd" else {".exe"})
        if not folder.is_dir():
            messagebox.showerror("Folder Missing", str(folder))
            return
        chosen = filedialog.askopenfilename(
            title=f"Choose launch file for {game['title']}", initialdir=str(folder),
            filetypes=[("Supported files", " ".join("*" + ext for ext in sorted(suffixes)))])
        if not chosen:
            return
        try:
            path = Path(chosen).resolve()
            relative = path.relative_to(folder.resolve())
            path.relative_to(HDD_GAMES.resolve())
            if not path.is_file() or path.suffix.casefold() not in suffixes:
                raise ValueError("Unsupported launch file.")
            if mode == "install_host" and not path.name.casefold().startswith("setup_"):
                raise ValueError("GOG installers must be setup_*.exe.")
        except (ValueError, OSError) as exc:
            messagebox.showerror("Invalid Launch File", str(exc))
            return
        key = "executable" if mode == "direct_hdd" else "launch_file"
        previous = dict(self.app_state.get(game["id"], {}))
        previous[key] = str(relative)
        self.app_state[game["id"]] = previous
        self.save_app_state()
        self.set_status(f"Saved launch path for '{game['title']}': {relative}")
        self.schedule_redraw()

    def reset_launch_path(self, game: dict):
        key = "executable" if game.get("mode") == "direct_hdd" else "launch_file"
        previous = dict(self.app_state.get(game["id"], {}))
        previous.pop(key, None)
        if previous:
            self.app_state[game["id"]] = previous
        else:
            self.app_state.pop(game["id"], None)
        self.save_app_state()
        self.set_status(f"Reset launch path for '{game['title']}'.")
        self.schedule_redraw()

    def select_gog_executable(self, game: dict):
        if game.get("category") != "GOG" or game.get("mode") != "direct_hdd":
            return
        folder = Path(game["play_dir"])
        if not folder.is_dir():
            messagebox.showerror("Game Folder Missing", str(folder))
            return
        chosen = filedialog.askopenfilename(
            title=f"Select game executable for {game['title']}",
            initialdir=str(folder), filetypes=[("Executable files", "*.exe")])
        if not chosen:
            return
        try:
            relative = Path(chosen).resolve().relative_to(folder.resolve())
            if relative.suffix.casefold() != ".exe" or not Path(chosen).is_file():
                raise ValueError("Choose an existing .exe file.")
        except ValueError:
            messagebox.showerror("Invalid Game EXE", "Select an executable inside this game's folder on the external HDD.")
            return
        previous = dict(self.app_state.get(game["id"], {}))
        previous["executable"] = str(relative)
        self.app_state[game["id"]] = previous
        self.save_app_state()
        self.set_status(f"Saved game executable for '{game['title']}': {relative}")
        self.schedule_redraw()

    def start_install_gog(self, game: dict):
        """Open the original interactive GOG setup; do not manage destination."""
        if game.get("mode") != "install_host" or game.get("category") != "GOG":
            messagebox.showerror("Installer Unavailable", "This is not a GOG offline installer.")
            return
        folder = Path(str(game.get("folder_path", "")))
        installer = portable_launch_override(game, self.app_state, "launch_file", {".exe"}) or Path(str(game.get("installer_path", "")))
        try:
            # Re-resolve from the currently detected portable library folder.
            folder.resolve().relative_to((HDD_GAMES / "GOG Offline Installer").resolve())
            installer.resolve().relative_to(folder.resolve())
            if not installer.is_file() or not installer.name.lower().startswith("setup_") or installer.suffix.lower() != ".exe":
                raise FileNotFoundError(f"GOG setup executable missing: {installer}")
            subprocess.Popen([str(installer)], cwd=str(folder))
            self.set_status(f"Opened GOG offline installer for '{game['title']}'. Choose destination in setup.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Installer Launch Failed", str(exc))
            self.set_status(f"Could not open installer for '{game['title']}': {exc}")

    def play_game(self, game: dict):
        if game.get("mode") == "install_host":
            self.start_install_gog(game)
            return
        if game["mode"] == "emu_hdd":
            rom_path = portable_launch_override(game, self.app_state, "launch_file", {".iso", ".xex"} if game["system"] == "Xbox 360" else set(ROM_EXTENSIONS)) or Path(game["rom_path"])
            if game["system"] == "Xbox 360":
                xenia_exe = HDD_EMU / "Xbox 360" / "xenia_manager" / "Emulators" / "Xenia Canary" / "xenia_canary.exe"
                if not xenia_exe.is_file():
                    messagebox.showerror("Xenia Missing", f"Could not find Xenia Canary: {xenia_exe}")
                    return
                subprocess.Popen([str(xenia_exe), str(rom_path)], cwd=str(xenia_exe.parent))
            else:
                cfg = EMULATOR_MAP[game["system"]]
                emu_exe = HDD_EMU / cfg["emu"]
                if not emu_exe.exists():
                    messagebox.showerror("Emulator Missing", f"Could not find {emu_exe}")
                    return
                args = [str(rom_path) if a == "{rom}" else a for a in cfg["args"]]
                subprocess.Popen([str(emu_exe)] + args, cwd=str(emu_exe.parent))
            self.set_status(f"Launched {game['title']} ({game['system']}) directly from {HDD_ROOT}")
            return

        threading.Thread(target=self._launch_and_watch_worker, args=(game,), daemon=True).start()

    def _launch_and_watch_worker(self, game: dict):
        title = game["title"]
        play_dir = Path(game["play_dir"])
        try:
            if game.get("category") == "GOG" and game.get("mode") == "direct_hdd":
                relative = gog_game_executable(game, self.app_state)
                if not relative:
                    self.after(0, lambda: self.select_gog_executable(game))
                    return
                exe_path = (play_dir / relative).resolve()
                exe_path.relative_to(play_dir.resolve())
                if not exe_path.is_file():
                    raise FileNotFoundError(str(exe_path))
                launch_args, work_dir = [], exe_path.parent
                spec = None
            elif game.get("category") == "PC Mod":
                # Older versions saved the Simpsons shortcut as the launch file.
                # Migrate only that legacy shortcut; retain genuine manual EXE choices.
                saved = self.app_state.get(game["id"], {}).get("executable", "")
                if Path(saved).name.casefold() == "the simpsons hit and run.lnk":
                    previous = dict(self.app_state.get(game["id"], {}))
                    previous.pop("executable", None)
                    if previous:
                        self.app_state[game["id"]] = previous
                    else:
                        self.app_state.pop(game["id"], None)
                    self.save_app_state()
                direct = portable_launch_override(game, self.app_state, "executable", {".exe"}) or play_dir / "Lucas Simpsons Hit & Run Mod Launcher.exe"
                if not direct.is_file():
                    raise FileNotFoundError(f"Lucas Mod Launcher missing: {direct}")
                spec = (direct, ["-launch"], play_dir)
            else:
                manual = portable_launch_override(game, self.app_state, "executable", {".exe"})
                if manual:
                    args = ["PCStore=NoStore"] if game.get("category") == "Amazon" and game.get("title") == "Caravan SandWitch" else []
                    spec = (manual, args, play_dir if args else manual.parent)
                else:
                    spec = portable_game_launch_spec(game)
            if spec is not None:
                exe_path, launch_args, work_dir = spec
            elif not (game.get("category") == "GOG" and game.get("mode") == "direct_hdd"):
                saved_exe = self.app_state.get(game["id"], {}).get("executable")
                exe_rel = game.get("custom_exe") or saved_exe or guess_main_exe(play_dir)
                if not exe_rel:
                    raise FileNotFoundError(f"No executable found inside: {play_dir}")
                exe_path = play_dir / exe_rel
                if not exe_path.is_file():
                    exe_rel = guess_main_exe(play_dir)
                    if not exe_rel:
                        raise FileNotFoundError(f"No executable found inside: {play_dir}")
                    exe_path = play_dir / exe_rel
                # Never accept a persisted absolute path outside the selected game folder.
                exe_path.resolve().relative_to(play_dir.resolve())
                self.app_state[game["id"]] = {"executable": exe_rel}
                self.save_app_state()
                launch_args, work_dir = [], exe_path.parent

            restored = self.restore_saves_to_host(title)
            self.set_status(f"{'Restored HDD save & launching' if restored else 'Launching'} '{title}'...")
            if exe_path.suffix.lower() == ".lnk":
                target_exe, args, shortcut_dir = resolve_portable_lnk(exe_path, HDD_ROOT)
                if not target_exe or not Path(target_exe).is_file():
                    raise FileNotFoundError(f"Shortcut target missing: {exe_path}")
                Path(target_exe).resolve().relative_to(HDD_GAMES.resolve())
                proc = subprocess.Popen([str(target_exe)] + __import__("shlex").split(args, posix=False), cwd=shortcut_dir)
            else:
                proc = subprocess.Popen([str(exe_path)] + launch_args, cwd=str(work_dir))
        except (OSError, ValueError) as exc:
            self.set_status(f"Could not launch '{title}': {exc}")
            self.after(0, lambda error=str(exc): messagebox.showerror("Game Launch Failed", error))
            return

        if proc:
            self.active_sessions.add(title)
            self.set_status(f"Playing '{title}' (Auto-Save watcher active)...")
            proc.wait()
            time.sleep(1.0)
            self.active_sessions.discard(title)
            backed = self.backup_saves_to_hdd(title)
            self.set_status(f"'{title}' closed{' — synced saves to ' + str(HDD_ROOT) if backed else '.'}")

    def uninstall_gog(self, game: dict):
        install_dir = Path(game["play_dir"])
        if not messagebox.askyesno(
            "Confirm Uninstall",
            f"Run the registered uninstaller for '{game['title']}' at {install_dir}?\n"
            f"GameVault will not delete remaining files automatically.\n"
            f"(Saves & offline installer stay on {HDD_ROOT})"
        ):
            return

        # A failed or missing uninstaller must never trigger recursive deletion.
        uninstaller = install_dir / "unins000.exe"
        if not uninstaller.is_file():
            messagebox.showerror(
                "Uninstaller Not Found",
                f"No GOG uninstaller found at:\n{uninstaller}\n\n"
                "No files were removed and the game entry was retained."
            )
            self.set_status(f"Uninstall cancelled for '{game['title']}': uninstaller missing")
            return

        try:
            # Save synchronization is currently disabled; do not claim a backup.
            self.backup_saves_to_hdd(game["title"])
            result = subprocess.run(
                [str(uninstaller), "/VERYSILENT", "/NORESTART"],
                check=False,
            )
        except OSError as exc:
            messagebox.showerror("Uninstall Failed", str(exc))
            self.set_status(f"Uninstall failed for '{game['title']}'")
            return

        if result.returncode != 0:
            messagebox.showerror(
                "Uninstall Failed",
                f"The uninstaller exited with code {result.returncode}.\n"
                "GameVault did not delete any remaining files or clear the game entry."
            )
            self.set_status(f"Uninstall failed for '{game['title']}' (exit {result.returncode})")
            return

        if install_dir.exists():
            messagebox.showwarning(
                "Uninstaller Finished",
                f"The uninstaller completed, but the folder still exists:\n{install_dir}\n\n"
                "GameVault left its contents untouched. Check the folder manually."
            )
            self.set_status(f"Uninstaller finished for '{game['title']}'; folder remains")
            return

        self.app_state.pop(game["id"], None)
        self.save_app_state()
        self.set_status(f"Uninstalled '{game['title']}'")
        self.schedule_redraw()

    def set_status(self, text: str):
        self.after(0, lambda: self.status_label.configure(text=text))


if __name__ == "__main__":
    app = PortableStorefrontHub()
    app.mainloop()