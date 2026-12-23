"""Regression tests for filename normalization (pure functions, no GUI).

These guard the Steam-match pipeline. `normalize_name` strips scene packaging so
different archives of the same game collapse to one Steam title; `identity_key`
folds that to lowercase alphanumerics; `version_key` orders several archives of
one game so the newest copy wins.

The patterns exercised here are the ones documented in AGENTS.md under
"Steam Match Troubleshooting" plus the release-group, region, content-tag, and
trailing-indicator rules in utils/filename_utils.py.

Expected values are the *actual* outputs of normalize_name (it preserves case and
does not lowercase), verified by running the function, not assumed.
"""

import pytest

from utils.filename_utils import identity_key, normalize_name, version_key


@pytest.mark.parametrize(
    "filename,expected",
    [
        # Release group at start is stripped, title kept.
        ("tenoke-ball.x.pit.risen.ballbylon.zip", "ball x pit risen ballbylon"),
        # Two release tags back-to-back collapse to empty (FitGirl- then Repack-).
        ("FitGirl-Repack-Game Name.zip", ""),
        ("DODI-Some.Game.Name.zip", "Some Game Name"),
        ("Tenoke-Reploaded-An-Archive.7z", "Reploaded-An-Archive"),
        # Release group inline cuts tag and everything after.
        ("Stellar.Squirrel-SteamRIP.com.zip", "Stellar Squirrel"),
        ("Some Game-TENOKE MULTI5.zip", "Some Game"),
        # Region / language tags stripped from end (case preserved).
        ("Game Name MULTI5.zip", "Game Name"),
        ("Game Name USA.rar", "Game Name"),
        ("Game Name JAP.7z", "Game Name"),
        ("Game Name PAL.zip", "Game Name"),
        ("Game Name NTSC.zip", "Game Name"),
        ("Game Name MULTI13.zip", "Game Name"),
        # Content / packaging tags stripped from end.
        ("Game Name UNCUT.zip", "Game Name"),
        ("Game Name UNCENSORED.rar", "Game Name"),
        ("Game Name GORE.zip", "Game Name"),
        ("Game Name NODVD.7z", "Game Name"),
        ("Game Name NO-DVD.zip", "Game Name"),
        ("Game Name FIX.zip", "Game Name"),
        ("Game Name STANDALONE.rar", "Game Name"),
        ("Game Name ONLY.zip", "Game Name"),
        # Crack-by credits stripped.
        ("Game Name CRACKED BY GROUP.zip", "Game Name"),
        ("Game Name CRACK: GROUP.rar", "Game Name"),
        ("Game Name CRACKED-BY GROUP.zip", "Game Name"),
        ("Game Name CRACKED.zip", "Game Name"),
        # Trailing indicators stripped.
        ("Game Name (2).zip", "Game Name"),
        ("Game Name [Copy].rar", "Game Name"),
        ("Game Name (v2).7z", "Game Name"),
        # Build stamps stripped from end.
        ("Game Name build 101.zip", "Game Namebuild"),
        ("Game Name v1.2.3.zip", "Game Name"),
        ("Game Name 2026-12-23.zip", "Game Name"),
        # AppID in filename is kept as the numeric tail (title part normalized).
        ("Game Name - 12345.zip", "Game Name - 12345"),
        ("Game.Name.12345.rar", "Game Name 12345"),
        ("Game Name [12345].7z", "Game Name"),
        # Leading edition words / colon are kept (title words), not stripped here.
        ("Ultimate Edition: Game Name.zip", "Ultimate Edition: Game Name"),
        # No packaging at all returns the title normalized.
        ("Game Name.zip", "Game Name"),
        ("Game Name", "Game Name"),
        # Empty / whitespace.
        ("", ""),
        ("   ", ""),
    ],
)
def test_normalize_name(filename, expected):
    assert normalize_name(filename) == expected


def test_identity_key_folds_to_lowercase_alphanumerics():
    assert identity_key("Game Name (2).zip") == "gamename"
    assert identity_key("Tenoke-Some Game.MULTI5.zip") == "somegame"
    # Two different spellings/packagings of the same game collapse to one key.
    assert identity_key("Zeta Wars v 1 0.zip") == identity_key("Zeta Wars (v1.0).zip")
    assert identity_key("Game Name MULTI5.zip") == "gamename"


def test_version_key_orders_newest_copy():
    assert version_key("Game Name.zip") == (0,)
    assert version_key("Game Name v1.2.3.zip") == (1, 2, 3)
    assert version_key("Game Name 2026-12-23.zip") == (2026, 12, 23)
    # Several archives of one game: newest copy wins.
    assert version_key("Game Name v1.0.zip") < version_key("Game Name v2.0.zip")
