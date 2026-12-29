# Steam Game Organizer

[![Platform: Windows](https://img.shields.io/badge/platform-Windows-0078d4.svg?style=for-the-badge&logo=windows)](AGENTS.md)
[![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB.svg?style=for-the-badge&logo=python)](https://www.python.org/downloads/windows/)
[![Lint: ruff](https://img.shields.io/badge/lint-ruff-important.svg?style=for-the-badge)](ruff.toml)
[![Tests: pytest](https://img.shields.io/badge/tests-pytest-success.svg?style=for-the-badge)](tests/)
[![Security: bandit](https://img.shields.io/badge/security-bandit-red.svg?style=for-the-badge)](.github/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg?style=for-the-badge)](LICENSE)

> **One library. One catalog. One click to play.**  
> Scan `.zip`/`.rar`/`.7z` archives downloaded from outside Steam, match them to Steam's store metadata, organize into category folders, download artwork, and build a clickable HTML game catalog — all in one self-contained frozen `.exe`. **No Python, no 7-Zip, no installation** required on the machine that runs it.

---

## 🎯 What It Does — At a Glance

Steam Game Organizer turns a folder of loose game archives into a browsable, clickable Steam-like library on any Windows 10+ machine.

| Phase | What happens |
|-------|--------------|
| 🔍 **Scan** | Walks every category folder under your library root, finds every `.zip`/`.rar`/`.7z`, matches each archive against Steam's Store API (AppID, title, genres, tags, artwork) with confidence scoring — weak matches never override strong ones. |
| 📦 **Convert** | Rebuilds `.zip`/`.rar` archives as `.7z` using adaptive compression tuned to your free RAM. Smaller on-disk footprint, better compression. |
| 🗂️ **Organize** | Files each archive into `Category / Game — release date` folders with metadata, Steam shortcuts, and artwork sidecars. Duplicate sweep keeps the newest version, moves older copies to `Archive/` for review. |
| 🖼️ **Artwork** | Downloads Steam capsule/header/grid images and SteamGridDB portraits per AppID, with a 10-day expiry cache. Every card gets a banner — generated name-keyed art falls back so no card is ever a flat grey block. |
| 📖 **Catalog** | Generates a self-contained `Game Library.html` — embedded CSS + vanilla JavaScript, no build step, no external requests. Search, filters, category chips, sort orders, dynamic action cards (Play / Pick launcher / Mark installed / Extract / Open installer / Open extracted / Open source), and "already unpacked" badges. |
| ↩️ **Undo** | Every organize move is journaled. One Undo restores each archived file to its source — never deletes a folder the app didn't create. |

### What it does **not** do

- **Does not support piracy.** Use it only for games you own and have the right to organize. It does not provide — and does not explain — how to obtain games you do not own.
- **Does not need Steam installed.** It queries the Steam Store API at runtime — no Steam client required.
- **Does not delete games.** The app never deletes anything it didn't create. Leftovers move to `Archive/` for your review.

---

## 📸 Screens

Every screen below is a real capture of the running app, produced by `tools\capture_screens.py`. The library shown uses invented games and AppIDs.

### 1. Scan — what is in the library

<img src="docs/screenshots/scan.png" width="900" alt="Scan screen: library path, folder/archive/free-space counters, scan options, next-scan plan line">

Library path, archive/folder/free-space counters, scan options (*New Only*, *Convert ZIP/RAR to 7z*, *Download artwork*), and a "Next scan" line that spells out exactly what the current toggle combination will do before you press anything.

### 2. Scan in progress — live telemetry

<img src="docs/screenshots/scan-running.png" width="900" alt="Scan running: phase timeline, progress bar, current file, live activity feed">

Phase timeline (`cleanup_done` → `dedupe_done` → `repair_done` → `discover_done`), live progress bar, the archive currently being inspected, and an activity feed with timestamps — so a long scan over a multi-terabyte library shows what it's doing and how far it's got.

### 3. Review — verify the match before anything moves

<img src="docs/screenshots/review.png" width="900" alt="Review screen: archive list on the left, artwork and Steam metadata for the selected game on the right">

Each detected game shows its suggested category, matched AppID, confidence score, and artwork panel. Accept, override the category, or skip — the app never guesses; it only matches an archive to Steam when it's confident.

### 4. Organize — stage by stage

<img src="docs/screenshots/organize.png" width="900" alt="Organize screen: stage timeline, progress bar, live feed of extracting/compressing/converting events">

Each accepted archive moves through *organizing → extracting → compressing → converted*. The screen shows the active stage, the file being worked on, byte counts, and a rolling feed of completed steps — a 176-game / 244 GB run reads as progress, not a frozen window.

### 5. Artwork — every image that ships with the game

<img src="docs/screenshots/artwork.png" width="900" alt="Artwork screen: one card per organized game with its banner and asset files beside the folder">

One card per accepted game showing the cached banner, the folder it belongs to, and the exact asset filenames downloaded (`<prefix>_grid.jpg`, `<prefix>_hero.jpg`, `<prefix>_logo.jpg`, …).

### 6. Done — what actually happened, including failures

<img src="docs/screenshots/done.png" width="900" alt="Done screen: outcome banner, per-outcome sections, run report">

Games bucketed by outcome (*converted*, *already 7z*, *left as-is*, *filed under Archive/*, *failed*, *never converted*), each naming the games in it. Failures carry the archiver's own message and free space at the moment of failure. **Undo** restores everything the run moved.

### 7. The catalog page — your library as a clickable HTML shelf

<img src="docs/screenshots/catalog.png" width="900" alt="Game Library.html catalog page: hero statistics, category shelves, game cards with banner art and Extract buttons">

A single self-contained HTML file with relative paths — works when the library is copied to another drive or PC, opens from a file share without a server. Hero statistics, category shelves with their own banners, game cards with banner art + Extract buttons, search and filters (client-side only, no network calls).

### 8. Setup — configure folders before the first scan

<img src="docs/screenshots/setup.png" width="900" alt="Setup wizard: game library folder, app folder, extract folder inputs with validation">

The first-launch wizard (also reachable from **Setup** at any time) asks for three folders — game library, app folder, and extract destination — and validates each before saving. It also registers the `steamgameorganizer://` protocol handler under `HKCU` (per-user, no elevation needed) so the catalog's Extract buttons can launch the desktop app from your browser.

### 9. Batch Extract — extract multiple games together

<img src="docs/screenshots/batch-extract.png" width="900" alt="Batch Extract window: per-game row queue with progress bars and status badges">

`Extract all` / `Extract remaining` from the catalog confirm on evidence (archive count, total size, destination) before starting. Every game gets a row updated in place — state (Waiting / Extracting / Done / Failed / Already there), percent complete, bytes written, and a rolling feed — so a long run reads as progress, not a frozen window.

### 10. Extract Progress — single archive extraction live

<img src="docs/screenshots/extract-progress.png" width="900" alt="Extract progress dialog: archive name, destination, progress bar, current file, elapsed time">

A single-archive dialog shows the source archive, the destination folder, the archive currently being unpacked, percent complete, and elapsed time. Cancellation is honored between files, and the dialog always closes cleanly when the run finishes.

### 11. Extract Result — outcome and next actions

<img src="docs/screenshots/extract-result.png" width="900" alt="Extract result dialog: outcome banner, archive info, Show in Explorer / Copy path / Done buttons">

After extraction finishes, the result dialog shows whether it succeeded or failed, the archive name, where it went, and actions: **Show in Explorer** opens the destination folder, **Copy path** copies it to the clipboard, **Done** dismisses. On success the catalog is regenerated on a background thread so the card flips to "Unpacked" without waiting.

### 12. Review with category dropdown — override a match

<img src="docs/screenshots/review-category.png" width="900" alt="Review screen with category dropdown open, showing all available categories">

In Review, the category field is a dropdown of every library category. Opening it shows all options so you can override the suggested category before accepting — the app never guesses, it only applies what you confirm.

---

## 🚀 Getting Started

### Option A: Download a release (recommended — nothing to build)

1. **Open the releases page.**  
   https://github.com/smd3235/steam-game-organizer/releases
2. **Download the latest zip asset.**  
   `steam-game-organizer-<version>.zip`
3. **Extract the zip.**  
   Right-click → **Extract All**, or open in 7-Zip. Extract to somewhere permanent, e.g. `E:\Games\Steam Game Organizer\`.
4. **Launch.**  
   Open `dist\steam_game_organizer\` and double-click `steam_game_organizer.exe`.

That folder is **fully self-contained**: Python 3.13, Tcl/Tk, and 7-Zip all live inside its `runtime/` subfolder. Copy the whole folder to another Windows 10+ machine, a USB drive, or a borrowed hard drive — it runs the same way, nothing needs installing.

### Option B: Build the frozen exe from source

Requires Python 3.13, `ruff`, PyInstaller, and 7-Zip installed to `C:\Program Files\7-Zip`.

```powershell
# 1. Install tools
pip install ruff
runtime\python.exe -m pip install pyinstaller

# 2. Clone
git clone https://github.com/smd3235/steam-game-organizer.git
cd "steam-game-organizer"

# 3. Build
python tools\build_frozen.py

# 4. Run
dist\steam_game_organizer\steam_game_organizer.exe
```

### Option C: Run from source (development only)

```powershell
runtime\python.exe steam_game_organizer.py
```

---

## 🖥️ Running on Your Own Machine

### Step 1 — Get the app folder onto the machine

Download a release zip from GitHub and extract it, or copy `dist\steam_game_organizer\` from another machine. Place it somewhere permanent, e.g. `E:\Games\Steam Game Organizer\`.

### Step 2 — Launch the app

Open the folder and double-click:

```powershell
steam_game_organizer.exe
```

The app maximizes to full screen on start. On first launch it opens the setup wizard automatically.

### Step 3 — Complete the setup wizard

The wizard asks for three folders:

| Folder | What it is | Example |
|--------|------------|---------|
| 📁 **Game library** | Where your `.zip`/`.rar`/`.7z` archives live | `E:\Games\Steam Library` |
| 📁 **App folder** | Where this copy of the app lives | `E:\Games\Steam Game Organizer\dist\steam_game_organizer\` |
| 📁 **Extract to** | Where games are unpacked when you click Extract | `E:\Games\Extracted` |

The wizard validates each folder before saving. It also registers the `steamgameorganizer://` protocol handler under `HKCU\Software\Classes` (per-user, no administrator elevation needed) — this is what lets the catalog's Extract buttons launch the desktop app from your browser.

### Step 4 — Drive letters auto-resolve (borrowed drives)

If a borrowed drive got a different drive letter, the app auto-resolves `library_root` to the folder beside the app. The library always lives next to the app whatever drive letter the drive gets.

### Step 5 — Scan your library

Click **Scan**. The app walks every category folder, finds every archive, matches each against Steam's Store API, and builds a list of detected games.

### Step 6 — Review the detected games

Open **Review**. For each game: accept, override the category or Steam match, or skip.

### Step 7 — Organize the library

Click **Organize**. The app files each archive into `Category / Game — release date` folders, rebuilds `.zip`/`.rar` as `.7z`, writes metadata and Steam shortcuts, and downloads artwork. Every move is journaled so it can be undone.

### Step 8 — Open your catalog

Click **Open catalog** (or open `Game Library.html` directly). Every game card shows artwork, release date, developer, archive size, genre and tag chips, and action buttons: Play, Open in Steam, Open folder, Copy path, and Extract.

### Step 9 — Extract games (optional)

From any game card, click **Extract** to unpack to your chosen extract folder. The browser hands the request to the desktop app through the `steamgameorganizer://` protocol handler. You can also extract whole categories or the entire library with **Extract all** / **Extract remaining** — these confirm on evidence (archive count, total size, destination) before starting.

### Step 10 — Refresh catalog after external changes

If you add, remove, or rearrange archives outside the app, click **Refresh catalog** so unpacked badges re-check what's actually on disk.

---

## 📄 Game Library.html — The Catalog Page

`CatalogService.generate` writes `Game Library.html` plus `Game Library.status.js` beside your library root. It's a single self-contained HTML file (embedded CSS + vanilla JavaScript, no build step, no external requests).

### Browse and filter

- **Category rail on the left** with category → release year → recently added (7/14/30 day) → genre → tag chips. Counts beside each chip are counted from what's actually on disk.
- **Search box** filters against a per-card haystack (name, category, developer, publisher, archive, release date, description, genres, tags). Cards hide/show inline; category counts recount themselves as filters narrow.
- **Sort by Name / Newest / Oldest / Largest / Smallest / Recently added / Longest owned**, reordering each category's own grid.
- **Card-size preset** (small/medium/large) and **theme toggle** (dark/light), both saved to `localStorage`.
- **Keyboard**: `/` focuses search, `Escape` clears filters, `Home` goes to top, `Enter` commits a typed path box.

### Know the state of each game

| Badge | Meaning |
|-------|---------|
| 🟢 **Unpacked** | Archive unpacked into the configured destination folder |
| 🟡 **Needs install** | Unpacked but still an installer repack (payload in `Needs Install/`) |
| 🔵 **New version** | Unpacked but the archive on disk has changed since extraction |
| 🔴 **Installer** | Archive is an installer repack not yet unpacked |
| ⚪ **No Steam match** | No AppID found (card still shows artwork/archive/size/path buttons) |

### Open games, folders, and Steam

- **Card art link** → Steam store page, or nothing with a clear reason when there's no Steam match
- **Open in Steam** → `steam://run/<appid>` Steam client link
- **Open** → `steamgameorganizer://open-folder?path=<folder>` opens the game's folder in Explorer
- **Copy path** → copies the full archive path to the clipboard

### Extract games through the app

`file://` pages cannot open folders or run programs — every extract goes through a `steamgameorganizer://extract` link, which the browser hands to the desktop after a confirmation.

- **Single `Extract` per card**: source percent-encoded, destination taken from the typed box at click time (falls back to the first configured folder). No confirmation — one archive is small and reversible.
- **`Extract all` / `Extract remaining`**: confirmed on evidence (count, archive size, destination) before the run starts. Skip logic skips games already unpacked to the destination.
- **Multi-select mode**: reveal checkboxes, pick two or more games, extract them together as one `extract-multi://` batch.

### Setup and refresh

- **Set up on this PC** → `steamgameorganizer://setup`, carrying the typed folders so the wizard starts on them. A command-line fallback shows if the protocol never opened.
- **Refresh catalog** → `steamgameorganizer://refresh-catalog`: re-walks the library and rewrites the page so unpacked badges match what's actually on disk now.

---

## 🔧 Command-Line Flags

`steam_game_organizer.exe` (and the frozen exe) accepts these flags. CLI mode runs without a window — only the GUI launch creates one.

| Flag | What it does |
|------|--------------|
| `--setup` | Opens the three-folder setup wizard. Runs on first launch automatically when no `settings.json` exists. |
| `--uri steamgameorganizer://...` | Parses a `steamgameorganizer://` link — extract, extract-all, extract-multi, setup, open-extracted, play, pick-launcher, mark-installed, refresh-catalog, open-folder. Every field treated as hostile input. |
| `--version` | Prints the app name and exits. |
| `--diagnostics` | Runs environment diagnostics — Python version, 7-Zip availability, runtime paths. |
| `--health` | Runs a health check — verifies `runtime/7z.exe` presence, bundle layout, app integrity. |
| `--mock` | Uses the bundled mock Steam backend instead of live Steam Store API calls. Tests only; never ships to users. |

Examples:

```powershell
steam_game_organizer.exe --uri steamgameorganizer://refresh-catalog
steam_game_organizer.exe --health
steam_game_organizer.exe --version
steam_game_organizer.exe --setup
```

---

## 🔍 Extraction Markers (`.sgo-extract-info`)

Every archive the app extracts gets a `.sgo-extract-info` sidecar file written next to the extracted content. It records:

- Archive size and mtime at extraction time
- Extracted root folder path
- `needs_install` flag (true if the archive unpacked to a Windows installer layout)
- `launch_target` — the resolved playable `.exe` path, if launcher discovery found one
- `setup_done` / `installed_at` — persisted across re-extract

These markers let the catalog badges and batch planner skip games already unpacked, and let **Play** actions launch the right executable without re-scanning.

### Launcher discovery

Conservatively scans the extracted root (max depth 3, 250 candidates) for playable `.exe` files, filters installers/uninstallers/crash handlers/redistributables/helper tools, scores by depth/name/size, and returns a ranked list for your choice via **Pick launcher**. The chosen `launch_target` persists to `.sgo-extract-info` and subsequent **Play** actions use it.

---

## ↩️ Undo Journal

Every organize move is journaled to `config/last-organization.json`. One Undo:

- Restores each archived file to its source folder
- Prunes only folders this run created into `Archive/` (never deletes a folder it didn't make)
- Moves empty categories left behind by re-categorisation to `Archive/` for review

---

## 🔁 Drive Letter Resolution & Moving PCs

When the stored library path doesn't exist on this machine (e.g., a borrowed HD got a different drive letter), `AppConfig` auto-resolves `library_root` to the folder beside the app. The library always lives next to the app whatever drive letter the drive gets.

Extract folders are kept as stored — re-point them through the Setup wizard rather than having a path silently rewritten.

To fully re-point folders on a new machine:

1. Launch the app — the library auto-resolves to the folder beside the app
2. Open `Game Library.html` and click **Set up on this PC** to re-point game folder and extract destination
3. Click **Refresh catalog** so unpacked badges re-check disk against the new layout

---

## 🏗️ Repository Layout

```mermaid
flowchart TD
    subgraph "Source (committed to git)"
    S1[AGENTS.md]
    S2[ARCHITECTURE.md]
    S3[project_overview.md]
    S4[CHANGELOG.md]
    S5[README.md]
    S6[steam_game_organizer.py]
    S7[app/]
    S8[core/]
    S9[services/]
    S10[ui/]
    S11[utils/]
    S12[tests/]
    S13[tools/]
    end

    subgraph "Built / runtime (gitignored)"
    R1[dist/ - frozen exe output]
    R2[build/ - intermediate files]
    R3[runtime/ - Python 3.13 + 7-Zip]
    end

    subgraph "User state (gitignored)"
    U1[config/ - settings]
    U2[cache/ - artwork]
    U3[logs/ - run logs]
    U4[backup/ - 7z backups]
    end

    style S1 fill:#e1f5fe,stroke:#01579b
    style R1 fill:#bbf,stroke:#333
    style U1 fill:#fff3e0,stroke:#e65100
```

```
steam-game-organizer/
├── AGENTS.md              # Operating instructions: build, test, lint, run
├── ARCHITECTURE.md        # Module map and service inventory
├── project_overview.md    # App purpose, data flow, key decisions
├── CHANGELOG.md           # Dated change log
├── README.md              # This file
├── steam_game_organizer.py# Entry point (CLI + GUI launcher)
├── steam_game_organizer.spec  # PyInstaller spec
├── ruff.toml              # Lint contract
├── app/                   # GUI application layer
├── core/                  # Config, constants, models, logger, state, URI actions
├── services/              # 13 business services
├── ui/                    # PySide6/Qt windows, widgets, theme, palette
├── utils/                 # Filename utils, formatting, treewalk, desktop
├── debug/                 # Diagnostics
├── tests/                 # 30+ test modules (739 tests)
├── tools/                 # build_frozen.py, bundle_runtime.py, protocol handler, audits
├── assets/                # icon.ico, icon.svg
├── config/                # User settings (excluded from git)
├── cache/                 # Artwork cache (excluded from git)
├── logs/                  # Timestamped run logs (excluded from git)
├── backup/                # Timestamped 7z backups (excluded from git)
├── dist/                  # Frozen build output (excluded from git)
├── build/                 # Intermediate build files (excluded from git)
└── runtime/               # Vendored Python 3.13 + 7-Zip (excluded from git)
```

`runtime/`, `dist/`, `build/`, `cache/`, `logs/`, `config/`, and `backup/` are excluded by `.gitignore`. Rebuilding from source restores defaults; `tools\build_frozen.py` preserves `config/`, `cache/`, and `logs/` across rebuilds. `runtime/` must ship — nothing a user's PC needs is installed, so a `.gitignore` entry or build step that drops `runtime/` breaks every copied folder. `.gitignore` deliberately has no entry for it.

---

## 🔧 Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Frozen exe won't start | `runtime/7z.exe` missing from bundle | Rebuild with `python tools\build_frozen.py` — it verifies `runtime/7z.exe` before reporting success |
| `Extract` links do nothing from browser | Protocol handler not registered | Run `python tools\install_protocol_handler.py` once |
| Library path shows as missing | Drive letter changed on this machine | Auto-resolves on next launch; click **Set up on this PC** to re-point |
| Game badge says "Unpacked" but folder is empty | Badge decided at generation time | Click **Refresh catalog** to re-scan disk |
| Steam match not found | Archive title doesn't match store data | Override in Review; the app never guesses — it only matches when confident |
| `runtime/` folder missing after clone | `runtime/` is gitignored | Build it once with `tools\bundle_runtime.py` then `tools\build_frozen.py` |
| Write fails with `PermissionError` | OneDrive or indexer holding a settings file | Atomic writes retry on `PermissionError`; close OneDrive-synced folders and retry |
| Stale artwork / missing banners | Artwork cache expired or stale entries | Stale cache entries delete on re-init; re-run artwork download |
| Archive reports "no archiver" | `runtime/` lifted out of `_internal/` failed | Rebuild with `python tools\build_frozen.py`; the lift step puts `runtime/` beside the exe |

---

## ❓ FAQ

**Q: Does this support pirated games?**
A: No. The app does not support or condone piracy. Use it only for games you own and have the right to organize.

**Q: Does it need Steam installed?**
A: No. It queries the Steam Store API at runtime — no Steam client required.

**Q: Can it run on a machine without Python?**
A: Yes. The frozen exe bundles Python 3.13 and 7-Zip inside `runtime/` (Tcl/Tk ships as part of the Python 3.13 bundle; the app itself uses PySide6/Qt and does not require Tcl/Tk).

**Q: Will it delete my games?**
A: No. The app never deletes anything it didn't create. Empty categories and re-categorized leftovers are moved to `Archive/` for review.

**Q: Can I undo an organize run?**
A: Yes. Every organize move is journaled to `config/last-organization.json`; one Undo restores archives to their sources.

**Q: Does it work on other drives/machines?**
A: Yes. Drive letters auto-resolve when the stored library path doesn't exist on the current machine, and extract folders are re-pointed through the Setup wizard.

**Q: Is my data sent anywhere?**
A: No. Steam metadata is queried from the live Steam Store API at runtime; nothing is uploaded or shared.

**Q: What's in `runtime/`, and can I delete it?**
A: `runtime/` is the vendored Python 3.13 + Tcl/Tk + 7-Zip that makes the frozen exe self-contained. Do not delete it — nothing a user's PC needs is installed, and without it extraction reports no archiver.

---

## 📊 Project Status & Public Readiness

**Status: Ready for public release**

- **Code quality**: Clean lint (`ruff check .` passes), comprehensive test suite (739 tests, 0 functional failures). Every test module is a `TestCase`, so discovery actually runs its tests.
- **Build pipeline**: Frozen exe builds successfully with PyInstaller via `tools\build_frozen.py` — an onedir build. The lift step moves `core/`, `services/`, `ui/`, `utils/`, `app/`, `debug/`, `tools/`, `assets/`, `runtime/` out of `_internal/` into the bundle root.
- **Documentation**: Comprehensive README (this file), AGENTS.md operating instructions, ARCHITECTURE.md module map, project_overview.md data flow, CHANGELOG.md with dated entries.
- **Security & privacy**: URI validation and path safety checks in `core/uri_actions.py` — every field treated as hostile input, source must resolve inside the configured library root, destination must not sit inside a system folder or the library itself. Protocol handler registered under `HKCU` (per-user, no elevation).

### If made public

- **Download and read access only** — can download source code, read it, and build locally
- **No write access** — cannot push changes or modify the project on GitHub
- **Collaborator access** — can be added individually through GitHub Settings → Collaborators

---

## ⚖️ License

Add a license here if you want others to reuse or modify the code. Without one, all rights are reserved by default.

> **If this project is made public:** others have **download and read access only**. They can download the source code, read it, and build it locally for their own use. They do not have write access to the repository, cannot push changes, and cannot modify the project on GitHub.

---

## 📦 Bundled Runtime Components (`runtime/`)

`runtime/` is built locally by `tools\bundle_runtime.py` and is **not committed to git** — it's rebuilt from your own machine when you set up or rebuild the frozen exe. It contains third-party software, each under its own license:

| Component | License | Notes |
|-----------|---------|-------|
| 🐍 Python 3.13 + Tcl/Tk | PSF License v2 | Permissive. Copyright notice retained in `runtime\LICENSE.txt`. |
| 🗜️ 7-Zip (`7z.exe`) | GNU LGPL + unRAR restriction | Permissive for use; LGPL source-offer obligations apply if you redistribute modified binaries publicly. |
| 🖼️ Pillow | HPND | Permissive. Copyright notice retained. |
| 🪟 Microsoft VC++ redistributable | Microsoft | Windows only; don't alter notices or imply endorsement. |

`tools\bundle_runtime.py` writes a `THIRD-PARTY-NOTICES.txt` into `runtime/` with attribution for Python, 7-Zip, and Pillow.

---

## 🔗 Quick Links to Key Code

| Area | File | What it does |
|------|------|--------------|
| Entry point | [`steam_game_organizer.py`](steam_game_organizer.py) | CLI + GUI launcher, protocol-handler target |
| Config | [`core/config.py`](core/config.py) | `AppConfig` — reads/writes `config/settings.json` atomically |
| URI actions | [`core/uri_actions.py`](core/uri_actions.py) | `steamgameorganizer://` scheme, hostile-input validation |
| Catalog service | [`services/catalog_service.py`](services/catalog_service.py) | Generates `Game Library.html` + `Game Library.status.js` |
| Catalog status | [`services/catalog_status.py`](services/catalog_status.py) | Marker helpers, launcher discovery, status file |
| Extract service | [`services/extract_service.py`](services/extract_service.py) | Finds `7z.exe`, performs extraction, writes `.sgo-extract-info` markers |
| Batch extract | [`services/batch_extract_service.py`](services/batch_extract_service.py) | Queues hours of 7z work with visible progress window |
| Organizer service | [`services/organizer_service.py`](services/organizer_service.py) | Category moves, `.zip`/`.rar` → `.7z` conversion |
| Rollback service | [`services/rollback_service.py`](services/rollback_service.py) | Undo journal from `config/last-organization.json` |
| Main window | [`ui/main_window.py`](ui/main_window.py) | Single-window workflow shell with left nav rail |
| Build frozen | [`tools/build_frozen.py`](tools/build_frozen.py) | PyInstaller onedir pipeline |
| Protocol handler | [`tools/install_protocol_handler.py`](tools/install_protocol_handler.py) | Registers `steamgameorganizer://` under `HKCU` |

---

## 📚 Contributor Documentation

If you plan to modify code, read [`AGENTS.md`](AGENTS.md) first — it's the operating manual for contributing and contains the mandatory Change Workflow, Definition of Done, and rules every change must satisfy.

| Doc | What it covers | Link |
|-----|----------------|------|
| **AGENTS.md** | Build, test, lint, run, commit, push — Windows only | [`AGENTS.md`](AGENTS.md) |
| **ARCHITECTURE.md** | Module map, service inventory, wiring diagrams | [`ARCHITECTURE.md`](ARCHITECTURE.md) |
| **project_overview.md** | What the app does, data flow, key decisions, catalog mechanics | [`project_overview.md`](project_overview.md) |
| **CHANGELOG.md** | Dated change log (newest first) | [`CHANGELOG.md`](CHANGELOG.md) |

### GitHub CI

Every push and pull request runs `tools\quality_gate.py` via GitHub Actions:

| Step | Tool | Fails the gate? |
|------|------|-----------------|
| 1 | ruff lint check | Yes |
| 2 | bandit security scan (medium+) | Yes |
| 3 | pip-audit dependency vulnerability check | Yes |
| 4 | vulture dead code scan | No (advisory only) |
| 5 | mypy type check | Yes |
| 6 | pytest suite with coverage | Yes |
| 7 | OCR UI tests (all screens, error windows) | Yes |

### Pushing Changes

Every change goes through the full quality gate before it lands on `main`. Push to a feature branch and open a pull request:

```powershell
git checkout -b feature/your-change
# ... edit files ...
git add <changed-files>
git commit -m "type(scope): short summary"
git push origin feature/your-change
```

CI runs `tools\quality_gate.py` on every push and pull request (ruff, bandit, pip-audit, vulture, mypy, pytest, OCR). All checks must pass before merging.

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the complete contributor workflow, commit message conventions, and Definition of Done.

---

> **Built for Windows.** One library, one catalog, one click to play.
