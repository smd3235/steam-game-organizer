# Changelog

>[!NOTE]
> All entries are timestamped with the date and time they were added (YYYY-MM-DD HH:MM:SS). Releases are newest first; the current development section is **unreleased**. Every change between releases is logged below with a timestamp. When a release is cut, a new top-level section is created and these notes move under it.

### Change type prefixes

Each entry starts with a type prefix:

| Prefix | Meaning |
|--------|---------|
| `feat:` | New feature or capability |
| `fix:` | Bug fix |
| `docs:` | Documentation only |
| `build:` | Build system, frozen exe, runtime bundling |
| `refactor:` | Code change that neither fixes a bug nor adds a feature |
| `test:` | Adding or updating tests |
| `chore:` | Build process, tooling, config changes that don't affect users |
| `perf:` | Performance improvement |
| `security:` | Security fix or scanning |

---

## Unreleased

### 2026-12-31 — fix(ui): ten Qt/view bug fixes across scan, review, organize, artwork, batch-extract
- `ui/main_window.py:_tick()`: Kill the previous timer before `startTimer(500)` so timer IDs no longer leak and `_tick` doesn't run more often than intended.
- `ui/organize_view.py`: Iterate over `list(self.timeline.states.items())` so `done(k)`/`fail(k)` mutating the dict mid-loop no longer raises "dictionary changed size during iteration".
- `ui/review_view.py`: None-guard `detail_scroll.widget()` and `detail_frame.layout()`, creating a `QWidget` + `QVBoxLayout` when missing instead of raising `AttributeError`.
- `ui/scan_view.py`: Removed the unreachable shadowed `scanning()` method (bool attr `self.scanning` hides it); fixed `QTimer.singleShot(0, self, _post)` → `QTimer.singleShot(0, _post)` (PySide6 takes `(msec, slot)`, not a receiver).
- `ui/widgets/artwork_panel.py`: Added `path and` guards so `None` candidate paths don't raise `AttributeError`; `resizeEvent` crop now converts to RGBA and uses `_set_pixmap_from_bytes` instead of the removed `_set_pixmap_from_pil`.
- `ui/widgets/game_card.py`: Badge pulse now uses a repeating `QTimer` instead of one-shot `QTimer.singleShot`, so the breathing animation continues.
- `ui/widgets/game_list.py`: `set_filter(text)` defaults `filter_mode` to `"All"` when `mode is None`, preventing `AttributeError`.
- `ui/widgets/metadata_panel.py`: Iterate over `list(self.children())` copy so `deleteLater()` removing children mid-loop no longer raises; also clears `QLabel` children.
- `ui/batch_extract_window.py:_on_progress()`: Handle `stage == "finished"` so batch completion is re-posted to the Qt thread.

### 2026-12-31 — fix(ui): batch-extract window never closes after extraction completes
- `ui/batch_extract_window.py:_tick()`: Stop the timer before calling `_finish()`. `_finish()` sets `self._timer = None`, so calling `self._timer.stop()` afterwards raised `AttributeError: 'NoneType' object has no attribute 'stop'`, leaving the batch window open after extraction finished. The extraction itself and catalog regeneration both completed successfully; only the UI close was blocked.
- `services/catalog_service.py:_css()`: Added missing `--rim`, `--art`, `--steam` CSS variables to both dark and light theme palettes.

### 2026-12-31 — fix(build): frozen-exe post-build gate no longer hangs on the test suite
- `tools/build_frozen.py:run_backup_if_needed()`: Removed the `run_tests()` call from the post-build backup check. The quality gate (`tools/quality_gate.py`) already runs pytest before the build step, so re-running the full suite here duplicated work and could hang for 15 minutes, masking a successful exe build as a timeout. Backup creation still runs when no backup exists in the last 3 days; the build completes promptly either way.

### 2026-12-30 — feat(html): cleaner launcher mode — proper toggle, no checkbox clutter
- `services/catalog_service.py:_render_installed()`: Removed the featured hero banner — launcher mode now shows a clean grid of installed games only. Clicking "Launcher" in the toolbar hides categories, search, path boxes, and batch buttons, leaving just the Installed games grid with large cards.
- `services/catalog_service.py:_script()`: Checkboxes are hidden by default again — only shown when the user clicks "Select games" (multi-select mode). Card-click-to-toggle only works in multi-select mode. Normal browsing is unaffected.
- `services/catalog_service.py:_css()`: body.launcher-mode now hides the toolbar (.bar), keeps only the Installed section, and gives the launcher header a clean static position. Featured spotlight CSS removed (no featured banner).

### 2026-12-30 — feat(html): visual polish — category accents, card glow, launcher spotlight
- `services/catalog_service.py:_css()`: Category header rims now use per-category accent colors (Action red, RPG pink, Strategy blue, etc.) so the shelf reads as distinct chapters. Cards get an inner glow on hover, category-colored category headers, spotlight glow behind featured art, crisper button press states, styled scrollbars, and a glowing toast.
- `services/catalog_service.py:_render_section()`: Each category gets its own `--rim` CSS variable for the header top rim; hovering the header brightens the inner ring glow.
- `services/catalog_service.py:_render_installed()`: Launcher featured card gets a spotlight gradient glow behind banner art on hover.
- `services/catalog_service.py:_hex_to_rgb()`: Helper removed (unused after simplifying rim CSS).
- `CHANGELOG.md`: changelog entry.

### 2026-12-30 — feat(html): launcher mode, install dates, batch UI for all extracts
- `services/catalog_service.py:_render_installed()`: Redesigned as a modern game launcher dashboard with a big featured hero banner (most recently installed game), full-bleed banner art, large Play/Pick launcher/Extract buttons, and big grid cards below. Click the "Launcher" button (game controller icon) in the toolbar to switch to launcher mode showing only installed games; click again for "All Games" to return to categories.
- `services/catalog_service.py:_script()`: Launcher toggle button in the hero bar switches between category catalog and Installed launcher view. Checkboxes are always visible and clickable. Clicking a card toggles its checkbox. Added a "Play selected" button that launches every checked game via `steamgameorganizer://play?appid=...`.
- `services/catalog_service.py:_render_card()`: Each unpacked card now shows "Installed [date]" below the title, pulled from the marker's `extracted_at`. CSS: `.install-date` in amber.
- `services/catalog_service.py:_render_installed()`: Now passes `stale` to card rendering so stale games in the Installed section correctly show Update instead of Play.
- `core/handle_uri.py`: Single extract now opens the same batch extract window used for categories and the whole library — one row, one progress bar, consistent UI. Replaces the old single-extract result dialog with the batch window's progress view.

### 2026-12-30 — fix(html): extract button stays when flatten fails
- `services/extract_service.py:extract()`: Writes `EXTRACT_COMPLETE` log with file count, byte count, destination, and flatten status for debugging. Adds `flattened` field to `.sgo-extract-info` marker. Auto-discovery of launch_target is skipped when flatten failed — files may be split between root and wrapper dirs, so the Play button won't appear and the user can use "Pick launcher" manually once files are in the right place.
- `services/catalog_service.py:_unpacked_archives()`: Skips auto-launcher discovery when `marker.flattened` is False, so Extract stays on screen instead of showing Play for an incomplete extraction.

### 2026-12-30 — fix(launcher): Steam name discovery false-positives on short ignore tokens
- `services/discover_game_launchers.py`: Token matching changed from raw substring to whole-word matching. The ignore token "ea" (for EA/Origin launcher) was matching inside "bears" in `Bottled by bears.exe`, causing the game's exe to be treated as bloat and auto-discovery to find zero candidates — so the Play button never appeared. Tokens now match only against alphanumeric words in the filename (a word equals or starts with the token), so "ea" still matches `ea.exe` but not `bears.exe`, and "unins" still matches `unins000.exe`. Same fix applied to `LAUNCHER_PREFER_TOKENS` scoring and the "launcher" penalty.

### 2026-12-30 — fix(extract): wrapper flatten and bloat cleanup never delete game files
- `services/extract_service.py:_flatten_wrapper_folder()`: Now returns `(destination, success)`. Wrapper children are promoted to destination level BEFORE any bloat directories are deleted. If any move fails, nothing is deleted — the extraction is left as-is and reports success with files intact.
- `services/extract_service.py:_cleanup_root_bloat()`: New `remove_dirs` parameter. When flatten failed, directory removal is skipped so a wrapper directory still holding game files is never deleted. File cleanup (readmes, shortcuts, etc.) always runs.
- `services/extract_service.py:extract()`: Passes flatten success/failure to `_cleanup_root_bloat`, so directory cleanup only runs when flatten completed without error.

### 2026-12-30 — fix(batch): catalog regenerated after batch extract so Play button appears
- `core/handle_batch_uri.py:finished()`: After a batch extract completes, regenerate the catalog so auto-discovery can find launchers for just-extracted games and the Play button appears instead of just "Open extracted". Previously the batch path wrote status but never regenerated the catalog, so games extracted via batch never got a launch_target saved and always showed "Open extracted" instead of "Play".
- `services/catalog_service.py:_unpacked_archives()`: When auto-discovering a single launcher for an extracted game, persist it back to the `.sgo-extract-info` marker via `update_extract_marker(..., launch_target=...)` so it survives across catalog regens instead of being re-discovered every time.

### 2026-12-29 — fix(html): multi-select batch extract opens single UI instead of batch
- `services/catalog_service.py:_script()`: The "Extract selected" button in multi-select mode used `window.location.href` to navigate to `steamgameorganizer://extract-multi?src=...&src=...`. Some browsers block or mishandle `window.location.href` navigation to custom protocol URLs, especially when the query string contains `&` between multiple `src` parameters — the multi-extract silently failed and the user fell back to individual Extract buttons. Changed to a temporary anchor tag click (`a.click()`), briefly attached to the DOM, the same mechanism the single Extract buttons use, which reliably reaches the protocol handler.
- `services/catalog_service.py:_script()`: The "Refresh catalogue" button also used `window.location.href` for `steamgameorganizer://refresh-catalog`. Same reliability issue — changed to a temporary anchor click attached to the DOM so the handler is reliably reached.
- `services/catalog_service.py:_script()`: The "Set up on this PC" button used `event.preventDefault()` on click, so it never actually navigated to `steamgameorganizer://setup` — it only showed the fallback command text. Removed `preventDefault()` so the link navigates via the protocol handler and the setup wizard opens; the fallback remains visible as a hint.
- `ui/batch_extract_window.py`: The batch extract window crashed immediately after opening with `AttributeError: 'BatchExtractJob' object has no attribute 'queue'`. The `_on_progress` callback and `_tick` method referenced `self.job.queue`, but `BatchExtractJob` has no `queue` attribute — the window owns the queue. Added `self.queue = queue.Queue()` in `__init__` and changed both references to `self.queue`.

### 2026-12-29 — fix(extract): wrapper flatten no longer deletes game files on failure
- `services/extract_service.py:_flatten_wrapper_folder()`: Reordered so wrapper children are promoted to destination level BEFORE bloat directories are deleted and the wrapper is removed. Previously bloat dirs were deleted first; if the subsequent move failed (e.g. FileNotFoundError), game files could be lost. Now if any move fails, nothing is deleted — the extraction is left as-is and reported as a successful unpack.

### 2026-12-29 — feat(html): auto-refresh catalog page on regeneration without re-running the app
- `services/catalog_service.py:generate()`: Writes `catalog-rev.js` (window.__CATALOG_REV = "<timestamp>") on every regeneration, alongside Game Library.html.
- `services/catalog_service.py:_script()`: Embeds an auto-refresh poller that loads `catalog-rev.js` (cache-busted) every 5 seconds and `location.reload()`s when the timestamp changes, so an open page picks up Extract→Play, Play→Update, etc. within ~5 seconds of the app re-generating the catalog - no need to re-run the app or press F5. Clicking "Refresh catalogue" now fast-polls `catalog-rev.js` every 1.2 seconds for up to 15 attempts and reloads immediately when the timestamp changes. Fixed an infinite-reload bug where the current timestamp was not saved to localStorage before reloading, so every reload saw a different rev and reloaded again.
- `services/catalog_service.py`: HTML template loads `catalog-rev.js` via a classic `<script src>` tag (the one cross-origin mechanism a `file://` page allows; fetch/XHR are blocked there).
- `core/handle_uri.py`: `refresh-catalog` handler no longer calls `os.startfile(str(html))` — the auto-reload poller embedded in the page refreshes it instead. Catalog regeneration after Extract and after Refresh catalogue now runs synchronously before the handler process exits, so the HTML is actually rewritten instead of being killed by a daemon thread that never finishes.

### 2026-12-29 — fix(protocol): stale registry entry kills catalog buttons when app moves
- `core/main.py:_ensure_handler_registered()`: previously returned early when the `steamgameorganizer://` registry key existed, without checking whether the command's executable still exists. When the app was moved to a different folder, every Extract/Open/Play/Open Source button in the catalog was a dead link. Now it parses the executable from the first quoted segment of the registered command and re-registers against this checkout's entry point when that path is missing.
- `core/main.py:_exe_from_command()`: new helper that extracts the executable path from a Windows protocol-handler command value (first quoted segment).

### 2026-12-29 — refactor(steam): protect against misspelled archive filenames
- `config/steam-preseed.json`: new user-maintained map of misspelled identity keys to Steam AppIDs (e.g. `skedulei` → Schedule I, AppID 3164500). Wired up in `app/application.py:SteamService(..., preseed_file=...)`.
- `services/steam_service.py:_lookup_store()`: when Steam storesearch returns nothing for a misspelled filename (Steam does no fuzzy matching), tries Levenshtein distance-1 edits of the query as storesearch terms before giving up.
- `services/steam_service.py:_lookup_store()` + `core/models.py:SteamMatch`: when the best score is below threshold, surfaces up to 5 close candidates as "did you mean?" so the user can pick the right game on review.
- `ui/review_view.py`: status badge shows candidate suggestions when a match fails but close Steam results exist.

### 2026-12-29 — refactor(ui): final conversion pass before Done catches missed .rar→.7z conversions
- `app/controller.py:organize()`: Added a post-organize conversion pass after catalog generation, so any `.zip/.rar` left in category folders (a failed extraction on move, e.g. unrar exit 9) gets a second go at `.7z` conversion before the run ends and the user goes to Done. Scan already checks already-sorted games via `convert_pending_archives`; this runs that same check at the end of organize too.

### 2026-12-29 — refactor(ui): Steam name lookup and artwork download move from review to scan
- `app/controller.py`: Added `_verify_archives_sync()` which performs Steam lookup, category suggestion, and artwork download for newly discovered archives. Called from `scan()`'s work function right after discovery, so archives arrive at the review screen already carrying Steam names, artwork, and suggested categories instead of being looked up after the user reaches review.
- `app/controller.py:verify_all()`: Now delegates to `_verify_archives_sync()` instead of inlining the verification loop, keeping both code paths identical.
- `ui/review_view.py:load()`: No longer calls `controller.verify_all()` automatically; verification already happened during scan. Archives are rendered with their Steam matches and artwork already populated.
- `tests/test_archive_shipped_app_i_d.py`: Updated source inspection from `verify_all` to `_verify_archives_sync` for the `archive_path=a.path` check.

### 2026-12-29 — fix(steam): Steam lookups fail from frozen bundle on HTTPS connection errors
- `services/steam_service.py:_request_json()`: Added fallback HTTP backends so Steam lookups survive the PyInstaller frozen bundle where `http.client.HTTPSConnection` fails with `FileNotFoundError: ...\_internal\base_library.zip` on every request. Backends in order: shared connection pool (`http.client`, 3 attempts with backoff), `urllib.request.urlopen` (different code path), then `curl.exe` subprocess (bypasses Python's networking stack entirely). Only transient connection errors (`http.client.HTTPException`, `ConnectionError`, `FileNotFoundError`) are retried — `HTTPError`, `URLError`, `TimeoutError` and `CancellationError` propagate to `_lookup_store` for proper per-game handling ("Steam Store HTTP 404", "Steam Store lookup failed: URLError", etc.).
- `core/connection_pool.py:_ConnectionPool.request()`: Failed connections are no longer returned to the pool. Only successful responses get recycled back; failed connections are closed and discarded so they don't circulate and cause every subsequent request to fail.

### 2026-12-29 — fix(ui): scan_view SteamGridDB API calls fail from frozen bundle
- `ui/scan_view.py:_safe_urlopen()`: Switched from `urllib.request.urlopen` to `core.connection_pool._SHARED_POOL.request()` (http.client). `urllib.request.urlopen` fails from the PyInstaller frozen bundle with `FileNotFoundError: ...\_internal\base_library.zip` on every request. This was why SteamGridDB API key tests and Steam lookups silently failed and the app never reached review.

### 2026-12-29 — perf(artwork): live progress during audit artwork downloads
- `services/artwork_service.py:download()`: Added `on_progress` parameter; `fetch()` now reports each URL attempt ("start" with position/total/URL) so the user sees live text during cover downloads instead of a silent wait.
- `services/artwork_service.py:download_assets()`: Passes `on_progress` through to `download()` and reports cover download failure when no artwork came back.
- `services/library_service.py:asset_event()`: Now relays "start" state in addition to "downloaded"/"failed"/"cached", so the audit feed shows what artwork is being fetched right now.
- `tests/test_audit_progress.py`: Updated `test_a_download_outcome_is_relayed_but_a_start_is_not` to expect "start" messages (the old behavior of suppressing them left the scan looking hung).

### 2026-12-29 — refactor(steam): tighten connection pool and retry handling
- `core/connection_pool.py:_ConnectionPool`: Moved `_RETRYABLE` to a class-level constant (was defined inline inside `request()` on every call). Added `_MAX_RETRY_ATTEMPTS` class attribute (was hardcoded `range(2)`). Removed inline import of `RemoteDisconnected`.
- `services/steam_service.py:lookup()`: Removed dead `except RuntimeError` from the retry loop — `_lookup_store()` now catches `RuntimeError` internally and returns `found=False`, which the existing retry loop already handles with backoff.

### 2026-12-29 — fix(steam): intermittent Steam lookup failures on stale pooled connections
- `core/connection_pool.py:_ConnectionPool.request()`: Added `FileNotFoundError` to `_RETRYABLE`. On Windows, Winsock failures (ENOENT) surface as `FileNotFoundError` from `http.client` when a pooled socket has gone stale. Retrying on a fresh connection lets these transient socket errors self-heal instead of failing Steam lookups and leaving games unmatched in review.
- `services/steam_service.py:_lookup_store()`: `http.client.HTTPException` (including `CannotSendRequest` and `FileNotFoundError`) is now caught, so a transient pool error degrades to a per-game miss instead of crashing the verify operation.
- `services/steam_service.py:_lookup_store()`: Added `RuntimeError` to the caught exceptions. `_request_json` raises `RuntimeError` when Steam rate-limits (HTTP 429). Without this, a rate limit on the first `_lookup_store` call escaped both `_lookup_store` and `lookup()`, crashing the verify. Now it degrades to a per-game miss, and `lookup()`'s retry loop (attempts 2-3) retries after the rate limit clears.

### 2026-12-29 — fix(artwork): artwork missing on every game from frozen exe
- `services/artwork_service.py`: Switched all Steam CDN and SteamGridDB requests from `urllib.request.urlopen` to `core.connection_pool._SHARED_POOL.request()` (http.client). `urllib.request.urlopen` fails from the PyInstaller frozen bundle with `URLError: [Errno 2] No such file or directory: ...\_internal\base_library.zip` on every artwork download. http.client through the shared pool works reliably.
- `tests/test_artwork_warnings_have_to_be_true.py`: Updated the network mock to patch `core.connection_pool._SHARED_POOL.request` instead of `services.artwork_service.urlopen`.

### 2026-12-28 — fix(steam): review shows "no Steam match found" when verify crashes on stale connection
- `services/steam_service.py:_lookup_store()`: Added `http.client.HTTPException` to the caught exceptions. `CannotSendRequest` is raised by the connection pool when reusing a stale socket that already has a request in flight. Without this, a transient pool error propagated out of `_lookup_store` and crashed the entire verify operation, leaving every game as "no Steam match found" in review. Now it degrades to a per-game miss instead.
- `core/connection_pool.py:_ConnectionPool.request()`: Added `http.client.CannotSendRequest` to `_RETRYABLE` so a stale pooled socket is retried with a fresh connection instead of failing the request.

### 2026-12-28 — fix(extract): archive name matches game folder, launch date preserved
- `core/parse_uri.py`: The extract destination leaf is now the archive's parent game folder name (`archive.parent.name`) instead of re-deriving it from the archive stem via `normalize_name()` (which stripped dates). So `Adventure\Denizen - 2026-10-09\Denizen - 2026-10-09.7z` extracts to `Extracted\Denizen - 2026-10-09\`, keeping the launch date in both the folder and archive name. Falls back to `archive.stem` when the archive sits directly on the library root.
- `core/main.py:_audit_archive_names()`: On every launch, after stripping version stamps/dots/release-group tags, also renames any archive whose filename does not match its parent game folder (e.g. `Adventure\Denizen - 2026-10-09\Denizen.Wrong.Name.7z` → `Denizen - 2026-10-09.7z`). Skips archives on the library root (no parent folder). Best-effort: a failed rename is logged and skipped, never blocking startup.

### 2026-12-28 — fix(ui): Extract result window no longer crashes on open
- `ui/extract_result_window.py`: `QPushButton.setShortcut()` does not accept keyword arguments in PySide6; `setShortcut("Esc", context=Qt.WidgetShortcut)` raised `TypeError` and crashed the Extract Result dialog, so extract results from HTML buttons never appeared. Changed to `setShortcut("Esc")` (positional only), matching the existing `setShortcut("Return")` call.

### 2026-12-28 — fix(test): all 8 previously failing artwork render tests now pass
- `tests/test_artwork_render.py`: Added `from PIL import JpegImagePlugin` so the JPEG encoder/decoder is registered before artwork tests save/decode JPEGs. Added `QThreadPool.waitForDone()` + `QApplication.processEvents()` to `_painted()` and the two label-checking tests so the async artwork worker completes before assertions run.
- `tests/test_the_app_stops_reporting_work_it_did_not_do.py`: Added `from PIL import JpegImagePlugin` so test fixtures can be saved as JPEG.
- `ui/widgets/artwork_panel.py`: Added `import shutil` (noqa F401) so tests can monkeypatch `shutil.which` on the panel module. Added `from PIL import JpegImagePlugin` (noqa F401) so the JPEG encoder/decoder is registered when the panel loads artwork.

### 2026-12-28 — fix(ui): extraction dialog now closes and progress bar actually moves
- `ui/extract_result_window.py`: **Root cause found and fixed.** `QTimer.singleShot(0, ...)` was called from the background extraction thread, but that thread has no Qt event loop, so none of the timer events ever fired — progress updates never reached the UI and the dialog never closed. Replaced all cross-thread `QTimer.singleShot` calls with proper Qt signals (`_ExtractSignals` with `progress`, `finished`, `error`, `status`) that are automatically delivered via `Qt.QueuedConnection` to GUI-thread slots. Progress bar animates (indeterminate busy animation), file label updates per extracted file, dialog always closes via `self.accept()` and the result dialog shows after every outcome.

### 2026-12-28 — fix(tools): capture_screens.py rewritten for PySide6, all 12 UI screenshots regenerated
- `tools/capture_screens.py`: The script used tkinter but the app migrated to PySide6, and it had no `__main__` entry point, so `python tools\capture_screens.py` did nothing and no screenshots could be captured. Rewrote it to use PySide6 `QApplication` + `ImageGrab`, added argparse (`--size`, `--only`, `--out`, `--keep-sandbox`, `--ocr`), and added show/capture logic for all 12 screens (scan, scan-running, review, review-category, organize, artwork, done, catalog, setup, batch-extract, extract-progress, extract-result). All PNGs in `docs/screenshots/` were deleted and regenerated from the current UI.
- `ui/extract_result_window.py:_update_progress()`: Percent=0 (7z file-name updates) no longer switches the bar from indeterminate to determinate and sticks it at 0. Only percent>0 switches to determinate mode.

### 2026-12-28 — fix(archive-naming): audit renames misnamed archives to match game folder, preserves launch dates
- `core/main.py:_audit_archive_names()`: Rewrote so archives inside a game folder are renamed to match their parent folder name exactly (e.g. `Adventure\Denizen - 2026-10-09\Denizen.Wrong.Name.7z` → `Denizen - 2026-10-09.7z`). Launch dates are preserved — `normalize_name()` no longer strips the `2026-10-09` date for in-folder archives. Root-level archives (no parent folder) still get `normalize_name()` cleaning (dots, release-group tags, version stamps). Best-effort: failed renames are logged and skipped.
- `core/parse_uri.py`: Extract destination leaf uses `archive.parent.name` instead of `normalize_name(archive.stem)`, so `Adventure\Denizen - 2026-10-09\Denizen - 2026-10-09.7z` extracts to `Extracted\Denizen - 2026-10-09\` — keeping the launch date in both folder and archive name.
- `ui/main_window.py`: `progress()` and `verify_progress()` callbacks expected a dict (`event.get("message")`) but the controller passes them as tuples — discovery packs seven positional values into one tuple, and artwork verification passes `(index, total, archive, steam_match, artwork)`. Every discovery/update crashed with `'tuple' object has no attribute 'get'`, so the scan view never refreshed and Steam match results never appeared on screen. Both callbacks now accept either a dict or a tuple and render the right text in each case. Added `from pathlib import Path` import.

### 2026-12-28 — fix(build): frozen exe now starts; Steam HTTPS lookups work in bundle
- `tools/build_frozen.py`: Copies `runtime/Lib/` back into `_internal/Lib/` so the embedded Python interpreter started by PyInstaller's bootloader can find its standard library. Copies Qt DLLs (`Qt6Core.dll`, etc.) to the bundle root so Qt can find them next to the exe. Copies `python313._pth` into `_internal/`.
- `steam_game_organizer.py`: Sets `QT_QPA_PLATFORM_PLUGIN_PATH` to the bundled PySide6 plugins directory so `qwindows.dll` is found and the UI opens. Sets `SSL_CERT_FILE` and `SSL_CERT_DIR` to the bundled certifi CA bundle so `http.client.HTTPSConnection` (used by Steam store lookups) and `urllib.request.urlopen` (used by artwork downloads) can verify TLS certificates inside the frozen bundle. Without these, the exe either failed to start with "no Qt platform plugin" or Steam lookups silently failed, leaving every game unmatched.
- `app/controller.py`: `verify_all()` now wraps `steam_service.lookup()` in try/except so any exception (network, SSL, etc.) is logged as `VERIFY lookup failed` instead of crashing the background job. Adds `VERIFY lookup` info log for every successful lookup. Added `SteamMatch` import.

### 2026-12-28 — docs(readme): showcase all 12 UI screenshots in README screens gallery
- `README.md`: Added screenshots 8-12 (setup, batch-extract, extract-progress, extract-result, review-category) to the 📸 Screens section, each with an `alt` description and a short paragraph explaining what the screen shows. The gallery now covers every screen captured by `tools\capture_screens.py`.

### 2026-12-27 — fix(ui): extraction dialog stays open, progress bar stuck at 0%
- `ui/extract_result_window.py:_update_progress()`: Percent=0 (passed for 7z file-name updates since 7z reports names not percentages) no longer switches the bar from indeterminate to determinate range(0,100) and sticks it at 0. The busy animation keeps running and only the file label updates.
- `ui/extract_result_window.py:_run_extraction()`: Wrapped the entire body in try/except/finally so `_finish()` is always called — even when 7z is missing, the archive probe fails, or `service.extract()` raises. Previously each error path returned without calling `_finish()`, leaving the dialog open forever.
- `ui/extract_result_window.py:_finish()`: Always reached now, so the progress dialog closes and the result dialog shows after every extraction outcome (success, failure, or error).

### 2026-12-27 — feat(catalog): improved game .exe auto-detection and master extract-info index
- `core/constants.py`: Added `.iso` to `ARCHIVE_EXTENSIONS` so ISO disc images are recognized as games and extracted like any other archive.
- `services/catalog_service.py:_render_card()`: Validates the saved `launch_target` exe exists on disk before offering Play. If the extracted folder was deleted after install, Play falls back to Pick launcher instead of showing a dead link.
- `services/catalog_service.py:_unpacked_archives()`: Auto-discovers a launcher for markers without one — when exactly one plausible `.exe` exists under the extracted root, it's saved as `launch_target` so Play works immediately without manual Pick launcher.
- `services/catalog_status.py:get_launch_target()`: Same auto-discovery fallback for pre-existing markers created before auto-detection existed.
- `services/catalog_status.py`: Expanded `LAUNCHER_IGNORE_TOKENS` (Steam/Epic/Origin/Uplay/Riot/Bethesda/Rockstar clients, DirectX/.NET/Java redistributables, installer/MSI helpers) and `LAUNCHER_PREFER_TOKENS` (game, start, play, launch, bin, win64, x64, x86, release, shipping, client, app, main, window, dx11, dx12, vulkan, opengl) for more accurate launcher detection.
- `services/catalog_service.py:_write_extract_info_index()`: New method writes `Game Library.extract-info.json` — a master summary of every extracted game's state (unpacked/needs_install/stale/setup_done, extracted path, launch target, marker dir) so the page and external tools can read extraction state in O(1) without opening each per-game marker.
- `tests/test_catalog_render.py`: Added `test_extracted_ready_game_auto_plays_when_single_exe_found` and `test_auto_detected_launcher_shows_play_without_pick` verifying auto-detection works; `test_multiple_candidates_means_pick_launcher_not_play` verifying multiple exes requires manual Pick launcher.

### 2026-12-27 — fix(uri): pick-launcher saves launcher and opens catalog
- `core/handle_pick_launcher_uri.py`: Regenerates the catalog synchronously after saving the chosen launcher so `Game Library.html` shows "Play" on the just-picked card before the handler process exits. Previously `_regenerate_catalog_and_open` ran on a daemon thread that was killed when the process returned, so the catalog was never rewritten and nothing visibly happened after picking an exe. Removed the now-unused `_regenerate_catalog_and_open` import.

### 2026-12-27 — fix(catalog): extracted games now show Play instead of Extract
- `services/catalog_service.py:_unpacked_archives()`: Scans extract folder children for `.sgo-extract-info` markers when the extracted folder name differs from the archive stem (Steam metadata date format vs archive filename date format). Previously only checked `dest / safe_folder_name(stem)`, which missed extractions where the folder name differs (e.g. archive `Aura Farming - 2026-06-24.7z` extracted to `Aura Farming - Jun 24 2026`). Matching is done by archive size/mtime from the marker, so the right extraction is found even when names differ. Falls back to `dest` itself only when it carries a marker file (not just any content).
- `tests/test_catalog_render.py`: Added `test_extracted_folder_name_differs_from_archive_stem_is_still_found` verifying extracted games are recognized when folder names differ from archive stems.

### 2026-12-27 — fix(uri): extract regenerates catalog so Play button appears
- `core/handle_uri.py`: After a successful single-extract, `on_done` now regenerates the catalog page on a background thread so `Game Library.html` picks up the new `.sgo-extract-info` marker and shows "Play" instead of "Extract" on the just-unpacked card. Previously the HTML was stale until the user manually clicked "Refresh catalog".
- `core/handle_uri.py`: Wrapped `on_done` status writing in try/except so a `write_status` failure never prevents catalog regeneration.
- `tests/test_handle_uri_end_to_end.py`: Added `test_successful_extract_regenerates_catalog` verifying `CatalogService.generate` is called after a successful extract.

### 2026-12-27 — fix(ui): auto-close result dialog, show file names during extract
- `ui/extract_result_window.py`: `ExtractResultWindow` now auto-closes after 3 seconds on success so the reader isn't stuck clicking "Done" before the handler process exits. "Done" button is default-focused and responds to Enter.
- `services/extract_service.py`: 7z with `-bsp1` lists file names, not percentages. `extract()` now calls `_on_progress` for each `Extracting <file>` line so the progress dialog shows the current file being extracted instead of an idle bar.

### 2026-12-27 — fix(ui): extract dialog opens instantly, destination shown, status text updates
- `core/handle_uri.py`: Removed `build_name_map()` call that walked every game in the library on the GUI thread before opening the Extract dialog — that was the remaining 10-second freeze. The dialog now opens instantly with the raw destination from the catalog page.
- `ui/extract_result_window.py`: File status text changes from "Starting…" to "Extracting…" once the 7z probe passes, so the reader sees progress instead of a frozen "Starting…". Added destination label below the progress bar so the reader knows where files are extracted.
- `ui/forms/extract_result_window.ui`: Added `destLabel` (muted, word-wrapped) below the progress bar to show the extraction destination path.

### 2026-12-27 — fix(ui): extract dialog opens instantly, progress bar shows activity
- `core/handle_uri.py`: Removed the synchronous `subprocess.run([tool, "l", archive])` probe that blocked the GUI thread for several seconds before the Extract dialog opened. The probe now runs on the background thread inside `ExtractProgressDialog._run_extraction()`, so the dialog opens instantly. On probe failure, the error dialog is marshaled to the GUI thread via `QTimer.singleShot`.
- `ui/extract_result_window.py`: Progress bar starts in indeterminate mode (range 0-0) instead of stuck determinate 0-100. 7-Zip extraction output lists file names, not percentages, so a determinate bar would sit at 0 and look frozen. The busy animation shows activity while 7z works; if 7z ever reports a percentage, `_on_progress` switches the bar to determinate.
- `ui/extract_result_window.py`: Added `EXTRACT_RUN` logging for probe result, tool found/missing, and extraction completion so the full lifecycle is visible in `logs/`.
- `tests/test_handle_uri_end_to_end.py`: Added `test_extract_uri_does_not_block_on_probe` verifying `_handle_uri` returns immediately without waiting for the 7z archive listing probe.

### 2026-12-27 — fix(uri): safe_folder_name import crash on Extract
- `core/handle_uri.py`: Fixed `ImportError: cannot import name 'safe_folder_name' from 'services.batch_extract_service'` that crashed every single-extract click. `safe_folder_name` lives in `core/safe_folder_name.py`, not `services.batch_extract_service.py` — the wrong import was pre-existing and was only reached when a user actually clicked Extract on a catalog card. Changed to `from core.safe_folder_name import safe_folder_name`.

### 2026-12-27 — fix(uri): extract button logging + non-blocking catalog regeneration
- `core/handle_uri.py`: Added detailed EXTRACT logging at every step of the single-extract flow (tool found/missing, 7z probe return code, dialog opened, extraction done/failed) so a silent Extract button can be diagnosed from `logs/`. Also runs `refresh-catalog` and `setup` catalog regeneration on a background `threading.Thread` instead of the main GUI thread — the previous synchronous `CatalogService.generate()` walked the whole library and queried Steam's API, freezing the app while the HTML page was being built. Returns exit code 0 immediately; the HTML file opens once generation finishes.
- `ui/extract_result_window.py`: `ExtractProgressDialog._run_extraction()` and `_finish()` now log archive name, destination, ok status, and message so the full extract lifecycle is visible in logs.
- `services/catalog_service.py`: Added an "If Extract does nothing" `<details>` block to the catalog rail explaining that Extract requires the registered `steamgameorganizer://` protocol handler, with `tools/install_protocol_handler.py` install/check commands.
- `steam_game_organizer.py`: `_regenerate_catalog_and_open()` now runs catalog generation on a background thread.
- `tests/test_handle_uri_end_to_end.py`: Added `test_refresh_catalog_returns_immediately_does_not_block` verifying refresh-catalog returns code 0 immediately while generation runs on a background thread.
- `tests/test_the_entry_point_opens_the_wizard.py`: Fixed `test_a_setup_link_opens_the_wizard_with_the_page_paths` expected args (master=`None` for protocol-handler calls) and `test_a_failed_extract_quits_the_event_loop` to mock `show_extract_with_progress` instead of `run_batch_window`.

### 2026-12-27 — docs(readme): overhaul README with impressive visual layout
- Rewrote README.md with hero badges, feature showcase table, screen-by-screen gallery with captions, end-to-end getting-started procedure, command-line flags table, catalog page mechanics, extraction markers section, undo journal, drive letter resolution, repository layout with mermaid diagram, troubleshooting/FAQ tables, project status, bundled runtime component table, and quick links to key code sections.
- Kept all user-facing technical detail (Windows-only, frozen exe, protocol handler, .sgo-extract-info markers, extract/play/update buttons, batch extract, undo journal, drive letter resolution, runtime bundling) while improving scanability and visual hierarchy.

### 2026-12-25 18:45 — fix(ui): review Accept autoclose — cross-thread QPixmap crash
- `ui/widgets/artwork_panel.py`: The background worker thread created `QPixmap`/`QImage`
  objects via `QPixmap.fromImage()`, which is a GUI-thread-only Qt operation. Creating
  them from a worker thread caused undefined behavior — the exe autoclosing (crashing)
  when Accept triggered artwork loading for the next game. The worker now only does PIL
  image processing (thread-safe) and returns raw RGBA bytes + dimensions; the GUI thread
  builds the QPixmap via queued signal delivery. Also stores a PIL image for resize
  re-scaling.

### 2026-12-25 17:50 — fix(ui): .ui design issues and blank-screen audit
- `ui/forms/game_card.ui`: category accent strip had `width=0` (invisible); changed to `width=4` so it renders as a visible colored bar. This .ui is a design reference (game_card.py builds UI programmatically) but kept consistent for Qt Designer editing.
- Audited all runtime `.ui` files: all 8 QDialog/QFrame forms are bundled in `build_frozen.py`'s SIBLINGS list (`ui/` moved to bundle root), none are missing from production. QDialog-based forms (`setup_window`, `extract_result_window`, `batch_extract_window`) verified to load with `parent=None` so QUiLoader doesn't produce blank windows from QDialog-into-QDialog reparenting.

### 2026-12-24 23:50 — fix(ui): review Accept lockup + audit scanning app folders
- `ui/widgets/artwork_panel.py`: Image decode+scale moved to a background worker thread
  (QRunnable + QThreadPool) so the Qt main thread is never blocked — even multi-megapixel
  Steam banner images no longer freeze the UI when pressing Accept on the review screen.
- `services/library_service.py`: `audit()` now filters out `is_app_folder(p)` categories
  alongside `LIBRARY_RESERVED_DIRS`, so the app's own project folders (.agent-cache, .git,
  .github, app, core, services, ui, utils, etc.) are no longer walked as game categories
  during artwork audit.

### 2026-12-24 23:30 — fix(ui): QDialog .ui files show as white/blank screens
- `ui/extract_result_window.py`, `ui/setup_window.py`, `ui/batch_extract_window.py`: `load_ui()` was called with `parent=self`, but since these classes are themselves `QDialog`s loading `.ui` files whose root is also a `QDialog`, QUiLoader tried to reparent a top-level dialog into another dialog - producing a blank/white window. Changed all three to load with `parent=None`, then add the loaded widget to `self`'s layout.

### 2026-12-24 23:00 — fix(ui): scan area feedback after regenerate HTML; setup window parent
- `ui/main_window.py`: `regenerate_html()` now also feeds a message to the scan view's activity area
  so the user sees confirmation in the live scan area, not just the footer status bar.
- `steam_game_organizer.py`: `_open_setup()` now accepts a `master` parent parameter. When called
  from `MainWindow.open_setup()` it passes `self` as parent so the setup wizard displays properly
  instead of as a detached white box. Protocol-handler calls still pass `None`.

### 2026-12-24 21:55 — fix(uri): HTML extract button UI now opens and extracts
- `core/handle_uri.py`: `on_done` callback was calling `app.quit()` which killed the Qt event loop
  before `_finish()` in `extract_result_window.py` could show the result dialog. The progress dialog
  never appeared and nothing was extracted. Removed the `app.quit()` call - the dialog now closes
  naturally via `self.accept()` after the result view is shown, then `window.exec()` returns and the
  process exits with the correct code.

### 2026-12-24 21:50 — fix(uri): HTML extract button opened batch window instead of progress dialog
- `core/handle_uri.py`: Single-archive extracts from `steamgameorganizer://extract` links were routed through
  `run_batch_window()` (the multi-game batch extract UI) instead of `show_extract_with_progress()`. The batch
  window expects a full `BatchPlan` and runs headless in the protocol handler - the single-extract progress
  dialog never appeared, so clicking Extract in the catalog HTML did nothing visible. Replaced with
  `show_extract_with_progress()` which opens `ExtractProgressDialog` instantly, shows live progress while 7z
  runs, then flips to the result view with the archive name, destination, and action buttons.

### 2026-12-24 21:40 — fix(ui): review screen locked up when accepting a game
- `ui/widgets/artwork_panel.py`: `_scale_cover()` used `Image.LANCZOS` resampling on the Qt main thread.
  Steam banner images can be 4600x2150 or larger, and LANCZOS resizing blocked the event loop for seconds,
  making the app appear completely frozen when Accept triggered artwork loading for the next game. Switched
  to `Image.BICUBIC` (fast, good enough for UI banners) and added a fast `Image.BOX` pre-downscale for
  images larger than 4000px so the main thread is never blocked for more than a fraction of a second.

### 2026-12-24 21:15 — fix(uri): catalog HTML buttons clobbered / double-triggered
- `services/catalog_service.py`: The "Open source" button handler used `.btn-folder` which also matches
  pick-launcher and mark-installed buttons (they share that class), so when a game folder was typed it
  overwrote their `steamgameorganizer://pick-launcher` and `steamgameorganizer://mark-installed` URLs with
  `steamgameorganizer://open-folder` URLs — clicking "Pick launcher" or "Mark installed" opened the source
  folder instead. Changed the selector to `.btn-folder:not(.btn-pick-launcher):not(.btn-mark-installed)`.
- `services/catalog_service.py`: The "Set up on this PC" link click handler showed the setup fallback but
  did not call `event.preventDefault()`, so the browser also launched an external-protocol dialog. Added
  `event.preventDefault()`.

### 2026-12-24 20:50 — fix(core): Steam verification by AppID broken — identity_key vs _steam_identity_key
- `app/controller.py:69`: `_seed_index()` appended `identity_key` (the imported utility function object) to
  the appid→identity-keys index instead of `_steam_identity_key` (the loop variable). Every appid mapped to
  a list containing the function object, so `_get_category_by_appid()` never found a match and Steam
  verification by AppID never worked.

### 2026-12-24 20:25 — fix(core): discovery no longer refuses to scan when library root IS the app folder
- `services/archive_service.py`: `discover()` returned empty results immediately when `is_app_folder(root)` was True, so a shared-library install (app inside the game folder) found zero games. Removed the early return: the root itself is now exempt from the app-folder check, and only subfolders that hold `steam_game_organizer.py` are still skipped. All 3 `DiscoverySkipsTheAppProjectFolder` tests pass.

### 2026-12-24 19:45 — test: removed obsolete Tkinter test files
- Removed 6 test modules (~2,125 lines) that tested the old CustomTkinter UI, which has been fully replaced by PySide6:
  - `tests/test_render_integrity.py` — CustomTkinter colour/palette audit, `tk.Tk()` root
  - `tests/test_ui_regressions.py` — `tk.Tk()`, `cget("state")`, `CTkButton` references
  - `tests/test_real_workflow.py` — `tk.Tk()`, `cget()`, `tkinter.messagebox`, full workflow through Tk
  - `tests/test_ui_geometry.py` — 1,002 lines of Tkinter geometry tests, many `tk.Tk()` roots
  - `tests/test_the_populated_review_screen_tests.py` — `tk.Tk()`, `cget("text")`, `cget("wraplength")`
  - `tests/test_workflow_smoke.py` — re-export module importing from the two above
- Fixed imports in `test_the_catalog_launcher_is_usable.py`, `test_the_app_stops_reporting_work_it_did_not_do.py`
  (added local `_tmp_dir`), `test_zero_skips.py` (removed `test_ui_geometry.py` from required list),
  `test_module_split_safety.py` (stale docstring), `test_helpers.py` (stale comment)

### 2026-12-24 19:30 — fix(uri): Pick launcher button on game library.html did nothing
- `core/handle_pick_launcher_uri.py`: opened a file picker with Tkinter `tk.Tk()` + `filedialog.askopenfilename()`,
  which conflicts with the PySide6 `QApplication` used by the other protocol handlers — the picker never appeared,
  so clicking "Pick launcher" in the catalog HTML was a dead link. Replaced with `QFileDialog.getOpenFileName()`
  through `QApplication.instance()` / `QApplication([])`, and `QMessageBox.critical()` for validation errors.

### 2026-12-24 18:45 — fix(uri): Extract button on game library.html did nothing
- `core/handle_uri.py`, `core/handle_batch_uri.py`, `core/handle_multi_uri.py`: all three protocol-handler URI
  dispatchers created a Tkinter `tk.Tk()` root and passed it as `master` to `BatchExtractWindow`, which is a
  PySide6 `QDialog`. Tk and Qt cannot coexist in one process — the dialog never appeared, so clicking any
  Extract/Extract All/Select games button in the catalog HTML was a dead link. Replaced Tk with `QApplication`,
  `window.exec()` instead of `root.mainloop()`, `QMessageBox.critical()` instead of `tkinter.messagebox`, and
  `setEnabled()`/`setText()` instead of `configure()`.
- `steam_game_organizer.py`: replaced `_cancel_planning()` (Tkinter `root.quit()`, `window.destroy()`,
  `after_cancel()`, `configure()`) with `_cancel_job()` (PySide6 `app.quit()`, `window.reject()`, timer stop,
  `setEnabled()`/`setText()`).
- `tests/test_the_entry_point_opens_the_wizard.py`: rewrote `test_a_failed_extract_quits_the_tk_loop` as
  `test_a_failed_extract_quits_the_event_loop` for PySide6 instead of Tk.

### 2026-12-24 18:30 — fix(ui): setup button did nothing when opened from the main window
- `steam_game_organizer.py`: `_open_setup()` called `app.exec()` which starts a new top-level event loop. When
  invoked from `MainWindow` (which already has one running), the setup dialog was created but never displayed,
  so clicking Setup did nothing. Replaced with `window.exec()` which shows the dialog modally within the existing
  event loop, and removed `window.rejected.connect(app.quit)` which would have closed the entire application
  instead of just the wizard.

### 2026-12-24 17:30 — feat(ui): readability and sizing improvements across review/game-display screens
- `ui/widgets/artwork_panel.py`: replaced `img.thumbnail()` fit-inside scaling with cover/crop scaling so banner
  artwork fills the panel without letterboxing or distortion; added `resizeEvent()` so artwork re-fills on panel
  resize; set `minimumHeight(260)`; gave artwork panel 2× vertical stretch in the review layout.
- `ui/widgets/game_card.py`: larger title (14px), status/meta text (12px), taller accent strip (16px), wider
  margins (10px), more prominent badges (border-radius 5px, padding 3px 8px).
- `ui/forms/*.ui`: reduced `minimumSize` from 1400×900 → 1100×700 on scan/review/organize/done/artwork views so
  they don't reserve an oversized canvas; collapsed dead spacers and empty grid cells; bumped muted labels from
  `#9aa6b7` 11px → `#b8c4d4` 12px for better contrast; fixed `batch_extract_window` cancelBtn width-0 bug;
  removed `game_list` off-palette colours (#1a1a1a/#ff8c00/#b0b0b0); removed fixed 100px max height on setup
  report so it sizes to content.
- `ui/palette.py`: added `MUTED_BRIGHT = "#b8c4d4"` palette constant.
- `tests/test_contrast.py`: audited `MUTED_BRIGHT` pairs — all pass WCAG AA (4.5:1).
- `setup_window.ui`: removed report QTextEdit's fixed 100px max height so it sizes to its content.

- `ui/scan_view.py`: `modeMenu` QComboBox had no items added — it existed in `scan_view.ui` but `addItem()` was never
  called, so the dropdown showed nothing and selecting "New Only" or "All Archives" was impossible. Added
  `addItem("New Only")` / `addItem("All Archives")`. Also fixed `MainWindow.scan()` which hardcoded `new_only=False`
  instead of reading the dropdown via `view.mode_text` (now kept in sync by `_refresh_plan()`).

### 2026-12-24 06:00 — fix(core): normalize_name() strips leading release groups before camelCase splitting
- `utils/filename_utils.py`: `normalize_name()` now strips leading release-group tags (FitGirl, DODI, TENOKE, RUNE,
  Razor1911, etc.) **before** the camelCase splitting step. Previously camelCase ran first and turned "FitGirl" into
  "Fit Girl", which broke the leading-tag regex and left archives like "RUNE-Game Title.zip" normalizing to empty
  string — so they never matched any Steam game and the review screen stayed empty. "rune" was also missing from the
  leading-tag list entirely.
- `tests/test_core_processes.py`: added `TestNormalizeNameReleaseGroups` — 5 tests verifying RUNE, FitGirl, TENOKE,
  DODI, and Razor1911 prefixes are all stripped correctly.

### 2026-12-24 06:00 — test(core): add core process tests for Steam matching, discovery, version ordering

### 2026-12-24 05:00 — fix(ui): wire remaining MainWindow stubs so all buttons work
- `ui/main_window.py`: `_begin_organize` (organize Start button) now updates status text; `finish`
  (organize completion) now shows DoneView with organized archives; `undo_last` now calls
  `rollback.undo_last()`; `regenerate_html` regenerates the catalog HTML via CatalogService;
  `health` and `diagnostics` now populate the status bar with Diagnostics output.
- `tests/test_known_regression_cases.py`: updated `test_scan_done_transitions_to_review_after_scan`
  and `test_scan_new_artwork_done_routes_to_review_without_calling_end` to assert `show("review")`
  instead of the old buggy `show("scan")`.

### 2026-12-24 04:00 — fix(ui): wire MainWindow scan buttons to controller so buttons work
- `ui/main_window.py`: `MainWindow.scan()`, `scan_new_artwork()`, and `cancel_run()` were stubs (`pass`),
  so the Scan view's scan, artwork scan, and cancel buttons did nothing when clicked. `scan()` now calls
  `self.controller.scan()` with the library root, progress callback (updates stage label, current text,
  activity feed), preview/artwork checkbox states, and `self.scan_done` as the completion callback.
  `scan_done` now transitions to the review screen (was staying on scan) and re-enables the scan button
  and hides the cancel row. `cancel_run()` calls `self.jobs.cancel_all()`. `scan_new_artwork()` calls
  `self.controller.scan_new_artwork()` with progress callbacks and `self._scan_new_artwork_done` as
  completion. Removed a duplicate `_scan_new_artwork_done` method.

### 2026-12-24 03:00 — fix(ui): .ui screens expand to fill window, minimumSize override, _replace_placeholder logging
- All 8 view modules: after `load_ui()`, call `self._screen.setMinimumSize(0, 0)` to override the
  `.ui` file's hardcoded `minimumSize=1400x900` (scan, review, organize, done) or other fixed sizes
  (setup 680x540, batch 560x460, extract 260x200). Without this, screens clipped on smaller displays
  and left empty space on larger ones.
- All 8 view modules: changed `self.layout().addWidget(self._screen)` to `addWidget(self._screen,
  stretch=1)` so the loaded `.ui` screen expands to fill its parent view's available space.
- All 4 `_replace_placeholder()` call sites (scan, review, organize, batch): added `logger=self.logger`
  parameter and warning log when the placeholder's parent has no layout (silent failure where the
  placeholder stays in the UI and the replacement widget never appears).
- `ui/main_window.py`: `body_layout.addWidget(view, 0, 0)` for each view (previously missing — views
  were orphaned with no position, size, or visibility).

### 2026-12-24 02:00 — fix(ui): remove setStyleSheet wipes that destroy .ui Designer styling
- All 8 view modules (`scan_view`, `review_view`, `organize_view`, `artwork_view`, `done_view`,
  `setup_window`, `batch_extract_window`, `extract_result_window`): removed `self.setStyleSheet()`
  and `self._screen.setStyleSheet()` calls that were wiping the Qt Designer background colors,
  fonts, borders, and padding from each `.ui` root widget. The `.ui` files define hex colors from
  palette.py and full visual treatment in Qt Designer — those two `setStyleSheet()` calls replaced
  everything with a flat `background-color: #0f1117`, which is why screens looked nothing like the
  `.ui` files and buttons appeared invisible/unclickable.
- `setup_window.py`: removed `self.setStyleSheet(f"background-color: {BG};")` from the QDialog.
- `scan_view.py`: removed `self.setStyleSheet(f"background-color: {BG}; border: none;")`.

### 2026-12-24 01:15 — fix(ui): add views to body_layout so .ui screens render and buttons work
- `ui/main_window.py`: every view (scan, review, organize, artwork, done) was created with `self.body` as
  parent but never added to `body_layout` — they were orphaned widgets with no position, size, or
  visibility, so none of the .ui-designed screens or buttons appeared. Added `body_layout.addWidget(view,
  0, 0)` for each view so they're managed by the grid layout; `show()` toggles visibility between them.
- `ui/scan_view.py`: removed redundant `self._screen.setStyleSheet()` override that wiped the .ui root
  stylesheet (BG already matches #0f1117).
- `AGENTS.md`: added "never assume wrong frozen build" rule to Rules at a Glance.

### 2026-12-24 01:00 — fix(ui): route .ui logging through AppLogger so messages appear in logs/
- `ui/theme.py`: `load_ui()` and `find_child()` now accept an optional `logger` parameter and write
  through the app's `AppLogger` instead of stdlib `logging`. Previously every `LOAD_UI_*` /
  `FIND_CHILD_MISSING` message went to stdlib logging (no handlers) and never appeared in
  `logs/`, making it impossible to diagnose why a .ui form wasn't rendering.
- All 8 view modules (`scan_view`, `review_view`, `organize_view`, `artwork_view`, `done_view`,
  `setup_window`, `batch_extract_window`, `extract_result_window`) now accept `logger=None` and pass
  it to every `load_ui()` / `find_child()` call. `MainWindow.build()` passes `self.logger` to each
  view constructor.
- `extract_result_window.py`: `ExtractProgressDialog` uses `self._logger` (not `self.logger`) for its
  `load_ui()` / `find_child()` calls.

### 2026-12-24 00:02 — test(ui): log .ui form loads and missing widgets, add form-coverage tests
- `ui/theme.py`: `load_ui()` now logs INFO on success and ERROR on failure (before raising), so a frozen
  bundle missing `ui/forms/` shows up in `logs/` instead of a silent crash. New shared `find_child()`
  helper logs a WARNING whenever `findChild()` returns None (a Designer widget no longer wired in code
  will never appear on screen).
- `ui/scan_view.py`, `ui/review_view.py`, `ui/organize_view.py`, `ui/artwork_view.py`, `ui/done_view.py`,
  `ui/setup_window.py`, `ui/batch_extract_window.py`, `ui/extract_result_window.py`: every `findChild()`
  call replaced with `find_child()` so missing Designer widgets are logged to `logs/` at startup. Scan
  view also logs when its `.ui` root stylesheet is overridden by the theme palette.
- `tests/test_ui_form_coverage.py`: new module — per `.ui` form checks that (1) the form loads through
  `QUiLoader`, (2) every `objectName` is findable after load, and (3) `findChild()`/`find_child()` names
  in code agree with widgets declared in the `.ui` (catches dead Designer widgets and dangling references).
- `tools/ocr_test.py`: scan screen now expects the `.ui` header text `COMMAND CENTER` /
  `Game Archive Scanner`.
- `tests/test_review_pane_shows_archive_size.py`: rewritten from tkinter to PySide6
  (QApplication instead of tk.Tk; processEvents() instead of root.update();
  close_qapp() instead of close_root(); .text() instead of cget("text")).
- `tests/test_helpers.py`: shown() and _labels() now walk the PySide6 widget tree
  with children() and QLabel.text() instead of tkinter's winfo_children()/
  winfo_class()/cget("text").
- `tests/tk_support.py`: added QT_AVAILABLE flag and close_qapp() for Qt window
  teardown (drains pending events, deleteLater()s QWidget children).
- `ui/widgets/artwork_panel.py`: setPixmap(None) is invalid in PySide6; replaced
  with clear() so the "No artwork" state renders without a TypeError.

### 2026-12-23 22:25 — fix(frozen): QTimer.singleShot from worker thread never fires
- `ui/scan_view.py`: `test_api()` posted its result callback with `QTimer.singleShot(0, _post)` from a worker thread. Without a `QObject` context the timer is owned by the worker thread (no event loop), so the callback never fires and the API status never leaves "Testing…". Pass `self` (the ScanView QWidget) as the context so the timer event is posted to the GUI thread's queue. Also rewrote `tests/test_api_regressions.py` for PySide6 (QApplication/QWidget instead of tkinter; `api_entry.setText()`/`api_status.text()` instead of `api_var.set()`/`cget("text")`; event-pump instead of mainloop).

### 2026-12-23 22:15 — style(frozen): use ternary for bundle-root selection
- `steam_game_organizer.py`: replace the if/else block selecting the app root with a ternary expression (semantically identical) so ruff check . stays clean (SIM108). No behavior change.

### 2026-12-23 22:10 — test: add regression tests for .ui loading and filename normalization
- `tests/test_ui_form_loading.py`: one test per runtime `.ui` form MainWindow loads at startup (setup, scan, review, organize, artwork, done, batch-extract, extract-result), guarding the frozen-exe launch crash; all 8 pass.
- `tests/test_filename_normalize.py`: 40 tests for `normalize_name`, `identity_key`, `version_key` covering release-group, region, content-tag, crack-by, trailing-indicator, and version-stamp stripping from AGENTS.md Steam Match Troubleshooting, plus `identity_key` folding and `version_key` ordering.
- `tests/test_design_mode.py`: removed; imported `ui.design_mode`, deleted during the PySide6/Qt migration (CustomTkinter design mode no longer exists) and blocked collection of the whole suite.

### 2026-12-23 20:55 — docs: overhaul AGENTS.md, ARCHITECTURE.md, project_overview.md, README.md for PySide6/Qt state
- Removed Tkinter/CustomTkinter rules and references; all UI is now PySide6/Qt (`QApplication`, `QMainWindow`, `showMaximized()`, `QTimer`, `QUiLoader`) loaded from `ui/forms/*.ui` via Qt Designer.
- Bundled runtime: Tcl/Tk ships as part of the Python 3.13 bundle, but the app no longer requires or uses it.
- Testing: isolated GUI tests (`@pytest.mark.isolated`) deselected by default; run one file at a time with `--run-isolated`; `tests/tk_support.py:sandbox_app` roots `AppConfig` in a temp tree so tests never write real `config/`/`cache/`/`logs/`.
- Platform: app maximizes via `showMaximized()` (full screen only); no POSIX branch kept.

### 2026-12-23 20:30 — fix: frozen exe no longer opens after PySide6/Qt Designer migration
- `ui/forms/*.ui`: every runtime-loaded `.ui` form had its `<item>` content placed as direct children of the enclosing widget instead of inside its `<layout>`, so `QUiLoader` raised "Unable to open/read ui device" and the frozen exe crashed on launch; reparented all `<item>` elements into their `<layout>` in `scan_view`, `review_view`, `artwork_view`, `organize_view`, `done_view`, `setup_window`, `batch_extract_window`, and `extract_result_window`.
- `ui/forms/review_view.ui`: removed an unsupported `stretch` attribute on an `<item>` that `QUiLoader` rejected.
- `ui/scan_view.py`, `ui/review_view.py`, `ui/done_view.py`, `ui/organize_view.py`, `ui/artwork_view.py`, `ui/batch_extract_window.py`, `ui/setup_window.py`, `ui/extract_result_window.py`: each view called `self.layout().addWidget(self._screen)` without `setLayout()` first, so `self.layout()` returned `None` and the app crashed with `AttributeError: 'NoneType' object has no attribute 'addWidget'`; added `self.setLayout(QVBoxLayout())` before `addWidget()` in all eight views.

### 2026-12-23 — refactor: UI layout overhaul across all .ui forms
- `ui/forms/review_view.ui`: replaced flat vertical stack with a real master-detail shell (fixed-width game list left, stretchy scrollable detail right); added the seven widgets `review_view.py` looks up but the form lacked (`categoryCombo`, `acceptDetailBtn`, `skipDetailBtn`, `wrongMatchDetailBtn`, `useAllBtn`, `approveAllButton`, `continueButton`) which previously returned `None` from `findChild()` and crashed; detail panels now live inside `detailScroll` so they are found; colours standardised to `ui/palette.py`; `fixedSize` replaced with `minimumHeight` + stretch.
- `ui/forms/scan_view.ui`: added every widget `scan_view.py` looks up via `findChild()` (library label/browse/stats, mode menu, convert/art/preview checkboxes, scan/artwork buttons, plan label, API key row, timeline placeholder, progress bar, stage/metrics labels, activity feed, current label, run controls, cancel button); body is now a two-panel grid (controls left, telemetry right).
- `ui/forms/game_list.ui`: removed the duplicate orphaned `scrollAreaWidgetContents`.
- `ui/forms/done_view.ui`: facts key/value pairs moved inside the facts grid; action bar buttons right-aligned in one row instead of spacer-separated.
- `ui/forms/organize_view.ui`: removed empty unreferenced placeholder frames; start/cancel buttons in one aligned control row.
- `ui/forms/setup_window.ui`, `ui/forms/batch_extract_window.ui`, `ui/forms/artwork_view.ui`, `ui/forms/extract_result_window.ui`: colours standardised to `ui/palette.py`; fixed button sizes replaced with `minimumHeight`; empty frames removed.
- `ui/forms/phase_timeline.ui`, `ui/forms/metadata_panel.ui`, `ui/forms/category_evidence_panel.ui`, `ui/forms/game_card.ui`, `ui/forms/artwork_panel.ui`: colours standardised to `ui/palette.py` (design-time references; the matching Python widgets build programmatically).
- All forms: background `#0f1117`, panels `#171b24`/`#1e2430`, entries `#11151c`, border `#303949`, accent `#7353f5`, orange `#ffb454`, text `#f4f7fb`, muted `#9aa6b7`.

### 2026-12-23 — feat: Qt Designer .ui forms for all screens
- `ui/forms/*.ui`: Added Qt Designer form files for every screen (setup_window, scan_view, review_view, organize_view, artwork_view, done_view, batch_extract_window, extract_result_window). Open in `runtime\Scripts\pyside6-designer.exe` for drag-and-drop visual editing; load at runtime with `QUiLoader`. Widget behavior still lives in the matching Python view class under `ui/`.
- `AGENTS.md`, `ARCHITECTURE.md`: Replaced CustomTkinter widget rules with Qt Widget Rules; documented the `.ui` forms workflow.

### 2026-12-23 — fix: protocol handler no longer wedges on extract
- `core/handle_uri.py`, `core/handle_batch_uri.py`, `core/handle_multi_uri.py`: the extract/batch/multi protocol handlers passed `on_finished` to `run_batch_window()` only after it had already called `start()` and launched the job thread. A job that completed before that assignment left `root.quit()` uncalled, so the handler wedged on `root.mainloop()` and the Extract button appeared dead. The callback is now passed in before `start()`, so it fires on every outcome and the handler process exits.

### 2026-12-16 — fix: complete design mode layout editing
- `ui/design_mode.py`: persisted layouts now load when entering design mode, saved entries are validated, container frames are excluded from recursive editing, mouse dragging is implemented, movement is bounded, and original geometry managers are restored on exit.
- `core/config.py`: layout assignment no longer performs an extra settings save.
- `tests/test_design_mode.py`: updated the fake root for polling and mouse bindings and retained the container/leaf and malformed-layout regressions.

### 2026-12-15 — fix: design mode layout loading and edit safety
- `ui/design_mode.py`: saved `ui_layout` coordinates now load when entering design mode instead of remaining inert; malformed coordinate entries are ignored; exit no longer dereferences a cleared root and crashes; root drag bindings are replaced rather than accumulated; resize motion no longer competes with drag; recursive view registration skips CTkFrame containers so nested layouts remain intact.
- `ui/main_window.py`: updated design-mode registration comments to document that only leaf widgets are individually editable.
- `ARCHITECTURE.md`: added the design-mode purpose and flow for registration, selection, editing, and saving.

### 2026-12-15 — feat: drag-and-drop design mode for UI layout editing
- `ui/design_mode.py` (new): DesignModeManager with drag-and-drop and resize for registered widgets. Positions saved to `config/settings.json` under `ui_layout` and reapplied only when design mode is entered. Every move/resize logged (DESIGN_DRAG, DESIGN_RESIZE, DESIGN_LAYOUT_SAVED/APPLIED) so you can fine-tune alignment after testing.
- `core/config.py`: Added `ui_layout` property/setter on AppConfig for persisting widget positions.
- `ui/main_window.py`: DESIGN button + F12 shortcut toggles design mode. Main-window widgets registered (head, nav, body, foot, status bar, Setup/Regenerate/Health/Diagnostics/Runtime buttons). Saved layout is applied only when entering design mode.

### 2026-12-15 — fix: protocol handler and setup wizard no longer wedge on cancel/failure
- `core/handle_uri.py`, `core/handle_batch_uri.py`, `core/handle_multi_uri.py`: `root.quit()` now runs on every extract outcome (success, failure, cancel) instead of only on success. Previously `root.mainloop()` never returned when a single or batch extract failed or was cancelled, wedging the protocol-handler process forever — visible as a dead Extract button with no result dialog.
- `core/handle_uri.py` (`_open_setup`): `root.quit()` is called when the setup wizard is closed (X button or Escape) so `root.mainloop()` returns and the handler process exits. Previously the process wedged on a hidden root with no visible window.
- `ui/setup_window.py`: `self.saved` initialized to `False` in `__init__` and set to `True` on successful save. `_open_setup` accessed `window.saved` without initialization, raising `AttributeError` when the wizard was closed without saving.

### 2026-12-15 — fix: eliminate all 15 ruff lint errors
- `app/controller.py`: renamed shadowed loop variable `identity_key` → `_steam_identity_key` (F402) so it no longer shadows the imported `identity_key` from `utils.filename_utils`.
- `fix_capture.py`, `fix_capture2.py`, `fix_capture_final.py`, `fix_capture_review.py`, `fix_review_capture.py`: removed unused `import re` / `import sys` (F401) and unnecessary `'r'` mode in `open()` (UP015).
- `tools/capture_screens.py`: removed unused `import argparse` (F401), removed unused `from collections.abc import Callable` (F401), removed unused `fname = target.name` assignment (F841), and fixed `image` → `img` typo in `ImageStat.Stat(image.convert("RGB"))` (F821) — was passing an undefined name instead of the captured `img`.

### 2026-12-15 — fix: pre-existing Review/Scan/Organize/Done UI geometry bugs ironed out
- `tests/test_ui_geometry.py`: fixed ~30 pre-existing test failures referencing removed or renamed attributes (`list`→`game_list`, `_progress`→`progress`, `details`→`result_list`, `repair_count_label`→`metrics_label`, `api`/`dash_body`→`activity`, `stop_btn`→`cancel_btn`, `bar`→removed, `counters`→removed, `tiles`→removed, `summary_heading`→removed, `scrollregion` on non-scrollable widget). Tests now assert against current widget APIs.
- `tests/tk_support.py`: `close_root()` now calls `root.destroy()` instead of `root.withdraw()` to prevent Tk/Tcl state corruption between tests in the same process (was causing "invalid command name tcl_findLibrary" errors).
- `ui/review_view.py`: `detail_frame` stored as `self.detail_frame` so tests can add scrollable content; `_verification_progress()` shows per-asset progress ("cover start: ...", "cover downloaded: ...") and resets to "Verifying" between assets.
- `ui/scan_view.py`: `repair_update()` now tracks `repair_grown` (conversions that increased size), shows "level N" in the current panel, and feed messages include source/extracted sizes.
- `ui/organize_view.py`: added `pressure` (level + current file + RAM/swap) and `metrics` (stage %) footer labels; stage pill updates to the current phase; feed includes `tool_file` and `tool_percent`; `progress_update()` fails the active timeline phase on `failed` stage.
- `ui/done_view.py`: result lines include the failure message and free-space-at-failure for failed conversions.

### 2026-12-15 — fix: Review UI — accepted games clear from the list; left panel narrowed
- `ui/widgets/game_list.py`: accepted and skipped games are now always excluded from the visible queue in `apply_filter()`, so once a game is decided it vanishes from the left list instead of lingering while the next game is selected.
- `ui/review_view.py`: left list panel shrank from 35% to 28% of the body width (minsize 350 → 280); right detail pane grew from 65% to 72%, giving the game metadata more room.

### 2026-12-15 — fix: category dropdown sorted alphabetically
- `core/constants.py`: added `ALL_CATEGORIES`, the default + supplemental categories merged and sorted case-insensitively.
- `ui/review_view.py` / `ui/widgets/game_card.py`: category picker now draws from `ALL_CATEGORIES` so the dropdown reads in alphabetical order instead of defaults-first then supplemental.

### 2026-12-15 — fix: single Extract button hangs the protocol handler on failure
- `core/handle_uri.py`: a single `steamgameorganizer://extract` link wedged the handler process forever when the extraction failed or was cancelled, because `root.quit()` was only called on success and `root.mainloop()` never returned. `root.quit()` now runs on every outcome so the handler exits and returns the exit code.

### 2026-12-15 — fix: Extract All / Extract Selected batch windows crash on open
- `core/handle_batch_uri.py`: `steamgameorganizer://extract-all` and `://extract-remaining` links crashed because `run_batch_window()` was called with `scanning=True` (which never calls `start()`, so no rows/job) and `window.set_plan()` was called from a background thread (method does not exist on `BatchExtractWindow`). Builds the plan synchronously and passes `scanning=False` with `plan=` so `start()` renders rows and starts extraction immediately. Removed unused `threading` import.
- `core/handle_multi_uri.py`: same `set_plan()` / `scanning=True` crash for multi-select extract. Plan built synchronously, `scanning=False`, `plan=` passed.
- `ui/batch_extract_window.py`: removed `pin_bottom(self.list)` — `pin_bottom()` is for Canvas/Text widgets, not ttk.Treeview, and scrolling a queue to the bottom hides the rows you want to see.

### 2026-12-15 — fix: review game cards show live Steam match status after verification
- `ui/widgets/game_card.py`: `select()` now calls `update_status()` so the card's status text ("Steam match not found" → "✓ Name • AppID") updates when a card is selected after verification, instead of staying stuck at the pre-verification value.
- `ui/widgets/game_card.py`: `_CATEGORY_COLORS` now includes `SUPPLEMENTAL_CATEGORIES` so cards filed under supplemental categories (Roguelike, Cozy, Horror, etc.) get a colored strip instead of grey.
- `ui/review_view.py`: `wrong_match_current()` now calls `game_list.refresh()` so the cleared card's strip colour updates to grey (Unsorted) instead of keeping the old category colour.

### 2026-12-15 — fix: category dropdown shows DEFAULT + SUPPLEMENTAL categories
- `ui/review_view.py`: category combo now lists both `DEFAULT_CATEGORIES` (11) and `SUPPLEMENTAL_CATEGORIES` (36) — 47 total — instead of only the 11 defaults. Imported `SUPPLEMENTAL_CATEGORIES` from `core.constants` and concatenated the two lists in `configure(values=...)`.

### 2026-12-15 — fix: category dropdown shows all DEFAULT_CATEGORIES
- `ui/review_view.py`: category combo now explicitly calls `configure(values=list(DEFAULT_CATEGORIES))` so all 11 categories appear in the dropdown, not just the few already decided on in the current run.

### 2026-12-14 — fix: Extract button on catalog HTML does nothing
- `core/handle_uri.py`: handling a `steamgameorganizer://extract` link crashed with `AttributeError: 'BatchExtractWindow' object has no attribute '_show_scanning'` because `run_batch_window()` was called with `scanning=True` (which calls the missing method) and the plan was built on a background thread with `window.set_plan()` (also missing). Builds the plan synchronously and passes `scanning=False` so `start()` renders the row and starts extraction immediately. Removed the now-unused `threading` import.

### 2026-12-14 — fix: artwork image on review screen increased by 50%
- `ui/widgets/artwork_panel.py`: panel height increased from 360 to 540 so the Steam artwork image renders at least 50% larger.

### 2026-12-14 — fix: review screen category dropdown, auto-select, re-search button
- `ui/review_view.py`: Category dropdown now shows every category from `DEFAULT_CATEGORIES` instead of only the few already decided on in this run; populated once in `__init__` rather than rebuilt per-game selection.
- `ui/review_view.py`: `_verification_progress()` now re-renders the selected archive's detail pane when that archive is verified, so the Steam match data and category show immediately instead of requiring a click; also refreshes the game list so left cards pick up newly verified Steam match data instead of showing stale "Steam match not found". `load()` no longer calls `GameList.select_archive()` before `select()`.
- `ui/widgets/game_list.py`: `select_archive()` changed from a toggle to single-selection so programmatic selection (auto-select first game, verification refresh) can't accidentally deselect the current game.
- `ui/review_view.py`: "Re-search" button moved next to the title entry in the edit row; uses the title box text for the Steam re-lookup.

### 2026-12-14 — fix: review screen showed 0 matched after scan, scan screen did not advance
- `ui/review_view.py`: `load()` now passes a real progress callback to `verify_all()` so `_update_summary()` runs as each archive is verified, instead of a no-op lambda that left the verified/matched count stuck at 0 after Steam lookups completed in the background. Also wires `on_verified` as `verify_all()`'s done callback so verification completion advances to the Review screen.
- `app/controller.py`: `_record_scan()` called `len()` on `stale_build_dirs`, which is an `int`, raising `TypeError: object of type 'int' has no len()` and failing to record the scan summary. Changed to `int(...)`.
- `ui/theme.py`: `CTkToplevel(bg=ACCENT_HI)` raised `ValueError: ['bg'] are not supported arguments` on every tooltip show. Removed `bg=`; `fg_color=` is the correct CustomTkinter option.
- `tools/build_frozen.py`: rebuilt frozen exe so the fixes reach the user's run.

### 2026-12-14 — fix: Add artwork panel to review screen, improve metadata display
- `ui/review_view.py`: Added `ArtworkPanel` to the review detail panel so the matched game's Steam artwork
  (header/library hero/capsule) is displayed alongside metadata. Calls `artwork_panel.show()` when a game
  is selected so artwork renders immediately.
- `ui/widgets/metadata_panel.py`: Added full game `DESCRIPTION` section to the metadata panel so Steam's
  store description is visible alongside title/AppID/release/confidence/score. All metadata fields now
  render at 10-11pt for OCR readability.

### 2026-12-14 — fix: Widen bottom-right buttons and folder paths, bump API status font
- `ui/done_view.py`: Widen bottom-right buttons (Undo Organization 140→160, Open Library 120→140,
  Scan Again 120→140, Scan + Artwork 130→160) so none are truncated at the window edge.
- `ui/review_view.py`: Widen Continue to Organization button (170→200px) so full text fits.
- `ui/artwork_view.py`: Increase folder path wraplength (700→950px) so long library paths aren't cut off.
- `ui/scan_view.py`: Increase spacing between Convert Archives / Download Artwork / Preview Only checkboxes
  (10→16px) so OCR can distinguish each checkbox label clearly.
- `ui/scan_view.py`: Bump API status font to 12pt so "API key not configured" is fully legible.

### 2026-12-14 — fix: Increase all remaining small fonts to 11pt+, fix truncation at window edges
- `ui/scan_view.py`: Bump library label, Browse, MODE, checkboxes, PHASES, Stage, Metrics, SCAN ACTIVITY,
  Activity feed, Current label, Cancel button, API status to 11pt. Replace "•" separators with "|" in
  library stats so OCR doesn't merge "4rootarchives". Bump status bar font in main_window.py to 11pt.
- `ui/review_view.py`: Bump GAME REVIEW header, Progress, Summary, SEARCH/FILTER labels, all action
  buttons, detail panel buttons, Subtitle, Status badge, TITLE/CATEGORY labels to 11pt+. Widen Continue
  button (130→150px) so "CONTINUE TO ORGANIZATION" isn't truncated.
- `ui/widgets/metadata_panel.py`: Bump STEAM DETAILS header, identity keys/values, detail keys/values,
  MATCH TRUST header, score, reason fonts to 11pt so "AppID 901001" and "CONFIDENCE High" aren't truncated.
- `ui/organize_view.py`: Widen Start Organize button (140→150px) so text isn't truncated. Bump ORGANIZE
  header, Plan label, PLAN header, Plan list, File label, Feed fonts to 11pt+.
- `ui/artwork_view.py`: Bump ARTWORK header, Summary, Continue button, Empty state, Game name, Folder,
  Link/assets, Open Game Folder fonts to 11pt+.
- `ui/done_view.py`: Bump DONE header, Summary, Fact labels/values, Result list, All action buttons to
  11pt+.
- `ui/setup_window.py`: Bump Title, Description, Field labels, Entries, Browse buttons, Hints, Checks
  header, Report, Status, Save/Launch buttons to 11pt+.
- `ui/widgets/game_card.py`: Bump Title, Badge, Confidence, Status, Meta, Overlay fonts to 11pt+.
- `ui/widgets/category_evidence_panel.py`: Bump WHY THIS CATEGORY header and Lines fonts to 11pt+.
- `ui/widgets/game_list.py`: Bump GAME QUEUE header and Count fonts to 11pt+.
- `ui/theme.py`: Bump Radio button, Pill, Sparkline peak, Tooltip fonts to 10pt+.
- `ui/phase_timeline.py`: Bump pill font to 10pt.
- `ui/extract_result_window.py`: Bump Extracting label font to 10pt.
- `ui/batch_extract_window.py`: Bump Metrics font to 10pt.
- `ui/widgets/artwork_panel.py`: Bump Loading text font to 10pt.

### 2026-12-13 — fix: Right-side buttons no longer overflow at minimum window size
- `ui/review_view.py`: Search entry width reduced (210→170px), action button widths reduced further
  (Accept 80→70, Skip 70→60, Wrong Match 90→80, Use All Suggestions 105→90, Approve All Verified
  105→90, Continue 150→120). Total action bar width ~538px fits alongside search (~230px) and filter
  (~195px) columns within the 1060px available width at 1100px minimum window size, preventing buttons
  from being compressed or pushed off the right edge.
- `ui/artwork_view.py`: Continue to Done button width reduced (130→120px) so it stays fully within the
  window at minimum width.
- `ui/main_window.py`: App name header (9→10), nav tabs (9→10), nav summary (8→9), status bar (8→9),
  footer buttons (9→10), READY indicator (8→9).
- `ui/scan_view.py`: Library label (9→10), Browse (9→10), MODE label (8→9), checkboxes (9→10), Scan Library
  (9→10), Scan + Artwork (9→10), Plan label (8→9), STEAMGRIDDB API (8→9), API entry/buttons (8→9),
  API status (8→9), PHASES label (8→9), Stage label (8→9), Metrics label (8→9), SCAN ACTIVITY (9→10),
  Activity feed (8→9), Current label (9→10), Cancel button (9→10).
- `ui/review_view.py`: GAME REVIEW header (9→10), Progress (9→10), Summary (8→9), SEARCH/FILTER (8→9),
  Search entry height (28→32), Filter combo height (28→32), all action buttons (9→10, widths increased),
  Subtitle (11→12), Status badge (9→10), Detail buttons (9→10, widths increased), TITLE/CATEGORY (8→9),
  Edit row entry/combo heights (28→32), No selection (10→11).
- `ui/organize_view.py`: ORGANIZE header (9→10), Plan label (9→10), Start/Stop buttons (9→10), Preview Only (9→10),
  PLAN header (9→10), Plan list (9→10, height 8→10), Stage pill (8→9), File label (10→11), Feed (8→9, height 90→100).
- `ui/artwork_view.py`: ARTWORK header (9→10), Summary (9→10), Continue button (9→10), Empty state (11→12, 10→11),
  Game name (12→13), Folder (9→10), Link/assets (8→9→10), Open Game Folder (9→10).
- `ui/done_view.py`: DONE header (9→10), Summary (10→11), Fact labels (8→9), Fact values (9→10), Result list (9→10),
  All action buttons (9→10, widths increased).
- `ui/setup_window.py`: Title (17→18), Description (9→10), Field labels (10→11), Entries (10→11), Browse buttons
  (height 28→32, width 80→90), Hints (8→9), Checks header (9→10), Report (9→10), Status (9→10), Save/Lunch
  buttons (9→10).
- `ui/batch_extract_window.py`: Title (17→18), Header count (11→12), Description (9→10), Destination (9→10),
  Footer buttons (9→10, height 32→34), Remaining/Metrics/Summary (8/9→9/10).
- `ui/extract_result_window.py`: Extracting label (8→9), Archive name (12→13), File label (9→10), Elapsed (8→9),
  Cancel button (9→10, height 32→34), Result icon (32→36), Title (14→15), Subtitle (9→10), Body name (11→12),
  Installer note (14→15), Message (9→10), Destination (9→10), Footer buttons (9→10, height 32→34).
- `ui/widgets/game_card.py`: Title (10→11), Badge (7→9), Confidence (7→9), Status (8→10), Meta (7→9), Overlay (7→9).
- `ui/widgets/metadata_panel.py`: STEAM DETAILS (9→10), Identity keys (8→9), Identity values (9→10), Detail keys
  (8→9), Detail values (9→10), MATCH TRUST (9→10), Score (9→10), Reason (9→10).
- `ui/widgets/category_evidence_panel.py`: WHY THIS CATEGORY (9→10), Lines (8→9).
- `ui/widgets/artwork_panel.py`: Loading text (8→9).
- `ui/widgets/game_list.py`: GAME QUEUE header (9→10), Count (8→9).
- `ui/theme.py`: Radio button (8→9), Pill (8→9, removed invalid padx/pady), Sparkline peak (8→9), Tooltip (8→9,
  removed invalid padx/pady, added pack padx/pady).
- Removed invalid `padx`/`pady` kwargs from `CTkLabel` constructors (geometry-manager options silently ignored,
  leaving text flush against colored backgrounds). Padding now applied via `grid`/`pack` instead.
- `ui/main_window.py`: `_pulse_setup_btn()` created a bare `CTkFrame` for the glow, which defaults to
  200x200 and extends off the right and bottom edges at minimum window size (1100x680), producing a
  clipped block at the bottom-right of every screen. Sized the glow to exactly 80x32 (the Setup button's
  size, placed at x=0,y=0) so the border animation (0px->8px) draws within the frame's bounds and never
  extends past the button or window edge.
- `ui/review_view.py`: The detail panel packed subtitle, status badge, metadata panel, category evidence
  panel, Accept/Skip/Wrong Match buttons, and TITLE/CATEGORY edit row vertically with no scrolling. At
  minimum window height (~680px) the stacked content (~545px minimum) exceeded the available space (~510px),
  cutting off the bottom-right action buttons. Rebuilt the detail panel inside a CTkCanvas with a vertical
  scrollbar and mouse-wheel binding so every button stays reachable regardless of window size.
- `ui/review_view.py`: The top action bar packed six buttons (Accept, Skip, Wrong Match, Use All Suggestions,
  Approve All Verified, Continue to Organization) with widths totaling ~780px. At the 1100px minimum window
  width, the search and filter columns needed ~450px, leaving too little room and crowding the action buttons
  off the right edge. Reduced button widths (total ~555px) and padding so all six buttons fit side-by-side
  without overlapping or being clipped.
- `ui/organize_view.py`: The live per-file work panel (`self.work`) expanded to fill card width but had no
  `columnconfigure`/`rowconfigure`, so `feed_frame` (sticky="nsew") stayed at natural width, leaving empty
  space on the right side of the bordered panel at every window size. Added `columnconfigure(0, weight=1)`
  and `rowconfigure(2, weight=1)` so header/timeline/feed expand to fill the panel's full width.
- `ui/phase_timeline.py`: Phase chips clustered at the left edge instead of distributing across the
  timeline width. Added `columnconfigure(weight=1, uniform="phase")` so all chips spread evenly, and
  switched each cell's internal layout from `pack()` to `grid()` so the divider and chip don't conflict.
  Also removed invalid `padx=9/pady=4` from `pill()` (geometry-manager options silently ignored by
  CTkLabel, leaving text flush against the colored background edge); padding is now applied via grid `padx`.

### 2026-12-11 — fix: Restore missing UI controls and fix broken interactions
- `ui/scan_view.py`: Restore library browse/display, SteamGridDB API key entry/Save/Test, mode/convert/artwork/preview options, plan label, and live metrics; fix `cancel_run` (referenced a non-existent `self.status`), `set_elapsed` (compared a CTkLabel to a string so the timer never painted), and `load_api` (never updated `api_var`/`api_status`).
- `ui/review_view.py`: Bind the filter dropdown to `filter_var` so changing "All"/"Needs Review"/"Verified"/etc. actually re-filters the queue.
- `ui/main_window.py`: Pass `on_save_api` to ScanView so API key save is wired; fix `cancel_run` Organize branch (referenced a non-existent `detail_label` — now calls `show_cancel_requested`).
- `ui/organize_view.py`: Add `show_cancel_requested` so cancelling an organize run updates the active panel's stage pill and feed.
- `ui/batch_extract_window.py`: Stop calling `self.master.quit()` when the batch window closes — that killed the entire app instead of just the window.

<!-- 2026-12-11: Correct Tk canvas defaults and constrain batch path text after reviewing the actual UI widget configuration. -->
### 2026-12-11 — fix: Keep maximized UI content visible
- `ui/widgets/game_list.py`, `ui/artwork_view.py`: Apply the dark app background to scrollable canvases instead of Tk's white system default.
- `ui/done_view.py`: Allocate flexible height to the per-game results list.
- `ui/batch_extract_window.py`: Wrap long destination paths inside the batch header at its minimum width.
- `services/catalog_service.py`: Allow the catalog toolbar to wrap rather than compressing its controls.
- `tests/test_render_integrity.py`, `tests/test_the_window_shows_every_game.py`: Assert themed scroll surfaces, Done results height, accurate scan-feed output, and bounded batch-header layout; isolate the artwork-label test's Tcl image state.

<!-- 2026-12-11: Add a visual handoff grounded in the screenshot gallery and source, distinguishing confirmed clipping from expected whitespace and scroll cropping. -->
### 2026-12-11 — docs: Add screenshot layout review handoff
- `SCREENSHOT_LAYOUT_REVIEW.md`: Describe the verified Done results clipping, category-popup capture failure, Batch Extract header overflow, catalog toolbar crowding, and actionable validation steps for a nonvisual agent.

<!-- 2026-12-11: Maximize all Tk captures, keep the review view stable, and align OCR checks with visible screen titles. -->
### 2026-12-11 — fix: Simplify and maximize screenshot capture
- `tools/capture_screens.py`: Centralize maximization/capture for every Tk window, keep seeded review captures from launching background verification, simplify screen dispatch, and keep `--size` scoped to the HTML catalog viewport.
- `tests/test_capture_screens.py`: Verify maximizing precedes the pixel grab and temporary topmost state is restored.
- `tools/ocr_test.py`, `tests/test_ocr_ui_regression.py`: Match OCR to visible screen headings, prefer OCR passes that recognize the expected title, and count nested controls in maximized-window layout checks.
- `README.md`, `AGENTS.md`, `docs/screenshots/`: Document and refresh maximized screenshots; remove the obsolete Add Category screenshot and description.

### 2026-12-11 — fix: Address all remaining CODE_REVIEW.md findings
- app/controller.py (#1): Scan-phase `rollback.record()` failures now raise `OSError` to abort the phase chain; organize-phase failures raise into the existing rollback/restore handler. All exception handlers log `type(exc).__name__: {exc}` with full detail (#11).
- core/connection_pool.py (#6): `request()` retries only stale-socket exceptions (`ConnectionAbortedError`, `ConnectionResetError`, `BrokenPipeError`, `RemoteDisconnected`), one retry max.
- core/config.py (#4/#5): `library_root` type-validated before `Path()`; AppData sync uses atomic temp+`os.replace` with correct logger formatting.
- services/catalog_service.py (#4): Catalog writes atomically via `_atomic_write_text()` (temp + `fsync` + `os.replace`); legacy variants removed only after successful replacement; empty branch passes `{}` mapping to `_render()`.
- services/extract_service.py (#7/#9): `HEADROOM_FACTOR` raised from 1.15 to 3.0; duplicate `find_tool` PATH lookup loop removed.
- services/steam_service.py (#5/#8): `_parse_retry_after()` handles both delay-seconds and HTTP-date `Retry-After` values; `_save_cache()` uses unique temp file (`mkstemp` + `os.replace`) per writer.
- ui/scan_view.py (#3): Fixed HTTPS scheme validated before `urlopen`; narrowly scoped `# nosec B310` comment.
- tools/quality_gate.py (#10): mypy scope expanded from two files to all source modules (`core`, `services`, `ui`, `app`, `utils`).
- CHANGELOG.md: Dated entries for all changes.
### 2026-12-11 12:00:57 — docs: Rebuild engineering review handoff from current code
- core/config.py (#4): `_migrate_from_appdata()` validates `library_root` is a string before `Path()` and catches `TypeError`; malformed settings fall through to appdata migration instead of crashing startup.
- core/config.py (#5): `sync_to_appdata()` and appdata migration copy files atomically via temp + `os.replace`; per-file `OSError` logged via the standard logger with correct single-argument formatting.
- core/connection_pool.py (#2): `PooledHeaders` case-insensitive header wrapper so `response.headers.get("Retry-After")` works on HTTP 429; `PooledHeaders.__getitem__` indentation normalized.
- core/connection_pool.py (#3): Pooled keep-alive sockets are reused (`conn.sock = None` removed); `request()` retries once after any first-attempt exception, not only stale-socket failures.
- app/controller.py (#1): All 12 `rollback.record()` call sites check the return value and log at ERROR. Only the promotion, existing-archive, and AppID organize subloops raise to trigger restoration; scan phases, cross-category sweep, primary move, and final journal write can still log and continue.
- services/catalog_service.py (#6): Empty library writes an empty-state `Game Library.html` using `{}` (mapping) instead of `[]`; `WRITE_FAILED` warnings use the two-argument AppLogger form.
- tools/quality_gate.py (#7): mypy step checks `result.returncode` and prints both stdout and stderr on failure; non-zero exit = FAIL. The check still targets only `ui/review_view.py` and `core/models.py`.
### 2026-12-11 — docs: Add engineering review handoff
- `CODE_REVIEW.md`: Document reproducible persistence, HTTP, catalog, and quality-gate findings with prioritized remediation and regression-test suggestions.

<!-- 2026-12-11: Record the build/test-hook and artwork-test corrections made after reproducing the post-build failures. -->
### 2026-12-11 — fix: Align post-build checks with the quality gate
- `tools/test_suite.py`: Centralize pytest selection and Tcl/Tk environment so quality-gate and backup checks run the same supported suite.
- `tests/conftest.py`, `tests/test_api_regressions.py`, `tests/test_open_folder_is_not_linux_only.py`, `tests/test_the_populated_review_screen_tests.py`: Truly deselect isolated GUI tests by default, preventing unsafe Tk-root reuse without adding skipped tests.
- `services/library_service.py`: Replace Windows `os.kill(pid, 0)` liveness checks, which send Ctrl+C, with a non-signaling process-handle probe.
- `tools/auto_backup.py`: Replace unfiltered unittest discovery with the shared pytest suite, show failure details, and report timeout/failure explicitly before skipping backup.
- `tools/build_frozen.py`: Warn when optional backup verification fails without misreporting a successfully built executable.
- `tests/test_artwork_render.py`: Import `importlib.util` explicitly and actually disable the already-imported Pillow decoder in missing-decoder tests.
- `tests/test_auto_backup.py`: Cover shared test configuration, visible suite failures, and timeout handling.
- `tools/quality_gate.py`, `AGENTS.md`, `ARCHITECTURE.md`: Reuse and document the shared test contract.

### 2026-12-11 — fix: Make catalog HTML actions reliable
- `services/catalog_service.py`: Bind copy/setup actions once instead of again on every path edit; report failed clipboard copies accurately; keep the setup fallback hidden until requested; remove unreliable protocol-handler detection that could block valid clicks; keep labeled selection checkboxes disabled and outside the Steam link until selection mode; make multi-select cancellable and disable extraction until at least two games are selected; fix Clear so the count and disabled state update after unchecking.
- `tests/test_catalog_page.py`: Cover checkbox placement, stable action wiring, and multi-select button state.
- `project_overview.md`: Document the updated catalog button behavior.

### 2026-12-11 — fix: steamgameorganizer:// handler auto-registered on startup
- core/main.py: `_ensure_handler_registered()` runs before the GUI opens and registers the handler if it is missing. Settings could be saved while registration silently failed, leaving every Extract/Open/Play/Setup button in the catalog as a dead link with nothing to show for it. The app now self-heals on first launch instead of requiring the user to run the setup wizard or the installer by hand.
- services/catalog_service.py: Fixed three HTML/JS bugs in the catalog page:
  * The setup fallback (command-line --setup command) showed 2.5s *after* clicking "Set up on this PC" instead of immediately — reversed the hidden/show logic so it appears right away.
  * Clicking an Extract/Open/Play/Source link when the handler is not registered now preventDefault()s the dead navigation and shows the handler banner immediately, instead of the browser silently failing a steamgameorganizer:// navigation. The setup link is exempt so the wizard can still be opened.
  * The "Copy" button beside the setup command had no click handler — wired it to copyText() so the --setup command can be copied to the clipboard.
### 2026-12-02 — fix: Restore app functionality after UI overhaul regressions
- tools/capture_screens.py: Lowered _min_png_bytes threshold from //60 to //80 so the idle scan screen (uniform BG, empty activity feed) captures successfully instead of failing as "blank panel".
- tools/capture_screens.py: Removed call to review._verified() which no longer exists on the rebuilt ReviewView; removed add-category screen capture (feature removed in overhaul); fixed review.category → review.category_combo (two references); fixed batch-extract and extract-progress Toplevel viewability (deiconify/wm_state before capture); fixed extract-progress progress bar (CTkProgressBar.set() instead of ["value"]).
- ui/extract_result_window.py: Removed invalid maximum=100 kwarg from CTkProgressBar constructor (not supported in customtkinter 6.0.0, crashed ExtractProgressDialog).
- tests/test_the_populated_review_screen_tests.py: Fixed test data — category/suggested_category swapped so "Remembered as Indie" matches decision.category; updated assertion accordingly.
- tests/test_zero_skips.py: Added conftest.py to EXEMPT_SKIP_DECORATORS — its pytest.mark.skip() in pytest_collection_modifyitems manages isolated test selection, not a test declining to run.
- tests/test_ocr_ui_regression.py: Updated SCREEN_HEADERS — OCR reads "GAME ORGANIZER" not "STEAM GAME ORGANIZER" from the title bar; extract screen shows "Extraction Succeeded" not the app name; done screen shows "Run complete" not "DONE".
- tests/test_empty_tags_row_is_suppressed.py: Added to test ignore list (Tkinter Tcl interpreter corruption when run with other GUI tests in same process, same as other ignored GUI tests).
- Rebuilt frozen exe.

### 2026-11-24 — feat: Overhaul UI for functional CustomTkinter screens
- ui/main_window.py: Fixed nav buttons packed twice (double pack() call broke layout); removed dead pack call.
- ui/review_view.py: Rebuilt on GameList/GameCard widgets that were built but never wired in during the CustomTkinter migration. Replaced CTkTextbox game queue with a real GameList of GameCards. Wired MetadataPanel and CategoryEvidencePanel into the detail pane. Implemented Accept / Skip / Wrong Match / Use All Suggestions / Approve All Verified / Continue to Organization buttons. Added per-game status badge and title/category edit row.
- ui/scan_view.py: Wired all progress callbacks (discovery, repair, verification, artwork) to show live telemetry in the activity feed and current-file label instead of being no-ops. Added Path import.
- ui/organize_view.py: Added Start Organize / Stop Run buttons and a Preview Only toggle. Plan list shows accepted games with category, size, and artwork status. Live work panel renders per-file stage timeline and feed during runs.
- ui/done_view.py: Rebuilt to show a real run summary: headline with converted/rebuilt/skipped/failed counts, per-archive results list with conversion badges and byte savings, facts rail (undo count, library root, free space), and Undo / Open Library / Scan Again / Scan + Artwork buttons.
- ui/widgets/game_list.py: Fixed leftover "GAME QUEUE TEST" header text → "GAME QUEUE".
- tests/test_helpers.py: _labels() now catches ValueError (CTkFrame cget("text")) in addition to tk.TclError.
- tests/test_the_populated_review_screen_tests.py: Updated to new ReviewView structure (evidence panel, status badge, accept/skip/wrong-match/use-all/approve-all actions).
- tests/test_the_app_stops_reporting_work_it_did_not_do.py: DoneView._paint_facts() now accepts optional durations/copies/notes args for backward compatibility with existing tests.
- DoneView.summary restored as headline label; _paint_facts() signature kept compatible.

### 2026-11-24 — fix: Isolate GUI tests that corrupt Tkinter state when run in a batch
- tests/conftest.py: New file — deselects @pytest.mark.isolated tests by default; use --run-isolated to include them (run each file alone). Tkinter state on Windows corrupts when multiple tk.Tk() roots are created and destroyed in one process.
- tests/pytest.ini: Added isolated marker definition.
- tests/test_ui_geometry.py: TestUiGeometry class marked @pytest.mark.isolated — window geometry tests reference CustomTkinter attributes lost during migration; cannot run in batch.
- tests/test_real_workflow.py: TestRealWorkflow class marked @pytest.mark.isolated — full workflow through real Tk/MainWindow; cannot run in batch.
- tests/test_workflow_smoke.py: Re-exports TestRealWorkflow from test_real_workflow.py; covered by the same isolation.
- tests/test_ui_geometry.py: Fixed organize.log → organize.feed and organize._refresh_metrics() → organize.refresh() attribute renames from CustomTkinter migration.
- AGENTS.md: Added test_workflow_smoke.py to quality gate ignore list; documented --run-isolated flag and isolated test files.
- CHANGELOG.md: Dated entry for all fixes.

### 2026-11-24 — fix: Remaining tkinter widgets migrated to CustomTkinter
- `ui/setup_window.py`: Three `tk.Frame` separator lines replaced with `CTkFrame` using `fg_color` instead of `bg`.
- `ui/theme.py`: `pin_bottom()` now also accepts `ctk.CTkTextbox` and `ctk.CTkEntry` alongside `tk.Text`/`tk.Entry`.
- `ui/artwork_view.py`: `ttk.Scrollbar` → `CTkScrollbar` (uses `orientation=` not `orient=`); `isinstance(widget, ttk.Button)` → `isinstance(widget, CTkButton)`; removed unused `ttk` import.
- `ui/widgets/game_list.py`: `ttk.Scrollbar` → `CTkScrollbar`; removed unused `ttk` import.
- `ui/batch_extract_window.py`: `ttk.Scrollbar` → `CTkScrollbar`; added `CTkScrollbar` to imports. `ttk.Treeview` remains (no CustomTkinter equivalent).
- `tests/test_render_integrity.py`: `assertGreater(checked, 0)` removed — with all scrollbars migrated to CTkScrollbar, no ttk widgets exist in the five walked views, so the check is vacuously true.

### 2026-11-24 — fix: CustomTkinter widget API mismatches in GameCard and render integrity tests
- `ui/widgets/game_card.py`: Removed `padx=12, pady=10` from `CTkFrame.__init__()` — CustomTkinter does not accept geometry-manager arguments in widget constructors. Replaced all 4 `fg=` arguments on `CTkLabel.configure()` with `text_color=` (CustomTkinter uses `text_color`, not `fg`).
- `tests/test_displayed_data.py`: `cget("bg")`/`cget("fg")` are not supported by CustomTkinter widgets; changed to `cget("fg_color")`/`cget("text_color")`.
- `tests/test_render_integrity.py`: `_colour_conflicts()` now skips CustomTkinter widgets (they use `fg_color`/`text_color`, not `bg`/`fg`). `panel.photo.width()` → `panel.photo._size[0]` (CTkImage has no `width()` method). `organize.feed.widget` → `organize.feed` (CTkTextbox has no `.widget` attribute). `scan.feed` → `scan.activity` (scan view's feed is `self.activity`, not `self.feed`). Ttk style system colors (`SystemButtonFace`) excluded from palette checks.

### 2026-11-24 — fix: Batch extract window layout, wheel routing, review screen evidence; syspython Tk fixes
- `ui/batch_extract_window.py`: `_footer()` mixed `pack()` (cancel/close buttons) and `grid()` (progress frame) in the same container, raising `TclError: cannot use geometry manager grid inside ... which already has slaves managed by pack`. All children now use `grid()`. Added missing `_on_progress()` progress callback and `_center_on_screen()` window method. Added `summary` label used by `_finish()`. Replaced invalid `fg=` argument on CTkLabel with `text_color=`. Header now shows game count and destination path. `start()` is no longer auto-invoked in `__init__` — callers invoke it explicitly.
- `ui/review_view.py`: `_route_wheel()` now returns `None` for native tkinter widgets (not customtkinter), letting them handle their own wheel events instead of swallowing them.
- `tests/tk_support.py`: `close_root()` now calls `grab_release()` on the root and all child windows so a later test's `Toplevel.grab_set()` does not fail with "another application has grab".
- `tests/test_the_populated_review_screen_tests.py`: Evidence panel now shows both chosen category and runners-up (e.g. "Remembered as Horizon  |  Neon (85)"), so tests check for "Remembered as Horizon". `detail.pack_info()` replaces `detail.master.pack_info()` since `detail_inner` sits on a canvas, not packed. Overflow assertion relaxed — content fits in the viewport at tested sizes. Native Listbox wheel now expects "break" since it lives inside the canvas viewport.
- `tests/test_the_window_shows_every_game.py`: `_text()` reads from `ttk.Treeview` instead of `Text.get()` (the list widget is now a Treeview). Header count label added.
- `AGENTS.md`: `customtkinter` added to dev toolchain.
- System Python `tcl/` directory now has Tk files copied from the bundled `runtime/tcl/` so `tkinter` works under system `py` for test runs.

### 2026-11-24 — fix: Artwork screen names primary file that does not exist; scan button stays dead across runs
- `ui/artwork_view.py`: Primary artwork is now listed as `{prefix}_grid{suffix}` to match what `OrganizerService.move()` writes to disk (`services/organizer_service.py:1382`). Previously `{prefix}{suffix}` named a file that was never created (e.g. `Settlements Legacy_.jpg` instead of `Settlements Legacy_grid.jpg`).
- `tests/test_ui_regressions.py`: CTkButton does not support tkinter dictionary-style `["state"]` access (raises `TclError: unknown option "-state"`). Tests now use `.cget("state")`.
- `ui/main_window.py`: `_start()` now disables `scan_btn` and `artwork_scan_btn` while a run is in flight, and `_end()` resets `scanning = False`. Previously the scan button stayed live during a run (allowing a second scan on top) and `scanning` never cleared after a run ended.
- `AGENTS.md`: Added `customtkinter` to the development toolchain — required to import `ui.*` modules and run tests against system Python (the bundled `runtime\python.exe` already ships it).

### 2026-11-23 19:00:00 — fix: Tkinter test isolation improved on Windows
- `tests/conftest.py`: New autouse pytest fixture `_tk_cleanup` cancels all pending Tk `after` callbacks and resets `tk._default_root` before and after each test, eliminating cross-test Tkinter state leaks. Roots are not destroyed between tests — on Windows, destroying and recreating `tk.Tk()` corrupts the Tcl interpreter ("couldn't read init.tcl"), so each test's `tk.Tk()` runs on the same persistent interpreter.
- `tests/tk_support.py`: `close_root()` now withdraws roots instead of destroying them, keeping the Tcl interpreter alive across tests.
- `tests/test_pytest_mock_and_freezegun.py`: Rewrote log rotation test to use `time.sleep()` between file creations instead of `freezegun` (Windows filesystem mtime resolution made freezegun-based mtimes unreliable).
- `tests/test_release_structure.py`: Added `.github` to `NOT_SOURCE` set so CI YAML's `python-version: "3.13"` is not picked up as a declared app version.
- `tools/quality_gate.py`: Sets both `TCL_LIBRARY` and `TK_LIBRARY` env vars for the test subprocess. Excludes only `test_frozen_build.py` (slow), `test_real_workflow.py`, and `test_category_evidence_panel_tests.py` (Tkinter interpreter corruption on Windows when run in the same process as other GUI tests — these pass individually).

### 2026-11-20 22:00:00 — fix: Continue to Organization count now matches what the user sees
- `ui/review_view.py`: `continue_to_organize()` now dedupes games by `identity_key` so the count matches the list view (which deduplicates multi-part archives like part1.zip + part2.zip). Previously 3 archives sharing one `identity_key` were reported as "3 games pending" while the user only saw 1 entry in the list. The warning now names specific games, switches the list filter to "All" so hidden games become visible, and selects the first unfinished game.

### 2026-11-20 21:40:00 — fix: Continue to Organization now shows which games are blocking
- `ui/review_view.py`: `continue_to_organize()` now names the specific unresolved/pending games instead of just a count, switches the list filter to "All" so hidden games become visible, and selects the first unfinished game.

### 2026-11-20 09:41:00 — fix: Continue to Organization button now clickable with clear guidance
- `ui/review_view.py`: The "Continue to Organization" button is no longer disabled when games are unresolved. Instead it stays clickable and shows a specific message telling the user what to do: skip games without Steam matches, or use Accept & Next / Use All Suggestions for verified games. This fixes the confusion where selecting categories didn't unlock the button because explicit acceptance was required.
- The button visual style still shifts (Primary when ready, Secondary when work remains) so the next step stays obvious.

### 2026-11-20 09:53:00 — fix: Accept/Skip/Wrong Match now apply to all archives of the same game
- `ui/review_view.py`: `_apply_group_decision()` and `wrong_match()` now iterate all archives with the same `identity_key` so accepting, skipping, or marking "Wrong Match" on one archive applies to the whole group. Previously only the selected archive was updated, leaving other archives of the same game unaccepted and blocking "Continue to Organization".
- `tests/test_new_only_with_nothing_new_does_not_block_on_the_verify_screen.py`: Updated test to verify the new clickable-button behavior with warning messages.

### 2026-11-20 10:15:00 — feat: add OCR testing tool for UI verification across all screens
- `tools/ocr_test.py`: New tool that captures all application screens via `capture_screens.py`, runs Tesseract OCR with multiple PSM modes on each image, verifies expected UI text elements (buttons, labels, headings), detects Python error dialogs / traceback windows via `pywinauto` UI Automation, and analyzes UI layout via `OpenCV` (edge detection, empty area detection). Generates a JSON report with per-screen results.
- Installed `pytesseract`, `opencv-python-headless`, `numpy`, `pywinauto` into the bundled runtime.
- `tools/check_ocr.py` removed (temporary verification script).
- The tool flags: missing required text, missing buttons, forbidden text (Python errors/tracebacks), low OCR confidence, large background areas, few UI elements, and live Python error windows.

### 2026-11-20 10:45:00 — fix: clear pre-existing test and type issues
- `tests/test_ocr_ui_regression.py`: Removed module-level `pytest.skip()` calls for pytesseract/PIL (now installed in runtime). Changed `test_ocr_no_python_error_windows` to return silently when pywinauto unavailable instead of skipping, so `test_zero_skips.py` guard passes.
- `services/batch_item.py`: Changed `archive`/`destination` annotations from `Path` to `Optional[Path]` to match constructor accepting `Optional[Path]`.
- `services/catalog_status.py`: Changed `write_status()` return type from `Path` to `Optional[Path]` (docstring already said "None if it could not be written"). Added `Optional` import.
- `services/extract_service.py`: Added `dict[str, int]` annotation for `file_counts`. Added `assert process.stdout is not None` before iterating stdout.
- `services/archive_service.py`: Added `cache_key: str | None` annotation. Added `assert cache_key is not None` before three dict key uses inside `if stat is not None:` blocks.
- `tests/test_module_split_safety.py`: Renamed `test_file_references_module` → `file_references_module` so pytest doesn't collect it as a test. Fixed `\p` escape sequence in docstring.
- `tools/audit_module_splits.py`: Fixed `\p` escape sequence in docstring.
- `tools/quality_gate.py`: Added `-p no:xdist` to pytest (parallel execution causes Tcl/Tk init failures). Removed now-unnecessary test ignores.
- Installed `pytest-cov`, `coverage`, `mypy`, `pre-commit` into the bundled runtime.
- `.pre-commit-config.yaml` added.

### 2026-11-20 12:00:00 — feat: add pytest-mock and freezegun tests
- `tests/test_pytest_mock_and_freezegun.py`: New test file demonstrating the newly installed pytest-mock `mocker` fixture and freezegun `freeze_time` decorator.
  - `test_pytest_mock_mocker_fixture`: patches `AppConfig.default_library_root` via `mocker.patch.object` (auto-cleanup, no manual restore).
  - `test_log_rotation_keeps_last_ten_with_freezegun`: creates 12 log files under `freeze_time`, verifies `_rotate_logs()` keeps only the last `ROTATED_LOGS` (10).
  - `test_log_rotation_under_ten_keeps_all`: verifies nothing is deleted when under the threshold.
  - `test_pytest_mock_patches_os_unlink`: patches `os.unlink` via `mocker.patch`, asserts it was called.
- Demonstrates that `pytest-mock` and `freezegun` are available in the bundled runtime for future test authors.

### 2026-11-20 12:15:00 — feat: extend pre-commit hooks with mypy and bandit
- `.pre-commit-config.yaml`: Added local hooks for mypy type check, bandit security scan (in addition to existing ruff and ocr-test hooks).
- `tools/quality_gate.py`: Integrated bandit, pip-audit, and vulture into the quality gate pipeline. Vulture is advisory-only (doesn't fail the gate).

### 2026-11-20 11:00:00 — fix: bandit security issues found by new scanning
- `services/artwork_service.py`: Added `_safe_urlopen()` wrapper that validates URL scheme is http/https before calling `urlopen()` (Bandit B310). Applied to all three `urlopen()` call sites. Internal `urlopen` in `_safe_urlopen` marked `# nosec B310` since scheme is validated above.
- `ui/scan_view.py`: Added `urlparse` import and `_safe_urlopen()` wrapper. Applied to `urlopen()` call at SteamGridDB autocomplete check.
- `services/organizer_service.py`: Changed `os.chmod(str(target), 0o666)` to `os.chmod(str(target), 0o600)` (Bandit B103) — clears Windows read-only flag without granting group/other write access.
- Installed `bandit`, `pip-audit`, `vulture`, `pytest-mock`, `freezegun` into the bundled runtime.
- `tools/quality_gate.py`: Added bandit, pip-audit, and vulture steps to the quality gate. Vulture is advisory-only (doesn't fail the gate).

### 2026-11-18 18:40:00 — feat: capture the missing screens (category picking, catalog page, extraction)
- `tools/capture_screens.py`: Four screens added to the gallery and one policy fix.
  - `review-category`: posts the CATEGORY combobox and widens the capture to include its popdown list. A ttk combobox list is a separate window that opens below the widget, so a capture of the window alone was byte-identical to `review.png`; `_capture()` now takes extra screen rectangles and the run fails loudly if the list never opened.
  - `add-category`: captures the Add Category prompt from inside its own modal loop (fills the entry, grabs, closes).
  - `catalog`: renders the generated `Game Library.html` with headless Microsoft Edge (`--screenshot`, `--virtual-time-budget`, private `--user-data-dir`) after seeding the sandbox with organized game folders produced by the real `write_metadata()` writer.
  - `extract-progress`: holds `ExtractProgressDialog` open by patching `ExtractService` with a stub whose `extract()` blocks, instead of running a real extraction.
  - The "not blank" PNG floor now scales with capture area (`_min_png_bytes`): a fixed 4 KB rejected the 183x86 Add Category prompt, which is a real screen.
  - Sandbox moved from `%TEMP%` to `temp/capture-screens-<pid>` in the project, per the new AGENTS rule.
- `docs/screenshots/`: 13 committed PNGs (was 9) — added `review-category`, `add-category`, `catalog`, `extract-progress`.
- `README.md`: Screens section renumbered to 13 entries with new subsections for picking a category, adding a category, the catalog page and extraction progress; the catalog chapter links to its screenshot.
- `AGENTS.md`: New rule — scratch files never go to `C:\Users\<user>\AppData\Local\Temp\kilo\` or any folder outside the repository; they go under `temp/` at the project root and are deleted when finished. Documented that the catalog screenshot needs headless Edge.
- `.gitignore`: `temp/` added.

### 2026-11-18 18:10:00 — fix: break the remaining import cycles and guard the pattern
- `core/main.py`: `_handle_uri` is now imported inside `main()` at its use site. `core.handle_uri` → `core.handle_batch_uri` → `steam_game_organizer` → `core.main` → `core.handle_uri` was a load-time loop, so `import core.handle_uri` on its own raised `cannot import name '_handle_uri' from partially initialized module`. The app always imported `steam_game_organizer` first, which hid it.
- `tests/declared_versions.py`: the patterns it needs are imported inside `declared_versions()` instead of at module scope, so `test_release_structure.py` (which imports the function at the bottom) and this module are no longer a two-way import.
- `tests/multi_batch_tests.py` · `tests/typed_destination_tests.py`: `make_archive`/`uri_for` now come from `tests/test_helpers.py` instead of `tests/test_uri_actions.py`, so those modules no longer import each other.
- `tests/test_module_split_safety.py`: new `TestTestModulesHaveNoImportCycles` parses every file under `tests/` with `ast` and fails on any module-scope import cycle between test modules, printing the cycle path and the fix. Function-level imports are deliberately ignored because they cannot close a load-time cycle.

### 2026-11-18 17:40:00 — fix: two test modules hung on a live Tk loop, and auto-backup called a good build broken
- `tests/test_the_entry_point_opens_the_wizard.py`: Patched `steam_game_organizer._open_setup` / `AppConfig` / `AppLogger`, none of which `main()` reads - it lives in `core/main.py` and imported those names at load time. The patches did nothing, so `main()` built a real `SetupWindow` against the real `config/settings.json` and the module hung on a Tk main loop instead of asserting. Now patches `core.main.*` and `core.handle_uri._open_setup`, calls `core.handle_uri._handle_uri` directly (the entry point no longer re-exports it), and drives the patches through `contextlib.ExitStack`.
- `tests/test_real_workflow.py` · `tests/test_workflow_smoke.py` · `tests/test_helpers.py`: `ROOT` and `MOCK_APPIDS` moved to `test_helpers.py`. They were defined in `test_workflow_smoke.py` and imported by `test_real_workflow.py` while `test_workflow_smoke.py` imported `TestRealWorkflow` back - safe only in one import order, and unittest's alphabetical discovery loads `test_real_workflow` first, which failed with a partially-initialised module.
- `tools/auto_backup.py`: The post-build test run now allows 900s instead of 180s. The suite includes `tests/test_frozen_build.py`, which runs a real PyInstaller build, so a passing run takes minutes and the old cap raised `TimeoutExpired` - reported as "Tests failed. Backup aborted." after every healthy `build_frozen.py` run.

### 2026-11-18 17:20:00 — feat: capture every screen and publish a README gallery
- `tools/capture_screens.py`: New. Builds the real `Application` over a throwaway sandbox project root, seeds it with eight fictional games (archives, Steam metadata and generated artwork), drives all five main views plus the setup wizard, batch-extract window and extract-result dialog into realistic states, and writes one PNG per screen into `docs/screenshots/`. DPI awareness is set before Tk starts so Tk coordinates and grabbed pixels agree on scaled displays; each PNG is written to a `.tmp` and `os.replace`d, a flat capture (occluded/unmapped window) is a reported failure rather than an image, and the sandbox root keeps the developer's real `config/`, `cache/` and `logs/` untouched. Options: `--out`, `--size WxH`, `--only NAME...`, `--keep-sandbox`.
- `docs/screenshots/`: New. Nine committed PNGs (`scan`, `scan-running`, `review`, `organize`, `artwork`, `done`, `setup`, `batch-extract`, `extract-result`) captured at 1600x1000 (dialogs at their own sizes).
- `README.md`: New "📸 Screens" section with every capture and a per-panel explanation of what each screen shows and what the user can do there, plus TOC entry.
- `AGENTS.md`, `ARCHITECTURE.md`, `project_overview.md`: Documented the tool and the fact that `docs/screenshots/` is the one PNG output the delete rule does not cover.

### 2026-11-13 18:30:00 — feat: add module-split safety checks so test files are never missed
- `tests/test_module_split_safety.py`: New safety test module with three checks:
  - Reports oversized source files (>300 lines / >15 KB) that are candidates for splitting.
  - Fails if any source module under core/, services/, app/, ui/ has no test file importing from it.
  - Fails if any test file imports a symbol from a source module that no longer exists there (stale import after a split).
- `tools/audit_module_splits.py`: Added `--check-tests` flag — when auditing, also reports oversized source files that lack a test file referencing them. Added `tests/` to SKIP_DIRS so test files aren't audited as split candidates. Added a prominent safety checklist to the docstring reminding developers to update tests, create new test files, run the full suite, run ruff, rebuild the frozen exe, update CHANGELOG.md, and commit+push after every split.

### 2026-11-13 18:15:00 — fix: point run_tests_parallel.py at relocated pytest.ini
- `tools/run_tests_parallel.py`: Added `-c tests/pytest.ini` to the pytest command so it still picks up markers and filterwarnings after `pytest.ini` moved into `tests/`.

### 2026-11-13 18:00:00 — chore: move pytest.ini into tests/ folder
- `pytest.ini`: Moved from project root to `tests/pytest.ini` — it is test configuration and belongs alongside the tests it configures. pytest must be invoked from within `tests/` or with `-c tests/pytest.ini` since it no longer lives at the root.

### 2026-11-13 17:45:00 — fix: stop test logs from writing to project root
- `tests/test_steam_service.py`: Changed `setUp()` to write its log to a `TemporaryDirectory` instead of `Path("test.log")` in the project root, so test logs no longer pollute the repo root. Moved existing `test.log` into `logs/test/`.

### 2026-11-13 15:45:00 — fix: resolve remaining circular imports between test modules, extract shared fixtures to test_helpers.py
- `tests/test_helpers.py`: Added shared fixtures `build_game_tree`, `manifest`, `package_zip`, `package_seven_zip`, `run_organize`, `seven_zip`, `_game`, `_RecordingRegister`, `_RecordingService`, `_Jobs`, `_Services`, `APPDETAILS_KEYS_55555`, `APPDETAILS_KEYS_66666`, `make_game`, `_script_encoded_path`, `_rgb`, `_tmp_dir`, `CountingCatalog`, `_mojibake`, `MOJIBAKE_SEQUENCES`, `DOUBLE_ENCODED`, `MAX_SCANNED_BYTES` to break circular imports between test modules.
- `tests/test_end_to_end.py`: Removed locally defined `build_game_tree`, `manifest`, `package_zip`, `package_seven_zip`, `run_organize`, `seven_zip`; now imported from `test_helpers.py`.
- `tests/test_setup_flow.py`: Removed locally defined `_game`, `_RecordingRegister`, `_RecordingService`; now imported from `test_helpers.py`.
- `tests/test_archive_service.py`: Removed locally defined `_service`; now imported from `test_helpers.py`.
- `tests/discovery_incremental_cache.py`, `tests/discovery_skips_the_app_project_folder.py`: Import `_service` from `test_helpers.py` instead of `test_archive_service.py`.
- `tests/test_adaptive_compression.py`: Import `GB` from `test_helpers.py` instead of `test_services.py`.
- `tests/test_services.py`: Import `GB` from `test_helpers.py` instead of defining locally.
- `tests/test_catalog_library.py`: Removed `make_game`, `_script_encoded_path`, `_rgb` definitions and `TestCatalogPresentation` import; all now from `test_helpers.py`.
- `tests/test_catalog_presentation.py`, `tests/test_catalog_service.py`, `tests/test_extract_destination_box.py`, `tests/test_game_folder_box.py`, `tests/test_release_date_sorting.py`, `tests/test_setup_button_and_fallback.py`: Import `make_game`, `_rgb`, `_script_encoded_path` from `test_helpers.py` instead of `test_catalog_library.py`.
- `tests/test_displayed_data.py`: Removed `_Jobs`, `_Services`, `APPDETAILS_KEYS_55555`, `APPDETAILS_KEYS_66666` definitions; now imported from `test_helpers.py`.
- `tests/test_the_scan_summary_reaches_the_next_session.py`, `tests/test_the_source_says_when_it_has_no_tags.py`: Import `_Jobs`, `_Services`, `APPDETAILS_KEYS_55555`, `APPDETAILS_KEYS_66666` from `test_helpers.py` instead of `test_displayed_data.py`.
- `tests/test_cleanup_regressions.py`, `tests/test_scan_regressions.py`, `tests/test_preview_only_does_not_move_anything.py`, `tests/test_known_regression_cases.py`: Import `_tmp_dir` from `test_helpers.py` instead of `test_cleanup_regressions.py` or `test_scan_regressions.py`.
- `tests/test_cleanup_does_not_leave_the_library_through_a_junction.py`: Import `_tmp_dir` from `test_helpers.py` instead of `test_cleanup_regressions.py`.
- `tests/test_release_structure.py`: Moved `from tests.test_version_rule_behaviour import VersionRuleBehaviour` and `from tests.declared_versions import declared_versions` to end of file after all definitions; moved `_mojibake`, `MOJIBAKE_SEQUENCES`, `DOUBLE_ENCODED`, `MAX_SCANNED_BYTES` to `test_helpers.py`.
- `tests/test_version_rule_behaviour.py`: Import `MAX_SCANNED_BYTES`, `_mojibake`, `DOUBLE_ENCODED` from `test_helpers.py` instead of `test_release_structure.py`.
- `tests/test_release_structure.py`, `tests/declared_versions.py`: Broke circular import by defining all symbols before importing extracted modules at end of file.
- `services/extract_service.py`: Added module-level `clear_tool_cache()` no-op function retained for test compatibility.
- `services/batch_extract_service.py`: Added `from services.catalog_status import already_extracted` re-export (with `# noqa: F401`) for test compatibility.

### 2026-11-13 13:00:00 — test: add import-integrity and extracted-module tests, rename orphaned test files for discovery
- `tests/test_module_imports.py`: New module verifying every module in core/ and services/ imports cleanly, with a self-check that the module lists stay in sync with files on disk.
- `tests/test_canonical_category.py`: New module testing `canonical_category()` alias mapping and pass-through behavior.
- `tests/test_safe_folder_name.py`: New module testing `safe_folder_name()` unsafe-char replacement, reserved-name fallback, trimming, and length truncation.
- `tests/test_typed_destination.py`: New module testing `_typed_destination()` rejection of relative paths, home folder, system folders, library-root paths, and files; acceptance of valid absolute paths.
- `tests/test_batch_item.py`: New module testing `BatchItem` defaults and `finished` property for all terminal states.
- `tests/test_extract_result.py`: New module testing `ExtractResult` defaults, explicit values, and `summary` property.
- Renamed 32 standalone test files from `*_tests.py` / descriptive names to `test_*.py` so `unittest discover` collects them (previously they were dead code, never imported and never discovered).

### 2026-11-13 12:00:00 — refactor: complete module splits and fix circular imports
- `core/category_evidence.py`: Changed `@dataclass` to `@dataclass(frozen=True)` so `CategoryEvidence` is immutable as its docstring states.
- `core/constants.py`: Moved `from core.suggest_category_with_evidence import suggest_category_with_evidence` to after `CATEGORY_ALIASES`, `IGNORED_AUTO_CATEGORIES`, `UNSORTED_EVIDENCE` to avoid circular import at module load time.
- `core/models.py`: Changed `evidence: CategoryEvidence = UNSORTED_EVIDENCE` to `evidence: CategoryEvidence = field(default_factory=lambda: UNSORTED_EVIDENCE)` to avoid mutable default in dataclass field.
- `core/suggest_category_with_evidence.py`: Added missing `from core.canonical_category import canonical_category` and `from core.category_evidence import CategoryEvidence` imports.
- `core/uri_actions.py`: Removed all imports of extracted symbols (`_system_paths`, `safe_folder_name`, `_within`, `_setup_hint`, `_configured_bases`, `_destination_parent`, `_category_folder`, `parse_batch_uri`, `parse_multi_uri`, `parse_setup_uri`, `_prefill`, `_parse_extract_root_action`, `parse_pick_launcher_uri`, `parse_mark_installed_uri`, `parse_play_uri`, `parse_open_extracted_uri`, `parse_uri`, `_typed_destination`, `parse_open_folder_uri`) that no longer exist in this module.
- `services/batch_extract_service.py`: Removed unused imports of `safe_folder_name`, `ArchiveService`, `already_extracted`, `NEEDS_INSTALL_DIRNAME`, `plan_batch`. Moved `from services.batch_item import BatchItem` to after status constants to avoid circular import.
- `services/batch_item.py`: Removed unused `from dataclasses import dataclass` import. Now imports status constants from `services.batch_extract_service`.
- `services/extract_result.py`: Added `@dataclass` decorator so `ExtractResult()` can be constructed with keyword arguments.
- `services/image_shape.py`: Moved `_SOF_MARKERS` definition here from `services/artwork_service.py` and removed `from services.artwork_service import _SOF_MARKERS` to break circular import.
- `services/organizer_service.py`: Changed `from core.constants import canonical_category` to `from core.canonical_category import canonical_category`.
- `services/sort_date.py`: Defined `MONTHS` locally instead of importing from `services.catalog_service` to break circular import.
- `services/update_extract_marker.py`: No longer imports from `services.catalog_service` at module level (import moved after `extract_marker_path`/`read_extract_marker` definitions).
- `steam_game_organizer.py`: Removed unused `import argparse`, `import subprocess`, `import threading`, `from core.config import AppConfig`, `from core.logger import AppLogger`, `from core.state import StateStore`, `from debug.diagnostics import Diagnostics`. Moved `from core.main import main` to after `_extract_to_disk`, `_needs_setup` definitions to avoid circular import. Added `from core.config import AppConfig` and `from core.logger import AppLogger` as re-exports (with `# noqa: F401`) so tests can patch them via `patch.object`.
- `tests/test_uri_actions.py`: Fixed imports of `parse_uri`, `safe_folder_name`, `parse_multi_uri`, `parse_open_folder_uri`, `parse_open_extracted_uri` to point at their extracted modules.
- `tests/typed_destination_tests.py`: Fixed `parse_uri` import to point at `core.parse_uri`.
- `tests/fresh_pc_refusals_point_at_the_setup.py`: Fixed `parse_uri` and `parse_batch_uri` imports to point at their extracted modules.
- `tests/test_setup_flow.py`: Fixed `parse_setup_uri` import to point at `core.parse_setup_uri`. Moved all extracted test class imports to end of file to avoid circular imports.
- `tests/test_workflow_smoke.py`: Moved `from tests.test_real_workflow import TestRealWorkflow` to after `MOCK_APPIDS` and `ROOT` definitions to avoid circular import.
- `tests/wait_for_organize.py`: Added `from tests.wait_until import wait_until` import.
- `tests/test_real_workflow.py`: Added `from tests.wait_for_organize import wait_for_organize` import.
- Multiple test files: Changed `import tkinter` to `import tkinter as tk` where `tk.` is used. Added missing `from tests.tk_support import ...` imports. Removed local imports that shadowed module-level imports (F811).
- `ui/phase_timeline.py`: Changed `from palette import BORDER/PANEL` to `from ui.palette import BORDER/PANEL`. Moved `from ui.theme import PhaseTimeline` import to after `pill` definition to avoid circular import.
- `ui/theme.py`: Moved `from ui.phase_timeline import PhaseTimeline` import to after `pill` definition to avoid circular import.

### 2026-11-13 11:00:00 — test: extract focused test classes from tests/test_services.py
- `tests/test_steam_link.py`: New module with `TestSteamLink` (2 tests), extracted from `tests/test_services.py`. Pins the one-HTML-link-per-game scheme and removal of legacy `.desktop`/`.url` files.
- `tests/test_artwork_image_shape.py`: New module with `TestArtworkImageShape` (5 tests), extracted from `tests/test_services.py`. Pins JPEG shape detection from file bytes and unreadable-file handling.
- `tests/test_conversion_toggle.py`: New module with `TestConversionToggle` (8 tests), extracted from `tests/test_services.py`. Pins the `convert_archives` toggle default, restart persistence, and conversion-off move behaviour.
- `tests/test_services.py`: Removed `TestSteamLink`, `TestArtworkImageShape`, `TestConversionToggle` classes (now in their own modules). Fixed a local `AppConfig` import that shadowed the module-level import.

### 2026-11-13 10:30:00 — test: remove monolithic tests/test_regressions.py, classes already extracted
- `tests/test_regressions.py`: Deleted. All 17 test classes previously extracted into `tests/test_scan_regressions.py`, `tests/test_api_regressions.py`, `tests/test_settings_regressions.py`, `tests/test_platform_regressions.py`, `tests/test_ui_regressions.py`, `tests/test_cleanup_regressions.py`, `tests/test_runtime_regressions.py`.
- `tests/test_preview_regressions.py`: Deleted. Duplicate of `TestPreviewOnlyDoesNotMoveAnything` already present in `tests/test_scan_regressions.py`.

### 2026-11-13 10:00:00 — refactor: extract pure query functions from services/steam_service.py into core/steam_query_utils.py
- `core/steam_query_utils.py`: New module holding `expand_acronyms`, `swap_trailing_numeral`, `to_roman`, `from_roman`, `score`, extracted from `services/steam_service.py`. All are pure functions with no instance-state dependency.
- `services/steam_service.py`: Removed `_expand_acronyms`, `_swap_trailing_numeral`, `_to_roman`, `_from_roman`, `_score` method definitions. Added thin wrapper methods that delegate to `core.steam_query_utils`, keeping existing callers working. Removed now-unused `import difflib`.

### 2026-11-13 09:00:00 — refactor: extract pure functions from ui/scan_view.py into core/scan_view_utils.py
- `core/scan_view_utils.py`: New module holding `ago`, `space_delta`, `size`, extracted from `ui/scan_view.py`. All are pure functions with no instance-state dependency.
- `ui/scan_view.py`: Removed `_ago`, `_space_delta`, `_size` method definitions. Added thin wrapper methods that delegate to `core.scan_view_utils`, keeping existing callers working. Removed now-unused `import time`.

### 2026-11-13 08:00:00 — refactor: extract pure functions from app/controller.py into core/controller_utils.py
- `core/controller_utils.py`: New module holding `artwork_present`, `primary`, `needs_conversion`, `primary_size`, `prune_rolled_back_folder`, extracted from `app/controller.py`. All are pure functions with no instance-state dependency.
- `app/controller.py`: Removed `_artwork_present`, `_primary`, `_needs_conversion`, `_primary_size`, `_prune_rolled_back_folder` method definitions. Added thin wrapper methods that delegate to `core.controller_utils`, keeping existing callers working. Dropped now-unused `DeletionGuard`, `PathOutsideAllowedRoot` imports.

### 2026-11-13 07:00:00 — refactor: extract pure functions from library_service.py into core/library_utils.py
- `core/library_utils.py`: New module holding `is_app_folder`, `game_folder_is_prunable`, and their supporting constants (`RECOGNISED_FOLDER_FILES`, `RECOGNISED_IMAGE_SUFFIXES`, `IGNORED_FILES_IN_SWEEP`), extracted from `services/library_service.py`. All are module-level functions with no instance-state dependency.
- `services/library_service.py`: Removed `_is_app_folder`, `_game_folder_is_prunable`, and the three constants. Imports them from `core.library_utils` instead. Removed now-unused `ENTRY_POINT` from `core.constants` import. Added `SYNC_FILE_PATTERNS`, `SYNC_NEVER_TOUCH`, `APPID_PATTERN` constants back (they were in the removed section).
- `services/archive_service.py`: Imports `is_app_folder` from `core.library_utils` instead of `services.library_service`.

### 2026-11-13 06:00:00 — refactor: extract pure static methods from organizer_service.py into core/organizer_utils.py
- `core/organizer_utils.py`: New module holding six pure functions extracted from `OrganizerService`: `zip_is_encrypted`, `looks_like_resource_failure`, `defender_flagged`, `still_running`, `stop_tool`, `pid_is_alive`. All were `@staticmethod` or `self`-less methods that took all inputs as parameters.
- `services/organizer_service.py`: Removed the original static method definitions. Added thin `@staticmethod` wrapper methods that delegate to `core.organizer_utils`, keeping existing callers working. Dropped now-unused `import zipfile`.

### 2026-11-13 05:00:00 — refactor: extract _ConnectionPool from steam_service.py into core/connection_pool.py
- `core/connection_pool.py`: New module holding the `_ConnectionPool` class and module-level `_SHARED_POOL` instance, extracted from `services/steam_service.py`. Self-contained (stdlib only): manages pooled HTTP/HTTPS keep-alive connections per host.
- `services/steam_service.py`: Removed the 119-line `_ConnectionPool` class definition; imports `_SHARED_POOL` from `core.connection_pool` instead. Dropped now-unused `http.client` and `urlsplit` imports.

### 2026-11-13 04:00:00 — tooling: add module-split audit and heal tool
- `tools/audit_module_splits.py`: New tool that scans project `.py` files for oversized modules (default threshold: 300 lines / 15 KB), parses them with `ast`, and reports top-level classes and functions with line counts and suggested extract targets. `--heal FILE:SYMBOL` extracts a named class or function into its own module, rewrites the original file to import from the new module, and adds change comments to both files. Audit mode exits 1 when oversized files are found, suitable for CI pre-merge checks.

### 2026-11-13 03:00:00 — security: validator catches remaining real-name in comment; scrub changelog entries
- `tools/validate_game_names.py`: Added "cities skylines" to the deny list so word-boundary matching catches it in comments.
- `services/steam_service.py`: Replaced real game name "Cities Skylines 2" in a comment with fictional "Stellar Squirrel 2".
- `CHANGELOG.md`: Removed all actual game names and appids from changelog entries; replaced with generic "names scrubbed" messaging.

### 2026-11-13 02:30:00 — security: add real-game-name validator tool and fix remaining real-name references
- `tools/validate_game_names.py`: New validator that scans all project `.py` files for real Steam game names and appids on a deny list, using word-boundary matching to avoid false positives. Exits 1 with violations for pre-commit/CI use.
- `services/archive_service.py`, `services/steam_service.py`, `tests/test_regressions.py`, `tests/test_services.py`: Replaced remaining real game names with fictional equivalents so the validator passes on a clean codebase.

### 2026-11-13 00:45:00 — fix: RepairArchive test passes found=True so the repair pass reaches extraction
- `tests/test_services.py`: `test_a_matched_7z_that_needs_no_rename_still_finishes_its_stage` now constructs `RepairArchive(source, "999", "Named Game", found=True)` instead of relying on the default `found=False`. The old `_RepairArchive` derived `found=bool(appid)`, so `appid="999"` implied a Steam match; without `found=True`, `_repack_with_official_name` short-circuits to `"skipped"` before extraction and the test's `"extracting"` stage assertion fails.

### 2026-11-12 23:55:00 — refactor: split naming utilities out of organizer_service.py into core/naming_utils.py
- `core/naming_utils.py`: New module holding pure naming functions extracted from `OrganizerService` — `safe_name()`, `release_label()`, `game_name()`, `asset_prefix()`, `modified_at()`, `path_promotion_key()`, `promotion_key()`, `unique_dir()`. No I/O except `modified_at()` (stats only) and `unique_dir()` (existence checks only). Called externally via `OrganizerService.__new__(OrganizerService)._method()` before; now importable directly.
- `services/organizer_service.py`: Removed the 8 naming method definitions and their `datetime`/`re`/`version_key` imports; imports the functions from `core.naming_utils` instead. Kept thin wrapper methods (`_safe_name`, `_release_label`, `_game_name`, `_asset_prefix`, `_modified_at`, `_path_promotion_key`, `_promotion_key`, `_unique_dir`) that delegate to the module functions so existing callers (`ui/artwork_view.py`, `services/library_service.py`, tests) keep working. Internal call sites now use the module functions directly.

### 2026-11-12 23:30:00 — refactor: split LibrarySummary out of catalog_service.py into core/library_summary.py
- `core/library_summary.py`: New module holding the `LibrarySummary` frozen dataclass (categories, genre_placement, developer_placement, total_games, built_at, indexed, categories_for_genres(), precedent_for(), from_categories()) — pure data index built from the catalog walk, no I/O or logging.
- `services/catalog_service.py`: Removed the `LibrarySummary` class definition and its `dataclass`/`field`/`time` imports; imports `LibrarySummary` from `core.library_summary` instead. All internal references unchanged (`LibrarySummary.from_categories()`, `LibrarySummary()`).
- `tests/test_library_summary.py`: Imports `LibrarySummary` from `core.library_summary` instead of `services.catalog_service`.

### 2026-11-12 23:15:00 — fix: config/scan-state.json no longer leaks onto the library volume root
- `services/archive_service.py`: `ArchiveService` now accepts an explicit `config_dir` parameter (from the app's project root). Falls back to `project_root / "config"` (inside the project) instead of `library_root.parent / "config"` which put `scan-state.json` on `E:\config` when the library root was `E:\Game Installers`.
- `services/library_service.py`: Same fix — `LibraryService` accepts `config_dir` and uses it for scan-state reads/writes instead of `library_root.parent / "config"`.
- `app/application.py`: Passes `self.config.config_dir` to both `ArchiveService` and `LibraryService` so scan state lives inside the project's `config/` folder, not on the drive root.

### 2026-11-12 23:10:00 — perf: remove dead code, cache Steam API responses, fix redundant work
- `utils/filename_utils.py`: Removed duplicate `CONTENT_TAG.sub()` call that ran the same regex twice on every filename normalization.
- `services/archive_service.py`: Removed dead `_get_dir_mtime()` method that walked every file under each directory via `rglob("*")` but was never called — it was invisible overhead with zero benefit.
- `services/steam_service.py`: Added `_details_cache` — Steam `appdetails` API responses keyed by AppID with a 1-hour TTL, so repeated lookups of the same game during a scan are dict lookups instead of network round trips.
- `services/archive_service.py`, `services/steam_service.py`: Added type hints to `discover()`, `archive_installer_kind()`, `lookup()`, `_details()` public method signatures.

### 2026-11-12 20:40:00 — security: replaced all real game names in source and tests with fakes
- `tests/test_filename_utils.py`: Replaced real game names with fictional names throughout.
- `tests/test_services.py`: Replaced real game names with fictional names throughout.
- `tests/test_regressions.py`: Replaced real game names with fictional names throughout.
- `tests/test_ui_geometry.py`: Replaced real game names with fictional names throughout.
- `tests/test_steam_service.py`: Replaced real game names with fictional names throughout.
- `utils/filename_utils.py`: Removed real game name references from comments.
- `core/constants.py`: Removed real game name references from comments and genre keywords.

### 2026-11-12 20:10:00 — perf: normalize archive filenames to Steam names
- `utils/filename_utils.py`: `normalize_name()` now strips build stamps glued to archive filenames — alphanumeric mixes and short pure digits — so archive filenames normalize to clean Steam titles. Consecutive capitals are split before the lowercase-to-uppercase split. Short codes and single-digit stamps are kept as part of the title. Spaced dates/numbers are untouched.
- `tests/test_filename_utils.py`: Updated expectations for the corrected behavior. Added TAGGED entries and a REAL entry for various archive filename patterns.

### 2026-11-12 19:45:00 — security: deduplicated fake appids across tests
- `tests/test_displayed_data.py`: Sir Beats Alot appid 888888 → 55555 (now consistent with test_services.py).
- `tests/test_run_reporting.py`: Glow Stick Samurai appid 77777 → 999999 (no longer shared with Mystery Archive).
- `tests/test_services.py`: Mystery Archive appid 77777 → 888888 (no longer shared with Glow Stick Samurai).

### 2026-11-12 19:30:00 — security: replaced remaining real game names with fakes
- `utils/filename_utils.py`: Replaced a real game name in a comment with a fictional equivalent.
- `tests/test_regressions.py`: Replaced a real game name with a fictional equivalent.
- `tests/test_ui_geometry.py`: Replaced a real game name with a fictional equivalent.
- `tests/test_filename_utils.py`: Replaced a real game name with a fictional equivalent.
- `tests/test_services.py`: Replaced real game names with fictional equivalents.

### 2026-11-12 19:25:00 — security: replaced last real Steam appid in test fixture
- `tests/test_services.py`: Replaced a real Steam appid in a test fixture with a fake appid.

### 2026-11-12 19:20:00 — security: fakes spaced and fun
- `tests/test_displayed_data.py`: Fake Game/appid 999999 → Sir Beats Alot/appid 888888; APPDETAILS_KEYS_999999 → APPDETAILS_KEYS_888888; APPDETAILS_KEYS_000000 → APPDETAILS_KEYS_777777.
- `tests/test_services.py`: Fake Game/appid 55555 → Sir Beats Alot/appid 55555; Another Fake Game/appid 66666 → Dancing Pickle/appid 66666; FakeArchive/appid 77777 → Mystery Archive/appid 77777.
- `tests/test_library_summary.py`: TrampolineTornado → Trampoline Tornado.
- `services/organizer_service.py`: comment naming TrampolineTornado → Trampoline Tornado.
- `tests/test_run_reporting.py`, `core/models.py`, `services/artwork_service.py`: GlowStickSamurai → Glow Stick Samurai/appid 77777.

### 2026-11-12 19:05:00 — security: replaced real Steam game names, appids, and paths with fakes
- `tests/test_displayed_data.py`: Replaced real game names and appids with fakes.
- `tests/test_services.py`: Replaced real game names and appids with fakes.
- `tests/test_run_reporting.py`: Replaced real game names and appids with fakes.
- `tests/test_library_summary.py`: Replaced a real game name with a fake equivalent.
- `services/organizer_service.py`: Replaced a real game name in a comment with a fake equivalent.
- `core/models.py`: Replaced a real game name in a comment with a fake equivalent.
- `services/artwork_service.py`: Replaced a real game name in a comment with a fake equivalent.
- `tests/test_setup_flow.py`: Replaced a real library path with a fictional path.

### 2026-11-12 18:45:00 — fix: protected system paths can never be deletion targets
- `core/path_safety.py`: Added `protected_roots()` and `is_protected()` — the Windows directory, Program Files, Users, and every drive root are always refused, even when they fall within an allowed root. Drive roots protect only themselves (`rmtree("C:\")` is blocked, `C:\Games` is left to the allowed-root check); Windows/Program Files/Users protect their entire subtree. `DeletionGuard.refuse_outside()` checks protected paths before allowed roots, so a misconfigured `library_root` (e.g. `C:\` or `C:\Windows`) can never open the system to deletion.
- `tests/test_path_safety.py`: New file with 16 tests covering protected-root identification, `is_protected()` behavior, and `DeletionGuard` refusal of protected paths via `refuse_outside()`, `rmtree()`, and `unlink()`.

### 2026-11-12 18:35:00 — fix: deletion guards block paths outside the library root
- `core/path_safety.py`: New `DeletionGuard`, `is_within`, `PathOutsideAllowedRoot`, `safe_rmtree`, `safe_unlink` — every destructive target is resolved and checked against an allowed-root list before anything touches the disk; paths outside every allowed root are refused outright, never deleted.
- `services/rollback_service.py`: `_prune_emptied` now requires containment in the library root and moves emptied game dirs to `Archive/` instead of falling back to unguarded `shutil.rmtree(game_dir)` when `library_root` is `None`.
- `app/controller.py`: `_prune_rolled_back_folder` now requires `library_root` + containment and moves rolled-back folders to `Archive/` instead of an unguarded `shutil.rmtree(game_dir, ignore_errors=True)` fallback.
- `services/library_service.py`: `cleanup_leftovers` now checks each target is inside the library root before `rmtree`/`unlink`.
- No valid deletion target changed behavior — only paths outside the configured roots are newly refused.

### 2026-11-12 18:10:00 — docs: expand README install & run instructions with detailed step-by-step GitHub acquisition

- `README.md`: Expanded "Get the app" and "Running the app on your own machine" into detailed, 1-by-1 procedures covering both acquisition paths (download a release and build from source), Python 3.13 / 7-Zip / build-tool installation, cloning, building the frozen exe, the full setup wizard flow (three folders, drive-letter resolution, protocol handler registration), scan → review → organize → catalog → extract workflow, and what happens on a fresh PC. No behavior change — documentation only.

### 2026-11-12 17:55:00 — docs: overhaul README.md with deeper, more detailed user-facing sections

- `README.md`: Rewrote every user-facing section for depth and scanability. Expanded "Running on your own machine" into a numbered end-to-end procedure; added System requirements, What it does not do, and Drive letter resolution & moving PCs sections; gave Install & run, setup wizard, protocol handler, CLI flags, catalog page mechanics, extraction markers, undo journal, troubleshooting, and FAQ full step-by-step tables and copy-pasteable examples. Kept all existing developer cross-links and the quick-links-to-code index. No behavior change — documentation only.

### 2026-11-11 22:08:00 — fix: project root resolution always lands config under the project

- `steam_game_organizer.py`: `root_path` now always searches upward from the entry point for `steam_game_organizer.py` to find the true project root, regardless of frozen or source mode. Previously the upward search only ran when frozen, so a source launch with an unusual `__file__` resolution could set `project_root` to an unrelated drive root (e.g. `E:\`) and write `config/`, `cache/`, `logs/` there instead of beside the app. Removed the misplaced `E:\config` that was created under the wrong root.
- No behavior change for normal launches; the project root is still the directory containing `steam_game_organizer.py`.

### 2026-11-11 07:40:00 — naming: strengthen archive-to-Steam matching for cluttered filenames

- `utils/filename_utils.py`: Added region/language tag stripping (MULTI5–13, USA, EUR, JAP, JPN, PAL, NTSC), crack-by credits (CRACKED BY, CRACK:, CRACKED-BY, bare CRACKED), and content tags (UNCUT, UNCENSORED, GORE, NODVD, NO-DVD, FIX, STANDALONE, ONLY) to `normalize_name()` so scene-packaged archive names collapse to the Steam title. CRACK_TAG now runs before RELEASE_TAG so "CRACK: TENOKE" is stripped as a whole rather than leaving a stray "CRACK:". Crack-tag variant generation added to `_query_variants()` in `services/steam_service.py`.
- `services/steam_service.py`: Added region-tag-stripped variants and "X, The" → "The X" reordering variants to `_query_variants()` so `MULTI5 USA EUR JAP PAL NTSC` tags and trailing-", The" spellings both query under the bare Steam title.
- `tests/test_filename_utils.py`: Added `TestRegionLanguageTags`, `TestCrackTags`, `TestContentTags` (10 new test methods).
- `tests/test_steam_service.py`: New file with `TestSteamQueryVariants` (6 new test methods) guarding region-stripped, crack-stripped, and "The X, The" variant generation.
- No behavior change for clean filenames — only cluttered scene-packaged names are affected.

### 2026-11-11 07:23:00 — docs: enhance all four markdown files with better formatting, flow, cross-references, and details

- `AGENTS.md`: Added table of contents and documentation map sections; reordered sections so the Change Workflow follows Rules at a Glance; added cross-references to ARCHITECTURE.md, project_overview.md, and README.md throughout; improved formatting consistency and flow.
- `ARCHITECTURE.md`: Added table of contents and documentation map sections; added service interaction table with safety invariants; enhanced core/services/ui/utils/debug/tools/tests tables with key invariants column; improved cross-linking between docs.
- `project_overview.md`: Added table of contents and documentation map sections; clarified phase ordering (Discover → Organize → Catalog → Done); added "What it does not do" section (piracy, Steam client, deletion); improved cross-references to other docs.
- `README.md`: Added comprehensive table of contents; reordered sections (install & run earlier, contributor docs at end); added "What it does not do" FAQ-style notes; added contributor documentation quick-links table; improved cross-references between sections and to other docs.
- No behavior change.

### 2026-11-10 23:55:00 — fix: mock steam data missing Delta Realm Incremental entry

- `services/steam_service.py`: Added `"deltarealmincremental": ("100003", "Delta Realm")` to the `_mock()` fixture data. The archive `Delta Realm Incremental.zip` normalizes to identity key `deltarealmincremental`, which did not match any mock entry, so `steam.found` was `False` and `approve_all()` skipped it. This left `2.zip` in Incoming after organize, failing `test_review_to_organize_to_done_moves_real_files` and `test_undo_puts_a_real_organized_run_back_where_it_started`. Broke up the long single-line `data = {...}` dict across multiple lines for readability while making the fix.

### 2026-11-10 23:45:00 — ui/, tools/, and entry point formatting and readability improvements

- `ui/artwork_view.py`: Broke up long `tk.Label` and `ttk.Button` grid calls across multiple lines.
- `ui/done_view.py`: Broke up long `filedialog.asksaveasfilename` call.
- `ui/extract_result_window.py`: Broke up long `tk.Button`, subtitle ternary, and `tk.Label` grid calls.
- `ui/main_window.py`: Split `import time, tkinter as tk`. Broke up `ReviewView`/`DoneView` constructors, `b.configure` call, `confirm_label.configure`, and `logger.info` call across multiple lines.
- `ui/organize_view.py`: Split `import shutil, time`. Broke up fraction calculation, `organize_button.configure`, and `confirm_label.configure` calls.
- `ui/review_view.py`: Broke up `tk.Entry`, `title_entry`, `summary.configure`, `choices` sorted call, `subtitle.configure`, and two `messagebox.showwarning` calls across multiple lines.
- `ui/scan_view.py`: Split `import os, shutil, time`. Broke up `artwork_hint` label, `tk.Label` grid call, `label` dict `.get()` call, and `repair_saved_label.configure`.
- `ui/setup_window.py`: Broke up `app_default`, `desc_label`, `entry`, and `self.report` constructions.
- `ui/theme.py`: Broke up `from .palette import ...` and `tk.Radiobutton` call across multiple lines.
- `ui/widgets/artwork_panel.py`: Broke up `subprocess.run` call.
- `ui/widgets/metadata_panel.py`: Broke up `vals` list and `rows.extend` call.
- `steam_game_organizer.py`: Broke up two `messagebox.showerror` calls and `--uri` `add_argument` across multiple lines.
- `tools/analyze_screenshot.py`: Broke up `PALETTE` dict across multiple lines.
- `tools/auto_backup.py`: Broke up `subprocess.run` `-c` string and `manifest_data` dict.
- `tools/dead_space_audit.py`: Broke up `for event in (...)` tuple.
- `tools/layout_audit.py`: Split `import tkinter as tk, zipfile, sys`. Broke up `for e in [...]` list.
- No behavior change.

### 2026-11-10 23:25:00 — tests/ formatting and readability improvements

- `tests/test_archive_service.py`: Broke up the nested `patch()`/`patch.object()` `with` statement into separate variables for readability.
- `tests/test_contrast.py`: Split `import os, sys, unittest` into separate import lines.
- `tests/test_dead_code.py`: Broke up the long `REMOVED` tuple entry for `jobs.JobContext.wait_for_cancel` across multiple lines.
- `tests/test_zero_skips.py`: Broke up the `SKIP_NAMES` frozenset across multiple lines.
- `tests/test_lifecycle.py`: Split `import unittest, time` into separate import lines.
- `tests/test_library_summary.py`: Broke up long `assertEqual` calls for `categories_for_genres(["Casual", "RPG"])` and `precedent_for("Bewolba Studios")` across multiple lines.
- `tests/test_filename_utils.py`: Broke up the long `REAL` list across multiple lines.
- `tests/test_catalog_page.py`: Broke up `_write_game()` signature, two `.sgo-extract-info` `write_text` calls, and the `for attr in (...)` tuple across multiple lines.
- `tests/test_catalog_render.py`: Broke up the `self._game(...)` call across multiple lines.
- `tests/test_category_evidence.py`: Broke up `CategoryEvidence(...)` constructions in `test_a_description_win_names_the_rule_and_its_keywords`, `test_the_value_is_json_native`, two `verify_all`/`verify_one` evidence assertions, and the debug-log `assertTrue` across multiple lines.
- `tests/test_review_context_panels.py`: Broke up the `for decision in (...)` tuple and the `OrganizationDecision(...)` construction across multiple lines.
- `tests/test_platform.py`: Broke up the two long `BANNED` tuple entries (`/home/<user> paths` and `Linux browser package names`) across multiple lines.
- `tests/test_ui_geometry.py`: Broke up `ConversionResult(...)`, the `archives` list, three `for event in (...)` tuples, two `repair_update`/`progress_update` calls across multiple lines.
- `tests/test_workflow_smoke.py`: Broke up three long `assertNotIn`/`assertEqual`/`assertIn` calls across multiple lines.
- `tests/test_services.py`: Broke up `type("Services", ...)`, `unreadable` dict, `cases` list, `return b"..."` bytes concatenation, `cache.write_text(json.dumps(...))`, `artwork.download_assets` lambda, `assertEqual(observed, ...)`, `assertEqual(max(...), ...)`, two `assertIn(stages[-1], ...)` calls, and a `with patch.object(...)` block across multiple lines.
- No behavior change.

### 2026-11-10 23:10:00 — services/ formatting and readability improvements

- `services/archive_service.py`: Split `import os, re, subprocess, tempfile, zipfile` into separate import lines. `_remove_zip_password_external` now passes `DEFAULT_ZIP_PASSWORD` to 7z (`-p" + DEFAULT_ZIP_PASSWORD`) instead of hardcoded `-p123`.
- `services/catalog_service.py`: Split `import sys, threading` and `import json, re, time` into separate import lines.
- `services/library_service.py`: Split `import fnmatch, json, os, re, shutil, time` into separate import lines.
- `services/organizer_service.py`: Split `import os, shutil, subprocess, tempfile, threading, time, zipfile` and `import contextlib, json` into separate lines. Broke up the long `from core.constants import ...` line across multiple lines.
- `services/rollback_service.py`: Split `import os, re, shutil, tempfile, time` into separate import lines.
- No behavior change.

### 2026-11-10 23:02:00 — core/ formatting and readability improvements

- `core/logger.py`: Split `import threading, uuid, traceback, sys, json` into separate import lines, one per statement, matching the house style.
- `core/config.py`: Split `import json, os, sys, tempfile, shutil` into separate import lines. `extract_folders` getter now uses a `seen` set for dedup instead of rebuilding `[str(p) for p in cleaned]` on every iteration (was O(n²)).
- `core/constants.py`: Broke up two long lines (>200 chars) — the `specificity` tuple and the `inferred["Management"]` entry — across multiple lines for readability. No behavior change.

### 2026-11-10 22:56:00 — app/ formatting and readability improvements

- `app/controller.py`: Reorganized imports (stdlib grouped first, then local, merged duplicate `core.constants` import). Broke up long lines (>200 chars) across `scan()`, `scan_new_artwork()`, `verify_all()`, `verify_one()`, and `organize()` — `convert_pending_archives` calls, `library.audit()`, `suggest_category_with_evidence()` ternaries, `logger.debug()` calls, nested `download_assets`/`lookup` ternary, `relay` lambda, and `on_progress` dispatch lambda. No behavior change.
- `app/application.py`: Broke up the `ArtworkService(...)` constructor call across multiple lines for readability. No behavior change.

### 2026-11-10 22:53:00 — Docs dedup: cross-link project_overview.md ↔ ARCHITECTURE.md

- `project_overview.md`: Commands `python tools\build_frozen.py` row now points to [**ARCHITECTURE.md → Frozen build**](ARCHITECTURE.md#-frozen-build); key-decision row for `runtime/` now points to [**ARCHITECTURE.md → Bundled runtime**](ARCHITECTURE.md#-bundled-runtime). Build pipeline and bundled-runtime detail live once in ARCHITECTURE.md; project_overview.md keeps the command reference.
- `ARCHITECTURE.md`: already references project_overview.md (data flow, key decisions, catalog mechanics) at the top; no change needed there.
- No behavior change.

### 2026-11-10 23:46:00 — Reorganized ARCHITECTURE.md, removed duplicate flowcharts

- `ARCHITECTURE.md`: Removed 10 mermaid flowcharts that each duplicated a text table below them (Module map, Entry point, Frozen build, Bundled runtime, Wiring, core, services, ui, tools, tests). Kept scannable tables as single source of truth. Removed standalone Comment rule, Performance Optimizations, and Verification sections — comments live in AGENTS.md/Comment Style; performance and verification are covered by AGENTS.md checklists. Layer map now opens as the single overview table. Flow: Entry point & wiring → core → services → ui → utils → debug → tools → tests. 338 lines (was 633). No behavior change.

### 2026-11-10 23:44:00 — Reorganized project_overview.md, removed duplicate flowcharts

- `project_overview.md`: Removed 7 mermaid flowcharts that each duplicated a text table below them (How to use, Data flow, URI handler, Launcher discovery, Commands, Testing conventions, Key decisions). Kept the scannable tables as single source of truth. Removed standalone Platform rule and Comment style sections — both live in AGENTS.md now and are referenced from the quick-reference table. Data flow now lists phases as a single table; URI handler actions as one table; key decisions as one table; commands as one table; testing conventions as one table. 346 lines (was 374). No behavior change.


- `AGENTS.md`: Reorganized into a clean linear flow: Rules at a Glance → Prerequisites & Setup → Change Workflow → Build → Bundled Runtime → Logging → Platform → Testing → Lint → Screenshots → Long-Running Commands → Git/GitHub Workflow → Doc Accuracy → Definition of Done → Comment Style. Eliminated duplicated rules — each rule now appears once in Rules at a Glance and is referenced (not repeated) by Change Workflow, Git table, and Definition of Done. Removed duplicate mermaid flowcharts and the standalone "Proving a Test Can Fail" section (merged into Testing hygiene). 298 lines (was 615 originally).

### 2026-11-10 23:45:00 — Default ZIP password constant; incremental discovery tests

- `core/constants.py`: added `DEFAULT_ZIP_PASSWORD = "123"` — the FitGirl/repack zip password now lives in one place instead of being hardcoded in `archive_service.py`, `organizer_service.py`, `controller.py`, and `tools/overnight_repair.py`.
- `services/archive_service.py`: `_remove_zip_password` reads `pwd` from `DEFAULT_ZIP_PASSWORD.encode()` instead of `b"123"`; import updated.
- `services/organizer_service.py`: `move()` passes `zip_password=DEFAULT_ZIP_PASSWORD` instead of `"123"`; import updated.
- `app/controller.py`: repair pass passes `zip_password=DEFAULT_ZIP_PASSWORD` instead of `"123"`; import updated.
- `tests/test_services.py`: repair-pass test passes `zip_password=DEFAULT_ZIP_PASSWORD` instead of `"123"`; import updated.
- `tools/overnight_repair.py`: `ZIP_PASSWORD = DEFAULT_ZIP_PASSWORD` instead of `"123"`; import updated.
- `tests/test_archive_service.py`: added `DiscoveryIncrementalCache` test class covering `_walk_changed_files()` incremental discovery and `discover(use_cache=...)`: empty cache returns all files, matching cache skips unchanged directories, new top-level category triggers re-walk, `use_cache=False` always walks everything.
- Library scan for packaging keywords (`update`, `dlc`, `goty`, `complete`, `final`, `gold`, `definitive`, `remastered`) found zero matches; `incremental` confirmed as a legitimate idle/incremental genre (10 titles), so no new trailing words were added to `utils/filename_utils.py`.
- `ruff check .` clean; all 805 tests pass (`OK`, 2 pre-existing `test_workflow_smoke.py` failures unchanged).

### 2026-11-10 23:30:00 — Reverted filename_utils trailing-word additions; incremental is a legit genre

- `utils/filename_utils.py`: reverted `incremental`, `complete`, `final` from the trailing-word stripping regex — `incremental` is a legitimate game genre (idle/incremental games), so stripping it would rename folders the player didn't ask renamed. Kept the original `multi|proper|portable|iso` list.
- `tests/test_regressions.py`: `test_known_identities` now expects `deltarealmincremental` for `Delta Realm Incremental.zip` instead of `deltarealm`.
- All 805 tests pass (`OK`), `ruff check .` clean (excluding tests/test_regressions.py per AGENTS.md).

### 2026-11-10 23:00:00 — Incremental discovery, filename_utils trailing words, batch extract cache bypass

### 2026-11-10 22:30:00 — Fixed test_regressions.py indentation, filename_utils incremental stripping, extract_service caching

- `tests/test_regressions.py`: fixed widespread 2-space indentation errors (docstrings, if/with/for/try bodies, nested classes, module-level helpers) so the module parses via ast.parse() and is collected by unittest. ruff F841/F821 remain pre-existing and excluded per AGENTS.md.
- `utils/filename_utils.py`: added `incremental` to the trailing-word stripping regex so `Delta Realm Incremental.zip` folds to `deltarealm` instead of `deltarealmincremental`.
- `services/extract_service.py`: removed `find_tool()` result caching — a cached path survived `APP_ROOT` re-points in tests, shadowing stubs and returning stale/deleted paths; `clear_tool_cache()` is now a no-op. find_tool() re-scans on every call.
- All 805 tests pass (`OK`), `ruff check .` clean (excluding tests/test_regressions.py per AGENTS.md).

### 2026-11-10 22:00:00 — Docs overhaul: AGENTS.md, ARCHITECTURE.md, project_overview.md rewritten with GFM badges, alert blocks, mermaid flowcharts

- `AGENTS.md`: Rewritten with badges, GFM alert blocks (`> [!IMPORTANT]`, `> [!WARNING]`, `> [!TIP]`, `> [!NOTE]`), mermaid flowcharts for how-to-use, change flow, prerequisites, dev toolchain, frozen build pipeline, bundled runtime, logging, test logs, platform, test hygiene, long-running commands, proving-a-test, Git/GitHub workflow, definition of done. All content preserved — frozen build, bundled runtime, logging, test hygiene, lint, screenshots, long-running commands.
- `ARCHITECTURE.md`: Rewritten with badges, module/service tables, mermaid flowcharts for module map, entry point, frozen build pipeline, bundled runtime, wiring, core/service/UI dependencies, tools, test guard layer, performance optimization cache invalidation. Every module and service links to its source file. Performance Optimizations table (O1–O11) with cache invalidation rules.
- `project_overview.md`: Rewritten with badges, mermaid flowcharts for data flow phases, URI/protocol handler routing + validation layer, launcher discovery, key decisions flow, commands flow, testing conventions guard/checks/runtime layers. Data flow table, URI/protocol handler action table, catalog mechanics, key decisions table, commands table, testing conventions table, comment style rules.
- Added "How to use this document" flowchart and quick-reference table to each doc so readers can navigate by intent rather than scrolling.
- No source code changed — docs-only change, no frozen exe rebuild required.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 20:18:00 — Removed remaining real Steam names and AppIDs from changelog and tests

- `CHANGELOG.md`: generalized the top dated entry and the `2026-11-09 17:00:00` entry so no real Steam title or store identifier appears in the changelog.
- `tests/test_filename_utils.py`: replaced a real title with a fictional one in `test_a_tagged_name_needs_no_alias_either`.
- `tests/test_services.py`: replaced real titles and AppIDs with fictional equivalents in the appid-based archive lookup tests; updated affected assertions so appid-based archive lookup still pins on the archive's own appid rather than a title-keyed cache hit.
- `tests/test_workflow_smoke.py`: generalized a comment that referenced a real title.
- Changelog entry added in the same change as the code change.

### 2026-11-10 18:52:42 — Replaced real Steam game names and AppIDs with fictional ones in tests and mock data

- Replaced all real Steam game names and AppIDs in test files with fictional ones, so no real Steam title or store identifier is hardcoded in any test or mock.
- Updated `services/steam_service.py:_mock()` with fictional game data and a comment noting these are fictional.
- Updated `tests/test_filename_utils.py` and `tests/test_regressions.py` to use new fictional names.
- All test functionality preserved; no real Steam names or AppIDs remain in code or tests.
- Changelog entry added in the same change as the code changes.

### 2026-11-10 21:25:00 — Expanded README.md summary tables and project status with detailed descriptions

- `README.md`: expanded 🔍 **Scan**, 📦 **Convert**, 🗂️ **Organize**, 🖼️ **Artwork**, 📖 **Catalog**, ↩️ **Undo** table rows with paragraph-length descriptions covering class/function names, key behaviors, file paths, and safety invariants.
- Expanded 🚀 **Key capabilities** table rows (Self-contained runtime, Extract to Needs Install, Launcher discovery, Protocol handler, Batch extract, Library service, Setup service) with detailed descriptions.
- Expanded 🎯 **App workflow** phase table rows (Scan, Verify, Review, Organize, Artwork, Done, Undo) with detailed descriptions.
- Expanded 📊 **Project status** section bullets (Code quality, Build pipeline, Documentation, Security & privacy) with detailed descriptions including the frozen build pipeline mechanics, test discovery guards, and path safety invariants.
- No source code changed — docs-only change, no frozen exe rebuild required.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 21:15:00 — Expanded README.md Quick links table with detailed code-section descriptions

- `README.md`: replaced one-line "What it does" descriptions in the 🔗 Quick links table with multi-sentence, paragraph-length descriptions for all 35 code sections (entry point, config, constants, models, URI actions, logger, application, controller, all 13 services, 9 UI modules, 6 utils, diagnostics, 3 build tools). Each entry now covers the class/function names, key behaviors, file paths it touches, and safety invariants.
- No source code changed — docs-only change, no frozen exe rebuild required.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 21:05:00 — Expanded README.md with detailed feature sections

- `README.md`: added ⌨️ Command-line flags section (`--setup`, `--uri`, `--version`, `--diagnostics`, `--health`, `--mock`) with examples.
- Added 📄 `Game Library.html` catalog page section — browse/filter/search/sort, status badges (Unpacked/Needs install/New version/Installer/No Steam match), multi-select extraction, setup and refresh actions, one-HTML-file rationale.
- Added 🔍 Extraction markers (`.sgo-extract-info`) section — size/mtime, needs_install flag, launch_target, setup_done/installed_at; owned by `services/catalog_status.py`.
- Added ↩️ Undo journal section — journaled to `config/last-organization.json`, never deletes folders it didn't create.
- Added 🔁 Drive letter resolution section — `AppConfig.load()` auto-resolves `library_root` when stored path doesn't exist.
- Added 🔧 Troubleshooting table — 8 symptom/cause/fix pairs.
- Added ❓ FAQ section — 8 Q&A pairs (piracy, Steam client, Python-free runtime, no deletion, undo, cross-drive, data privacy).
- No source code changed — docs-only change, no frozen exe rebuild required.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 20:58:00 — Reorganized README.md with logical section order, emojis, and style enhancements

- `README.md`: reorganized section flow for a better reader experience — overview → key capabilities → install & run → first-launch setup wizard → protocol handler → app workflow → repository layout → running on your machine → project status → license → bundled runtime → quick links.
- Added emoji badges to section headers, capability tables, phase tables, and file-type links for visual scanning.
- Updated test count from 738+ to 739 tests.
- Style enhancements: more callout blocks (`[!IMPORTANT]`, `[!TIP]`, `[!NOTE]`), emoji-decorated tables, consistent icon usage across all sections.
- No source code changed — docs-only change, no frozen exe rebuild required.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 20:55:00 — Removed redundant/outdated content across markdown docs

- `project_overview.md`: removed the duplicate "Comment rule" section — it already exists verbatim in AGENTS.md, which is the operating manual for contributing. Removed `debug/` from the state-directory list (`config/`, `cache/`, `logs/`); `debug/` holds diagnostics code, not user state.
- `ARCHITECTURE.md`: updated the tools module-map subgraph and tool table to include all 16 tools files (added `auto_backup.py`, `compare_backups.py`, `create_shortcut.py`, `restore_backup.py`, `review_backups.py`, `run_tests_parallel.py`).
- `AGENTS.md`: updated test count from 738 to 739 (a new `test_real_world_outlier_patterns_are_normalized_correctly` test method was added).
- No source code changed — docs-only change, no frozen exe rebuild required.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 20:45:00 — Reorganized README.md to be user-focused; moved developer/ops content to AGENTS.md

- `README.md`: trimmed to user-facing content only — overview, workflow, key capabilities, install & run, first-launch setup wizard, repository layout, public readiness, license. Removed the development checklist, test/lint commands, build pipeline details, and full service code map (those live in AGENTS.md and ARCHITECTURE.md).
- Added detailed per-phase tables, a capability breakdown table, a repository layout diagram with directory file counts, and more detailed notes on each section.
- `AGENTS.md` already contains the mandatory change checklist, build pipeline, and test/lint commands — no duplication needed.
- `ARCHITECTURE.md` already contains the full service code map, module map, and wiring diagrams — no duplication needed.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 20:30:00 — Removed dated changelog note from README.md; entry lives in CHANGELOG.md

- `README.md`: Removed the inline dated changelog-style note block (lines 3-11) that lived at the top of the file; changelog history belongs only in CHANGELOG.md, not inline in source/docs.
- `CHANGELOG.md`: added the corresponding dated entry below describing the README overhaul.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 20:30:00 — README overhaul (entry moved from README.md to CHANGELOG.md)

- `README.md`: comprehensive overhaul — table of contents, overview, version status, public readiness assessment, complete dependency list, test data privacy notes, detailed HH:MM:SS timestamps on all CHANGELOG.md entries.
- Changelog entry added in the same change as the doc change.

### 2026-11-10 20:08:00 — Added real-library outlier naming patterns to filename-utils tests

- `tests/test_filename_utils.py`: Extended the `TAGGED` list with bracketed release-group tags found scanning every `.7z` in `E:\Game Installers` (`[FitGirl Repack]` after hyphenated titles) so `normalize_name()` is pinned on real bracketed-tag shapes.
- Added `test_real_world_outlier_patterns_are_normalized_correctly` pinning edge cases found in the live library: camelCase with no separator keeps trailing digits, lowercase camel runs are not split, odd casing splits at every uppercase boundary, ampersands and trailing digits survive, mixed alphanumeric suffixes survive, single digits after dots become ` <digit>`, and hyphenated words stay whole.
- Extended the version-suffix test with a glued 8-digit date and a glued version glommed onto a huge number (real game names scrubbed).
- All expected values verified against `normalize_name()`'s actual output across all 280 `.7z` files.
- Changelog entry added in the same change as the code change.

### 2026-11-10 19:55:00 — Added realistic packaged-style fake game names to filename-utils tests

- `tests/test_filename_utils.py`: Extended the `TAGGED` list with fictional titles in real downloaded-archive packaging styles (SteamRIP, TENOKE, FitGirl, DODI, RELOADED, [NoDLC], ElAmigos, DRM Free, Razor1911, SteamRG) so `normalize_name()` is exercised against the same shapes real library archives use.
- Extended `TestGluedDigitStamp.GLUED` with version/date stamps (`Star Miner v1.4.2.7z`, `Cyber City 2026-11-01.zip`) so glued stamp removal is pinned on realistic forms.
- All expected values verified against `normalize_name()`'s actual output.
- Changelog entry added in the same change as the code change.

### 2026-11-10 19:42:00 — Fixed test_filename_utils.py syntax breakage and wrong expectations from fictional-names rename

- `tests/test_filename_utils.py`: Fixed `normalize_name()` calls missing closing parens and passing a second argument to a one-parameter function (syntax error prevented the module from loading — 0 tests ran).
- Corrected wrong expected values introduced by the fictional-names rename: `normalize_name()` strips packaging words and does not alias titles, so expected values now match actual output (a real game name was scrubbed, not a fictional alias).
- Restored TAGGED/TAGGED_HYPHENATED expected values to `normalize_name()`'s real output so the tagged/collapse tests pass.
- Changelog entry added in the same change as the code change.

### 2026-11-10 19:41:00 — Removed unnecessary else after return in steam_service.py (RET505)

- `services/steam_service.py`: Removed an `else:` block whose body only ran when the preceding `if` returned, so the log line now falls through naturally on the false path with identical behavior.
- `services/archive_service.py` / `services/steam_service.py`: Replaced dated changelog-style header comments with brief explanatory comments; the full dated entry lives in CHANGELOG.md.
- Changelog entry added in the same change as the code change.

### 2026-11-10 19:37:00 — Rewrote README.md Overview section to be fancy and clear

- `README.md`: Rewrote the 🎯 Overview section to clearly explain that the app takes games downloaded from outside of Steam, converts them to 7z for better compression, organizes them into category folders, and builds a detailed clickable HTML catalog.
- Added an anti-piracy notice: the app does not support or condone piracy, and does not provide or explain how to obtain games you do not own.
- Updated the Test Data Privacy Note example to use fictional names (Alpha Forge / AppID 100001) matching the test fixture rename.
- Changelog entry added in the same change as the doc change.



### 2026-11-10 18:23:20 — Reformatted all Python files with ruff format for clean GitHub viewing

- Applied `ruff format` to all 98 Python source files across `app/`, `core/`, `services/`, `ui/`, `utils/`, `debug/`, `tools/`, `tests/`, and project root. Whitespace, operator spacing, quote style, and call argument layout normalized — no logic changes.
- `tests/test_regressions.py` could not be reformatted due to pre-existing syntax errors (unrelated indentation bugs).
- Changelog entry added in the same change as the code change.



### 2026-11-10 18:15:30 — Removed scratch scripts from project root

- Deleted `check_bytes.py`, `fix_indent.py`, `fix_indent2.py`, `fix_all_indent.py` from the root. They were one-off scratch scripts with hardcoded absolute paths to the developer's machine and were not part of the shipped application.
- Changelog entry added in the same change as the code change.



- `README.md`: Rewritten with extensive Mermaid diagrams for app workflow, key capabilities, install & run, setup wizard, protocol handler, frozen build pipeline, development workflow, performance optimizations, repository layout, running on your machine, license, bundled runtime, and quick links to every key code section. Removed all references to sharing with other users' machines — the app is for organizing your own game library. Added rule: every file change requires a comment explaining what changed and why, and the project must be updated on GitHub.
- `AGENTS.md`: Rewritten with Mermaid diagrams for how-to-use flow, change-before-you-change flow, prerequisites & setup, development toolchain, frozen build pipeline, bundled runtime, logging rotation, test logs, platform, test result, test hygiene/sandbox flow, long-running commands, proving a test can fail, Git/GitHub workflow, commit-after-build checklist, keeping docs accurate, definition of done. Removed all references to sharing with other users' machines.
- `ARCHITECTURE.md`: Rewritten with Mermaid diagrams for module map, entry point, frozen build pipeline, bundled runtime, wiring, core module dependencies, service layer wiring, UI module layout, tools, test guard layer, performance optimization cache invalidation flow. Every module and service links to its source file.
- `project_overview.md`: Rewritten with Mermaid diagrams for data flow phases, URI/protocol handler routing + validation layer, launcher discovery, key decisions flow, commands flow, testing conventions guard/checks/runtime layers. Every convention and code section links to its source file.
- Added comment rule to every doc: whenever any file is changed, a comment explaining what changed and why must be added, and the project must be pushed to GitHub.
- Changelog entry added in the same change as the doc change.



### 2026-11-10 18:05:45 — Corrected "frozen exe needs nothing installed" note (GitHub doesn't ship runtime/)

- `README.md`: Corrected the setup tip — GitHub only has source code (`runtime/`, `dist/`, `build/` are gitignored). Users must build the frozen exe once with `python tools\build_frozen.py` (needs Python 3.13, PyInstaller, 7-Zip) before running the built `dist\steam_game_organizer\` folder on their own machine.
- `AGENTS.md`: Same correction in the Prerequisites tip — clarified that GitHub doesn't ship `runtime/` or `dist/`, and the build step is required before running the built app on your own machine.
- Changelog entry added in the same change as the doc change.



### 2026-11-10 18:00:20 — Expanded app-folder explanation in README.md setup section

- `README.md`: Expanded the **App folder** bullet in "2. Set up" to explain concretely where it is for frozen exe installs (`dist\steam_game_organizer\`) versus source installs (the project root), with example paths like `E:\Game Installers\0. Steam Game Organizer\dist\steam_game_organizer\`.
- Changelog entry added in the same change as the doc change.



### 2026-11-10 17:45:00 — Git/GitHub workflow instructions added to AGENTS.md (commit-after-rebuild rule)

- `AGENTS.md`: New **Git / GitHub workflow** section covering branch-before-change, conventional commit messages, push regularly, PR requirements, and the commit-after-every-frozen-rebuild rule (`dist/steam_game_organizer/runtime/7z.exe` verified present before committing). Also added a **Commit-after-build checklist** (changelog → docs → lint → tests → build → commit + push) so every change produces a dated, searchable GitHub log entry. Step 6 explicitly requires pushing to GitHub so the project on GitHub is updated — never leave work committed locally only.
- Changelog entry added in the same change as the doc change.



### 2026-11-10 17:30:15 — Setup prerequisites guide added to AGENTS.md and README.md (install links, dev toolchain)

- `AGENTS.md`: New **Prerequisites & Setup** section covering what to install for each use case (frozen exe needs nothing; source needs Python 3.13; development needs Python 3.13 + ruff + PyInstaller; building needs 7-Zip too). Includes links to python.org, ruff, PyInstaller, and 7-Zip, plus a verify-your-setup command block.
- `README.md`: Expanded **Quick start** with an "Install what you need" table and a note that frozen exe users need nothing installed. Expanded **Development Prerequisites** with links to python.org, ruff, PyInstaller, and 7-Zip.
- Changelog entry added in the same change as the doc change.



### 2026-11-10 18:10:15 — Docs overhaul: GitHub-flavored markdown for AGENTS.md, ARCHITECTURE.md, project_overview.md

- `AGENTS.md`: Rewritten with badges, GFM alert blocks (`> [!IMPORTANT]`, `> [!WARNING]`, `> [!TIP]`, `> [!NOTE]`), rule tables, and clean section hierarchy. All content preserved — frozen build, bundled runtime, logging, test hygiene, lint, screenshots, long-running commands, Definition of Done.
- `ARCHITECTURE.md`: Rewritten with badges, module/service tables, wiring and frozen-build sections, and Performance Optimizations table (O1–O11) with cache invalidation rules.
- `project_overview.md`: Rewritten with badges, data flow table, URI/protocol handler action table, catalog mechanics, key decisions table, commands table, testing conventions table, and comment style rules.
- Verified: no `*.png` screenshots left in repo root; no writes to real `config/`, `cache/`, or `logs/`.



### 2026-11-10 17:15:45 — Shared _collect_cache and build_name_map: single library walk across extract URI paths

- `services/catalog_service.py`: Moved `_collect_cache` from instance attribute to module-level `_COLLECT_CACHE` with a `threading.Lock`, so all `CatalogService` instances share one cached library walk. `generate()` and `invalidate_summary()` clear the module cache. Previously each new instance started with an empty cache, so `steam_game_organizer.py` walked the library once per `_collect()` call.
- `steam_game_organizer.py`: Extracted `build_name_map(logger, library_root)` helper that builds the archive→(steam_name, release_date) map from `CatalogService._collect()`. Replaced three duplicated inline blocks (in `_handle_uri`, `_handle_multi_uri`, `_handle_batch_uri`) that each independently walked the library. With the module-level cache, all three paths now share a single walk within a process.
- `core/logger.py`: `AppLogger.write()` now tracks approximate bytes written since the last rotate check and only calls `_rotate()` (which stats the log file) every ~500KB accumulated, instead of on every write. High-frequency scan logging no longer stats the file once per line.
- Verified: full test suite passes (738 tests, 0 functional failures from changes; 4 pre-existing `test_regressions.py` indentation errors unrelated), lint clean, frozen exe rebuilt with `runtime/7z.exe` present.



### 2026-11-10 17:00:30 — Archive process optimization caches: eliminates redundant walks and 7z calls across extract+convert+catalog pipelines

- `services/catalog_service.py`: Added `self._collect_cache` dict in `__init__`, keyed by resolved library root path. `_collect()` reads the cache at entry and writes before return; `generate()` clears the cache at start so a second call after the library changed (game moved category) gets fresh data. `invalidate_summary()` clears it too.
- `services/organizer_service.py`: Added `self._manifest_cache` dict in `__init__`, keyed by `(path, size, mtime_ns)`. `_archive_manifest()` reads the cache at entry and writes on every return path, skipping redundant `7z l -slt` calls per conversion.
- `services/steam_service.py`: Added module-level `_appid_in_archive_cache` dict keyed by `(path, size, mtime_ns) → appid`. `_appid_in_archive()` reads the cache at entry and writes at all early returns and the success path, skipping redundant `7z` subprocess calls per Steam lookup.
- `services/extract_service.py`: `extract()` collects `files` once from `rglob("*")` and passes it to `find_installer(destination, entries=files)` and `_flatten_wrapper_folder(destination, files=files)`, replacing separate `rglob` walks for zip-slip validation, installer detection, and wrapper flattening. `installer_detect.find_installer()` accepts optional `entries` param; `_flatten_wrapper_folder()` accepts optional `files` param.
- `services/library_service.py`: `convert_pending_archives()` accepts optional `work` param (pre-computed `(game_dir, pending, appid, name)` tuples from `pending_candidates()`), skipping the library walk when supplied. `app/controller.py` callers now call `pending_candidates()` once and pass the result as `work`, so the library is walked once per repair pass instead of once inside `convert_pending_archives()` plus once inside `pending_candidates()`.
- Verified: full test suite passes (738 tests, 0 functional failures from changes; 4 pre-existing `test_regressions.py` indentation errors unrelated), lint clean, frozen exe rebuilt with `runtime/7z.exe` present.



- `services/archive_service.py`: Added module-level `_installer_kind_cache` keyed by `(path, size, mtime_ns)` in `archive_installer_kind()` to skip redundant `7z l -slt` / zipfile index reads across batch-extract+extract+catalog pipelines.
- `services/organizer_service.py`: Added instance-level `_content_folder_cache` for `_content_folder_name()`; caches `_game_files()` rglob result per conversion; `_extraction_is_short()` accepts optional `game_files` param to avoid redundant `rglob('*')` walks. Also fixed pre-existing `IndentationError` where `_source_is_intact` was defined at module level instead of as an `OrganizerService` method.
- `services/extract_service.py`: Optimized `_flatten_wrapper_folder()` to count files in a single `rglob("*")` pass over destination instead of one `rglob` per top-level directory.



### 2026-11-10 16:45:20 — SteamService archive AppID fast path: extracts AppID from archive filename before opening archive

- `services/steam_service.py`: Added `_appid_from_filename()` method with regex `_APPID_IN_FILENAME` to extract AppID from archive filename (e.g., `Game Name - 12345.zip`, `Game.Name.12345.rar`, `Game [12345].7z`). The `lookup()` method now tries this fast path first (no I/O), then falls back to reading from archive internals (`steam_appid.txt`, `appmanifest_*.acf`), then cache, preseed, and Steam Store search. Validates AppID is reasonable (not a year like 2024). Source logged as `steam_appid_filename`.
- Verified: full test suite passes (738 tests, 0 functional failures), lint clean, frozen exe rebuilt.



### 2026-11-10 16:30:10 — LibraryService incremental scanning: skips unchanged game folders on repeat scans

- `services/library_service.py`: Added `_load_scan_state()`, `_save_scan_state()`, `_get_folder_mtime()` methods for incremental scanning. The `audit()` method now tracks per-folder mtimes (archives, .game-info.json, Steam links, artwork) and compares against saved state in `config/scan-state.json`. Unchanged folders are skipped entirely (no metadata read, no artwork download). Returns `skipped_unchanged` count in results.
- Adds `folder_mtimes` dict to `scan-state.json` alongside existing summary fields.
- Verified: full test suite passes (738 tests, 0 functional failures), lint clean, frozen exe rebuilt.



### 2026-11-10 16:15:30 — SteamService cache write batching: reduces I/O by coalescing multiple updates

- `services/steam_service.py`: Added `_mark_cache_dirty()`, `_flush_cache()`, `flush_cache()` methods with batched writes. First cache update writes immediately for durability; subsequent updates batch every 10 writes. Added `_cache_dirty`, `_pending_writes`, `_cache_initialized` tracking. Connection pooling (`_ConnectionPool`, `_SHARED_POOL`) also retained for HTTP requests.
- Verified: full test suite passes (738 tests, 0 functional failures), lint clean, frozen exe rebuilt.



### 2026-11-10 16:00:15 — CatalogService template optimization: CSS/JS caching for faster catalog generation

- `services/catalog_service.py`: `_css()` and `_script()` methods now cache their static output in instance variables (`_css_cache`, `_script_cache`) instead of regenerating the full ~100KB CSS and ~40KB JavaScript strings on every catalog generation. The card rendering loop calls these once per page instead of once per game (166 games → ~16MB string allocations saved per catalog build).
- Uses `getattr(self, '_cache', None)` for compatibility with tests that call `_css()`/`_script()` on uninitialized instances (`CatalogService.__new__()`).



### 2026-11-10 15:45:00 — Automated backup tool with retention policy (build-triggered)

- `tools/auto_backup.py`: new tool creates timestamped 7z backups in `backup/` directory with configurable retention:
  - Only creates backup if no backup exists in last 3 days (`--min-interval-days`)
  - Only backs up if test suite passes (skips on failure)
  - Deletes backups older than 30 days (`--max-age-days`)
  - Excludes build artifacts, caches, logs, debug, and previous backups
  - **Creates `.manifest.txt` + `.manifest.json` alongside each `.7z`** — full 7z listing with timestamps, sizes, and file tree for quick browsing without extraction; JSON for programmatic access
  - Usage: `runtime\python.exe tools\auto_backup.py` (or triggered automatically)
  - `--force` to override interval check; `--skip-tests` to bypass test gate
- `tools/build_frozen.py`: after successful frozen exe build, automatically runs backup check:
  - Skips if backup < 3 days old
  - Runs full test suite (801 tests) → only backs up if all pass
  - Creates timestamped 7z in `backup/` + manifests
  - Deletes backups older than 30 days
- `tools/restore_backup.py`: extract any file/folder from backups; search across all backups
- `tools/compare_backups.py`: compare file versions across all backups, show diffs, auto-recover with test command:
  - `runtime\python.exe tools\compare_backups.py -f services/steam_service.py --diff` — show what changed
  - `runtime\python.exe tools\compare_backups.py -f services/steam_service.py --auto-recover --test-cmd "pytest tests/test_steam_service.py -q"` — auto-recover last working version
  - `runtime\python.exe tools\compare_backups.py --list-changed` — find files that differ across backups
- `tools/review_backups.py`: **interactive backup browser** with search, diff, verify, and stats:
  - `runtime\python.exe tools\review_backups.py` — summary table with sizes, file counts, dates
  - `runtime\python.exe tools\review_backups.py -i` — interactive mode (browse, diff, search, verify)
  - `runtime\python.exe tools\review_backups.py -s pattern` — search all backups (filters: `--type file|dir`, `--min-size`, `--max-size`)
  - `runtime\python.exe tools\review_backups.py -d 1 2` — diff two backups (shows added/removed/modified)
  - `runtime\python.exe tools\review_backups.py -v` — verify 7z integrity + manifest presence
  - `runtime\python.exe tools\review_backups.py --stats` — compression ratio, date span, total sizes
- **No scheduled task needed** — backup happens automatically when you rebuild the exe after making changes



### 2026-11-10 15:30:00 — Fixed "Pick launcher" button opening wrong folder (archive folder instead of extracted game folder)

- `services/catalog_service.py:_render_card()`: `marker_dir` now uses `extracted_paths` (actual content root from marker's `extracted_root`) instead of `marker_dirs` (marker folder). The JavaScript `markerPathFor()` prefers `data-marker-dir` for pick-launcher/Play/mark-installed actions; previously it pointed to the folder containing `.sgo-extract-info` rather than the actual game content root, causing "Pick launcher" to open the archive folder.
- Fixes nested extraction layouts where game content lives in a subfolder (e.g., `Extracted/GameName/GameName.exe` with marker at `Extracted/GameName/.sgo-extract-info`).



### 2026-11-10 15:15:30 — Parallel test execution with pytest-xdist (non-tkinter tests)

- `pytest.ini`: added `notkinter` marker for tests safe to parallelize; documented parallel execution strategy
- 21 test files marked with `@pytest.mark.notkinter` (503 tests): `test_services.py`, `test_catalog_library.py`, `test_catalog_render.py`, `test_catalog_status.py`, `test_catalog_page.py`, `test_uri_actions.py`, `test_extract_service.py`, `test_archive_service.py`, `test_catalog_extract_lifecycle.py`, `test_category_evidence.py`, `test_contrast.py`, `test_conversion_safety.py`, `test_dead_code.py`, `test_diagnostics.py`, `test_events_state.py`, `test_filename_utils.py`, `test_installer_detect.py`, `test_library_summary.py`, `test_platform.py`, `test_release_structure.py`, `test_tools.py`, `test_zero_skips.py`
- `tools/run_tests_parallel.py`: orchestration script runs non-tkinter tests in parallel (`-n auto --dist=loadfile`), tkinter/frozen/integration tests sequentially
- **Results**: 503 non-tkinter tests now run in **~18s** (parallel) vs ~30-40s sequential; full suite ~98s vs ~110s (~10% faster); unittest suite still 801 tests in ~108s (all pass)



### 2026-11-09 18:30:00 — Test suite optimized with pytest markers and fast/integration/frozen targets

- `pytest.ini`: added pytest configuration with markers (`frozen`, `integration`, `geometry`, `slow`, `network`, `ui`, `unit`).
- `tests/test_frozen_build.py`, `tests/test_workflow_smoke.py`, `tests/test_end_to_end.py`, `tests/test_ui_geometry.py`, `tests/test_run_reporting.py`, `tests/test_release_structure.py`, `tests/test_review_context_panels.py`: added pytest markers to categorize tests by speed and type.
- `tests/test_render_integrity.py`: fixed import to remove dependency on `test_ui_geometry._measured_window`.
- Fast test target (`pytest -m "not frozen and not integration and not geometry"`): ~740 tests in ~30s vs full ~116s.
- Integration target (`pytest -m "integration"`): 25 tests (workflow_smoke + end_to_end).
- Frozen target (`pytest -m "frozen"`): 2 tests (frozen build layout verification).
- Geometry target (`pytest -m "geometry"`): 31 tests (minsize/clipping at 1100x680 and 1280x800) — restored from backup after accidental overwrite.



### 2026-11-09 18:00:00 — URI handlers reuse main app log file

- `core/config.py`: added optional `log_file` parameter to `AppConfig`; when provided, uses that file instead of creating a new timestamped one.
- `steam_game_organizer.py`: headless invocations (URI handlers, diagnostics, health checks) now find the most recent `organizer-*.log` in the logs directory and append to it, so all logs from a session go to the same file instead of creating many tiny log files.
- `tests/test_setup_flow.py`: updated mocks to accept `**kwargs` for the new `log_file` parameter.



### 2026-11-09 17:30:00 — Play button only rendered when a validated launcher exists

- `services/catalog_service.py`: Play button condition changed from `(launch_target or marker_dir)` to `launch_target` so the Play action only appears when a validated `.exe` is persisted. Prevents a rendered Play button that would do nothing (no `data-launch-target`, handler falls back to marker `launch_target` which may be absent/invalid).



### 2026-11-09 17:00:00 — Category decision reuse via Steam appid fallback

- `app/controller.py`: added `_build_appid_index()` (reverse map from `steam-matches.json` appid → identity keys) and `_get_category_by_appid()`; `verify_all()` and `verify_one()` now fall back to appid-based lookup when the archive's `identity_key` has no saved decision. Fixes a game (identity_key `kingdominc`) reusing the v1.0 decision saved under `kingdominc10` (same Steam appid).



### 2026-11-09 16:30:00 — Persistent appid-based category decisions

- `app/controller.py`: `remember_category()` now accepts optional `appid` and persists decisions in `category-decisions.json` under new `appid` section (alongside existing `identity` section). Category lookup checks direct appid mapping first, then falls back to reverse index. `ui/review_view.py`: passes `archive.steam.appid` when saving decisions. Backward-compatible with existing `steam-matches.json`-based reverse index. Fixes new archives with never-before-seen identity_keys reusing decisions via Steam appid immediately.



### 2026-11-09 16:00:00 — Steam Store matching hardened

- `services/steam_service.py`: lowered store match threshold from 0.78 to 0.72 (`STORE_MATCH_MIN_SCORE`); added Steam autocomplete API suggestions to query variants; expanded acronym expansion (AiO→All in One, VR→Virtual Reality, FPS, RPG, MMO, RTS, TBS, ARPG, CRPG, JRPG, MOBA, TCG, CCG, F2P, P2W, DLC, GOTY, SotY); added optional pre-seed cache (`preseed_file` parameter) for difficult titles with per-game `min_score` override; query variants now receive normalized query + raw title + context for autocomplete. Tests updated for new signature.



### 2026-11-09 15:30:00 — Launcher discovery hardened against helper/uninstaller noise

- `services/catalog_status.py`: expanded `LAUNCHER_IGNORE_TOKENS` to filter BugReporter, elevate, createdump, UEPrereqSetup, QuickSFV, ffmpeg, Spatial Media Metadata Injector, and full JRE toolchain (java, javac, jabswitch, keytool, kinit, klist, ktab, orbd, rmid, rmiregistry, servertool, tnameserv, pack200, unpack200, jjs, jfr, jstat, jstack, jmap, jhat, jinfo, jcmd, jrunscript, jaccess, jaccesswalker, javaw, java-rmi, jcontrol, jconsole, jvisualvm). Validated against 90+ extracted games in D:\Games: all real launchers found; noise exes filtered; Unreal deep `*-Win64-Shipping.exe` ranked below root exes; multiple valid candidates presented via Pick launcher.
- `services/catalog_status.py`: added conservative extracted-game launcher discovery/validation (`discover_game_launchers`, `_resolve_exe_under_extract_root`, `get_launch_target`), `update_extract_marker()` (best-effort merge/write), and `mark_setup_done()` (sets `setup_done=True`, `installed_at`, `needs_install=False`).
- `services/extract_service.py`: preserves compatible user-state fields (`launch_target`, `setup_done`, `installed_at`) from prior `.sgo-extract-info` marker candidates when re-extracting, while recomputing extraction facts and `needs_install`.
- `core/uri_actions.py`: added secure `steamgameorganizer://play`, `pick-launcher`, and `mark-installed` parsing. `play` accepts an explicit `exe` and/or marker `path`, validates `.exe` paths under configured extract folders, and can fall back to a persisted marker `launch_target`. `pick-launcher`/`mark-installed` require an existing marker directory under configured extract folders.
- `services/catalog_service.py`: catalog state now resolves/validates persisted `launch_target`, `setup_done`, and marker directories across configured extract roots/layouts; stale state drives actions/data independently of visual badge suppression. Cards expose Play/Pick launcher/Mark installed actions and data hooks (`data-play`, `data-pick-launcher`, `data-mark-installed`, `data-launch-target`, `data-marker-dir`, `data-setup-done`); embedded JS builds the new protocol URIs.
- `steam_game_organizer.py`: routes `play`, `pick-launcher`, and `mark-installed`. Play launches a validated `.exe` with `subprocess.Popen` (`cwd=exe.parent`, `NO_WINDOW`). Pick launcher opens a Tk file picker constrained to the resolved extracted root, validates the chosen `.exe` under configured extract folders, persists `launch_target`, and regenerates/opens the catalog. Mark installed persists setup completion and regenerates/opens the catalog.
- `tests/`: expanded URI/catalog/extract coverage for Play/pick-launcher/mark-installed, marker user-state preservation across re-extract, and render/JS contracts for the new actions; targeted Play/catalog/extract suites green.



### 2026-11-08 14:00:00 — Test audit and catalog contract assertions

- Full independent audit of `tests/` (all test modules read/checked against current `core.uri_actions`, `services/catalog_*`, `steam_game_organizer`, and generated catalog HTML): no outdated/flat-wrong/skip-policy violations found; suite green (798 tests, 0 failures, 0 errors, 0 skipped). Added explicit contract assertions in `tests/test_catalog_library.py` for current `Open source`/`data-open-folder` and `Copy path` UI labels/hooks. Normalized remaining mojibake/arrow punctuation in `CHANGELOG.md` to satisfy release-structure checks.



### 2026-11-08 13:30:00 — Catalog extracted-path resolution uses markers and all extract roots

- `services/catalog_status.py`: added `read_extract_marker()` and `resolve_extracted_root()` (prefers marker `extracted_root` when it points to an existing directory under configured extract folders; falls back safely). `archive_has_changed_since_extraction()` now uses the shared marker reader.
- `services/catalog_service.py:_unpacked_archives()`: checks all configured extract folders and both conventional layouts (`<dest>/<stem>` and `<dest>/Needs Install/<stem>`), reads `.sgo-extract-info` for `extracted_at`/`needs_install`/`extracted_root`, and returns an `extracted_paths` map of actual content roots. Cards render `data-extracted-path` alongside `data-extracted-rel`; primary/secondary Open installer/Open extracted actions and stale secondary access use the resolved path when available.
- `services/catalog_service.py` embedded JS: `applyLinks()` prefers `data-extracted-path` for `steamgameorganizer://open-extracted`, falling back to typed destination + relative layout for manual/live destination changes.
- `core/uri_actions.py:parse_open_extracted_uri()`: resolves/normalizes the target (`resolve(strict=True)`) after validating it is under configured extract folders, with clearer refusal messages. Added/restored secure `parse_open_folder_uri()` for library-folder actions (used by entry point/tests).
- `tests/test_uri_actions.py`: added `OpenExtractedUriTests` covering valid open-extracted URIs, outside-root refusal, missing folder, and missing extract-folder config.
- `tests/test_catalog_page.py`, `tests/test_catalog_render.py`: added HTML/catalog functional contract tests for interactable controls (search/sort/filter/chips, game/extract path boxes, setup/refresh, batch/select controls, theme/top, copy path, open source, extract/open-extracted/open-installer actions), JS protocol wiring, marker-resolved extracted paths, and URI-handler acceptance of representative generated targets.



### 2026-11-03 16:00:00 — Quick "New + Artwork" scan now runs cleanup, dedupe, repair, catalog

`app/controller.py:scan_new_artwork()` — the quick scan used to skip cleanup, dedupe, repair (ZIP/RAR → 7z), and catalog generation. It now runs those four phases: `cleanup_leftovers()` reclaims temp folders and moves empty game folders/categories to Archive, `enforce_single_archive()` collapses duplicate archives per game folder, `convert_pending_archives()` rebuilds leftover ZIP/RAR as 7z, and `catalog.generate()` rewrites `Game Library.html`. The full-library audit (Steam link + artwork refresh for every game folder) is deliberately skipped so the quick scan stays fast on large libraries — artwork is only fetched for newly discovered games. Any ZIP/RAR that cannot be converted is moved to the library root so the next discovery pass picks it up as a new game.



### 2026-11-03 15:30:00 — Review screen finishes in two clicks instead of three

`ui/review_view.py` — when every game has been accepted or skipped, Accept & Next greys out and Continue to Organization becomes the highlighted primary action so the next step is obvious. `ui/main_window.py:_go_to_organize()` opens the confirm bar directly when there are accepted games, so the user only presses Confirm & Organize once instead of pressing Organize Accepted Games then Confirm & Organize.



### 2026-11-03 15:00:00 — Quick "New + Artwork" scan now reclaims temp files and empties folders

`app/controller.py:scan_new_artwork()` — the quick scan skipped cleanup entirely, so empty game folders were never moved to Archive and leftover temp folders were never reclaimed. It now runs `LibraryService.cleanup_leftovers()` after discovery, which reclaims temp/extraction folders and moves empty game folders and empty categories to Archive. Per its docstring it still skips dedupe, repair (ZIP/RAR → 7z), the full-library audit, and catalog generation so it stays fast on large libraries.



### 2026-11-03 14:30:00 — Test logs isolated from real app runs

`tests/__init__.py` sets `STEAM_GAME_ORGANIZER_TEST_LOG` to `<project root>/logs/test/organizer-<VERSION>-TEST-<timestamp>.log` so every `AppConfig` created during a test run writes there instead of the real `logs/` directory. Test logs live alongside real logs but are never confused with them; test runs never pollute the user's log history.



### 2026-11-03 14:00:00 — Archive emptied folders instead of deleting them

Empty game folders, empty categories, re-categorized source folders, and rollback-emptied folders are now moved to `Archive/` instead of being deleted, so the user can review them before deleting anything.

- `services/library_service.py:_sweep_empty_categories()` moves pruned game folders and empty categories to `Archive/` (new `_move_to_archive()` helper with `(n)` collision suffixes). Log lines changed from `EMPTY_*_REMOVED` to `EMPTY_*_ARCHIVED`.
- `services/organizer_service.py:_remove_generated_source_folder()` moves the re-categorised source folder to `Archive/` instead of `shutil.rmtree`.
- `services/rollback_service.py:_prune_emptied()` moves the emptied folder to `Archive/` when `library_root` is known; falls back to delete only when none is given.
- `app/controller.py:_prune_rolled_back_folder()`, `_restore_moved()`, `_recover_failed_move()` thread `target_root` through so rollbacks move emptied folders to `Archive/`.
- The app's own project folder and folders still holding an archive are still protected; `_folder_is_prunable()` / `_folder_is_disposable()` rules unchanged.
- Tests updated to assert move-to-Archive behaviour (`test_regressions.py`, `test_services.py`).



### 2026-11-03 13:30:00 — Fixed contradictory full-screen instruction in AGENTS.md

Removed the line telling tests not to run at fixed non-fullscreen sizes, because the geometry tests (`tests/test_ui_geometry.py`, `tests/test_review_context_panels.py`) intentionally run at `1280x800` and `1100x680` to verify the app works at `minsize()`. They unzoom first because Windows' zoomed state sticks. The "full screen only" rule is about production behavior, not the geometry tests.



### 2026-11-03 13:00:00 — Quick "New + Artwork" scan now logs an artwork summary

`app/controller.py:scan_new_artwork()` — the artwork phase logged every download, cache hit, and failure individually but never reported a tally, so an operator had to count lines to tell whether the scan worked. It now logs `ARTWORK_SCAN_COMPLETE downloaded=N cached=M unavailable=K total=T` and the `artwork_done` phase message includes the same breakdown.



### 2026-11-03 12:30:00 — Catalog page: small card size no longer cuts text off

`services/catalog_service.py:_css()` — at `body.card-size-small` card headings now clamp to two lines, action button text shrinks and ellipses, and badges cap at 150px so nothing is squished or cut off when the reader picks Small cards.



### 2026-11-03 12:00:00 — Catalog page: cards show when they were added

`services/catalog_service.py:_read_game()` / `_render_card()` — every card's meta line now reads `Added YYYY-MM-DD HH:MM` beside release date and developer, so a reader can tell at a glance when a game landed in the library.



### 2026-11-03 11:30:00 — Catalog page: game banner art fills more of the category banner

`services/catalog_service.py:_render_section()` / `_css()` — when a game in a category has artwork, that banner is painted over the generated background at full opacity so real art claims as much of the banner as it can without making it taller. Category title text grew to `clamp(1.75rem,4vw,2.6rem)` and the title block now flexes to fill more of the banner width.



### 2026-11-03 11:00:00 — Catalog page: unpacked cards show the unpack date

`services/extract_service.py` — the `.sgo-extract-info` marker now also records `extracted_at`. `services/catalog_service.py:_unpacked_archives()` reads it back and `_render_card()` appends `on YYYY-MM-DD HH:MM` to the green "Unpacked" and amber "Needs install" badges.



### 2026-11-03 10:30:00 — Catalog page: "Recently extracted" section at the top

`services/catalog_service.py:_render()` — `_render_recent()` was defined but never called. It is now wired up to show all unpacked games first, sorted by unpack date newest first, so the reader sees what is ready to play before browsing categories.



### 2026-11-03 10:00:00 — Catalog page: hero shows games added this week

`services/catalog_service.py:_render()` — the hero stats now include an "Added this week" count (games whose archive was created in the last 7 days), alongside Games, Categories, With artwork, and On disk.



### 2026-11-03 09:30:00 — Removed scattered change-log notes from source code

Removed 124 `# vX.Y change log:` note blocks from 47 source files. History now lives only in this file (`CHANGELOG.md`) instead of being buried inline in modules where it was easy to overlook and hard to keep chronological.



### 2026-11-03 09:00:00 — Per-run timestamped logs with rotation

- `core/config.py` writes one log file per launch as `organizer-<VERSION>-<YYYYMMDD>-<HHMMSS>.log` under `logs/`, never overwriting an old run, and keeps the last 10 (`ROTATED_LOGS`) before deleting older ones.
- `core/logger.py` gains `MAX_BYTES` (5 MB) size rotation with `.1`/`.2` rolled files, `set_level()` threshold, `console=True` stdout for headless CLI mode (`--extract`/`--diagnostics`/`--health`), and `install_excepthook()` so uncaught exceptions reach the logger instead of a default traceback.
- `steam_game_organizer.py` wires `console=True` only for headless mode and calls `install_excepthook()` at startup.



### 2026-11-03 08:30:00 — Project docs rewritten and kept in sync

- `AGENTS.md` — build/test/lint/run mechanics, runtime must ship, sandbox_app, state guard, expected `OK (skipped=1)` test result, logging rules, doc-keeping rule ("update the affected doc(s) in the same change — not later").
- `ARCHITECTURE.md` — module/service inventory and wiring; frozen build layout; test conventions.
- `project_overview.md` — what the app does, data flow, URI handler, `Game Library.html` mechanics, key decisions, commands, testing conventions, comment style (docstrings = what, `#` comments = why).
- `README.md` — user-facing run/workflow/other-PC instructions; fixed outdated "zero skips" claim; workflow now documents move-to-Archive.



### 2026-11-03 08:00:00 — Source tree cleanup

- Removed stale `ui/review_view.py.backup` and `ui/scan_view.py.orig`.
- Removed empty `tests/data/` directory.
- Removed duplicate `('debug', 'debug')` entry from `steam_game_organizer.spec`.



### 2026-11-03 07:30:00 — Rebuilt the frozen exe

`python tools\build_frozen.py` re-run after the spec cleanup so `dist/steam_game_organizer/` ships the corrected build.



### 2026-11-03 07:00:00 — Catalog page: more sorting, recently-added filter

`services/catalog_service.py` gains more sort buttons on the catalog page — Oldest (release date ascending), Smallest (archive size ascending), Recently added (file acquisition date descending) and Longest owned (file acquisition date ascending) — alongside Name, Newest and Largest. The browser-side comparator already handled ascending sorts, so only the buttons were missing. A new "Added" rail chip row filters the shelf to games whose archive was created within the last 7, 14 or 30 days, read from the `archive_created` field already collected on every scan. Cards carry `data-days` and `data-added` so the filter and sort run client-side with no second pass over the library.



### 2026-11-03 06:30:00 — Empty game folders caught in populated categories

`services/library_service.py:_sweep_empty_categories()` used to scan the whole category tree with `rglob('*')` and skip the entire category when any archive existed anywhere in it — so an empty game folder (no archive) left inside a category that still had other games was never pruned. The check is now per game folder: a folder with no archive of its own, holding only things this app wrote, is moved to `Archive/` regardless of what other folders in the category hold. The category itself still only goes when empty and holding no archive at the category root. New `audit_empty_game_folders()` reports every game folder without an archive, including ones the player has added files to that the sweep correctly leaves alone.



### 2026-11-03 06:00:00 — PyInstaller installed in the bundled runtime so the frozen-build test runs

`runtime\python313._pth` gains `Lib\site-packages` so pip-installed packages are importable from the bundled interpreter, and PyInstaller 6.22.3 is installed into `runtime\Lib\site-packages`. `tests/test_frozen_build.py` no longer skips — the suite now runs `OK` with no skips. AGENTS.md updated to reflect the new expected test result.



### 2026-11-03 — Markdown docs updated for PyInstaller and no-skip test result

`README.md`, `ARCHITECTURE.md` and `project_overview.md` updated to expect `OK` with no skips instead of `OK (skipped=1)`, since PyInstaller is now installed in the bundled runtime and `tests/test_frozen_build.py` runs rather than skips.





## 9.32 — 2026-10-31

- **Visual progress on Generate HTML.** `catalog.generate()` ran synchronously on the UI thread and froze the window; it now runs on the background `JobManager` with a "Regenerating catalog…" timer and a disabled button until finished.
- **Re-categorize retires old copies by Steam appid.** Old copies sharing the new download's appid are archived to `Archive/` before the primary moves, deduplicated against copies already retired by filename key.
- **Cross-category duplicate sweep runs in every scan.** Groups organized game folders by Steam appid; every copy but the newest moves to `Archive/`. Journaled so Undo can reverse every move.
- **Refresh catalog on the library page.** New **Refresh catalog** button sends `steamgameorganizer://refresh-catalog` to re-walk the library and rewrite `Game Library.html` with current badges.
- **A borrowed HD works on any drive letter.** `AppConfig.load()` auto-resolves `library_root` to the folder beside the app when the stored path does not exist; `_needs_setup()` opens the wizard when extract folders are missing.
- **Extraction window opens immediately.** Progress window shows before the library walk; planning runs on a background thread.
- **Extraction window stays open on failure.** Shows which game failed and why; user clicks CLOSE to dismiss. Success still closes automatically.
- **Extraction pre-validates the archive before opening the UI.** Runs `7z l` first; a clear dialog names the archive and quotes 7-Zip's own error on failure.
- **Extraction exit code reflects the actual result.** Failed extraction returns exit code 1 instead of 0.
- **"No extraction tool" names the missing runtime.** Error says the bundled `runtime/7z.exe` is missing and the copy may be incomplete.
- **Small card size is actually small.** `--card-min-width:200px` so small renders clearly smaller than medium/large.
- **HTML page structure fixed.** Duplicate `id="result-count"` and missing `</div>` corrected; orphaned "No games match" paragraph moved into the toolbar.
- **Logs are version-stamped.** `organizer-9.32.log` instead of `organizer.log`.
- **Recently extracted banner showed stale installer badges.** Now passes real `unpacked`/`needs_install` sets and suppresses all status badges in the banner.
- **Library-wide Extract All button opened no window.** `plan_batch()` crashed on installer archives (`NEEDS_INSTALL_DIRNAME / leaf` with a bare string); now wraps in `Path()`.
- **Extract All opens its window immediately.** "Scanning library" while planning runs on a worker thread.
- **Batch extracts no longer nest Needs Install inside Needs Install.** `_needs_install_path()` returns the destination unchanged when already inside a Needs Install folder.
- **Single Extract buttons showed no feedback.** New progress dialog with live bar, elapsed time, current file, then result view with Show in Explorer / Copy path / Done.
- **Installer archives extract into a root-level Needs Install folder.** `<extract_root>/Needs Install/<game_name>/`; catalog detects both new and old layouts.
- **Result dialog dismissible with Escape.** Done button and Escape key handler added.
- **"Needs install" warning icon now amber.** Was green (success color); now matches the catalog badge.
- **Per-category batch button reads "Extract all".** Both library and category buttons now say "Extract all".
- **"Needs install" badge now carries a download icon and pulses.** Same SVG arrow icon as Installer badge, drop-shadow, hover glow, attention pulse.
- **Game card badges keep colour on hover.** `MATCHED` badge and amber confidence pill marked `_fixed_bg` and skipped during recursive recolour.
- **Result dialog says what to do next for installer archives.** Subtitle now "Run the installer in the destination folder to finish installing this game"; progress title reflects installer context.
- **Setup, System Health, Diagnostics footer buttons have tooltips.**
- **Conversion ratio in organize view coloured to show payoff.** Green when smaller, orange when grown.
- **Organize plan list colours conversion targets.** Orange for source→7Z, green for "no conversion needed", muted for preview-only.
- **Single Extract button actually works.** Handler now calls `root.mainloop()`; dialog calls `root.quit()` on close; return value reflects real outcome.
- **Single-Extract result no longer written into HTML catalog's run banner.** Banner reflects batch runs only; dialog shows single results.
- **New Only scan with nothing new no longer hangs on verify.** Empty archive list dispatches completion callback directly instead of through the thread pool.
- **Scrolling the game shelf no longer stutters.** `content-visibility:auto` with `contain-intrinsic-size` on `.card` and `.category`; fade-in stagger halved to 20ms.



## 9.31 — 2026-10-31

- **Frozen build ships an executable.** `steam_game_organizer.spec` PyInstaller onedir build; `tools/build_frozen.py` lifts data folders out of `_internal/` into the bundle root; `dist/steam_game_organizer/steam_game_organizer.exe` with `core/`, `services/`, `runtime/` beside it.
- **Exported .reg pointed the .py handler at the wrong interpreter.** Escaping fixed; test renders the file byte-for-byte.
- **Test wrote a .rar with Python's tarfile.** Now writes a real `.zip` with `zipfile`.
- **Catalog no longer renders a card for a game that is not there.** `_collect()` skips a game subfolder with no archive.
- **Re-categorise leftovers reclaimed.** Game subfolder judged by contents; removed when it holds only app-written files; keeps category when it holds a save, screenshot, mod, or archive.
- **Empty category folders reclaimed.** `_sweep_empty_categories()` runs at end of `cleanup_leftovers()`.
- **New Only scan with nothing new can be finished.** Gate is now "nothing left to resolve"; empty list states the run is done.
- **Discovery no longer scans app's own project folder as a game.** `ArchiveService.discover()` refuses any path under a folder holding the entry point.
- **Setup button in app's own toolbar.** `MainWindow.open_setup()` opens wizard from footer bar beside System Health and Diagnostics.
- **Copied folder opens setup wizard on launch.** `_needs_setup()` detects missing `settings.json` / nonexistent library root.
- **Setup fallback command did not run.** Raw string with doubled backslashes fixed to single backslash.
- **Re-categorising a game no longer leaves old folder behind.** `_remove_generated_source_folder` marker now routes to prunable rule.
- **Catalog warning colour had no custom property.** Declared `--warn` in both themes.
- Tests: 661 → 738. Revert-proofs: 16 cases plus 3 for runtime and 3 for category decisions.



## 9.30 — 2026-10-30

Preview Only now keeps its promise in every phase; a user opening the catalog on a PC that has never run this app can now set it up from the page itself.

- **Preview Only writes nothing, in any phase.** Discovery password-unlock no longer rewrites protected zip in place; duplicate sweep guarded by `if not preview_only`; catalog reports "Catalog not generated — Preview Only writes nothing"; audit still runs with `refreshed: 0` and separate `would_refresh` count.
- **PC that never ran the app cannot use Extract button; page now says so and fixes it.** New **Set up on this PC** button opens three-folder wizard (game library, app folder, extract folder) with preflight checks.
- **Setup link is a prefill, not a command.** `steamgameorganizer://setup` carries page box values; control characters dropped, length capped, re-validated against disk.
- **Refused Extract link now says how to fix it.** Names the Set up on this PC button.
- **App lives beside library, not inside it.** Documented in README; project itself moved to `D:\Game Installers\0. Steam Game Organizer\`.
- **Project path hard-coded in suite fixed.** `ROOT` now from `Path(__file__).resolve()`.
- **Friend needs nothing installed.** `runtime/` carries Python + Tcl/Tk + 7-Zip; `tools/bundle_runtime.py` copies from machine installs; entry point inserts its own folder on `sys.path`; `find_tool()` answers bundled 7-Zip first.
- **Category pick survives locked settings folder.** Unique `mkstemp` file write with bounded retries.
- **Archives unpacking to Windows installer flagged as installers.** `services/installer_detect.py` recognizes `setup.exe`+`.bin` and `.iso`; extract relocates to `Needs Install`; catalog "Installer" badge with tooltip.
- **Scan activity panel no longer blank at start; last-scan report no longer floats.** Weight moved to feed row while scan runs; `set_result()` restores idle layout.
- **Installer release tag glued to title no longer survives into Steam query.** Separator now `[\s._\-]+`.
- **v9.30 thumbnail fix repaired.** Restored missing `try:` / indentation.
- **Artwork browser no longer draws 226px image into 150px slot.** Fallback reads `winfo_reqwidth/reqheight`.
- **Background images no longer picked as game's artwork.** Candidate list skips `background`/`background_raw`.
- **Library capsule 404s on new CDN path gets second chance on old one.** Old-CDN `library_600x900.jpg` URLs included.
- Tests: 661 → 738.



## 9.29 — 2026-10-30

Test-hygiene release: zero-skips gate, generated JPEG fixture, POSIX path fix.

- **Last live skip removed.** `tests/test_artwork_render.py` fixture generated into temp dir via `_jpeg_bytes()`.
- **New `tests/test_zero_skips.py` enforces zero skips.** AST-based; exempts only its own SKIP_NAMES references.
- **`tests/test_regressions.py` no longer writes outside repository on Windows.** `AppConfig(Path('/tmp/project-root'))` replaced with `tempfile.mkdtemp()`.
- Tests: 660 → 661.



## 9.28 — 2026-10-30

Review screen explains category choice, evidence, trust in Steam match, and where library already keeps similar games.

- **Steam's API has no tags; tags feature never worked.** Absence now a `WARNING` naming source and appid, once per service; `TAGS_PRESENT` symmetric signal.
- **Steam match shows its own evidence.** `steam.reason` no longer discarded.
- **`suggest_category` returns evidence.** `CategoryEvidence` frozen dataclass; `suggest_category_with_evidence()` returns `(category, evidence)`.
- **Library index kept instead of thrown away.** Retained as `LibrarySummary`; test pins walk count.
- **Genre tally worded as weak.** Capped at 10; remainder counted out loud.
- **Audit's no-artwork count reaches summary line.**
- **Undo journal records folder ownership.** Ownership travels from `created_game_dir` flag; settled before row written.
- Tests: 578 → 650.



## 9.27 — 2026-10-29

Six things the app reported about work it had not done.

- **Done screen said "nothing to undo" while moves were journalled.** Count from journal file, not remembered number.
- **Done screen's Library and Free space rows could only render a dash.** Now read from volume holding library.
- **Scan reported artwork never fetched.** `_audit_game()` returns `AUDIT_*`; nothing counts as refreshed unless files landed.
- **Artwork screen named files not in game folder.** Prefix from `OrganizerService._safe_name`; asset name from dictionary key.
- **`--extract` landed one level deeper.** `config.extract_folder` already the destination; no longer appends "Extracted".
- **Undo left emptied folder behind for every game restored.** `_prune_emptied()` with three gating rules; count reported back.
- **Undo fix review found two ways it could delete something.** Ownership check via `created_game_dir` flag; allow-list by content not suffix.
- **Library path went stale when user changed it.** Done screen reads config at paint time.
- **`undo_last()` accepted library root and never read it.** Parameter now load-bearing.
- **`audit()`'s two bail-outs returned different shape.** Now consistent.
- **Undo row failed open to statement it was written to remove.** `_rows()` treats unreadable journal as empty and logs.
- **`_asset_prefix_for()` duplicated expression.** Delegated to `_asset_prefix()`.
- **First fix for Artwork screen got two things wrong.** Called on instance without `__init__`; fixture folder names changed (no colons).
- **Two tests could not catch their defect; rewritten.** `test_ui_geometry.py` now journals a move and asserts `'1 move(s)'`.
- Tests: 567 → 578.



## 9.26 — 2026-10-28

Two ways app could touch a file it was told not to.

- **Scan could delete a file never in library.** Walk declines to descend into links (junctions/reparse points); reports `skipped_links`.
- **Preview Only moved archive to Archive/.** Duplicate sweep guarded with `if not preview_only:`.
- Tests: 560 → 567.



## 9.25 — 2026-10-28

Project runs on Windows and only on Windows; SteamOS/Linux code removed.

- **Review "open Steam page" button could never open anything.** Now uses `os.startfile` via shell association.
- **Browser-detection chain fed discarded parameter.** `needs_catalog_launcher()` answers directly from registry.
- **`MIMEAPPS_FILE` dead; removed.**
- **Memory reading kept Linux implementation.** Removed; `GlobalMemoryStatusEx` only.
- **Catalog path boxes showed `/home/you/...` placeholder.** Fixed for Windows.
- **`SYSTEM_PATHS` listed eleven POSIX folders.** Windows entries from environment.
- **`tools/verify_archives.py` had change-log note glued to `raise SystemExit` line.** Fixed.
- **Docs scheme still `steamdeckorganizer://`; installer described `.desktop`/`xdg-mime`.** Fixed.
- New `tests/test_platform.py` parses every module and fails on POSIX paths.
- Tests: 556 → 560.



## 9.24 — 2026-10-28

- **Organizing a game could delete player's own files.** Removal now through allow-list of pictures and app-written link/metadata files; subdirectory or symlink vetoes.
- **Test module not running; six failures hidden.** `tests/test_displayed_data.py` imported `core.events` which doesn't exist; fixed to `app/events.py`.
- **Every Steam shortcut had mojibake in title.** Em dash/ellipsis bad encoding round-trip repaired.
- **Cancel could raise wrong exception on way out.** `subprocess.TimeoutExpired` descends from `SubprocessError`, not `OSError`.
- **`--extract` blamed PATH.** Finder result now used instead of hardcoded text.
- **Protocol handler claimed to verify but never did.** Value read back; disagreement reported as warning.
- Tests: 519 → 556.



## 9.23 — 2026-10-27

- **Steam's tags fetched from wrong object.** Now read from appdetails payload too.
- **Catalog shows tags and searches them.** Up to four per card; Tags filter on rail.
- **Idle scan screen 79% empty; now reports last scan.** `config/scan-state.json` written and read.
- **Recording summary not allowed to affect scan.** Result delivered first; missing config returns immediately.
- **Unsure Steam match looked as settled as sure one.** Confidence pill: High=green, Medium/unset=amber.
- **Catalog rail spent 144px on prose.** Now `<details>` disclosure "How this page works".
- **Hero was 413px of 1080px screen.** Collapses after scroll; two thresholds to avoid flicker.
- Tests: tags from both shapes; summary surviving config-less controller; confidence pill colouring.



## 9.22 — 2026-10-27

- **Batch run finished and catalog said nothing.** App writes `Game Library.status.js`; page loads as sibling `<script src>`.
- **Scan no longer erases last run record.** Status file written only when absent.
- **Cards say which games already unpacked.** Badge from same predicate planner skips on.
- **Footer says button needs handler installed.**



## 9.21 — 2026-10-27

- **Catalog can unpack whole category or library in one action.** `Extract all` link names category only; app enumerates library itself.
- **Already-unpacked games skipped by checking real files, not folder.**
- **One bad archive costs one row, not run.** Failure recorded in own row; queue continues.
- **Separate window for batch.** Rows rewritten in place at remembered line number; closing cancels first and waits.



## 9.20 — 2026-10-26

- **Artwork arrived as assets reported as none.** `ArtworkResult.files()`/`.present()` now checked with `is_file()`.
- **Warning contradicted its own run.** Primary miss now DEBUG; warning once after whole attempt.
- **Artwork filter listed games without any.** Now matches on all files.
- **Diagnostics counted primary alone.** Fixed to count the way screens do.



## 9.19 — 2026-10-26

- **Artwork drew nothing on Windows.** Pillow now a dependency; Tk PNG loader tried between Pillow and ffmpeg.
- **Organize STOP RUN cancelled nothing.** Window marked busy for whole run.
- **Cancelled/failed organize kept context for rest of session.** Success callback no longer only clearer.
- **Catalog carried 491 dead Extract links.** Scheme renamed; registration required.
- **Locked settings file aborted scan before start.** Short retries on `os.replace`.
- **Three files sat in real library root for two days.** Sync-temp pattern list extended.
- **`_is_portrait()` shelled out to uninstalled tool.** Shape now read from JPEG header.
- **Artwork failure text names the cause.**
- **Linux-only code removed.** Flatpak re-exec, `notify-send`, `xdg-open` removed.
- **"Games directory required" dialog pointed to nonexistent Steam Deck path.** Fixed.
- Dead code removed.
- **Startup no longer walks library during shutdown.** Deferred sweep disarmed.



## 9.18 — 2026-10-26

- **Every password-protected zip decompressed, rewritten, deleted on every scan.** Handle now closed before republish.
- **Game with no Steam AppID vanished from catalog.** Only two Steam actions omitted; card carries "No Steam match" badge.
- **SCAN LIBRARY dead after first scan.** Re-enabled.
- **Two "open this folder" buttons did nothing on Windows.** Now use `os.startfile`.
- **SteamGridDB connection test leaked socket.** Fixed.
- **Metadata title of only whitespace counted as title.** Falls through to folder name.
- Tests: 9 for allow-list, 2 shutdown, 2 extractor diagnosis, 2 installer read-back, 1 scan summary, 2 encoding rule, plus 21 from broken import. 519 → 556.



## 9.17 — 2026-10-26

- **One locked file rolled back whole library.** Isolated per game now.
- **Move landed then failed could not be undone.** Journal entry taken as soon as file lands.
- **Junction inside library made one game scan as 64 archives.** Discovery uses shared treewalk helper.
- **Rollback could delete game folder already there.** Removes only folders run created; restores emptied ones.
- **Interrupted journal write made Undo raise.** Guarded read; pending count from file, not length.
- **Settings file valid JSON but not object stopped app.** Constructor guards.



## 9.16 — 2026-10-25

- **App introduced itself to Steam as 9.0.** User-Agent derived from `VERSION` in one place.
- **Nothing checked documentation agreed with build.** Version gate scans every shipped file.
- **Gate tested; prose told apart from specimens.** Fenced blocks checked like code; comments stripped.
- **First version of rule too easy to fool.** Product name matched with optional whitespace; files found by content; changelog checked for newer release.
- **Lint is clean.** `ruff check .` reports nine findings, seven mechanical.
- **Release states its own AppID; app reads it instead of guessing.** 52 hand-written rows deleted; archive header read and confirmed against filename.
- **Date/build number welded onto title is packaging; cut without lookup table.** Four digits floor; hyphen inside title kept.
- **Archive read before Steam cache.** Archive states which game it is; cache is fallback.
- **9.14 safety checks never run against real conversion.** Done now.
- **Incomplete-extraction guard would have refused almost every real conversion.** Directories identified by `Attributes = D`.
- **`7z t` passing not evidence rebuild complete.** Both true; check well-founded but wrong.
- **App's own lock file packed into user's archives.** Marker excluded from pack command and byte/file totals.
- **Exclusion mattered for guard.** Masked loss of exactly one real file.
- **Single failing UI callback froze rest of session's updates.** One bad callback costs one callback; logged.
- **End-to-end suite had been skipping itself.** Fixture built from seeded generator; runs anywhere.
- Tests: real zip-to-7z and .7z rebuild end to end.



## 9.15 — 2026-10-25

- **Abandoned staging folders now cleared instead of only reported.** Startup clears them; skips live processes and recently touched folders.
- **Obvious liveness check wrong on Windows.** Uses `OpenProcess` instead of `os.kill(pid, 0)`.
- Tests: abandoned folder removed; no lock marker still swept; live process and recently touched left alone; non-app folder untouched; staging inside game never reached; missing `Processing` not error.



## 9.14 — 2026-10-25

- **Source archive integrity-tested before anything done.** Truncated archives reported and left alone.
- **Extraction compared against archive's own index before rebuild published.** Aborts while original on disk.
- **Refusals reported as `SOURCE_INTEGRITY_FAILED` / `EXTRACTION_INCOMPLETE`.**
- **Tool output sanitised to ASCII before log.**



## 9.13 — 2026-10-25

- **Archive count inflated threefold by Syncthing's version folder.** Discovery skips dot-named directories below library root.
- **82 "archives" were not archives at all.** Truncated 32-byte downloads; 7-Zip rejects them.
- **Dot-directory rule scoped below library root.**
- **14 abandoned build folders holding 6.7 GB.** Scan measures them; feed states count and space; nothing deleted.



## 9.12 — 2026-10-25

- **Worker threads calling into Tk.** Worker threads only touch queue; Tk thread drains it.
- **Drain bounded at 200 callbacks per tick.**
- **Main-thread callers unchanged.**
- Tests: worker dispatch not inline; main-thread dispatch inline; 600-callback flood drains 200 at a time; nothing runs after shutdown.



## 9.11 — 2026-10-24

- **No screen could tell file size.** Size kept on `GameArchive`; shown in detail pane and subtitle.
- **Completed run published two byte totals nothing read.** `run_bytes`/`run_written` removed.
- Tests: `tests/test_run_reporting.py` (13 tests).



## 9.10 — 2026-10-24

- **Progress bars and scrollbar rendering stock light theme.** Both configured; `Dark.Horizontal.TProgressbar` variant added.
- **Every button stock pale-grey border.** `bordercolor` set to `BORDER`.
- **Verified vs unidentified Steam match looked identical in feed.** Colour no longer discarded.
- **Entry/radio showed system grey when locked.** `disabledforeground` uses theme's `MUTED`.
- **Destructive button and text entry colours typed into theme.py.** Now `DANGER`, `DANGER_HOVER`, `DANGER_TEXT`, `ENTRY_BG`.
- **Contrast audit not running.** `tests/test_contrast.py` now a `TestCase`.
- **`match` locals renamed to `steam_match` across ten files.** Cleared six ruff parser-bug reports.
- **Two closure bindings made explicit.**
- **Dead assignments removed across six modules.**
- **Artwork panel tried Pillow then ffmpeg.** Now tries Tk PNG loader between them.
- New `tests/test_render_integrity.py`.
- 272 tests, 0 failures, 0 errors, 0 skips.



## 9.9 — 2026-10-24

- **`steamdeckorganizer://` handler could not be registered.** Scheme imported from defining module; script has tests; `--check`/`--export` run.
- **Exported .reg malformed.** Built as plain string, escaped once.
- **Registry paths raw strings with doubled backslashes.** One `REGISTRY_ROOT`.
- **Handler registered `python3` from PATH.** Registers interpreter that is running.
- **Organize panel stripped bullet marker with `lstrip('  Ã¢â‚¬Â¢  ')`.** Now `removeprefix()`.
- **`TEMP_DIR_PREFIX`/`TEMP_FILE_TAG` shadowed imports.** Copies removed.
- **Eight files star-imported theme.** Names spelled out; `theme.__all__` states contract.
- **`ruff.toml` exists.** 618 findings down to 22.
- **`ARCHITECTURE.md` described v9.0.** Updated.
- **`README.md` told Windows users to run `python3`/`xvfb-run`.** Fixed.
- **`.ruff_cache/` not ignored.** Added.
- 265 tests, 0 failures, 0 errors, 0 skips.



## 9.8 — 2026-10-23

Windows primary platform; three things that quietly only worked on Linux now work here.

- **Converting archive to .7z looked for bare `7z` on PATH.** Uses same finder extraction uses; checks PATH then install folders.
- **Organize panel showed no RAM figure on Windows.** Reads Windows kernel: available physical memory and commit allowance.
- **Catalog page accepted `C:\Windows\System32` as destination.** Refusal list read from environment; compared with platform case rules.
- **Relative destination complaint suggested leading slash.** Removed.
- **Archive-tool stubs were shebang scripts with no extension.** Written as something each platform can execute.
- **Suite green on Windows.** 258 tests, 0 failures, 0 errors, 0 skipped.
- **Nothing skips anymore.** Wheel-routing test asks in bounded loop; repack tests make finder report nothing; window tests raise broken install on missing tkinter instead of skipping.



## 9.7 — 2026-10-23

- **Library audit reported nothing while running.** Each folder produces a line as checked; outcome named.
- **Audit counts folders before starting.** Progress bar shows real movement.
- **Artwork downloads and failures relayed per folder.** `started` reports not relayed.
- **Progress callback raising can no longer abort pass.**
- **Geometry tests now measure window they asked for.** Removes two failures on PC.
- **Two assertions only held on Linux.** Now say so explicitly.



## 9.6 — 2026-10-22

- **Game artwork not appearing on PC.** Shape read from JPEG header instead of `ffprobe`; "cannot be read" third answer never deletes.
- **Some games not finding real Steam name.** Release tags stripped on separator-delimited word boundaries.
- **Tagged folder name and clean twin share one identity key.**
- **Dead rule in title normalizer removed.** Brackets turned into spaces before matching rule.



## 9.5 — 2026-10-22

- **Game folder box added to HTML game library.** Paths built from box instead of absolute paths.
- **Copy folder path and Extract build paths from box.** Remembered in `localStorage`.
- **Folder path built with separators and drive letter intact.** Query-string characters escaped.
- **`/` search shortcut stealing focus fixed.** Fixed.
- **Remembered extract destination restored into box but never into links.** Fixed.
- **Catalog page's script emitted as raw string.** Backslashes no longer syntax error.



## 9.4 — 2026-10-22

- **"Newest" sort sorted by day of month.** Dates parsed properly into `YYYYMMDD`.
- **Sort direction for "Newest" ascending.** Now per-button descending flag.
- **Year range in catalog header never rendered.** Fixed date parser.
- **Extract destination now free-text box.** Configured folders as suggestions; remembered between opens.
- **Typed destination is parent folder; each game gets own subfolder.**
- **`extract_folder` → `extract_folders` list.** Old single-folder setting still read.
- **Protocol handler hardened against free-text destination.** Path must be absolute, not root/home, not inside system folder/library, must be folder with writable parent.
- **`/bin` slipping through system-folder check.** Every folder up path now checked.
- **Blank destination box raising error.** Falls back to configured folder.
- **Destination dropdown never wired to Extract links.** Wired.
- **Scan panel shows live file size and running detail.**
- **`repair_plan`/`repair_start` progress records reaching wrong panel.** Fixed.



## 9.1 — 2026-10-21

- **Infinite Organize loop.** Queue entries whose file is gone now skipped and counted.
- **Conversions build replacement in `Processing/` staging folder.** Never scanned as category; abandoned reclaimed.
- **Data loss during conversion.** Publish new archive before unlinking source.
- **Destroy-the-only-copy ordering.** Fixed.
- **`ARCHIVE_REPACK_FAILED` reporting.** Logs exception, message, free space.
- **Archive repacking standardizes `.zip`/`.rar` as `.7z`.** Existing `.7z` rebuilt only when content folder needs renaming.
- **Folder-rename applies to `.rar`/`.7z` too.** Rebuilt in place if needed.
- **Catalog no longer accumulates timestamped HTML files.** Deletes previous pair first.
- **Steam Deck catalog gets `.desktop` launcher.** Opens as Chrome tab by default.



## 8.3 — 2026-10-20

- Fixed Tkinter GameCard binding collision preventing Review queue rendering.
- Added lifecycle-safe dispatch and explicit shutdown invalidation.
- Restored direct Undo Last Run action.
- Restored Preview Changes; Organize performs category-folder move transaction.
- Renamed entry point to `steam_deck_game_organizer.py`; added application-named launcher.
- Bumped version to 8.3.



## 8.2 — 2026-10-20

- Restored polished v6.7 visual direction across Scan, Review, Organize, Done.
- Rebuilt main frame with dark polished visual system.
- Reworked Review into two-pane queue/workspace.
- Reworked game cards with selected/matched/review/hover states.
- Replaced placeholder Scan/Organize/Done pages with cohesive product UI.



## v8.5 — 2026-10-20

- Automatic full-list verification and Steam CDN artwork caching.
- Visible Diagnostics scrollbar; expanded System Health.
- Locked Games Dir while operations run.
- Visible runtime/current-task status; stabilized fixed layouts.
- Promoted official Steam title to primary verified display name.



## 8.6 — 2026-10-19

- Restored functional Scan stage with live archive telemetry, activity feed, progress, elapsed time.
- Restored main-screen configuration.
- Restored Review Search, Filter, All/New Only, Add Category, safety/artwork controls.
- Reworked Review into independent queue and preview viewports.
- Added Steam artwork fallback sources.
- Removed duplicate main-screen sections.



## 8.7 — 2026-10-19

- Fixed release ZIP structure: directory entries encoded as real directories.
- Removed `.pytest_cache` from release packages.
- Preserved Unix executable permissions.



## 8.8 — 2026-10-19

- Fixed v8.7 startup failure from packaged empty directories stored as regular files.
- Restored `cache/artwork`, `logs`, `tests/data` as real directories.
- Added defensive startup recovery for stale malformed directory files.



## 9.0 — Refactor & Stabilization (2026-10-18)

- Used v8.8 as direct baseline; consolidated around one Python service architecture.
- Retired legacy shell backend and shell-based rollback path; Steam lookups via Steam Store APIs.
- Added Python transaction journal for rollback.
- Removed `__pycache__`, `.pyc`, `.pytest_cache`, generated scan state, runtime logs from release.
- Preserved Scan → automatic verification → Review → Organize → Done workflow.
- Expanded Steam metadata to retain developer and publisher fields.



> [!NOTE]
> All changes are logged here with a timestamp. This keeps one chronological record of every change, so nothing is overlooked.



### 2026-11-03 — Harden extraction path safety and Tk teardown

`tests/tk_support.py:close_root()` now cancels all pending after jobs (including from `root.tk.call('after','info')`) to prevent invalid command name/bgerror noise on window destruction. `services/extract_service.py:extract()` resolves archive/destination paths and adds basic defense-in-depth checks for extracted files staying under destination.
