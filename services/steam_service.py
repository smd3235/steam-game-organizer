# Replaced real Steam game names with fictional ones in _mock() to avoid intellectual property concerns. Full dated entry in CHANGELOG.md.

import contextlib
import http.client
import json
import os
import re
import subprocess
import tempfile
import time
from dataclasses import asdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote
from urllib.error import HTTPError, URLError
from core.connection_pool import _SHARED_POOL
from core.constants import ARCHIVE_EXTENSIONS, USER_AGENT, NO_WINDOW
from core.models import SteamMatch
from core.exceptions import CancellationError
from core.steam_query_utils import expand_acronyms, score, swap_trailing_numeral, to_roman, from_roman, fuzzy_variants, rank_candidates
from services.extract_service import ExtractService
from utils.filename_utils import identity_key, normalize_name

# Cache for archive-internal AppID reads: {path_str: (size, mtime_ns, appid|'')}.
# _appid_in_archive() runs 7z l -slt (and sometimes 7z e -so) per archive; caching by
# file identity means a rescan of the same unchanged archive is a dict lookup instead of
# another subprocess. Self-invalidating: a converted archive changes path or mtime.
_appid_in_archive_cache: dict[str, tuple[int, int, str]] = {}

# Cache for Steam appdetails API responses: {appid: (fetch_time, details_dict)}.
# appdetails responses rarely change for a given appid, so caching avoids
# repeated network calls for the same game during a scan. Self-invalidating by TTL.
_details_cache: dict[str, tuple[float, dict]] = {}
_DETAILS_CACHE_TTL_SECONDS = 3600  # 1 hour

# Rate-limit state for Steam's store API. Steam returns HTTP 429 when a client
# makes too many requests too quickly. Once rate-limited, subsequent requests
# back off progressively instead of hammering the endpoint and making things worse.
_rate_limited_until: float = 0.0  # monotonic time when the rate limit expires
_backoff_delay: float = 1.0  # current backoff delay in seconds, doubles on each 429
_MAX_BACKOFF: float = 60.0  # cap the backoff so a single bad run doesn't stall forever


def _parse_retry_after(value: str) -> float | None:
    """Parse an HTTP Retry-After value into a delay in seconds.

    Retry-After supports two forms: a delay in seconds (e.g. "120") or an HTTP-date
    (e.g. "Wed, 21 Oct 2015 07:28:00 GMT"). Returns None when neither form parses,
    so the caller falls back to exponential backoff.
    """
    # Delay-seconds form: a plain integer or float.
    try:
        return float(value)
    except ValueError:
        pass
    # HTTP-date form: parse and convert to a delay relative to now.
    try:
        when = parsedate_to_datetime(value)
        if when is None:
            return None
        # parsedate_to_datetime returns an aware datetime in UTC for GMT dates.
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        delay = (when - now).total_seconds()
        return max(delay, 0.0)
    except (ValueError, TypeError, OverflowError):
        return None


# How close an AppID read out of an archive has to look to the filename before it is believed. Low enough to
# accept the punctuation and packaging differences a filename carries, high enough to reject a copy-pasted or
# stale AppID that would rename the game's folder to something else entirely.
ARCHIVE_APPID_MIN_SCORE = 0.55
# Minimum score for Steam Store search match acceptance. Lowered from 0.78 to catch more valid matches
# while still filtering out noise. Can be overridden per-game via pre-seed cache.
STORE_MATCH_MIN_SCORE = 0.72


class SteamService:
    """Direct Steam Store API client; no shell/backend dependency."""

    def __init__(self, logger, mock=False, cache_file=None, preseed_file=None):
        self.logger = logger
        self.mock = mock
        self.cache = {}
        self.cache_file = Path(cache_file) if cache_file else None
        self.preseed_file = Path(preseed_file) if preseed_file else None
        self.user_agent = USER_AGENT
        # Whether each of the two tag outcomes has already been said once. Steam's API omits the field rather
        # than reporting none of it, so a game that has no tags and a source that has none look identical until
        # one of them is logged; each is said once per service rather than once per game, which here is 165 lines.
        self._warned_no_tags = False
        self._reported_tags = False
        # Autocomplete cache for this session - avoids repeated API calls for similar queries
        self._autocomplete_cache = {}
        # Cache write batching - reduces I/O by coalescing multiple updates
        self._cache_dirty = False
        self._pending_writes = 0
        self._cache_initialized = False
        self._load_cache()
        self._load_preseed()

    # Pure functions now live in core.steam_query_utils; these thin wrappers keep existing callers working.
    def _expand_acronyms(self, title):
        return expand_acronyms(title)

    def _to_roman(self, value):
        return to_roman(value)

    def _from_roman(self, text):
        return from_roman(text)

    def _swap_trailing_numeral(self, title):
        return swap_trailing_numeral(title)

    def _score(self, query, name):
        return score(query, name)

    def _load_cache(self):
        if not self.cache_file or not self.cache_file.is_file():
            return
        try:
            rows = json.loads(self.cache_file.read_text(encoding="utf-8"))
            for key, value in rows.items():
                if not isinstance(key, str) or not isinstance(value, dict) or not value.get("found") or not str(value.get("appid", "")).isdigit() or not value.get("name"):
                    continue
                self.cache[key] = SteamMatch(**{k: v for k, v in value.items() if k in SteamMatch.__dataclass_fields__})
        except (OSError, ValueError, TypeError):
            self.cache = {}

    def _load_preseed(self):
        """Load pre-seeded Steam matches from a JSON file for difficult/ambiguous titles.
        Format: {"identity_key": {"appid": "12345", "name": "Game Name", "min_score": 0.7}}
        """
        if not self.preseed_file or not self.preseed_file.is_file():
            return
        try:
            data = json.loads(self.preseed_file.read_text(encoding="utf-8"))
            for key, value in data.items():
                if not isinstance(key, str) or not isinstance(value, dict) or not str(value.get("appid", "")).isdigit() or not value.get("name"):
                    continue
                match = SteamMatch(found=True, appid=str(value["appid"]), name=value["name"], confidence="High", score=value.get("min_score", STORE_MATCH_MIN_SCORE), source="preseed", reason=f"Pre-seeded match (min_score={value.get('min_score', STORE_MATCH_MIN_SCORE):.2f})")
                self.cache[key] = match
            self.logger.info("STEAM", f"PRESEED_LOADED count={len(data)}")
        except (OSError, ValueError, TypeError) as exc:
            self.logger.debug("STEAM", f"PRESEED_LOAD_FAILED error={type(exc).__name__}")

    def _save_cache(self):
        if not self.cache_file:
            return
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            # Unique temp file in the same directory so concurrent writers cannot
            # clobber each other's temp file. Atomic replace afterward.
            fd, tmp = tempfile.mkstemp(dir=self.cache_file.parent, prefix=self.cache_file.name + ".", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as out:
                    out.write(json.dumps({key: asdict(value) for key, value in self.cache.items()}, indent=2))
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(tmp, self.cache_file)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except OSError as exc:
            self.logger.debug("STEAM", f"CACHE_WRITE_FAILED error={type(exc).__name__}")

    def _mark_cache_dirty(self):
        """Mark cache as needing write. Writes are batched to reduce I/O.

        First write happens immediately for durability; subsequent writes are batched
        (every 10 updates) to reduce I/O overhead.
        """
        if not getattr(self, "_cache_initialized", False):
            # First update - write immediately for durability
            self._save_cache()
            self._cache_initialized = True
            return
        self._cache_dirty = True
        self._pending_writes += 1
        # Write every 10 updates to balance durability with performance
        if self._pending_writes >= 10:
            self._flush_cache()

    def _flush_cache(self):
        """Force write pending cache changes."""
        if getattr(self, "_cache_dirty", False):
            self._save_cache()
            self._cache_dirty = False
            self._pending_writes = 0

    def flush_cache(self):
        """Public method to force write any pending cache changes. Call at end of batch operations."""
        self._flush_cache()

    def __del__(self):
        """Ensure pending cache writes are flushed when service is destroyed."""
        try:
            self._flush_cache()
        except Exception:
            pass

    def remember(self, title, steam_match):
        if steam_match.found:
            self.cache[identity_key(title)] = steam_match
            self._mark_cache_dirty()

    def _request_json(self, url, ctx=None):
        if ctx:
            ctx.checkpoint()
        global _rate_limited_until, _backoff_delay
        # If we are currently rate-limited, sleep until the limit expires instead
        # of making a request that Steam will just reject again.
        now = time.monotonic()
        if now < _rate_limited_until:
            remaining = _rate_limited_until - now
            self.logger.debug("STEAM", f"RATE_LIMITED url=[{url}] sleeping_for={remaining:.1f}s")
            if ctx:
                ctx.checkpoint()
            time.sleep(min(remaining, 5.0))
            if ctx:
                ctx.checkpoint()
        # Try multiple HTTP backends in order. http.client via the shared pool is
        # first (fastest, keeps connections alive), urllib.request second (different
        # code path inside the frozen bundle), curl.exe last (bypasses Python's
        # networking stack entirely). Steam lookups fail from the PyInstaller frozen
        # bundle with FileNotFoundError on _internal\base_library.zip because
        # http.client/urllib intermittently cannot resolve the bundled certifi CA
        # store or socket internals through PyInstaller's virtual filesystem.
        #
        # Only transient connection errors are retried here. HTTPError, URLError,
        # TimeoutError and CancellationError propagate to _lookup_store which handles
        # them with proper per-game reasons (e.g. "Steam Store HTTP 404").
        last_error = None
        for attempt in range(3):
            try:
                response = _SHARED_POOL.request("GET", url, headers={"User-Agent": self.user_agent, "Accept": "application/json"})
                data = response.read()
                if ctx:
                    ctx.checkpoint()
                if response.status == 429:
                    retry_after = response.headers.get("Retry-After")
                    now = time.monotonic()
                    if retry_after:
                        delay = _parse_retry_after(retry_after)
                        _rate_limited_until = now + (delay if delay is not None else _backoff_delay)
                    else:
                        _rate_limited_until = now + _backoff_delay
                    _backoff_delay = min(_backoff_delay * 2, _MAX_BACKOFF)
                    self.logger.warning("STEAM", f"RATE_LIMITED url=[{url}] retry_after={retry_after} backoff={_backoff_delay:.1f}s")
                    raise RuntimeError(f"Steam rate-limited (HTTP 429), retry after {_rate_limited_until - time.monotonic():.0f}s")
                return json.loads(data.decode("utf-8", errors="replace"))
            except (http.client.HTTPException, ConnectionError, FileNotFoundError) as exc:
                last_error = exc
                self.logger.debug("STEAM", f"REQUEST_RETRY_POOL url=[{url}] attempt={attempt + 1} error={type(exc).__name__}:{exc}")
                if attempt < 2:
                    if ctx:
                        ctx.checkpoint()
                    time.sleep(0.5 * (attempt + 1))
        # Fallback 1: urllib.request.urlopen — different code path inside the frozen
        # bundle, may succeed when http.client cannot.
        try:
            from urllib.request import Request, urlopen
            req = Request(url, headers={"User-Agent": self.user_agent, "Accept": "application/json"})
            with urlopen(req, timeout=15) as response:
                data = response.read()
            if ctx:
                ctx.checkpoint()
            return json.loads(data.decode("utf-8", errors="replace"))
        except (http.client.HTTPException, ConnectionError, FileNotFoundError) as exc:
            last_error = exc
            self.logger.debug("STEAM", f"REQUEST_RETRY_URLOPEN url=[{url}] error={type(exc).__name__}:{exc}")
        except Exception:
            # HTTPError, URLError, CancellationError, etc. — propagate to _lookup_store
            raise
        # Fallback 2: curl.exe via subprocess — bypasses Python's networking stack
        # entirely, works when both http.client and urllib.request are broken.
        try:
            import shutil
            curl = shutil.which("curl")
            if curl:
                result = subprocess.run(
                    [curl, "-sS", "-L", "--max-time", "15", "-H", f"User-Agent: {self.user_agent}", "-H", "Accept: application/json", url],
                    capture_output=True, text=True, timeout=20
                )
                if result.returncode == 0 and result.stdout:
                    if ctx:
                        ctx.checkpoint()
                    return json.loads(result.stdout)
                self.logger.debug("STEAM", f"REQUEST_RETRY_CURL url=[{url}] rc={result.returncode} stderr={result.stderr[:200]}")
            else:
                self.logger.debug("STEAM", f"REQUEST_CURL_NOT_FOUND url=[{url}]")
        except (http.client.HTTPException, ConnectionError, FileNotFoundError) as exc:
            last_error = exc
            self.logger.debug("STEAM", f"REQUEST_RETRY_CURL_EXC url=[{url}] error={type(exc).__name__}:{exc}")
        except Exception:
            # HTTPError, URLError, CancellationError, etc. — propagate to _lookup_store
            raise
        raise last_error or OSError(f"Steam request failed after all fallbacks for {url}")

    def lookup(self, title: str, ctx=None, refresh: bool = False, archive_path: str | Path | None = None):
        global _rate_limited_until, _backoff_delay
        key = identity_key(title)
        # Fast path 1: AppID from archive filename (e.g., "Game Name - 12345.zip")
        # This is the fastest - just parses the filename, no I/O at all.
        if not refresh and not self.mock and archive_path:
            filename_appid = self._appid_from_filename(archive_path)
            if filename_appid:
                details = self._details(filename_appid, ctx)
                name = str(details.get("name") or "")
                if name:
                    score = self._score(title, name)
                    if score >= ARCHIVE_APPID_MIN_SCORE:
                        steam_match = self._build_match(filename_appid, {"name": name}, details)
                        steam_match.confidence = "High"
                        steam_match.score = score
                        steam_match.source = "steam_appid_filename"
                        steam_match.reason = f"AppID from archive filename (score={score:.3f})"
                        self.logger.info("STEAM", f"FILENAME_APPID_RESOLVED title=[{title}] appid={filename_appid} steam=[{name}] score={score:.3f}")
                        self.cache[key] = steam_match
                        self._mark_cache_dirty()
                        return steam_match
                    self.logger.info("STEAM", f"FILENAME_APPID_MISMATCH title=[{title}] appid={filename_appid} steam=[{name}] score={score:.3f} (below {ARCHIVE_APPID_MIN_SCORE}); falling back")

        # Fast path 2: AppID from archive internals (steam_appid.txt or appmanifest_*.acf)
        # An archive that ships its own steam_settings already states its AppID. That is not a guess to be
        # scored against a search result but the answer, and it costs one header read rather than a round trip
        # to a search engine - so it is tried first and the search is the fallback, not the reverse.
        #
        # It is tried before the cache as well, not merely before the search. The cache is keyed by title, and
        # two archives can normalize to one title while shipping different AppIDs - a second release, or a
        # different game whose filename flattens onto the first one's. Consulted first, the cache would hand
        # whichever was scanned first to the other, and a wrong AppID renames the game's folder to a game it
        # is not, which is the one outcome worse than not matching at all.
        shipped = None if refresh or self.mock else self._resolve_from_archive(archive_path, title, ctx)
        if shipped is not None:
            self.cache[key] = shipped
            self._mark_cache_dirty()
            return shipped
        if key in self.cache and not refresh:
            self.logger.debug("STEAM", f"CACHE_HIT title=[{title}] source=[{self.cache[key].source}]")
            return self.cache[key]
        # Check preseed cache (bypassed by refresh)
        if not refresh and key in self.cache and self.cache[key].source == "preseed":
            self.logger.debug("STEAM", f"PRESEED_HIT title=[{title}] appid=[{self.cache[key].appid}]")
            return self.cache[key]
        direct_appid = self._appid_from_input(title)
        steam_match = self._mock(title) if self.mock else (self._lookup_appid(direct_appid, ctx) if direct_appid else self._lookup_store(title, ctx))
        if not steam_match.found and not refresh and not self.mock:
            for attempt in (2, 3):
                # Sleep with backoff before retrying so transient failures and
                # rate limits have time to clear. On a rate limit, _lookup_store
                # already slept; this is an additional small backoff.
                if ctx:
                    ctx.checkpoint()
                time.sleep(min(_backoff_delay, _MAX_BACKOFF))
                self.logger.info("STEAM", f"RETRY_LOOKUP title=[{title}] attempt={attempt} reason=[initial_no_match]")
                steam_match = self._lookup_store(title, ctx)
                if steam_match.found:
                    _backoff_delay = 1.0  # reset backoff on success
                    break
            self.cache[key] = steam_match
            self._mark_cache_dirty()
        self.logger.info("STEAM", f"LOOKUP title=[{title}] found={int(steam_match.found)} appid={steam_match.appid or '-'} steam=[{steam_match.name or '-'}] score={steam_match.score:.3f} confidence=[{steam_match.confidence or '-'}] source=[{steam_match.source}]")
        return steam_match

    def _resolve_from_archive(self, archive_path, title, ctx):
        """The Steam name for a game that told us its own AppID, or None to fall back to searching.

        A repack that carries `steam_settings/steam_appid.txt` or an `appmanifest_*.acf` has already answered
        the question the search engine would be asked. This reads that answer, then still checks it against the
        filename before trusting it: a handful of releases ship a stale or copy-pasted AppID, and a wrong
        confident match is worse than no match, because it renames the game's folder to the wrong name.
        """
        appid = self._appid_in_archive(archive_path, ctx)
        if not appid:
            return None
        details = self._details(appid, ctx)
        name = str(details.get("name") or "")
        if not name:
            self.logger.info("STEAM", f"ARCHIVE_APPID_UNRESOLVED appid={appid} title=[{title}]")
            return None
        score = self._score(title, name)
        if score < ARCHIVE_APPID_MIN_SCORE:
            self.logger.warning("STEAM", f"ARCHIVE_APPID_MISMATCH appid={appid} archive_claims=[{name}] filename=[{title}] score={score:.3f}; falling back to a search")
            return None
        steam_match = self._build_match(appid, {"name": name}, details)
        steam_match.confidence = "High"
        steam_match.score = score
        steam_match.source = "steam_appid"
        steam_match.reason = f"Verified from the AppID shipped inside the archive (score={score:.3f})"
        self.logger.info("STEAM", f"ARCHIVE_APPID_RESOLVED title=[{title}] appid={appid} steam=[{name}] score={score:.3f}")
        return steam_match

    # Reading the AppID means listing the archive header and pulling out one small text file. Both are bounded:
    # the listing is read to a fixed number of bytes and the file itself is refused above a few hundred, because
    # a real steam_appid.txt is under 20 bytes and anything larger is not one.
    _LIST_LIMIT = 1 << 20
    _FILE_LIMIT = 4096
    _APPID_IN_NAME = re.compile(r"steam_settings[/\\]appmanifest_(\d{2,10})\.acf$", re.I)
    _APPID_IN_FILE = re.compile(r"steam_settings[/\\]steam_appid\.txt$", re.I)
    # Fast path: AppID in archive filename (e.g., "Game Name - 12345.zip", "Game.Name.12345.rar", "Game [12345].7z")
    _APPID_IN_FILENAME = re.compile(r"[-.\[\s](\d{2,10})[\]\s.-]?\.(?:zip|rar|7z)$", re.I)

    def _appid_from_filename(self, archive_path):
        """Extract AppID from archive filename if present.

        Matches patterns like:
        - Game Name - 12345.zip
        - Game.Name.12345.rar
        - Game Name [12345].7z
        - Game Name 12345.zip

        Returns the AppID string or '' if not found.
        """
        if not archive_path:
            return ""
        path = Path(archive_path)
        if path.suffix.lower() not in ARCHIVE_EXTENSIONS or not path.is_file():
            return ""
        match = self._APPID_IN_FILENAME.search(path.name)
        if match:
            appid = match.group(1)
            # Validate: AppID should be a reasonable Steam AppID (2-10 digits, not a year)
            if 2 <= len(appid) <= 10 and not appid.startswith("19") and not appid.startswith("20"):
                self.logger.debug("STEAM", f"ARCHIVE_FILENAME_APPID path=[{path.name}] appid={appid}")
                return appid
        return ""

    def _appid_in_archive(self, archive_path, ctx):
        """The AppID an archive declares, or '' when it declares none. Never guesses."""
        if not archive_path:
            return ""
        path = Path(archive_path)
        if path.suffix.lower() not in ARCHIVE_EXTENSIONS or not path.is_file():
            return ""
        try:
            stat = path.stat()
        except OSError:
            return ""
        cache_key = str(path)
        cached = _appid_in_archive_cache.get(cache_key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2]
        try:
            tool = ExtractService.find_tool()[0]
        except Exception:
            tool = ""
        if not tool:
            self.logger.debug("STEAM", f"ARCHIVE_APPID_SKIPPED path=[{path.name}] reason=[no_7z]")
            _appid_in_archive_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, "")
            return ""
        try:
            listing = subprocess.run([tool, "l", "-slt", "--", str(path)], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=60, creationflags=NO_WINDOW).stdout[: self._LIST_LIMIT]
        except (OSError, subprocess.SubprocessError) as exc:
            self.logger.debug("STEAM", f"ARCHIVE_APPID_LIST_FAILED path=[{path.name}] error={type(exc).__name__}")
            _appid_in_archive_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, "")
            return ""
        declared = set()
        internal = None
        for line in listing.splitlines():
            if not line.startswith("Path = "):
                continue
            candidate = line[7:].strip()
            found = self._APPID_IN_FILE.search(candidate)
            if found:
                internal = candidate
                break
            found = self._APPID_IN_NAME.search(candidate)
            if found:
                declared.add(found.group(1))
                internal = internal or candidate
        # An archive naming several different AppIDs is not a single game - a pack, or a shared steam_settings -
        # and picking one of them would be a coin flip that renames the folder. Say nothing instead.
        if len(declared) > 1:
            self.logger.info("STEAM", f"ARCHIVE_APPID_AMBIGUOUS path=[{path.name}] appids={sorted(declared)}")
            _appid_in_archive_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, "")
            return ""
        if internal is None:
            _appid_in_archive_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, "")
            return ""
        # An appmanifest declares its AppID in its filename, so the answer is already in the
        # listing we have. Extracting the file from a large solid archive would cost a 7z call
        # that can hang for minutes while it decompresses the solid block to the file's offset -
        # take the AppID from the path and skip extraction entirely.
        from_manifest = self._APPID_IN_NAME.search(internal)
        if from_manifest:
            appid = from_manifest.group(1)
            self.logger.debug("STEAM", f"ARCHIVE_APPID_READ path=[{path.name}] appid={appid}")
            _appid_in_archive_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, appid)
            return appid
        if ctx:
            ctx.checkpoint()
        try:
            process = subprocess.Popen([tool, "e", "-so", "--", str(path), internal], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            try:
                deadline = time.monotonic() + 60
                while process.poll() is None:
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(cmd=tool, timeout=60)
                    if ctx:
                        ctx.checkpoint()
                    time.sleep(0.2)
                payload = process.stdout.read()[: self._FILE_LIMIT] if process.stdout else b""
            finally:
                if process.poll() is None:
                    process.kill()
                    with contextlib.suppress(OSError, subprocess.SubprocessError):
                        process.wait(timeout=5)
                if process.stdout:
                    with contextlib.suppress(OSError, ValueError):
                        process.stdout.close()
        except (OSError, subprocess.SubprocessError) as exc:
            self.logger.debug("STEAM", f"ARCHIVE_APPID_READ_FAILED path=[{path.name}] error={type(exc).__name__}")
            _appid_in_archive_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, "")
            return ""
        digits = re.search(rb"\d{2,10}", payload)
        appid = digits.group(0).decode() if digits else ""
        if appid:
            self.logger.debug("STEAM", f"ARCHIVE_APPID_READ path=[{path.name}] appid={appid}")
        _appid_in_archive_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, appid)
        return appid

    def _appid_from_input(self, value):
        text = str(value or "").strip()
        if text.isdigit():
            return text
        found = re.search(r"store\.steampowered\.com/app/(\d+)", text, re.I)
        return found.group(1) if found else ""

    def _lookup_appid(self, appid, ctx):
        details = self._details(appid, ctx)
        if not details or not details.get("name"):
            return SteamMatch(found=False, source="steam_appid", reason="Steam AppID details unavailable")
        steam_match = self._build_match(appid, {"name": details.get("name")}, details)
        steam_match.confidence = "High"
        steam_match.score = 1.0
        steam_match.source = "steam_appid"
        steam_match.reason = "Verified directly from Steam AppID"
        return steam_match

    def _lookup_store(self, title, ctx):
        try:
            query = normalize_name(title)
            items = []
            seen = set()
            variants = self._query_variants(query, title, ctx)
            self.logger.debug("STEAM", f"LOOKUP_VARIANTS title=[{title}] query=[{query}] variants=[{' | '.join(variants)}]")
            for variant in variants:
                url = "https://store.steampowered.com/api/storesearch/?term=" + quote(variant) + "&cc=US&l=english"
                data = self._request_json(url, ctx)
                for item in (data.get("items") or [])[:100]:
                    appid = str(item.get("id") or item.get("appid") or "")
                    if appid and appid not in seen:
                        seen.add(appid)
                        items.append(item)
                # Early exit: if we have enough candidates, check if we can already pick a high-confidence match
                if len(items) >= 5:
                    chosen, score = self._choose(items, query)
                    if chosen and score >= 0.95:
                        self.logger.debug("STEAM", f"EARLY_EXIT title=[{title}] score={score:.3f} after {len(items)} candidates")
                        appid = str(chosen.get("id") or chosen.get("appid") or "")
                        details = self._details(appid, ctx)
                        steam_match = self._build_match(appid, chosen, details)
                        steam_match.confidence = "High"
                        steam_match.score = score
                        steam_match.reason = f"Steam Store match score={score:.3f}"
                        return steam_match
            if not items:
                # Fuzzy fallback: Steam's own search returns nothing for misspelled titles
                # (e.g. "Skedule-I" finds nothing but "Schedule I" exists). Try single-character
                # edits of the query as Steam storesearch terms.
                fuzzy = fuzzy_variants(query)
                self.logger.info("STEAM", f"FUZZY_FALLBACK title=[{title}] query=[{query}] variants={len(fuzzy)}")
                for variant in fuzzy:
                    url = "https://store.steampowered.com/api/storesearch/?term=" + quote(variant) + "&cc=US&l=english"
                    data = self._request_json(url, ctx)
                    for item in (data.get("items") or [])[:100]:
                        appid = str(item.get("id") or item.get("appid") or "")
                        if appid and appid not in seen:
                            seen.add(appid)
                            items.append(item)
                    if items:
                        break
                if not items:
                    self.logger.info("STEAM", f"LOOKUP_NO_ITEMS title=[{title}] query=[{query}] variants={len(variants)} fuzzy={len(fuzzy)}")
                    return SteamMatch(found=False, source="steam_store", reason="No Steam Store search result")
            chosen, score = self._choose(items, query)
            if not chosen:
                # Surface close candidates as "did you mean?" so a misspelled filename
                # can still be matched by the user on the review screen.
                candidates = rank_candidates(query, items)
                self.logger.info("STEAM", f"LOOKUP_LOW_CONFIDENCE title=[{title}] query=[{query}] candidates={len(items)}")
                return SteamMatch(found=False, source="steam_store", reason="No confident Steam Store match", candidates=candidates[:5])
            appid = str(chosen.get("id") or chosen.get("appid") or "")
            details = self._details(appid, ctx)
            steam_match = self._build_match(appid, chosen, details)
            steam_match.confidence = "High" if score >= 0.95 else "Medium"
            steam_match.score = score
            steam_match.reason = f"Steam Store match score={score:.3f}"
            return steam_match
        except HTTPError as exc:
            self.logger.warning("STEAM", f"LOOKUP_HTTP_ERROR title=[{title}] code={exc.code}")
            return SteamMatch(found=False, source="steam_store", reason=f"Steam Store HTTP {exc.code}")
        # 2026-12-28: Added http.client.HTTPException to the caught exceptions. CannotSendRequest (a subclass) is
        # raised by the connection pool when reusing a stale socket that already has a request in flight. Without
        # this, a transient pool error propagated out of _lookup_store and crashed the entire verify operation,
        # leaving every game as "no Steam match found" in review. Now it degrades to a per-game miss instead.
        # 2026-12-29: Added RuntimeError to the caught exceptions. _request_json raises RuntimeError when Steam
        # rate-limits (HTTP 429). Without this, a rate limit on the first _lookup_store call escaped both
        # _lookup_store and lookup(), crashing the verify. Now it degrades to a per-game miss, and lookup()'s
        # retry loop (attempts 2-3) retries after the rate limit clears.
        except (http.client.HTTPException, RuntimeError, URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
            self.logger.warning("STEAM", f"LOOKUP_ERROR title=[{title}] error={type(exc).__name__}")
            return SteamMatch(found=False, source="steam_store", reason=f"Steam Store lookup failed: {type(exc).__name__}")

    def _query_variants(self, query, title, ctx):
        variants = []

        def add(value):
            value = " ".join(str(value).split()).strip()
            if value and value.casefold() not in {x.casefold() for x in variants}:
                variants.append(value)

        add(title)
        add(query)
        # A single short trailing number (e.g. "2") is more likely a sequel number than a version; only strip
        # multi-part versions (1.0, 1-2-3) or long build/date stamps (5+ digits) here.
        stripped = re.sub(r"\s+(?:v?\d+(?:[.\-_ ]+\d+)+|v?\d{5,}|build\s*\d+)\s*$", "", title, flags=re.I)
        add(stripped)
        add(re.sub(r"(?:fitgirl|tenoke|dodi|repack|portable)$", "", title, flags=re.I))
        # Release group at START of filename: "TENOKE-Game Title" → "Game Title"
        add(re.sub(r"^(?:fitgirl|tenoke|dodi|repack(?:ed|ing)?|reloaded|razor\s*1911|steam[\s._\-]*rip|steam[\s._\-]*rg|drm[\s._\-]*free|el[\s._\-]*amigos)[\s._\-]+", "", title, flags=re.I))
        # Crack-by credits: "CRACKED BY GROUP", "CRACK: GROUP", "CRACKED-BY GROUP", bare "CRACKED".
        add(re.sub(r"\s*(?:cracked?[-.\s]*(?:by|:|-)|crack:)\s+\S.*$|\s+cracked?\s*$", "", title, flags=re.I))
        add(re.sub(r"\d+[a-z]\d*[a-z]*$", "", title, flags=re.I))
        add(re.sub(r"\d{2,}$", "", title))
        if re.search(r"[A-Z][a-z]", title):
            add(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", title))
        # Only an uppercase "X" wedged between camelCase words (e.g. "BallXPit") is a separator; a lowercase
        # "x" inside an ordinary word (e.g. "Deluxe") must never be split.
        add(re.sub(r"([a-zA-Z0-9])X([A-Z])", r"\1 x \2", title))
        # Generic marketing/edition suffixes (not tied to any specific game) that Steam Store search often can't see past.
        edition_stripped = re.sub(r"\s*[:\-]?\s*(?:game of the year|goty|definitive|deluxe|ultimate|complete|enhanced|anniversary|remastered|director'?s cut)\s*(?:edition)?\s*$", " ", stripped, flags=re.I).strip()
        add(edition_stripped)
        # "&" and "and" are used interchangeably between filenames and official Steam titles.
        if re.search(r"\s&\s", title):
            add(re.sub(r"\s&\s", " and ", title))
        if re.search(r"\band\b", title, flags=re.I):
            add(re.sub(r"\band\b", "&", title, flags=re.I))
        # Sequels are indexed on Steam under either an Arabic or Roman numeral; try both forms.
        roman_variant = self._swap_trailing_numeral(edition_stripped)
        if roman_variant:
            add(roman_variant)
        # Steam Store search often fails on trailing subtitle/edition words it doesn't index; try shorter prefixes.
        # "Cities Skylines 2" was a real Steam name in this example — replaced with fictional "Stellar Squirrel 2"
        # per the no-real-game-names rule (see tools/validate_game_names.py deny list).
        # Stop at a numeral/roman-numeral word so sequels like "Stellar Squirrel 2" never get queried as the base title.
        words = stripped.split()
        for _ in range(3):
            if len(words) <= 2 or re.fullmatch(r"(?i)[ivxlcdm]+|\d+", words[-1]):
                break
            words = words[:-1]
            add(" ".join(words))
        # Acronym/abbreviation expansion: "AiO" -> "All in One", "VR" -> "Virtual Reality", etc.
        add(self._expand_acronyms(stripped))
        # Region / language tags appended by scene releases (MULTI5, USA, EUR, JAP, PAL, NTSC…) — strip them
        # so the bare title is queried instead of a tagged name Steam's index won't recognise.
        region_stripped = re.sub(r"\s+(?:multi\d{1,2}|usa|eur|jap|jpn|pal|ntsc)\s*$", "", stripped, flags=re.I)
        if region_stripped != stripped:
            add(region_stripped)
        # "X, The" -> "The X": scene releases often append ", The" at the end while Steam indexes under "The X".
        the_reorder = re.match(r"^(?P<rest>.+?),\s*the\s*$", stripped, flags=re.I)
        if the_reorder:
            add("The " + the_reorder.group("rest").strip())
        # "The X" -> "X, The": Steam Store search sometimes misses leading "The " titles; try both orders.
        the_prefix = re.match(r"^the\s+(.+)$", stripped, flags=re.I)
        if the_prefix:
            add(the_prefix.group(1).strip() + ", The")
        # Leading article stripping: Steam often indexes under the title without "The " / "A " / "An " prefix.
        leading_article = re.sub(r"^(?:the|a|an)\s+", "", stripped, flags=re.I).strip()
        if leading_article and leading_article != stripped:
            add(leading_article)
        # Leading edition/marketing words: "Ultimate Edition: Game Name" → "Game Name".
        edition_stripped_front = re.sub(r"^(?:ultimate|definitive|complete|enhanced|remastered|director'?s cut|game of the year|goty|deluxe|anniversary|collector'?s|gold|platinum)\s*(?:edition)?\s*[:\-]?\s*", "", stripped, flags=re.I).strip()
        if edition_stripped_front and edition_stripped_front != stripped:
            add(edition_stripped_front)
        # Subtitle stripping: "Game Name - Subtitle" → "Game Name". Steam often can't see past the subtitle.
        subtitle_stripped = re.sub(r"\s*[:\-|]\s*.+$", "", stripped).strip()
        if subtitle_stripped and subtitle_stripped != stripped:
            add(subtitle_stripped)
        # Try Steam autocomplete API for better suggestions
        autocomplete_variants = self._autocomplete_suggestions(query, ctx)
        for v in autocomplete_variants:
            add(v)
        return variants

    def _autocomplete_suggestions(self, query, ctx):
        """Get suggestions from Steam autocomplete API for better matching.

        Results are cached per-session to avoid repeated API calls for similar queries.
        """
        if not query or len(query) < 3:
            return []
        # Check session cache first
        cache_key = query.casefold()
        if cache_key in self._autocomplete_cache:
            self.logger.debug("STEAM", f"AUTOCOMPLETE_CACHE_HIT query=[{query}]")
            return self._autocomplete_cache[cache_key]
        try:
            if ctx:
                ctx.checkpoint()
            url = "https://store.steampowered.com/api/storesearch/?term=" + quote(query) + "&cc=US&l=english&use_autocomplete=1"
            data = self._request_json(url, ctx)
            suggestions = []
            for item in (data.get("items") or [])[:5]:
                name = str(item.get("name") or "").strip()
                if name and name.casefold() != query.casefold():
                    suggestions.append(name)
            if suggestions:
                self.logger.debug("STEAM", f"AUTOCOMPLETE query=[{query}] suggestions=[{' | '.join(suggestions)}]")
            # Cache the result (even empty list) to avoid repeat calls
            self._autocomplete_cache[cache_key] = suggestions
            return suggestions
        except Exception as exc:
            self.logger.debug("STEAM", f"AUTOCOMPLETE_FAILED query=[{query}] error={type(exc).__name__}")
            # Cache empty result to avoid retry
            self._autocomplete_cache[cache_key] = []
            return []

    def _choose(self, items, title):
        ranked = sorted(((self._score(title, str(item.get("name", ""))), item) for item in items), key=lambda row: row[0], reverse=True)
        if not ranked or ranked[0][0] < STORE_MATCH_MIN_SCORE:
            return None, 0.0
        return ranked[0][1], ranked[0][0]

    def _details(self, appid: str, ctx=None) -> dict:
        if not appid:
            return {}
        # Cache hit: return cached details if not expired
        now = time.monotonic()
        cached = _details_cache.get(appid)
        if cached and (now - cached[0]) < _DETAILS_CACHE_TTL_SECONDS:
            self.logger.debug("STEAM", f"DETAILS_CACHE_HIT appid={appid}")
            return cached[1]
        try:
            url = f"https://store.steampowered.com/api/appdetails?appids={quote(appid)}&cc=us&l=en"
            data = self._request_json(url, ctx)
            details = ((data.get(appid) or {}).get("data") or {}) if isinstance(data, dict) else {}
            # Cache the response (even empty) to avoid repeat network calls
            _details_cache[appid] = (now, details)
            return details
        except CancellationError:
            raise
        except Exception as exc:
            self.logger.debug("STEAM", f"DETAILS_FAILED appid={appid} error={type(exc).__name__}")
            return {}

    def _steam_tags(self, details, appid=""):
        """Steam's user tags for an app, or [] with a WARNING saying where they should have come from.

        Steam does not serve user tags through the store API at all. Measured against the live endpoint on
        2026-10-04, appdetails returned 36 keys for appid 55555 and 38 for 66666, and `tags` was in neither:
        the tags on a store page are community-curated and rendered into that page's HTML, while the payload
        carries genres, categories, content_descriptors, ratings, supported_languages and the rest. Reading them
        from storesearch, which carries no tags either, and then from appdetails both therefore yield [], and
        the note that claimed appdetails sent them described a shape this endpoint never returns - which is how
        an empty tag list survived nine releases looking exactly like a game that genuinely has none.

        Both shapes are still parsed, so a source that does carry the field would work without touching this
        file, and Steam sends tags in popularity order, so a caller showing the first few shows the ones that
        best describe the game. The absence is the part that used to be invisible, so it is logged.
        """
        raw = details.get("tags") if isinstance(details, dict) else None
        if isinstance(raw, dict):
            return self._tag_names(raw.values(), appid)
        if isinstance(raw, list):
            return self._tag_names((item.get("name") for item in raw if isinstance(item, dict)), appid)
        self._warn_tags_unavailable(appid)
        return []

    def _tag_names(self, names, appid=""):
        """One tag list from any iterable of names, dropping the blanks that would render as an empty chip."""
        tags = [name for name in (str(value or "").strip() for value in names) if name]
        if tags and not self._reported_tags:
            self._reported_tags = True
            self.logger.info("STEAM", f"TAGS_PRESENT source=[steam_appdetails] field=[tags] appid={appid or '-'}")
        return tags

    def _warn_tags_unavailable(self, appid=""):
        """Say once that the source in use has no tag field, so an empty list stops meaning two things."""
        if self._warned_no_tags:
            return
        self._warned_no_tags = True
        self.logger.warning("STEAM", f"TAGS_UNAVAILABLE source=[steam_appdetails] field=[tags] appid={appid or '-'}; this payload has no tags field, so every game matched from it gets an empty tag list. Genres and categories come from the same payload and are unaffected. Steam serves user tags on the store page itself, which this app does not read.")

    def _build_match(self, appid, chosen, details):
        genres = [x.get("description", "") for x in details.get("genres", []) if x.get("description")]
        cats = [x.get("description", "") for x in details.get("categories", []) if x.get("description")]
        tags = self._steam_tags(details, appid)
        developers = ", ".join(details.get("developers") or [])
        publishers = ", ".join(details.get("publishers") or [])
        asset_urls = {key: details.get(key) for key in ("header_image", "capsule_image", "capsule_imagev5", "library_capsule", "library_hero", "library_logo", "icon") if details.get(key)}
        asset_urls.setdefault("library_capsule", f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg")
        return SteamMatch(
            found=True,
            appid=appid,
            name=details.get("name") or chosen.get("name") or "",
            genres=genres,
            categories=cats,
            description=details.get("short_description") or details.get("about_the_game") or "",
            tags=tags,
            release_date=(details.get("release_date") or {}).get("date", ""),
            confidence="High",
            source="steam_store",
            reason="Steam Store match",
            developer=developers,
            publisher=publishers,
            artwork_url=details.get("library_capsule") or f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
            asset_urls=asset_urls,
        )

    def _mock(self, title):
        # Deterministic offline fixture used ONLY by --mock mode (no network).
        # Production code queries the live Steam Store API at runtime — no game
        # names or AppIDs are hardcoded in any production path. These five
        # entries let the app be tested without hitting Steam's servers.
        # Game names and AppIDs are fictional and do not correspond to any real Steam products.
        data = {
            "alphaforge": ("100001", "Alpha Forge"),
            "betavoyager": ("100002", "Beta Voyager"),
            "gammaquest": ("100003", "Gamma Quest"),
            "deltarealm": ("100003", "Delta Realm"),
            "deltarealmincremental": ("100003", "Delta Realm"),
            # Replaced a real Steam game name with fictional "Nebula Online" per the
            # no-real-game-names rule (see tools/validate_game_names.py deny list).
            "nebulaonline": ("100004", "Nebula Online"),
            "cosmiccat": ("100005", "Cosmic Cat Colony"),
            "neonnexus": ("100006", "Neon Nexus"),
            "stellarempires": ("100007", "Stellar Empires"),
            "dimensiondrift": ("100008", "Dimension Drift"),
            "pixelpirates": ("100009", "Pixel Pirates"),
        }
        appid, name = data.get(identity_key(title), ("", ""))
        steam_match = SteamMatch(bool(appid), appid, name, ["Simulation"], ["Single-player"], "Mock Steam metadata", ["Simulation"], "", "High" if appid else "Low", "mock", "Deterministic fixture" if appid else "No fixture")
        steam_match.score = 1.0 if appid else 0.0
        return steam_match
