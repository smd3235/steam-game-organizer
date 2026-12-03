"""Duplicate detector tool: finds duplicate archives across library folders.
Compares archives by normalized name (strips release groups, edition words,
subtitles) and file size to catch the same game downloaded twice under
different filenames.

Usage:
    python tools/duplicate_detector.py <library_dir>

2026-12-03: Ported from Rust `src/tools/duplicate_detector.rs`.
Uses the project's existing `utils.filename_utils.normalize_name` for
consistent normalization with the scan pipeline.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.filename_utils import normalize_name  # noqa: E402

ARCHIVE_EXTENSIONS = (".zip", ".rar", ".7z")


@dataclass
class DuplicateGroup:
    """A detected duplicate group: same game, multiple files."""
    normalized_name: str
    files: list[Path] = field(default_factory=list)
    total_size_bytes: int = 0


def find_duplicates(library_dir: Path | str) -> list[DuplicateGroup]:
    """Scan a directory tree for duplicate archives.

    Groups archives by (normalized_name, file_size); returns groups with >1 file.
    Sorted by total size descending (largest duplicates first).
    """
    library_path = Path(library_dir)
    if not library_path.exists():
        raise FileNotFoundError(f"Library directory does not exist: {library_path}")

    # Map: (normalized_name, size) -> list of file paths
    groups: dict[tuple[str, int], list[Path]] = {}

    for root, dirs, files in os.walk(library_path):
        # Skip hidden directories and steamapps
        dirs[:] = [
            d for d in dirs
            if not d.startswith(".") and d != "steamapps"
        ]

        for filename in files:
            path = Path(root) / filename

            if path.suffix.lower() not in ARCHIVE_EXTENSIONS:
                continue

            try:
                size = path.stat().st_size
            except OSError:
                continue

            normalized = normalize_name(filename).lower()
            key = (normalized, size)
            groups.setdefault(key, []).append(path)

    # Filter to only groups with >1 file (actual duplicates)
    duplicates: list[DuplicateGroup] = []
    for (normalized_name, _), files in groups.items():
        if len(files) > 1:
            total_size = sum(
                f.stat().st_size for f in files
                if f.exists()
            )
            duplicates.append(DuplicateGroup(
                normalized_name=normalized_name,
                files=sorted(files),
                total_size_bytes=total_size,
            ))

    # Sort by total size descending (largest duplicates first)
    duplicates.sort(key=lambda g: g.total_size_bytes, reverse=True)

    return duplicates


def main() -> None:
    """CLI entry point."""
    if len(sys.argv) < 2:
        print("Usage: python tools/duplicate_detector.py <library_dir>")
        sys.exit(1)

    library_dir = Path(sys.argv[1])
    try:
        duplicates = find_duplicates(library_dir)
    except FileNotFoundError as exc:
        print(str(exc))
        sys.exit(1)

    if not duplicates:
        print("No duplicate archives found.")
        return

    print(f"Found {len(duplicates)} duplicate group(s):")
    for group in duplicates:
        print(f"\n  [{group.normalized_name}] {len(group.files)} files, {group.total_size_bytes:,} bytes total")
        for f in group.files:
            print(f"    - {f}")


if __name__ == "__main__":
    main()
