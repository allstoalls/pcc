"""The Python port of ``pyexpat`` beside CPython's C module.

Both parse the same documents in the same pieces and must call the same
handlers with the same arguments at the same positions, and fail alike. The
documents are random: half are well-formed with entities, DTDs and external
entities, the others are damaged. A failure prints the seed of its session.
"""
from __future__ import annotations

import gc
import importlib.util
import io
import random
import sys
import weakref
from pathlib import Path

import pyexpat as reference
import pytest

_STDLIB = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"

_NAMES = ("a", "b", "c", "x", "\xe9l", "a-b", "_1", "\u4e2d")
_PREFIXED = ("p:a", "q:b", "p:x", "xml:lang")
_TEXTS = ("t", "hello world", "\n", "\r\n", "\r", "  ", "\t", "\xe9", "\u4e2d\u6587", "\U0001f600",
          "]", "]]", ">", "\ufffd", "z" * 30)
_REFERENCES = ("&lt;", "&amp;", "&quot;", "&#65;", "&#x20;", "&#13;", "&#10;", "&#x4e2D;", "&#128512;", "&#60;",
               "&e1;", "&e2;", "&e3;", "&x1;", "&x2;")
_BAD_REFERENCES = ("&un;", "&#0;", "&#xFFFF;", "&#x110000;", "&u1;", "&#;", "& ")
_DAMAGE = ("<", ">", "&", ";", "'", '"', "/", "=", "]]>", "<!", "<?", "?>", "-->", "<!--", "%", "#", "[", "]", "|",
           "(", ")", "*", ":", "\0", "\x0b", " ", "\n", "\r", "\uffff", "\u0300", "<![CDATA[", "xml", "&#")
_ENCODINGS = (("utf-8", None), ("utf-8", None), ("utf-8", "utf-8"), ("utf-16", "utf-16"), ("utf-16-le", None),
              ("utf-16-be", "utf-16be"), ("utf-8-sig", None), ("latin-1", "iso-8859-1"), ("ascii", "us-ascii"),
              ("cp1252", "cp1252"), ("koi8-r", "koi8-r"), ("latin-1", "utf-8"), ("utf-8", "utf-16"),
              ("utf-8", "no-such"), ("utf-8", "gbk"))
_SETTINGS = ("buffer_text", "ordered_attributes", "specified_attributes", "namespace_prefixes")


@pytest.fixture(scope="module")
def port():
    """The port, loaded under its own name; it finds its other modules by theirs."""
    names = ("_expat_scan", "_expat_roles", "_expat")
    kept = {name: sys.modules.get(name) for name in ("pyexpat.errors", "pyexpat.model", *names)}
    module = None
    try:
        for name, file in [(name, name) for name in names] + [("pcc_pyexpat_port", "pyexpat")]:
            spec = importlib.util.spec_from_file_location(name, _STDLIB / (file + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
        yield module
    finally:
        for name, old in kept.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old
        sys.modules.pop("pcc_pyexpat_port", None)


class Documents:
    def __init__(self, r: random.Random):
        self.r = r
        self.damaged = r.random() < 0.4
        self.dtd = r.random() < 0.6
        self.names = r.sample(_NAMES, 4) + (r.sample(_PREFIXED, 2) if r.random() < 0.4 else [])

    def space(self, needed=True):
        return self.r.choice((" ", " ", "\n", "\t", "\r\n")) if needed or self.r.random() < 0.2 else ""

    def text(self):
        return "".join(self.r.choices(_TEXTS, k=self.r.randint(0, 3)))

    def reference(self):
        if self.r.random() < (0.2 if self.damaged else 0.03):
            return self.r.choice(_BAD_REFERENCES)
        return self.r.choice(_REFERENCES if self.dtd else _REFERENCES[:10])

    def literal(self, text):
        quote = self.r.choice("'\"")
        return quote + text.replace(quote, "").replace("<", "") + quote

    def value(self):
        parts = [self.r.choice(_TEXTS + ("a  b", " a")) for _ in range(self.r.randint(0, 2))]
        if self.r.random() < 0.3:
            parts.append(self.r.choice(("&lt;", "&#9;", "&#38;") + (("&e1;", "&e3;", "&x1;") if self.dtd else ())))
        return self.literal("".join(parts))

    def attributes(self):
        names = self.r.sample(self.names, self.r.choice((0, 0, 1, 1, 2)))
        result = "".join(self.space() + name + self.space(False) + "=" + self.value() for name in names)
        if self.r.random() < 0.1:
            result += self.space() + self.r.choice(("xmlns", "xmlns:p", "xmlns:q")) + "='" + self.r.choice(
                ("u", "v", "u|v", "", "http://www.w3.org/XML/1998/namespace")) + "'"
        return result + self.space(False)

    def misc(self):
        return self.r.choice(("<!--" + self.text() + "-->", "<?pi " + self.text() + "?>", "<?x?>", self.space()))

    def content(self, depth):
        parts = []
        for _ in range(self.r.randint(0, 4)):
            kind = self.r.random()
            if kind < 0.4:
                parts.append(self.text())
            elif kind < 0.6 and depth:
                parts.append(self.element(depth - 1))
            elif kind < 0.8:
                parts.append(self.reference())
            elif kind < 0.9:
                parts.append("<![CDATA[" + self.r.choice(("", "x", "<a>&", "]", "]]", "\r\n", "a\rb")) + "]]>")
            else:
                parts.append(self.misc())
        return "".join(parts)

    def element(self, depth, namespaces=""):
        name = self.r.choice(self.names)
        start = "<" + name + self.attributes() + namespaces
        if self.r.random() < 0.3:
            return start + "/>"
        return start + ">" + self.content(depth) + "</" + name + self.space(False) + ">"

    def model(self, depth):
        if not depth or self.r.random() < 0.4:
            return self.r.choice(self.names) + self.r.choice(("", "?", "*", "+"))
        parts = [self.model(depth - 1) for _ in range(self.r.randint(1, 3))]
        return "(" + self.r.choice("|,").join(parts) + ")" + self.r.choice(("", "?", "*", "+"))

    def declaration(self):
        r = self.r
        kind = r.randrange(9)
        if kind == 0:
            return "<!ELEMENT " + r.choice(self.names) + " (" + self.model(3) + ")>"
        if kind == 1:
            return "<!ELEMENT " + r.choice(self.names) + r.choice((" ANY>", " EMPTY>", " (#PCDATA)>", " (#PCDATA|a|b)*>"))
        if kind in (2, 3):
            name = r.choice(self.names + ["xmlns", "xmlns:p"])
            shape = r.choice(("CDATA", "ID", "NMTOKENS", "ENTITY", "(a|b)", "NOTATION (n1|n2)"))
            default = r.choice(("#IMPLIED", "#REQUIRED", self.value(), "#FIXED " + self.value()))
            return "<!ATTLIST " + r.choice(self.names) + " " + name + " " + shape + " " + default + ">"
        if kind == 4:
            return "<!NOTATION n1 " + r.choice(("SYSTEM 's'>", "PUBLIC ' p  q'>", "PUBLIC 'p' 's'>"))
        if kind == 5:
            return "<!ENTITY " + r.choice(("e1", "e9")) + " " + self.literal(self.text() + "&#38;#65;") + ">"
        return r.choice(("%p1;", "%p2;", "%xp;", self.misc(), "%un;" if r.random() < 0.3 else ""))

    def doctype(self):
        r = self.r
        entities = [
            "<!ENTITY e1 " + self.literal(self.text().replace("%", "")) + ">",
            "<!ENTITY e2 '" + r.choice(("<b/>", "<b>&e1;</b>&e1;", "<!--&e2;-->&e1;", "&x1;", "<a>", "&e2;", "&u1;", "x]",
                                        "<![CDATA[&e1;]]>", "&#13;&#10;", "&amp;lt;")) + "'>",
            "<!ENTITY e3 '&e1;&e1;" + r.choice(("", "&lt;", "&#38;", "&e2;")) + "'>",
            "<!ENTITY x1 SYSTEM 's1'>", "<!ENTITY x2 PUBLIC ' p  2' 's2'>", "<!ENTITY u1 SYSTEM 's1' NDATA n1>",
            "<!ENTITY % p1 '" + r.choice(("", "INCLUDE", "<!ELEMENT a ANY> ", "<!--c-->", "IGNORE")) + "'>",
            "<!ENTITY % p2 '" + r.choice(("&#37;p1;", "&#37;xp;", "<!ATTLIST a z CDATA \"dz\">", "&#37;p2;")) + "'>",
            "<!ENTITY % xp SYSTEM 's3'>"]
        external = r.choice(("", "", " SYSTEM 's4'", " PUBLIC 'pp' 's4'"))
        declarations = "".join(self.declaration() for _ in range(r.randint(0, 5)))
        return "<!DOCTYPE " + self.names[0] + external + "[" + "".join(entities) + declarations + "]>"

    def declared(self, encoding, text=False):
        if encoding is None:
            return ""
        standalone = "" if text else self.r.choice(("", "", " standalone='yes'", " standalone='no'"))
        return "<?xml version='1.0' encoding='" + encoding + "'" + standalone + "?>"

    def document(self, encoding):
        result = self.declared(encoding) + (self.doctype() if self.dtd else "") + self.misc()
        return result + self.element(3, " xmlns:p='urn:p' xmlns:q='urn:q'") + self.misc()

    def entity(self, name, encoding):
        result = self.declared(encoding, True)
        if name in ("s1", "s2"):
            return result + self.content(2).replace("&x1;", "&e1;")
        result += "".join(self.declaration() for _ in range(self.r.randint(0, 3)))
        section = self.r.choice(("%p1;", "INCLUDE", "IGNORE"))
        return result + self.r.choice(("", "<!ENTITY v 'a%p1;b%xp;'>", "<![" + section + "[<!ELEMENT c ANY>]]>"))

    def data(self, make):
        """The bytes of a document in pieces."""
        r = self.r
        codec, declared = r.choice(_ENCODINGS)
        text = make(declared)
        if self.damaged and text:
            for _ in range(r.randint(1, 3)):
                at = r.randrange(len(text))
                text = text[:at] + r.choice(_DAMAGE + ("",)) + text[at + r.choice((0, 0, 1, 3)):]
        data = text.encode(codec, "surrogatepass" if codec.startswith("utf") else "xmlcharrefreplace")
        if self.damaged and data and r.random() < 0.2:
            at = r.randrange(len(data))
            data = data[:at] + bytes([r.choice((0, 0x80, 0xC0, 0xE0, 0xED, 0xF4, 0xFF))]) + data[at + 1:]
        cuts = r.choice((0, 0, 1, 5, len(data)))
        if cuts == len(data):
            return [data[at:at + 1] for at in range(cuts)] or [data]
        marks = [0, *sorted(r.choices(range(len(data) + 1), k=cuts)), len(data)]
        return [data[start:end] for start, end in zip(marks, marks[1:])]


class Session:
    """One document, how to set a parser up for it, and what the handlers do."""

    def __init__(self, seed, handlers):
        r = random.Random(seed)
        documents = Documents(r)
        self.pieces = documents.data(documents.document)
        self.entities = {name: documents.data(lambda encoding: documents.entity(name, encoding))
                         for name in ("s1", "s2", "s3", "s4")}
        self.encoding = r.choice((None,) * 9 + ("utf-8", "iso-8859-1", "utf-16"))
        self.separator = r.choice((None, None, " ", "|", ""))
        self.parameters = r.choice((None, 0, 1, 2, 2, 2))
        self.settings = {name: r.random() < 0.3 for name in _SETTINGS}
        self.buffer = r.choice((None, None, 1, 7))
        self.deferral = r.random() < 0.5
        self.foreign = r.random() < 0.1
        self.limit = r.choice((None,) * 8 + ((0, 1.5), (100, 3.0), (1000, 1.0)))
        self.handlers = [name for name in handlers if not name.startswith("Default") and (r.random() < 0.8)]
        self.handlers += r.choice(([], [], ["DefaultHandler"], ["DefaultHandlerExpand"]))
        r.shuffle(self.handlers)
        # What to do in the handler at some of the events.
        self.actions = {}
        if r.random() < 0.3:
            choices = ("raise", "drop", "context", "buffer", "result", "nested", "default")
            self.actions = {r.randint(0, 20): (r.choice(choices), r.choice(handlers)) for _ in range(3)}

    def run(self, module):
        self.events = []
        self.count = 0
        try:
            parser = module.ParserCreate(self.encoding, self.separator)
            parser.SetBase("base")
            if self.parameters is not None:
                parser.SetParamEntityParsing(self.parameters)
            if self.foreign:
                parser.UseForeignDTD()
            parser.SetReparseDeferralEnabled(self.deferral)
            if self.limit:
                parser.SetBillionLaughsAttackProtectionActivationThreshold(self.limit[0])
                parser.SetBillionLaughsAttackProtectionMaximumAmplification(self.limit[1])
            for name, value in self.settings.items():
                setattr(parser, name, value)
            if self.buffer:
                parser.buffer_size = self.buffer
            for name in self.handlers:
                self.install(parser, name)
            self.feed(parser, self.pieces)
        except Exception as problem:
            self.events.append(describe(problem))
        self.events.append((position(parser), sorted(parser.intern.items(), key=repr)))
        return self.events

    def feed(self, parser, pieces):
        for index, piece in enumerate(pieces):
            result = parser.Parse(piece, index == len(pieces) - 1)
            self.events.append((result, position(parser)))

    def install(self, parser, name):
        def handler(*args):
            count = self.count
            self.count += 1
            if name == "ExternalEntityRefHandler" and args[0]:
                # The order of the names in a context has no meaning.
                args = ("\f".join(sorted(args[0].split("\f"))), *args[1:])
            self.events.append((name, args, position(parser)))
            if count > 3000:
                raise RecursionError("too many events")
            if count in self.actions and (result := self.act(parser, *self.actions[count])) != 1:
                return result
            if name == "ExternalEntityRefHandler":
                child = parser.ExternalEntityParserCreate(args[0])
                for other in self.handlers:
                    if getattr(parser, other) is not None:
                        self.install(child, other)
                self.feed(child, self.entities.get(args[2], [b"<!ENTITY fd 'x'>"]))
            return 1
        setattr(parser, name, handler)

    def act(self, parser, action, name):
        if action == "raise":
            raise ZeroDivisionError(name)
        if action == "drop":
            setattr(parser, name, None)
        elif action == "context":
            self.events.append(parser.GetInputContext())
        elif action == "buffer":
            parser.buffer_text = not parser.buffer_text
        elif action == "default":
            self.install(parser, "DefaultHandlerExpand")
        elif action == "nested":
            parser.Parse(b"x")
        else:
            return "not a number"
        return 1


def position(parser):
    return (parser.CurrentByteIndex, parser.CurrentLineNumber, parser.CurrentColumnNumber, parser.ErrorCode,
            parser.buffer_used)


def describe(problem):
    details = [getattr(problem, name, None) for name in ("code", "lineno", "offset", "__notes__")]
    return type(problem).__name__, str(problem), details


def handler_names():
    return [name for name in dir(reference.XMLParserType) if name.endswith(("Handler", "HandlerExpand"))]


@pytest.mark.parametrize("block", range(8))
def test_random_sessions_match_the_c_module(port, block):
    handlers = handler_names()
    assert len(handlers) == 22
    seen = set()
    for seed in range(block * 300, block * 300 + 300):
        session = Session(seed, handlers)
        wanted = session.run(reference)
        found = session.run(port)
        if wanted != found:
            at = next((i for i, pair in enumerate(zip(wanted, found)) if pair[0] != pair[1]), min(len(wanted), len(found)))
            pytest.fail(f"seed {seed}, event {at}\nCPython {wanted[at:at + 3]}\nport    {found[at:at + 3]}\n{session.pieces}")
        seen.update(event[0] for event in wanted if isinstance(event, tuple))
    # The documents reach every handler and most ways to fail.
    assert seen.issuperset(handlers)


def test_declaration_units_and_tag_boundaries_match_the_c_module(port):
    def parse(module, data, encoding, separator, width):
        parser = module.ParserCreate(encoding, separator)
        parser.SetReparseDeferralEnabled(False)
        parser.ordered_attributes = True
        events = []

        def record(*args):
            events.append((args, position(parser)))

        parser.XmlDeclHandler = record
        parser.StartElementHandler = record
        parser.EndElementHandler = record
        try:
            for i in range(0, len(data), width):
                parser.Parse(data[i:i + width], i + width >= len(data))
        except module.ExpatError as error:
            events.append(describe(error))
        return events, position(parser)

    for codec, encoding in (("utf-8", None), ("utf-16", None), ("cp1252", "cp1252")):
        for document in (
            "<?xml \tversion = '1.0'\r\n standalone=\"yes\" ?><a><b /></a >",
            "<?xml version='1.0'?><a xmlns:p='u'><p:él x='y' p:z='1'/><é></é\t></a>",
            "<long-name attr='x'><empty/><pair a='b' >ok</pair></other >",
            "<?xml version='1.0' encoding='u:tf8'?><a/>",
            "<?xml version='1.0' encoding='é'?><a/>",
            "<?xml version='1.0' standalone = ?><a/>",
            "<?xml version='1.0'encoding='x'?><a/>",
        ):
            data = document.encode(codec)
            for separator in (None, "|"):
                for width in (7, len(data)):
                    inputs = data, encoding, separator, width
                    assert parse(port, *inputs) == parse(reference, *inputs), inputs


def test_long_inputs_match_the_c_module(port):
    """More than a megabyte at once, and what the parser keeps between reads of a file."""
    body = b"<a>" + (b"<b x='1'>text &amp; more\n</b>" + b"long " * 200) * 1100

    def run(module, start):
        log = []
        parser = module.ParserCreate()
        for name in ("StartElementHandler", "CharacterDataHandler", "DefaultHandler"):
            setattr(parser, name, lambda *args: log.append((args, position(parser))))
        try:
            log.append(start(parser))
        except module.ExpatError as problem:
            log.append(describe(problem))
        return log + [position(parser)]

    for tail in (b"</a>", b"</b>", b"<!--" + b"c" * (1 << 20) + b"--></a>", b"<c d='" + b"v" * 5000):
        for start in (lambda parser: parser.Parse(body + tail, True),
                      lambda parser: parser.ParseFile(io.BytesIO(body + tail)),
                      lambda parser: parser.Parse((body + tail).decode(), True)):
            assert run(reference, start) == run(port, start)


def test_interface_matches_the_c_module(port):
    def public(module):
        return [name for name in dir(module) if not name.startswith("_") and name not in ("sys", "expat_CAPI")]

    assert public(port) == public(reference)
    assert public(port.XMLParserType) == public(reference.XMLParserType)
    for name in ("EXPAT_VERSION", "version_info", "native_encoding"):
        assert getattr(port, name) == getattr(reference, name)
    for name in ("errors", "model"):
        ours, theirs = vars(getattr(port, name)), vars(getattr(reference, name))
        assert {key: value for key, value in ours.items() if not key.startswith("__")} == {
            key: value for key, value in theirs.items() if not key.startswith("__")}
    assert [port.ErrorString(code) for code in range(50)] == [reference.ErrorString(code) for code in range(50)]

    def outcomes(module):
        parser = module.ParserCreate()
        calls = [lambda: module.ParserCreate(1), lambda: module.ParserCreate("a\0"), lambda: module.ParserCreate(None, "ab"),
                 lambda: module.ParserCreate(None, None, []), lambda: module.XMLParserType(), lambda: parser.ParseFile(1),
                 lambda: parser.ParseFile(io.StringIO("x")), lambda: parser.SetBase(None), lambda: parser.Parse(None),
                 lambda: parser.SetParamEntityParsing(1 << 31), lambda: parser.ExternalEntityParserCreate(1),
                 lambda: parser.SetBillionLaughsAttackProtectionMaximumAmplification(0.5),
                 lambda: parser.SetBillionLaughsAttackProtectionActivationThreshold(1 << 64),
                 lambda: parser.SetAllocTrackerMaximumAmplification("x"),
                 lambda: parser.SetAllocTrackerActivationThreshold(-1),
                 lambda: parser.ExternalEntityParserCreate(None).SetAllocTrackerActivationThreshold(1),
                 lambda: setattr(parser, "buffer_size", 0), lambda: setattr(parser, "buffer_size", "x"),
                 lambda: setattr(parser, "ErrorCode", 1), lambda: setattr(parser, "intern", {}),
                 lambda: delattr(parser, "StartElementHandler"), lambda: parser.Parse(b"<a"),
                 lambda: parser.UseForeignDTD(), lambda: parser.Parse(b"", True), lambda: parser.Parse(b"")]
        result = []
        for call in calls:
            try:
                result.append(call())
            except Exception as problem:
                result.append(describe(problem))
        return result

    assert outcomes(port) == outcomes(reference)


def test_top_level_parser_releases_handlers_without_a_collection(port):
    class Handler:
        def __call__(self, name, attrs):
            pass

    was_enabled = gc.isenabled()
    gc.disable()
    try:
        for module in (reference, port):
            for data, final in ((b"<a>", False), (b"<a/>", True)):
                parser = module.ParserCreate()
                parser.StartElementHandler = Handler()
                handler = weakref.ref(parser.StartElementHandler)
                parser.Parse(data, final)
                assert handler() is not None
                del parser
                assert handler() is None
    finally:
        if was_enabled:
            gc.enable()


def test_nested_entity_keeps_the_document_accounting_alive(port):
    for module in (reference, port):
        root = module.ParserCreate()
        root.SetBillionLaughsAttackProtectionActivationThreshold(0)
        root.SetBillionLaughsAttackProtectionMaximumAmplification(1.0)
        root.Parse(b"<root>", False)
        child = root.ExternalEntityParserCreate("")
        entity = child.ExternalEntityParserCreate("")
        if module is port:
            assert child._root is root and entity._root is root
            assert root._allocated == root._held + child._held + entity._held
            del child, root
        with pytest.raises(module.ExpatError, match="limit on input amplification factor"):
            entity.Parse(b"text", True)


def test_memory_limit(port):
    """The port counts what Expat would allocate only roughly, but refuses the same abuse."""
    payload = "<!DOCTYPE a [<!ENTITY e 'x'>" + "".join(f"<!ELEMENT n{i} EMPTY>" for i in range(2000)) + "]><a/>"
    for module in (reference, port):
        for threshold, factor, fine in ((0, 1.0, False), (10 ** 8, 1.0, True), (0, 1e5, True)):
            parser = module.ParserCreate()
            parser.SetAllocTrackerActivationThreshold(threshold)
            parser.SetAllocTrackerMaximumAmplification(factor)
            if fine:
                assert parser.Parse(payload, True) == 1
            else:
                with pytest.raises(module.ExpatError, match="out of memory: line 1, column "):
                    parser.Parse(payload, True)
