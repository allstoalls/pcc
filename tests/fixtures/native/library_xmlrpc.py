"""xmlrpc.client and xmlrpc.server over the loopback interface. Compared with
CPython."""

import datetime
import re
import threading
import xmlrpc.client
from xmlrpc.server import CGIXMLRPCRequestHandler, DocXMLRPCServer, SimpleXMLRPCRequestHandler, SimpleXMLRPCServer


def marshalled():
    values = (1, -2.5, True, None, "text <&> é", b"bytes", [1, [2, "x"]], {"key": [None], "other": 3},
              datetime.datetime(2026, 1, 2, 3, 4, 5))
    text = xmlrpc.client.dumps(values, "method", allow_none=True)
    print(text)
    print(re.sub("0x[0-9a-f]+", "0x", str(xmlrpc.client.loads(text))))
    print(xmlrpc.client.loads(text, use_builtin_types=True))
    print(xmlrpc.client.dumps(("answer",), methodresponse=True))
    fault = xmlrpc.client.Fault(4, "too bad")
    print(fault, xmlrpc.client.dumps(fault))
    try:
        xmlrpc.client.loads(xmlrpc.client.dumps(fault))
    except xmlrpc.client.Fault as error:
        print("fault", error.faultCode, error.faultString)
    for bad in (None, 2 ** 40, object(), {1: 2}):
        try:
            print(xmlrpc.client.dumps((bad,)))
        except (TypeError, OverflowError) as error:
            print(type(error).__name__, re.sub("0x[0-9a-f]+", "0x", str(error)))
    try:
        xmlrpc.client.loads("<methodResponse><params>")
    except Exception as error:
        print(type(error).__name__)
    moment = xmlrpc.client.DateTime("20260102T03:04:05")
    print(moment, repr(moment).split(" at ")[0], moment == datetime.datetime(2026, 1, 2, 3, 4, 5), moment.timetuple()[:6])
    data = xmlrpc.client.Binary(b"abc")
    print(data, data == b"abc", data.data)


class Service:
    """Things to call."""

    def join(self, parts, separator=" "):
        """Join the parts."""
        return separator.join(parts)

    def _hidden(self):
        return "hidden"

    def nothing(self):
        return None


def add(a, b):
    """Add two numbers."""
    return a + b


def fail():
    raise ValueError("no such thing")


class Handler(SimpleXMLRPCRequestHandler):
    rpc_paths = ("/RPC2",)


class KeepingHandler(Handler):
    """Keeps a connection open for the next request, and tells what it saw."""

    protocol_version = "HTTP/1.1"
    connections = 0
    requests = []

    def setup(self):
        KeepingHandler.connections += 1
        super().setup()

    def do_POST(self):
        self.requests.append((self.request_version, self.headers.get("Content-Encoding"),
                              self.headers.get("Accept-Encoding")))
        super().do_POST()


class CompressingTransport(xmlrpc.client.Transport):
    encode_threshold = 200


def serve(server, use):
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    try:
        use("http://127.0.0.1:%d" % server.server_address[1])
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def simple(url):
    with xmlrpc.client.ServerProxy(url + "/RPC2", allow_none=True) as proxy:
        print(repr(proxy) == "<ServerProxy for %s/RPC2>" % url[7:], proxy.add(2, 3), proxy.add("a", "b"))
        print(proxy.join(["x", "y"]), proxy.join(["x", "y"], "-"), proxy.nothing(), proxy.renamed(5))
        print(proxy.system.listMethods())
        print(proxy.system.methodHelp("add"), "|", proxy.system.methodHelp("join"), "|",
              proxy.system.methodSignature("add"))
        for call in (proxy.fail, proxy.missing, proxy._hidden, proxy.add):
            try:
                call()
            except xmlrpc.client.Fault as error:
                print(error.faultCode, error.faultString)
        many = xmlrpc.client.MultiCall(proxy)
        many.add(1, 2)
        many.join(["p", "q"])
        many.fail()
        answers = many()
        print(answers[0], answers[1])
        try:
            answers[2]
        except xmlrpc.client.Fault as error:
            print(error.faultString)
        big = "long " * 1000
        print(proxy.add(big, "end") == big + "end")
    try:
        xmlrpc.client.ServerProxy(url + "/other").add(1, 2)
    except xmlrpc.client.ProtocolError as error:
        print(error.errcode, error.errmsg, error.url.partition("/")[2])


def kept(url):
    with xmlrpc.client.ServerProxy(url + "/RPC2", transport=CompressingTransport()) as proxy:
        big = "long " * 1000
        print(proxy.add(1, 2), proxy.add(big, "end") == big + "end", proxy.add("a", "b"))
        print(KeepingHandler.connections, KeepingHandler.requests)
        connection = proxy("transport")._connection[1]
        print(type(connection).__name__, connection.sock is not None)
        try:
            proxy.fail()
        except xmlrpc.client.Fault as error:
            print(error.faultString, KeepingHandler.connections)
        proxy("close")()
        print(proxy("transport")._connection)
        print(proxy.add(3, 4), KeepingHandler.connections, len(KeepingHandler.requests))


def documented(url):
    import urllib.request

    with urllib.request.urlopen(url + "/") as answer:
        page = answer.read().decode()
        print(answer.headers["Content-Type"], answer.status)
    print(re.sub(r"\s+", " ", re.sub("<[^>]*>", " ", page)))
    print(xmlrpc.client.ServerProxy(url).add(4, 5))


marshalled()
server = SimpleXMLRPCServer(("127.0.0.1", 0), requestHandler=Handler, allow_none=True, logRequests=False)
server.register_introspection_functions()
server.register_multicall_functions()
server.register_function(add)
server.register_function(fail)
server.register_function(abs, "renamed")
server.register_instance(Service())
serve(server, simple)
server = SimpleXMLRPCServer(("127.0.0.1", 0), requestHandler=KeepingHandler, logRequests=False)
server.register_function(add)
server.register_function(fail)
serve(server, kept)
server = DocXMLRPCServer(("127.0.0.1", 0), logRequests=False)
server.set_server_title("A title")
server.set_server_name("A name")
server.set_server_documentation("Some words.")
server.register_introspection_functions()
server.register_function(add)
serve(server, documented)
handler = CGIXMLRPCRequestHandler()
handler.register_function(add)
print(handler._marshaled_dispatch(xmlrpc.client.dumps((1, 2), "add")).decode())
