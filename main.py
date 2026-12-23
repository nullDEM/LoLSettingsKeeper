"""LoL Settings Keeper: interfejs użytkownika."""

from __future__ import annotations

import queue
import sys
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog
from typing import Any, Callable, TypeVar

import customtkinter as ctk

import core
from config import app_data_dir, load_settings, save_settings

T = TypeVar("T")

APP_TITLE = "LoL Settings Keeper"

# Paleta: ciemne tło, złoty akcent, kolory stanów.
BG, CARD, CARD2, CARD3 = "#101216", "#1a1d23", "#242831", "#2f343f"
TEXT, MUTED = "#ece9e2", "#8b919c"
GOLD, GOLD_HOVER = "#c8aa6e", "#dcc088"
GREEN, ORANGE, RED, GRAY = "#3ddc97", "#f5a524", "#ef5b5b", "#8b919c"
# Stan pliku -> (kolor tekstu, tło plakietki, napis)
PILLS = {
    "locked": (GREEN, "#143527", "ZABLOKOWANY"),
    "open": (ORANGE, "#3a2b0f", "ODBLOKOWANY"),
    "missing": (RED, "#3b1a1d", "BRAK PLIKU"),
    "none": (GRAY, CARD2, "—"),
}
REFRESH_MS = 2000
POLL_MS = 200  # jak często GUI odbiera wyniki z wątku roboczego


def shorten_path(path: Path, limit: int = 38) -> str:
    text = str(path)
    return text if len(text) <= limit else "…" + text[-(limit - 1):]


class Dialog(ctk.CTkToplevel):
    """Okno modalne z polskimi przyciskami i opcjonalnym polem tekstowym."""

    def __init__(
        self,
        parent: ctk.CTk,
        title: str,
        message: str,
        buttons: tuple[str, ...],
        initial: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.choice: str | None = None
        self.value = ""

        ctk.CTkLabel(self, text=message, wraplength=360, justify="left").pack(padx=20, pady=(20, 10))
        self._entry: ctk.CTkEntry | None = None
        if initial is not None:
            self._entry = ctk.CTkEntry(self, width=300)
            self._entry.insert(0, initial)
            self._entry.pack(padx=20, pady=(0, 10))
            self._entry.bind("<Return>", lambda _e: self._close(buttons[0]))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(padx=20, pady=(0, 20))
        for label in buttons:
            ctk.CTkButton(row, text=label, width=110, command=lambda c=label: self._close(c)).pack(
                side="left", padx=5
            )
        self.bind("<Escape>", lambda _e: self._close(None))
        self.protocol("WM_DELETE_WINDOW", lambda: self._close(None))
        self.after(100, self._focus)

    def _focus(self) -> None:
        try:
            self.grab_set()
            self.lift()
            (self._entry or self).focus_force()
        except tk.TclError:
            pass

    def _close(self, choice: str | None) -> None:
        self.choice = choice
        self.value = self._entry.get() if self._entry else ""
        self.grab_release()
        self.destroy()


class App(ctk.CTk):
    def __init__(self, start_minimized: bool = False) -> None:
        super().__init__()
        self.data_dir = app_data_dir()
        self.settings_file = self.data_dir / "settings.json"
        self.profiles_dir = self.data_dir / "profiles"
        self.backups_dir = self.data_dir / "backups"
        self.settings = load_settings(self.settings_file)
        self.log = core.ActionLog(self.data_dir / "log.txt")

        self.game_dir: Path | None = None
        self.profiles: list[core.Profile] = []
        self.tray: Any = None
        self.restart_as_admin = False
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        # Jeden wątek roboczy: operacje na plikach nigdy nie nakładają się na siebie.
        self._worker = ThreadPoolExecutor(max_workers=1)
        self._refreshing = False
        self._dialog_open = False

        self.title(APP_TITLE)
        self.geometry("520x680")
        self.minsize(520, 680)
        self._statuses: list[core.FileStatus] = []
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._start_tray()

        if start_minimized and self.tray:
            self.withdraw()
        self.after(POLL_MS, self._poll_queue)
        self.after(100, self._startup)

    # --- Wątki --------------------------------------------------------------

    def run_async(
        self,
        job: Callable[[], T],
        done: Callable[[T], None],
        failed: Callable[[BaseException], None] | None = None,
    ) -> None:
        """Wykonuje job w wątku roboczym, a wynik obsługuje w wątku GUI."""

        def finished(future: Future[T]) -> None:
            error = future.exception()
            if error is None:
                result = future.result()
                self._ui_queue.put(lambda: done(result))
            else:
                self._ui_queue.put(lambda: (failed or self._show_error)(error))

        self._worker.submit(job).add_done_callback(finished)

    def _poll_queue(self) -> None:
        self.after(POLL_MS, self._poll_queue)  # najpierw: dialog niżej nie może zatrzymać pętli
        while not self._dialog_open:
            try:
                callback = self._ui_queue.get_nowait()
            except queue.Empty:
                return
            callback()

    # --- Budowa okna --------------------------------------------------------

    def _card(self, parent: ctk.CTkBaseClass, **pack: Any) -> ctk.CTkFrame:
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14)
        card.pack(fill="x", pady=pack.pop("pady", (0, 10)), **pack)
        return card

    def _button(
        self, parent: ctk.CTkBaseClass, text: str, command: Callable[[], None], primary: bool = False
    ) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent,
            text=text,
            command=command,
            height=36,
            corner_radius=10,
            font=ctk.CTkFont(size=13, weight="bold" if primary else "normal"),
            fg_color=GOLD if primary else CARD2,
            hover_color=GOLD_HOVER if primary else CARD3,
            text_color="#1a1405" if primary else TEXT,
        )

    def _build_ui(self) -> None:
        self.configure(fg_color=BG)
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=16, pady=(14, 8))

        head = ctk.CTkFrame(root, fg_color="transparent")
        head.pack(fill="x", pady=(0, 10))
        folder_button = self._button(head, "Wskaż folder", self._choose_folder)
        folder_button.configure(width=110, height=32)
        folder_button.pack(side="right")
        badge = ctk.CTkLabel(
            head, text="L", width=40, height=40, corner_radius=12, fg_color=GOLD,
            text_color="#1a1405", font=ctk.CTkFont(size=22, weight="bold"),
        )
        badge.pack(side="left")
        titles = ctk.CTkFrame(head, fg_color="transparent")
        titles.pack(side="left", padx=10)
        ctk.CTkLabel(titles, text=APP_TITLE, font=ctk.CTkFont(size=19, weight="bold"), text_color=TEXT).pack(anchor="w")
        self.folder_label = ctk.CTkLabel(
            titles, text="Szukam gry…", font=ctk.CTkFont(size=11), text_color=MUTED, anchor="w"
        )
        self.folder_label.pack(anchor="w")

        hero = self._card(root)
        self.hero_title = ctk.CTkLabel(hero, text="", font=ctk.CTkFont(size=20, weight="bold"), anchor="w")
        self.hero_title.pack(fill="x", padx=16, pady=(14, 0))
        self.hero_sub = ctk.CTkLabel(hero, text="", font=ctk.CTkFont(size=12), text_color=MUTED, anchor="w")
        self.hero_sub.pack(fill="x", padx=16, pady=(0, 10))
        buttons = ctk.CTkFrame(hero, fg_color="transparent")
        buttons.pack(fill="x", padx=16, pady=(0, 14))
        self._button(buttons, "Zablokuj ustawienia", lambda: self._set_lock(True), primary=True).pack(
            side="left", fill="x", expand=True, padx=(0, 5)
        )
        self._button(buttons, "Odblokuj ustawienia", lambda: self._set_lock(False)).pack(
            side="left", fill="x", expand=True, padx=(5, 0)
        )

        files = self._card(root)
        self.file_vars: dict[str, tk.BooleanVar] = {}
        self.file_dots: dict[str, ctk.CTkLabel] = {}
        self.file_info: dict[str, ctk.CTkLabel] = {}
        for index, name in enumerate(core.ALL_FILES):
            row = ctk.CTkFrame(files, fg_color="transparent")
            row.pack(fill="x", padx=14, pady=(10 if index == 0 else 4, 10 if index == 2 else 4))
            var = tk.BooleanVar(value=name in self.settings.selected_files)
            ctk.CTkCheckBox(
                row, text=name, variable=var, command=self._on_select, text_color=TEXT,
                fg_color=GOLD, hover_color=GOLD_HOVER, border_color=MUTED, checkmark_color="#1a1405",
                font=ctk.CTkFont(size=13),
            ).pack(side="left")
            pill = ctk.CTkLabel(
                row, text="", width=104, height=24, corner_radius=12, font=ctk.CTkFont(size=10, weight="bold")
            )
            pill.pack(side="right")
            info = ctk.CTkLabel(row, text="", font=ctk.CTkFont(size=11), text_color=MUTED)
            info.pack(side="right", padx=10)
            self.file_vars[name], self.file_dots[name], self.file_info[name] = var, pill, info

        tabs = ctk.CTkTabview(
            root, fg_color=CARD, corner_radius=14, height=200,
            segmented_button_fg_color=CARD2, segmented_button_selected_color=GOLD,
            segmented_button_selected_hover_color=GOLD_HOVER, segmented_button_unselected_color=CARD2,
            segmented_button_unselected_hover_color=CARD3, text_color=TEXT,
        )
        tabs.pack(fill="both", expand=True)
        self.tabs = tabs
        for title in ("Profile", "Ustawienia", "Log"):
            tabs.add(title)
        tabs._segmented_button.configure(font=ctk.CTkFont(size=12, weight="bold"), text_color_disabled=TEXT)
        self._build_profiles_tab(tabs.tab("Profile"))
        self._build_settings_tab(tabs.tab("Ustawienia"))

        self.log_box = ctk.CTkTextbox(
            tabs.tab("Log"), fg_color=CARD2, font=ctk.CTkFont(size=11), wrap="word", text_color=TEXT
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.configure(state="disabled")

        self.footer_label = ctk.CTkLabel(root, text="", font=ctk.CTkFont(size=11), text_color=MUTED, anchor="w")
        self.footer_label.pack(fill="x", pady=(6, 0))

    def _build_profiles_tab(self, tab: ctk.CTkFrame) -> None:
        self._button(tab, "Zapisz bieżące ustawienia jako profil", self._save_profile, primary=True).pack(fill="x")
        self.profile_list = tk.Listbox(
            tab,
            height=3,
            activestyle="none",
            exportselection=False,
            bg=CARD2,
            fg=TEXT,
            selectbackground=GOLD,
            selectforeground="#1a1405",
            highlightthickness=0,
            borderwidth=0,
            font=("Segoe UI", 11),
        )
        self.profile_list.pack(fill="both", expand=True, pady=8)
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x")
        for text, command in (
            ("Przywróć", self._restore_profile),
            ("Zmień nazwę", self._rename_profile),
            ("Usuń", self._delete_profile),
        ):
            self._button(row, text, command).pack(side="left", fill="x", expand=True, padx=3)

    def _build_settings_tab(self, tab: ctk.CTkFrame) -> None:
        self.lock_on_start_var = tk.BooleanVar(value=self.settings.lock_on_start)
        self.autostart_var = tk.BooleanVar(value=self.settings.autostart)
        self.tray_var = tk.BooleanVar(value=self.settings.close_to_tray)
        for text, var, command in (
            ("Zablokuj automatycznie przy starcie aplikacji", self.lock_on_start_var, self._save_options),
            ("Uruchamiaj razem z Windows", self.autostart_var, self._toggle_autostart),
            ("Zamknięcie okna minimalizuje do zasobnika", self.tray_var, self._save_options),
        ):
            ctk.CTkSwitch(
                tab, text=text, variable=var, command=command, text_color=TEXT,
                progress_color=GOLD, button_color=TEXT, button_hover_color="#ffffff",
            ).pack(anchor="w", padx=6, pady=8)

    # --- Start, zasobnik, zamykanie -----------------------------------------

    def _startup(self) -> None:
        saved = Path(self.settings.game_dir) if self.settings.game_dir else None

        def find() -> Path | None:
            if saved and core.is_game_dir(saved):
                return saved
            return core.detect_game_dir()

        self.run_async(find, self._on_game_dir_found)
        self._refresh_profiles()
        self.after(REFRESH_MS, self._auto_refresh)

    def _on_game_dir_found(self, path: Path | None) -> None:
        self.game_dir = path
        if path is None:
            self._log("Nie znaleziono folderu gry. Użyj przycisku „Wskaż folder”.")
        else:
            self._log(f"Folder gry: {path}")
        self._refresh_status()
        if path and self.settings.lock_on_start:
            # Bez pytań: przy autostarcie nikt nie musi patrzeć na okno.
            self._set_lock(True, ask=False)

    def _start_tray(self) -> None:
        if sys.platform == "darwin":
            return  # pystray koliduje z pętlą Tk na macOS; aplikacja jest dla Windows
        try:
            import pystray
            from PIL import Image, ImageDraw

            image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.arc((18, 6, 46, 42), 180, 360, fill="#c8aa6e", width=7)
            draw.rounded_rectangle((10, 26, 54, 58), radius=6, fill="#c8aa6e")
            draw.ellipse((27, 36, 37, 46), fill="#1f2326")

            def item(text: str, action: Callable[[], None], default: bool = False) -> Any:
                # Wywołania z wątku zasobnika trafiają do kolejki GUI.
                return pystray.MenuItem(text, lambda _i, _m: self._ui_queue.put(action), default=default)

            menu = pystray.Menu(
                item("Zablokuj", lambda: self._set_lock(True)),
                item("Odblokuj", lambda: self._set_lock(False)),
                item("Otwórz", self._show, default=True),
                item("Zamknij", self._quit),
            )
            self.tray = pystray.Icon("lol_settings_keeper", image, APP_TITLE, menu)
            self.tray.run_detached()
        except Exception as exc:  # brak zasobnika nie może blokować aplikacji
            self.tray = None
            self._log(f"Ikona w zasobniku niedostępna: {exc}")

    def _show(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    def _on_close(self) -> None:
        if self.tray and self.tray_var.get():
            self.withdraw()
        else:
            self._quit()

    def _quit(self) -> None:
        if self.tray:
            self.tray.stop()
            self.tray = None
        self._worker.shutdown(wait=True)  # dokończ rozpoczętą operację na plikach
        self.destroy()

    # --- Dialogi i log ------------------------------------------------------

    def _dialog(
        self, title: str, message: str, buttons: tuple[str, ...], initial: str | None = None
    ) -> Dialog:
        self._show()
        self._dialog_open = True
        try:
            dialog = Dialog(self, title, message, buttons, initial)
            self.wait_window(dialog)
        finally:
            self._dialog_open = False
        return dialog

    def _confirm(self, title: str, message: str, yes: str = "Tak", no: str = "Nie") -> bool:
        return self._dialog(title, message, (yes, no)).choice == yes

    def _ask_text(self, title: str, message: str, initial: str = "") -> str | None:
        dialog = self._dialog(title, message, ("Zapisz", "Anuluj"), initial)
        return dialog.value if dialog.choice == "Zapisz" else None

    def _info(self, title: str, message: str) -> None:
        self._dialog(title, message, ("OK",))

    def _log(self, message: str) -> None:
        self.log.add(message)
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.insert("end", "\n".join(self.log.entries()))
        self.log_box.configure(state="disabled")
        self.log_box.see("end")
        self.footer_label.configure(text=message)

    def _show_error(self, error: BaseException) -> None:
        if isinstance(error, PermissionError):
            self._log(f"Brak uprawnień: {error.filename or error}")
            self._offer_admin()
            return
        message = str(error) if isinstance(error, core.KeeperError) else f"Nieoczekiwany błąd: {error}"
        self._log(message)
        self._info("Błąd", message)

    def _offer_admin(self) -> None:
        advice = (
            "Windows odmówił dostępu do pliku. Sprawdź, czy gra lub antywirus go nie blokują."
        )
        if sys.platform != "win32" or core.is_admin():
            self._info("Brak uprawnień", advice)
        elif self._confirm("Brak uprawnień", f"{advice}\n\nUruchomić aplikację jako administrator?"):
            self.restart_as_admin = True
            self._quit()

    # --- Status -------------------------------------------------------------

    def _auto_refresh(self) -> None:
        if self.state() != "withdrawn" and not self._refreshing:
            self._refresh_status()
        self.after(REFRESH_MS, self._auto_refresh)

    def _render_status(self) -> None:
        """Rysuje plakietki plików i panel podsumowania na podstawie ostatniego odczytu."""
        by_name = {s.name: s for s in self._statuses}
        for name in core.ALL_FILES:
            status = by_name.get(name)
            key = "none" if status is None else "missing" if not status.exists else "locked" if status.locked else "open"
            color, background, text = PILLS[key]
            self.file_dots[name].configure(text=text, text_color=color, fg_color=background)
            modified = f"{status.modified:%d.%m.%Y %H:%M}" if status and status.modified else ""
            self.file_info[name].configure(text=modified)

        chosen = [by_name[n] for n in self._selected() if n in by_name and by_name[n].exists]
        if self.game_dir is None:
            color, title, sub = GRAY, "Nie znaleziono gry", "Wskaż folder League of Legends."
        elif not chosen:
            color, title, sub = RED, "Brak plików do ochrony", "Zaznacz istniejące pliki albo uruchom grę raz."
        elif all(s.locked for s in chosen):
            color, title, sub = GREEN, "Ustawienia chronione", "Gra nie nadpisze zaznaczonych plików."
        elif any(s.locked for s in chosen):
            color, title, sub = ORANGE, "Chronione częściowo", "Część zaznaczonych plików jest odblokowana."
        else:
            color, title, sub = ORANGE, "Ustawienia niezabezpieczone", "Logowanie na inne konto może je nadpisać."
        self.hero_title.configure(text=f"●  {title}", text_color=color)
        self.hero_sub.configure(text=sub)

    def _on_select(self) -> None:
        self._save_options()
        self._render_status()

    def _refresh_status(self) -> None:
        game_dir = self.game_dir
        self.folder_label.configure(text=shorten_path(game_dir) if game_dir else "Nie znaleziono folderu gry")
        if game_dir is None:
            self._statuses = []
            self._render_status()
            return
        self._refreshing = True

        def done(statuses: list[core.FileStatus]) -> None:
            self._refreshing = False
            self._statuses = statuses
            self._render_status()

        def failed(error: BaseException) -> None:
            self._refreshing = False
            self._log(f"Nie można odczytać statusu: {error}")

        config_dir = game_dir / "Config"
        self.run_async(lambda: [core.file_status(config_dir, n) for n in core.ALL_FILES], done, failed)

    # --- Akcje --------------------------------------------------------------

    def _selected(self) -> list[str]:
        return [n for n, var in self.file_vars.items() if var.get()]

    def _ready(self) -> Path | None:
        """Folder Config, o ile da się wykonać operację; inaczej komunikat."""
        if self.game_dir is None:
            self._info("Brak folderu gry", "Najpierw wskaż folder gry.")
        elif not self._selected():
            self._info("Brak plików", "Zaznacz przynajmniej jeden plik.")
        else:
            return self.game_dir / "Config"
        return None

    def _guard_game(self, then: Callable[[], None]) -> None:
        """Ostrzega, gdy klient lub gra działają."""

        def done(running: list[str]) -> None:
            if not running or self._confirm(
                "Gra jest uruchomiona",
                f"Działa: {', '.join(running)}.\nPodczas gry zmiany mogą nie zadziałać "
                "albo zostać nadpisane. Najlepiej zamknij grę i klienta.",
                yes="Spróbuj mimo to",
                no="Anuluj",
            ):
                then()

        self.run_async(core.running_game_processes, done)

    def _set_lock(self, locked: bool, ask: bool = True) -> None:
        config_dir = self._ready()
        if config_dir is None:
            return
        names = self._selected()

        def done(result: core.OpResult) -> None:
            self._log(core.describe(result, "Zablokowano" if locked else "Odblokowano"))
            self._refresh_status()
            if result.permission_denied:
                if ask:
                    self._offer_admin()
            elif ask and not result.ok:
                self._info("Błąd", core.describe(result, "Wykonano"))

        def run() -> None:
            self.run_async(lambda: core.apply_lock(config_dir, names, locked), done)

        if ask:
            self._guard_game(run)
        else:
            run()

    def _choose_folder(self) -> None:
        chosen = filedialog.askdirectory(parent=self, title="Wskaż folder League of Legends")
        if not chosen:
            return
        path = core.normalize_game_dir(Path(chosen))
        if path is None:
            self._info("Zły folder", "To nie wygląda na folder League of Legends (brak Config i LeagueClient.exe).")
            return
        self.game_dir = path
        self.settings.game_dir = str(path)
        self._save_options()
        self._log(f"Wybrano folder gry: {path}")
        self._refresh_status()

    def _save_options(self) -> None:
        self.settings.selected_files = self._selected()
        self.settings.lock_on_start = self.lock_on_start_var.get()
        self.settings.autostart = self.autostart_var.get()
        self.settings.close_to_tray = self.tray_var.get()
        try:
            save_settings(self.settings_file, self.settings)
        except OSError as exc:
            self._log(f"Nie udało się zapisać ustawień: {exc}")

    def _toggle_autostart(self) -> None:
        enabled = self.autostart_var.get()
        try:
            core.set_autostart(enabled)
        except (OSError, core.KeeperError) as exc:
            self.autostart_var.set(not enabled)
            self._show_error(exc)
            return
        self._save_options()
        self._log("Włączono autostart." if enabled else "Wyłączono autostart.")

    # --- Profile ------------------------------------------------------------

    def _refresh_profiles(self, select: str | None = None) -> None:
        def done(profiles: list[core.Profile]) -> None:
            self.profiles = profiles
            self.profile_list.delete(0, "end")
            for index, profile in enumerate(profiles):
                self.profile_list.insert("end", f"{profile.name}   ({profile.created})")
                if profile.name == select:
                    self.profile_list.selection_set(index)

        self.run_async(lambda: core.list_profiles(self.profiles_dir), done)

    def _current_profile(self) -> core.Profile | None:
        selection = self.profile_list.curselection()
        if selection:
            return self.profiles[selection[0]]
        self._info("Profile", "Najpierw zaznacz profil na liście.")
        return None

    def _save_profile(self) -> None:
        config_dir = self._ready()
        if config_dir is None:
            return
        name = self._ask_text("Nowy profil", "Nazwa profilu:")
        if name is None:
            return
        try:
            name = core.validate_profile_name(name)
        except core.KeeperError as exc:
            self._show_error(exc)
            return
        overwrite = (self.profiles_dir / name).exists()
        if overwrite and not self._confirm(
            "Profil istnieje", f"Nadpisać „{name}”? Poprzednia wersja trafi do folderu backups."
        ):
            return
        names = self._selected()

        def done(profile: core.Profile) -> None:
            self._log(f"Zapisano profil „{profile.name}”: {', '.join(profile.files)}")
            self._refresh_profiles(profile.name)

        self.run_async(
            lambda: core.save_profile(name, config_dir, self.profiles_dir, self.backups_dir, names, overwrite),
            done,
        )

    def _restore_profile(self) -> None:
        config_dir = self._ready()
        profile = self._current_profile() if config_dir else None
        if config_dir is None or profile is None:
            return
        if not self._confirm(
            "Przywracanie", f"Nadpisać pliki gry profilem „{profile.name}”? Najpierw powstanie kopia zapasowa."
        ):
            return
        names = self._selected()

        def done(outcome: tuple[core.OpResult, Path | None]) -> None:
            result, backup = outcome
            if backup:
                self._log(f"Kopia zapasowa: {backup.name}")
            self._log(core.describe(result, f"Przywrócono z „{profile.name}”"))
            self._refresh_status()
            if result.permission_denied:
                self._offer_admin()
            elif not result.ok:
                self._info("Błąd", core.describe(result, "Przywrócono"))

        self._guard_game(
            lambda: self.run_async(
                lambda: core.restore_profile(
                    profile.name, config_dir, self.profiles_dir, self.backups_dir, names
                ),
                done,
            )
        )

    def _rename_profile(self) -> None:
        profile = self._current_profile()
        if profile is None:
            return
        new = self._ask_text("Zmień nazwę", f"Nowa nazwa profilu „{profile.name}”:", profile.name)
        if new is None:
            return

        def done(name: str) -> None:
            self._log(f"Zmieniono nazwę „{profile.name}” na „{name}”.")
            self._refresh_profiles(name)

        self.run_async(lambda: core.rename_profile(profile.name, new, self.profiles_dir), done)

    def _delete_profile(self) -> None:
        profile = self._current_profile()
        if profile is None or not self._confirm(
            "Usuń profil", f"Usunąć profil „{profile.name}”? Kopia zostanie w folderze backups."
        ):
            return

        def done(_archived: Path) -> None:
            self._log(f"Usunięto profil „{profile.name}” (kopia w backups).")
            self._refresh_profiles()

        self.run_async(lambda: core.delete_profile(profile.name, self.profiles_dir, self.backups_dir), done)


def acquire_single_instance() -> int | None:
    """Uchwyt mutexa albo None, gdy aplikacja już działa (tylko Windows)."""
    if sys.platform != "win32":
        return 0
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, "LoLSettingsKeeper.SingleInstance")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle or 0


def release_single_instance(handle: int) -> None:
    if sys.platform == "win32" and handle:
        import ctypes

        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))


def main() -> None:
    mutex = acquire_single_instance()
    if mutex is None:
        if "--minimized" not in sys.argv:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                None, "Aplikacja już działa. Znajdziesz ją w zasobniku systemowym.", APP_TITLE, 0x40
            )
        return
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    app = App(start_minimized="--minimized" in sys.argv)
    app.mainloop()
    release_single_instance(mutex)  # przed restartem, żeby nowa instancja wystartowała
    if app.restart_as_admin and not core.relaunch_as_admin():
        main()  # odmowa w oknie UAC: wróć do zwykłej aplikacji


if __name__ == "__main__":
    main()
