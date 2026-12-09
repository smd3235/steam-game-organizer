"""The setup wizard: the three folders a fresh PC has to be told.

The catalog's "Set up on this PC" button and the --setup command line both open
this. A CTkToplevel rather than the Application's own window, for the same reason
the batch window is one: the protocol handler runs with no main window, and
this is the only thing that has to appear.

The three boxes are the three things that decide whether an Extract button
works at all - where the games are (the handler refuses a source outside it),
where this app lives (the handler is registered to open it), and where games
are unpacked to. Each has a Browse button, because a path this important is
not one to type, and the checks below the boxes say what is wrong before
anything is saved.
"""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
import sys

from core.constants import APP_NAME, ENTRY_POINT
from core.uri_actions import SetupRequest
from services.setup_service import SetupService
from ui.custom_theme import ACCENT, ACCENT_HI, ACCENT_HOVER, BG, BORDER, ENTRY_BG, GREEN, MUTED, ORANGE, PANEL, PANEL2, PANEL3, RED, TEXT, Theme, CTkFrame, CTkLabel, CTkEntry, CTkButton, CTkTextbox


class SetupWindow(ctk.CTkToplevel):
    """Sets the game library, the app folder and the extract folder, and saves them.

    service is injectable so a test can watch a save without touching settings
    or the registry; it defaults to the real SetupService.
    """

    def __init__(self, master, config, logger, prefill=None, service=None):
        super().__init__(master)
        Theme(master)
        self.config = config
        self.logger = logger
        self.prefill = prefill or SetupRequest()
        self.service = service or SetupService(logger)
        # A box the link did not fill starts on the app's own answer, not empty:
        # an empty box is an error row on open, and the common case - the app's
        # first run on this PC, or --setup from the command line - has no link
        # at all. The app folder defaults to the copy that is running, because
        # that is the one that knows where it lives.
        import sys

        self.library_var = tk.StringVar(value=self.prefill.library or str(config.library_root))
        # The app folder is where the app itself lives. In a frozen build, that's the folder containing the exe
        # (bundle root), not _internal. In source, it's the project root.
        app_default = self.prefill.app or (
            str(Path(sys.executable).resolve().parent)
            if getattr(sys, "frozen", False)
            else (
                str(Path(__file__).resolve().parents[1])
                if not self.prefill.library
                else str(Path(self.prefill.library).expanduser().resolve())
            )
        )
        self.app_var = tk.StringVar(value=app_default)
        self.extract_var = tk.StringVar(value=self.prefill.extract or str(config.extract_folder))

        self.title(f"Set up {APP_NAME} on this PC")
        self.configure(fg_color=BG)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        self._header()
        self._fields()
        self._checks()
        self._footer()

        self.geometry("680x540")
        self.minsize(560, 440)
        # The checks describe the machine as it is right now, before any save,
        # which is the state the reader needs to see to know what the save fixes.
        self.refresh_checks()
        self.deiconify()
        self.lift(aboveThis=master)
        # Register the protocol handler when the wizard opens, not just on save.
        # The catalog's HTML checks handler registration before launching the app,
        # so a PC where settings.json was copied from another machine (or where
        # setup was never completed) has a dead handler until something registers it.
        # Registering on open means the wizard itself fixes the chicken-and-egg:
        # once the reader gets setup open (via --setup or the GUI Setup button),
        # the handler is live and the catalog's Extract/Open/Play buttons work.
        _register_handler_on_open(self.logger, self.config, self.app_var.get())

    # ------------------------------------------------------------------ layout

    def _header(self):
        head = CTkFrame(self, fg_color=PANEL, corner_radius=8)
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 6))
        head.columnconfigure(0, weight=1)

        # Title and description
        title_label = CTkLabel(head, text=f"Set up {APP_NAME} on this PC", fg_color=PANEL, text_color=TEXT,
                               font=("TkDefaultFont", 18, "bold"), anchor="w")
        title_label.grid(row=0, column=0, sticky="w")

        desc_label = CTkLabel(head,
            text="Three folders decide whether the catalog's Extract buttons work here. Set them "
                 "once; the choices are saved beside the app.",
            fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 16), anchor="w", justify="left",
            wraplength=900)
        desc_label.grid(row=1, column=0, sticky="w", pady=(4, 12))

        # Visual separator
        separator = CTkFrame(head, fg_color=ACCENT_HI, height=1)
        separator.grid(row=2, column=0, sticky="ew", pady=(4, 0))

    def _fields(self):
        body = CTkFrame(self, fg_color=BG, corner_radius=0)
        body.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 8))
        body.columnconfigure(0, weight=1)

        rows = (
            ("Game library", self.library_var, "The folder the games are in - the whole library, categories and all"),
            ("App folder", self.app_var, f"Where {APP_NAME} itself lives. The Extract link is registered to open this copy"),
            ("Extract to", self.extract_var, "Where games are unpacked. Outside the game library: loose files there would be scanned as games"),
        )

        for index, (label, variable, hint) in enumerate(rows):
            # Field container for better visual grouping
            field_container = CTkFrame(body, fg_color=BG, corner_radius=0)
            field_container.grid(row=index, column=0, sticky="ew", pady=(0, 8))
            field_container.columnconfigure(0, weight=1)

            # Label
            label_widget = CTkLabel(field_container, text=label, fg_color=BG, text_color=ACCENT_HI,
                                    font=("TkDefaultFont", 16, "bold"), anchor="w")
            label_widget.grid(row=0, column=0, sticky="w")

            # Input frame
            input_frame = CTkFrame(field_container, fg_color=BG, corner_radius=0)
            input_frame.grid(row=1, column=0, sticky="ew", pady=(2, 0))
            input_frame.columnconfigure(0, weight=1)

            entry = CTkEntry(input_frame, textvariable=variable, fg_color=ENTRY_BG, text_color=TEXT,
                font=("TkDefaultFont", 16), border_width=0, corner_radius=6)
            entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

            browse_btn = CTkButton(input_frame, text="Browse…", command=self._browse_for(variable),
                width=80, height=40)
            browse_btn.grid(row=0, column=1, sticky="e")

            # Hint text
            hint_label = CTkLabel(field_container, text=hint, fg_color=BG, text_color=MUTED,
                font=("TkDefaultFont", 16), anchor="w", justify="left", wraplength=900)
            hint_label.grid(row=2, column=0, sticky="w", pady=(2, 0))

            # Visual separator between fields (except after the last one)
            if index < len(rows) - 1:
                separator = CTkFrame(body, fg_color=BORDER, height=1)
                separator.grid(row=index + 1, column=0, sticky="ew", pady=(0, 4))

    def _browse_for(self, variable):
        def browse():
            chosen = filedialog.askdirectory(parent=self, mustexist=True, title="Choose a folder")
            if chosen:
                variable.set(chosen)

        return browse

    def _checks(self):
        # Container for the checks section with visual framing
        check_container = CTkFrame(self, fg_color=PANEL2, corner_radius=8)
        check_container.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 8))
        check_container.columnconfigure(0, weight=1)
        check_container.rowconfigure(1, weight=1)

        # Header
        header_frame = CTkFrame(check_container, fg_color=PANEL2, corner_radius=0)
        header_frame.grid(row=0, column=0, sticky="ew", pady=(8, 8))
        CTkLabel(header_frame, text="Checks", fg_color=BG, text_color=ACCENT_HI,
                 font=("TkDefaultFont", 16, "bold"), anchor="w").grid(row=0, column=0, sticky="w")

        # Report area
        self.report = CTkTextbox(check_container, height=10, fg_color=ENTRY_BG, text_color=TEXT,
            font=("TkDefaultFont", 16), corner_radius=6, border_width=1, border_color=BORDER,
            state="disabled")
        self.report.grid(row=1, column=0, sticky="nsew", padx=(8, 0), pady=(0, 8))
        # The three levels, each in its own colour so a problem is visible before
        # the message is read. The palette names the colours; nothing here invents one.
        self.report.tag_config("error", foreground=RED)
        self.report.tag_config("warn", foreground=ORANGE)
        self.report.tag_config("ok", foreground=GREEN)

    def _footer(self):
        # Container for the footer with better visual grouping
        footer_container = CTkFrame(self, fg_color=BG, corner_radius=0)
        footer_container.grid(row=3, column=0, sticky="ew", padx=18, pady=(18, 16))
        footer_container.columnconfigure(0, weight=1)

        # Separator
        separator = CTkFrame(footer_container, fg_color=BORDER, height=1)
        separator.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))

        # Status and button section
        action_frame = CTkFrame(footer_container, fg_color=BG, corner_radius=0)
        action_frame.grid(row=1, column=0, sticky="ew")
        action_frame.columnconfigure(0, weight=1)

        self.status = CTkLabel(action_frame, text="", fg_color=BG, text_color=MUTED,
            font=("TkDefaultFont", 16), anchor="w")
        self.status.grid(row=0, column=0, sticky="w")

        # Button container for better grouping
        button_frame = CTkFrame(action_frame, fg_color=BG, corner_radius=0)
        button_frame.grid(row=0, column=1, sticky="e")

        CTkButton(button_frame, text="Save setup", command=self.save,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white",
            font=("TkDefaultFont", 16, "bold")).grid(row=0, column=0, sticky="e")

        CTkButton(button_frame, text="Close", command=self.destroy,
            fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
            font=("TkDefaultFont", 16), height=32, width=80,
            cursor="hand2").grid(row=0, column=1, sticky="e", padx=(8, 0))

    # ------------------------------------------------------------------ behaviour

    def refresh_checks(self):
        """Run the checks against the boxes as they stand and show the rows."""
        rows = self.service.checks(self.library_var.get(), self.app_var.get(), self.extract_var.get())
        bullets = {"ok": "\u2022", "warn": "\u2022", "error": "\u2022"}
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        for level, message in rows:
            self.report.insert("end", f"{bullets.get(level, ' ')} ", level)
            self.report.insert("end", message + "\n", level)
        self.report.configure(state="disabled")

    def save(self):
        """Save the three folders and register the link, then show what happened."""
        saved, rows = self.service.apply(self.config, self.library_var.get(), self.app_var.get(), self.extract_var.get())
        errors = [message for level, message in rows if level == "error"]
        if errors:
            self.status.configure(text="Not saved: " + errors[0], text_color=RED)
        elif saved:
            self.status.configure(text="Saved. The catalog's Extract buttons now work from this PC.", text_color=GREEN)
            self._show_launch_button()
        else:
            self.status.configure(text="Not saved.", text_color=RED)
        # The registration row flips from "not registered" to the command that was
        # written, so the reader sees the button was not the only thing that changed.
        self.refresh_checks()

    def _show_launch_button(self):
        """Show a button to close the wizard and launch the main application."""
        if not hasattr(self, "_launch_btn"):
            self._launch_btn = CTkButton(self, text="Launch Steam Game Organizer", command=self._launch_app,
                fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white",
                font=("TkDefaultFont", 16, "bold"))
            self._launch_btn.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 16))
        else:
            self._launch_btn.grid()

    def _launch_app(self):
        """Close the wizard and start the main application window."""
        import subprocess
        import sys

        entry = Path(self.app_var.get()) / "steam_game_organizer.exe"
        if not entry.is_file():
            entry = Path(self.app_var.get()) / "steam_game_organizer.py"
        try:
            if entry.suffix == ".exe":
                subprocess.Popen([str(entry)], start_new_session=True)
            else:
                subprocess.Popen([sys.executable, str(entry)], start_new_session=True)
        except OSError as exc:
            self.logger.warning("SETUP", f"LAUNCH_FAILED entry=[{entry}] error={exc}")
        self.destroy()


def _register_handler_on_open(logger, config, app_folder_str):
    """Register the steamgameorganizer:// protocol handler when the setup wizard opens.

    Registration is per-user (HKCU), needs no elevation, and only writes the command
    that opens this app with --uri "%1". Path validation happens when a link is
    handled, so registering on open is safe even when settings.json came from another
    PC. The catalog's HTML checks handler registration before launching the app, so
    registering here fixes the chicken-and-egg: once setup is open, the handler is
    live and Extract/Open/Play buttons work.
    """
    try:
        import winreg
        REGISTRY_ROOT = r"Software\Classes"
        SCHEME = "steamgameorganizer"
        APP_LABEL = APP_NAME
        key_path = REGISTRY_ROOT + "\\" + SCHEME
        command_path = key_path + r"\shell\open\command"
        # Build the command. Frozen: the interpreter IS the entry point. Source: both appear.
        if getattr(sys, "frozen", False):
            command = f'"{sys.executable}" --uri "%1"'
        else:
            python = str(Path(sys.executable).with_name("pythonw.exe"))
            if not Path(python).is_file():
                python = sys.executable
            app_folder = Path(app_folder_str).expanduser() if app_folder_str else Path(__file__).resolve().parents[1]
            command = f'"{python}" "{app_folder / ENTRY_POINT}" --uri "%1"'
        # Read what's currently registered, if anything.
        existing = None
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, command_path) as key:
                existing = str(winreg.QueryValueEx(key, None)[0])
        except OSError:
            pass
        if existing != command:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ, f"URL:{APP_LABEL}")
                winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, command_path) as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ, command)
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, command_path) as key:
                    read_back = str(winreg.QueryValueEx(key, None)[0])
                if read_back != command:
                    logger.warning("SETUP", f"HANDLER_REGISTER_READBACK_MISMATCH wrote={command!r} read={read_back!r}")
            except OSError as exc:
                logger.warning("SETUP", f"HANDLER_REGISTER_READBACK_FAILED error={type(exc).__name__}")
    except Exception as exc:
        logger.warning("SETUP", f"HANDLER_REGISTER_ON_OPEN_FAILED error={type(exc).__name__}")



