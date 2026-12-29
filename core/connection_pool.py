"""HTTP/HTTPS connection pool with keep-alive for Steam API calls.

Reuses TCP/TLS connections across requests, eliminating connection overhead
(~50-100ms per request). Maintains separate pools per host.

Extracted from services/steam_service.py so the connection-management concern
lives in its own module instead of being embedded in SteamService.
"""

from __future__ import annotations

import http.client
import threading
from urllib.parse import urlsplit


class PooledHeaders:
    """Case-insensitive header mapping built from http.client's list of pairs.

    http.client.response.getheaders() returns [(name, value), ...]. Callers such as
    SteamService expect a mapping with .get(), so wrap the list here. Header name
    lookup is case-insensitive per RFC 7230, and get_all() returns every value for
    a name in case a header is repeated (e.g. Set-Cookie).
    """

    def __init__(self, pairs):
        self._pairs = list(pairs or [])
        self._by_name = {}
        for name, value in self._pairs:
            self._by_name.setdefault(name.lower(), value)

    def get(self, name, default=None):
        return self._by_name.get(name.lower(), default)

    def __getitem__(self, name):
        try:
            return self._by_name[name.lower()]
        except KeyError as err:
            raise KeyError(name) from err

    def get_all(self, name):
        return [value for n, value in self._pairs if n.lower() == name.lower()]

    def __iter__(self):
        return iter(self._by_name)

    def __len__(self):
        return len(self._by_name)

    def items(self):
        return list(self._pairs)


class _ConnectionPool:
    """HTTP/HTTPS connection pool with keep-alive for Steam API calls.

    Reuses TCP/TLS connections across requests, eliminating connection overhead
    (~50-100ms per request). Maintains separate pools per host.
    """

    # Errors from http.client that indicate a stale pooled socket. Retried once
    # on a fresh connection. Non-idempotent failures (TLS, protocol, response
    # processing) are not retried.
    _RETRYABLE = (
        ConnectionAbortedError,
        ConnectionResetError,
        BrokenPipeError,
        http.client.CannotSendRequest,
        FileNotFoundError,
    )
    try:
        from http.client import RemoteDisconnected

        _RETRYABLE = _RETRYABLE + (RemoteDisconnected,)
    except ImportError:
        pass

    # Max attempts per request (1 initial + N retries). Only _RETRYABLE errors
    # trigger a retry; other errors fail immediately.
    _MAX_RETRY_ATTEMPTS = 2

    def __init__(self, max_connections=4, timeout=15):
        self._pools = {}  # host -> list of available connections
        self._in_use = {}  # host -> set of in-use connections
        self._max_connections = max_connections
        self._timeout = timeout
        self._lock = threading.Lock()

    def _get_connection(self, host, use_ssl):
        """Get a connection from the pool or create a new one."""
        with self._lock:
            pool = self._pools.setdefault(host, [])
            in_use = self._in_use.setdefault(host, set())

            # Try to reuse an existing connection. Stale connections (server closed
            # the idle socket) are detected on use: request() closes the connection
            # and does not return it to the pool, so the next request builds a new
            # one. Deliberately do not invalidate a healthy socket just to check it
            # - that defeated keep-alive and forced a new TCP connection every time.
            while pool:
                conn = pool.pop()
                if conn not in in_use:
                    in_use.add(conn)
                    return conn

            # Create new connection
            conn = http.client.HTTPSConnection(host, timeout=self._timeout) if use_ssl else http.client.HTTPConnection(host, timeout=self._timeout)
            in_use.add(conn)
            return conn

    def _release_connection(self, host, conn):
        """Return a connection to the pool."""
        with self._lock:
            in_use = self._in_use.get(host, set())
            if conn in in_use:
                in_use.remove(conn)
                pool = self._pools.setdefault(host, [])
                if len(pool) < self._max_connections:
                    pool.append(conn)
                else:
                    # Pool full, close the connection
                    try:
                        conn.close()
                    except Exception:
                        pass

    def request(self, method, url, headers=None, body=None):
        """Make an HTTP request using a pooled connection."""
        parsed = urlsplit(url)
        host = parsed.netloc
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        use_ssl = parsed.scheme == "https"
        conn = self._get_connection(host, use_ssl)

        class PooledResponse:
            def __init__(self, status, data, headers):
                self.status = status
                self._data = data
                self.headers = PooledHeaders(headers)

            def read(self):
                return self._data

            def getcode(self):
                return self.status

            def info(self):
                return self.headers

        try:
            # Retry once only when the pooled socket has gone stale (server closed
            # the idle connection). Other failures — TLS, protocol, response
            # processing — are not retried: a non-idempotent method must not be
            # replayed after the server may already have received it.
            ok = False
            for attempt in range(self._MAX_RETRY_ATTEMPTS):
                try:
                    conn.request(method, path, body=body, headers=headers or {})
                    response = conn.getresponse()
                    data = response.read()
                    ok = True
                    return PooledResponse(response.status, data, response.getheaders())
                except self._RETRYABLE:
                    # Connection failed, don't return it to pool
                    try:
                        conn.close()
                    except Exception:
                        pass
                    with self._lock:
                        in_use = self._in_use.get(host, set())
                        in_use.discard(conn)
                    if attempt == 0:
                        conn = self._get_connection(host, use_ssl)
                    else:
                        raise
        finally:
            # Only release connections that were used successfully. Failed
            # connections are closed and discarded so they don't circulate
            # back into the pool and cause every subsequent request to fail.
            try:
                if ok:
                    self._release_connection(host, conn)
                else:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    with self._lock:
                        in_use = self._in_use.get(host, set())
                        in_use.discard(conn)
            except Exception:
                pass

    def close_all(self):
        """Close all pooled connections."""
        with self._lock:
            for pool in self._pools.values():
                for conn in pool:
                    try:
                        conn.close()
                    except Exception:
                        pass
            for in_use_set in self._in_use.values():
                for conn in in_use_set:
                    try:
                        conn.close()
                    except Exception:
                        pass
            self._pools.clear()
            self._in_use.clear()


# Module-level pool shared across SteamService instances
_SHARED_POOL = _ConnectionPool()
