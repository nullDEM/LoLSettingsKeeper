from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

import core
from config import AppSettings, load_settings, save_settings


@pytest.fixture
def dirs(tmp_path: Path) -> Iterator[tuple[Path, Path, Path]]:
    config = tmp_path / "League of Legends" / "Config"
    config.mkdir(parents=True)
    for name in core.ALL_FILES:
        (config / name).write_text(f"oryginal {name}", encoding="utf-8")
    yield config, tmp_path / "profiles", tmp_path / "backups"
    # Windows nie usunie folderu tymczasowego z plikami tylko do odczytu.
    core.apply_lock(config, core.ALL_FILES, False)


def read(folder: Path, name: str) -> str:
    return (folder / name).read_text(encoding="utf-8")


def test_lock_and_unlock(dirs: tuple[Path, Path, Path]) -> None:
    config, _, _ = dirs
    result = core.apply_lock(config, core.DEFAULT_FILES, True)
    assert result.ok and result.done == list(core.DEFAULT_FILES)
    assert core.file_status(config, "game.cfg").locked
    assert not core.file_status(config, "input.ini").locked

    core.apply_lock(config, core.DEFAULT_FILES, False)
    assert not core.file_status(config, "game.cfg").locked


def test_missing_file_is_reported(tmp_path: Path) -> None:
    result = core.apply_lock(tmp_path, ["game.cfg"], True)
    assert result.missing == ["game.cfg"] and not result.done
    assert not core.file_status(tmp_path, "game.cfg").exists


def test_permission_error(dirs: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    def deny(*_args: object) -> None:
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(core.os, "chmod", deny)
    result = core.apply_lock(dirs[0], ["game.cfg"], True)
    assert result.permission_denied and "game.cfg" in result.errors
    monkeypatch.undo()


def test_backup(dirs: tuple[Path, Path, Path]) -> None:
    config, _, backups = dirs
    core.apply_lock(config, ["game.cfg"], True)
    backup = core.backup_config(config, backups)
    assert backup is not None
    assert read(backup, "game.cfg") == "oryginal game.cfg"
    assert not core.is_locked(backup / "game.cfg")  # kopia nie dziedziczy atrybutu


def test_save_and_restore_profile_keeps_lock(dirs: tuple[Path, Path, Path]) -> None:
    config, profiles, backups = dirs
    core.apply_lock(config, ["game.cfg"], True)
    core.save_profile("Główne", config, profiles, backups, core.DEFAULT_FILES)
    [profile] = core.list_profiles(profiles)
    assert profile.name == "Główne" and profile.files == core.DEFAULT_FILES
    assert not core.is_locked(profiles / "Główne" / "game.cfg")

    core.apply_lock(config, core.DEFAULT_FILES, False)
    for name in core.ALL_FILES:
        (config / name).write_text("inne konto", encoding="utf-8")
    core.apply_lock(config, ["game.cfg"], True)

    result, backup = core.restore_profile("Główne", config, profiles, backups, core.DEFAULT_FILES)
    assert result.ok and backup is not None
    assert read(config, "game.cfg") == "oryginal game.cfg"
    assert read(config, "PersistedSettings.json") == "oryginal PersistedSettings.json"
    assert read(config, "input.ini") == "inne konto"  # niewybrany, nietknięty
    assert read(backup, "game.cfg") == "inne konto"
    assert core.is_locked(config / "game.cfg")
    assert not core.is_locked(config / "PersistedSettings.json")


def test_failed_restore_rolls_back(
    dirs: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    config, profiles, backups = dirs
    core.save_profile("A", config, profiles, backups, core.DEFAULT_FILES)
    for name in core.DEFAULT_FILES:
        (config / name).write_text("nowe", encoding="utf-8")
    core.apply_lock(config, core.DEFAULT_FILES, True)
    real_copy = shutil.copyfile

    def failing(source: Path, target: Path) -> object:
        if source == profiles / "A" / "PersistedSettings.json":
            raise OSError(28, "No space left")
        return real_copy(source, target)

    monkeypatch.setattr(core.shutil, "copyfile", failing)
    result, _ = core.restore_profile("A", config, profiles, backups, core.DEFAULT_FILES)
    assert not result.ok and not result.done
    for name in core.DEFAULT_FILES:
        assert read(config, name) == "nowe"
        assert core.is_locked(config / name)


def test_overwrite_rename_delete_keep_backups(dirs: tuple[Path, Path, Path]) -> None:
    config, profiles, backups = dirs
    core.save_profile("A", config, profiles, backups, ["game.cfg"])
    with pytest.raises(core.KeeperError):
        core.save_profile("A", config, profiles, backups, ["game.cfg"])
    core.save_profile("A", config, profiles, backups, ["game.cfg"], overwrite=True)
    assert len(list((backups / "profiles").iterdir())) == 1

    core.rename_profile("A", "B", profiles)
    assert [p.name for p in core.list_profiles(profiles)] == ["B"]
    archived = core.delete_profile("B", profiles, backups)
    assert core.list_profiles(profiles) == []
    assert (archived / "game.cfg").is_file()


@pytest.mark.parametrize("name", ["", "  ", "..", "a/b", "a\\b", "CON", "nul.txt", "x.", "x" * 61])
def test_invalid_profile_names(name: str) -> None:
    with pytest.raises(core.KeeperError):
        core.validate_profile_name(name)


def test_detect_game_dir_from_riot_files(tmp_path: Path) -> None:
    game = tmp_path / "Gry" / "League of Legends"
    (game / "Config").mkdir(parents=True)
    riot = tmp_path / "Riot Games"
    riot.mkdir()
    (riot / "RiotClientInstalls.json").write_text(
        json.dumps({"associated_client": {game.as_posix() + "/": "x.exe"}}), encoding="utf-8"
    )
    assert core.detect_game_dir([], tmp_path, use_registry=False) == game

    (riot / "RiotClientInstalls.json").unlink()
    meta = riot / "Metadata" / "league_of_legends.live"
    meta.mkdir(parents=True)
    (meta / "league_of_legends.live.product_settings.yaml").write_text(
        f'product_install_full_path: "{game.as_posix()}"\n', encoding="utf-8"
    )
    assert core.detect_game_dir([], tmp_path, use_registry=False) == game
    assert core.normalize_game_dir(game / "Config") == game


def test_process_detection() -> None:
    output = '"explorer.exe","1","Console","1","1 K"\n"League of Legends.exe","2","Console","1","9 K"\n'
    assert core.running_game_processes(lambda: output) == ["League of Legends.exe"]
    assert core.running_game_processes(lambda: "") == []


def test_settings_roundtrip_and_corruption(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    save_settings(file, AppSettings(game_dir="C:/x", lock_on_start=True))
    assert load_settings(file).lock_on_start
    file.write_text("{zepsute", encoding="utf-8")
    assert load_settings(file) == AppSettings()


def test_log_keeps_last_entries(tmp_path: Path) -> None:
    log = core.ActionLog(tmp_path / "log.txt", limit=50)
    for index in range(60):
        log.add(str(index))
    assert len(log.entries()) == 50
    assert len((tmp_path / "log.txt").read_text(encoding="utf-8").splitlines()) == 60
