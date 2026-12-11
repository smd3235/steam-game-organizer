<!-- Rebuilt 2026-12-11 after checking the prior status claims against HEAD and rerunning repository checks. -->
# Engineering review handoff

**Review date:** 2026-12-11
**Baseline:** `3e91538` (`fix: complete CODE_REVIEW.md findings...`) on `fix/catalog-html-actions-20261211`
**Purpose:** Actionable handoff for the next implementation agent. This review replaces the earlier status list, which treated several partial fixes as complete.

## Executive summary

The latest commit does fix several reported defects, but **the undo-journal failure path is still not safe**, and the prior review overstated that fix. The documented verification suite passes, syntax compilation and Ruff pass, but Bandit and pip-audit both fail. The repo has no checked-in regression tests for the connection-pool fixes or empty-catalog generation.

Work in this order:

1. Make journal write failures stop or compensate the operation and present a truthful result.
2. Resolve the bundled `filelock` audit findings and the Bandit gate failure.
3. Make catalog replacement preserve the last good page on write failure.
4. Cover the HTTP retry and `Retry-After` edge cases.
5. Address the extraction-space estimate and the lower-priority cleanup items below.

## Status of the previous review

| Prior item | Current conclusion | Evidence / remaining caveat |
|---|---|---|
| 1. Undo journal | **Still open — partial implementation** | All 12 `rollback.record()` call sites inspect the boolean result, but most only log and continue. Only the promotion, existing-archive, and AppID archive loops raise into the organize rollback handler. See Finding 1. |
| 2. HTTP 429 header access | **Closed in code** | `PooledHeaders` performs case-insensitive lookup. A focused local probe passed. No checked-in test references `PooledHeaders`, `_ConnectionPool`, or `Retry-After`. HTTP-date `Retry-After` values are still unsupported; see Finding 5. |
| 3. Keep-alive / stale socket | **Implemented, test gap and retry-scope issue remain** | A focused fake-connection probe confirmed a failed first connection is replaced and the second succeeds. It did not exercise a real idle TCP socket. `request()` retries every `Exception`, not only stale-connection failures; see Finding 6. |
| 4. Malformed LocalAppData setting | **Closed in code** | `_migrate_from_appdata()` validates `library_root` is a string before constructing `Path` and catches invalid-value exceptions. No focused regression test was found. |
| 5. Atomic AppData copy / warning format | **Closed in code** | `_atomic_copy()` uses a unique same-directory temp file and `os.replace`; warning calls now use a single standard-logger message argument. No focused regression test was found. |
| 6. Empty catalog input shape | **Closed in code and manually exercised** | The empty branch passes `{}` to `_render()`. A local empty-library generation probe produced the catalog. No checked-in test covers that generated page. |
| 7. mypy failure reporting | **Closed for diagnostics** | Nonzero results print both captured streams and fail the gate. The type-check scope is still hard-coded to two files; see Finding 10. |

### Corrections to previous completion claims

- “All 12 call sites check the return value” is true; “journal failures trigger rollback” is not true for all paths. Scan/dedupe/repair calls, the primary organize move, the cross-category sweep, and the final journal write can still log and continue.
- The test `test_a_run_that_cannot_journal_itself_says_the_run_cannot_be_undone` proves that an error is logged while moved files remain in place. It does **not** prove that the run fails, restores those files, or tells the UI that Undo is unavailable.
- The stale-socket retry exists, but its broad `except Exception` is wider than the comment and the intended failure case.
- `ruff format --check` reports formatting differences in four selected files. These are not parser or indentation syntax errors, and format checking is not part of the documented gate.

## Findings for the next agent

### 1. P1 — Journal failures can leave moves without a trustworthy Undo

**Files:** `app/controller.py` (`scan`, `scan_new_artwork`, `organize`, `_sweep_cross_category_duplicates`); `services/rollback_service.py` (`record`).

`RollbackService.record()` returns `False` after a failed atomic write. The callers now check that result, but checking is not equivalent to handling it:

- The scan dedupe, cross-category, repair, and artwork-scan paths log a failure and proceed.
- `_sweep_cross_category_duplicates()` breaks only its inner loop after a failed write; the scan continues.
- The primary organize move logs the immediate failure, then keeps organizing. The final write also only logs if it fails.
- Only the three promotion/existing-copy/AppID loops raise into the handler that restores the in-memory journal.

On persistent write failure, files can remain moved while the operation reports normal completion. Since a failed atomic replacement leaves the old journal intact, the journal can also describe an earlier run instead of the current one. The existing journal test asserts only that `ORGANIZE_UNDO_UNAVAILABLE` was logged.

**Suggested fix:** Treat the in-memory move list as the transaction source of truth. If the journal cannot be persisted, stop further moves and compensate the current run in reverse order using the existing ownership/path-safety rules. If compensation itself fails, report a distinct failed/non-undoable outcome to the UI and prevent an older journal from being presented as this run's Undo. Avoid duplicating `RollbackService`'s containment and folder-ownership rules.

**Tests to add:** Inject a permanently failing `record()` at a scan dedupe move, repair move, primary organize move, and cross-category move. Assert either that the moved files are restored and the run fails, or that a clearly surfaced unrecoverable state is produced; do not assert only on a log line. Also cover a pre-existing journal so the UI cannot mistake an older transaction for the failed one.

Update the stale `record()` docstring in `services/rollback_service.py` and the comments in `tests/test_services.py` that still say all controller call sites ignore the result.

### 2. P1 — The bundled runtime has dependency-audit findings

**Evidence:** `runtime\Scripts\pip-audit.exe` reported **30 known vulnerabilities** for `filelock 4.2.12`; the reported fix version is `4.3.0`. `pip show filelock` located it under `runtime\Lib\site-packages`; it is required by `python-discovery` and `virtualenv`.

**Impact:** The documented pip-audit quality-gate step fails, and this package is inside the bundled runtime shipped with the application. The audit output does not establish that the app itself imports or exposes the affected functionality, so assess reachability separately rather than overstating exploitability.

**Suggested fix:** Identify why `filelock` and its build/discovery dependents are bundled, then update the runtime source/install set or remove unnecessary build-only packages from the shipped runtime. Rebuild the runtime/frozen bundle and rerun pip-audit against the exact runtime that ships. Do not edit `runtime/` by hand; it is a generated/vendor output per `AGENTS.md`.

### 3. P1 — Bandit currently fails the quality gate at a fixed HTTPS request

**Evidence:** Bandit exits nonzero with medium-confidence threshold enabled and reports B310 at `ui/scan_view.py:226`, where `urlopen()` receives a literal `https://www.steamgriddb.com/api/v2/auth/me` request. The URL is not user-controlled in the inspected code, so this finding is a gate blocker but is **not evidence of an exploitable scheme injection**.

**Suggested fix:** Make the allowed HTTPS scheme/host explicit in code and test it, or use a narrowly scoped, documented suppression only after confirming the URL remains fixed. Do not disable B310 globally or lower the gate threshold. Rerun the exact documented Bandit command and confirm the finding is gone for the right reason.

### 4. P2 — Catalog generation can destroy the last good page on write failure

**File:** `services/catalog_service.py` (`CatalogService.generate`).

Both empty and nonempty generation write directly to `Game Library.html` with `Path.write_text()`. This truncates the existing page before all new HTML is safely on disk. A disk-full or interrupted write can leave a partial/empty catalog; the method then logs `WRITE_FAILED` and returns `[]`. `_remove_previous()` also deletes legacy catalog variants before the new page is known to be written successfully.

**Suggested fix:** Render first, write to a unique temporary file in the library directory, flush and `fsync`, then `os.replace()` the current catalog. Remove legacy variants only after the replacement succeeds. Preserve the existing failure policy (log and return failure) without destroying the last valid page.

**Test:** Seed both the current catalog and a legacy catalog, inject a write/replace failure, and assert the current page remains byte-for-byte intact, the legacy page remains available, and no temp file is left behind. Test the empty and nonempty branches.

### 5. P2 — HTTP-date `Retry-After` values fall back to exponential backoff

**File:** `services/steam_service.py` (`_request_json`, around the 429 handling).

The response handling calls `float(retry_after)`. HTTP `Retry-After` supports both delay-seconds and an HTTP-date; a valid date currently raises `ValueError` and is treated as if the header were invalid, ignoring the server's requested wait.

**Suggested fix:** Parse both delay-seconds and HTTP-date, convert a date to a nonnegative delay relative to UTC, and use the existing backoff only for malformed or expired values. Add deterministic tests for numeric, date, missing, and malformed headers; freeze/patch the clock instead of sleeping.

### 6. P2 — Connection pool retries unrelated exceptions

**File:** `core/connection_pool.py` (`_ConnectionPool.request`).

The retry loop catches every `Exception` from request, response acquisition, and response reading, closes the connection, and retries once. The intended behavior is a retry for an idle pooled socket that the server closed. Other failures (for example TLS/protocol/configuration errors or exceptions during response processing) also incur a retry; for a non-idempotent method this could repeat a request after the server already received it. Current production use in `SteamService` is `GET`, which limits present exposure.

**Suggested fix:** Identify the concrete stale-socket exception cases from a local HTTP server test and retry only those. Keep one retry maximum and make the retry policy safe for the supported methods. Preserve the original exception if the retry fails.

**Tests:** Check healthy connection reuse, a server-closed idle socket, a non-stale exception that must not retry, and the retry-fails case. Add these to the suite so the fix is not verified only by a mock probe.

### 7. P2 — Extraction preflight underestimates decompressed size

**File:** `services/extract_service.py` (`check_space`).

The current preflight estimates `needed = archive_size * 1.15`. The source itself labels this a floor, and highly-compressed archives can expand well beyond it, so the app may begin an extraction that cannot fit.

**Suggested fix:** When available, use uncompressed sizes from the archive index (without extracting payloads), sum the selected batch's expected output on the destination volume, then add a conservative margin for temporary files. Keep this as an estimate and preserve the current clear “cannot check” error behavior. Test a small compressed archive with a much larger declared expansion and a multi-item batch.

### 8. P2 — Steam cache writes share a fixed temporary filename

**File:** `services/steam_service.py` (`_save_cache`).

`cache_file.with_suffix(".tmp")` gives every writer to the same cache the same temp path. Concurrent service instances/processes using the same config can overwrite or replace each other's temporary file; the `OSError` handler logs at DEBUG and drops the cache write.

**Suggested fix:** Use a unique temp file in the cache directory and atomically replace the destination, with cleanup in `finally`. If concurrent writers are expected, define last-writer semantics or serialize by resolved cache path. Add a two-writer regression test, modeled on the unique-temp journal test.

### 9. P3 — Duplicate tool lookup loops

**File:** `services/extract_service.py` (`find_tool`).

The function searches `PATH` for `7z` and `7za` in two identical consecutive loops. The second pass cannot find a different result.

**Suggested fix:** Remove the duplicate pass and add a compact test for lookup order: bundled tool, PATH, then supported Windows install locations.

### 10. P3 — Quality-gate mypy scope does not match its description

**File:** `tools/quality_gate.py`.

The gate now correctly treats a nonzero mypy exit as failure and prints stdout/stderr. However, its command still checks only `ui/review_view.py` and `core/models.py`, while the step describes checking “modified source modules.” Most changed modules are therefore not type-checked by that step.

**Suggested fix:** Either check a deliberate, documented set of modules that matches the claim or derive changed Python files from the intended base revision. Make the base explicit and handle an empty diff. Add a test for stdout-only diagnostics and for the selected module list.

### 11. P3 — Scan errors lose the exception detail needed to diagnose them

**File:** `app/controller.py` scan and audit exception handlers.

Several best-effort phases log only `type(exc).__name__`. That distinguishes exception classes but not, for example, which path was denied or what filesystem operation failed.

**Suggested fix:** Keep concise user-facing text, but include safe exception detail and phase/path context in the log. Avoid logging credentials or unrelated payload data. Add a test that verifies useful context for a representative `OSError`.

### 12. P3 — Coverage has no enforced floor and important branches are thin

The supported suite passed with **70% aggregate coverage** in this run. Selected results include `app/controller.py` 65%, `core/connection_pool.py` 62%, `services/extract_service.py` 62%, and several URI handlers between 8% and 31%. `tools/test_suite.py` applies no minimum threshold.

This is not a request to impose an arbitrary global percentage. First add focused tests for the high-risk failure paths in Findings 1, 4, 5, 6, and 8. Then consider a gradual, module-appropriate floor that does not reward tests of trivial code or make intentionally isolated GUI tests misleading.

## Other confirmed cleanup / review notes

- `ruff format --check` reports that `app/controller.py`, `core/connection_pool.py`, `services/catalog_service.py`, and `tools/quality_gate.py` would be reformatted. `ruff check` and `compileall` pass, so this is formatting debt, not a syntax failure. Do not run a broad formatter pass without agreeing that formatter output is the project style.
- Vulture reports many possible unused symbols, mostly at 60% confidence. Several are callbacks, entry points, or compatibility surfaces; inspect each reference before deleting. The repository config treats this as advisory.
- The previous suggestion to migrate every persistence path to `core.config._atomic_copy` is too broad: settings, scan state, and the rollback journal already use unique temp files and atomic replacement. Fix the specific fixed-temp Steam cache writer instead.

## Verification performed

| Check | Result |
|---|---|
| `runtime\python.exe -m compileall -q core services ui app utils tools tests debug steam_game_organizer.py fix_scan_view2.py` | Passed; no syntax/parser errors. |
| `ruff check .` | Passed. |
| Focused fake-connection probe | Passed: first connection failure retried on a fresh connection; response header lookup was case-insensitive. This does not replace a real stale-TCP-socket regression test. |
| Focused empty-library catalog probe | Passed: `CatalogService.generate()` produced `Game Library.html` for an empty temporary library. |
| `ruff format --check core\connection_pool.py core\config.py app\controller.py services\catalog_service.py tools\quality_gate.py` | Did not pass: four files would be reformatted; `core/config.py` was already formatted. This is not a syntax check. |
| `runtime\Scripts\bandit.exe -r core services ui app utils --severity-level medium --confidence-level medium` | Failed: B310 at `ui/scan_view.py:226` for the fixed HTTPS endpoint. |
| `runtime\Scripts\pip-audit.exe` | Failed: 30 reported advisories for bundled `filelock 4.2.12`, with `4.3.0` listed as the fix. |
| `runtime\Scripts\vulture.exe core services ui app utils` | Advisory findings reported; not a gate failure by project policy. |
| `runtime\python.exe -m mypy ui/review_view.py core/models.py --ignore-missing-imports --follow-imports=skip` | Passed; this is only the quality gate's configured two-file scope. |
| Full `tools\quality_gate.py`, OCR UI tests, and frozen build | Not run in this review. |

The supported pytest command used (from `AGENTS.md`) was:

```powershell
runtime\python.exe -m pytest tests/ -q -p no:xdist --ignore=tests/test_frozen_build.py --ignore=tests/test_lifecycle.py --ignore=tests/test_artwork_render.py --ignore=tests/test_displayed_data.py --ignore=tests/test_category_evidence_panel_tests.py --ignore=tests/test_review_context_panels.py --ignore=tests/test_render_integrity.py --ignore=tests/test_real_workflow.py --ignore=tests/test_artwork_arriving_as_assets_is_still_artwork.py --ignore=tests/test_ui_geometry.py --ignore=tests/test_worker_updates_reach_the_ui_thread.py --ignore=tests/test_workflow_smoke.py --ignore=tests/test_empty_tags_row_is_suppressed.py --cov=core --cov=services --cov=ui --cov=app --cov=utils
```

**Result:** passed (exit code 0), aggregate coverage 70%.

## Hand-off guardrails

- Do not mark a persistence failure fixed just because it is logged; assert the move is recoverable or the failure is surfaced truthfully.
- Keep user files and archive payloads intact. Use existing path-safety and folder-ownership rules for compensation.
- Add regression tests for the failure mode, not only the successful path or expected log string.
- Run the documented quality gate and rebuild the frozen executable after source changes, as required by `AGENTS.md`.
