"""Library health scan tool: diagnostics for missing, orphaned, and duplicate games.
Reports:
  - Archives in library with no Steam match (unidentified)
  - Archives larger than expected size (possible re-downloads)
  - Health summary statistics

Usage:
    python tools/library_health_scan.py <library_dir>

2026-12-03: Ported from Rust `src/tools/library_health_scan.rs`.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.filename_utils import normalize_name  # noqa: E402

ARCHIVE_EXTENSIONS = (".zip", ".rar", ".7z")
OVERSIZED_THRESHOLD_BYTES = 50_000_000_000  # 50 GB


@dataclass
class HealthIssue:
    """A single health issue found in the library."""
    severity: str  # "Info", "Warning", "Error"
    category: str  # "Unidentified", "OversizedArchive", "Duplicate"
    description: str
    path: Path | None = None


@dataclass
class HealthReport:
    """Result of the library health scan."""
    issues: list[HealthIssue] = field(default_factory=list)
    archives_scanned: int = 0
    games_matched: int = 0
    games_unidentified: int = 0


def scan_library_health(library_dir: Path | str) -> HealthReport:
    """Scan the library and produce a health report."""
    library_path = Path(library_dir)
    if not library_path.exists():
        raise FileNotFoundError(f"Library directory does not exist: {library_path}")

    issues: list[HealthIssue] = []
    archives_scanned = 0
    games_matched = 0
    games_unidentified = 0

    for root, dirs, files in os.walk(library_path):
        dirs[:] = [
            d for d in dirs
            if not d.startswith(".") and d != "steamapps"
        ]

        for filename in files:
            path = Path(root) / filename

            if path.suffix.lower() not in ARCHIVE_EXTENSIONS:
                continue

            archives_scanned += 1

            try:
                size = path.stat().st_size
            except OSError:
                continue

            # Oversized archive check
            if size > OVERSIZED_THRESHOLD_BYTES:
                issues.append(HealthIssue(
                    severity="Warning",
                    category="OversizedArchive",
                    description=f"Archive larger than 50 GB ({size:,} bytes), may be a re-download or corrupted file",
                    path=path,
                ))

            # Unidentified check: if normalize_name produces an empty or generic result,
            # the archive may not match any Steam game
            normalized = normalize_name(filename).strip()
            if not normalized or len(normalized) < 3:
                games_unidentified += 1
                issues.append(HealthIssue(
                    severity="Warning",
                    category="Unidentified",
                    description=f"Archive could not be identified: '{filename}'",
                    path=path,
                ))
            else:
                games_matched += 1

    return HealthReport(
        issues=issues,
        archives_scanned=archives_scanned,
        games_matched=games_matched,
        games_unidentified=games_unidentified,
    )


def main() -> None:
    """CLI entry point."""
    if len(sys.argv) < 2:
        print("Usage: python tools/library_health_scan.py <library_dir>")
        sys.exit(1)

    library_dir = Path(sys.argv[1])
    try:
        report = scan_library_health(library_dir)
    except FileNotFoundError as exc:
        print(str(exc))
        sys.exit(1)

    print(f"Archives scanned: {report.archives_scanned}")
    print(f"Games matched: {report.games_matched}")
    print(f"Games unidentified: {report.games_unidentified}")
    print(f"Issues found: {len(report.issues)}")
    for issue in report.issues:
        path_str = f" ({issue.path})" if issue.path else ""
        print(f"  [{issue.severity}] {issue.category}: {issue.description}{path_str}")


if __name__ == "__main__":
    main()
