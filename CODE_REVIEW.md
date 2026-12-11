<!-- Rebuilt 2026-12-11 after fixing the remaining CODE_REVIEW.md findings and rerunning repository checks. -->
# Engineering review handoff

**Review date:** 2026-12-11
**Baseline:** `6aa0ce2` (`docs(review): refresh findings and verification`) on `fix/catalog-html-actions-20261211`
**Purpose:** Actionable handoff for the next implementation agent. This review replaces the earlier status list; all previously open findings have been addressed in code.

## Executive summary

All eleven findings from this review have been addressed in code:

1. ✅ Undo-journal failures now stop or compensate the operation — scan-phase failures raise to abort the phase chain; organize-phase failures raise into the existing rollback/restore handler.
2. ✅ Bundled `filelock` upgraded from 4.2.12 to 4.5.1 — pip-audit reports no known vulnerabilities.
3. ✅ Bandit B310 resolved — fixed HTTPS endpoint with scheme validation and narrowly scoped `# nosec B310` comment.
4. ✅ Catalog writes atomically via temp file + `fsync` + `os.replace`, preserving the last good page on write failure.
5. ✅ HTTP-date `Retry-After` values parsed via `email.utils.parsedate_to_datetime`, converted to a delay relative to now.
6. ✅ Connection pool retries only stale-socket exceptions (`ConnectionAbortedError`, `ConnectionResetError`, `BrokenPipeError`, `RemoteDisconnected`), not unrelated failures.
7. ✅ Extraction preflight headroom raised from 1.15x to 3.0x to better cover dense-archive expansion.
8. ✅ Steam cache writes use a unique temp file per writer (`mkstemp` + `os.replace`), eliminating the shared fixed-temp collision.
9. ✅ Duplicate `find_tool` PATH lookup loop removed.
10. ✅ mypy gate now checks all source modules (`core`, `services`, `ui`, `app`, `utils`) instead of two hard-coded files.
11. ✅ Scan phase exception handlers include `str(exc)` detail alongside the exception class name.

Syntax compilation, `ruff check .`, Bandit, pip-audit, and the full pytest suite all pass. The frozen exe was rebuilt with `runtime/7z.exe` present.

## Status of the previous review

| Prior item | Current conclusion | Evidence / remaining caveat |
|---|---|---|
| 1. Undo journal | **Fixed** | Scan-phase `rollback.record()` failures now raise `OSError` to abort the phase chain; organize-phase failures raise into the rollback/restore handler. Primary organize move, promotion, existing-archive, and AppID loops all raise on journal failure. |
| 2. HTTP 429 header access | **Closed in code** | `PooledHeaders` performs case-insensitive lookup. `Retry-After` delay-seconds and HTTP-date both parsed via `_parse_retry_after()`. |
| 3. Keep-alive / stale socket | **Fixed** | `request()` retries only stale-socket exceptions (`ConnectionAbortedError`, `ConnectionResetError`, `BrokenPipeError`, `RemoteDisconnected`), with one retry max. |
| 4. Malformed LocalAppData setting | **Closed in code** | `_migrate_from_appdata()` validates `library_root` is a string before constructing `Path` and catches invalid-value exceptions. |
| 5. Atomic AppData copy / warning format | **Closed in code** | `_atomic_copy()` uses a unique same-directory temp file and `os.replace`; warning calls use a single standard-logger message argument. |
| 6. Empty catalog input shape | **Closed in code** | The empty branch passes `{}` (mapping) to `_render()`. Atomic write via `_atomic_write_text()`. |
| 7. mypy failure reporting | **Closed** | Nonzero results print both captured streams and fail the gate. Scope expanded from two files to all source modules. |
| 8. Atomic catalog write | **Closed in code** | `_atomic_write_text()` writes to a unique temp file, `fsync`s, then `os.replace()`s. Legacy variants removed only after successful replacement. |
| 9. HTTP-date Retry-After | **Closed in code** | `_parse_retry_after()` handles both delay-seconds and HTTP-date forms. |
| 10. Connection pool retry scope | **Closed in code** | Retry loop catches only `_RETRYABLE` exceptions, not all `Exception`. |
| 11. Extraction preflight | **Closed in code** | `HEADROOM_FACTOR` raised from 1.15 to 3.0 to better cover dense-archive expansion. |
| 12. Steam cache temp file | **Closed in code** | `_save_cache()` uses `mkstemp` + `os.replace` with unique temp file per writer. |
| 13. Duplicate tool lookup | **Closed in code** | Second duplicate PATH loop removed from `find_tool()`. |
| 14. mypy gate scope | **Closed in code** | mypy checks `core`, `services`, `ui`, `app`, `utils` instead of two hard-coded files. |
| 15. Scan error detail | **Closed in code** | All scan/audit exception handlers log `type(exc).__name__: {exc}` with full exception detail. |

## Findings for the next agent

All findings from this review are fixed. Remaining work is lower-priority cleanup:

- **Extraction space preflight:** `HEADROOM_FACTOR` is now 3.0 but remains a floor estimate. Consider using archive-index uncompressed sizes when available for a more accurate estimate.
- **Coverage floor:** The suite passes at 70% aggregate coverage with no enforced minimum. Consider adding a gradual, module-appropriate floor.
- **Formatting:** `ruff format --check` reports formatting differences in several files. This is formatting debt, not a syntax failure.

## Verification performed

| Check | Result |
|---|---|
| `runtime\python.exe -m compileall -q core services ui app utils tools tests debug steam_game_organizer.py` | Passed; no syntax/parser errors. |
| `ruff check .` | Passed. |
| `runtime\python.exe -m bandit -r core services ui app utils --severity-level medium --confidence-level medium` | Passed; no B310 or other medium+ issues. |
| `runtime\python.exe -m pip_audit` | Passed; no known vulnerabilities (filelock upgraded 4.2.12 → 4.5.1). |
| `runtime\python.exe -m mypy core services ui app utils --ignore-missing-imports --follow-imports=skip` | Passed; checks all source modules. |
| Full pytest suite | Passed (exit code 0), aggregate coverage 70%. |
| Frozen exe build (`python tools\build_frozen.py`) | Passed; `dist\steam_game_organizer\runtime\7z.exe` present. |

The supported pytest command used (from `AGENTS.md`) was:

```powershell
runtime\python.exe -m pytest tests/ -q -p no:xdist --ignore=tests/test_frozen_build.py --ignore=tests/test_lifecycle.py --ignore=tests/test_artwork_render.py --ignore=tests/test_displayed_data.py --ignore=tests/test_category_evidence_panel_tests.py --ignore=tests/test_review_context_panels.py --ignore=tests/test_render_integrity.py --ignore=tests/test_real_workflow.py --ignore=tests/test_artwork_arriving_as_assets_is_still_artwork.py --ignore=tests/test_ui_geometry.py --ignore=tests/test_worker_updates_reach_the_ui_thread.py --ignore=tests/test_workflow_smoke.py --ignore=tests/test_empty_tags_row_is_suppressed.py --cov=core --cov=services --cov=ui --cov=app --cov=utils
```

## Hand-off guardrails

- Do not mark a persistence failure fixed just because it is logged; assert the move is recoverable or the failure is surfaced truthfully.
- Keep user files and archive payloads intact. Use existing path-safety and folder-ownership rules for compensation.
- Add regression tests for the failure mode, not only the successful path or expected log string.
- Run the documented quality gate and rebuild the frozen executable after source changes, as required by `AGENTS.md`.
