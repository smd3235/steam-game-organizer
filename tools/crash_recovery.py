"""Crash recovery tool: scans for interrupted operations and cleans up leftover
temp files, partial extractions, and orphaned rollback journals.

After a crash or power loss, this brings the library back to a consistent state.

Usage:
    python tools/crash_recovery.py <library_dir>

2026-12-03: Ported from Rust `src/tools/crash_recovery.rs`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class RecoveryActionType(str, Enum):
    """Type of recovery action taken."""
    DeletedTempFile = "DeletedTempFile"
    DeletedPartialExtraction = "DeletedPartialExtraction"
    DeletedOrphanedJournal = "DeletedOrphanedJournal"
    DeletedStaleLock = "DeletedStaleLock"
    VerifiedIntact = "VerifiedIntact"


@dataclass
class RecoveryAction:
    """A single recovery action taken."""
    action_type: RecoveryActionType
    path: Path
    description: str


@dataclass
class RecoveryReport:
    """Result of the crash recovery scan."""
    actions: list[RecoveryAction] = field(default_factory=list)
    space_reclaimed_bytes: int = 0
    issues_found: int = 0
    issues_fixed: int = 0


# File patterns that indicate incomplete/crashed operations.
TEMP_EXTENSIONS = (".tmp", ".temp", ".partial", ".part")
JOURNAL_EXTENSIONS = (".journal", ".rollback")
LOCK_EXTENSIONS = (".lock", ".lck")


def recover(library_dir: Path | str) -> RecoveryReport:
    """Scan for interrupted operations and clean up.

    Walks the library directory tree, finds files with temp/journal/lock
    extensions left behind by crashed operations, and removes them.

    Skips hidden directories (names starting with '.') and the Steam
    'steamapps' directory, matching the Rust implementation.
    """
    library_path = Path(library_dir)
    if not library_path.exists():
        raise FileNotFoundError(f"Library directory does not exist: {library_path}")

    actions: list[RecoveryAction] = []
    space_reclaimed_bytes = 0
    issues_found = 0
    issues_fixed = 0

    for root, dirs, files in os.walk(library_path):
        # Skip hidden directories (names starting with '.') and steamapps,
        # matching the Rust walkdir filter_entry logic.
        dirs[:] = [
            d for d in dirs
            if not d.startswith(".") and d != "steamapps"
        ]

        for filename in files:
            path = Path(root) / filename

            try:
                metadata = path.stat()
                file_size = metadata.st_size
            except OSError:
                continue

            lower_name = filename.lower()

            # Check for temp files
            if lower_name.endswith(TEMP_EXTENSIONS):
                issues_found += 1
                try:
                    path.unlink()
                    space_reclaimed_bytes += file_size
                    issues_fixed += 1
                    actions.append(RecoveryAction(
                        action_type=RecoveryActionType.DeletedTempFile,
                        path=path,
                        description=(
                            f"Deleted temp file ({file_size} bytes) from crashed operation"
                        ),
                    ))
                except OSError as exc:
                    actions.append(RecoveryAction(
                        action_type=RecoveryActionType.VerifiedIntact,
                        path=path,
                        description=f"Could not delete temp file: {exc}",
                    ))
            # Check for journal/rollback files
            elif lower_name.endswith(JOURNAL_EXTENSIONS):
                issues_found += 1
                try:
                    path.unlink()
                    space_reclaimed_bytes += file_size
                    issues_fixed += 1
                    actions.append(RecoveryAction(
                        action_type=RecoveryActionType.DeletedOrphanedJournal,
                        path=path,
                        description=f"Deleted orphaned journal ({file_size} bytes)",
                    ))
                except OSError as exc:
                    actions.append(RecoveryAction(
                        action_type=RecoveryActionType.VerifiedIntact,
                        path=path,
                        description=f"Could not delete journal: {exc}",
                    ))
            # Check for lock files
            elif lower_name.endswith(LOCK_EXTENSIONS):
                issues_found += 1
                try:
                    path.unlink()
                    space_reclaimed_bytes += file_size
                    issues_fixed += 1
                    actions.append(RecoveryAction(
                        action_type=RecoveryActionType.DeletedStaleLock,
                        path=path,
                        description=f"Deleted stale lock file ({file_size} bytes)",
                    ))
                except OSError as exc:
                    actions.append(RecoveryAction(
                        action_type=RecoveryActionType.VerifiedIntact,
                        path=path,
                        description=f"Could not delete lock file: {exc}",
                    ))

    return RecoveryReport(
        actions=actions,
        space_reclaimed_bytes=space_reclaimed_bytes,
        issues_found=issues_found,
        issues_fixed=issues_fixed,
    )


def main() -> None:
    """CLI entry point for crash recovery."""
    import sys

    if len(sys.argv) < 2:
        print("Usage: python tools/crash_recovery.py <library_dir>")
        sys.exit(1)

    library_dir = Path(sys.argv[1])
    try:
        report = recover(library_dir)
    except FileNotFoundError as exc:
        print(str(exc))
        sys.exit(1)

    print(f"Issues found: {report.issues_found}")
    print(f"Issues fixed: {report.issues_fixed}")
    print(f"Space reclaimed: {report.space_reclaimed_bytes} bytes")
    for action in report.actions:
        print(f"  [{action.action_type}] {action.description}")


if __name__ == "__main__":
    main()
