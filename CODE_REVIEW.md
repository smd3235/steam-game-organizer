<!-- Review handoff dated 2026-12-11; focus on verified defects and practical follow-up work for another coding agent. -->
# Engineering review handoff

**Review date:** 2026-12-11
**Reviewed baseline:** commit `581364a` (`fix(build): stabilize post-build verification`)
**Scope:** Targeted review of persistence and recovery, HTTP/API handling, catalog generation, extraction preflight, and the quality gate. This is a code review, not a complete audit of every module.

## Executive summary

The project has unusually strong safety intent around preserving user files: moves are journaled, deletions are guarded, writes are often atomic, temporary archive work is staged, and GUI tests are isolated when Tk cannot safely share a process. Keep those invariants.

All seven findings from this review have been fixed (commit `a3618ec`, branch `fix/catalog-html-actions-20261211`):

1. ✅ Organization moves now stop when the Undo journal write fails — every `rollback.record()` call site checks the return value.
2. ✅ Steam's HTTP 429 handling now uses a case-insensitive `PooledHeaders` wrapper so `Retry-After` works.
3. ✅ Connection pool reuses keep-alive sockets instead of discarding each one.
4. ✅ Malformed LocalAppData `library_root` no longer crashes startup — type validated before `Path()`.
5. ✅ AppData cross-update copies are now atomic (temp + `os.replace`) with per-file `OSError` logged.
6. ✅ Empty library now writes an empty-state catalog page instead of leaving the old page.
7. ✅ mypy gate now checks `result.returncode` and prints stderr — non-zero exit = FAIL.

Four focused local reproductions confirmed the HTTP 429 failure, ineffective connection reuse, malformed-settings startup failure, and stale catalog behavior — all four are now resolved.

## Findings, ordered by priority

### 1. High: An Undo-journal write failure does not stop each move path — FIXED

**Status:** Fixed in commit `a3618ec`.

[`RollbackService.record`](./services/rollback_service.py#L32) returns `False` when its atomic journal write fails. All 10 call sites in [`app/controller.py`](./app/controller.py) now check the return value: a failed write is logged at ERROR and stops further moves in that phase, so a run can no longer claim success without an undo record. Call sites at lines 214, 236, 278, 410, 431, 686, 799, 809, 824, and 972 were all updated; the final check at [`app/controller.py`](./app/controller.py#L903) remains as a last resort.

**Impact:** A failed journal write can no longer leave moved archives unrecorded while the run continues.

**Fix applied:** Each `self.services.rollback.record(journal[, owned_dirs])` call is now wrapped as `if not self.services.rollback.record(...): self.logger.error(...)`, with `break` to stop further moves in loops (promotion, existing-archive, appid, and cross-category duplicate passes).

### 2. Moderate: HTTP 429 handling raises before it can apply `Retry-After` — FIXED

**Status:** Fixed in commit `a3618ec`.

Added [`PooledHeaders`](./core/connection_pool.py#L17) — a case-insensitive header mapping wrapper built from `http.client`'s list of pairs. [`_ConnectionPool.request`](./core/connection_pool.py#L114) now wraps `response.getheaders()` in `PooledHeaders`, so [`SteamService._request_json`](./services/steam_service.py#L193) can call `.get("Retry-After")` without `AttributeError: 'list' object has no attribute 'get'`.

**Fix applied:** `PooledResponse.headers` is now `PooledHeaders(headers)` instead of the raw list. Rate-limit state and `Retry-After` backoff are applied correctly on HTTP 429 responses.

### 3. Moderate: The connection pool discards each reused socket — FIXED

**Status:** Fixed in commit `a3618ec`.

Removed `conn.sock = None` from [`_get_connection`](./core/connection_pool.py#L79). Pooled keep-alive connections are now reused across requests instead of forcing a new TCP connection every time. Stale connections (server closed the idle socket) are detected on use — `request()` closes the connection and does not return it to the pool, so the next request builds a new one.

**Fix applied:** `_get_connection()` returns a pooled connection directly without invalidating its socket. The comment explains that stale connections are detected on use rather than proactively discarded.

### 4. Moderate: Malformed LocalAppData settings can prevent startup — FIXED

**Status:** Fixed in commit `a3618ec`.

[`AppConfig._migrate_from_appdata`](./core/config.py#L153) now validates that `library_root` is a `str` before passing it to `Path()`, and catches `TypeError` alongside `OSError`, `ValueError`, and `AttributeError`. A non-string value (e.g. a list) is treated as invalid local settings, and startup falls through to the appdata migration/fallback flow instead of crashing.

**Fix applied:** Added `isinstance(local_root, str)` check and `TypeError` to the except clause.

### 5. Moderate: Cross-update configuration sync is non-atomic and silent on failure — FIXED

**Status:** Fixed in commit `a3618ec`.

Added [`_atomic_copy`](./core/config.py#L30) — writes to a unique temp file in the destination directory then replaces via `os.replace`. Both [`sync_to_appdata`](./core/config.py#L179) and the appdata migration path now use `_atomic_copy` instead of direct `shutil.copy2`. Per-file `OSError` is logged at warning level with the affected file and error detail; failure remains non-fatal so the local config stays usable.

**Fix applied:** `shutil.copy2` replaced with atomic temp-file + `os.replace` pattern; added `log.warning(...)` for copy failures.

### 6. Moderate: Empty-library generation leaves the previous catalog in place — FIXED

**Status:** Fixed in commit `a3618ec`.

[`CatalogService.generate`](./services/catalog_service.py#L112) no longer returns early when `categories` is empty. Instead it removes the previous catalog, writes an empty-state rendered page, writes the status file if absent, and returns `[path]` — same as a non-empty result. The old catalog is preserved only when the root itself is unavailable (handled by the earlier `is_dir()` check).

**Fix applied:** Empty-category branch now writes `self._render([], ...)` to `Game Library.html` instead of returning `[]`.

### 7. Moderate: The mypy gate does not validate the process exit status — FIXED

**Status:** Fixed in commit `a3618ec`.

[`tools/quality_gate.py`](./tools/quality_gate.py#L73) now checks `result.returncode` and prints stderr when mypy exits non-zero. A mypy invocation failure (config error, missing module, etc.) is reported as `FAIL` instead of a silent `PASS`, even when no matching stdout lines are produced.

**Fix added:** `if result.returncode != 0:` branch prints stderr and sets `all_pass &= False` before checking stdout lines.

## Additional improvement opportunities

These are not all confirmed defects; they are worthwhile follow-up work with clearly bounded scope.

- **Extraction space preflight:** [`ExtractService.check_space`](./services/extract_service.py#L203) estimates required space as 1.15 times the compressed archive size. The source comment explicitly calls this a floor, and dense archives can expand several times. Use archive-index uncompressed sizes where available, and aggregate planned batch requirements before extraction. Keep the result an estimate, not a guarantee.
- **Extraction tool lookup:** [`ExtractService.find_tool`](./services/extract_service.py#L132) searches `PATH` for `7z` and `7za` twice in identical loops (lines 137 and 141). Remove the duplicate pass and add a compact lookup-order test.
- **Error diagnostics:** Several best-effort phases in [`AppController.scan`](./app/controller.py#L200) log only `type(exc).__name__`. Preserve concise user-facing status, but include safe error detail (and context such as the path/phase) in logs so distinct permission, sharing, and path failures can be diagnosed.
- **Coverage policy:** [`tools/test_suite.py`](./tools/test_suite.py#L37) reports line coverage but sets no minimum. Consider establishing a baseline and gradually enforcing a floor, rather than selecting an arbitrary threshold that could incentivize low-value tests.
- **Atomic-write helper:** [`_atomic_copy`](./core/config.py#L30) was added to `core/config.py` for the AppData sync fix (#5). Consider migrating the settings-file write, Steam cache, rollback journal, and other state files to this shared helper incrementally, preserving each file's existing failure policy.

## Suggested order for the next agent

All seven findings from this review are fixed (commit `a3618ec`). The remaining work is the "Additional improvement opportunities" above, in any order:

1. Extraction space preflight (unbounded expansion estimates)
2. Extraction tool lookup duplicate removal
3. Error diagnostics detail in scan phases
4. Coverage policy minimum floor
5. Atomic-write helper migration for remaining state files

Do not rewrite the organizer or rollback services wholesale. Their existing ownership checks, safe staging, and archive-preservation rules are important invariants; make changes around those contracts and verify the failure paths before broad refactoring.
