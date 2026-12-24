"""Binary GET requests for the native package and lock-file clients.

Local files stay local. HTTP(S) uses the system's libcurl, or PCC's own client
for plain HTTP where there is none, and a private temporary directory. Only the
response body is exposed to the consumer.
"""

from __future__ import annotations

import io
import os
import tempfile
import urllib.parse

from pcc.extern import c_int64, c_obj, extern


_download = extern(
    "py_http_request_to_file", (c_obj, c_obj, c_obj, c_int64), c_int64
)


class Request:
    def __init__(self, url, data=None, headers=None, *, method=None):
        self.full_url = url.strip()
        if not urllib.parse.urlparse(self.full_url).scheme:
            raise ValueError("unknown url type: " + repr(self.full_url))
        self.data = data
        self.method = method
        self.headers = {}
        if headers:
            for key, value in headers.items():
                self.add_header(key, value)

    def get_full_url(self):
        return self.full_url

    def get_method(self):
        if self.method:
            return self.method
        return "POST" if self.data is not None else "GET"

    def add_header(self, key, value):
        self.headers[key.capitalize()] = value

    def get_header(self, key, default=None):
        return self.headers.get(key, default)

    def header_items(self):
        return list(self.headers.items())


def _header_lines(request):
    lines = []
    for key, value in request.header_items():
        if not key:
            raise ValueError("empty HTTP header name")
        for char in key:
            if not ("a" <= char <= "z" or "A" <= char <= "Z" or "0" <= char <= "9"
                    or char in "!#$%&'*+-.^_|~\x60"):
                raise ValueError("invalid HTTP header name")
        if "\r" in value or "\n" in value or "\x00" in value:
            raise ValueError("invalid HTTP header value")
        lines.append(key + ": " + value)
    return lines


def _local_path(path):
    """The file system path of the path of a file: URL."""
    if os.name == "nt":
        if path[:1] == "/" and path[2:3] == ":":
            path = path[1:]
        path = path.replace("/", "\\")
    return urllib.parse.unquote(path)


def urlopen(url, data=None, timeout=None, *, context=None):
    """Open a local file or fetch an HTTP(S) body for binary reads."""
    request = url if isinstance(url, Request) else Request(url)
    if data is not None or request.data is not None or request.get_method() != "GET":
        raise NotImplementedError("urlopen supports GET requests")
    if context is not None:
        raise NotImplementedError("custom TLS contexts are not supported")
    address = request.get_full_url().partition("#")[0]
    parts = urllib.parse.urlparse(address)
    if parts.scheme == "file":
        if parts.netloc.lower() not in ("", "localhost"):
            raise OSError("file not on local host")
        return open(_local_path(parts.path), "rb")
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise OSError("unsupported URL")
    if "\r" in address or "\n" in address or "\x00" in address:
        raise ValueError("invalid URL")
    lines = _header_lines(request)
    timeout_ms = 0
    if timeout is not None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        timeout_ms = max(1, int(timeout * 1000))
    # POSIX keeps the open descriptor live after removing the directory.
    # The same context cleans up an incomplete or failed transfer.
    with tempfile.TemporaryDirectory(prefix="pcc-url-") as directory:
        body = os.path.join(directory, "body")
        status = _download(address, body, lines, timeout_ms)
        if status != 0:
            raise OSError("HTTP request failed: " + str(status))
        if os.name == "nt":
            # Windows does not remove a file that is open.
            with open(body, "rb") as stream:
                return io.BytesIO(stream.read())
        return open(body, "rb")
