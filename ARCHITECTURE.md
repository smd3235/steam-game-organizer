# Architecture — Steam Game Organizer

[![Steam Game Organizer](https://img.shields.io/badge/Steam%20Game%20Organizer-blue.svg)](CHANGELOG.md)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows-green.svg)](README.md)
[![Lint: ruff](https://img.shields.io/badge/lint-ruff-important.svg)](ruff.toml)
[![Tests: pytest](https://img.shields.io/badge/tests-pytest-success.svg)](tests/)

---

## 📖 Table of contents

| If you want to… | Go to section |
|-----------------|---------------|
| Read this doc first (start here) | [📖 How to use this document](#-how-to-use-this-document) |
| Find where a behavior lives | [🗺️ Layer map](#-layer-map) |
| Trace a service call through the app | [🚪 Entry point & wiring](#-entry-point--wiring) |
| Read what a specific module does | [🔧 core](#-core) · [🛠️ services](#-services) · [🖼️ ui](#-ui) · [🛠️ utils](#-utils) · [🐞 debug](#-debug) · [🛠️ tools](#-tools) · [🧪 tests](#-tests) |
| See how the frozen exe is built | [🏗️ Frozen build](#-frozen-build) |
| See how the bundled runtime ships | [📦 Bundled runtime](#-bundled-runtime) |
| See service interactions and safety invariants | [🔗 Service interactions](#-service-interactions) |

---

## 🗂️ Documentation map

This file is one of four project docs. If a reader acts on any of them, they must match the code — update all four together when behavior changes.

| File | Purpose | Link |
|------|---------|------|
| **AGENTS.md** | Operating manual: how to build, test, lint, run, commit, and push on Windows | [`AGENTS.md`](AGENTS.md) |
| **ARCHITECTURE.md** | Module map and service inventory: what each module does and how they wire together | [`ARCHITECTURE.md`](ARCHITECTURE.md) |
| **project_overview.md** | What the app does, data flow, key decisions, catalog page mechanics | [`project_overview.md`](project_overview.md) |
| **README.md** | User-facing install, run, workflow, other-PC, and development-check instructions | [`README.md`](README.md) |
| **CHANGELOG.md** | Dated change log (newest first) | [`CHANGELOG.md`](CHANGELOG.md) |

**Rule:** when a change alters behavior, architecture, commands, test counts, or frozen build layout, update the affected doc(s) in the same change — not later. See [📐 Keeping Project Docs Accurate](#-keeping-project-docs-accurate) in [`AGENTS.md`](AGENTS.md).

---

## 📖 How to use this document

This file is the service inventory: what each module does and how they wire together. Read it when you need to find where a behavior lives or which services a change touches. It complements [`AGENTS.md`](AGENTS.md) (how to build, test, lint, run) and [`project_overview.md`](project_overview.md) (data flow, key decisions, catalog mechanics).

---

## ⚠️ Rules at a glance

These come from [`AGENTS.md`](AGENTS.md) and apply here too:

- **Windows only** — no POSIX paths, no `xdg-open`, `/home/`, flatpak. Anything branching on platform should raise or refuse rather than keep a second implementation.
- **Comment on every change** — every changed file must include a comment explaining what changed and why.
- **Push to GitHub on every change** — commit + verify (lint + tests + build) then push; never leave work committed locally only.
- **Changelog with every change** — add a dated entry under [`CHANGELOG.md`](CHANGELOG.md) at the same time as the code change.

---

## 🗺️ Layer map

The app is organized in four layers. Data flows from the entry point into `app/` composition, which owns the services; services talk to `core/` for config/constants/models/URI/logging; `ui/` owns the windows; `utils/` and `debug/` are helper modules; `tools/` are build/repair scripts.

| Layer | Directory | What it owns |
|-------|-----------|--------------|
| Entry point | root | `steam_game_organizer.py` — CLI flags, protocol-handler target, frozen pre-load |
| Composition / lifecycle | `app/` | `application.py` (builds services, owns window), `controller.py` (phase orchestration, journals moves), `jobs.py` (cancellable workers), `events.py` (progress observer) |
| Core | `core/` | `config.py`, `constants.py`, `models.py`, `uri_actions.py`, `logger.py`, `state.py`, `exceptions.py` |
| Business services | `services/` | `archive_service.py`, `batch_extract_service.py`, `catalog_service.py`, `catalog_status.py`, `extract_service.py`, `installer_detect.py`, `library_service.py`, `organizer_service.py`, `rollback_service.py`, `setup_service.py`, `steam_service.py`, `artwork_service.py`, `banner_art.py` |
| UI | `ui/` | `main_window.py` (shell + nav rail), 5 views, `batch_extract_window.py`, `setup_window.py`, `theme.py`, `palette.py`, `widgets/` |
| Utilities | `utils/` | `filename_utils.py`, `formatting.py`, `desktop.py`, `treewalk.py` |
| Diagnostics | `debug/` | `diagnostics.py` |
| Build / repair scripts | `tools/` | `build_frozen.py`, `bundle_runtime.py`, `install_protocol_handler.py`, `overnight_repair.py`, visual audits, backup tools, misc |
| Tests | `tests/` | guard, static, and runtime test modules |

---

## 🚪 Entry point & wiring

`steam_game_organizer.py` is the process entry point. It accepts these flags:

| Flag | Behavior |
|------|----------|
| `--setup` | Opens the three-folder setup wizard (library root, extract folder, app folder) |
| `--uri steamgameorganizer://...` | Parses a protocol request via `core/uri_actions.py` |
| `--version` | Prints the app name |
| `--diagnostics` | Runs `debug/diagnostics.py` health output |
| `--health` | Health check output |
| `--mock` | Mock Steam backend (no network) |
| no flags | Launches tkinter `MainWindow`, maximized |

**Composition root:** `app/application.py` builds all services (`catalog`, `extract`, `library`, `organizer`, `rollback`, `setup`) and owns the main window. `app/controller.py` orchestrates the phases (cleanup → dedupe → cross-category duplicate sweep → discover → audit → catalog) and journals every move via `rollback_service.py` so the whole run can be undone. Progress is published on `app/events.py`; cancellable work runs through `app/jobs.py`.

**Core dependency direction:** services read `core/config.py` for project-root-derived paths and `core/constants.py` for version/archive-extensions/categories. `core/uri_actions.py` owns `SCHEME` and `SYSTEM_PATHS` (the folders a typed destination may not sit inside) and parses `steamgameorganizer://` URIs into `ExtractRequest` objects. `core/logger.py` provides `AppLogger`; `core/state.py` provides `StateStore`; `core/exceptions.py` provides `OrganizerError` and `CancellationError`.

**Service interactions:**

| Service | Interacts with | Safety invariants |
|---------|---------------|-------------------|
| `catalog_service.py` | `core/config.py`, `core/constants.py`, `services/banner_art.py`, `services/catalog_status.py` | `LibrarySummary` index retained so screens can ask placement questions without re-walking; `_COLLECT_CACHE` cleared on regeneration |
| `extract_service.py` | `core/constants.py`, `core/uri_actions.py` | Archive integrity confirmed — no silent data loss; `.sgo-extract-info` markers written beside extracted content |
| `organizer_service.py` | `core/config.py`, `core/constants.py`, `services/archive_service.py`, `services/library_service.py` | Never deletes — `rmtree` only a fallback when `library_root` is unknown; `_manifest_cache` keyed by `(path, size, mtime_ns)` |
| `library_service.py` | `core/config.py`, `services/artwork_service.py`, `services/organizer_service.py` | Whole-library audit: Steam link normalization, artwork refresh, empty-category sweep to `Archive/` |
| `rollback_service.py` | `core/config.py`, `services/organizer_service.py` | JSON transaction journal: `last-organization.json`; restores archived files to source on Undo; ownership gating via `created_game_dir` |
| `setup_service.py` | `core/config.py`, `core/uri_actions.py` | Validates three folders (library with no games, app with no entry point, extract folder inside library are refused); registers `steamgameorganizer://` under `HKCU` (registry write injectable for tests) |
| `steam_service.py` | `core/constants.py`, `core/uri_actions.py` | Direct Steam Store search/details API with mock backend; `_appid_in_archive_cache` keyed by `(path, size, mtime_ns)` |
| `artwork_service.py` | `core/config.py` | Cached Steam artwork retrieval with source fallback; 10-day expiry cache; stale entries deleted on re-init |
| `banner_art.py` | `core/constants.py` | Composes the banner image; falls back to generated name-keyed banner so no card is ever a flat grey block |
| `installer_detect.py` | `core/constants.py` | Recognizes Windows installer archives (`setup.exe` + `.bin`, or mountable `.iso`) → `Needs Install` |

---

## 🏗️ Frozen build

After any source change, rebuild with:

```powershell
python tools\build_frozen.py
```

> [!IMPORTANT]
> **MANDATORY:** Always rebuild the exe after any code change. The user runs only the frozen exe in `dist/steam_game_organizer/`, never from source.

`tools\build_frozen.py` runs PyInstaller on `steam_game_organizer.spec` (a hand-written onedir spec whose datas are listed explicitly, not inferred from an import scan — that would drag in the stdlib test suite and whole tcl/tk tree). After COLLECT, it lifts `core/`, `services/`, `ui/`, `utils/`, `app/`, `debug/`, `tools/`, `assets/`, `runtime/` out of `_internal/` into the bundle root, because `steam_game_organizer.py` resolves its project root as `Path(__file__).resolve().parent` and walks it for those siblings. Leaving them in `_internal/` puts `runtime/7z.exe` one folder out of reach and every extraction reports no archiver.

The exe is moved into the bundle folder (not beside it) to restore the source-checkout layout the app already assumes. Before wiping the old bundle it backs up `config/`, `cache/`, `logs/` to a temp dir and restores them after; it retries `rmtree` up to 5 times (Windows Defender/indexer locks) and verifies `runtime/7z.exe` exists before reporting success. The build is onedir, not onefile — onefile repacks the interpreter into a temp folder on every launch, which is slow and unnecessary.

`dist/` and `build/` are build artifacts, not shipped source, and are excluded from lint and version scans.

---

## 📦 Bundled runtime

`runtime/` at the project root is a **vendored product, not this project's code**: `tools\bundle_runtime.py` copies Python 3.13 (with Tcl/Tk, so the setup wizard opens) and 7-Zip into it from the machine's own installs. The same tree ships inside the frozen bundle as `dist/steam_game_organizer/runtime/`.

> [!TIP]
> **It must ship.** Nothing a user's PC needs is installed, so a `.gitignore` entry or a build step that drops `runtime/` breaks every copied folder. `.gitignore` deliberately has no entry for it.

| Item | Requirement |
|------|-------------|
| `runtime/7z.exe` | Required. `build_frozen.py` verifies it exists before reporting success; without it extraction tools report no archiver. |
| Lint / version scan | Excluded (`runtime` and `dist`). `ruff.toml` excludes them; they declare Python's and 7-Zip's versions — findings that are not this app's to fix. |
| Interpreter path | The bundled `python313._pth` makes `sys.path` exactly what the file says. Any new entry point or tool meant to run under the bundled interpreter must insert its own folder into `sys.path`, or it dies with `ModuleNotFoundError` on a copy. |

---

## 🔧 core

| Module | Role | Key invariants |
|--------|------|----------------|
| [`core/config.py`](core/config.py) | Settings, library paths, extract folders. `AppConfig.load()` auto-resolves `library_root` to the folder beside the app when the stored path does not exist — the library always lives next to the app whatever drive letter a borrowed HD gets. Every path the app writes is derived from the project root, so a test can point `AppConfig` at a temp tree (`tests/tk_support.py:sandbox_app`) instead of writing the developer's real `config/`, `cache/` and `logs/`. | Atomic writes via temp-file + `os.replace` with retry on `PermissionError` for OneDrive locks |
| [`core/constants.py`](core/constants.py) | `USER_AGENT`, archive extensions, categories, compression and memory-threshold tables, `APP_NAME`, `ENTRY_POINT`, `NO_WINDOW`, reserved directory set. Values that appear in multiple places live here once — e.g. `DEFAULT_ZIP_PASSWORD`. | `DEFAULT_ZIP_PASSWORD` used consistently across archive/organizer/controller/test_services |
| [`core/models.py`](core/models.py) | Plain-data containers with no logic: `GameArchive`, `SteamMatch`, `ArtworkResult`, `ConversionResult`, `OrganizationDecision`, `ScanResult`, `AppState`. | No business logic — pure data containers |
| [`core/library_summary.py`](core/library_summary.py) | `LibrarySummary` frozen dataclass — pure-data index of what the library already looks like (categories, genre placement, developer precedent, archive sizes, total games), built from the catalog walk so screens can ask placement questions without re-walking. No I/O, no logging, no service state. | `built_at > 0` means indexed; `categories_for_genres()` and `precedent_for()` answer placement questions from retained data only |
| [`core/naming_utils.py`](core/naming_utils.py) | Pure naming and folder helpers extracted from `OrganizerService`: `safe_name()`, `release_label()`, `game_name()`, `asset_prefix()`, `modified_at()`, `path_promotion_key()`, `promotion_key()`, `unique_dir()`. Sanitize Windows filenames, parse Steam release dates, build game folder names, compute promotion sort keys, and find non-colliding directory names. No service state, no logging. | `safe_name()` returns "Unnamed Game" for forbidden-only input; `unique_dir()` appends `(n)` on collision; `modified_at()` returns 0 on stat failure |
| [`core/uri_actions.py`](core/uri_actions.py) | Parses `steamgameorganizer://` URIs into `ExtractRequest` objects (or refuses them). Owns `SCHEME` and `SYSTEM_PATHS`. Also handles `setup`, `refresh-catalog`, `open-folder`, and `open-extracted`. | Every field treated as hostile input — source must resolve inside the configured library root, must exist with an archive extension, destination must not sit inside a system folder or the library itself |
| [`core/logger.py`](core/logger.py) | `AppLogger` — timestamped, component-tagged logging; thread-locked; failed writes are swallowed so logging never kills the run. `install_excepthook()` routes uncaught exceptions through the logger. `op_start()`/`op_end()` track operation timing with `elapsed_ms`; `log_error()` logs structured error objects; `CRITICAL` level available. | One timestamped log file per launch under `logs/`; rotates by size (5 MB, keeping `.1` and `.2` rolled files); last 10 rotated logs kept |
| [`core/suggest_category_with_evidence.py`](core/suggest_category_with_evidence.py) | Suggests a Steam category for an archive using a three-pass scoring system: (1) inferred keyword rules from title/description/tags score `priority` + 3 per match; (2) Steam genres start at 50 minus index with genre-specific bonuses; (3) standings fold keeps each category's best score. Evidence dict adds +18 when genre keywords appear in title/description. Falls back to "Unsorted" only when nothing matches. | Chosen category is never overwritten by suggestion; only differs are shown as "Remembered as X instead" |
| [`core/state.py`](core/state.py) | `StateStore` — thread-safe in-memory app state with deepcopy. | `get()` returns a deep copy so callers can rearrange without touching concurrent state |
| [`core/exceptions.py`](core/exceptions.py) | `OrganizerError`, `CancellationError`. | `CancellationError` propagates through all worker layers without being swallowed |

---

## 🛠️ services

<!-- Launcher actions remain separate from folder navigation so their URI targets are not rewritten as source-folder links. -->
| Module | Role | Key invariants |
|--------|------|----------------|
| [`services/archive_service.py`](services/archive_service.py) | Archive discovery and scan telemetry; installer sniff cached per archive identity. | Mock backend returns four deterministic archives (`Alpha Forge`, `Gamma Quest`, `Delta Realm Incremental`, `Epsilon Online`) |
| [`services/batch_extract_service.py`](services/batch_extract_service.py) | Plans and runs batch extractions outside the library: smallest-first sort, `(n)` collision handling, installer archives routed to `Needs Install`, skip-if-already-extracted. | Skip logic skips games already unpacked to the destination |
| [`services/catalog_service.py`](services/catalog_service.py) | Generates `Game Library.html` + banner art; holds embedded HTML/CSS/JS; `LibrarySummary` index; clears `_COLLECT_CACHE` on regeneration. | Single self-contained HTML file (embedded CSS + vanilla JS, no build step, no external requests); first-time launcher choice is the primary CTA |
| [`services/catalog_status.py`](services/catalog_status.py) | Writes `Game Library.status.js` after every batch/run; `.sgo-extract-info` marker helpers (`read_extract_marker`, `resolve_extracted_root`, `archive_has_changed_since_extraction`, `get_launch_target`, `update_extract_marker`, `mark_setup_done`); `discover_game_launchers()` scans extracted root (max depth 3, 250 candidates) filtering non-game executables. | Launcher discovery filters installers/uninstallers/crash handlers/redistributables/helper tools; scores by depth/name/size |
| [`services/extract_service.py`](services/extract_service.py) | Finds the archive tool and performs extraction; writes `.sgo-extract-info`; preserves launcher/setup state only when the same archive is re-extracted, clearing the launcher after an archive update. Collects destination files once via `rglob("*")` and reuses across installer detection and wrapper flattening. | Finds tool via `find_tool()` / `find_unrar()` — checking `PATH` then real install folders (`C:\Program Files\7-Zip`, `%ProgramFiles%\WinRAR`) |
| [`services/installer_detect.py`](services/installer_detect.py) | Recognizes Windows installer archives (setup.exe + .bin, or mountable .iso) → `Needs Install`. | Archives that unpack to an installer repack are routed to a `Needs Install` subfolder with an amber badge |
| [`services/library_service.py`](services/library_service.py) | Whole-library audit (Steam link normalization, artwork refresh); `_sweep_empty_categories()` moves empty game folders/categories to `Archive/`; `convert_pending_archives()` accepts pre-computed candidates to avoid double-walking. | Empty game folders and empty categories moved to `Archive/` rather than deleted |
| [`services/organizer_service.py`](services/organizer_service.py) | Category moves, collision-safe filenames, zip/rar → 7z conversion; empty source folders moved to `Archive/` not deleted; `_manifest_cache` keyed by `(path, size, mtime_ns)`. | Older copies and re-categorized leftovers go to `Archive/` (with `(n)` collision suffixes) for review before deleting |
| [`services/rollback_service.py`](services/rollback_service.py) | JSON transaction journal: writes/reads `last-organization.json`, restores archived files to source on Undo, prunes emptied folders this run created into `Archive/` (never deletes a folder it didn't make). | Ownership gating via `created_game_dir` — pre-existing folders belong to the user whatever they hold |
| [`services/setup_service.py`](services/setup_service.py) | Setup wizard checks and answers: validates the three folders (library with no games, app with no entry point, extract folder inside library are refused), saves library root + extract folder, registers `steamgameorganizer://` under `HKCU` (registry write is injectable for tests). | Registry write reads the value back afterwards to confirm the write succeeded |
| [`services/steam_service.py`](services/steam_service.py) | Direct Steam Store search/details API, with mock backend; `_appid_in_archive_cache` keyed by `(path, size, mtime_ns)`. | Mock backend used only in `--mock` offline test mode with fictional game data — never ships to users |
| [`services/artwork_service.py`](services/artwork_service.py) | Cached Steam artwork retrieval with source fallback. | Keyed per AppID with a 10-day expiry cache; deletes stale cache entries on re-init |
| [`services/banner_art.py`](services/banner_art.py) | Composes the banner image. | Falls back to generated name-keyed banner so no card is ever a flat grey block |

---

## 🖼️ ui

| Module | Role | Key invariants |
|--------|------|----------------|
| [`ui/main_window.py`](ui/main_window.py) | Fixed single-window workflow shell and left nav rail; owns the 5 views + `theme.py` + `palette.py`. | Maximizes itself on start (`state('zoomed')`) — full screen only |
| [`ui/scan_view.py`](ui/scan_view.py) | Discover archives — shows live timeline of cleanup, dedupe, repair, discover, audit, catalog. | Hard-coded widget heights avoided — flexible rows with smaller floor |
| [`ui/review_view.py`](ui/review_view.py) | Accept / override / skip per detected game. | `approve_all()` only approves archives with `steam.found` — skipped archives remain in Incoming |
| [`ui/organize_view.py`](ui/organize_view.py) | Category moves — progress bar, stage pill, confirm bar. | Fraction calculation accounts for `stage_progress` and `archive_bytes` |
| [`ui/artwork_view.py`](ui/artwork_view.py) | Download artwork — per-game card with archive info and Open buttons. | Displays folder path and assets status per archive |
| [`ui/done_view.py`](ui/done_view.py) | Moved / failed / skipped report with Open buttons. | Offers save run report via `filedialog.asksaveasfilename` |
| [`ui/batch_extract_window.py`](ui/batch_extract_window.py) | Batch extraction queue window (`Toplevel`) — hours of 7z needs a visible queue. | Confirm on evidence (count, archive size, destination) before starting |
| [`ui/setup_window.py`](ui/setup_window.py) | Three-folder setup wizard (`Toplevel`); the protocol handler runs with no main window so this is the only thing that has to appear. | Prefills text boxes from `steamgameorganizer://setup` URI links |
| [`ui/theme.py`](ui/theme.py) | ttk theme + shared widgets (`PhaseTimeline`, `ActivityFeed`, `Sparkline`, wheel/scroll helpers); re-exports palette. | Theme colours reach a view only through explicit import — no star imports |
| [`ui/palette.py`](ui/palette.py) | Colours in one place, outside the UI layer so the controller can use them too. | All colour pairs audited by `tests/test_contrast.py` |
| [`ui/widgets/`](ui/widgets/) | `game_card`, `game_list`, `artwork_panel`, `metadata_panel`. | Widget state (checked/unchecked, highlighted/dimmed) tracked separately from model |

Theme colours reach a view only through an explicit import. They were star-imports until 9.8, which meant every view silently depended on every colour anyone had ever added.

---

## 🛠️ utils

| Module | Role | Key invariants |
|--------|------|----------------|
| [`utils/filename_utils.py`](utils/filename_utils.py) | `normalize_name`, `identity_key`, `version_key` — title normalization, identity matching, version ordering. | `identity_key` folds to lowercase alphanumerics so two spellings of one game match |
| [`utils/formatting.py`](utils/formatting.py) | Human-readable sizes and durations. | Used by catalog and logs for display |
| [`utils/desktop.py`](utils/desktop.py) | `os.startfile`-based folder and URL opening (Windows only; no `xdg-open`). | `CREATE_NO_WINDOW` flag used to avoid flashing console windows |
| [`utils/treewalk.py`](utils/treewalk.py) | Junction/symlink-safe recursive walk (no infinite loops). | Skips the app's own project folder so the app never sweeps itself |

---

## 🐞 debug

| Module | Role | Key invariants |
|--------|------|----------------|
| [`debug/diagnostics.py`](debug/diagnostics.py) | Diagnostics and health report output. | Backs `--diagnostics` and `--health` CLI flags; prints environment info, Python version, 7-Zip availability, runtime paths |

---

## 🛠️ tools

Development and installation scripts, not part of the application:

| Tool | Role |
|------|------|
| [`tools/build_frozen.py`](tools/build_frozen.py) | Runs the PyInstaller spec, lifts the exe out of `_internal/`, backs up/restores `config/`, `cache/`, `logs/`. |
| [`tools/bundle_runtime.py`](tools/bundle_runtime.py) | Copies Python + Tcl/Tk and 7-Zip into `runtime/`. Writes `python313._pth`, `THIRD-PARTY-NOTICES.txt`, `LICENSE.txt`. |
| [`tools/install_protocol_handler.py`](tools/install_protocol_handler.py) | Registers `steamgameorganizer://` under `HKCU\Software\Classes` (per user, no elevation); reads the value back to confirm. No `.desktop`/`xdg-mime` path — that platform is no longer a target. |
| [`tools/overnight_repair.py`](tools/overnight_repair.py) | Space-checked, one-at-a-time archive repair (smallest-first, refuses to start archives whose peak requirement won't fit). |
| [`tools/analyze_screenshot.py`](tools/analyze_screenshot.py) · [`tools/layout_audit.py`](tools/layout_audit.py) · [`tools/dead_space_audit.py`](tools/dead_space_audit.py) | Visual checks: palette/off-palette sampling, clipping & overlap, unused space. |
| [`tools/capture_screens.py`](tools/capture_screens.py) | Builds the real windows over a temp library and writes one PNG per screen into `docs/screenshots/` for the README gallery. Atomic writes, blank-capture refusal, needs an interactive desktop. |
| [`tools/build_icon.py`](tools/build_icon.py) · [`tools/verify_archives.py`](tools/verify_archives.py) · [`tools/tk_probe.py`](tools/tk_probe.py) | Miscellaneous development tools. |
| [`tools/auto_backup.py`](tools/auto_backup.py) · [`tools/compare_backups.py`](tools/compare_backups.py) · [`tools/create_shortcut.py`](tools/create_shortcut.py) · [`tools/restore_backup.py`](tools/restore_backup.py) · [`tools/review_backups.py`](tools/review_backups.py) · [`tools/run_tests_parallel.py`](tools/run_tests_parallel.py) | Backup management, shortcuts, parallel test runner. |
| [`tools/quality_gate.py`](tools/quality_gate.py) | Combined verification: ruff → bandit → pip-audit → vulture → mypy → pytest → OCR tests. Runs every check in one pass. |
| [`tools/ocr_test.py`](tools/ocr_test.py) | Captures all app screens via `capture_screens.py`, runs Tesseract OCR with multiple PSM modes on each image, verifies expected UI text, detects Python error dialogs / traceback windows via `pywinauto`, and analyzes UI layout via `OpenCV`. |
| [`tools/log_audit.py`](tools/log_audit.py) | Scans `logs/` for Python tracebacks, repeated warnings, artwork failures, Steam lookup errors, and other anomalies. Supports `--since`, `--level`, `--report json`. |
| [`tools/crash_recovery.py`](tools/crash_recovery.py) | Scans library for `.tmp`, `.partial`, `.journal`, `.lock` leftovers from crashed operations and removes them; reports space reclaimed. |
| [`tools/system_diagnostics.py`](tools/system_diagnostics.py) | One-command health check aggregating 7-Zip availability, crash recovery, dependency audit. |
| [`tools/screenshot_to_text.py`](tools/screenshot_to_text.py) | Renders PNG screenshots as Unicode braille cells with ANSI truecolor, plus ASCII mode, layout grid, element-density heatmap — terminal-based visual review when images can't be viewed directly. |
| [`tools/duplicate_detector.py`](tools/duplicate_detector.py) | Finds duplicate archives by normalized name + file size (case-insensitive); reports largest duplicates first. |
| [`tools/library_health_scan.py`](tools/library_health_scan.py) | Scans archives and reports matched/unidentified/oversized (>50 GB) health metrics. |
| [`tools/steam_match_confidence.py`](tools/steam_match_confidence.py) | Categorizes Steam match confidence as High (AppID in filename), Medium (identified name), Low (weak match), None (no match); lists archives needing manual review. |
| [`tools/archive_encryption_scanner.py`](tools/archive_encryption_scanner.py) | Detects encrypted/password-protected ZIP archives via general-purpose bit flag. |
| [`tools/ui_issue_tracker.py`](tools/ui_issue_tracker.py) | JSON-based UI issue tracking (off-screen, dead zones, misalignment, low contrast, missing text, overlap, spacing, colour). Persists issues to `docs/screenshots/live-captures/ui_issues/` with severity/status/location. |

---

## 🧪 tests

`runtime\python.exe -m pytest tests/ -q -p no:xdist --ignore=tests/test_frozen_build.py --ignore=tests/test_lifecycle.py --ignore=tests/test_artwork_render.py --ignore=tests/test_displayed_data.py --ignore=tests/test_category_evidence_panel_tests.py --ignore=tests/test_review_context_panels.py --ignore=tests/test_render_integrity.py --ignore=tests/test_real_workflow.py --ignore=tests/test_artwork_arriving_as_assets_is_still_artwork.py --ignore=tests/test_ui_geometry.py --ignore=tests/test_worker_updates_reach_the_ui_thread.py --cov=core --cov=services --cov=ui --cov=app --cov=utils` — expect `OK` with no new skips. PyInstaller is installed in the bundled runtime so the frozen-build test runs; any other skip is a bug.

Additional testing tooling installed in the bundled runtime:

| Tool | Role |
|------|------|
| `pytest-mock` | `mocker` fixture for cleaner mocking than `unittest.mock.patch` |
| `freezegun` | `freeze_time` decorator/context manager for deterministic time-based testing |
| `pytest-cov` | Code coverage reporting (`--cov=. --cov-report=term-missing`) |

| Test | Role | Key invariants |
|------|------|----------------|
| [`tests/tk_support.py:sandbox_app`](tests/tk_support.py) | Roots `AppConfig` in a temp tree; `close_root` cancels pending Tk `after` callbacks before `destroy()` so geometry tests don't leave `invalid command name _tick` noise. | Never construct the real app against the real `config/` in tests |
| [`tests/test_project_state_guard.py`](tests/test_project_state_guard.py) | Snapshots every file under `config/`, exercises `AppConfig`, `save()`, `remember_category()`, scan summary, undo journal, real window against a temp tree; fails if any byte or mtime moved under real `config/`. | `PROJECT_UNDER_TEST = None` → temp tree; `ROOT` → watch both tests fail and prove the guard works |
| [`tests/test_zero_skips.py`](tests/test_zero_skips.py) | AST scan of every test file; fails on any `unittest.skip`/`skipIf`/`skipUnless`/`expectedFailure`/`SkipTest`/`self.skipTest`. | Only exemption: `tests/test_frozen_build.py`'s `@unittest.skipUnless(HAS_PYINSTALLER)` |
| [`tests/test_platform.py`](tests/test_platform.py) | Bans `xdg-open`, `xdg-mime`/`mimeapps.list`, `flatpak`, `/proc/meminfo`, `/home/`, `/root/`, `/usr/bin`, Linux browser package names from production code strings; scans test code too. | Legacy `.desktop` filenames the app deletes are exempt |
| [`tests/test_dead_code.py`](tests/test_dead_code.py) | Asserts superseded names (`wait_for_cancel`, `CATEGORY_GENRES`, `ConfigurationError`, `ServiceError`, `_steam_link`, `STAGE_COST`, `_activity_wheel`) are gone; each entry documents what replaced it. | Each entry documents what replaced the removed name |
| [`tests/test_render_integrity.py`](tests/test_render_integrity.py) | Asks what a widget was told to paint rather than how big it is — catches panels that laid out correctly but rendered blank. | Widget-level rendering audit |
| [`tests/test_contrast.py`](tests/test_contrast.py) | A `TestCase`, not a script — the audit cannot quietly stop running. | Reports WCAG contrast ratios for every colour pair the app paints |
| [`tests/test_frozen_build.py`](tests/test_frozen_build.py) | Runs `build_frozen.main()` against a scratch tree; asserts exe lands inside bundle with `core/`, `services/`, `runtime/`, `runtime/7z.exe` present. | Because the app resolves its project root as `Path(__file__).resolve().parent` and walks it for those siblings |

A test that cannot run is worse than no test, because it is reported as present. `tests/test_displayed_data.py` imported a module that does not exist, so unittest collected it as one error and executed none of its 21 tests.

---

## 🔄 Proving a change

Every regression is proved by reverting its fix and watching the test fail, then restoring and watching it pass. Record the failure count, not just that it failed.

---

## 🔄 Data flow diagrams

The app runs one scan → review → organize → done flow per run. These diagrams show how data moves between layers.

### Scan → Review → Organize → Done

```mermaid
flowchart TD
    A[scan_view.py] -->|discovers archives| B[review_view.py]
    B -->|accept / skip / wrong match| C[organize_view.py]
    C -->|convert zip/rar → 7z| D[done_view.py]
    C -->|artwork download| E[artwork_view.py]
    D -->|catalog HTML| F[Game Library.html]
    B -->|steam lookup| G[services/steam_service.py]
    G -->|Steam storesearch API| H[(Steam Web API)]
    E -->|SteamGridDB API| I[(SteamGridDB)]
    C -->|move archives| J[library folder / Archive/]
```

### Scan phase internals

```mermaid
flowchart TD
    A[scan_view.py] --> B[services/library_service.py]
    B --> C[audit existing library]
    B --> D[scan library folder for archives]
    C --> E[normalize archive names]
    D --> E
    E --> F[services/steam_service.py]
    F --> G[Steam Store search / AppID match]
    G --> H[archive_service.py: identity cache]
    H --> I[review_view.py: show for accept/skip]
```

### Review → Organize flow

```mermaid
flowchart TD
    A[review_view.py] -->|accept| B[organize_service.py]
    A -->|skip| C[skip to Archive/]
    A -->|wrong match| D[reset steam match]
    B -->|category move| D2[library/<category>/<game>/]
    B -->|convert zip/rar → 7z| E[services/extract_service.py]
    E -->|write .sgo-extract-info| F[marker file beside archive]
    B -->|download artwork| G[services/artwork_service.py]
    G -->|primary/hero/logo/icon| H[assets/]
    B -->|write catalog| I[services/catalog_service.py]
    I -->|Game Library.html| J[library root]
```

---

## 🔧 Error handling patterns

Three mechanisms exist for surfacing problems; use the right one:

| Mechanism | When to use | Where |
|-----------|-------------|-------|
| `tkinter.messagebox` | User must see it now (missing library folder, no free space, wrong match) | `ui/review_view.py`, `ui/organize_view.py`, `ui/setup_window.py` |
| `core/logger.py` `AppLogger` | Background info that belongs in `logs/` (archive skipped, artwork failed, Steam lookup resolved) | All `services/` modules |
| `raise CancellationError` | User cancelled the run; unwind the worker cleanly | `app/controller.py`, `app/jobs.py`, `services/*` |
| `raise OrganizerError` | Unexpected but recoverable condition | `core/exceptions.py` |

**Never** `except Exception: pass` without logging or showing something — a swallowed exception leaves the user with a silent half-done run. Log at `WARN` or show a `messagebox` so the user knows something didn't happen.

---

## 🖼️ Artwork download flow

```mermaid
flowchart TD
    A[review_view.py] -->|accept game| B[services/artwork_service.py]
    B -->|check cache keyed by appid| C{cache hit?}
    C -->|yes| D[return cached assets]
    C -->|no| E[SteamGridDB API: hero / grid / logo / icon]
    E -->|download| F[cache under assets/<appid>/]
    F -->|10-day TTL| G[stale entries deleted on re-init]
    G -->|compose banner| I[services/banner_art.py]
    I -->|fallback: generated name-keyed banner| J[no flat grey cards]
    D -->|return| K[ui/artwork_view.py: display cards]
```

Artwork rules:
- **Primary**: one hero image per game
- **Additional**: grid, logo, icon, background variants
- **Cache**: keyed by Steam AppID, 10-day TTL, stale entries deleted on re-init
- **Fallback**: generated name-keyed banner so no card is ever a flat grey block

---

## 🎯 Review / accept / skip state machine

```mermaid
stateDiagram-v2
    [*] --> Unreviewed
    Unreviewed --> Accepted : accept() + category chosen
    Unreviewed --> Skipped : skip()
    Unreviewed --> WrongMatch : wrong_match()
    WrongMatch --> Unreviewed : reset + re-search
    Accepted --> Organized : organize() moves archive
    Accepted --> Reverted : undo_last() rollback
    Skipped --> Organized : archive moved to Archive/
    Organized --> [*]
    WrongMatch --> [*]
```

Decision rules:
- **Accept**: requires `steam.found == True`; writes category + Steam identity to `controller.remember_category()`
- **Skip**: moves archive to `Archive/` without Steam identity
- **Wrong Match**: resets `steam = SteamMatch()`, `decision.accepted = False`, `decision.skipped = False`, `category = "Unsorted"`; user re-searches

---

## 📡 Event bus pattern (`app/events.py`)

Progress and state changes are published on an event bus so the UI stays in sync without direct service-to-view coupling:

```mermaid
flowchart TD
    A[services/*] -->|publish| B[app/events.py: Event bus]
    B --> C[app/controller.py: dispatch to UI thread]
    C --> D[ui/* views: refresh list, progress, summary]
```

Events carry: screen name, archive, steam match, artwork, stage, message. UI views subscribe via `on_progress` / `on_verified` callbacks passed from `review_view.py` / `organize_view.py` into `controller.verify_all()` / `controller.organize()`.

---

## 🛑 Cancellation pattern (`CancellationError`)

Cancellation is cooperative, not forceful:

1. **Job creation**: `app/jobs.py:JobContext` holds a `threading.Event()` cancel flag
2. **Checkpoints**: long-running work calls `ctx.checkpoint()` which raises `CancellationError` if cancelled
3. **Propagation**: `CancellationError` bubbles up through all worker layers (`services/*`, `app/controller.py`) without being swallowed
4. **UI response**: cancel button sets state to `"stopping"`, worker exits on next checkpoint, `done()` callback runs with cancelled status

Never `except CancellationError: pass` — it must propagate so the run stops cleanly.

---

## 🗄️ Identity & normalization rules

| Rule | Behavior |
|------|----------|
| `identity_key` | Lowercase alphanumerics only — `"Ball x Pit Risen Ballbylon"` and `"ball.x.pit.risen.ballbylon"` match |
| Release group stripping | `tenoke-`, `dodi-`, `fitgirl-`, etc. stripped from start AND end of filename |
| Edition word stripping | `Ultimate Edition:`, `Director's Cut:`, `Game of the Year` stripped from start |
| Subtitle stripping | `Game Name - Subtitle` → `Game Name` |
| Leading article | `"The "`, `"A "`, `"An "` stripped for Steam search |
| `"X, The" → "The X"` | Steam Store index order preserved |

Identity keys are used to group multi-archive games (part1.zip + part2.zip → one `identity_key`) so accepting one accepts all.

---

## 🏷️ Category scoring rules (`core/suggest_category_with_evidence.py`)

Three passes determine the suggested category; highest score wins:

| Pass | Basis | Scoring |
|------|-------|---------|
| **Inferred keyword rules** | `title`, `description`, `tags` | Each category in `inferred` maps to keyword phrases. Matching text scores `priority` (default 82) + 3 bonus points per matching phrase. Tag/Steam-category matches score 38 and set `basis="tag"`. A category matching both text and tags keeps its higher text score. |
| **Steam genre scoring** | `genres` list | Each genre starts at 50 minus its index (earlier genres score higher). Genre-specific bonuses: +30 automation, +25 horror, +22 specificity terms (rogue, shooter, etc.), +18 if genre keywords also appear in title/description. "Indie" and "Casual" are penalized −30. `IGNORED_AUTO_CATEGORIES` (indie, early access, free to play, multiplayer, etc.) are skipped entirely. |
| **Standings fold** | All scored categories | Each category keeps only its best score. `best` = highest-scoring category; `runners_up` = next three by score descending then name ascending; `considered` = categories with score > 0. |

Evidence dict gives genre keywords an extra +18 when they appear in title/description text (used in the genre scoring pass).

If nothing scores, returns `("Unsorted", UNSORTED_EVIDENCE)` with `basis="fallback"`.

**Remembered-vs-suggested distinction:** The panel renders `Remembered as {decision.category}` — the remembered value is `decision.category`, not `suggested_category`. When they differ, the evidence line reads `Remembered as X instead`, clearly distinguishing what the user chose from what was suggested.

---

Identity keys are used to group multi-archive games (part1.zip + part2.zip → one `identity_key`) so accepting one accepts all.
