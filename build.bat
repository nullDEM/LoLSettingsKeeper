@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist .venv\Scripts\python.exe (
    echo Nie znaleziono Pythona. Zainstaluj Python 3.11 lub nowszy z python.org.
    goto :fail
)

set PY=.venv\Scripts\python.exe
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" || (
    echo Wymagany jest Python 3.11 lub nowszy. Usuń folder .venv po aktualizacji.
    goto :fail
)

%PY% -m pip install -r requirements.txt || goto :fail
%PY% -m pytest -q || goto :fail
%PY% -m PyInstaller --noconfirm --clean --onefile --noconsole ^
    --name LoLSettingsKeeper ^
    --collect-all customtkinter ^
    --hidden-import pystray._win32 ^
    main.py || goto :fail

echo.
echo Gotowe: dist\LoLSettingsKeeper.exe
pause
exit /b 0

:fail
echo.
echo Budowanie nie powiodło się.
pause
exit /b 1
