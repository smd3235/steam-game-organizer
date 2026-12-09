"""The review screen: verify Steam matches, pick categories, accept games, and move to organization.

Shows a game list on the left (one GameCard per archive, filterable by status/category), and per-archive
detail on the right (metadata panel, category evidence panel, accept/skip/wrong-match actions).
Actions: Accept, Skip, Wrong Match, Approve All Verified, Use All Suggestions, Continue to Organization.
"""

from __future__ import annotations

import customtkinter as ctk
import webbrowser
from tkinter import messagebox

from .custom_theme import CTkFrame, CTkLabel, CTkButton, CTkEntry, CTkComboBox, CTkScrollbar, panel
from .theme import BG, PANEL, PANEL2, PANEL3, TEXT, MUTED, ACCENT_HI, ACCENT_HOVER, ENTRY_BG, BORDER, GREEN, ORANGE, human_size
from core.constants import DEFAULT_CATEGORIES, SUPPLEMENTAL_CATEGORIES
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
        # Cache of the category dropdown values so select() does not rebuild the whole
        # CustomTkinter OptionMenu on every card click — that was the "entire UI refreshes
        # when you click anything" loop: configure(values=...) recreates the dropdown,
        # which can reset its selection and fire _category_changed → game_list.refresh()
        # → all cards rebuilt → re-bound clicks → repeat.
        self._last_cats: tuple = ()
        # Column widths: left panel (games list) takes ~35%, right panel (details) takes ~65%.
        # minsize keeps both panels usable at narrow window sizes.
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(2, weight=1)
        head = CTkFrame(self, fg_color=BG)
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 7))
        CTkLabel(head, text="GAME REVIEW", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 16, "bold")).pack(side="left")
        self.progress = CTkLabel(head, text="Verification idle", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 16, "bold"))
        self.progress.pack(side="right")
        self.summary = CTkLabel(head, text="", fg_color=BG, text_color=TEXT, font=("TkDefaultFont", 16, "bold"))
        self.summary.pack(side="right", padx=18)
        controls = panel(self)
        controls.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        controls.columnconfigure(0, weight=1)

        # Search group
        search_frame = CTkFrame(controls, fg_color=PANEL)
        search_frame.grid(row=0, column=0, sticky="w", padx=(0, 10))
        CTkLabel(search_frame, text="SEARCH", fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 16, "bold")).pack(side="left")
        self.search_entry = CTkEntry(search_frame, textvariable=self.search_var, fg_color=ENTRY_BG, text_color=TEXT,
                                     border_width=0, corner_radius=6, width=200)
        self.search_entry.pack(side="left", padx=(5, 0))
        self.search_var.trace_add("write", lambda *_: self._filters_changed())

        # Filter group
        filter_frame = CTkFrame(controls, fg_color=PANEL)
        filter_frame.grid(row=0, column=1, sticky="w", padx=(0, 10))
        CTkLabel(filter_frame, text="FILTER", fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 16, "bold")).pack(side="left")
        self.filter_combo = CTkComboBox(filter_frame, values=["All", "Needs Review", "Verified", "Accepted", "Skipped", "Artwork"],
                                        width=130, command=lambda _v: self._filters_changed())
        self.filter_combo.pack(side="left", padx=(5, 0))
        self.filter_combo.set("All")

        # Action group
        action_frame = CTkFrame(controls, fg_color=PANEL)
        action_frame.grid(row=0, column=2, sticky="e")
        self.accept_btn = CTkButton(action_frame, text="Accept", command=self.accept_current, fg_color=GREEN, text_color="#071b12",
            font=("TkDefaultFont", 16, "bold"), hover_color="#3fb878", height=32, width=90)
        self.accept_btn.pack(side="left", padx=(0, 4))
        self.skip_btn = CTkButton(action_frame, text="Skip", command=self.skip_current, fg_color=ORANGE, text_color="#211705",
            font=("TkDefaultFont", 16, "bold"), hover_color="#ffc474", height=32, width=80)
        self.skip_btn.pack(side="left", padx=(0, 4))
        self.wrong_match_btn = CTkButton(action_frame, text="Wrong Match", command=self.wrong_match_current, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 16), hover_color=PANEL3, height=32, width=100)
        self.wrong_match_btn.pack(side="left", padx=(0, 4))
        self.use_all_btn = CTkButton(action_frame, text="Use All Suggestions", command=self.use_all_suggestions, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 16), hover_color=PANEL3, height=32, width=120)
        self.use_all_btn.pack(side="left", padx=(0, 4))
        self.approve_all_button = CTkButton(action_frame, text="Approve All Verified", command=self.approve_all, fg_color=ACCENT_HI, text_color=TEXT,
            font=("TkDefaultFont", 16, "bold"), hover_color=ACCENT_HOVER, height=32, width=120)
        self.approve_all_button.pack(side="left", padx=(4, 0))
        self.accept_all_button = CTkButton(action_frame, text="Accept All", command=self.accept_all, fg_color=GREEN, text_color="#071b12",
            font=("TkDefaultFont", 16, "bold"), hover_color="#3fb878", height=32, width=100)
        self.accept_all_button.pack(side="left", padx=(4, 0))
        self.skip_all_button = CTkButton(action_frame, text="Skip All", command=self.skip_all, fg_color=ORANGE, text_color="#211705",
            font=("TkDefaultFont", 16), hover_color="#ffc474", height=32, width=90)
        self.skip_all_button.pack(side="left", padx=(4, 0))
        self.continue_button = CTkButton(action_frame, text="CONTINUE TO ORGANIZATION", command=self.continue_to_organize, fg_color=ACCENT_HI, text_color="white",
            font=("TkDefaultFont", 16, "bold"), hover_color=ACCENT_HOVER, height=32, width=170)
        self.continue_button.pack(side="left", padx=(10, 0))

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

        # Right: detail panel — scrollable so tall metadata (long descriptions, many genres/tags,
        # alternative matches, artwork) never gets cut off at the bottom of the window.
        detail_frame = CTkFrame(body, fg_color=BG)
        detail_frame.grid(row=0, column=1, sticky="nsew", padx=(4, 8), pady=(0, 8))
        detail_frame.rowconfigure(0, weight=1)
        detail_frame.columnconfigure(0, weight=1)

        # Canvas + scrollbar for the detail content.
        self.detail_canvas = ctk.CTkCanvas(detail_frame, highlightthickness=0, bg=BG)
        detail_scroll = CTkScrollbar(detail_frame, orientation="vertical", command=self.detail_canvas.yview)
        self.detail_canvas.configure(yscrollcommand=detail_scroll.set)
        self.detail_canvas.grid(row=0, column=0, sticky="nsew")
        detail_scroll.grid(row=0, column=1, sticky="ns")

        # Inner frame that holds all detail content; the canvas scrolls it.
        self.detail_inner = CTkFrame(self.detail_canvas, fg_color=BG)
        detail_inner_win = self.detail_canvas.create_window((0, 0), window=self.detail_inner, anchor="nw")

        def _on_inner_configure(_event=None):
            self.detail_canvas.configure(scrollregion=self.detail_canvas.bbox("all"))

        def _on_canvas_configure(event):
            self.detail_canvas.itemconfigure(detail_inner_win, width=max(1, event.width))

        self.detail_inner.bind("<Configure>", _on_inner_configure)
        self.detail_canvas.bind("<Configure>", _on_canvas_configure)

        # Mousewheel scrolling over the detail pane.
        def _detail_wheel(event):
            self.detail_canvas.yview_scroll(int(-(event.delta / 120)), "units")
            return "break"

        self.detail_canvas.bind("<MouseWheel>", _detail_wheel)
        self.detail_inner.bind("<MouseWheel>", _detail_wheel)

        self.subtitle = CTkLabel(self.detail_inner, text="Select a game to review it.", fg_color=BG, text_color=MUTED,
                                 font=("TkDefaultFont", 16, "bold"), wraplength=1400, justify="left")
        self.subtitle.pack(anchor="w", padx=14, pady=(12, 4))

        self.status_badge = CTkLabel(self.detail_inner, text="", fg_color=PANEL2, text_color=MUTED,
                                     font=("TkDefaultFont", 16, "bold"), corner_radius=8, padx=10, pady=4)
        self.status_badge.pack(anchor="w", padx=14, pady=(0, 8))

        self.artwork_panel = ArtworkPanel(self.detail_inner)
        self.artwork_panel.pack(fill="x", padx=14, pady=(0, 8))

        self.meta_panel = MetadataPanel(self.detail_inner, on_alt_select=self._apply_alt_match)
        self.meta_panel.pack(fill="x", padx=14, pady=(0, 8))
        self.meta = self.meta_panel  # backward-compatible alias for tests that read self.view.meta

        self.evidence_panel = CategoryEvidencePanel(self.detail_inner)
        self.evidence_panel.pack(fill="x", padx=14, pady=(0, 12))

        # Action bar for the current game
        actions = CTkFrame(self.detail_inner, fg_color=BG)
        actions.pack(fill="x", padx=14, pady=(0, 12))
        actions.columnconfigure(0, weight=1)
        self.accept_detail_btn = CTkButton(actions, text="Accept", command=self.accept_current, fg_color=GREEN, text_color="#071b12",
            font=("TkDefaultFont", 16, "bold"), height=30, width=90)
        self.accept_detail_btn.grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.skip_detail_btn = CTkButton(actions, text="Skip", command=self.skip_current, fg_color=ORANGE, text_color="#211505",
            font=("TkDefaultFont", 16, "bold"), height=30, width=80)
        self.skip_detail_btn.grid(row=0, column=1, sticky="w", padx=(0, 6))
        self.wrong_match_detail_btn = CTkButton(actions, text="Wrong Match", command=self.wrong_match_current, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 16), height=30, width=100)
        self.wrong_match_detail_btn.grid(row=0, column=2, sticky="w")
        self.open_steam_btn = CTkButton(actions, text="Open Steam Page", command=self.open_steam_page, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 16), height=30, width=110)
        self.open_steam_btn.grid(row=0, column=3, sticky="w", padx=(6, 0))
        # Re-search: only meaningful when there is no Steam match. Lets the user
        # retry lookup with a different search term when the automatic match failed.
        self.research_entry = CTkEntry(actions, fg_color=ENTRY_BG, text_color=TEXT, border_width=0,
                                       corner_radius=6, width=160)
        self.research_entry.grid(row=0, column=4, sticky="w", padx=(6, 0))
        self.research_btn = CTkButton(actions, text="Search Again", command=self.research_current, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 16), height=30, width=100)
        self.research_btn.grid(row=0, column=5, sticky="w", padx=(6, 0))
        self.clear_selection_btn = CTkButton(actions, text="Clear Selection", command=self.deselect, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 16), height=30, width=110)
        self.clear_selection_btn.grid(row=0, column=6, sticky="w", padx=(6, 0))

        # Edit row: title + category
        edit = CTkFrame(self.detail_inner, fg_color=BG)
        edit.pack(fill="x", padx=14, pady=(0, 12))
        CTkLabel(edit, text="TITLE", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 16, "bold")).pack(side="left")
        self.title_entry = CTkEntry(edit, fg_color=ENTRY_BG, text_color=TEXT, border_width=0, corner_radius=6, width=260)
        self.title_entry.pack(side="left", padx=(8, 12), fill="x", expand=True)
        # Persist user title edits when the field loses focus.
        self.title_entry.bind("<FocusOut>", lambda _e: self._save_title())
        CTkLabel(edit, text="CATEGORY", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 16, "bold")).pack(side="left")
        self.category_combo = CTkComboBox(edit, values=[], width=150, command=self._category_changed)
        self.category_combo.pack(side="left", padx=(8, 0))
        self.reset_category_btn = CTkButton(edit, text="Reset to Suggested", command=self._reset_category, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 14), height=28, width=110)
        self.reset_category_btn.pack(side="left", padx=(8, 0))

        self._no_selection = CTkLabel(self.detail_inner, text="No game selected.", fg_color=BG, text_color=MUTED,
                                      font=("TkDefaultFont", 16), justify="center")
        self._no_selection.pack(anchor="w", padx=14, pady=(12, 4))
        # Escape clears the current selection and returns to the no-selection state.
        self.bind("<Escape>", lambda _e: self.deselect())
        self.bind("<KP_Enter>", lambda _e: self.deselect())

    # ------------------------------------------------------------------ loading

    def load(self, archives, download_artwork=True):
        """Render the review queue for archives already verified by the scan job.

        Steam verification and artwork download already completed inside controller.scan()'s work
        function before scan_done() called this, so the archives already carry steam and artwork
        data. We do NOT call verify_all() here — that would re-run Steam lookups (risking a failed
        second lookup overwriting a good match) and re-download artwork on a background thread with
        no callback to refresh the screen when it finishes.
        """
        self.archives = list(archives or [])
        self.game_list.set_items(self.archives)
        self._update_summary()
        self.selected = self.archives[0] if self.archives else None
        if self.selected is not None:
            self.game_list.select_archive(self.selected)
            self.select(self.selected, force=True)
        if self.continue_button is not None:
            self.continue_button.configure(state="normal")
        self._refresh_buttons()
        if not self.archives:
            self.subtitle.configure(text="The run is done — verification already ran and nothing new was found.  CONTINUE TO ORGANIZATION when ready.")
            self.status_badge.configure(text="")
            self._no_selection.pack_forget()
            self._no_selection.pack(anchor="w", padx=14, pady=(12, 4))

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
        self.open_steam_btn.configure(state="normal" if (have and getattr(self.selected, "steam", None) and self.selected.steam.found) else "disabled")
        # Re-search is only useful when there is no Steam match to replace.
        steam = getattr(self.selected, "steam", None) if have else None
        research_enabled = have and not (steam and steam.found)
        self.research_btn.configure(state="normal" if research_enabled else "disabled")
        self.research_entry.configure(state="normal" if research_enabled else "disabled")
        self.clear_selection_btn.configure(state="normal" if have else "disabled")
        if have:
            a = self.selected
            # Reset button only enabled when user has changed category from the suggested value.
            suggested = getattr(a.decision, "suggested_category", None) or getattr(a.decision, "category", None)
            changed = getattr(a.decision, "changed_from_suggestion", False)
            self.reset_category_btn.configure(state="normal" if changed and suggested else "disabled")
            if a.decision.accepted or a.decision.skipped:
                self.accept_btn.configure(state="disabled")
                self.skip_btn.configure(state="disabled")
                self.accept_detail_btn.configure(state="disabled")
                self.skip_detail_btn.configure(state="disabled")

    # ------------------------------------------------------------------ selection

    def select(self, archive, force=False):
        """Show the chosen archive's metadata in the detail pane.

        When the same archive is already selected and no data changed (a plain card click),
        skip the full detail repaint so the screen doesn't flash on every click. Callers
        that mutate the archive's data in place (_apply_alt_match, wrong_match_current,
        research_current) pass force=True so the changed data is reflected.
        """
        if not force and self.selected is not None and archive is self.selected:
            return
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
            alt_text = f"  ({len(steam.alternatives)} other match{'es' if len(steam.alternatives) != 1 else ''} available)" if steam.alternatives else ""
            self.status_badge.configure(text=f"STEAM MATCH — {steam.name} (AppID {steam.appid}){alt_text}", fg_color=PANEL2, text_color=GREEN)
        elif steam and getattr(steam, "alternatives", None):
            self.status_badge.configure(text="STEAM MATCH — possible matches found, pick one below", fg_color=PANEL2, text_color=ORANGE)
        else:
            self.status_badge.configure(text="NO STEAM MATCH — review before organizing", fg_color=PANEL2, text_color=ORANGE)

        # Artwork panel — shows the matched game's Steam artwork if any was downloaded during the scan
        artwork = getattr(archive, "artwork", None)
        if artwork:
            self.artwork_panel.show(artwork)
        else:
            self.artwork_panel.show(None)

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
        # Category dropdown offers every known category: the built-in defaults, the supplemental set, and any
        # category already used on an archive in this queue. Rebuild the dropdown only when the set of known
        # categories actually changed — configure(values=...) recreates the CustomTkinter OptionMenu, which on
        # every card click was the "entire UI refreshes when you click anything" loop.
        known = set(DEFAULT_CATEGORIES) | set(SUPPLEMENTAL_CATEGORIES)
        for a in self.archives:
            cat = getattr(getattr(a, "decision", None), "category", None) or ""
            if cat:
                known.add(cat)
        cats = tuple(["Unsorted"] + sorted(c for c in known if c and c != "Unsorted"))
        if cats != self._last_cats:
            self.category_combo.configure(values=cats)
            self._last_cats = cats
        if decision:
            wanted = decision.category or "Unsorted"
            if self.category_combo.get() != wanted:
                self.category_combo.set(wanted)

        # Scroll to the top so the new game's content starts at the top of the pane,
        # not scrolled down from a previous game's taller content.
        self.detail_canvas.yview_moveto(0)
        self.detail_inner.update_idletasks()
        self.detail_canvas.configure(scrollregion=self.detail_canvas.bbox("all"))

        self._refresh_buttons()

    def _category_changed(self, _value):
        """Apply a category chosen from the dropdown to the selected archive."""
        if not self.selected:
            return
        new_cat = self.category_combo.get()
        d = self.selected.decision
        if d.category == new_cat:
            # The dropdown was repopulated or reset to the value it already held — no real change,
            # so skip the list refresh that would otherwise rebuild every card on a mere select().
            return
        d.category = new_cat
        d.changed_from_suggestion = True
        self.logger.info("REVIEW", f"CATEGORY_CHANGED identity=[{self.selected.identity_key}] category=[{new_cat}]")
        # Update only the changed card's status instead of repacking every card. refresh() would
        # call apply_filter() which packs all cards and triggers a full layout recalculation that
        # resizes every widget on the screen — the same "everything resizes on accept" bug.
        card = self.game_list.card_for_archive(self.selected)
        if card is not None:
            card.update_status()
        self._update_summary()
        self._refresh_buttons()

    def _reset_category(self):
        """Reset the category to the Steam-suggested value."""
        if not self.selected:
            return
        suggested = getattr(self.selected.decision, "suggested_category", None) or getattr(self.selected.decision, "category", None)
        if not suggested:
            return
        d = self.selected.decision
        if d.category == suggested and not d.changed_from_suggestion:
            return
        self.category_combo.set(suggested)
        d.category = suggested
        d.changed_from_suggestion = False
        self.logger.info("REVIEW", f"CATEGORY_RESET identity=[{self.selected.identity_key}] category=[{suggested}]")
        card = self.game_list.card_for_archive(self.selected)
        if card is not None:
            card.update_status()
        self._update_summary()
        self._refresh_buttons()

    def _apply_alt_match(self, alt):
        """Apply an alternative Steam match chosen from the "Did you mean?" list."""
        if not self.selected:
            return
        steam = self.selected.steam
        steam.found = True
        steam.appid = str(alt.get("appid", ""))
        steam.name = str(alt.get("name", ""))
        steam.confidence = "Medium"
        steam.score = float(alt.get("score", 0.0))
        steam.source = alt.get("source", "steam_store")
        steam.reason = alt.get("reason", "User-selected alternative match")
        steam.genres = []
        steam.categories = []
        steam.tags = []
        steam.description = ""
        steam.release_date = ""
        steam.developer = ""
        steam.publisher = ""
        steam.artwork_url = ""
        steam.asset_urls = {}
        self.logger.info("REVIEW", f"ALT_MATCH_APPLIED identity=[{self.selected.identity_key}] appid={steam.appid} name=[{steam.name}] score={steam.score:.3f}")
        # Refresh the detail pane so the new match info shows
        self.select(self.selected, force=True)

    def deselect(self):
        """Clear the current selection and return to the no-selection state."""
        if not self.selected:
            return
        self.selected = None
        # Clear the selection set directly instead of toggling through select_archive(): toggling could
        # remove a card the user still expects selected or leave a stale highlight behind.
        self.game_list.selected_archives = set()
        for c in self.game_list.cards:
            c.select(False)
        # Reset scroll to top before showing the no-selection placeholder.
        self.detail_canvas.yview_moveto(0)
        self._no_selection.pack_forget()
        self._no_selection.pack(anchor="w", padx=14, pady=(12, 4))
        self.subtitle.configure(text="No game selected.", text_color=MUTED)
        self.status_badge.configure(text="")
        self.artwork_panel.show(None)
        self.meta_panel.show(None)
        self.evidence_panel.show(None)
        self.title_entry.configure(state="normal")
        self.title_entry.delete(0, "end")
        self.title_entry.configure(state="disabled")
        self.category_combo.configure(values=[])
        self.category_combo.set("")
        self._refresh_buttons()
        self.logger.info("REVIEW", "SELECTION_CLEARED")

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
            controller.verify_one(a, a.normalized_title, lambda result: self.select(result, force=True))
        self._refresh_buttons()
        self.select(a, force=True)

    def open_steam_page(self):
        """Open the matched game's Steam store page in the default browser."""
        if not self.selected:
            return
        steam = getattr(self.selected, "steam", None)
        if not steam or not steam.found or not steam.appid:
            return
        url = f"https://store.steampowered.com/app/{steam.appid}/"
        self.logger.info("REVIEW", f"OPEN_STEAM_PAGE identity=[{self.selected.identity_key}] url=[{url}]")
        webbrowser.open(url)

    def research_current(self):
        """Re-run Steam identification for the selected game with a user-supplied search term."""
        if not self.selected:
            return
        term = self.research_entry.get().strip()
        if not term:
            term = self.selected.normalized_title
        controller = getattr(self, "controller", None)
        if controller is not None and hasattr(controller, "verify_one"):
            controller.verify_one(self.selected, term, lambda result: self.select(result, force=True))
        self._refresh_buttons()

    def _save_title(self):
        """Persist the user's title edit back to the selected archive."""
        if not self.selected:
            return
        new_title = self.title_entry.get().strip()
        self.selected.user_title = new_title or None
        self.logger.info("REVIEW", f"TITLE_EDITED identity=[{self.selected.identity_key}] title=[{new_title}]")

    def _commit_and_advance(self):
        """Persist the current decision, move to the next unreviewed game, then remove just the
        decided archive from the list.

        The detail pane is repainted for the next game first, then only the just-decided archive
        card is destroyed (via remove_archive) so the just-accepted archive leaves the "All" view.
        Crucially we do NOT call game_list.refresh() here: refresh() repacks every remaining card
        via apply_filter() and then calls update_idletasks() + _content_configure(), which triggers
        a full Tk layout recalculation and makes every widget on the screen resize on every accept
        — the "screen goes crazy flashing" bug. Removing one card keeps the rest of the layout
        stable and the accept flow cheap.
        """
        accepted = self.selected
        nxt = self._next_unreviewed()
        if nxt is not None:
            self.select(nxt)
        else:
            self.selected = None
            self.subtitle.configure(text="All games reviewed.", text_color=TEXT)
            self.status_badge.configure(text="")
            self._no_selection.pack_forget()
            self._no_selection.pack(anchor="w", padx=14, pady=(12, 4))
        if accepted is not None:
            self.game_list.remove_archive(accepted)
        self._update_summary()
        self._refresh_buttons()
        self._try_auto_advance()

    def _try_auto_advance(self):
        """If all archives are reviewed and every accepted archive has a Steam match,
        auto-advance to Organize instead of making the user click Continue."""
        if not self.archives:
            return
        unreviewed = [a for a in self.archives if not a.decision.accepted and not a.decision.skipped]
        if unreviewed:
            return
        unresolved = [a for a in self.archives if a.decision.accepted and not getattr(getattr(a, "steam", None), "found", False)]
        if unresolved:
            self.subtitle.configure(text=f"All games reviewed, but {len(unresolved)} accepted game(s) lack a Steam match. Fix them first, then CONTINUE TO ORGANIZATION.", text_color=ORANGE)
            return
        if self.on_next is not None:
            self.on_next()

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
        self._try_auto_advance()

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
        self._try_auto_advance()

    def accept_all(self):
        """Accept every undecided archive, even ones without a Steam match."""
        count = 0
        for a in self.archives:
            if not a.decision.accepted and not a.decision.skipped:
                d = a.decision
                d.accepted = True
                d.skipped = False
                d.changed_from_suggestion = True
                count += 1
        self.logger.info("REVIEW", f"ACCEPT_ALL count={count}")
        self.game_list.refresh()
        self._update_summary()
        self._refresh_buttons()
        self._try_auto_advance()

    def skip_all(self):
        """Skip every undecided archive that lacks a Steam match."""
        count = 0
        for a in self.archives:
            if not a.decision.accepted and not a.decision.skipped:
                d = a.decision
                d.skipped = True
                d.accepted = False
                d.changed_from_suggestion = True
                count += 1
        self.logger.info("REVIEW", f"SKIP_ALL count={count}")
        self.game_list.refresh()
        self._update_summary()
        self._refresh_buttons()
        self._try_auto_advance()

    # ------------------------------------------------------------------ filtering

    def _filters_changed(self):
        """Re-run the review filters when the search text or filter changes."""
        text = self.search_var.get()
        mode = self.filter_var.get()
        self.game_list.set_filter(text, mode)
        self._update_summary()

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




