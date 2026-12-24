"""Binary GET requests for the native package and lock-file clients.

Local files stay local. HTTP(S) uses the system's libcurl, or PCC's own client
for plain HTTP where there is none, and a private temporary directory. Only the
response body is exposed to the consumer. ``url2pathname`` and ``pathname2url``
are CPython's.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import urllib.parse
from urllib.error import URLError
from urllib.parse import quote, unquote, urlsplit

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


def _is_local_authority(authority, resolve):
    # Compare hostnames
    if not authority or authority == 'localhost':
        return True
    import socket
    try:
        hostname = socket.gethostname()
    except (socket.gaierror, AttributeError):
        pass
    else:
        if authority == hostname:
            return True
    # Compare IP addresses
    if not resolve:
        return False
    try:
        address = socket.gethostbyname(authority)
    except (socket.gaierror, AttributeError, UnicodeEncodeError):
        return False
    try:
        return address in socket.gethostbyname_ex('localhost')[2] + socket.gethostbyname_ex(hostname)[2]
    except socket.gaierror:
        return address == socket.gethostbyname('localhost')


def url2pathname(url, *, require_scheme=False, resolve_host=False):
    """Convert the given file URL to a local file system path.

    The 'file:' scheme prefix must be omitted unless *require_scheme*
    is set to true.

    The URL authority may be resolved with gethostbyname() if
    *resolve_host* is set to true.
    """
    if not require_scheme:
        url = 'file:' + url
    scheme, authority, url = urlsplit(url)[:3]  # Discard query and fragment.
    if scheme != 'file':
        raise URLError("URL is missing a 'file:' scheme")
    if os.name == 'nt':
        if authority[1:2] == ':':
            # e.g. file://c:/file.txt
            url = authority + url
        elif not _is_local_authority(authority, resolve_host):
            # e.g. file://server/share/file.txt
            url = '//' + authority + url
        elif url[:3] == '///':
            # e.g. file://///server/share/file.txt
            url = url[1:]
        else:
            if url[:1] == '/' and url[2:3] in (':', '|'):
                # Skip past extra slash before DOS drive in URL path.
                url = url[1:]
            if url[1:2] == '|':
                # Older URLs use a pipe after a drive letter
                url = url[:1] + ':' + url[2:]
        url = url.replace('/', '\\')
    elif not _is_local_authority(authority, resolve_host):
        raise URLError("file:// scheme is supported only on localhost")
    encoding = sys.getfilesystemencoding()
    errors = sys.getfilesystemencodeerrors()
    return unquote(url, encoding=encoding, errors=errors)


def pathname2url(pathname, *, add_scheme=False):
    """Convert the given local file system path to a file URL.

    The 'file:' scheme prefix is omitted unless *add_scheme*
    is set to true.
    """
    if os.name == 'nt':
        pathname = pathname.replace('\\', '/')
    encoding = sys.getfilesystemencoding()
    errors = sys.getfilesystemencodeerrors()
    scheme = 'file:' if add_scheme else ''
    drive, root, tail = os.path.splitroot(pathname)
    if drive:
        # First, clean up some special forms. We are going to sacrifice the
        # additional information anyway
        if drive[:4] == '//?/':
            drive = drive[4:]
            if drive[:4].upper() == 'UNC/':
                drive = '//' + drive[4:]
        if drive[1:] == ':':
            # DOS drive specified. Add three slashes to the start, producing
            # an authority section with a zero-length authority, and a path
            # section starting with a single slash.
            drive = '///' + drive
        drive = quote(drive, encoding=encoding, errors=errors, safe='/:')
    elif root:
        # Add explicitly empty authority to absolute path. If the path
        # starts with exactly one slash then this change is mostly
        # cosmetic, but if it begins with two or more slashes then this
        # avoids interpreting the path as a URL authority.
        root = '//' + root
    tail = quote(tail, encoding=encoding, errors=errors)
    return scheme + drive + root + tail
