"""System diagnostics tool: runs all diagnostic and verification tools
in one pass, giving operators a complete health check of their setup.

Usage:
    python tools/system_diagnostics.py

2026-12-03: Ported from Rust `src/tools/system_diagnostics.rs`.
Aggregates results from available diagnostic tools (crash recovery, dependency
audit, log audit, etc.) into a single pass/fail report.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@dataclass
class DiagnosticCheck:
    """Result of a single diagnostic check."""
    name: str
    passed: bool
    message: str


@dataclass
class SystemDiagnosticsResult:
    """Full system diagnostics result."""
    checks: list[DiagnosticCheck] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def report(self) -> None:
        """Print a human-readable report."""
        print("=== System Diagnostics ===")
        for check in self.checks:
            status = "PASS" if check.passed else "FAIL"
            print(f"[{status}] {check.name}")
            print(f"    {check.message}")
        print()
        if self.all_passed:
            print("System diagnostics: ALL CHECKS PASSED")
        else:
            print("System diagnostics: SOME CHECKS FAILED")

    def is_clean(self) -> bool:
        return self.all_passed


def _check_7zip() -> DiagnosticCheck:
    """Check that 7-Zip is available on PATH or at the bundled runtime location."""
    candidates = [
        shutil.which("7z"),
        Path("runtime/7z.exe"),
        Path("dist/steam_game_organizer/runtime/7z.exe"),
    ]
    for c in candidates:
        if c and Path(c).exists():
            return DiagnosticCheck(
                name="7-Zip",
                passed=True,
                message=f"7z found at {c}",
            )
    return DiagnosticCheck(
        name="7-Zip",
        passed=False,
        message="7z not found on PATH or in runtime/; archive extraction will fail",
    )


def _check_crash_recovery(library_dir: Path) -> DiagnosticCheck:
    """Run crash recovery scan and report leftover temp/journal/lock files."""
    try:
        from tools.crash_recovery import recover
    except ImportError:
        try:
            from crash_recovery import recover  # when run from tools/ directory
        except ImportError:
            return DiagnosticCheck(
                name="Crash Recovery",
                passed=False,
                message="crash_recovery module not available",
            )

    try:
        report = recover(library_dir)
        passed = report.issues_found == 0
        message = (
            f"{report.issues_found} issues found, {report.issues_fixed} fixed, "
            f"{report.space_reclaimed_bytes} bytes reclaimed"
        )
    except FileNotFoundError as exc:
        passed = False
        message = str(exc)
    return DiagnosticCheck(
        name="Crash Recovery",
        passed=passed,
        message=message,
    )


def _check_dependency_audit() -> DiagnosticCheck:
    """Check for outdated or vulnerable Python dependencies via pip-audit if available."""
    if shutil.which("pip-audit") is None:
        return DiagnosticCheck(
            name="Dependency Audit",
            passed=False,
            message="pip-audit not installed; run 'pip install pip-audit' to enable",
        )
    import subprocess

    try:
        result = subprocess.run(
            ["pip-audit", "--format=json"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode == 0:
            return DiagnosticCheck(
                name="Dependency Audit",
                passed=True,
                message="No known vulnerabilities found",
            )
        return DiagnosticCheck(
            name="Dependency Audit",
            passed=False,
            message=f"pip-audit reported issues (exit {result.returncode})",
        )
    except subprocess.TimeoutExpired:
        return DiagnosticCheck(
            name="Dependency Audit",
            passed=False,
            message="pip-audit timed out",
        )
    except Exception as exc:  # noqa: BLE001
        return DiagnosticCheck(
            name="Dependency Audit",
            passed=False,
            message=f"pip-audit failed: {exc}",
        )


def run_system_diagnostics(root: Path | str = ".") -> SystemDiagnosticsResult:
    """Run all diagnostic tools and aggregate results."""
    root_path = Path(root)
    result = SystemDiagnosticsResult()

    # 1. 7-Zip availability
    result.checks.append(_check_7zip())

    # 2. Crash recovery
    result.checks.append(_check_crash_recovery(root_path))

    # 3. Dependency audit
    result.checks.append(_check_dependency_audit())

    return result


def main() -> None:
    """CLI entry point for system diagnostics."""
    import sys as _sys

    root = Path(_sys.argv[1]) if len(_sys.argv) > 1 else Path(".")
    result = run_system_diagnostics(root)
    result.report()
    _sys.exit(0 if result.is_clean() else 1)


if __name__ == "__main__":
    main()
