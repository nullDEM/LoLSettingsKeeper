<div align="center">

# 🔒 LoL Settings Keeper

**Jedne ustawienia League of Legends na każdym koncie Riot.**
Klawisze, interfejs i wideo zostają takie same po przelogowaniu.

[🇬🇧 English version](README.md) · [⬇️ Pobierz](https://github.com/nullDEM/LoLSettingsKeeper/releases/latest) · [Zgłoś błąd](https://github.com/nullDEM/LoLSettingsKeeper/issues)

![Platforma](https://img.shields.io/badge/platforma-Windows%2010%20%7C%2011-0078D6?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![GUI](https://img.shields.io/badge/GUI-customtkinter-c8aa6e)
![Licencja](https://img.shields.io/badge/licencja-MIT-green)
![Offline](https://img.shields.io/badge/internet-niepotrzebny-lightgrey)

<img src="docs/screenshots/main.png" alt="Główne okno LoL Settings Keeper" width="360">

</div>

---

## Po co to jest?

Gra zapisuje ustawienia (`game.cfg`, `PersistedSettings.json`, `input.ini`) i przy logowaniu na inne konto potrafi je nadpisać. Efekt: skróty klawiszowe i grafika wracają do domyślnych.

**LoL Settings Keeper** ustawia na tych plikach atrybut „tylko do odczytu”, więc gra nie ma jak ich zmienić. Robi to wygodnie i bezpiecznie, z profilami i kopiami zapasowymi.

## Funkcje

| | |
|---|---|
| 🔍 **Autowykrywanie gry** | Domyślne ścieżki, pliki Riot Client w `ProgramData` i rejestr. Gdy się nie uda, wskazujesz folder ręcznie. |
| 🚦 **Status plików** | 🟢 zablokowany · 🟠 odblokowany · 🔴 brak pliku, z datą modyfikacji. |
| 🔐 **Zablokuj / Odblokuj** | Jednym kliknięciem, dla wybranych plików. |
| 💾 **Profile ustawień** | Zapisz, przywróć, zmień nazwę, usuń. Przywracanie samo odblokowuje i ponownie blokuje pliki. |
| 🛟 **Kopie zapasowe** | Backup `Config` przed każdym przywróceniem. Usunięty lub nadpisany profil trafia do `backups`. |
| ⚠️ **Ochrona przed błędami** | Ostrzega, gdy działa `LeagueClient.exe` lub `League of Legends.exe`. Przy braku uprawnień proponuje start jako administrator. |
| 🧰 **Zasobnik systemowy** | Menu: Zablokuj, Odblokuj, Otwórz, Zamknij. Zamknięcie okna chowa aplikację do zasobnika. |
| 🚀 **Autostart** | Opcjonalna blokada przy starcie aplikacji i start razem z Windows (domyślnie wyłączone). |
| 📜 **Log** | Ostatnie 50 akcji w oknie, pełna historia w `log.txt`. |

## Zrzuty ekranu

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/unlocked.png" width="300"><br><sub>Niezabezpieczone: pliki odblokowane</sub></td>
    <td align="center"><img src="docs/screenshots/settings.png" width="300"><br><sub>Ustawienia</sub></td>
    <td align="center"><img src="docs/screenshots/log.png" width="300"><br><sub>Log akcji</sub></td>
  </tr>
</table>

## Szybki start

1. Zaloguj się w grze na konto, którego ustawienia chcesz zachować, ustaw wszystko i **zamknij grę oraz klienta**.
2. Uruchom aplikację. Jeśli nie znajdzie gry, kliknij **Wskaż folder**.
3. Kliknij **Zapisz bieżące ustawienia jako profil** (zalecane).
4. Kliknij **Zablokuj ustawienia**.
5. Przelogowuj się swobodnie. 🎉

> **Zmiana ustawień:** kliknij **Odblokuj ustawienia**, zmień je w grze, zamknij grę i zablokuj ponownie. Przy zablokowanych plikach zmiany zrobione w grze nie zostaną zapisane.

`input.ini` jest domyślnie odznaczony, bo nie każda instalacja go ma. Zaznacz go, jeśli chcesz chronić też skróty zapisane w tym pliku.

## Instalacja

### Opcja A: gotowy `.exe`

Pobierz `LoLSettingsKeeper.exe` z [najnowszego wydania](https://github.com/nullDEM/LoLSettingsKeeper/releases/latest) i uruchom. Instalator nie jest potrzebny. Plik nie jest podpisany, więc SmartScreen może pokazać ostrzeżenie („Więcej informacji” → „Uruchom mimo to”). Do każdego wydania dołączona jest suma SHA-256.

### Opcja B: ze źródeł

Wymagany jest Python 3.11+ z [python.org](https://www.python.org/downloads/) (zawiera Tk).

```bat
git clone https://github.com/nullDEM/LoLSettingsKeeper.git
cd LoLSettingsKeeper
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

### Budowanie własnego `.exe`

```bat
build.bat
```

Skrypt tworzy `.venv`, instaluje zależności, uruchamia testy i buduje `dist\LoLSettingsKeeper.exe` (PyInstaller, `--onefile --noconsole`). Działa tylko na Windows. Wypchnięcie tagu `v*` buduje i publikuje wydanie przez GitHub Actions.

### Testy

```bat
python -m pytest -q
```

## Gdzie są moje dane?

Wszystko leży w `%APPDATA%\LoLSettingsKeeper\`:

```
LoLSettingsKeeper/
├── settings.json      opcje aplikacji
├── log.txt            historia akcji
├── profiles/<nazwa>/  zapisane profile
└── backups/
    ├── <data>/        kopie Config sprzed każdego przywrócenia
    └── profiles/      usunięte i nadpisane profile
```

Aplikacja nie kasuje kopii zapasowych sama.

## Struktura projektu

| Plik | Rola |
|---|---|
| `main.py` | okno, zasobnik, dialogi, wątek roboczy |
| `core.py` | logika plików, profile, backupy, procesy, autostart (bez GUI) |
| `config.py` | ustawienia aplikacji w `%APPDATA%` |
| `tests/` | testy jednostkowe `core.py` na folderze tymczasowym |
| `build.bat` | instalacja, testy i budowa `.exe` |

## Dobrze wiedzieć

- Plik `.exe` z PyInstallera nie jest podpisany, więc SmartScreen lub antywirus mogą go oznaczyć.
- Po przeniesieniu `.exe` w inne miejsce wyłącz i włącz autostart, bo wpis w rejestrze trzyma starą ścieżkę.
- Aktualizacja gry może zmienić pliki lub format ustawień. W razie problemów odblokuj pliki i uruchom grę.
- Aplikacja działa lokalnie, nie łączy się z internetem i nie ingeruje w proces gry. Zmienia tylko atrybuty i zawartość plików konfiguracyjnych.

## Licencja

[MIT](LICENSE) © nullDEM

*Projekt nie jest powiązany z Riot Games. League of Legends jest znakiem towarowym Riot Games, Inc.*
