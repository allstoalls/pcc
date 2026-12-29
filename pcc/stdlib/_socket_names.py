"""The name service of Linux for ``_socket``.

CPython asks the C library, which a program of pcc does not have. This module
reads what the library reads: ``/etc/hosts``, ``/etc/services``,
``/etc/protocols`` and ``/etc/resolv.conf``, and asks the name servers. The
numbers of errors and flags are those of the GNU C library, as is the order of
the results (RFC 6724). It does not read ``/etc/nsswitch.conf``: names are
looked up in the hosts file first and then in the DNS.
"""
import _socket_inet as _inet

AI_PASSIVE = 1
AI_CANONNAME = 2
AI_NUMERICHOST = 4
AI_V4MAPPED = 8
AI_ALL = 16
AI_ADDRCONFIG = 32
AI_NUMERICSERV = 1024
_AI_KNOWN = 0x1FF | AI_NUMERICSERV
NI_NUMERICHOST = 1
NI_NUMERICSERV = 2
NI_NOFQDN = 4
NI_NAMEREQD = 8
NI_DGRAM = 16
_NI_KNOWN = 0xFF

EAI_BADFLAGS = -1
EAI_NONAME = -2
EAI_AGAIN = -3
EAI_FAIL = -4
EAI_NODATA = -5
EAI_FAMILY = -6
EAI_SOCKTYPE = -7
EAI_SERVICE = -8
EAI_ADDRFAMILY = -9
HOST_NOT_FOUND = 1
TRY_AGAIN = 2
NO_RECOVERY = 3
NO_DATA = 4

MESSAGES = {
    EAI_ADDRFAMILY: "Address family for hostname not supported",
    EAI_AGAIN: "Temporary failure in name resolution",
    EAI_BADFLAGS: "Bad value for ai_flags",
    EAI_FAIL: "Non-recoverable failure in name resolution",
    EAI_FAMILY: "ai_family not supported",
    -10: "Memory allocation failure",
    EAI_NODATA: "No address associated with hostname",
    EAI_NONAME: "Name or service not known",
    EAI_SERVICE: "Servname not supported for ai_socktype",
    EAI_SOCKTYPE: "ai_socktype not supported",
    -11: "System error",
}
HOST_MESSAGES = {
    0: "Resolver Error 0 (no error)",
    HOST_NOT_FOUND: "Unknown host",
    TRY_AGAIN: "Host name lookup failure",
    NO_RECOVERY: "Unknown server error",
    NO_DATA: "No address associated with name",
}

FOLDER = "/etc/"
PORT = 53  # of the name servers

INET = 2
INET6 = 10
_STREAM = 1
_DATAGRAM = 2
_A = 1
_CNAME = 5
_PTR = 12
_AAAA = 28


# ----------------------------------------------------------------- the files

def _rows(name):
    """The words of each line of a file in /etc, without its comments."""
    try:
        with open(FOLDER + name, "rb") as file:
            text = file.read()
    except OSError:
        return []
    rows = []
    for line in text.split(b"\n"):
        words = line.partition(b"#")[0].split()
        if len(words) > 1:
            rows.append(words)
    return rows


def _service_entry(words):
    """The port and protocol of a line of /etc/services, or None."""
    port, slash, protocol = words[1].partition(b"/")
    if not slash or not port.isdigit():
        return None
    return int(port) & 0xFFFF, protocol


def service_port(name, protocol):
    for words in _rows("services"):
        if name == words[0] or name in words[2:]:
            entry = _service_entry(words)
            if entry is not None and (protocol is None or entry[1] == protocol):
                return entry[0]
    return None


def port_service(port, protocol):
    for words in _rows("services"):
        entry = _service_entry(words)
        if entry is not None and entry[0] == port and (protocol is None or entry[1] == protocol):
            return words[0].decode("utf-8", "surrogateescape")
    return None


def protocol_number(name):
    for words in _rows("protocols"):
        if (name == words[0] or name in words[2:]) and words[1].isdigit():
            return int(words[1])
    return None


def _host_rows():
    """(family, packed address, names) of each line of /etc/hosts."""
    rows = []
    for words in _rows("hosts"):
        packed = _inet.read_ipv4(words[0])
        family = INET
        if packed is None:
            packed = _inet.read_ipv6(words[0].partition(b"%")[0])
            family = INET6
        if packed is not None:
            rows.append((family, packed, words[1:]))
    return rows


def _hosts_entry(name, families):
    """The canonical name, aliases and addresses of a name in the hosts file,
    or None.

    The GNU C library keeps repeated addresses. When only IPv4 is wanted, it
    reads an IPv4-mapped address and the loopback address of IPv6 as IPv4.
    """
    name = name.lower()
    canonical = None
    aliases = []
    addresses = []
    for family, packed, names in _host_rows():
        if family == INET6 and INET6 not in families:
            if packed[:12] == bytes(10) + b"\xff\xff":
                family, packed = INET, packed[12:]
            elif packed == bytes(15) + b"\x01":
                family, packed = INET, b"\x7f\x00\x00\x01"
        if family not in families or name not in [item.lower() for item in names]:
            continue
        if canonical is None:
            canonical = names[0]
        elif names[0] != canonical and names[0] not in aliases:
            aliases.append(names[0])
        for item in names[1:]:
            if item not in aliases and item != canonical:
                aliases.append(item)
        addresses.append((family, packed))
    return None if canonical is None else (canonical, aliases, addresses)


# ------------------------------------------------------------------- the DNS

class _Settings:
    """What /etc/resolv.conf says."""

    __slots__ = ("servers", "search", "dots", "timeout", "attempts", "rotate", "stream")

    def __init__(self):
        self.servers = []
        self.search = None
        self.dots = 1
        self.timeout = 5
        self.attempts = 2
        self.rotate = False
        self.stream = False
        for words in _rows("resolv.conf"):
            if words[0] == b"nameserver" and len(self.servers) < 3:
                self._server(words[1])
            elif words[0] == b"domain":
                self.search = [words[1]]
            elif words[0] == b"search":
                self.search = words[1:]
            elif words[0] == b"options":
                for option in words[1:]:
                    self._option(option)
        if not self.servers:
            self.servers.append((INET, b"\x7f\0\0\1", b""))
        if self.search is None:
            self.search = []
            domain = _own_name().partition(b".")[2]
            if domain:
                self.search.append(domain)

    def _server(self, word):
        packed = _inet.read_loose(word, False)
        if packed is not None:
            self.servers.append((INET, packed, b""))
            return
        address, mark, scope = word.partition(b"%")
        packed = _inet.read_ipv6(address)
        if packed is not None:
            self.servers.append((INET6, packed, scope))

    def _option(self, option):
        name, colon, value = option.partition(b":")
        number = int(value) if value.isdigit() else 0
        if name == b"ndots" and colon:
            self.dots = min(number, 15)
        elif name == b"timeout" and colon:
            self.timeout = min(number, 30)
        elif name == b"attempts" and colon:
            self.attempts = min(number, 5)
        elif option == b"rotate":
            self.rotate = True
        elif option == b"use-vc":
            self.stream = True


def _own_name():
    try:
        with open("/proc/sys/kernel/hostname", "rb") as file:
            return file.read().strip()
    except OSError:
        return b""


def _question(name, kind):
    """The question section for a name; None when no name can be so."""
    if name[-1:] == b".":
        name = name[:-1]
    parts = []
    for label in name.split(b"."):
        if not 1 <= len(label) <= 63:
            return None
        parts.append(bytes((len(label),)) + label)
    text = b"".join(parts)
    if len(text) > 254:
        return None
    return text + bytes((0, 0, kind, 0, 1))


def _read_name(message, place):
    """A name in a message and the place after it."""
    labels = []
    after = -1
    steps = 0
    while True:
        size = message[place]
        if size >= 192:
            if after < 0:
                after = place + 2
            place = (size & 63) << 8 | message[place + 1]
            steps += 1
            if steps > 128:
                raise ValueError("a name that refers to itself")
            continue
        place += 1
        if size == 0:
            return b".".join(labels), after if after >= 0 else place
        if size > 63 or place + size > len(message):
            raise ValueError("a damaged name")
        labels.append(message[place:place + size])
        place += size


def _answers(message, question):
    """(name, type, data) of the answers, where the data of CNAME and PTR
    records is a name."""
    place = 12 + len(question)
    found = []
    for _ in range(message[6] << 8 | message[7]):
        name, place = _read_name(message, place)
        kind = message[place] << 8 | message[place + 1]
        family = message[place + 2] << 8 | message[place + 3]
        size = message[place + 8] << 8 | message[place + 9]
        place += 10
        if place + size > len(message):
            raise ValueError("a damaged answer")
        if family == 1:
            if kind == _CNAME or kind == _PTR:
                found.append((name, kind, _read_name(message, place)[0]))
            else:
                found.append((name, kind, message[place:place + size]))
        place += size
    return found


def _numbers(count):
    with open("/dev/urandom", "rb", 0) as file:
        return file.read(2 * count)


def _is_answer(message, query):
    """Whether a message answers a query: number, flag and question."""
    return (len(message) >= len(query) and message[:2] == query[:2] and message[2] & 0x80
            and message[4:6] == b"\0\1" and message[12:len(query)].lower() == query[12:].lower())


def _read_all(sock, size):
    parts = []
    while size:
        part = sock.recv(size)
        if not part:
            raise OSError("the name server closed the connection")
        parts.append(part)
        size -= len(part)
    return b"".join(parts)


def _connect(server, kind, timeout):
    import _socket
    family, packed, scope = server
    sock = _socket.socket(_socket.AF_INET if family == INET else _socket.AF_INET6, kind)
    try:
        sock.settimeout(timeout)
        if family == INET:
            sock.connect((_inet.write_ipv4(packed), PORT))
        else:
            number = 0
            if scope:
                number = int(scope) if scope.isdigit() else _socket.if_nametoindex(scope)
            sock.connect((_inet.write_ipv6(packed), PORT, 0, number))
    except BaseException:
        sock.close()
        raise
    return sock


def _by_stream(server, query, timeout):
    """The answer to one query over TCP."""
    sock = _connect(server, _STREAM, timeout)
    try:
        sock.sendall(len(query).to_bytes(2, "big") + query)
        return _read_all(sock, int.from_bytes(_read_all(sock, 2), "big"))
    finally:
        sock.close()


def _exchange(server, queries, timeout, stream):
    """Ask one server. The answers replace None in the result; a server that
    fails to answer one (SERVFAIL, NOTIMP, REFUSED) leaves it."""
    from time import monotonic
    results = [None] * len(queries)
    if stream:
        for place in range(len(queries)):
            results[place] = _by_stream(server, queries[place], timeout)
    else:
        sock = _connect(server, _DATAGRAM, timeout)
        try:
            for query in queries:
                sock.send(query)
            waiting = list(range(len(queries)))
            deadline = monotonic() + timeout
            while waiting:
                left = deadline - monotonic()
                if left <= 0:
                    break
                sock.settimeout(left)
                try:
                    message = sock.recv(65535)
                except OSError:
                    break
                for place in waiting:
                    if _is_answer(message, queries[place]):
                        waiting.remove(place)
                        if message[2] & 2:  # cut short
                            message = _by_stream(server, queries[place], timeout)
                        results[place] = message
                        break
        finally:
            sock.close()
    for place in range(len(results)):
        message = results[place]
        if message is not None and (not _is_answer(message, queries[place]) or message[3] & 15 not in (0, 3)):
            results[place] = None
    return results


def _ask(settings, name, kinds):
    """The messages for the types of record of a name; None for each that no
    server answered."""
    questions = [_question(name, kind) for kind in kinds]
    if None in questions:
        return [b"\0\0\x80\3" + bytes(8)] * len(kinds)
    numbers = _numbers(len(kinds))
    results = [None] * len(kinds)
    servers = settings.servers
    if settings.rotate and len(servers) > 1:
        start = numbers[0] % len(servers)
        servers = servers[start:] + servers[:start]
    for attempt in range(settings.attempts):
        for server in servers:
            timeout = settings.timeout << attempt
            if attempt:
                timeout //= len(servers)
            open_ones = [place for place in range(len(kinds)) if results[place] is None]
            queries = [numbers[2 * place:2 * place + 2] + b"\1\0\0\1\0\0\0\0\0\0" + questions[place]
                       for place in open_ones]
            try:
                answers = _exchange(server, queries, timeout or 1, settings.stream)
            except OSError:
                continue
            for place, answer in zip(open_ones, answers):
                results[place] = answer
            if None not in results:
                return results
    return results


def _records(message, question, kind):
    """The canonical name, the aliases and the data of a type's records."""
    canonical = None
    aliases = []
    data = []
    for name, found, value in _answers(message, question):
        if canonical is None:
            canonical = name
        if found == _CNAME:
            if name.lower() == canonical.lower():
                aliases.append(name)
                canonical = value
        elif found == kind and name.lower() == canonical.lower():
            data.append(value)
    return canonical, aliases, data


def _find(name, kinds, search):
    """The records of a name: (canonical name, aliases, [(type, data)]), or
    the h_errno of the failure. ``search`` tries the domains of the
    settings."""
    settings = _Settings()
    names = [name]
    if search and name[-1:] != b".":
        longer = [name + b"." + domain for domain in settings.search if domain != b"."]
        names = [name] + longer if name.count(b".") >= settings.dots else longer + [name]
    failure = HOST_NOT_FOUND
    for candidate in names:
        messages = _ask(settings, candidate, kinds)
        canonical = None
        aliases = []
        data = []
        exists = failed = False
        for kind, message in zip(kinds, messages):
            if message is None:
                failed = True
                continue
            if message[3] & 15 == 3:
                continue
            exists = True
            try:
                first, others, values = _records(message, _question(candidate, kind), kind)
            except (IndexError, ValueError):
                failed = True
                continue
            if values and (canonical is None or not data):
                canonical = first
            for other in others:
                if other not in aliases:
                    aliases.append(other)
            for value in values:
                data.append((kind, value))
        if data:
            return canonical, aliases, data
        if failed:
            failure = TRY_AGAIN
            if not search:
                break
        elif exists and failure == HOST_NOT_FOUND:
            failure = NO_DATA
    return failure


def _entry(name, families, search=True):
    """The canonical name, aliases and addresses [(family, packed)] of a host
    name, or an h_errno."""
    entry = _hosts_entry(name, families)
    if entry is not None:
        return entry
    kinds = []
    if INET in families:
        kinds.append(_A)
    if INET6 in families:
        kinds.append(_AAAA)
    found = _find(name, kinds, search)
    if isinstance(found, int):
        return found
    canonical, aliases, records = found
    addresses = []
    for kind, value in records:
        if len(value) == (4 if kind == _A else 16):
            addresses.append((INET if kind == _A else INET6, value))
    return (canonical, aliases, addresses) if addresses else NO_DATA


def _reverse_name(family, packed):
    if family == INET:
        return b"%d.%d.%d.%d.in-addr.arpa" % (packed[3], packed[2], packed[1], packed[0])
    digits = []
    for number in packed[::-1]:
        digits.append("%x.%x." % (number & 15, number >> 4))
    return "".join(digits).encode("ascii") + b"ip6.arpa"


def _name_of(family, packed):
    """The name and aliases of an address, or an h_errno."""
    for row_family, address, names in _host_rows():
        if row_family == family and address == packed:
            return names[0], names[1:]
    found = _find(_reverse_name(family, packed), [_PTR], False)
    if isinstance(found, int):
        return found
    names = [value for _, value in found[2]]
    return names[0], names[1:]


def _shown(name):
    return name.decode("utf-8", "surrogateescape")


def host_by_name(name):
    """gethostbyname(): (name, aliases, packed addresses, family), or an
    h_errno."""
    packed = _inet.read_loose(name, False)
    if packed is not None:
        return _shown(name), [], [packed], INET
    entry = _entry(name, (INET,))
    if isinstance(entry, int):
        return entry
    canonical, aliases, addresses = entry
    return _shown(canonical), [_shown(item) for item in aliases], [item[1] for item in addresses], INET


def host_by_address(family, packed):
    """gethostbyaddr(), with a result like that of host_by_name()."""
    if family == INET6 and packed[:12] == bytes(10) + b"\xff\xff":
        family = INET
        packed = packed[12:]
    entry = _name_of(family, packed)
    if isinstance(entry, int):
        return entry
    return _shown(entry[0]), [_shown(item) for item in entry[1]], [packed], family


# -------------------------------------------------------------- getaddrinfo()

# The type, protocol and name in /etc/services of each kind of socket. The
# result for no type in particular has the first two and the last.
_KINDS = (
    (_STREAM, 6, b"tcp"), (_DATAGRAM, 17, b"udp"), (6, 33, b"dccp"), (_DATAGRAM, 136, b"udplite"),
    (_STREAM, 132, b"sctp"), (5, 132, b"sctp"), (3, 0, None),
)


def _services(port, kind, protocol, flags):
    """[(type, protocol, port)] for the arguments, or an EAI number."""
    number = 0
    name = None
    if port is not None:
        digits = port.strip()
        if digits[:1] in (b"+", b"-"):
            digits = digits[1:]
        if digits.isdigit():
            number = int(digits)
            if port.strip()[:1] == b"-":
                number = -number
            if number & 0xFFFFFFFF & 0x80000000:
                name = port
        elif flags & AI_NUMERICSERV or not port:
            return EAI_NONAME
        else:
            name = port
    chosen = []
    for entry in _KINDS:
        if (not kind or kind == entry[0]) and (not protocol or entry[2] is None or protocol == entry[1]):
            chosen.append(entry)
    if not chosen:
        return EAI_SOCKTYPE if kind else EAI_SERVICE
    if kind or protocol:
        entry = chosen[0]
        if port is not None and entry[2] is None:
            return EAI_SERVICE
        if name is None:
            return [(entry[0], protocol if entry[2] is None else entry[1], number & 0xFFFF)]
        found = service_port(name, entry[2])
        return EAI_SERVICE if found is None else [(entry[0], entry[1], found)]
    if name is None:
        return [(entry[0], entry[1], number & 0xFFFF) for entry in (_KINDS[0], _KINDS[1], _KINDS[-1])]
    found = []
    for entry in _KINDS[:-1]:
        place = service_port(name, entry[2])
        if place is not None:
            found.append((entry[0], entry[1], place))
    return found or EAI_SERVICE


def _numeric(host, family):
    """[(family, packed, scope)] for a numeric address, an EAI number, or None
    for a name."""
    packed = _inet.read_loose(host, False)
    if packed is not None:
        return EAI_ADDRFAMILY if family == INET6 else [(INET, packed, 0)]
    address, mark, scope = host.partition(b"%")
    packed = _inet.read_ipv6(address)
    if packed is None:
        return None
    if family == INET:
        if packed[:12] == bytes(10) + b"\xff\xff":
            return [(INET, packed[12:], 0)]
        return EAI_ADDRFAMILY
    number = 0
    if mark:
        if scope.isdigit():
            number = int(scope)
        else:
            import _socket
            try:
                number = _socket.if_nametoindex(scope)
            except OSError:
                return EAI_NONAME
    return [(INET6, packed, number)]


def _named(host, family, flags):
    """The canonical name and [(family, packed, scope)] for a host name, or an
    EAI number."""
    wanted = (INET, INET6) if family == 0 else (family,)
    if flags & AI_ADDRCONFIG:
        present = _configured()
        if present:
            left = tuple([item for item in wanted if item in present])
            if not left and not (family == INET6 and flags & AI_V4MAPPED):
                return EAI_NODATA
            wanted = left or wanted
    entry = _entry(host, wanted)
    mapped = family == INET6 and flags & AI_V4MAPPED
    addresses = [] if isinstance(entry, int) else [(kind, packed, 0) for kind, packed in entry[2]]
    if mapped and (not addresses or flags & AI_ALL):
        more = _entry(host, (INET,))
        if not isinstance(more, int):
            addresses += [(INET6, bytes(10) + b"\xff\xff" + packed, 0) for _, packed in more[2]]
            entry = more
    if not addresses:
        return {HOST_NOT_FOUND: EAI_NONAME, NO_DATA: EAI_NODATA, TRY_AGAIN: EAI_AGAIN}.get(entry, EAI_FAIL)
    return entry[0], addresses


def _configured():
    """The families of which this machine has more than a loopback address."""
    import _socket
    families = []
    for row in _table("route")[1:]:
        if row[0] != b"lo" and INET not in families:
            families.append(INET)
    for row in _table("if_inet6"):
        if row[5] != b"lo" and INET6 not in families:
            families.append(INET6)
    return families


def _table(name):
    try:
        with open("/proc/net/" + name, "rb") as file:
            return [row for row in [line.split() for line in file.read().split(b"\n")] if row]
    except OSError:
        return []


def look_up(host, port, family, kind, protocol, flags):
    """getaddrinfo(): [(family, type, protocol, canonical name, packed
    address, port, scope)], or an EAI number."""
    if host == b"*":
        host = None
    if port == b"*":
        port = None
    if host is None and port is None:
        return EAI_NONAME
    if flags & ~_AI_KNOWN or flags & AI_CANONNAME and host is None:
        return EAI_BADFLAGS
    if family not in (0, INET, INET6):
        return EAI_FAMILY
    services = _services(port, kind, protocol, flags)
    if isinstance(services, int):
        return services
    canonical = host
    if host is None:
        addresses = []
        if family != INET:
            addresses.append((INET6, bytes(16) if flags & AI_PASSIVE else bytes(15) + b"\1", 0))
        if family != INET6:
            addresses.append((INET, bytes(4) if flags & AI_PASSIVE else b"\x7f\0\0\1", 0))
    else:
        addresses = _numeric(host, family)
        if addresses is None:
            if flags & AI_NUMERICHOST:
                return EAI_NONAME
            found = _named(host, family, flags)
            if isinstance(found, int):
                return found
            canonical, addresses = found
        elif addresses == EAI_ADDRFAMILY and family == INET6 and flags & AI_V4MAPPED:
            packed = _inet.read_loose(host, False)
            if packed is not None:
                addresses = [(INET6, bytes(10) + b"\xff\xff" + packed, 0)]
        if isinstance(addresses, int):
            return addresses
    if len(addresses) > 1:
        addresses = _sorted(addresses)
    results = []
    name = _shown(canonical) if flags & AI_CANONNAME else ""
    for address_family, packed, scope in addresses:
        for service in services:
            results.append((address_family, service[0], service[1], name, packed, service[2], scope))
            name = ""
    return results


# ------------------------------------------------------- the order of RFC 6724

# The prefix, its length, the precedence and the label.
_POLICY = (
    (bytes(15) + b"\1", 128, 50, 0), (bytes(10) + b"\xff\xff", 96, 10, 4), (bytes(12), 96, 20, 3),
    (b"\x20\1\0\0", 32, 40, 7), (b"\x20\2", 16, 30, 2), (b"\xfe\xc0", 10, 40, 5), (b"\xfc", 7, 40, 6),
    (b"", 0, 40, 1),
)


def _begins(packed, prefix, bits):
    whole = bits >> 3
    if packed[:whole] != prefix[:whole]:
        return False
    rest = bits & 7
    return not rest or packed[whole] >> 8 - rest == prefix[whole] >> 8 - rest


def _policy(packed):
    for prefix, bits, precedence, label in _POLICY:
        if _begins(packed, prefix, bits):
            return precedence, label
    return 40, 1


def _scope(packed):
    if packed[:12] == bytes(10) + b"\xff\xff":
        # The link-local and loopback networks of IPv4.
        return 2 if packed[12] == 127 or packed[12:14] == b"\xa9\xfe" else 14
    if packed[0] == 255:
        return packed[1] & 15
    if packed == bytes(15) + b"\1" or _begins(packed, b"\xfe\x80", 10):
        return 2
    return 5 if _begins(packed, b"\xfe\xc0", 10) else 14


def _source(family, packed, scope):
    """The own address that a connection would have, as an IPv6 one, or
    None."""
    import _socket
    try:
        sock = _socket.socket(_socket.AF_INET if family == INET else _socket.AF_INET6, _DATAGRAM)
    except OSError:
        return None
    try:
        if family == INET:
            sock.connect((_inet.write_ipv4(packed), 1))
            return bytes(10) + b"\xff\xff" + _inet.read_ipv4(sock.getsockname()[0].encode("ascii"))
        sock.connect((_inet.write_ipv6(packed), 1, 0, scope))
        return _inet.read_ipv6(sock.getsockname()[0].partition("%")[0].encode("ascii"))
    except OSError:
        return None
    finally:
        sock.close()


def _common_bits(left, right):
    count = 0
    for a, b in zip(left, right):
        if a != b:
            different = a ^ b
            while not different & 128:
                different <<= 1
                count += 1
            return count
        count += 8
    return count


def _sorted(addresses):
    """The addresses, the best first. The key of each has the rules that
    compare it with any other; the longest common prefix counts only between
    IPv6 addresses."""
    items = []
    for place in range(len(addresses)):
        family, packed, scope = addresses[place]
        full = packed if family == INET6 else bytes(10) + b"\xff\xff" + packed
        source = _source(family, packed, scope)
        precedence, label = _policy(full)
        size = _scope(full)
        key = (source is None, source is not None and size != _scope(source),
               source is not None and label != _policy(source)[1], -precedence, size)
        items.append((key, family, 0 if source is None or family == INET else _common_bits(full, source), addresses[place]))
    # An insertion sort: the last rule does not order all the pairs.
    ordered = []
    for item in items:
        place = len(ordered)
        while place > 0:
            other = ordered[place - 1]
            if not (item[0] < other[0] or item[0] == other[0] and item[1] == other[1] and item[2] > other[2]):
                break
            place -= 1
        ordered.insert(place, item)
    return [item[3] for item in ordered]


# -------------------------------------------------------------- getnameinfo()

def name_of(family, packed, port, scope, flags):
    """getnameinfo(): the host and the service, or an EAI number."""
    if flags & ~_NI_KNOWN:
        return EAI_BADFLAGS
    host = None
    if not flags & NI_NUMERICHOST:
        entry = _name_of(family, packed)
        if not isinstance(entry, int):
            host = _shown(entry[0])
            if flags & NI_NOFQDN:
                domain = _shown(_own_name().partition(b".")[2])
                if domain and host.endswith("." + domain):
                    host = host[:-len(domain) - 1]
        elif entry == TRY_AGAIN and flags & NI_NAMEREQD:
            return EAI_AGAIN
    if host is None:
        if flags & NI_NAMEREQD:
            return EAI_NONAME
        if family == INET:
            host = _inet.write_ipv4(packed)
        else:
            host = _inet.write_ipv6(packed)
            if scope:
                import _socket
                name = str(scope)
                if _begins(packed, b"\xfe\x80", 10) or packed[0] == 255 and packed[1] & 15 == 2:
                    try:
                        name = _socket.if_indextoname(scope)
                    except OSError:
                        pass
                host += "%" + name
    service = None
    if not flags & NI_NUMERICSERV:
        service = port_service(port, b"udp" if flags & NI_DGRAM else b"tcp")
    return host, str(port) if service is None else service
