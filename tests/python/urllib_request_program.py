"""urllib.request, urllib.robotparser and wsgiref over loopback sockets, run
by CPython and by pcc."""
import base64
import email.message
import http.cookiejar
import http.server
import io
import os
import pathlib
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import urllib.response
import urllib.robotparser
import wsgiref.handlers
import wsgiref.headers
import wsgiref.simple_server
import wsgiref.util
import wsgiref.validate


def attempt(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except Exception as error:
        return type(error).__name__, str(error)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def answer(self, status, body=b"", *headers):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        name = self.path.partition("?")[0]
        if name.startswith("http://"):
            self.answer(200, b"proxied " + name.encode())
        elif name == "/robots.txt":
            self.answer(200, b"User-agent: *\nCrawl-delay: 3\nRequest-rate: 1/5\nDisallow: /private\nAllow: /\n"
                             b"Sitemap: http://x/map\n")
        elif name == "/moved":
            self.answer(302, b"", ("Location", "/target?a=1"))
        elif name == "/loop":
            self.answer(302, b"", ("Location", "/loop"))
        elif name == "/file":
            self.answer(302, b"", ("Location", "file:///etc/hosts"))
        elif name == "/basic" and self.headers["Authorization"] != "Basic " + base64.b64encode(b"me:secret").decode():
            self.answer(401, b"no", ("WWW-Authenticate", 'Basic realm="here"'))
        elif name == "/digest" and not (self.headers["Authorization"]
                                        or "").startswith('Digest username="me", realm="there", nonce="n1"'):
            self.answer(401, b"no", ("WWW-Authenticate", 'Digest realm="there", nonce="n1", qop="auth", algorithm=MD5'))
        elif name == "/cookie":
            self.answer(200, str(self.headers["Cookie"]).encode(), ("Set-Cookie", "seen=yes; Path=/"))
        elif name == "/error":
            self.answer(500, b"broken")
        else:
            agent = (self.headers["User-agent"] or "").partition("/")[0]
            self.answer(200, f"{self.command} {self.path} {agent} {self.headers['X-one']}".encode(),
                        ("Content-Type", "text/plain"))

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.answer(200, f"{self.command} {data} {self.headers['Content-Type']}".encode())

    do_PUT = do_POST


def serve(server, function):
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        function(f"http://127.0.0.1:{server.server_address[1]}")
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def read(opener, *args, **kwargs):
    with opener(*args, **kwargs) as response:
        return response.status, response.read()


def requests(base):
    with urllib.request.urlopen(base + "/first") as response:
        print(response.status, response.reason, response.headers["Content-Type"], response.url == base + "/first",
              response.read())
        print(response.geturl() == response.url, response.getcode(), type(response).__name__,
              response.info().get_content_type())
    request = urllib.request.Request(base + "/second?x#fragment", headers={"X-One": "1"})
    print(request.full_url == base + "/second?x#fragment", request.selector, request.fragment, request.type,
          request.get_method(), request.headers)
    print(read(urllib.request.urlopen, request))
    data = urllib.parse.urlencode({"a": "b c", "d": "\u00e9"}).encode()
    print(read(urllib.request.urlopen, base + "/", data))
    request = urllib.request.Request(base + "/", b"x", {"Content-Type": "text/x"}, method="PUT")
    print(read(urllib.request.urlopen, request))
    request = urllib.request.Request(base + "/", io.BytesIO(b"from a file"), {"Content-Length": "11"})
    print(read(urllib.request.urlopen, request))
    print(read(urllib.request.urlopen, base + "/moved"))
    for name in ("/error", "/loop", "/file"):
        try:
            urllib.request.urlopen(base + name)
        except urllib.error.HTTPError as error:
            print(error.code, error.reason[:60], str(error)[:60], repr(error)[:40], error.fp is not None,
                  error.headers["Location"], error.read())
            error.close()
    try:
        urllib.request.urlopen("http://127.0.0.1:1/")
    except urllib.error.URLError as error:
        print(error, type(error.reason).__name__)
    print(attempt(urllib.request.urlopen, "nothing"), attempt(urllib.request.urlopen, "strange://x"),
          attempt(urllib.request.urlopen, "http:///x"))
    print(attempt(urllib.request.urlopen, base + "/", "text"), attempt(urllib.request.urlopen, base + "/\x01"))


def handlers(base):
    passwords = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    passwords.add_password(None, base, "me", "secret")
    opener = urllib.request.build_opener(urllib.request.HTTPBasicAuthHandler(passwords),
                                         urllib.request.HTTPDigestAuthHandler(passwords))
    print(read(opener.open, base + "/basic"), read(opener.open, base + "/digest"))
    print(passwords.find_user_password("here", base + "/x"), passwords.find_user_password("here", "http://other/"))
    wrong = urllib.request.build_opener()
    print(attempt(wrong.open, base + "/basic"))
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    print(read(opener.open, base + "/cookie"), read(opener.open, base + "/cookie"), len(jar))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": base}))
    opener.addheaders = [("User-agent", "own/1")]
    print(read(opener.open, "http://example.org/through"))
    print(sorted(type(handler).__name__ for handler in opener.handlers))

    class Own(urllib.request.BaseHandler):
        def own_open(self, request):
            return urllib.response.addinfourl(io.BytesIO(request.selector.encode()), email.message.Message(),
                                              request.full_url, 299)

        def http_response(self, request, response):
            response.headers["Seen"] = "yes"
            return response

    opener = urllib.request.build_opener(Own)
    print(read(opener.open, "own://host/path"), opener.open(base + "/").headers["Seen"])
    previous = urllib.request._opener
    urllib.request.install_opener(opener)
    print(read(urllib.request.urlopen, "own:rest"))
    urllib.request.install_opener(previous)


def local(base):
    with tempfile.TemporaryDirectory() as folder:
        folder = os.path.realpath(folder)
        path = os.path.join(folder, "a file\u00e9.txt")
        with open(path, "w") as file:
            file.write("text")
        with urllib.request.urlopen(pathlib.Path(path).as_uri()) as response:
            print(response.read(), response.headers["Content-type"], response.headers["Content-length"],
                  response.status)
        print(urllib.request.url2pathname(urllib.request.pathname2url(path)) == path,
              urllib.request.pathname2url("/a b"))
        print(attempt(urllib.request.urlopen, "file:///no/such/file"),
              attempt(urllib.request.urlopen, "file://elsewhere.invalid/x")[0])
        seen = []
        name, headers = urllib.request.urlretrieve(base + "/kept", os.path.join(folder, "kept"),
                                                   lambda *step: seen.append(step))
        with open(name) as file:
            print(file.read(), headers["Content-Type"], seen)
        name, headers = urllib.request.urlretrieve(base + "/temporary")
        print(os.path.exists(name))
        urllib.request.urlcleanup()
        print(os.path.exists(name))
    print(read(urllib.request.urlopen, "data:text/plain;base64,SGk="), read(urllib.request.urlopen, "data:,a%20b"))
    os.environ["http_proxy"] = "proxy.example:3128"
    os.environ["no_proxy"] = "localhost, .example.org"
    print(urllib.request.getproxies_environment(), urllib.request.proxy_bypass_environment("a.example.org"),
          urllib.request.proxy_bypass_environment("b.org"))
    del os.environ["http_proxy"], os.environ["no_proxy"]
    if sys.platform == "darwin":
        settings = {"exclude_simple": True, "exceptions": ["*.local", "10.0/16"]}
        print([urllib.request._proxy_bypass_macosx_sysconf(host, settings)
               for host in ("simple", "a.local", "10.0.3.4", "10.1.0.1")])
        print(type(urllib.request.getproxies()))


def robots(base):
    parser = urllib.robotparser.RobotFileParser(base + "/robots.txt")
    parser.read()
    print(parser.can_fetch("any", base + "/private/x"), parser.can_fetch("any", base + "/open"),
          parser.crawl_delay("any"),
          parser.request_rate("any"), parser.site_maps(), parser.mtime() > 0)
    print(parser)


def application(environ, start_response):
    if environ["PATH_INFO"] == "/fail":
        raise ValueError("in the application")
    size = int(environ.get("CONTENT_LENGTH") or 0)
    given = environ["wsgi.input"].read(size)
    body = f"{environ['REQUEST_METHOD']} {environ['PATH_INFO']} {environ['QUERY_STRING']} {given}".encode()
    start_response("200 Fine", [("Content-Type", "text/plain"),
                                ("X-Port", str(environ["SERVER_PORT"] == environ["SERVER_PORT"]))])
    return [body, b"!"]


class Quiet(wsgiref.simple_server.WSGIRequestHandler):
    def log_message(self, format, *args):
        pass

    def get_stderr(self):
        return errors


errors = io.StringIO()


def gateway(base):
    print(read(urllib.request.urlopen, base + "/a%20b?q=1"), read(urllib.request.urlopen, base + "/", b"posted"))
    print(attempt(urllib.request.urlopen, base + "/fail"), "ValueError: in the application" in errors.getvalue())
    with socket.create_connection(("127.0.0.1", int(base.rpartition(":")[2]))) as sock:
        sock.sendall(b"GET /raw HTTP/1.0\r\n\r\n")
        with sock.makefile("rb") as file:
            lines = file.read().split(b"\r\n")
        print([line for line in lines if not line.startswith((b"Date", b"Server"))])


def pieces():
    headers = wsgiref.headers.Headers([("A", "1")])
    headers.add_header("Content-Disposition", "attachment", filename="x y.txt")
    headers["b"] = "2"
    headers.setdefault("B", "3")
    print(headers, repr(headers), headers["B"], "a" in headers, headers.get_all("A"), bytes(headers), len(headers))
    environ = {}
    wsgiref.util.setup_testing_defaults(environ)
    environ.update(SCRIPT_NAME="/app", PATH_INFO="/one/two", QUERY_STRING="q")
    print(sorted(environ), wsgiref.util.request_uri(environ), wsgiref.util.application_uri(environ),
          wsgiref.util.guess_scheme({"HTTPS": "on"}))
    print(wsgiref.util.shift_path_info(environ), environ["SCRIPT_NAME"], environ["PATH_INFO"],
          wsgiref.util.is_hop_by_hop("Connection"))
    print(list(wsgiref.util.FileWrapper(io.BytesIO(b"abcdefg"), 3)))
    output = io.BytesIO()
    handler = wsgiref.handlers.SimpleHandler(io.BytesIO(b""), output, io.StringIO(), environ)
    handler.http_version = "1.1"
    handler.server_software = "own"
    handler.run(wsgiref.validate.validator(lambda environ,
                                           start: start("200 OK", [("Content-Type", "text/plain")]) and None or [b"x"]))
    print([line for line in output.getvalue().split(b"\r\n") if not line.startswith(b"Date")])
    print(attempt(wsgiref.validate.validator(lambda environ, start: None), {}, None))


serve(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler), requests)
serve(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler), handlers)
serve(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler), local)
serve(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler), robots)
serve(wsgiref.simple_server.make_server("127.0.0.1", 0, application, handler_class=Quiet), gateway)
pieces()
