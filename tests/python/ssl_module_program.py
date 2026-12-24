"""TLS over sockets and memory BIOs, run by CPython and by pcc.

The arguments are the directory of the certificates and one for files. What
depends on the version of OpenSSL is not printed.
"""
import _ssl
import gc
import os
import socket
import ssl
import sys
import threading
import weakref

DIRECTORY = sys.argv[1]
CERT = os.path.join(DIRECTORY, "localhost.pem")
KEY = os.path.join(DIRECTORY, "localhost.key")
SECRET_KEY = os.path.join(DIRECTORY, "secret.key")
OTHER = os.path.join(DIRECTORY, "other.pem")
OTHER_KEY = os.path.join(DIRECTORY, "other.key")
SCRATCH = sys.argv[2]


def shown(error):
    text = str(error)
    if "(_ssl.c:" in text:
        text = text[:text.index("(_ssl.c:")] + "(_ssl.c)"
    if text.startswith("_ssl.c:"):
        text = "_ssl.c:" + text.partition(": ")[2]
    more = ""
    if isinstance(error, ssl.SSLError):
        more = getattr(error, "library", 0), getattr(error, "reason", 0)
        if isinstance(error, ssl.SSLCertVerificationError):
            more += (error.verify_code, error.verify_message)
    return type(error).__name__, error.errno if isinstance(error, OSError) else None, text, more


def attempt(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except Exception as error:
        return shown(error)


def server_context(**options):
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(CERT, KEY)
    for name, value in options.items():
        setattr(context, name, value)
    return context


def client_context(**options):
    context = ssl.create_default_context(cafile=CERT)
    for name, value in options.items():
        setattr(context, name, value)
    return context


class Pair:
    """A client and a server in one thread, joined by memory BIOs."""

    def __init__(self, client, server, hostname="localhost", session=None):
        self.to_client = ssl.MemoryBIO()
        self.to_server = ssl.MemoryBIO()
        self.client = client.wrap_bio(self.to_client, self.to_server, server_hostname=hostname, session=session)
        self.server = server.wrap_bio(self.to_server, self.to_client, server_side=True)

    def together(self, first, second):
        waiting = [first, second]
        results = [None, None]
        for _ in range(20):
            for i in range(2):
                if waiting[i] is None:
                    continue
                try:
                    results[i] = waiting[i]()
                except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
                    continue
                except Exception as error:
                    results[i] = shown(error)
                waiting[i] = None
            if waiting == [None, None]:
                break
        return results

    def handshake(self):
        return self.together(self.client.do_handshake, self.server.do_handshake)


def constants():
    print(ssl.PROTOCOL_TLS_CLIENT, ssl.Options.OP_NO_TLSv1_3, ssl.VerifyMode.CERT_REQUIRED, ssl.TLSVersion.TLSv1_3)
    print(sorted(name for name in dir(ssl)
                 if name.startswith(("HAS_", "OP_", "CERT_", "PROTOCOL_", "ALERT_", "VERIFY_"))))
    print([getattr(ssl, name) for name in sorted(dir(ssl)) if name.startswith("HAS_")])
    print(ssl.OPENSSL_VERSION_INFO[0], ssl.OPENSSL_VERSION[:10], ssl._DEFAULT_CIPHERS)
    print(ssl.Purpose.SERVER_AUTH, ssl._ASN1Object("1.3.6.1.5.5.7.3.2"), ssl._ASN1Object.fromname("subjectAltName"))
    print(attempt(ssl._ASN1Object, "no.such"), attempt(ssl._ASN1Object.fromnid, 10000000))
    print(ssl.RAND_status(), len(ssl.RAND_bytes(16)), ssl.RAND_bytes(0), attempt(ssl.RAND_bytes, -1))
    ssl.RAND_add("text", 1.5)
    ssl.RAND_add(b"bytes", 0)
    print(issubclass(ssl.SSLError, OSError), ssl.SSLCertVerificationError.__mro__, ssl.CertificateError)
    print(repr(ssl.SSLError(1, "text")), str(ssl.SSLError(1, "text")), str(ssl.SSLError(5)), ssl.SSLError.__doc__)
    print(ssl.get_default_verify_paths()._fields, _ssl.get_default_verify_paths()[::2])
    print(ssl.cert_time_to_seconds("Jan  5 09:34:43 2018 GMT"))
    print("rsa_pss_rsae_sha256" in ssl.get_sigalgs())


def contexts():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    print(context.check_hostname, context.verify_mode, context.protocol, context.verify_flags)
    print(context.minimum_version, context.maximum_version, context.options, context.security_level)
    print(attempt(setattr, context, "verify_mode", ssl.CERT_NONE))
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    print(context.verify_mode, context.check_hostname)
    context.check_hostname = True
    print(context.verify_mode)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.MAXIMUM_SUPPORTED
    print(context.minimum_version, context.maximum_version)
    print(attempt(setattr, context, "minimum_version", 5))
    context.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    print(context.verify_flags)
    context.options |= ssl.OP_NO_TICKET
    print(ssl.OP_NO_TICKET in context.options)
    context.options &= ~ssl.OP_NO_TICKET
    print(ssl.OP_NO_TICKET in context.options)
    print(attempt(setattr, context, "options", -1), attempt(setattr, context, "options", 1 << 64))
    print(attempt(setattr, context, "sni_callback", len), attempt(setattr, context, "num_tickets", 1))
    print(context.post_handshake_auth, context._host_flags, context.keylog_filename)
    print(attempt(context.set_ciphers, "NOTHING"), attempt(context.set_ciphers, 5), attempt(context.set_ciphers, "A\0"))
    context.set_ciphers("ECDHE+AESGCM")
    print([entry["name"] for entry in context.get_ciphers()][:3])
    entry = context.get_ciphers()[0]
    print({key: entry[key] for key in sorted(entry)})
    print(attempt(context.set_ecdh_curve, "nothing"), context.set_ecdh_curve("prime256v1"))
    print(attempt(context.set_groups, "nothing"), context.set_groups("X25519:prime256v1"),
          "X25519" in context.get_groups())
    print(attempt(context.set_ciphersuites, "nothing"), context.set_ciphersuites("TLS_AES_128_GCM_SHA256"))
    print(attempt(context.set_client_sigalgs, "nothing"), attempt(context.set_server_sigalgs, "nothing"))
    print(attempt(context.set_alpn_protocols, [""]), attempt(context.set_alpn_protocols, ["a" * 256]))
    print(context.session_stats())
    print(attempt(ssl.SSLContext, 99), attempt(ssl.SSLContext, "a"))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    print(server.num_tickets, server.verify_mode, attempt(setattr, server, "num_tickets", -1))
    server.num_tickets = 4
    print(server.num_tickets)
    print(attempt(context.set_psk_server_callback, len), attempt(server.set_psk_client_callback, len))
    reference = weakref.ref(server)
    del server
    gc.collect()
    print(reference())


def stores():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    print(context.cert_store_stats(), context.get_ca_certs())
    context.load_verify_locations(CERT)
    print(context.cert_store_stats())
    with open(CERT) as file:
        text = file.read()
    der = ssl.PEM_cert_to_DER_cert(text)
    print(ssl.DER_cert_to_PEM_cert(der) == text, len(context.get_ca_certs()))
    if context.get_ca_certs():
        print(context.get_ca_certs()[0], context.get_ca_certs(True) == [der])
    other = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    other.load_verify_locations(cadata=text)
    other.load_verify_locations(cadata=der)
    print(other.cert_store_stats())
    print(attempt(other.load_verify_locations), attempt(other.load_verify_locations, cadata=""))
    print(attempt(other.load_verify_locations, cadata="broken"), attempt(other.load_verify_locations, cadata=b"broken"))
    print(attempt(other.load_verify_locations, cadata="\xe9"), attempt(other.load_verify_locations, cadata=5))
    print(attempt(other.load_verify_locations, "/no/such/file"), attempt(other.load_verify_locations, 5))
    print(attempt(other.load_cert_chain, "/no/such/file"), attempt(other.load_cert_chain, CERT, "/no/such/key"))
    print(attempt(other.load_cert_chain, CERT, OTHER_KEY))
    print(attempt(other.load_cert_chain, KEY), attempt(other.load_cert_chain, 5),
          attempt(other.load_cert_chain, CERT, 5))
    print(attempt(other.load_cert_chain, CERT, SECRET_KEY, "wrong"))
    for password in ("sesame", b"sesame", bytearray(b"sesame"), lambda: "sesame", lambda: b"sesame"):
        print(attempt(other.load_cert_chain, CERT, SECRET_KEY, password))
    print(attempt(other.load_cert_chain, CERT, SECRET_KEY, 5),
          attempt(other.load_cert_chain, CERT, SECRET_KEY, "a" * 2000))
    print(attempt(other.load_cert_chain, CERT, SECRET_KEY, lambda: 5),
          attempt(other.load_cert_chain, CERT, SECRET_KEY, lambda: 1 // 0))
    print(attempt(other.load_dh_params, "/no/such/file"), attempt(other.load_dh_params, CERT))
    print(_ssl._test_decode_cert(CERT))
    print(attempt(_ssl._test_decode_cert, KEY), attempt(_ssl._test_decode_cert, "/no/such/file"))
    default = ssl.create_default_context()
    print(default.verify_mode, default.check_hostname)


def memory():
    bio = ssl.MemoryBIO()
    print(bio.pending, bio.eof, bio.read(), bio.write(b"some data"), bio.pending, bio.read(4), bio.read(-1),
          bio.read(5))
    print(bio.write(bytearray(b"more")), bio.write(memoryview(b"xyz")))
    bio.write_eof()
    print(bio.eof, bio.pending, attempt(bio.write, b"x"), bio.read(), bio.eof, attempt(bio.write, "x"))
    print(attempt(ssl.SSLObject), attempt(_ssl.SSLSession), attempt(_ssl.Certificate), attempt(_ssl._SSLSocket))


def exchange():
    server = server_context()
    server.set_alpn_protocols(["h2", "http/1.1"])
    client = client_context()
    client.set_alpn_protocols(["spdy", "http/1.1", "h2"])
    pair = Pair(client, server)
    print(pair.client.version(), pair.client.cipher(), pair.client.server_side, pair.client.server_hostname)
    print(attempt(pair.client.getpeercert), pair.client.session, pair.client.get_unverified_chain())
    print(attempt(pair.client.read, 5))
    print(pair.handshake())
    for side in (pair.client, pair.server):
        print(side.version(), side.cipher(), side.selected_alpn_protocol(), side.compression(), side.pending())
        print(side.getpeercert(), side.getpeercert(True) is None, side.session_reused, side.server_side)
        print(side.group(), side.client_sigalg(), side.server_sigalg())
    print(pair.client.shared_ciphers(), pair.server.shared_ciphers()[0])
    print(pair.client.get_channel_binding() == pair.server.get_channel_binding(),
          len(pair.client.get_channel_binding()))
    print(attempt(pair.client.get_channel_binding, "tls-server-end-point"))
    chain = pair.client._sslobj.get_verified_chain()
    print(chain, chain == pair.client._sslobj.get_unverified_chain(), hash(chain[0]) == hash(chain[0]))
    print(chain[0].public_bytes() == open(CERT).read(), len(chain[0].public_bytes(_ssl.ENCODING_DER)))
    print(chain[0].get_info()["serialNumber"] == pair.client.getpeercert()["serialNumber"],
          attempt(chain[0].public_bytes, 7))
    print(len(pair.client.get_verified_chain()), type(pair.client.get_unverified_chain()[0]),
          pair.server.get_verified_chain())
    print(pair.client.write(b"question"), pair.server.read(3), pair.server.pending(), pair.server.read())
    buffer = bytearray(20)
    print(pair.server.write(b"answer" * 3000), pair.client.read(10, buffer), buffer,
          attempt(pair.client.read, 5, b"abc"))
    print(pair.client.read(0), attempt(pair.client.read, -1), pair.client.write(b""))
    print(pair.server._sslobj.owner is pair.server, pair.server._sslobj.context is server,
          pair.server.context is server)
    print(pair.together(pair.client.unwrap, pair.server.unwrap))
    print(attempt(pair.client.write, b"x"), attempt(pair.client.read, 5))
    print(server.session_stats()["accept_good"], client.session_stats()["connect_good"])


def refusals():
    print(Pair(client_context(), server_context(), "example.org").handshake())
    print(Pair(client_context(), server_context(), "127.0.0.1").handshake()[0])
    print(Pair(client_context(), server_context(), "127.0.0.2").handshake()[0])
    print(Pair(ssl.create_default_context(cafile=OTHER), server_context()).handshake())
    print(Pair(client_context(minimum_version=ssl.TLSVersion.TLSv1_3),
               server_context(maximum_version=ssl.TLSVersion.TLSv1_2)).handshake())
    strict = server_context(verify_mode=ssl.CERT_REQUIRED)
    strict.load_verify_locations(OTHER)
    old = client_context(maximum_version=ssl.TLSVersion.TLSv1_2)
    print(Pair(old, strict).handshake())
    known = client_context(maximum_version=ssl.TLSVersion.TLSv1_2)
    known.load_cert_chain(OTHER, OTHER_KEY)
    pair = Pair(known, strict)
    print(pair.handshake(), pair.server.getpeercert()["subject"], pair.client.version(), pair.client.cipher())
    print(len(pair.server.get_unverified_chain()), len(pair.server.get_verified_chain()))
    context = client_context()
    bio = ssl.MemoryBIO()
    print(attempt(context.wrap_bio, bio, bio),
          attempt(context.wrap_bio, bio, bio, server_side=True, server_hostname="a"))
    print(attempt(context.wrap_bio, bio, bio, server_hostname=".example.org"),
          attempt(context.wrap_bio, bio, bio, server_hostname="a\0b"))
    print(attempt(context._wrap_bio, bio, bio, True), attempt(server_context()._wrap_bio, bio, bio, False))
    print(attempt(context._wrap_bio, 1, bio, False), attempt(context._wrap_socket, 1, False))
    broken = Pair(client_context(), server_context())
    broken.to_client.write(b"HTTP/1.0 400 Bad request\r\n\r\n")
    print(attempt(broken.client.do_handshake))
    ended = Pair(client_context(), server_context())
    attempt(ended.client.do_handshake)
    ended.to_client.write_eof()
    print(attempt(ended.client.do_handshake), attempt(ended.client.do_handshake))


def callbacks():
    events = []
    server = server_context()
    second = server_context()

    def choose(connection, name, context):
        events.append((type(connection).__name__, name, context is server, connection.server_hostname))
        if name == "other.localhost":
            connection.context = second
        elif name == "refused.localhost":
            return ssl.ALERT_DESCRIPTION_ACCESS_DENIED
        elif name == "broken.localhost":
            raise ValueError("broken")
        elif name == "strange.localhost":
            return "text"

    server.sni_callback = choose
    print(server.sni_callback is choose, attempt(setattr, server, "sni_callback", 5), server.sni_callback)
    server.sni_callback = choose
    ignored = []
    sys.unraisablehook = lambda hook: ignored.append((type(hook.exc_value).__name__, hook.err_msg.partition("<")[0],
                                                      hook.object))
    client = client_context(check_hostname=False)
    for name in ("localhost", "other.localhost", "refused.localhost", "broken.localhost", "strange.localhost", None):
        pair = Pair(client, server, name)
        print(pair.handshake(), pair.server.context is second)
    sys.unraisablehook = sys.__unraisablehook__
    print(events, ignored)

    messages = []
    watched = client_context()
    watched._msg_callback = lambda connection, direction, version, kind, message, data: messages.append(
        (type(connection).__name__, direction, version, kind, message, len(data) > 0))
    print(Pair(watched, server_context()).handshake(), len(messages) > 5, messages[:4])
    print(attempt(setattr, watched, "_msg_callback", 5), callable(watched._msg_callback))

    def failing(*args):
        raise ValueError("in the callback")
    failed = client_context()
    failed._msg_callback = failing
    print(Pair(failed, server_context()).handshake()[0])

    log = os.path.join(SCRATCH, "keys.log")
    logged = client_context(keylog_filename=log)
    print(Pair(logged, server_context()).handshake(), logged.keylog_filename == log)
    logged.keylog_filename = None
    with open(log) as file:
        lines = file.read().splitlines()
    print(lines[0], sorted(line.split()[0] for line in lines[1:]))
    os.remove(log)
    print(attempt(setattr, logged, "keylog_filename", "/no/such/directory/file"),
          attempt(setattr, logged, "keylog_filename", 1.5))


def shared_keys():
    keys = {"client": bytes.fromhex("c0ffee"), "other": b"another"}
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.maximum_version = ssl.TLSVersion.TLSv1_2
    server.set_ciphers("PSK")
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.check_hostname = False
    client.verify_mode = ssl.CERT_NONE
    client.maximum_version = ssl.TLSVersion.TLSv1_2
    client.set_ciphers("PSK")
    seen = []

    def server_key(identity):
        seen.append(identity)
        return keys.get(identity, b"")

    def client_key(hint):
        seen.append(hint)
        return "client", keys["client"]

    server.set_psk_server_callback(server_key, "a hint")
    client.set_psk_client_callback(client_key)
    pair = Pair(client, server, None)
    print(pair.handshake(), pair.client.version(), seen)
    client.set_psk_client_callback(lambda hint: ("other", b"wrong"))
    print(Pair(client, server, None).handshake()[1][3])
    client.set_psk_client_callback(None)
    server.set_psk_server_callback(None)


def sessions():
    server = server_context(maximum_version=ssl.TLSVersion.TLSv1_2)
    client = client_context()
    first = Pair(client, server)
    first.handshake()
    session = first.client.session
    print(type(session), session.has_ticket, session.ticket_lifetime_hint, session.timeout, len(session.id),
          session.time > 0)
    second = Pair(client, server, session=session)
    print(second.handshake(), second.client.session_reused, second.server.session_reused,
          second.client.session == session)
    print(session == first.client.session, session != 5,
          attempt(client.wrap_bio, ssl.MemoryBIO(), ssl.MemoryBIO(), server_hostname="localhost", session=5))
    print(attempt(setattr, second.client, "session", session))
    print(attempt(client_context().wrap_bio, ssl.MemoryBIO(), ssl.MemoryBIO(), server_hostname="localhost",
                  session=session))
    print(server.session_stats()["hits"], server.session_stats()["accept"])


def sockets():
    listener = socket.create_server(("127.0.0.1", 0))
    address = listener.getsockname()
    context = server_context()
    log = []

    def serve():
        while True:
            connection, peer = listener.accept()
            try:
                with context.wrap_socket(connection, server_side=True) as secure:
                    while True:
                        data = secure.recv(1000)
                        if not data:
                            break
                        if data == b"stop":
                            return
                        if data == b"sleep":
                            secure.recv(1)
                            break
                        if data == b"vanish":
                            os.close(secure.detach())
                            break
                        if data == b"unwrap":
                            plain = secure.unwrap()
                            plain.sendall(b"plain")
                            plain.close()
                            break
                        secure.sendall(data * 1000)
            except OSError as error:
                log.append(shown(error))

    thread = threading.Thread(target=serve)
    thread.start()
    client = client_context()

    def connect(**options):
        return client.wrap_socket(socket.create_connection(address), server_hostname="localhost", **options)

    with connect() as secure:
        print(secure.version(), secure.server_hostname, secure.server_side, secure.context is client,
              secure.gettimeout())
        secure.sendall(b"0123456789")
        total = 0
        while total < 10000:
            total += len(secure.recv(65536))
        print(total, secure.pending())
        print(attempt(secure.recvfrom, 5), attempt(secure.sendto, b"x", address), attempt(secure.recvmsg, 5),
              attempt(secure.dup))
        print(attempt(secure.recv, 5, 1), attempt(secure.send, b"x", 1))
        buffer = bytearray(4)
        secure.send(b"ab")
        print(secure.recv_into(buffer), buffer, secure.recv_into(buffer, 2), secure.read(2))
        rest = 2000 - 8
        while rest:
            rest -= len(secure.recv(rest))
        secure.send(b"unwrap")
        plain = secure.unwrap()
        print(type(plain).__name__, plain.recv(10), plain.recv(10))
        plain.close()
    with connect() as secure:
        secure.settimeout(0.2)
        print(attempt(secure.recv, 5))
        secure.setblocking(False)
        print(attempt(secure.recv, 5))
        secure.settimeout(5)
        secure.send(b"sleep")
    with connect(do_handshake_on_connect=False) as secure:
        print(attempt(secure.getpeercert), secure.version())
        secure.do_handshake()
        print(secure.getpeercert()["subject"], ssl.get_protocol_name(secure.context.protocol))
        file = secure.makefile("rwb")
        file.write(b"line\n")
        file.flush()
        print(file.readline(), file.read(10))
        file.close()
    with connect(suppress_ragged_eofs=False) as secure:
        secure.send(b"vanish")
        print(attempt(secure.recv, 5))
    print(ssl.get_server_certificate(address, ca_certs=CERT) == open(CERT).read())
    print(attempt(client.wrap_socket, socket.socket(socket.AF_INET, socket.SOCK_DGRAM)))
    unconnected = client.wrap_socket(socket.socket(), server_hostname="localhost")
    print(attempt(unconnected.do_handshake), attempt(unconnected.read), unconnected.version())
    print(unconnected.connect_ex(address), unconnected.version())
    unconnected.sendall(b"stop")
    thread.join()
    unconnected.close()
    print(attempt(unconnected.read), attempt(unconnected.recv, 5))
    listener.close()
    print(log)

    quiet, other = socket.socketpair()
    quiet.settimeout(0.2)
    print(attempt(client.wrap_socket, quiet, server_hostname="localhost"))
    quiet.close()
    other.close()
    here, there = socket.socketpair()
    secure = client.wrap_socket(here, server_hostname="localhost", do_handshake_on_connect=False)
    there.close()
    print(attempt(secure.do_handshake))
    secure.close()


def threads():
    """Handshakes and data in several threads at a time, with collections."""
    listener = socket.create_server(("127.0.0.1", 0))
    context = server_context()
    client = client_context()
    names = []
    context.sni_callback = lambda connection, name, own: names.append(name)
    results = []

    def serve(connection):
        with context.wrap_socket(connection, server_side=True) as secure:
            while data := secure.recv(65536):
                secure.sendall(data)

    def ask(number):
        with client.wrap_socket(socket.create_connection(listener.getsockname()),
                                server_hostname="localhost") as secure:
            text = str(number).encode() * 30000
            for _ in range(3):
                secure.sendall(text)
                left = len(text)
                while left:
                    left -= len(secure.recv(left))
            results.append(number)

    askers = [threading.Thread(target=ask, args=(i,)) for i in range(6)]
    for thread in askers:
        thread.start()
    servers = []
    for _ in askers:
        servers.append(threading.Thread(target=serve, args=(listener.accept()[0],)))
        servers[-1].start()
        gc.collect()
    for thread in askers + servers:
        thread.join()
    listener.close()
    print(sorted(results), names)


for part in (constants, contexts, stores, memory, exchange, refusals, callbacks, shared_keys, sessions, sockets,
             threads):
    print("--", part.__name__, flush=True)
    part()
