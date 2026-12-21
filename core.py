"""Logika LoL Settings Keeper: pliki gry, profile, kopie zapasowe i integracja z Windows.

Moduł nie zależy od GUI. Wszystkie ścieżki są przekazywane jako argumenty,
dzięki czemu można go testować na folderze tymczasowym.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

ALL_FILES: tuple[str, ...] = ("game.cfg", "PersistedSettings.json", "input.ini")
DEFAULT_FILES: tuple[str, ...] = ("game.cfg", "PersistedSettings.json")
GAME_PROCESSES: tuple[str, ...] = ("LeagueClient.exe", "League of Legends.exe")

AUTOSTART_NAME = "LoLSettingsKeeper"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
PROFILE_META = "profile.json"


class KeeperError(Exception):
    """Błąd z komunikatem przeznaczonym dla użytkownika."""


# --- Wykrywanie folderu gry -------------------------------------------------


def is_game_dir(path: Path) -> bool:
    try:
        return (path / "Config").is_dir() or (path / "LeagueClient.exe").is_file()
    except OSError:
        return False


def normalize_game_dir(path: Path) -> Path | None:
    """Zwraca folder gry, także gdy użytkownik wskazał podfolder Config lub Game."""
    candidates = [path]
    if path.name.lower() in ("config", "game"):
        candidates.insert(0, path.parent)
    candidates.append(path / "League of Legends")
    return next((c for c in candidates if is_game_dir(c)), None)


def paths_from_installs_json(program_data: Path) -> list[Path]:
    """Ścieżki z RiotClientInstalls.json (klucze sekcji associated_client)."""
    file = program_data / "Riot Games" / "RiotClientInstalls.json"
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
        associated = data.get("associated_client", {})
        return [Path(key) for key in associated if "league of legends" in key.lower()]
    except (OSError, ValueError, AttributeError):
        return []


def paths_from_metadata(program_data: Path) -> list[Path]:
    """Ścieżki z plików product_settings.yaml, które tworzy Riot Client."""
    found: list[Path] = []
    metadata = program_data / "Riot Games" / "Metadata"
    for file in metadata.glob("league_of_legends.*/*.product_settings.yaml"):
        try:
            text = file.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        match = re.search(r'^product_install_full_path:\s*"?([^"\r\n]+)', text, re.MULTILINE)
        if match:
            found.append(Path(match.group(1).strip()))
    return found


def paths_from_registry() -> list[Path]:
    """InstallLocation z wpisów deinstalatora Riot (tylko Windows)."""
    if sys.platform != "win32":
        return []
    import winreg

    subkey = (
        r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
        r"\Riot Game league_of_legends.live"
    )
    found: list[Path] = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | view) as key:
                    value, _ = winreg.QueryValueEx(key, "InstallLocation")
                    found.append(Path(str(value)))
            except OSError:
                continue
    return found


def default_game_paths() -> list[Path]:
    return [Path(f"{drive}:/Riot Games/League of Legends") for drive in "CDE"]


def detect_game_dir(
    defaults: Sequence[Path] | None = None,
    program_data: Path | None = None,
    use_registry: bool = True,
) -> Path | None:
    program_data = program_data or Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
    candidates: list[Path] = list(default_game_paths() if defaults is None else defaults)
    candidates += paths_from_metadata(program_data)
    candidates += paths_from_installs_json(program_data)
    if use_registry:
        candidates += paths_from_registry()
    return next((c for c in candidates if is_game_dir(c)), None)


# --- Status i blokada plików ------------------------------------------------


@dataclass(frozen=True)
class FileStatus:
    name: str
    exists: bool
    locked: bool = False
    modified: datetime | None = None


@dataclass
class OpResult:
    done: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    permission_denied: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors


def is_locked(path: Path) -> bool:
    return not path.stat().st_mode & stat.S_IWRITE


def set_locked(path: Path, locked: bool) -> None:
    """Ustawia lub zdejmuje atrybut „tylko do odczytu”."""
    mode = stat.S_IMODE(path.stat().st_mode)
    if locked:
        mode &= ~(stat.S_IWRITE | stat.S_IWGRP | stat.S_IWOTH)
    else:
        mode |= stat.S_IWRITE
    os.chmod(path, mode)


def file_status(config_dir: Path, name: str) -> FileStatus:
    try:
        info = (config_dir / name).stat()
    except OSError:
        return FileStatus(name, exists=False)
    return FileStatus(
        name,
        exists=True,
        locked=not info.st_mode & stat.S_IWRITE,
        modified=datetime.fromtimestamp(info.st_mtime),
    )


def apply_lock(config_dir: Path, names: Iterable[str], locked: bool) -> OpResult:
    result = OpResult()
    for name in names:
        path = config_dir / name
        try:
            if not path.is_file():
                result.missing.append(name)
                continue
            set_locked(path, locked)
            result.done.append(name)
        except PermissionError as exc:
            result.permission_denied = True
            result.errors[name] = f"brak uprawnień ({exc.strerror})"
        except OSError as exc:
            result.errors[name] = str(exc.strerror or exc)
    return result


# --- Profile i kopie zapasowe -----------------------------------------------


@dataclass(frozen=True)
class Profile:
    name: str
    created: str
    files: tuple[str, ...]


_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}


def validate_profile_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise KeeperError("Nazwa profilu nie może być pusta.")
    if len(name) > 60:
        raise KeeperError("Nazwa profilu może mieć najwyżej 60 znaków.")
    if _INVALID_CHARS.search(name) or name.endswith(".") or name.startswith("."):
        raise KeeperError(
            'Nazwa nie może zawierać znaków < > : " / \\ | ? * '
            "ani zaczynać się lub kończyć kropką."
        )
    if name.split(".")[0].rstrip().upper() in _RESERVED:
        raise KeeperError(f"„{name}” to nazwa zastrzeżona przez Windows.")
    return name


def _timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")


def _copy_atomic(source: Path, target: Path) -> None:
    """Kopiuje zawartość przez plik tymczasowy, żeby cel nigdy nie był ucięty.

    Celowo nie przenosi atrybutów: kopie nie mogą dziedziczyć „tylko do odczytu”.
    """
    temp = target.with_name(target.name + ".tmp")
    try:
        shutil.copyfile(source, temp)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def backup_config(config_dir: Path, backups_dir: Path, names: Iterable[str] = ALL_FILES) -> Path | None:
    """Kopiuje istniejące pliki do backups/<timestamp>. None, gdy nie ma czego kopiować."""
    existing = [n for n in names if (config_dir / n).is_file()]
    if not existing:
        return None
    target = backups_dir / _timestamp()
    target.mkdir(parents=True, exist_ok=False)
    for name in existing:
        shutil.copyfile(config_dir / name, target / name)
    return target


def _read_profile(folder: Path) -> Profile | None:
    files = tuple(n for n in ALL_FILES if (folder / n).is_file())
    if not files:
        return None
    try:
        meta = json.loads((folder / PROFILE_META).read_text(encoding="utf-8"))
        created = str(meta["created"])
    except (OSError, ValueError, KeyError, TypeError):
        created = "?"
    return Profile(folder.name, created, files)


def list_profiles(profiles_dir: Path) -> list[Profile]:
    if not profiles_dir.is_dir():
        return []
    folders = (f for f in profiles_dir.iterdir() if f.is_dir() and not f.name.startswith("."))
    profiles = (_read_profile(f) for f in folders)
    return sorted((p for p in profiles if p), key=lambda p: p.name.lower())


def _existing_profile(profiles_dir: Path, name: str) -> Path:
    folder = profiles_dir / validate_profile_name(name)
    if not folder.is_dir():
        raise KeeperError(f"Profil „{name}” nie istnieje.")
    return folder


def _archive(folder: Path, backups_dir: Path) -> Path:
    """Przenosi folder profilu do backups zamiast go kasować."""
    target = backups_dir / "profiles" / f"{folder.name}_{_timestamp()}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(target))
    return target


def save_profile(
    name: str,
    config_dir: Path,
    profiles_dir: Path,
    backups_dir: Path,
    names: Iterable[str],
    overwrite: bool = False,
) -> Profile:
    name = validate_profile_name(name)
    existing = [n for n in names if (config_dir / n).is_file()]
    if not existing:
        raise KeeperError("W folderze Config nie ma żadnego z wybranych plików.")
    target = profiles_dir / name
    if target.exists() and not overwrite:
        raise KeeperError(f"Profil „{name}” już istnieje.")

    profiles_dir.mkdir(parents=True, exist_ok=True)
    staging = profiles_dir / f".nowy-{_timestamp()}"
    staging.mkdir()
    try:
        for file in existing:
            shutil.copyfile(config_dir / file, staging / file)
        created = datetime.now().strftime("%Y-%m-%d %H:%M")
        (staging / PROFILE_META).write_text(json.dumps({"created": created}), encoding="utf-8")
        if target.exists():
            _archive(target, backups_dir)
        staging.rename(target)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    return Profile(name, created, tuple(existing))


def restore_profile(
    name: str,
    config_dir: Path,
    profiles_dir: Path,
    backups_dir: Path,
    names: Iterable[str],
) -> tuple[OpResult, Path | None]:
    """Nadpisuje wybrane pliki w Config plikami z profilu.

    Najpierw robi kopię zapasową. Zablokowane pliki odblokowuje i blokuje ponownie.
    Po błędzie przywraca z kopii pliki, które zdążył już nadpisać.
    """
    folder = _existing_profile(profiles_dir, name)
    wanted = [n for n in names if (folder / n).is_file()]
    if not wanted:
        raise KeeperError("Profil nie zawiera żadnego z wybranych plików.")
    if not config_dir.is_dir():
        raise KeeperError(f"Nie znaleziono folderu: {config_dir}")

    backup = backup_config(config_dir, backups_dir)
    was_locked = {
        n: is_locked(config_dir / n) for n in wanted if (config_dir / n).is_file()
    }
    result = OpResult()
    try:
        for file in wanted:
            target = config_dir / file
            if target.is_file():
                set_locked(target, False)
            _copy_atomic(folder / file, target)
            result.done.append(file)
    except OSError as exc:
        result.permission_denied = isinstance(exc, PermissionError)
        result.errors[file] = str(exc.strerror or exc)
        _rollback(config_dir, backup, result)
    finally:
        for file, locked in was_locked.items():
            if locked:
                try:
                    set_locked(config_dir / file, True)
                except OSError as exc:
                    result.errors.setdefault(file, f"nie udało się ponownie zablokować: {exc}")
    return result, backup


def _rollback(config_dir: Path, backup: Path | None, result: OpResult) -> None:
    for file in list(result.done):
        source = backup / file if backup else None
        try:
            if source and source.is_file():
                _copy_atomic(source, config_dir / file)
                result.done.remove(file)
        except OSError as exc:
            result.errors[file] = f"nie udało się cofnąć zmiany: {exc.strerror or exc}"


def delete_profile(name: str, profiles_dir: Path, backups_dir: Path) -> Path:
    return _archive(_existing_profile(profiles_dir, name), backups_dir)


def rename_profile(old: str, new: str, profiles_dir: Path) -> str:
    source = _existing_profile(profiles_dir, old)
    new = validate_profile_name(new)
    if new == source.name:
        return new
    target = profiles_dir / new
    # Zmiana samej wielkości liter: na Windows cel „istnieje”, bo to ten sam folder.
    if target.exists() and new.lower() != source.name.lower():
        raise KeeperError(f"Profil „{new}” już istnieje.")
    source.rename(target)
    return new


# --- Procesy, autostart, uprawnienia ----------------------------------------


def _tasklist() -> str:
    if sys.platform != "win32":
        return ""
    return subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=False,
    ).stdout


def running_game_processes(lister: Callable[[], str] = _tasklist) -> list[str]:
    try:
        output = lister()
    except (OSError, subprocess.SubprocessError):
        return []
    running = {row[0].lower() for row in csv.reader(output.splitlines()) if row}
    return [name for name in GAME_PROCESSES if name.lower() in running]


def autostart_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    script = Path(__file__).with_name("main.py")
    return f'"{pythonw}" "{script}" --minimized'


def set_autostart(enabled: bool) -> None:
    if sys.platform != "win32":
        raise KeeperError("Autostart działa tylko w systemie Windows.")
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, AUTOSTART_NAME)
            except FileNotFoundError:
                pass


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def relaunch_as_admin() -> bool:
    """Uruchamia nową instancję z UAC. False, gdy użytkownik odmówił."""
    if sys.platform != "win32":
        return False
    import ctypes

    args = sys.argv[1:] if getattr(sys, "frozen", False) else [str(Path(sys.argv[0]).resolve()), *sys.argv[1:]]
    params = subprocess.list2cmdline([a for a in args if a != "--minimized"])
    code = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    return int(code) > 32


# --- Log --------------------------------------------------------------------


class ActionLog:
    """Ostatnie wpisy w pamięci (dla okna) i pełna historia w pliku."""

    def __init__(self, file: Path, limit: int = 50) -> None:
        self.file = file
        self._entries: deque[str] = deque(maxlen=limit)
        self._lock = threading.Lock()

    def add(self, message: str) -> str:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}"
        with self._lock:
            self._entries.append(line)
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                with self.file.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError:
                pass  # brak log.txt nie może przerwać operacji na plikach gry
        return line

    def entries(self) -> list[str]:
        with self._lock:
            return list(self._entries)


def describe(result: OpResult, verb: str) -> str:
    parts: list[str] = []
    if result.done:
        parts.append(f"{verb}: {', '.join(result.done)}")
    if result.missing:
        parts.append(f"brak plików: {', '.join(result.missing)}")
    errors: Mapping[str, str] = result.errors
    parts += [f"błąd {name}: {text}" for name, text in errors.items()]
    return "; ".join(parts) or "Nic do zrobienia."
