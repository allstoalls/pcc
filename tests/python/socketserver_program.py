"""socketserver over loopback sockets, run by CPython and by pcc."""
import io
import os
import socket
import socketserver
import sys
import tempfile
import threading


class Echo(socketserver.StreamRequestHandler):
    timeout = 5

    def setup(self):
        super().setup()
        self.server.log.append("setup")

    def handle(self):
        for line in self.rfile:
            self.wfile.write(line.upper())
            if line == b"end\n":
                break

    def finish(self):
        super().finish()
        self.server.log.append("finish")


class Datagram(socketserver.DatagramRequestHandler):
    def handle(self):
        self.wfile.write(self.rfile.read()[::-1])


def ask(address, *lines, family=socket.AF_INET):
    with socket.socket(family) as sock:
        sock.connect(address)
        with sock.makefile("rwb") as file:
            answers = []
            for line in lines:
                file.write(line)
                file.flush()
                answers.append(file.readline())
            file.write(b"end\n")
            file.flush()
            answers.append(file.read())
        return answers


def served(server, function):
    server.log = []
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        return function(server.server_address)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        print(sorted(server.log))


def streams():
    for kind in (socketserver.TCPServer, socketserver.ThreadingTCPServer):
        server = kind(("127.0.0.1", 0), Echo)
        print(kind.__name__, server.fileno() == server.socket.fileno(), server.address_family,
              # The C headers CPython was built with choose the number: 128 or 4096.
              server.request_queue_size == socket.SOMAXCONN,
              server.allow_reuse_address, server.timeout, server.RequestHandlerClass.__name__)
        print(served(server, lambda address: ask(address, b"one\n", b"two\n")))
    with tempfile.TemporaryDirectory() as folder:
        for kind in (socketserver.UnixStreamServer, socketserver.ThreadingUnixStreamServer):
            name = os.path.join(folder, kind.__name__)
            server = kind(name, Echo)
            print(kind.__name__, served(server, lambda address: ask(address, b"unix\n", family=socket.AF_UNIX)))


def datagrams():
    for kind in (socketserver.UDPServer, socketserver.ThreadingUDPServer):
        server = kind(("127.0.0.1", 0), Datagram)

        def exchange(address):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(5)
                sock.sendto(b"abc", address)
                return sock.recvfrom(100)[0]
        print(kind.__name__, kind.max_packet_size, served(server, exchange))


def processes():
    if hasattr(socketserver, "ForkingTCPServer"):
        class Forked(socketserver.StreamRequestHandler):
            def handle(self):
                self.wfile.write(self.rfile.readline() + (b"child" if os.getpid() != self.server.parent else b"parent"))
        with socketserver.ForkingTCPServer(("127.0.0.1", 0), Forked) as server:
            server.parent = os.getpid()
            with socket.create_connection(server.server_address) as sock:
                sock.sendall(b"line\n")
                server.handle_request()
                with sock.makefile("rb") as file:
                    print(file.read())
            print(len(server.active_children), server.max_children, server.timeout)


class Failing(socketserver.BaseRequestHandler):
    def handle(self):
        raise ValueError("in the handler")


class Choosy(socketserver.TCPServer):
    def verify_request(self, request, client_address):
        self.log.append(("verify", client_address[0]))
        return self.accepts

    def handle_error(self, request, client_address):
        self.log.append(("error", type(sys.exception()).__name__, str(sys.exception())))

    def handle_timeout(self):
        self.log.append("timeout")

    def service_actions(self):
        self.actions = True


def control():
    with Choosy(("127.0.0.1", 0), Failing) as server:
        server.log = []
        for server.accepts in (False, True):
            with socket.create_connection(server.server_address) as sock:
                server.handle_request()
                print(sock.recv(10))
        server.timeout = 0.01
        server.handle_request()
        print(server.log)
    server = socketserver.TCPServer(("127.0.0.1", 0), Failing)
    saved, sys.stderr = sys.stderr, io.StringIO()
    try:
        with socket.create_connection(server.server_address) as sock:
            server.handle_request()
            print(sock.recv(10))
        text = sys.stderr.getvalue()
    finally:
        sys.stderr = saved
    server.server_close()
    print(text.splitlines()[0], "Exception occurred during processing of request from ('127.0.0.1'" in text,
          "ValueError: in the handler" in text)
    unbound = socketserver.TCPServer(("127.0.0.1", 0), Echo, bind_and_activate=False)
    print(unbound.server_address)
    unbound.server_bind()
    unbound.server_activate()
    print(unbound.server_address[1] > 0)
    unbound.server_close()
    try:
        socketserver.TCPServer(("203.0.113.1", 1), Echo)
    except OSError as error:
        print(error)


processes()
streams()
datagrams()
control()
