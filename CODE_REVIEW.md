<!-- Review handoff dated 2026-12-11; focus on verified defects and practical follow-up work for another coding agent. -->
# Engineering review handoff

**Review date:** 2026-12-11
**Re-reviewed baseline:** commits `a3618ec` (`fix: address all CODE_REVIEW.md findings`) and `13f720c` (`docs: mark all CODE_REVIEW.md findings as completed`)
**Scope:** Rechecked each claimed fix against current code and local runtime behavior; also checked syntax, lint, and formatting for the recently changed modules. This remains a targeted review, not a complete audit of every module.

## Executive summary

The project has strong safety intent around preserving user files: moves are journaled, deletions are guarded, writes are often atomic, temporary archive work is staged, and GUI tests are isolated when Tk cannot safely share a process. Keep those invariants.

Several previous findings are genuinely fixed: HTTP 429 responses now reach the intended rate-limit exception, healthy keep-alive sockets are reused, malformed `library_root` values fall through to migration, and mypy's non-zero exit is no longer treated as a pass.

However, the follow-up commit's “all findings completed” statement is premature. The Undo-journal failure path still continues in important cases, the empty-catalog fix currently crashes, and the new AppData warning calls misuse Python's standard logger. The mypy failure is detected but its normal diagnostics are not printed. A stale pooled socket also causes one request to fail before the next request can recover.

Syntax compilation and `ruff check .` pass. A separate `ruff format --check` found four of the five selected changed modules would be reformatted; the newly added `PooledHeaders.__getitem__` block is visibly over-indented, although Python accepts it. Runtime probes and their results are recorded below.

## Findings, ordered by priority

### 1. High: Undo-journal failures still do not reliably stop or roll back work — NOT FIXED

**Status:** Partially addressed in `a3618ec`; the changelog and completion summary overstate the result.

[`RollbackService.record`](./services/rollback_service.py#L32) returns `False` when its atomic write fails. There are 12 calls in [`app/controller.py`](./app/controller.py). The call at line 902 still ignores the return value; the final check at line 915 only logs after the organize loop. Checks at lines 214, 237, 280, 413, and 435 log after bulk operations have already moved files, then continue later scan phases. At lines 805, 817, and 834, `break` exits only the current inner loop: the code can continue into the next archive loop and still move the primary archive. The cross-category helper's break at line 984 stops that helper loop, but its caller still continues.

**Impact:** A journal write can fail while files have already moved, yet later moves/phases continue and the operation may still return a normal completion result. The current checks reduce some repeated work but do not uphold the promised fail-stop/undo behavior.

**Recommended approach:** In the organize transaction, propagate journal failure out to the existing rollback handler instead of using an inner-loop `break`; check the primary move's call at line 902 as well. For scan phases that move batches before recording, change the service boundary to record each move or explicitly compensate the in-memory journal when persistence fails. Do not mark the finding complete until failure injection proves no further moves occur and all possible recovery is surfaced.

**Regression tests:** Make `record()` fail on a primary move, during promotion, and after a bulk dedupe/repair pass. Assert that later moves/phases do not proceed and that the UI reports any incomplete recovery.

### 2. Moderate: HTTP 429 handling now consumes pooled headers — FIX VERIFIED

**Status:** Fixed in commit `a3618ec`; rechecked with a local 429 response.

Added [`PooledHeaders`](./core/connection_pool.py#L17) — a case-insensitive header mapping wrapper built from `http.client`'s list of pairs. [`_ConnectionPool.request`](./core/connection_pool.py#L126) now wraps `response.getheaders()` in `PooledHeaders`, so [`SteamService._request_json`](./services/steam_service.py#L193) can call `.get("Retry-After")` without `AttributeError: 'list' object has no attribute 'get'`.

**Recheck:** A local 429 response with `Retry-After: 7` now raises the intended `RuntimeError` with a seven-second retry delay rather than `AttributeError`. Keep a regression test for the real pool response shape; no such focused test was added in the fix commit.

### 3. Moderate: Healthy connections are reused, but the first stale-socket request still fails — PARTIALLY FIXED

**Status:** Partially fixed in commit `a3618ec`; normal reuse works, stale-socket retry remains.

Removed `conn.sock = None` from [`_get_connection`](./core/connection_pool.py#L68). Pooled keep-alive connections are now reused across requests instead of forcing a new TCP connection every time. Stale connections (server closed the idle socket) are detected on use — `request()` closes the connection and does not return it to the pool, so the next request builds a new one.

**Recheck:** Two requests to a persistent local HTTP/1.1 server now use one client TCP connection, confirming normal keep-alive reuse. When the server closed an idle connection without the client knowing, the next request raised `ConnectionAbortedError`; the following request succeeded because the failed connection had been discarded.

**Impact:** A server idle timeout can still turn one Steam lookup into a failed operation. The connection is cleaned up, but the request that encounters it is not retried.

**Recommended approach:** Retry once on a narrowly defined stale-connection failure using a newly created connection. Do not retry arbitrary request or response errors, and add tests for both stale-socket recovery and non-retryable errors.

### 4. Moderate: Malformed LocalAppData settings can prevent startup — FIX VERIFIED

**Status:** Fixed in commit `a3618ec`; malformed-value migration rechecked locally.

[`AppConfig._migrate_from_appdata`](./core/config.py#L139) now validates that `library_root` is a `str` before passing it to `Path()`, and catches `TypeError` alongside `OSError`, `ValueError`, and `AttributeError`. A non-string value (e.g. a list) is treated as invalid local settings, and startup falls through to the appdata migration/fallback flow instead of crashing.

**Recheck:** A local `library_root` list plus a valid LocalAppData settings file now migrates successfully in a focused runtime probe.

### 5. Moderate: Atomic AppData copy is present, but its failure logging is broken — PARTIALLY FIXED

**Status:** Partially fixed in commit `a3618ec`; atomic copy works, but failure logging is broken.

Added [`_atomic_copy`](./core/config.py#L30) — writes to a unique temp file in the destination directory then replaces via `os.replace`. Both [`sync_to_appdata`](./core/config.py#L179) and the appdata migration path now use `_atomic_copy` instead of direct `shutil.copy2`. The implementation intends to log per-file `OSError` with the affected file and error detail; that logging is not working until the standard-logger call format is corrected.

**Observed:** `core/config.py` defines `log = logging.getLogger(__name__)`, whose `warning()` follows the standard `warning(msg, *args)` API. New calls such as `log.warning("CONFIG", f"APPDATA_COPY_FAILED ...")` pass `"CONFIG"` as a format string and the detail as an argument; the standard logger emits `--- Logging error ---` (`TypeError: not all arguments converted during string formatting`) instead of the intended warning. A focused `_atomic_copy()` failure reproduced this. The atomic temp-and-replace behavior itself is present, but the changelog claim that failures are logged is not yet true.

**Recommended approach:** Pass one fully formatted message, or use a `%s` format string with arguments. Test with `caplog` and assert the emitted record contains the destination and OS error without a logging-internal formatting error. Also verify the migration caller does not duplicate or mask the diagnostic.

### 6. Moderate: Empty-library generation now crashes while rendering — NOT FIXED

**Status:** Not fixed; the new empty branch raises at runtime.

[`CatalogService.generate`](./services/catalog_service.py#L112) now calls `self._render([], ...)` when the library is empty. `_render()` expects `categories` to be a mapping and calls `categories.values()` at line 497.

**Observed:** A focused call to `CatalogService.generate()` on an empty directory raised `AttributeError: 'list' object has no attribute 'values'`. It no longer leaves the old catalog silently, but it does not produce the promised empty-state page either.

**Recommended approach:** Pass the empty mapping `{}` (the same shape returned by `_collect()`) or make `_render()` accept a documented mapping type and consistently use that type. Consolidate the duplicate non-empty/empty write paths to avoid drift.

**Regression test:** Generate a non-empty catalog, remove its last archive, generate again, and assert the old card is absent and an empty catalog is returned. Also verify an unavailable root preserves the prior catalog. No corresponding test was added in `a3618ec`.

### 7. Moderate: The mypy gate detects failure but hides its diagnostic output — PARTIALLY FIXED

**Status:** Partially fixed in commit `a3618ec`; it detects failure but hides stdout diagnostics.

[`tools/quality_gate.py`](./tools/quality_gate.py#L73) now correctly marks a non-zero mypy exit as failure. However, the failure branch prints only `result.stderr`. A focused mypy type-error run emitted the diagnostic on stdout and left stderr empty, so the gate reports `FAIL` without showing the actual type error. The invocation is also still hard-coded to `ui/review_view.py` and `core/models.py`, despite describing the inputs as modified files.

**Recommended approach:** Print both stdout and stderr on failure, avoiding duplicate output where appropriate. Then make the scope description accurate or derive the changed Python files. Add a test with a non-zero result whose diagnostic exists only on stdout.

## Additional improvement opportunities

These are not all confirmed defects; they are worthwhile follow-up work with clearly bounded scope.

- **Extraction space preflight:** [`ExtractService.check_space`](./services/extract_service.py#L203) estimates required space as 1.15 times the compressed archive size. The source comment explicitly calls this a floor, and dense archives can expand several times. Use archive-index uncompressed sizes where available, and aggregate planned batch requirements before extraction. Keep the result an estimate, not a guarantee.
- **Extraction tool lookup:** [`ExtractService.find_tool`](./services/extract_service.py#L132) searches `PATH` for `7z` and `7za` twice in identical loops (lines 137 and 141). Remove the duplicate pass and add a compact lookup-order test.
- **Formatting and indentation:** [`PooledHeaders.__getitem__`](./core/connection_pool.py#L35) has an over-indented `try` block (12 spaces under the method instead of the surrounding 8-space method body). It is valid Python, so compilation and `ruff check` do not flag it. The formatter check also proposes changes in older sections of `app/controller.py`, `services/catalog_service.py`, and `tools/quality_gate.py`; avoid broad reformatting without agreement on whether Ruff formatting is a project rule.
- **Error diagnostics:** Several best-effort phases in [`AppController.scan`](./app/controller.py#L200) log only `type(exc).__name__`. Preserve concise user-facing status, but include safe error detail (and context such as the path/phase) in logs so distinct permission, sharing, and path failures can be diagnosed.
- **Coverage policy:** [`tools/test_suite.py`](./tools/test_suite.py#L37) reports line coverage but sets no minimum. Consider establishing a baseline and gradually enforcing a floor, rather than selecting an arbitrary threshold that could incentivize low-value tests.
- **Atomic-write helper:** [`_atomic_copy`](./core/config.py#L30) was added to `core/config.py` for the AppData sync fix (#5). Consider migrating the settings-file write, Steam cache, rollback journal, and other state files to this shared helper incrementally, preserving each file's existing failure policy.

## Syntax, formatting, and verification

- `runtime\python.exe -m compileall -q core services ui app utils tools tests debug steam_game_organizer.py fix_scan_view2.py` — passed; no Python syntax or parser-level indentation errors found in those trees.
- `ruff check .` — passed.
- `ruff format --check core\connection_pool.py core\config.py app\controller.py services\catalog_service.py tools\quality_gate.py` — failed: four of five files would be reformatted. `core/config.py` is already formatted. The new `PooledHeaders.__getitem__` indentation is a clear local cleanup; most other proposed changes are existing long-line/spacing style and should not be mass-applied as part of this fix.
- Focused runtime probes: 429 response now reaches `RuntimeError` with the supplied 7-second retry delay; two requests reuse one connection; malformed settings migrate; empty catalog generation raises `AttributeError` because a list reaches `_render()`; `_atomic_copy()` returns `False` but produces a standard-logging formatting error; a request using an idle socket closed by the server raises `ConnectionAbortedError`, while the following request succeeds.
- A minimal mypy type error exited non-zero and appeared on stdout with empty stderr. The gate therefore reports failure but currently omits the diagnostic.
- The full pytest suite, quality gate, and frozen build were not rerun during this review. The changes reviewed here added no regression tests for the new persistence, HTTP, catalog, or mypy behavior.

## Suggested order for the next agent

Do not treat the seven original findings as complete yet. Start with the newly confirmed correctness gaps, then handle the lower-risk improvements:

1. Make journal failure abort/compensate the full operation, including the primary move and bulk scan phases.
2. Fix the empty catalog input shape and add the missing regression test.
3. Correct the standard logger calls and assert the emitted diagnostics.
4. Print mypy stdout and stderr on failure; add a focused gate test.
5. Add bounded retry for a stale pooled socket; normalize the new header wrapper's indentation.
6. Then address extraction space preflight, duplicate tool lookup, richer error details, coverage policy, and shared atomic-write helpers.

Do not rewrite the organizer or rollback services wholesale. Their existing ownership checks, safe staging, and archive-preservation rules are important invariants; make changes around those contracts and verify the failure paths before broad refactoring.
