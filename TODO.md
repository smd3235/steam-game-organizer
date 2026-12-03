# To-Do List — Steam Game Organizer

Organized by **difficulty**, **category**, and **status**. Use the status markers below to track progress:

| Status marker | Meaning |
|--------------|---------|
| `[ ]` | Not started |
| `[~]` | In progress (WIP) |
| `[x]` | Completed |
| `[~!]` | Blocked |
| `[x!]` | Completed (verified) |

---

## 🟢 Easy (low risk, < 1 hour)

### UI / UX
- [ ] ~~Scan screen: add Continue to Review button~~ `[x!]` — Done in `ui/scan_view.py`
- [ ] ~~Tooltip ghost windows on hover~~ `[x!]` — Fixed `bg=` → `fg_color=` in `ui/theme.py`
- [ ] ~~Cancel button invisible during scan~~ `[x!]` — Fixed `_run_controls.grid()` in `begin_scan()`

### Logging / Tooling
- [x!] ~~CRITICAL log level + op timing in `core/logger.py`~~ — Done
- [x!] ~~`tools/crash_recovery.py`~~ — Ported from Rust
- [x!] ~~`tools/system_diagnostics.py`~~ — Ported from Rust
- [x!] ~~`tools/duplicate_detector.py`~~ — Ported from Rust
- [x!] ~~`tools/library_health_scan.py`~~ — Ported from Rust
- [x!] ~~`tools/steam_match_confidence.py`~~ — Ported from Rust
- [x!] ~~`tools/archive_encryption_scanner.py`~~ — Ported from Rust
- [x!] ~~`tools/ui_issue_tracker.py`~~ — Ported from Rust
- [ ] `tools/screenshot_to_text.py` — Braille/ASCII PNG renderer (removed as "pointless", could be re-added)

### Documentation
- [ ] Update `ARCHITECTURE.md` with new tool inventory
- [ ] Add inline docs for `suggest_category_with_evidence` scoring rules

---

## 🟡 Medium (moderate risk, 1–4 hours)

### Category system
- [x!] ~~Category suggestion with no Steam genres~~ `[x!]` — Fixed early return in `core/suggest_category_with_evidence.py`
- [x!] ~~Document `suggest_category_with_evidence` scoring rules~~ `[x!]` — Added three-pass scoring docs at top of module
- [ ] Review `canonical_category` alias coverage — check if common Steam genre spellings are missing
- [ ] Add category conflict detection (two games same identity, different chosen categories)

### Archive / Conversion pipeline
- [x!] ~~Duplicate 7z lookup loop in `extract_service.py`~~ `[x!]` — Done
- [x!] ~~`temp_zip_path` never assigned in `archive_service.py`~~ `[x!]` — Done
- [x!] ~~AppID year filter rejecting valid AppIDs in `steam_service.py`~~ `[x!]` — Done
- [ ] Audit `_extraction_is_short()` for false positives on multi-part archives
- [ ] Verify `_source_is_intact()` handles encrypted RARs gracefully

### Scan / Discovery
- [x!] ~~`_walk_changed_files` skipping subtree on cache match~~ `[x!]` — Done
- [ ] Audit dedupe journal cleanup on interrupted scan
- [ ] Check `cleanup_leftovers()` for race with concurrent 7z builds

### Testing
- [x!] ~~Isolate Tkinter GUI tests in `quality_gate.py`~~ `[x!]` — Done
- [ ] Add unit tests for `canonical_category` edge cases (compound aliases, case variants)
- [ ] Add integration test: scan → review → organize → done end-to-end

---

## 🔴 Hard (high risk, > 4 hours)

### Architecture
- [ ] Audit cross-module circular imports (`core/constants` ↔ `core.suggest_category_with_evidence` ↔ `core.canonical_category`)
- [ ] Review `JobManager` thread pool sizing vs Tk pump interval (15ms) under heavy progress traffic
- [ ] Audit undo/rollback atomicity when journal write fails mid-transaction

### Performance
- [ ] Profile scan discovery on large libraries (>10k archives)
- [ ] Check `walk_files()` cache invalidation when external tools modify library
- [ ] Audit `7z t` verification cost per archive vs batch verification

---

## 📋 By Category

### Bugs fixed this session
- [x!] Tooltip ghost windows (`ui/theme.py`)
- [x!] Archive discovery finding 0 games (`services/archive_service.py`)
- [x!] Duplicate 7z lookup loop (`services/extract_service.py`)
- [x!] `temp_zip_path` cleanup (`services/archive_service.py`)
- [x!] AppID year filter rejecting valid AppIDs (`services/steam_service.py`)
- [x!] Cancel button invisible during scan (`ui/scan_view.py`)
- [x!] No Continue button after scan (`ui/scan_view.py`)
- [x!] Dead `scanning()` method (`ui/scan_view.py`)
- [x!] Category suggestion with no Steam genres (`core/suggest_category_with_evidence.py`)

### Features ported from Rust conversion
- [x!] CRITICAL log level + op timing (`core/logger.py`)
- [x!] Crash recovery tool (`tools/crash_recovery.py`)
- [x!] System diagnostics tool (`tools/system_diagnostics.py`)
- [x!] Duplicate detector tool (`tools/duplicate_detector.py`)
- [x!] Library health scan tool (`tools/library_health_scan.py`)
- [x!] Steam match confidence tool (`tools/steam_match_confidence.py`)
- [x!] Archive encryption scanner (`tools/archive_encryption_scanner.py`)
- [x!] UI issue tracker (`tools/ui_issue_tracker.py`)

### Suggested additions (from Rust audit)
- [ ] `tools/screenshot_to_text.py` — Braille/ASCII PNG renderer for terminal review
- [ ] `tools/build_installer.py` — Inno Setup installer builder
- [ ] `tools/steamcmd_check.py` — SteamCMD availability checker
- [ ] `core/errors.py` — OrganizerError type with backtrace (Rust `core/errors.rs`)
- [ ] `core/diagnostics.py` — Diagnostic aggregation (Rust `core/diagnostics.py`)
- [ ] `core/debug.rs` port — AuditLog + safe_run wrapper
- [ ] `core/state.py` port — State persistence patterns

### Maintenance
- [ ] Update `README.md` with new tools inventory
- [ ] Update `project_overview.md` with category scoring rules
- [ ] Run `tools/quality_gate.py` end-to-end after each release
- [ ] Audit frozen exe layout after major version bumps

---

## How to use

1. **Claim a task:** Change `[ ]` to `[~]` and add your name/date
2. **Blocked:** Change `[~]` to `[~!]` and add a note below
3. **Done:** Change `[~]` or `[~!]` to `[x!]` and verify (lint + tests + frozen exe)
4. **Weekly:** Review `[!]` items, reprioritize `[?]` items

---

<sub>Last updated: 2026-12-03. Maintained per AGENTS.md — every code change gets a changelog entry, ruff check, test run, frozen exe rebuild, commit, and push.</sub>
