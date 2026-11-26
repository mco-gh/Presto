# A tiny HTTP/1.1 client that keeps its HTTPS connections open.
#
# urequests opens a new TLS connection for every request, and on the
# Presto's RP2350 each TLS handshake costs on the order of a second, all of
# it time the touch screen can't respond. Spotify's servers keep connections
# alive, so re-using one socket per host makes each call much cheaper.

import socket

try:
    import ssl
except ImportError:  # pragma: no cover
    import ussl as ssl

from pp.compat import ticks_ms, ticks_diff

TIMEOUT_S = 10
IDLE_CLOSE_MS = 50000   # servers drop idle connections; don't trust older ones


def _wrap(sock, host):
    ctx_cls = getattr(ssl, "SSLContext", None)
    if ctx_cls is not None:
        proto = getattr(ssl, "PROTOCOL_TLS_CLIENT", 0)
        ctx = ctx_cls(proto)
        if hasattr(ssl, "CERT_NONE"):
            ctx.verify_mode = ssl.CERT_NONE
        return ctx.wrap_socket(sock, server_hostname=host)
    return ssl.wrap_socket(sock, server_hostname=host)


class Conn:
    def __init__(self, host):
        self.host = host
        self.sock = None
        self.used_at = 0

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def _connect(self):
        ai = socket.getaddrinfo(self.host, 443, 0, socket.SOCK_STREAM)[0]
        s = socket.socket(ai[0], socket.SOCK_STREAM, ai[2])
        try:
            s.settimeout(TIMEOUT_S)
            s.connect(ai[-1])
            self.sock = _wrap(s, self.host)
        except Exception:
            s.close()
            raise

    def request(self, method, path, body=None, headers=None):
        """Returns (status, body_bytes). Retries once on a stale socket."""
        if self.sock and ticks_diff(ticks_ms(), self.used_at) > IDLE_CLOSE_MS:
            self.close()
        reused = self.sock is not None
        try:
            if not self.sock:
                self._connect()
            return self._exchange(method, path, body, headers)
        except OSError:
            self.close()
            if not reused:
                raise
        # the server had quietly closed the old connection: one fresh try
        self._connect()
        try:
            return self._exchange(method, path, body, headers)
        except OSError:
            self.close()
            raise

    def _exchange(self, method, path, body, headers):
        if isinstance(body, str):
            body = body.encode()
        lines = ["%s %s HTTP/1.1" % (method, path), "Host: " + self.host,
                 "Connection: keep-alive", "Accept-Encoding: identity",
                 "User-Agent: Presto"]
        for k, v in (headers or {}).items():
            lines.append("%s: %s" % (k, v))
        if body is not None or method in ("POST", "PUT"):
            lines.append("Content-Length: %d" % len(body or b""))
        head = ("\r\n".join(lines) + "\r\n\r\n").encode()
        s = self.sock
        s.write(head + body if body else head)

        status_line = s.readline()
        if not status_line:
            raise OSError("connection closed")
        status = int(status_line.split(None, 2)[1])
        length = None
        chunked = False
        close = False
        while True:
            line = s.readline()
            if not line:
                raise OSError("connection closed")
            if line == b"\r\n":
                break
            k, _, v = line.decode().partition(":")
            k = k.strip().lower()
            v = v.strip()
            if k == "content-length":
                length = int(v)
            elif k == "transfer-encoding" and "chunked" in v.lower():
                chunked = True
            elif k == "connection" and v.lower() == "close":
                close = True

        if method == "HEAD" or status in (204, 304) or 100 <= status < 200:
            data = b""
        elif chunked:
            parts = []
            while True:
                size_line = s.readline()
                if not size_line:
                    raise OSError("connection closed")
                size = int(size_line.split(b";")[0].strip(), 16)
                if size == 0:
                    while s.readline() not in (b"\r\n", b""):
                        pass   # trailers
                    break
                parts.append(self._read_exact(size))
                s.readline()   # CRLF after each chunk
            data = b"".join(parts)
        elif length is not None:
            data = self._read_exact(length)
        else:
            parts = []
            while True:
                chunk = s.read(4096)
                if not chunk:
                    break
                parts.append(chunk)
            data = b"".join(parts)
            close = True

        if close:
            self.close()
        else:
            self.used_at = ticks_ms()
        return status, data

    def _read_exact(self, n):
        buf = bytearray(n)
        mv = memoryview(buf)
        got = 0
        while got < n:
            k = self.sock.readinto(mv[got:])
            if not k:
                raise OSError("connection closed")
            got += k
        return bytes(buf)


class Pool:
    """One kept-alive connection per host."""

    def __init__(self):
        self.conns = {}

    def request(self, method, url, body=None, headers=None):
        if not url.startswith("https://"):
            raise ValueError("https only: " + url)
        rest = url[8:]
        slash = rest.find("/")
        host, path = (rest, "/") if slash < 0 else (rest[:slash], rest[slash:])
        conn = self.conns.get(host)
        if conn is None:
            conn = self.conns[host] = Conn(host)
        return conn.request(method, path, body, headers)

    def close(self):
        for c in self.conns.values():
            c.close()
