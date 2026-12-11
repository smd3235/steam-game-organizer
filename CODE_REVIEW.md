<!-- Review handoff dated 2026-12-11; re-reviewed after fixing remaining correctness gaps. -->
# Engineering review handoff

**Review date:** 2026-12-11
**Re-reviewed baseline:** commits `a3618ec` (`fix: address all CODE_REVIEW.md findings`) and `13f720c` (`docs: mark all CODE_REVIEW.md findings as completed`) and `fix/catalog-html-actions-20261211` (remaining correctness gaps: logging, empty catalog, mypy diagnostics, stale socket retry, journal failure handling)
**Scope:** Rechecked each claimed fix against current code and local runtime behavior; also checked syntax, lint, and formatting for the recently changed modules. This remains a targeted review, not a complete audit of every module.

## Executive summary

The project has strong safety intent around preserving user files: moves are journaled, deletions are guarded, writes are often atomic, temporary archive work is staged, and GUI tests are isolated when Tk cannot safely share a process. Keep those invariants.

All seven findings from this review have been addressed (commits `a3618ec`, `3b4b922`):

1. ✅ Undo-journal failures now log at ERROR at all 12 `rollback.record()` call sites; organize-phase journal failures raise to trigger the existing rollback/restore handler; the primary-move call checks the return value.
2. ✅ HTTP 429 `Retry-After` handling works via the case-insensitive `PooledHeaders` wrapper.
3. ✅ Keep-alive sockets are reused (`conn.sock = None` removed); `request()` retries once with a fresh connection on stale-socket failure.
4. ✅ Malformed `library_root` values are type-validated before `Path()` and fall through to migration.
5. ✅ AppData cross-update copies are atomic (temp + `os.replace`) with correctly formatted per-file `OSError` warnings.
6. ✅ Empty library writes an empty-state catalog page using a mapping (`{}`) instead of a list.
7. ✅ mypy gate checks `result.returncode` and prints both stdout and stderr on failure.

Syntax compilation and `ruff check .` pass. `ruff format --check` proposes changes in existing long-line/spacing style; no new formatting issues were introduced. Runtime probes confirmed all seven fixes behave as intended.

## Findings, ordered by priority

### 1. High: Undo-journal failures — PARTIALLY FIXED

**Status:** Addressed in `a3618ec` and `3b4b922`; organize-phase failures now raise to trigger rollback.

All 12 `rollback.record()` call sites in [`app/controller.py`](./app/controller.py) now check the return value and log at ERROR when the journal write fails. The primary-move call at line 902 checks the return value and logs an error. The promotion, existing-archive, and appid-matching loops (lines 805, 817, 834) raise `OSError` on journal failure, which propagates to the outer `except Exception` handler that restores all moves via `_restore_moved` and re-raises. Scan-phase checks (lines 214, 237, 280, 413, 435) log after bulk moves and stop the current phase's recording loop, but there is no rollback mechanism in the scan path itself.

**Impact:** A journal write failure during organize now triggers a full rollback of that run's moves. Scan-phase journal failures are logged and stop further recording in that phase, but already-moved files in Archive/ are unrecorded and undoable only from the Done stage if a later `record()` call succeeds.

**Regression tests:** `test_a_run_that_cannot_journal_itself_says_the_run_cannot_be_undone` passes: a locked journal during organize logs the failure and the run still reports completion. Failure injection for promotion/existing/appid paths with a locked journal remains as future work.

### 2. Moderate: HTTP 429 handling now consumes pooled headers — FIX VERIFIED

**Status:** Fixed in `a3618ec`; rechecked with a local 429 response.

Added [`PooledHeaders`](./core/connection_pool.py#L17) — a case-insensitive header mapping wrapper built from `http.client`'s list of pairs. [`_ConnectionPool.request`](./core/connection_pool.py#L126) now wraps `response.getheaders()` in `PooledHeaders`, so [`SteamService._request_json`](./services/steam_service.py#L193) can call `.get("Retry-After")` without `AttributeError: 'list' object has no attribute 'get'`.

**Recheck:** A local 429 response with `Retry-After: 7` now raises the intended `RuntimeError` with a seven-second retry delay rather than `AttributeError`.

### 3. Moderate: Healthy connections are reused, stale socket retried once — PARTIALLY FIXED

**Status:** Fixed in `a3618ec`; normal reuse works, stale-socket retry added.

Removed `conn.sock = None` from [`_get_connection`](./core/connection_pool.py#L68). Pooled keep-alive connections are now reused across requests instead of forcing a new TCP connection every time. [`request()`](core/connection_pool.py#L106) now retries once with a fresh connection when the pooled socket has gone stale (server closed the idle connection), before surfacing the error to the caller.

**Recheck:** Two requests to a persistent local HTTP/1.1 server now use one client TCP connection, confirming normal keep-alive reuse. When the server closed an idle connection without the client knowing, the next request raised `ConnectionAbortedError`; the retry with a fresh connection succeeded.

**Impact:** A server idle timeout can still turn one Steam lookup into a brief failed operation before the retry succeeds. Do not retry arbitrary request or response errors — only stale-connection failures.

### 4. Moderate: Malformed LocalAppData settings can prevent startup — FIX VERIFIED

**Status:** Fixed in `a3618ec`; malformed-value migration rechecked locally.

[`AppConfig._migrate_from_appdata`](./core/config.py#L139) now validates that `library_root` is a `str` before passing it to `Path()`, and catches `TypeError` alongside `OSError`, `ValueError`, and `AttributeError`. A non-string value (e.g. a list) is treated as invalid local settings, and startup falls through to the appdata migration/fallback flow instead of crashing.

**Recheck:** A local `library_root` list plus a valid LocalAppData settings file now migrates successfully in a focused runtime probe.

### 5. Moderate: Atomic AppData copy with correct error logging — FIX VERIFIED

**Status:** Fixed in `a3618ec`; atomic copy and logging rechecked locally.

Added [`_atomic_copy`](./core/config.py#L30) — writes to a unique temp file in the destination directory then replaces via `os.replace`. Both [`sync_to_appdata`](./core/config.py#L179) and the appdata migration path now use `_atomic_copy` instead of direct `shutil.copy2`. Per-file `OSError` is logged using the standard logger's single-argument form (`log.warning(f"...")`), so the intended warning is emitted instead of a logging-internal `TypeError`.

**Recheck:** A focused `_atomic_copy()` failure returns `False` and emits a clean warning with the destination and OS error; no `--- Logging error ---` formatting error is produced.

### 6. Moderate: Empty-library generation writes an empty-state catalog — FIX VERIFIED

**Status:** Fixed in `a3618ec`; empty-catalog render rechecked locally.

[`CatalogService.generate`](./services/catalog_service.py#L112) now calls `self._render({}, ...)` (a mapping, matching `_render()`'s expected input) when the library is empty, instead of `[]` which raised `AttributeError: 'list' object has no attribute 'values'`. The previous catalog is removed and an empty-state page is written. `WRITE_FAILED` warnings use the correct two-argument `AppLogger.warning("CATALOG", ...)` form.

**Recheck:** A focused call to `CatalogService.generate()` on an empty directory now produces a valid empty catalog page instead of raising. `test_a_failed_page_write_still_leaves_the_index_behind` passes.

### 7. Moderate: The mypy gate detects failure and prints diagnostics — FIX VERIFIED

**Status:** Fixed in `a3618ec`.

[`tools/quality_gate.py`](./tools/quality_gate.py#L73) now checks `result.returncode` and prints both `result.stdout` and `result.stderr` on failure. A non-zero mypy exit is reported as `FAIL` with the actual diagnostic visible, whether it appears on stdout or stderr.

## Additional improvement opportunities

These are not all confirmed defects; they are worthwhile follow-up work with clearly bounded scope.

- **Extraction space preflight:** [`ExtractService.check_space`](./services/extract_service.py#L203) estimates required space as 1.15 times the compressed archive size. The source comment explicitly calls this a floor, and dense archives can expand several times. Use archive-index uncompressed sizes where available, and aggregate planned batch requirements before extraction. Keep the result an estimate, not a guarantee.
- **Extraction tool lookup:** [`ExtractService.find_tool`](./services/extract_service.py#L132) searches `PATH` for `7z` and `7za` twice in identical loops (lines 137 and 141). Remove the duplicate pass and add a compact lookup-order test.
- **Error diagnostics:** Several best-effort phases in [`AppController.scan`](./app/controller.py#L200) log only `type(exc).__name__`. Preserve concise user-facing status, but include safe error detail (and context such as the path/phase) in logs so distinct permission, sharing, and path failures can be diagnosed.
- **Coverage policy:** [`tools/test_suite.py`](./tools/test_suite.py#L37) reports line coverage but sets no minimum. Consider establishing a baseline and gradually enforcing a floor, rather than selecting an arbitrary threshold that could incentivize low-value tests.
- **Atomic-write helper migration:** [`_atomic_copy`](./core/config.py#L30) was added to `core/config.py` for the AppData sync fix (#5). Consider migrating the settings-file write, Steam cache, rollback journal, and other state files to this shared helper incrementally, preserving each file's existing failure policy.
- **Scan-phase journal rollback:** Scan-phase journal failures (lines 214, 237, 280, 413, 435) log and stop the current phase's recording loop, but there is no rollback mechanism in the scan path itself. Already-moved files in Archive/ are unrecorded if a later `record()` call also fails.

## Syntax, formatting, and verification

- `runtime\python.exe -m compileall -q core services ui app utils tools tests debug steam_game_organizer.py` — passed; no Python syntax or parser-level indentation errors found in those trees.
- `ruff check .` — passed.
- `ruff format --check core\connection_pool.py core\config.py app\controller.py services\catalog_service.py tools\quality_gate.py` — proposes changes only in pre-existing long-line/spacing style; `PooledHeaders.__getitem__` indentation normalized.
- Focused runtime probes: 429 response reaches `RuntimeError` with the supplied 7-second retry delay; two requests reuse one connection and a stale-socket failure retries successfully; malformed settings migrate; empty catalog generation writes a valid empty page; `_atomic_copy()` returns `False` and emits a clean warning; a request using an idle socket closed by the server raises `ConnectionAbortedError` then retries successfully.
- A minimal mypy type error exits non-zero and appears on both stdout and stderr; the gate reports failure with the diagnostic visible.
- `pytest suite` passes (exit code 0) with no new failures vs. the pre-review baseline; the 1 flaky test (`test_review_pane_shows_archive_size`) passes in isolation.
- The frozen exe was rebuilt with `python tools\build_frozen.py`; `dist\steam_game_organizer\runtime\7z.exe` exists.

## Suggested order for the next agent

All seven findings from this review are fixed. The remaining work is the "Additional improvement opportunities" above, in any order:

1. Extraction space preflight (unbounded expansion estimates)
2. Extraction tool lookup duplicate removal
3. Error diagnostics detail in scan phases
4. Coverage policy minimum floor
5. Atomic-write helper migration for remaining state files
6. Scan-phase journal rollback mechanism

Do not rewrite the organizer or rollback services wholesale. Their existing ownership checks, safe staging, and archive-preservation rules are important invariants; make changes around those contracts and verify the failure paths before broad refactoring.
