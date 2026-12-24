"""http.client, http.server and the cookies over loopback sockets, run by
CPython and by pcc."""
import base64
import gzip
import http
import http.client
import http.cookiejar
import http.cookies
import http.server
import io
import os
import re
import socket
import sys
import tempfile
import threading
import urllib.request


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Test/1"
    sys_version = ""

    def log_message(self, format, *args):
        self.server.lines.append(format % args)

    def date_time_string(self, timestamp=None):
        return "Thu, 01 Jan 1970 00:00:00 GMT"

    def answer(self, status, body, **headers):
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        if "Transfer_Encoding" not in headers:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        if self.path == "/chunks":
            self.answer(200, b"5\r\nhello\r\n7;name=value\r\n, world\r\n0\r\nTrailer: yes\r\n\r\n",
                        Transfer_Encoding="chunked")
        elif self.path == "/missing":
            self.send_error(404, explain="It is <gone>")
        elif self.path == "/moved":
            self.answer(302, b"", Location="/")
        elif self.path == "/close":
            self.answer(200, b"last", Connection="close")
        elif self.path == "/short":
            self.send_response(200)
            self.send_header("Content-Length", "10")
            self.end_headers()
            self.wfile.write(b"few")
            self.close_connection = True
        elif self.path == "/cookies":
            self.send_response(200)
            self.send_header("Set-Cookie", "a=1; Path=/")
            self.send_header("Set-Cookie", 'b="two words"; Path=/; HttpOnly; Max-Age=100')
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            text = f"{self.command} {self.path} {self.request_version} {self.headers.get('X-Test')}"
            self.answer(200, text.encode(), X_One="1", Content_Type="text/plain; charset=utf-8")

    do_HEAD = do_GET

    def do_POST(self):
        if self.headers.get("Transfer-Encoding") == "chunked":
            data = b""
            while size := int(self.rfile.readline(), 16):
                data += self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
        else:
            data = self.rfile.read(int(self.headers["Content-Length"]))
        self.answer(201, data[::-1], X_Type=self.headers.get("Content-Type", "none"))


def serve(kind, handler, function):
    server = kind(("127.0.0.1", 0), handler)
    server.lines = []
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        function(server.server_address[1])
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    return server.lines


def attempt(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except Exception as error:
        return type(error).__name__, str(error)


def client(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request("GET", "/first?x=1", headers={"X-Test": "value"})
    with connection.getresponse() as response:
        print(response.status, response.reason, response.version, response.getheader("x-one"),
              response.getheader("no", 5))
        print(response.getheaders(), response.msg["Content-Type"], response.headers.get_content_charset())
        print(response.read(4), response.peek(3)[:3], response.read1(3), response.readline(), response.isclosed(),
              response.closed)
    print(response.closed, attempt(response.read))
    connection.request("HEAD", "/head")
    response = connection.getresponse()
    print(response.status, response.length, response.read())
    connection.request("GET", "/chunks")
    response = connection.getresponse()
    print(response.chunked, response.read(3), response.read(), response.headers["Transfer-Encoding"])
    connection.request("GET", "/chunks")
    buffer = bytearray(20)
    response = connection.getresponse()
    print(response.readinto(buffer), buffer)
    connection.request("POST", "/", body="caf\u00e9", headers={"Content-Type": "text/x"})
    response = connection.getresponse()
    print(response.status, response.reason, response.getheader("X-Type"), response.read())
    connection.request("POST", "/", body=iter([b"one", b"", b"two"]), encode_chunked=True,
                       headers={"Transfer-Encoding": "chunked"})
    print(connection.getresponse().read())
    connection.request("POST", "/", body=io.BytesIO(b"from a file"))
    print(connection.getresponse().read())
    connection.request("GET", "/missing")
    response = connection.getresponse()
    print(response.status, response.reason, response.read().decode())
    connection.request("DELETE", "/")
    response = connection.getresponse()
    print(response.status, response.reason, len(response.read()) > 100)
    connection.close()
    connection.request("GET", "/close")
    response = connection.getresponse()
    print(response.will_close, response.read(), connection.sock)
    connection.request("GET", "/short")
    print(attempt(connection.getresponse().read))
    connection.close()
    connection.request("GET", "/again")
    print(attempt(connection.request, "GET", "/twice"), connection.getresponse().read())
    connection.close()
    connection.putrequest("GET", "/by-hand", skip_host=True, skip_accept_encoding=True)
    connection.putheader("Host", "here", "there")
    connection.putheader("X-Test", 5)
    connection.endheaders()
    print(connection.getresponse().read())
    print(attempt(connection.putrequest, "GET", "/with space"), attempt(connection.putrequest, "G ET\n", "/"))
    connection.close()
    connection.putrequest("GET", "/")
    print(attempt(connection.putheader, "Bad\nname", "x"), attempt(connection.putheader, "Name", "bad\r\nvalue"))
    connection.close()
    print(attempt(connection.getresponse), attempt(http.client.HTTPConnection, "host:port"))
    print(http.client.HTTPConnection("[::1]:80").host, http.client.HTTPConnection("name").port)
    print(issubclass(http.client.HTTPSConnection, http.client.HTTPConnection), http.client.HTTPSConnection("name").port)


def raw(port):
    for request in (b"GET / HTTP/1.0\r\n\r\n", b"GET /\r\n", b"BAD\r\n\r\n", b"GET / HTTP/9.x\r\n\r\n",
                    b"GET / HTTP/2.0\r\n\r\n",
                    b"GET / HTTP/1.1\r\nExpect: 100-continue\r\nConnection: close\r\n\r\n",
                    b"GET /" + b"a" * 65540 + b" HTTP/1.1\r\n\r\n", b"GET //twice HTTP/1.0\r\n\r\n",
                    b"GET / HTTP/1.1\r\n" + b"A: b\r\n" * 200 + b"\r\n"):
        with socket.create_connection(("127.0.0.1", port)) as sock:
            sock.sendall(request)
            sock.shutdown(socket.SHUT_WR)
            with sock.makefile("rb") as file:
                answer = file.read()
            print(request[:20], answer[:300], len(answer))


class Broken(http.server.BaseHTTPRequestHandler):
    answers = iter([b"", b"HTTP/1.1 OK\r\n\r\n", b"nothing\r\n", b"HTTP/1.1 200 OK\r\nContent-Length: -5\r\n\r\nabc",
                    b"HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nxyz\r\n",
                    b"HTTP/1.1 200 " + b"a" * 70000, b"HTTP/1.0 204 No\r\n\r\n",
                    b"HTTP/1.1 304 Same\r\nContent-Length: 9\r\n\r\n"])

    def handle(self):
        self.rfile.readline()
        self.wfile.write(next(self.answers))


def broken(port):
    for _ in range(8):
        connection = http.client.HTTPConnection("127.0.0.1", port)
        connection.request("GET", "/")
        try:
            with connection.getresponse() as response:
                print(response.status, response.length, response.reason, attempt(response.read))
        except (http.client.HTTPException, ConnectionError) as error:
            print(type(error).__name__, error, type(error).__mro__[1].__name__)
        connection.close()


def files():
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, "page.html"), "w") as file:
            file.write("<p>page</p>")
        with open(os.path.join(folder, "data.tar.gz"), "wb") as file:
            file.write(gzip.compress(b"x"))
        os.mkdir(os.path.join(folder, "sub & more"))
        os.utime(os.path.join(folder, "page.html"), (1000000000, 1000000000))

        class Files(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args):
                super().__init__(*args, directory=folder)

            def log_message(self, format, *args):
                self.server.lines.append(format % args)

        def ask(port):
            connection = http.client.HTTPConnection("127.0.0.1", port)
            for name, headers in (("/page.html", {}), ("/", {}), ("/sub%20%26%20more", {}), ("/no", {}),
                                  ("/data.tar.gz", {}),
                                  ("/page.html", {"If-Modified-Since": "Sun, 09 Sep 2001 01:46:40 GMT"}),
                                  ("/../../page.html?query#part", {}), ("/page.html/", {})):
                connection.request("GET", name, headers=headers)
                response = connection.getresponse()
                body = response.read()
                shown = [(key, value) for key, value in response.getheaders() if key not in ("Date", "Server")]
                print(name, response.status, shown if name != "/data.tar.gz" else shown[0],
                      body.decode("latin-1")[:400] if name != "/data.tar.gz" else "")
                connection.close()
        for line in serve(http.server.ThreadingHTTPServer, Files, ask):
            print(line)


def cookies():
    jar = http.cookies.SimpleCookie()
    jar["name"] = "value"
    jar["name"]["path"] = "/"
    jar["name"]["max-age"] = 10
    jar["name"]["secure"] = True
    jar["name"]["samesite"] = "Lax"
    jar["other"] = 'quoted "text"; \u00e9'
    print(jar)
    print(repr(jar), jar["name"].OutputString(), jar.output(attrs=["path"], header="Cookie:"))
    print(jar.js_output())
    loaded = http.cookies.SimpleCookie('a=1; b="x\\"y\\073"; Path=/; $Version=1; d=4')
    print(loaded, loaded["b"].value, loaded["b"].coded_value)
    print(attempt(jar.__setitem__, "bad name", "x"), attempt(jar["name"].__setitem__, "none", 1))
    morsel = http.cookies.Morsel()
    morsel.set("key", "value", '"value"')
    print(morsel, morsel == morsel.copy(), morsel.isReservedKey("Expires"), dict(morsel)["path"] == "")
    dated = http.cookies.SimpleCookie("a=b; expires=Wed, 01 Jan 2020 00:00:00 GMT")
    print(re.sub(r"\d\d:\d\d:\d\d", "", dated.output()))


def cookie_jar(port):
    jar = http.cookiejar.CookieJar()
    request = urllib.request.Request(f"http://127.0.0.1:{port}/cookies")
    connection = http.client.HTTPConnection("127.0.0.1", port)
    connection.request("GET", "/cookies")
    response = connection.getresponse()
    response.read()
    jar.extract_cookies(response, request)
    print([(cookie.name, cookie.value, cookie.path, cookie.domain, cookie.is_expired()) for cookie in jar], len(jar))
    again = urllib.request.Request(f"http://127.0.0.1:{port}/page")
    jar.add_cookie_header(again)
    print(again.get_header("Cookie"), again.header_items())
    other = urllib.request.Request("http://example.org/")
    jar.add_cookie_header(other)
    print(other.get_header("Cookie"))
    with tempfile.TemporaryDirectory() as folder:
        for kind in (http.cookiejar.MozillaCookieJar, http.cookiejar.LWPCookieJar):
            name = os.path.join(folder, "cookies.txt")
            saved = kind(name)
            for cookie in jar:
                saved.set_cookie(cookie)
            saved.save(ignore_discard=True)
            with open(name) as file:
                print(re.sub(r"\d{9,}|\d{4}-\d\d-\d\d \d\d:\d\d:\d\dZ", "N", file.read()))
            loaded = kind(name)
            loaded.load(ignore_discard=True)
            print(sorted(cookie.name for cookie in loaded))
        with open(name, "w") as file:
            file.write("something else\n")
        print(attempt(http.cookiejar.LWPCookieJar(name).load)[0])
    connection.close()
    print(http.cookiejar.http2time("Wednesday, 09-Feb-94 22:23:32 GMT"),
          http.cookiejar.parse_ns_headers(["a=b; expires=01 Jan 2040 22:23:32 GMT"]))
    policy = http.cookiejar.DefaultCookiePolicy(blocked_domains=["127.0.0.1"])
    strict = http.cookiejar.CookieJar(policy)
    made = repr(strict.make_cookies(response, request))
    # The second cookie lives 100 seconds from now.
    print(re.sub(r"expires=\d{9,}", "expires=N", made), policy.is_blocked("127.0.0.1"))


def statuses():
    print(http.HTTPStatus.NOT_FOUND, repr(http.HTTPStatus(200)), http.HTTPStatus.OK.description, len(http.HTTPStatus))
    print(http.HTTPStatus.IM_A_TEAPOT.phrase, http.HTTPStatus.CREATED.is_success, http.HTTPMethod.PATCH,
          repr(http.HTTPMethod.GET),
          http.HTTPMethod.PUT.description, http.client.responses[418], http.client.OK, attempt(http.HTTPStatus, 1000))
    print(http.server.HTTPServer.allow_reuse_address, http.server.test.__name__, base64.b64encode(b"x"))


statuses()
cookies()
print(serve(http.server.HTTPServer, Handler, client))
print(serve(http.server.HTTPServer, Handler, raw))
print(serve(http.server.HTTPServer, Broken, broken))
print(serve(http.server.HTTPServer, Handler, cookie_jar))
files()
