"""Ustawienia aplikacji zapisywane w %APPDATA%\\LoLSettingsKeeper\\settings.json."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from core import ALL_FILES, DEFAULT_FILES

APP_DIR_NAME = "LoLSettingsKeeper"


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    return root / APP_DIR_NAME


@dataclass
class AppSettings:
    game_dir: str | None = None
    selected_files: list[str] = field(default_factory=lambda: list(DEFAULT_FILES))
    lock_on_start: bool = False
    autostart: bool = False
    close_to_tray: bool = True


def load_settings(file: Path) -> AppSettings:
    """Uszkodzony lub brakujący plik albo błędne pole oznacza wartość domyślną."""
    settings = AppSettings()
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    if not isinstance(data, dict):
        return settings
    if isinstance(data.get("game_dir"), str):
        settings.game_dir = data["game_dir"]
    if isinstance(data.get("selected_files"), list):
        settings.selected_files = [n for n in ALL_FILES if n in data["selected_files"]]
    for key in ("lock_on_start", "autostart", "close_to_tray"):
        if isinstance(data.get(key), bool):
            setattr(settings, key, data[key])
    return settings


def save_settings(file: Path, settings: AppSettings) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = file.with_name(file.name + ".tmp")
    temp.write_text(json.dumps(asdict(settings), indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, file)
