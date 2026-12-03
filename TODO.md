# To-Do List — Steam Game Organizer

Organized by **difficulty**, **category**, and **status**. Use the status markers below to track progress:

| Status marker | Meaning |
|--------------|---------|
| `[ ]` | Not started |
| `[~]` | In progress (WIP) |
| `[x]` | Completed |
| `[~!]` | Blocked |
| `[x!]` | Completed (verified) |

All timestamps are YYYY-MM-DD. "Added" = when the item was created, "WIP" = when work started, "Completed" = when verified and committed.

---

## 🟢 Easy (low risk, < 1 hour)

### UI / UX
- [x!] ~~Scan screen: add Continue to Review button~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Done in `ui/scan_view.py`
- [x!] ~~Tooltip ghost windows on hover~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Fixed `bg=` → `fg_color=` in `ui/theme.py`
- [x!] ~~Cancel button invisible during scan~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Fixed `_run_controls.grid()` in `begin_scan()`

### Logging / Tooling
- [x!] ~~CRITICAL log level + op timing in `core/logger.py`~~ `[x!]` — Added: 2026-12-02, Completed: 2026-12-03
- [x!] ~~`tools/crash_recovery.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Ported from Rust
- [x!] ~~`tools/system_diagnostics.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Ported from Rust
- [x!] ~~`tools/duplicate_detector.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Ported from Rust
- [x!] ~~`tools/library_health_scan.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Ported from Rust
- [x!] ~~`tools/steam_match_confidence.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Ported from Rust
- [x!] ~~`tools/archive_encryption_scanner.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Ported from Rust
- [x!] ~~`tools/ui_issue_tracker.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Ported from Rust
- [ ] `tools/screenshot_to_text.py` — Braille/ASCII PNG renderer (removed 2026-12-03 as "pointless", could be re-added)

### Documentation
- [ ] Update `ARCHITECTURE.md` with new tool inventory — Added: 2026-12-03
- [x!] ~~Document `suggest_category_with_evidence` scoring rules~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03 — Added three-pass scoring docs at top of `core/suggest_category_with_evidence.py`

---

## 🟡 Medium (moderate risk, 1–4 hours)

### Category system
- [x!] ~~Category suggestion with no Steam genres~~ `[x!]` — Added: 2026-12-03, WIP: 2026-12-03, Completed: 2026-12-03 — Fixed early return in `core/suggest_category_with_evidence.py`
- [ ] Review `canonical_category` alias coverage — check if common Steam genre spellings are missing — Added: 2026-12-03
- [ ] Add category conflict detection (two games same identity, different chosen categories) — Added: 2026-12-03

### Archive / Conversion pipeline
- [x!] ~~Duplicate 7z lookup loop in `extract_service.py`~~ `[x!]` — Added: 2026-12-02, Completed: 2026-12-03
- [x!] ~~`temp_zip_path` never assigned in `archive_service.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03
- [x!] ~~AppID year filter rejecting valid AppIDs in `steam_service.py`~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03
- [ ] Audit `_extraction_is_short()` for false positives on multi-part archives — Added: 2026-12-03
- [ ] Verify `_source_is_intact()` handles encrypted RARs gracefully — Added: 2026-12-03

### Scan / Discovery
- [x!] ~~`_walk_changed_files` skipping subtree on cache match~~ `[x!]` — Added: 2026-12-03, Completed: 2026-12-03
- [ ] Audit dedupe journal cleanup on interrupted scan — Added: 2026-12-03
- [ ] Check `cleanup_leftovers()` for race with concurrent 7z builds — Added: 2026-12-03

### Testing
- [x!] ~~Isolate Tkinter GUI tests in `quality_gate.py`~~ `[x!]` — Added: 2026-12-02, Completed: 2026-12-03
- [ ] Add unit tests for `canonical_category` edge cases (compound aliases, case variants) — Added: 2026-12-03
- [ ] Add integration test: scan → review → organize → done end-to-end — Added: 2026-12-03

---

## 🔴 Hard (high risk, > 4 hours)

### Architecture
- [ ] Audit cross-module circular imports (`core/constants` ↔ `core.suggest_category_with_evidence` ↔ `core.canonical_category`) — Added: 2026-12-03
- [ ] Review `JobManager` thread pool sizing vs Tk pump interval (15ms) under heavy progress traffic — Added: 2026-12-03
- [ ] Audit undo/rollback atomicity when journal write fails mid-transaction — Added: 2026-12-03

### Performance
- [ ] Profile scan discovery on large libraries (>10k archives) — Added: 2026-12-03
- [ ] Check `walk_files()` cache invalidation when external tools modify library — Added: 2026-12-03
- [ ] Audit `7z t` verification cost per archive vs batch verification — Added: 2026-12-03

---

## 📋 By Category

### Bugs fixed this session
- [x!] Tooltip ghost windows (`ui/theme.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Archive discovery finding 0 games (`services/archive_service.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Duplicate 7z lookup loop (`services/extract_service.py`) — Added: 2026-12-02, Completed: 2026-12-03
- [x!] `temp_zip_path` cleanup (`services/archive_service.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] AppID year filter rejecting valid AppIDs (`services/steam_service.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Cancel button invisible during scan (`ui/scan_view.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] No Continue button after scan (`ui/scan_view.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Dead `scanning()` method (`ui/scan_view.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Category suggestion with no Steam genres (`core/suggest_category_with_evidence.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Document `suggest_category_with_evidence` scoring rules — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Setup link fallback visible immediately (`services/catalog_service.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Primary button consistency — `btn-play`, `btn-open-extracted`, `btn-reextract` now green like `btn-extract` — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Zip slip path traversal vulnerability — pre-extraction validation rejects entries with `..`/absolute/drive letter paths (`services/extract_service.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Zip slip post-extraction cleanup — deletes escaped files and logs warning instead of silent `pass` (`services/extract_service.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] GUI test isolation — `test_empty_tags_row_is_suppressed.py`, `test_review_pane_shows_archive_size.py`, `test_open_folder_is_not_linux_only.py` now use `@pytest.mark.isolated` and run with `--run-isolated` instead of being completely ignored — Added: 2026-12-03, Completed: 2026-12-03

### Features ported from Rust conversion
- [x!] CRITICAL log level + op timing (`core/logger.py`) — Added: 2026-12-02, Completed: 2026-12-03
- [x!] Crash recovery tool (`tools/crash_recovery.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] System diagnostics tool (`tools/system_diagnostics.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Duplicate detector tool (`tools/duplicate_detector.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Library health scan tool (`tools/library_health_scan.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Steam match confidence tool (`tools/steam_match_confidence.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] Archive encryption scanner (`tools/archive_encryption_scanner.py`) — Added: 2026-12-03, Completed: 2026-12-03
- [x!] UI issue tracker (`tools/ui_issue_tracker.py`) — Added: 2026-12-03, Completed: 2026-12-03

### Suggested additions (from Rust audit)
- [ ] `tools/screenshot_to_text.py` — Braille/ASCII PNG renderer for terminal review — Added: 2026-12-03
- [ ] `tools/build_installer.py` — Inno Setup installer builder — Added: 2026-12-03
- [ ] `tools/steamcmd_check.py` — SteamCMD availability checker — Added: 2026-12-03
- [ ] `core/errors.py` — OrganizerError type with backtrace (Rust `core/errors.rs`) — Added: 2026-12-03
- [ ] `core/diagnostics.py` — Diagnostic aggregation (Rust `core/diagnostics.py`) — Added: 2026-12-03
- [ ] `core/debug.rs` port — AuditLog + safe_run wrapper — Added: 2026-12-03
- [ ] `core/state.py` port — State persistence patterns — Added: 2026-12-03

### Maintenance
- [ ] Update `README.md` with new tools inventory — Added: 2026-12-03
- [ ] Update `project_overview.md` with category scoring rules — Added: 2026-12-03
- [ ] Run `tools/quality_gate.py` end-to-end after each release — Added: 2026-12-03
- [ ] Audit frozen exe layout after major version bumps — Added: 2026-12-03

---

## ⚡ New Investigation Items

### Compilation optimization
- [ ] Audit `build_frozen.py` for slow post-build steps (rmtree retries, file moves) — Added: 2026-12-03
- [ ] Review `steam_game_organizer.spec` for unnecessary module inclusions — Added: 2026-12-03
- [ ] Check PyInstaller hook cache and PYZ compression settings — Added: 2026-12-03

### HTML games library buttons
- [ ] Review HTML catalog page button layout and responsiveness — Added: 2026-12-03
- [ ] Check button click handlers for proper error feedback — Added: 2026-12-03
- [ ] Audit button-to-action mapping for dead links — Added: 2026-12-03

---

## How to use

1. **Claim a task:** Change `[ ]` to `[~]` and add your name/date + WIP timestamp
2. **Blocked:** Change `[~]` to `[~!]` and add a note below
3. **Done:** Change `[~]` or `[~!]` to `[x!]` and verify (lint + tests + frozen exe) + Completed timestamp
4. **Weekly:** Review `[!]` items, reprioritize `[?]` items

---

<sub>Last updated: 2026-12-03. Maintained per AGENTS.md — every code change gets a changelog entry, ruff check, test run, frozen exe rebuild, commit, and push.</sub>
