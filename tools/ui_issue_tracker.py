"""UI Issue Tracker — tracks UI layout issues found during screenshot analysis.

Issues are stored as JSON in `docs/screenshots/live-captures/ui_issues/`.
Each issue has:
  - id: unique identifier (ISSUE-0001)
  - view: which UI view the issue appears in
  - screenshot: path to the screenshot PNG showing the issue
  - category: off_screen, dead_zone, misalignment, low_contrast, missing_text, etc.
  - severity: Error, Warning, Info
  - status: Pending, InProgress, Completed
  - description: human-readable description
  - location: (x, y) pixel coordinates in the screenshot
  - created_at: timestamp when issue was first detected
  - updated_at: timestamp when status last changed
  - resolved_at: timestamp when issue was completed
  - notes: optional free-form notes

Usage:
    python tools/ui_issue_tracker.py --add <view> <category> <severity> <description> [--screenshot path] [--x N] [--y N]
    python tools/ui_issue_tracker.py --list [--status Pending]
    python tools/ui_issue_tracker.py --resolve ISSUE-0001 [--notes "fixed"]

2026-12-03: Ported from Rust `src/tools/ui_issue_tracker.rs`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ISSUES_DIR = Path("docs/screenshots/live-captures/ui_issues")


class Severity(str):
    INFO = "Info"
    WARNING = "Warning"
    ERROR = "Error"


class Status(str):
    PENDING = "Pending"
    IN_PROGRESS = "InProgress"
    COMPLETED = "Completed"


class Category(str):
    OFF_SCREEN = "OffScreen"
    DEAD_ZONE = "DeadZone"
    MISALIGNMENT = "Misalignment"
    LOW_CONTRAST = "LowContrast"
    MISSING_TEXT = "MissingText"
    OVERLAP = "Overlap"
    SPACING = "Spacing"
    COLOR = "Color"


@dataclass
class UiIssue:
    """A single UI issue tracked in the system."""
    id: str
    view: str
    screenshot: str
    category: str
    severity: str
    status: str
    description: str
    location: tuple[int, int]
    created_at: float
    updated_at: float
    resolved_at: float | None = None
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["location"] = list(self.location)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> UiIssue:
        d["location"] = tuple(d["location"])  # type: ignore[assignment]
        return cls(**d)  # type: ignore[arg-type]


class UiIssueTracker:
    """In-memory issue tracker that persists to JSON on disk."""

    def __init__(self, issues_dir: Path = ISSUES_DIR):
        self.issues_dir = issues_dir
        self.issues_dir.mkdir(parents=True, exist_ok=True)
        self.issues: dict[str, UiIssue] = {}
        self.next_id = 1
        self._load()

    def _load(self) -> None:
        """Load existing issues from disk."""
        if not self.issues_dir.exists():
            return
        for json_file in sorted(self.issues_dir.glob("*.json")):
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
                issue = UiIssue.from_dict(data)
                self.issues[issue.id] = issue
                num = int(issue.id.split("-")[1])
                if num >= self.next_id:
                    self.next_id = num + 1
            except (json.JSONDecodeError, KeyError, ValueError):
                continue

    def _save(self, issue: UiIssue) -> None:
        """Persist a single issue to disk."""
        self.issues_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.issues_dir / f"{issue.id}.json"
        out_path.write_text(
            json.dumps(issue.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def add(
        self,
        view: str,
        category: str,
        severity: str,
        description: str,
        screenshot: str = "",
        location: tuple[int, int] = (0, 0),
        notes: str | None = None,
    ) -> UiIssue:
        """Add a new issue and return it."""
        issue_id = f"ISSUE-{self.next_id:04d}"
        self.next_id += 1
        now = time.time()
        issue = UiIssue(
            id=issue_id,
            view=view,
            screenshot=screenshot,
            category=category,
            severity=severity,
            status=Status.PENDING,
            description=description,
            location=location,
            created_at=now,
            updated_at=now,
            notes=notes,
        )
        self.issues[issue_id] = issue
        self._save(issue)
        return issue

    def list(self, status: str | None = None) -> list[UiIssue]:
        """List all issues, optionally filtered by status."""
        issues = list(self.issues.values())
        if status:
            issues = [i for i in issues if i.status == status]
        issues.sort(key=lambda i: i.id)
        return issues

    def resolve(self, issue_id: str, notes: str | None = None) -> UiIssue | None:
        """Mark an issue as completed."""
        if issue_id not in self.issues:
            return None
        issue = self.issues[issue_id]
        issue.status = Status.COMPLETED
        issue.updated_at = time.time()
        issue.resolved_at = time.time()
        if notes is not None:
            issue.notes = notes
        self._save(issue)
        return issue

    def delete(self, issue_id: str) -> bool:
        """Delete an issue from memory and disk."""
        if issue_id not in self.issues:
            return False
        issue_path = self.issues_dir / f"{issue_id}.json"
        try:
            issue_path.unlink()
        except OSError:
            pass
        del self.issues[issue_id]
        return True

    def summary(self) -> dict[str, int]:
        """Return counts by status."""
        counts = {"Pending": 0, "InProgress": 0, "Completed": 0}
        for issue in self.issues.values():
            counts[issue.status] = counts.get(issue.status, 0) + 1
        return counts


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="UI Issue Tracker")
    sub = parser.add_subparsers(dest="command")

    add_p = sub.add_parser("add", help="Add a new issue")
    add_p.add_argument("view", help="UI view name")
    add_p.add_argument("category", help="Issue category")
    add_p.add_argument("severity", help="Issue severity (Info, Warning, Error)")
    add_p.add_argument("description", help="Human-readable description")
    add_p.add_argument("--screenshot", default="", help="Path to screenshot PNG")
    add_p.add_argument("--x", type=int, default=0, help="Issue X coordinate")
    add_p.add_argument("--y", type=int, default=0, help="Issue Y coordinate")
    add_p.add_argument("--notes", default=None, help="Optional notes")

    list_p = sub.add_parser("list", help="List issues")
    list_p.add_argument("--status", default=None, help="Filter by status")

    resolve_p = sub.add_parser("resolve", help="Mark an issue as completed")
    resolve_p.add_argument("issue_id", help="Issue ID (e.g., ISSUE-0001)")
    resolve_p.add_argument("--notes", default=None, help="Resolution notes")

    delete_p = sub.add_parser("delete", help="Delete an issue")
    delete_p.add_argument("issue_id", help="Issue ID (e.g., ISSUE-0001)")

    args = parser.parse_args()

    tracker = UiIssueTracker()

    if args.command == "add":
        issue = tracker.add(
            view=args.view,
            category=args.category,
            severity=args.severity,
            description=args.description,
            screenshot=args.screenshot,
            location=(args.x, args.y),
            notes=args.notes,
        )
        print(f"Created {issue.id}: {issue.description}")

    elif args.command == "list":
        issues = tracker.list(args.status)
        summary = tracker.summary()
        print(f"Issues: {summary['Pending']} pending, {summary['InProgress']} in progress, {summary['Completed']} completed")
        for issue in issues:
            loc = f"({issue.location[0]},{issue.location[1]})"
            print(f"  [{issue.id}] [{issue.severity}] [{issue.status}] {issue.view}: {issue.description} {loc}")

    elif args.command == "resolve":
        issue = tracker.resolve(args.issue_id, args.notes)
        if issue:
            print(f"Resolved {issue.id}")
        else:
            print(f"Issue {args.issue_id} not found")
            sys.exit(1)

    elif args.command == "delete":
        if tracker.delete(args.issue_id):
            print(f"Deleted {args.issue_id}")
        else:
            print(f"Issue {args.issue_id} not found")
            sys.exit(1)

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
