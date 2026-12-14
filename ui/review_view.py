"""The review screen: verify Steam matches, pick categories, accept games, and move to organization.

Shows a game list on the left (one GameCard per archive, filterable by status/category), and per-archive
detail on the right (metadata panel, category evidence panel, accept/skip/wrong-match actions).
Actions: Accept, Skip, Wrong Match, Approve All Verified, Use All Suggestions, Continue to Organization.
"""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox

from .custom_theme import CTkFrame, CTkLabel, CTkButton, CTkEntry, CTkComboBox, CTkScrollbar, panel, tooltip
from .theme import BG, PANEL, PANEL2, PANEL3, TEXT, MUTED, ACCENT_HI, ACCENT_HOVER, ENTRY_BG, BORDER, GREEN, ORANGE, human_size
from ui.widgets.game_list import GameList
from ui.widgets.metadata_panel import MetadataPanel
from ui.widgets.category_evidence_panel import CategoryEvidencePanel
from ui.widgets.artwork_panel import ArtworkPanel


# 2026-11-24: rebuilt ReviewView on the GameList/GameCard widgets that were built during the CustomTkinter
# migration but never wired in. The old screen painted its game queue into a CTkTextbox (a text widget is not
# a list, so cards, hover states, and selection never worked) and every action button was a no-op. This
# version uses GameList for the left panel, MetadataPanel and CategoryEvidencePanel for the right, and wires
# Accept / Skip / Wrong Match / Approve All Verified / Use All Suggestions / Continue to Organization.


class ReviewView(ctk.CTkFrame):
    def __init__(self, parent, controller, state, logger, jobs, on_next=None, on_verified=None, on_verification_progress=None):
        super().__init__(parent, fg_color=BG)
        self.controller = controller
        self.state = state
        self.logger = logger
        self.jobs = jobs
        self.on_next = on_next
        self.on_verified = on_verified
        self.on_verification_progress = on_verification_progress
        self.selected = None
        self.verify_ctx = None
        self.archives = []
        self.search_var = ctk.StringVar()
        self.filter_var = ctk.StringVar(value="All")
        self.mode_var = ctk.StringVar(value="New Only")
        # Column widths: left panel (games list) takes ~35%, right panel (details) takes ~65%.
        # minsize keeps both panels usable at narrow window sizes.
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(2, weight=1)
        head = CTkFrame(self, fg_color=BG)
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 7))
        CTkLabel(head, text="GAME REVIEW", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 11, "bold")).pack(side="left", padx=(0, 4))
        self.progress = CTkLabel(head, text="Verification idle", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 11, "bold"))
        self.progress.pack(side="right")
        self.summary = CTkLabel(head, text="", fg_color=BG, text_color=TEXT, font=("TkDefaultFont", 10, "bold"))
        self.summary.pack(side="right", padx=20)
        controls = panel(self)
        controls.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        controls.columnconfigure(0, weight=1)

        # Search group
        search_frame = CTkFrame(controls, fg_color=PANEL)
        search_frame.grid(row=0, column=0, sticky="w", padx=(0, 10))
        CTkLabel(search_frame, text="SEARCH", fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 10, "bold")).pack(side="left", padx=(0, 4))
        self.search_entry = CTkEntry(search_frame, textvariable=self.search_var, fg_color=ENTRY_BG, text_color=TEXT,
                                     border_width=0, corner_radius=6, width=190, height=36)
        self.search_entry.pack(side="left", padx=(5, 0))
        self.search_var.trace_add("write", lambda *_: self._filters_changed())

        # Filter group
        filter_frame = CTkFrame(controls, fg_color=PANEL)
        filter_frame.grid(row=0, column=1, sticky="w", padx=(0, 10))
        CTkLabel(filter_frame, text="FILTER", fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 10, "bold")).pack(side="left", padx=(0, 4))
        self.filter_combo = CTkComboBox(filter_frame, values=["All", "Needs Review", "Verified", "Accepted", "Skipped", "Artwork"],
                                        width=150, height=36, variable=self.filter_var, command=self._filters_changed)
        self.filter_combo.pack(side="left", padx=(5, 0))
        self.filter_combo.set("All")

        # Action group — total ~538px + padding fits within 1100px minimum width alongside
        # search (~270px) and filter (~195px) columns (available ~1060px after outer padding).
        action_frame = CTkFrame(controls, fg_color=PANEL)
        action_frame.grid(row=0, column=2, sticky="e", padx=(0, 10))
        self.accept_btn = CTkButton(action_frame, text="Accept", command=self.accept_current, fg_color=GREEN, text_color="#071b12",
            font=("TkDefaultFont", 11, "bold"), hover_color="#3fb878", height=36, width=75)
        self.accept_btn.pack(side="left", padx=(0, 4))
        self.skip_btn = CTkButton(action_frame, text="Skip", command=self.skip_current, fg_color=ORANGE, text_color="#211705",
            font=("TkDefaultFont", 11, "bold"), hover_color="#ffc474", height=36, width=65)
        self.skip_btn.pack(side="left", padx=(0, 4))
        self.wrong_match_btn = CTkButton(action_frame, text="Wrong Match", command=self.wrong_match_current, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 11), hover_color=PANEL3, height=36, width=85)
        self.wrong_match_btn.pack(side="left", padx=(0, 4))
        self.use_all_btn = CTkButton(action_frame, text="Use All Suggestions", command=self.use_all_suggestions, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 11), hover_color=PANEL3, height=36, width=95)
        self.use_all_btn.pack(side="left", padx=(0, 4))
        self.approve_all_button = CTkButton(action_frame, text="Approve All Verified", command=self.approve_all, fg_color=ACCENT_HI, text_color=TEXT,
            font=("TkDefaultFont", 11, "bold"), hover_color=ACCENT_HOVER, height=36, width=95)
        self.approve_all_button.pack(side="left", padx=(4, 0))
        self.continue_button = CTkButton(action_frame, text="CONTINUE TO ORGANIZATION", command=self.continue_to_organize, fg_color=ACCENT_HI, text_color="white",
                                         font=("TkDefaultFont", 11, "bold"), hover_color=ACCENT_HOVER, height=36, width=170)
        self.continue_button.pack(side="left", padx=(8, 0))
        tooltip(self.continue_button, "Move accepted games to the Organize screen")

        # Body: game list on the left, per-archive detail on the right
        body = CTkFrame(self, fg_color=BG)
        body.grid(row=2, column=0, columnspan=2, sticky="nsew")
        body.columnconfigure(0, weight=35, minsize=350)
        body.columnconfigure(1, weight=65, minsize=400)
        body.rowconfigure(0, weight=1)

        # Left: archive list (GameList with GameCards)
        list_container = CTkFrame(body, fg_color=PANEL2, border_color=BORDER, border_width=1)
        list_container.grid(row=0, column=0, sticky="nsew", padx=(8, 4), pady=(0, 8))
        list_container.rowconfigure(0, weight=1)
        list_container.columnconfigure(0, weight=1)
        self.game_list = GameList(list_container, on_select=self.select)
        self.game_list.pack(fill="both", expand=True, padx=6, pady=6)

        # Right: detail panel (scrollable — content can exceed window height at narrow sizes,
        # so every button stays reachable instead of being cut off at the bottom edge).
        detail_container = CTkFrame(body, fg_color=BG)
        detail_container.grid(row=0, column=1, sticky="nsew", padx=(4, 8), pady=(0, 8))
        detail_container.columnconfigure(0, weight=1)
        detail_container.rowconfigure(0, weight=1)

        detail_canvas = ctk.CTkCanvas(detail_container, bg=BG, highlightthickness=0)
        detail_scroll = CTkScrollbar(detail_container, orientation="vertical", command=detail_canvas.yview)
        detail_canvas.configure(yscrollcommand=detail_scroll.set)
        detail_canvas.grid(row=0, column=0, sticky="nsew")
        detail_scroll.grid(row=0, column=1, sticky="ns")

        self.detail_canvas = detail_canvas
        detail_frame = CTkFrame(detail_canvas, fg_color=BG)
        detail_window = detail_canvas.create_window((0, 0), window=detail_frame, anchor="nw")

        def _detail_configure(_e=None):
            detail_canvas.configure(scrollregion=detail_canvas.bbox("all"))

        def _detail_canvas_configure(_e):
            detail_canvas.itemconfigure(detail_window, width=max(1, _e.width))

        detail_frame.bind("<Configure>", _detail_configure)
        detail_canvas.bind("<Configure>", _detail_canvas_configure)

        def _detail_enter(_e):
            detail_canvas.bind_all("<MouseWheel>", self._on_detail_wheel)
            detail_canvas.bind_all("<Button-4>", self._on_detail_wheel)
            detail_canvas.bind_all("<Button-5>", self._on_detail_wheel)

        def _detail_leave(_e):
            detail_canvas.unbind_all("<MouseWheel>")
            detail_canvas.unbind_all("<Button-4>")
            detail_canvas.unbind_all("<Button-5>")

        detail_canvas.bind("<Enter>", _detail_enter)
        detail_canvas.bind("<Leave>", _detail_leave)

        self.subtitle = CTkLabel(detail_frame, text="Select a game to review it.", fg_color=BG, text_color=MUTED,
                                 font=("TkDefaultFont", 13, "bold"), wraplength=900, justify="left")
        self.subtitle.pack(anchor="w", padx=14, pady=(12, 4))

        self.status_badge = CTkLabel(detail_frame, text="", fg_color=PANEL2, text_color=MUTED,
                                     font=("TkDefaultFont", 11, "bold"), corner_radius=8, padx=10, pady=4)
        self.status_badge.pack(anchor="w", padx=14, pady=(0, 8))

        # Artwork panel — shows the matched game's Steam artwork (header/library hero/capsule)
        self.artwork_panel = ArtworkPanel(detail_frame)
        self.artwork_panel.pack(fill="x", padx=14, pady=(0, 10))

        self.meta_panel = MetadataPanel(detail_frame)
        self.meta_panel.pack(fill="x", padx=14, pady=(0, 8))
        self.meta = self.meta_panel  # backward-compatible alias for tests that read self.view.meta

        self.evidence_panel = CategoryEvidencePanel(detail_frame)
        self.evidence_panel.pack(fill="x", padx=14, pady=(0, 12))

        # Action bar for the current game
        actions = CTkFrame(detail_frame, fg_color=BG)
        actions.pack(fill="x", padx=14, pady=(0, 12))
        actions.columnconfigure(0, weight=1)
        self.accept_detail_btn = CTkButton(actions, text="Accept", command=self.accept_current, fg_color=GREEN, text_color="#071b12",
            font=("TkDefaultFont", 11, "bold"), height=34, width=100)
        self.accept_detail_btn.grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.skip_detail_btn = CTkButton(actions, text="Skip", command=self.skip_current, fg_color=ORANGE, text_color="#211705",
            font=("TkDefaultFont", 11, "bold"), height=34, width=90)
        self.skip_detail_btn.grid(row=0, column=1, sticky="w", padx=(0, 6))
        self.wrong_match_detail_btn = CTkButton(actions, text="Wrong Match", command=self.wrong_match_current, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 11), height=34, width=110)
        self.wrong_match_detail_btn.grid(row=0, column=2, sticky="w")

        # Edit row: title + category
        edit = CTkFrame(detail_frame, fg_color=BG)
        edit.pack(fill="x", padx=14, pady=(0, 12))
        CTkLabel(edit, text="TITLE", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 10, "bold")).pack(side="left")
        self.title_entry = CTkEntry(edit, fg_color=ENTRY_BG, text_color=TEXT, border_width=0, corner_radius=6, width=280, height=36)
        self.title_entry.pack(side="left", padx=(8, 12), fill="x", expand=True)
        CTkLabel(edit, text="CATEGORY", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 10, "bold")).pack(side="left")
        self.category_combo = CTkComboBox(edit, values=[], width=170, height=36)
        self.category_combo.pack(side="left")

        self._no_selection = CTkLabel(detail_frame, text="No game selected.", fg_color=BG, text_color=MUTED,
                                      font=("TkDefaultFont", 12), justify="center")
        self._no_selection.pack()

    # ------------------------------------------------------------------ loading

    def load(self, archives, download_artwork=True):
        """Start verification for the given archives and render the review queue."""
        self.archives = list(archives or [])
        self.game_list.set_items(self.archives)
        self._update_summary()
        self.selected = self.archives[0] if self.archives else None
        if self.selected is not None:
            self.game_list.select_archive(self.selected)
            self.select(self.selected)
        controller = getattr(self, "controller", None)
        if controller is not None and hasattr(controller, "verify_all"):
            self.verify_ctx = controller.verify_all(
                self.archives, lambda *a, **k: None, lambda *a, **k: None, download_artwork=download_artwork)
        if self.continue_button is not None:
            self.continue_button.configure(state="normal")
        self._refresh_buttons()
        if not self.archives:
            self.subtitle.configure(text="The run is done — verification already ran and nothing new was found.  CONTINUE TO ORGANIZATION when ready.")
            self.status_badge.configure(text="")
            self._no_selection.pack(expand=True)

    def _update_summary(self):
        total = len(self.archives)
        verified = sum(1 for a in self.archives if a.steam.found)
        accepted = sum(1 for a in self.archives if a.decision.accepted)
        skipped = sum(1 for a in self.archives if a.decision.skipped)
        self.summary.configure(text=f"{total} total  •  {verified} verified  •  {accepted} accepted  •  {skipped} skipped")

    def _refresh_buttons(self):
        have = self.selected is not None
        self.accept_btn.configure(state="normal" if have else "disabled")
        self.skip_btn.configure(state="normal" if have else "disabled")
        self.wrong_match_btn.configure(state="normal" if have else "disabled")
        self.accept_detail_btn.configure(state="normal" if have else "disabled")
        self.skip_detail_btn.configure(state="normal" if have else "disabled")
        self.wrong_match_detail_btn.configure(state="normal" if have else "disabled")
        if have:
            a = self.selected
            if a.decision.accepted or a.decision.skipped:
                self.accept_btn.configure(state="disabled")
                self.skip_btn.configure(state="disabled")
                self.accept_detail_btn.configure(state="disabled")
                self.skip_detail_btn.configure(state="disabled")

    # ------------------------------------------------------------------ selection

    def select(self, archive):
        """Show the chosen archive's metadata in the detail pane."""
        self.selected = archive
        self.game_list.select_archive(archive)
        self._no_selection.pack_forget()
        title = getattr(archive, "normalized_title", None) or getattr(archive, "display_name", None) or str(archive.path.name)
        steam = getattr(archive, "steam", None)
        decision = getattr(archive, "decision", None)
        size = getattr(archive, "size", 0) or 0
        copies = 1
        total_bytes = size
        copies_list = [archive]
        key = getattr(archive, "identity_key", None) or getattr(archive, "normalized_title", None) or title
        for other in getattr(self, "archives", []) or []:
            if other is archive:
                continue
            okey = getattr(other, "identity_key", None) or getattr(other, "normalized_title", None) or getattr(other, "display_name", None) or str(other.path.name)
            if okey == key:
                copies += 1
                total_bytes += getattr(other, "size", 0) or 0
                copies_list.append(other)
        size_text = f"{copies} copies, {human_size(total_bytes)} total" if copies > 1 else human_size(size) if size else "size unknown"
        self.subtitle.configure(text=f"{title}  •  {size_text}")

        # Status badge
        if decision and decision.skipped:
            self.status_badge.configure(text="SKIPPED — archive will remain untouched", fg_color=PANEL3, text_color=MUTED)
        elif steam and steam.found:
            self.status_badge.configure(text=f"STEAM MATCH — {steam.name} (AppID {steam.appid})", fg_color=PANEL2, text_color=GREEN)
        else:
            self.status_badge.configure(text="NO STEAM MATCH — review before organizing", fg_color=PANEL2, text_color=ORANGE)

        # Artwork panel — show the matched game's Steam artwork
        self.artwork_panel.show(getattr(archive, "artwork", None))

        # Metadata panel
        self.meta_panel.show(archive, copies=copies_list if copies > 1 else None)

        # Evidence panel
        self.evidence_panel.show(decision, genres=getattr(steam, "genres", ()) if steam else ())

        # Edit fields
        self.title_entry.configure(state="normal")
        self.title_entry.delete(0, "end")
        user_title = getattr(archive, "user_title", "") or ""
        self.title_entry.insert(0, user_title or title)
        self.title_entry.configure(state="normal")
        cats = sorted({a.decision.category for a in self.archives if a.decision.category})
        cats = ["Unsorted"] + [c for c in cats if c and c != "Unsorted"]
        self.category_combo.configure(values=cats)
        if decision:
            self.category_combo.set(decision.category or "Unsorted")

        self._refresh_buttons()

    # ------------------------------------------------------------------ actions on the current game

    def _next_unreviewed(self):
        """Return the next archive that still needs a decision, or None."""
        if not self.archives:
            return None
        start = self.archives.index(self.selected) if self.selected in self.archives else -1
        for offset in range(1, len(self.archives) + 1):
            idx = (start + offset) % len(self.archives)
            a = self.archives[idx]
            if not a.decision.accepted and not a.decision.skipped:
                return a
        return None

    def accept_current(self):
        """Accept the selected game and move to the next unreviewed one."""
        if not self.selected:
            return
        d = self.selected.decision
        d.accepted = True
        d.skipped = False
        d.changed_from_suggestion = True
        self.logger.info("REVIEW", f"ACCEPTED identity=[{self.selected.identity_key}] title=[{self.selected.display_name}]")
        self._commit_and_advance()

    def skip_current(self):
        """Skip the selected game and move to the next unreviewed one."""
        if not self.selected:
            return
        d = self.selected.decision
        d.skipped = True
        d.accepted = False
        d.changed_from_suggestion = True
        self.logger.info("REVIEW", f"SKIPPED identity=[{self.selected.identity_key}] title=[{self.selected.display_name}]")
        self._commit_and_advance()

    def wrong_match_current(self):
        """Clear the Steam match for the selected game and re-verify it."""
        if not self.selected:
            return
        a = self.selected
        a.steam = type(a.steam)(found=False, appid="", name="", genres=[], categories=[], description="", tags=[], release_date="",
                                confidence="", source="", reason="", developer="", publisher="", score=0.0, artwork_url="", asset_urls={})
        a.decision.category = "Unsorted"
        a.decision.suggested_category = ""
        a.decision.accepted = False
        a.decision.skipped = False
        a.decision.changed_from_suggestion = False
        self.logger.info("REVIEW", f"WRONG_MATCH identity=[{a.identity_key}] title=[{a.display_name}] — cleared Steam match, re-verifying")
        controller = getattr(self, "controller", None)
        if controller is not None and hasattr(controller, "verify_one"):
            controller.verify_one(a, a.normalized_title, lambda result: self.select(result))
        self._refresh_buttons()
        self.select(a)

    def _commit_and_advance(self):
        """Persist the current decision, refresh the list, and move to the next unreviewed game."""
        self.game_list.refresh()
        nxt = self._next_unreviewed()
        if nxt is not None:
            self.select(nxt)
        else:
            self.selected = None
            self.subtitle.configure(text="All games reviewed.  CONTINUE TO ORGANIZATION when ready.")
            self.status_badge.configure(text="")
            self._no_selection.pack(expand=True)
        self._update_summary()
        self._refresh_buttons()

    def use_all_suggestions(self):
        """Apply every suggested category to the archives that still need one."""
        count = 0
        for a in self.archives:
            if not a.decision.accepted and not a.decision.skipped:
                suggested = a.decision.suggested_category or a.decision.category or "Unsorted"
                a.decision.category = suggested
                a.decision.changed_from_suggestion = True
                count += 1
        self.logger.info("REVIEW", f"USE_ALL_SUGGESTIONS count={count}")
        self.game_list.refresh()
        self._update_summary()
        self._refresh_buttons()

    def approve_all(self):
        """Accept every verified game that has not been decided yet."""
        count = 0
        for a in self.archives:
            if a.steam.found and not a.decision.accepted and not a.decision.skipped:
                a.decision.accepted = True
                a.decision.skipped = False
                a.decision.changed_from_suggestion = True
                count += 1
        self.logger.info("REVIEW", f"APPROVE_ALL_VERIFIED count={count}")
        self.game_list.refresh()
        self._update_summary()
        self._refresh_buttons()

    # ------------------------------------------------------------------ filtering

    def _filters_changed(self, selected_filter=None):
        """Re-run the review filters when the search text or filter changes."""
        text = self.search_var.get()
        # The combo box is bound to filter_var, so read its selection on every callback.
        mode = selected_filter if selected_filter is not None else self.filter_var.get()
        self.filter_var.set(mode)
        self.game_list.set_filter(text, mode)
        self._update_summary()

    def _on_detail_wheel(self, event):
        """Scroll the detail panel canvas with the mouse wheel while the cursor is over it."""
        delta = int(getattr(event, "delta", 0) or 0)
        if delta:
            step = -max(1, abs(delta) // 120) * (1 if delta > 0 else -1)
        elif getattr(event, "num", 0) == 4:
            step = -1
        else:
            step = 1
        try:
            self.detail_canvas.yview_scroll(step, "units")
        except tk.TclError:
            pass
        return "break"

    # ------------------------------------------------------------------ hand-off

    def continue_to_organize(self):
        """Gate the hand-off to organization: archives without a Steam match must be skipped first."""
        unresolved = [a for a in self.archives if not getattr(getattr(a, "steam", None), "found", False)]
        if unresolved:
            messagebox.showwarning(
                "Steam identification required",
                "Some archives were not identified on Steam. skip them first, then continue to organization.",
            )
            return
        if self.on_next is not None:
            self.on_next()

    def cancel_lookup(self):
        """Cancel the in-flight verification pass, if any."""
        ctx = self.verify_ctx
        if ctx is not None:
            try:
                ctx.cancel()
            except Exception:
                pass
            self.verify_ctx = None

    def shutdown(self):
        """Tear down any in-flight verification lookups before the window closes."""
        self.cancel_lookup()
