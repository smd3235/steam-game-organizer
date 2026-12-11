#!/usr/bin/env python3
"""
Steam Game Organizer - Quality Gate

Runs all verification tools in one pass:
  1. ruff lint check
  2. bandit security scan (medium+ issues fail the gate)
  3. pip-audit dependency vulnerability check
  4. vulture dead code scan (advisory only)
  5. mypy type check on modified source modules
  6. pytest suite with coverage
  7. OCR UI tests (captures all screens, verifies text, detects error windows)

Exit code: 0 if all pass, 1 if any fail.
"""

import subprocess
import sys
from pathlib import Path

if __package__:
    from .test_suite import pytest_command, pytest_environment
else:
    # The bundled interpreter's ._pth excludes the script directory unless the tool adds it.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_suite import pytest_command, pytest_environment

ROOT = Path(__file__).resolve().parent.parent

def run(cmd: list[str], description: str, cwd: Path | None = None,
        env: dict | None = None, fail_on_error: bool = True) -> bool:
    """Run a command and report pass/fail."""
    print(f"\n{'=' * 60}")
    print(f"STEP: {description}")
    print(f"{'=' * 60}")
    result = subprocess.run(cmd, cwd=cwd or ROOT, capture_output=True, text=True, env=env)
    if result.stdout:
        print(result.stdout[-3000:])  # tail of output
    if result.stderr:
        print(result.stderr[-2000:])
    if result.returncode == 0:
        print(f"PASS: {description}")
        return True
    if fail_on_error:
        print(f"FAIL: {description} (exit {result.returncode})")
        return False
    print(f"ADVISORY: {description} had findings (exit {result.returncode})")
    return True


def main() -> int:
    runtime_python = ROOT / "runtime" / "python.exe"
    runtime_scripts = ROOT / "runtime" / "Scripts"

    all_pass = True

    # 1. Lint
    all_pass &= run(["ruff", "check", "."], "ruff lint check")

    # 2. Security scan with bandit
    bandit_cmd = [str(runtime_scripts / "bandit.exe"), "-r", "core", "services", "ui", "app", "utils",
                  "--severity-level", "medium", "--confidence-level", "medium"]
    all_pass &= run(bandit_cmd, "bandit security scan (medium+ issues)")

    # 3. Dependency vulnerability check with pip-audit
    all_pass &= run([str(runtime_scripts / "pip-audit.exe")], "pip-audit dependency vulnerability check")

    # 4. Dead code scan with vulture (advisory only)
    all_pass &= run([str(runtime_scripts / "vulture.exe"), "core", "services", "ui", "app", "utils"],
                    "vulture dead code scan (advisory)", fail_on_error=False)

    # 5. Type checking on source modules we modified
    result = subprocess.run(
        [str(runtime_python), "-m", "mypy", "core", "services", "ui", "app", "utils",
         "--ignore-missing-imports", "--follow-imports=skip"],
        cwd=ROOT, capture_output=True, text=True,
    )
    our_errors = [l for l in result.stdout.splitlines()
                  if any(mod in l for mod in ("core/", "services/", "ui/", "app/", "utils/"))]
    # A non-zero exit means mypy itself failed (config error, missing module,
    # etc.) even if no matching stdout lines were produced. Print both stdout
    # and stderr so the actual diagnostic is visible instead of hidden.
    if result.returncode != 0:
        if result.stdout.strip():
            print(result.stdout.strip())
        if result.stderr.strip():
            print(result.stderr.strip())
        all_pass &= False
        print("FAIL: mypy type check (modified files)")
    elif our_errors:
        print("\n".join(our_errors))
        all_pass &= False
        print("FAIL: mypy type check (modified files)")
    else:
        print("PASS: mypy type check (modified files)")

    # 6. Test suite with coverage (excluding frozen build test which is slow,
    #    and GUI tests that crash the Tcl interpreter when run together on Windows
    #    due to Tcl/Tk not supporting repeated tk.Tk() creation — these pass
    #    individually when run in isolation)
    # Reuse the shared test contract so backup checks cannot drift from this gate.
    all_pass &= run(
        pytest_command(runtime_python),
        "pytest suite with coverage",
        cwd=ROOT,
        env=pytest_environment(ROOT),
    )

    # 7. OCR UI tests
    all_pass &= run(
        [str(runtime_python), "tools/ocr_test.py", "--size", "1600x1000"],
        "OCR UI tests across all screens",
    )

    print(f"\n{'=' * 60}")
    if all_pass:
        print("QUALITY GATE: ALL CHECKS PASSED")
        return 0
    print("QUALITY GATE: SOME CHECKS FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())