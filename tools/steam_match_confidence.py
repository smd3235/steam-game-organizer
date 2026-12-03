"""Steam match confidence analyzer: scans all archives and reports match
confidence distribution. Flags low-confidence matches for manual review
before they get organized into the wrong category.

Usage:
    python tools/steam_match_confidence.py <library_dir>

2026-12-03: Ported from Rust `src/tools/steam_match_confidence.rs`.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.filename_utils import normalize_name  # noqa: E402

ARCHIVE_EXTENSIONS = (".zip", ".rar", ".7z")

# AppID pattern: 5-10 digit number in filename
APPID_RE = re.compile(r"\b(\d{5,10})\b")


@dataclass
class MatchConfidenceEntry:
    """A single archive's match confidence result."""
    archive_name: str
    steam_appid: str | None
    confidence: str  # "High", "Medium", "Low", "None"
    steam_name: str | None
    normalized_name: str


@dataclass
class ConfidenceReport:
    """Result of the confidence analysis."""
    entries: list[MatchConfidenceEntry] = field(default_factory=list)
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    none_count: int = 0

    @property
    def total(self) -> int:
        return self.high_count + self.medium_count + self.low_count + self.none_count


def analyze_confidence(library_dir: Path | str) -> ConfidenceReport:
    """Scan archives and categorize Steam match confidence by filename quality."""
    library_path = Path(library_dir)
    if not library_path.exists():
        raise FileNotFoundError(f"Library directory does not exist: {library_path}")

    entries: list[MatchConfidenceEntry] = []
    high = medium = low = none = 0

    for root, dirs, files in os.walk(library_path):
        dirs[:] = [
            d for d in dirs
            if not d.startswith(".") and d != "steamapps"
        ]

        for filename in files:
            path = Path(root) / filename

            if path.suffix.lower() not in ARCHIVE_EXTENSIONS:
                continue

            normalized = normalize_name(filename).strip()
            appid_match = APPID_RE.search(filename)

            steam_appid = appid_match.group(1) if appid_match else None

            if steam_appid:
                confidence = "High"
                high += 1
            elif normalized and len(normalized) >= 3:
                confidence = "Medium"
                medium += 1
            elif normalized:
                confidence = "Low"
                low += 1
            else:
                confidence = "None"
                none += 1

            entries.append(MatchConfidenceEntry(
                archive_name=filename,
                steam_appid=steam_appid,
                confidence=confidence,
                steam_name=None,
                normalized_name=normalized,
            ))

    return ConfidenceReport(
        entries=entries,
        high_count=high,
        medium_count=medium,
        low_count=low,
        none_count=none,
    )


def main() -> None:
    """CLI entry point."""
    if len(sys.argv) < 2:
        print("Usage: python tools/steam_match_confidence.py <library_dir>")
        sys.exit(1)

    library_dir = Path(sys.argv[1])
    try:
        report = analyze_confidence(library_dir)
    except FileNotFoundError as exc:
        print(str(exc))
        sys.exit(1)

    print("Steam Match Confidence Report")
    print(f"  Total archives: {report.total}")
    print(f"  High confidence (AppID in filename): {report.high_count}")
    print(f"  Medium confidence (identified name): {report.medium_count}")
    print(f"  Low confidence (weak match): {report.low_count}")
    print(f"  None (no match): {report.none_count}")

    low_or_none = [e for e in report.entries if e.confidence in ("Low", "None")]
    if low_or_none:
        print(f"\n  Archives needing manual review ({len(low_or_none)}):")
        for e in low_or_none[:20]:
            print(f"    [{e.confidence}] {e.archive_name} -> '{e.normalized_name}'")


if __name__ == "__main__":
    main()
