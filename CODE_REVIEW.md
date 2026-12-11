<!-- Review handoff dated 2026-12-11; focus on verified defects and practical follow-up work for another coding agent. -->
# Engineering review handoff

**Review date:** 2026-12-11
**Reviewed baseline:** commit `581364a` (`fix(build): stabilize post-build verification`)
**Scope:** Targeted review of persistence and recovery, HTTP/API handling, catalog generation, extraction preflight, and the quality gate. This is a code review, not a complete audit of every module.

## Executive summary

The project has unusually strong safety intent around preserving user files: moves are journaled, deletions are guarded, writes are often atomic, temporary archive work is staged, and GUI tests are isolated when Tk cannot safely share a process. Keep those invariants.

The biggest remaining risks found in this review are at the boundaries between those safeguards and their callers:

1. Some organization moves continue even when writing the Undo journal fails.
2. Steam's HTTP 429 handling is incompatible with the response shape returned by the local connection pool.
3. LocalAppData migration can fail at startup on a malformed path value, and the persistence copy path can fail silently.
4. An empty library can retain and continue displaying an old generated catalog.
5. The quality gate can report a successful type check without checking mypy's exit status.

Four focused local reproductions confirmed the HTTP 429 failure, ineffective connection reuse, malformed-settings startup failure, and stale catalog behavior. Recommendations below distinguish confirmed behavior from improvement ideas.

## Findings, ordered by priority

### 1. High: An Undo-journal write failure does not stop each move path

[`RollbackService.record`](./services/rollback_service.py#L32) returns `False` when its atomic journal write fails. The organize flow calls it after moves at [`app/controller.py`](./app/controller.py#L890) without checking the result; similar unchecked calls occur at lines 214, 236, 278, 410, 431, 686, 799, 809, 824, and 972. There is a final check at [`app/controller.py`](./app/controller.py#L903), but that is reached only after the operation has progressed through its moves.

**Impact:** A failed journal write can leave a moved archive unrecorded while the run continues. A later successful write may repair the journal, but a crash or another write failure before then leaves the user without a reliable Undo for work already performed. Even the final failure is logged after the run, rather than preventing the operation from claiming normal completion.

**Recommended approach:** Treat a failed journal update as an operation failure at the point it occurs. Since the filesystem move may already have happened, attempt to restore that move using the in-memory journal and report clearly if recovery also fails. For stronger crash recovery, consider a write-ahead record with explicit intent/completed states so the destination move is not the first durable fact.

**Regression tests:** Inject a journal replace failure on the first and a later move. Verify that no additional moves proceed, recovery is attempted, and the UI/result cannot report a fully undoable success when it is not.

### 2. Moderate: HTTP 429 handling raises before it can apply `Retry-After`

[`_ConnectionPool.request`](./core/connection_pool.py#L101) builds its response wrapper with `response.getheaders()`, which is a list of header pairs. [`SteamService._request_json`](./services/steam_service.py#L192) treats `response.headers` as a mapping and calls `.get("Retry-After")`.

**Observed:** A local HTTP server returning status 429 and a `Retry-After` header caused `_request_json()` to raise `AttributeError: 'list' object has no attribute 'get'`. The intended rate-limit state and warning are never reached.

**Recommended approach:** Give `PooledResponse` a consistent, case-insensitive header interface (or preserve an `HTTPMessage`/`getheader` accessor) and make the service consume that interface. Keep response status, headers, and body behavior consistent with the HTTP library contract.

**Regression tests:** Use a local test server or a response double matching the real pool's shape. Cover a numeric `Retry-After`, an absent header, and an invalid value; assert that the retry/backoff state is set and no `AttributeError` escapes.

### 3. Moderate: The connection pool discards each reused socket

When taking an idle connection from the pool, [`_get_connection`](./core/connection_pool.py#L31) sets `conn.sock = None` at line 43. This forces `http.client` to establish a new socket on the next request, rather than reusing the keep-alive connection described by the class and module documentation.

**Observed:** Two sequential requests to a local HTTP/1.1 server used two distinct client TCP ports, confirming two connections rather than reuse.

**Impact:** Repeated Steam requests pay connection setup costs and generate avoidable connection churn. That also works against the stated purpose of pooling and increases unnecessary traffic during a scan.

**Recommended approach:** Do not invalidate a healthy socket just to check it. Reuse it and handle stale-connection errors with a bounded reconnect/retry path. If stale pooled connections must be detected proactively, use a check that does not unconditionally discard every connection.

**Regression test:** Have a local HTTP/1.1 server count client connections across multiple requests; verify reuse, and separately verify recovery when the server closes an idle connection.

### 4. Moderate: Malformed LocalAppData settings can prevent startup

[`AppConfig._migrate_from_appdata`](./core/config.py#L110) reads `library_root` and passes it to `Path()` at line 130. The handler catches `OSError`, `ValueError`, and `AttributeError`, but not `TypeError`.

**Observed:** With frozen mode enabled, a local settings file containing `{"library_root": ["invalid"]}`, and a valid LocalAppData settings file, constructing `AppConfig` raised `TypeError` before normal settings loading could recover.

**Impact:** A malformed or hand-edited settings value can prevent the frozen application from launching even though the migration logic is intended to recover from invalid local configuration.

**Recommended approach:** Validate the settings document's shape and the path value's accepted type before constructing `Path`. Treat unsupported values as invalid local settings and continue through the documented migration/fallback flow.

**Regression test:** Exercise `_migrate_from_appdata` with a non-object JSON document, a non-string `library_root`, an invalid JSON file, and a valid LocalAppData fallback. Verify startup succeeds or produces a deliberate, actionable error.

### 5. Moderate: Cross-update configuration sync is non-atomic and silent on failure

[`AppConfig.sync_to_appdata`](./core/config.py#L145) copies each config file directly with `shutil.copy2` and suppresses `OSError` at line 156. The migration path also copies files directly at line 143. This is separate from the atomic write to the project-local `settings.json`.

**Impact:** A locked, full, or unavailable LocalAppData location can leave the cross-update copy stale without telling the user. A partial direct copy can also leave a damaged destination file. Since that copy is intended to preserve setup across bundle replacement, silent failure defeats the persistence guarantee.

**Recommended approach:** Copy to a unique temporary file in the destination directory and replace atomically. Log a warning with the affected file and OS error when persistence fails; decide explicitly whether that failure should block an update or remain non-fatal.

**Regression tests:** Simulate a destination lock/permission error and interruption during copy. Verify the old copy remains intact and the failure is observable.

### 6. Moderate: Empty-library generation leaves the previous catalog in place

[`CatalogService.generate`](./services/catalog_service.py#L112) returns immediately when collection yields no categories at line 125, before `_remove_previous()` and before writing the new catalog.

**Observed:** Generating a catalog for an empty directory returned `[]` and left an existing `Game Library.html` unchanged.

**Impact:** If the user removes or moves the last archive, the old page continues to show stale game cards and actions that point to files no longer present.

**Recommended approach:** Define the intended empty-library UX. Prefer writing a valid empty-state catalog after a successful walk of an existing root. Preserve the old catalog when the root is unavailable or cannot be read; those cases should not be treated as proof that the library is empty.

**Regression test:** Generate a catalog with one archive, remove the archive, generate again, and verify the resulting page represents an empty library. Add a separate case proving an unavailable root does not destroy a previously valid catalog.

### 7. Moderate: The mypy gate does not validate the process exit status

[`tools/quality_gate.py`](./tools/quality_gate.py#L73) runs mypy against only `ui/review_view.py` and `core/models.py`. It then checks a filtered subset of stdout at lines 78-85, but never checks `result.returncode` or stderr. The gate's description says it checks modified source modules, though the invocation is hard-coded.

**Impact:** A mypy invocation failure that produces no matching stdout line can be reported as `PASS`. Changes to other modules are also not type-checked by this step, despite the broader description.

**Recommended approach:** Treat a non-zero mypy exit as failure and include relevant stderr in the report. Either type-check a documented project scope or compute the changed Python modules and pass those explicitly; keep the gate's label accurate.

**Regression tests:** Mock a non-zero mypy result with stderr-only output and verify the quality gate fails. Add a changed module outside the current hard-coded pair and verify the selected type-check scope includes it.

## Additional improvement opportunities

These are not all confirmed defects; they are worthwhile follow-up work with clearly bounded scope.

- **Extraction space preflight:** [`ExtractService.check_space`](./services/extract_service.py#L203) estimates required space as 1.15 times the compressed archive size. The source comment explicitly calls this a floor, and dense archives can expand several times. Use archive-index uncompressed sizes where available, and aggregate planned batch requirements before extraction. Keep the result an estimate, not a guarantee.
- **Extraction tool lookup:** [`ExtractService.find_tool`](./services/extract_service.py#L132) searches `PATH` for `7z` and `7za` twice in identical loops (lines 137 and 141). Remove the duplicate pass and add a compact lookup-order test.
- **Error diagnostics:** Several best-effort phases in [`AppController.scan`](./app/controller.py#L200) log only `type(exc).__name__`. Preserve concise user-facing status, but include safe error detail (and context such as the path/phase) in logs so distinct permission, sharing, and path failures can be diagnosed.
- **Coverage policy:** [`tools/test_suite.py`](./tools/test_suite.py#L37) reports line coverage but sets no minimum. Consider establishing a baseline and gradually enforcing a floor, rather than selecting an arbitrary threshold that could incentivize low-value tests.
- **Atomic-write helper:** Configuration, Steam cache, rollback, and other state files each implement their own persistence variants. After fixing the AppData path, consider a small shared helper for unique temporary files, flush/replace retries, and cleanup. Migrate incrementally and preserve each file's existing failure policy.

## Suggested order for the next agent

1. Fix and test the 429 header contract; it is a bounded change with a direct local reproduction.
2. Fix journal failure handling and add failure-injection tests before changing the organization transaction design.
3. Harden AppData path validation and make cross-update copies atomic and observable.
4. Add the empty-catalog behavior and regression tests.
5. Correct the mypy gate's return-code handling and then tackle the connection-pool reuse issue.
6. Take the smaller cleanup and extraction-space improvements only after confirming expected UX and archive-tool behavior.

Do not rewrite the organizer or rollback services wholesale. Their existing ownership checks, safe staging, and archive-preservation rules are important invariants; make changes around those contracts and verify the failure paths before broad refactoring.
