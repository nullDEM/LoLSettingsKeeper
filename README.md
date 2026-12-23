<div align="center">

# 🔒 LoL Settings Keeper

**One set of League of Legends settings on every Riot account.**
Keybinds, interface and video options stay the same after you switch accounts.

[🇵🇱 Polska wersja](README.pl.md) · [⬇️ Download](https://github.com/nullDEM/LoLSettingsKeeper/releases/latest) · [Report a bug](https://github.com/nullDEM/LoLSettingsKeeper/issues)

![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![GUI](https://img.shields.io/badge/GUI-customtkinter-c8aa6e)
![License](https://img.shields.io/badge/license-MIT-green)
![Offline](https://img.shields.io/badge/internet-not%20needed-lightgrey)

<img src="docs/screenshots/main.png" alt="LoL Settings Keeper main window" width="360">

</div>

---

## Why?

League of Legends keeps your settings in `game.cfg`, `PersistedSettings.json` and `input.ini`. When you log in to another account, the game can overwrite them, and your keybinds and video options are back to defaults.

**LoL Settings Keeper** sets the read-only attribute on those files so the game cannot change them. It does this safely, with profiles and automatic backups.

> The app interface is currently in **Polish**.

## Features

| | |
|---|---|
| 🔍 **Game detection** | Default install paths, Riot Client files in `ProgramData` and the registry. If all fail, pick the folder yourself. |
| 🚦 **File status** | 🟢 locked · 🟠 unlocked · 🔴 missing, with the last modified date. |
| 🔐 **Lock / Unlock** | One click, for the files you tick. |
| 💾 **Profiles** | Save, restore, rename and delete. Restoring unlocks, overwrites and re-locks the files for you. |
| 🛟 **Backups** | A backup of `Config` before every restore. Deleted or overwritten profiles go to `backups`, never straight to the void. |
| ⚠️ **Safety checks** | Warns when `LeagueClient.exe` or `League of Legends.exe` is running. On a permission error it offers to restart as administrator. |
| 🧰 **System tray** | Menu: Lock, Unlock, Open, Quit. Closing the window can minimise to the tray. |
| 🚀 **Autostart** | Optional lock on app start and start with Windows (both off by default). |
| 📜 **Log** | Last 50 actions in the window, full history in `log.txt`. |

## Screenshots

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/unlocked.png" width="300"><br><sub>Unprotected: files are unlocked</sub></td>
    <td align="center"><img src="docs/screenshots/settings.png" width="300"><br><sub>Settings</sub></td>
    <td align="center"><img src="docs/screenshots/log.png" width="300"><br><sub>Action log</sub></td>
  </tr>
</table>

## Quick start

1. Log in to the account whose settings you want to keep, set everything up, then **close the game and the client**.
2. Start the app. If it cannot find the game, click **Wskaż folder** (Choose folder).
3. Click **Zapisz bieżące ustawienia jako profil** (Save current settings as a profile). Recommended.
4. Click **Zablokuj ustawienia** (Lock settings).
5. Switch accounts freely. 🎉

> **Changing settings later:** click **Odblokuj ustawienia** (Unlock settings), change them in game, close the game and lock again. While the files are locked, changes made in game are not saved.

`input.ini` is unticked by default because not every install has it. Tick it if you also want to protect keybinds stored there.

## Install

### Option A: download the `.exe`

Get `LoLSettingsKeeper.exe` from the [latest release](https://github.com/nullDEM/LoLSettingsKeeper/releases/latest) and run it. No installer is needed. The file is unsigned, so SmartScreen may warn you ("More info", then "Run anyway"). A SHA-256 checksum is attached to each release.

### Option B: run from source

Requires Python 3.11+ from [python.org](https://www.python.org/downloads/) (it includes Tk).

```bat
git clone https://github.com/nullDEM/LoLSettingsKeeper.git
cd LoLSettingsKeeper
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

### Build the `.exe` yourself

```bat
build.bat
```

It creates `.venv`, installs dependencies, runs the tests and builds `dist\LoLSettingsKeeper.exe` with PyInstaller (`--onefile --noconsole`). Windows only. Pushing a `v*` tag builds and publishes a release through GitHub Actions.

### Tests

```bat
python -m pytest -q
```

## Where is my data?

Everything lives in `%APPDATA%\LoLSettingsKeeper\`:

```
LoLSettingsKeeper/
├── settings.json      app options
├── log.txt            action history
├── profiles/<name>/   saved profiles
└── backups/
    ├── <date>/        Config copies made before each restore
    └── profiles/      deleted and overwritten profiles
```

The app never deletes backups on its own.

## Project layout

| File | Role |
|---|---|
| `main.py` | window, tray, dialogs, worker thread |
| `core.py` | file logic, profiles, backups, processes, autostart (no GUI code) |
| `config.py` | app settings in `%APPDATA%` |
| `tests/` | unit tests for `core.py` on a temporary folder |
| `build.bat` | install, test and build the `.exe` |

## Good to know

- The PyInstaller `.exe` is not code-signed, so SmartScreen or an antivirus may flag it.
- If you move the `.exe`, switch autostart off and on again, because the registry entry keeps the old path.
- A game update can change the files or their format. If something goes wrong, unlock the files and start the game.
- The app works offline and does not touch the game process. It only changes attributes and contents of configuration files.

## License

[MIT](LICENSE) © nullDEM

*Not affiliated with Riot Games. League of Legends is a trademark of Riot Games, Inc.*
