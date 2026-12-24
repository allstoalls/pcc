"""Exercise the URL operations used by the package index and uv lock clients."""

import os
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from pcc.stdlib import _pcc_url_client as request
from pcc.stdlib.urllib import parse


@pytest.mark.parametrize("url", [
    "https://example.test/files/test.whl#sha256=a%2Bb&sha256=c&descr=a+b",
    "file:///one%20two#", "test.whl", "a?x=2#x=3#4", "#a=&b&c=",
])
def test_owned_fragment_and_query_match_package_client(url):
    expected = urllib.parse.urldefrag(url)
    actual = parse.urldefrag(url)
    assert tuple(actual) == tuple(expected)
    assert actual.geturl() == expected.geturl()
    for blank in (False, True):
        assert parse.parse_qs(actual.fragment, keep_blank_values=blank) == (
            urllib.parse.parse_qs(expected.fragment, keep_blank_values=blank)
        )


def test_request_headers_and_local_file(tmp_path):
    path = tmp_path / "local payload"
    path.write_bytes(b"a\x00bc")
    url = path.as_uri()
    headers = {"Accept": "text/html", "User-Agent": "pcc-owned-acquire/1"}
    expected = urllib.request.Request(url, headers=headers)
    actual = request.Request(url, headers=headers)
    assert actual.header_items() == expected.header_items()
    assert actual.get_method() == expected.get_method()
    with request.urlopen(actual, timeout=20) as stream:
        assert stream.read(2) == b"a\x00"
        assert stream.read() == b"bc"
    assert stream.closed
    with pytest.raises(OSError):
        request.urlopen("file://remote.invalid/path")
    with pytest.raises(ValueError):
        request.urlopen(request.Request("https://example.test/", headers={"A": "x\r\nB: y"}))
    with pytest.raises(NotImplementedError):
        request.urlopen("https://example.test/", data=b"x")


def test_request_fails_closed_and_cleans_up(tmp_path, monkeypatch):
    calls = []

    def fail(url, destination, lines, timeout_ms):
        calls.append((url, destination, lines, timeout_ms))
        with open(destination, "wb") as stream:
            stream.write(b"incomplete")
        return -14

    monkeypatch.setattr(request, "_download", fail)
    with pytest.raises(OSError):
        request.urlopen(request.Request("https://example.test/x#y", headers={"Accept": "a"}),
                        timeout=0.25)
    [(url, path, lines, timeout_ms)] = calls
    assert (url, lines, timeout_ms) == ("https://example.test/x", ["Accept: a"], 250)
    assert not os.path.exists(os.path.dirname(path))


_PROGRAM = """\
import _pcc_url_client as request
import urllib.parse
import sys

def fetch(url):
    clean, fragment = urllib.parse.urldefrag(url)
    print(urllib.parse.parse_qs(fragment).get("sha256"))
    req = request.Request(clean, headers={"User-Agent": "pcc-owned-acquire/1", "Accept": "text/html"})
    with request.urlopen(req, timeout=3) as response:
        print(response.read(2), response.read(), response.read(1))

fetch(sys.argv[1])
fetch(sys.argv[2])
try:
    fetch(sys.argv[2] + "/missing")
except OSError:
    print("not found")
"""


def test_owned_urlopen_native_against_cpython(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    from scripts.verify_nolibpython import check_native_linkage

    seen = []
    payload = tmp_path / "a b.bin"
    payload.write_bytes(b"a\x00b\xffc")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers["User-Agent"], self.headers["Accept"]))
            if self.path != "/payload":
                self.send_error(404)
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(payload.read_bytes())

        def log_message(self, *args):
            pass

    program = tmp_path / "fetch.py"
    program.write_text(_PROGRAM)
    counterpart = tmp_path / "cpython_fetch.py"
    counterpart.write_text(_PROGRAM.replace("import _pcc_url_client as", "from urllib import"))
    exe = tmp_path / "fetch"
    compile_python(str(program), str(exe), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    check_native_linkage(exe)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        args = [payload.as_uri() + "#sha256=a%2Bb&sha256=b", f"http://127.0.0.1:{server.server_port}/payload"]
        env = dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1", TMPDIR=str(tmp_path))
        try:
            reference = subprocess.run([sys.executable, str(counterpart), *args], env=env,
                                       capture_output=True, timeout=10)
            result = subprocess.run([str(exe), *args], env=dict(env, PATH=""),
                                    capture_output=True, timeout=10)
        finally:
            server.shutdown()
            thread.join(timeout=5)
    assert reference.returncode == 0, reference.stderr
    assert result.returncode == 0, result.stderr
    assert (result.stdout, result.stderr) == (reference.stdout, reference.stderr)
    assert seen == [(path, "pcc-owned-acquire/1", "text/html")
                    for path in ("/payload", "/payload/missing")] * 2
    assert not list(tmp_path.glob("pcc-url-*"))
