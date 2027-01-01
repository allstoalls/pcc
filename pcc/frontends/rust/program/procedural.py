"""Procedural macros (Reference: procedural macros).

A crate of such macros is compiled for the machine that the compiler runs on, together with a small program that calls
them. The program gets the tokens of a call, asks for what `proc_macro` leaves to the compiler, and answers with the
tokens that the macro writes. Both sides speak the format of `proc_macro::bridge`, so this module goes with the version
of the library that the macros are compiled with.

A stream is a list of tokens here. In a list that comes from a macro, a punctuation token is a single character whose
value is "joint" if another one belongs to it, and a group without delimiters has no value. `finished` gives the tokens
that the parser reads.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import tempfile

from .macros import Expansion, Macro
from .parser import Parser
from .target import configuration
from .tokens import (GROUP, IDENT, LIFETIME, LITERAL, PUNCT, SOURCES, Group, RustError, Token, Unsupported,
                     literal_text, literal_token, tokenize)

_NUMBER, _SIZE = struct.Struct("<I"), struct.Struct("<Q")
_DELIMITERS = ("(", "{", "[", "")
_KINDS = ("byte", "char", "integer", "float", "string", "raw string", "bytes", "raw bytes", "c string", "raw c string",
          "error")
_QUOTES = {"byte": ("b'", "'"), "char": ("'", "'"), "string": ('"', '"'), "bytes": ('b"', '"'), "c string": ('c"', '"')}
_RAW = {"raw string": "r", "raw bytes": "br", "raw c string": "cr"}

DRIVER = """
use proc_macro::bridge::BridgeConfig;
use proc_macro::bridge::buffer::Buffer;
use proc_macro::bridge::client::ProcMacro;
use std::fs::File;
use std::io::{Read, Write};
use std::os::fd::FromRawFd;

unsafe extern "C" {
    fn dup(from: i32) -> i32;
    fn dup2(from: i32, to: i32) -> i32;
}

static MACROS: &[ProcMacro] = &[
%s];

struct Compiler { input: File, output: File }

impl Compiler {
    fn send(&mut self, kind: u8, content: &[u8]) {
        let mut message = Vec::with_capacity(content.len() + 5);
        message.push(kind);
        message.extend_from_slice(&(content.len() as u32).to_le_bytes());
        message.extend_from_slice(content);
        self.output.write_all(&message).expect("the compiler has gone");
    }

    fn receive(&mut self) -> Option<Vec<u8>> {
        let mut size = [0; 4];
        self.input.read_exact(&mut size).ok()?;
        let mut content = vec![0; u32::from_le_bytes(size) as usize];
        self.input.read_exact(&mut content).ok()?;
        Some(content)
    }
}

fn main() {
    // What a macro prints goes to the error output.
    let mut compiler = unsafe {
        let found = Compiler { input: File::from_raw_fd(dup(0)), output: File::from_raw_fd(dup(1)) };
        dup2(2, 1);
        found
    };
    while let Some(mut request) = compiler.receive() {
        let index = request.pop().unwrap() as usize * 256 + request.pop().unwrap() as usize;
        let run = match &MACROS[index] {
            ProcMacro::CustomDerive { client, .. } => client.run,
            ProcMacro::Attr { client, .. } => client.run,
            ProcMacro::Bang { client, .. } => client.run,
        };
        let mut dispatch = |question: Buffer| -> Buffer {
            compiler.send(0, &question);
            Buffer::from(compiler.receive().expect("the compiler has gone"))
        };
        let config = BridgeConfig {
            input: Buffer::from(request), dispatch: (&mut dispatch).into(), force_show_panics: true,
        };
        let answer = run(config);
        compiler.send(1, &answer);
    }
}
"""


def declared(crate):
    """The macros of a crate as (kind, name, attributes that go with it, name of the function)."""
    found = []
    for item in crate.items:
        if item.kind != "fn" or item.module is not crate.root:
            continue
        attributes = item.attributes
        if "proc_macro_derive" in attributes:
            tokens = attributes.get("proc_macro_derive")[0].tokens[0].items
            helpers = ()
            if len(tokens) > 3:
                helpers = tuple(t.text for t in tokens[3].items if t.kind is IDENT)
            found.append(("derive", tokens[0].text, helpers, item.name))
        elif "proc_macro_attribute" in attributes:
            found.append(("attribute", item.name, (), item.name))
        elif "proc_macro" in attributes:
            found.append(("function", item.name, (), item.name))
    return found


def driver(crate, macros):
    """The source of the program that runs the macros of a crate."""
    lines = []
    for kind, name, helpers, function in macros:
        path = crate + "::r#" + function
        if kind == "derive":
            lines.append('    ProcMacro::custom_derive("%s", &[%s], %s),\n' % (
                name, ", ".join('"' + h + '"' for h in helpers), path))
        else:
            lines.append('    ProcMacro::%s("%s", %s),\n' % ("attr" if kind == "attribute" else "bang", name, path))
    return DRIVER % "".join(lines)


class Procedure(Macro):
    """One procedural macro. `kind` is "function", "attribute" or "derive"."""

    def __init__(self, program, index, crate, kind, name, helpers):
        super().__init__(name, None, crate, True, None, {}, crate.root)
        self.program, self.index, self.kind, self.helpers = program, index, kind, helpers

    def write(self, streams, call, context):
        """What the macro writes. `call` is the token that names the macro."""
        return self.program.run(self, streams, call, context)

    def expand(self, tokens, site):
        raise RustError("`" + self.name + "` is not a macro to call with `!`", site)


class Span:
    """Where a token comes from: its place, the mark of who wrote it, and the crate that `$crate` means."""
    __slots__ = ("pos", "mark", "crate")

    def __init__(self, pos, mark, crate=None):
        self.pos, self.mark, self.crate = pos, mark, crate

    def __eq__(self, other):
        return self.pos == other.pos and self.mark == other.mark and self.crate is other.crate

    def __hash__(self):
        return hash((self.pos, self.mark))


class Program:
    """The program of one crate of macros. It runs as long as the same crate calls it."""

    def __init__(self, path):
        self.path = path
        self.process = self.errors = self.caller = None

    def start(self, caller):
        """Start it for a crate, whose variables it gets."""
        self.stop()
        self.caller, self.errors = caller, tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [self.path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors, bufsize=0,
            env=dict(os.environ) | caller.env)

    def stop(self):
        if self.process is not None:
            self.process.stdin.close()
            self.process.stdout.close()
            self.process.wait()
            self.errors.close()
            self.process = None

    def read(self, count):
        parts = []
        while count:
            part = self.process.stdout.read(count)
            if not part:
                return None
            parts.append(part)
            count -= len(part)
        return b"".join(parts)

    def run(self, macro, streams, call, context):
        if self.process is None or self.caller is not context.crate:
            self.start(context.crate)
        server = Server(macro, call, context)
        self.send(server.question(streams) + struct.pack("<H", macro.index))
        while True:
            head = self.read(5)
            if head is None:
                self.failed(macro, call)
            content = self.read(_NUMBER.unpack_from(head, 1)[0])
            if content is None:
                self.failed(macro, call)
            if head[0] == 1:
                return server.result(content)
            self.send(server.answer(content))

    def send(self, content):
        left = memoryview(_NUMBER.pack(len(content)) + content)
        while left:
            left = left[self.process.stdin.write(left):]

    def failed(self, macro, call):
        """The program has ended: the macro panicked."""
        code = self.process.wait()
        self.errors.seek(0)
        text = self.errors.read().decode("utf-8", "replace").strip() or "exit " + str(code)
        self.stop()
        raise RustError("the macro `" + macro.name + "` failed: " + text, call.pos)


class Builder:
    """Makes the program of each crate of macros, once: `directory` keeps them.

    `library` gives the standard library of this machine and all its crates in order. `link` makes a program: it takes
    the intermediate code of the emitter and the path for the file.
    """

    def __init__(self, directory, library, link, version):
        self.directory, self.library, self.link, self.version = directory, library, link, version
        self.found = {}

    def crate(self, graph, node):
        """The crate that others see: it has nothing but the macros."""
        from .names import MACROS, Crate
        found = self.found.get(node)
        if found is None:
            package = node.package
            path = os.path.join(self.directory, package.name + "-" + self.digest(node))
            if not os.path.exists(path + ".json"):
                self.compile(graph, node, path)
            with open(path + ".json", encoding="utf-8") as stream:
                macros = json.load(stream)
            found = self.found[node] = Crate(package.crate, package.file, package.edition, set(), {})
            program = Program(path)
            for index, (kind, name, helpers, _) in enumerate(macros):
                macro = Procedure(program, index, found, kind, name, helpers)
                found.root.define(MACROS, name, macro, None)
        return found

    def script(self, graph, node):
        """The path of the program that the build script of a package becomes."""
        from .names import Crate
        package, features = node.package, sorted(node.features)
        path = os.path.join(self.directory, package.name + "-script-" + self.digest(node, node.tools.values()))
        if not os.path.exists(path):
            library, _ = self.library()
            externs = {}
            for dependency, other in node.tools.items():
                name = other.package.crate if dependency.name == dependency.package else dependency.name
                externs[name.replace("-", "_")] = (
                    self.crate if other.package.is_macro else lambda g, n: g.crate(n, library))(graph, other)
            main = Crate("build_script_build", package.script, package.edition, configuration(graph.host, features),
                         externs, package.environment())
            main.read(library)
            os.makedirs(self.directory, exist_ok=True)
            self.program(graph, node.tools.values(), main, path)
        return path

    def digest(self, node, used=()):
        """What decides how the program turns out."""
        state = hashlib.sha256(repr(self.version).encode())
        for one in (*[n for other in used for n in _closure(other)], *(() if used else _closure(node)), node):
            state.update(repr((one.package.name, one.package.version, sorted(one.features))).encode())
            for directory, below, files in os.walk(one.package.directory):
                below[:] = sorted(b for b in below if b not in ("target", ".git", "tests", "benches", "examples"))
                for name in sorted(files):
                    if name.endswith((".rs", ".toml")):
                        with open(os.path.join(directory, name), "rb") as stream:
                            state.update(stream.read())
        return state.hexdigest()[:24]

    def compile(self, graph, node, path):
        from .names import Crate
        library, _ = self.library()
        crate = graph.crate(node, library)
        macros = declared(crate)
        os.makedirs(self.directory, exist_ok=True)
        with open(path + ".rs", "w", encoding="utf-8") as stream:
            stream.write(driver(crate.name, macros))
        main = Crate("procedures", path + ".rs", 2024, crate.cfg, {
            crate.name: crate, "proc_macro": library.hidden["proc_macro"]})
        main.privileged = True
        main.read(library)
        self.program(graph, [node], main, path)
        with open(path + ".json", "w", encoding="utf-8") as stream:
            json.dump(macros, stream)


    def program(self, graph, nodes, main, path):
        """Compile the function `main` of a crate that uses the nodes."""
        from .codegen import Emitter
        from .traits import Program as World
        world, seen = World(), set()
        for one in self.library()[1]:
            world.add(one)
        for node in nodes:
            for one in _closure(node):
                if one not in seen and (not one.package.is_macro or one is node and one in graph.crates):
                    seen.add(one)
                    world.add(graph.crates[one])
        world.add(main)
        emitter = Emitter(world)
        emitter.compile([item for item in main.items if item.path() == main.name + "::main"])
        self.link(emitter, path)


def _closure(node):
    """A node of the graph and all that it uses, those first."""
    found = {}

    def visit(one):
        if one not in found:
            found[one] = False
            for other in one.active.values():
                visit(other)
            del found[one]
            found[one] = True
    visit(node)
    return list(found)


class Server:
    """The compiler's side of one call."""

    def __init__(self, macro, call, context):
        self.macro, self.site, self.context = macro, call, context
        self.streams, self.spans, self.numbers, self.saved = {}, [None], {}, []
        self.last = 0  # The number of the last stream.
        self.pure = {}  # The lists of tokens that no macro has written, by their address.
        self.data, self.at, self.out = b"", 0, []
        self.call_site = Span(call.pos, call.mark)
        self.mixed_site = Span(call.pos, Expansion(macro).mark(call.mark), macro.crate)

    # Values from the program

    def number(self):
        value = _NUMBER.unpack_from(self.data, self.at)[0]
        self.at += 4
        return value

    def size(self):
        value = _SIZE.unpack_from(self.data, self.at)[0]
        self.at += 8
        return value

    def octet(self):
        self.at += 1
        return self.data[self.at - 1]

    def text(self):
        size = self.size()
        self.at += size
        return self.data[self.at - size:self.at].decode()

    def maybe(self, read):
        return read() if self.octet() == 0 else None

    def several(self, read):
        return [read() for _ in range(self.size())]

    def stream(self):
        """A stream that the program gives back."""
        return self.streams.pop(self.number())

    def seen(self):
        """A stream that the program keeps."""
        return self.streams[self.number()]

    def span(self):
        return self.spans[self.number()]

    def tree(self):
        kind = self.octet()
        if kind == 0:
            delimiter, stream = _DELIMITERS[self.octet()], self.maybe(self.stream)
            start, end, _ = self.span(), self.span(), self.span()
            return Group(delimiter, [] if stream is None else stream, start.pos, end.pos)
        if kind == 1:
            text, joint = chr(self.octet()), self.octet()
            return Token(PUNCT, text, self.span().pos, 0, "joint" if joint else None)
        if kind == 2:
            text, raw = self.text(), self.octet()
            span = self.span()
            if text == "$crate":
                return Token(IDENT, text, span.pos, 0, span.crate or self.macro.crate)
            return Token(IDENT, text, span.pos, span.mark, "raw" if raw else None)
        kind = _KINDS[self.octet()]
        if kind == "error":
            raise RustError("the macro `" + self.macro.name + "` wrote an invalid literal", self.site.pos)
        hashes = "#" * self.octet() if kind in _RAW else ""
        text, suffix = self.text(), self.maybe(self.text)
        if kind in _RAW:
            text = _RAW[kind] + hashes + '"' + text + '"' + hashes
        elif kind in _QUOTES:
            text = _QUOTES[kind][0] + text + _QUOTES[kind][1]
        text, pos = text + (suffix or ""), self.span().pos
        return Token(LITERAL, text, pos) if text.startswith("-") else literal_token(text, pos)  # See `_positive`.

    # Values for the program

    def put_text(self, text):
        data = text.encode()
        self.out += (_SIZE.pack(len(data)), data)

    def put_maybe(self, value, put):
        self.out.append(b"\1" if value is None else b"\0")
        if value is not None:
            put(value)

    def put_stream(self, stream):
        self.last += 1
        self.streams[self.last] = stream
        self.out.append(_NUMBER.pack(self.last))

    def put_span(self, span):
        number = self.numbers.get(span)
        if number is None:
            number = self.numbers[span] = len(self.spans)
            self.spans.append(span)
        self.out.append(_NUMBER.pack(number))

    def put_place(self, token):
        self.put_span(Span(token.pos, token.mark, token.value if token.text == "$crate" else None))

    def put_literal(self, token):
        kind, hashes, text, suffix = literal_parts(token)
        self.out.append(bytes((3, _KINDS.index(kind))))
        if kind in _RAW:
            self.out.append(bytes((hashes,)))
        self.put_text(text)
        self.put_maybe(suffix or None, self.put_text)
        self.put_place(token)

    def put_trees(self, stream):
        """The trees of a stream: one for each character of punctuation, and two for a lifetime."""
        head = len(self.out)
        self.out.append(b"")
        count = 0
        for n, token in enumerate(stream):
            kind = token.kind
            if kind is GROUP:
                if token.value == "tree":
                    raise Unsupported("a procedural macro on what a derive macro wrote", token.pos)
                self.out.append(bytes((0, _DELIMITERS.index(token.delimiter), 0)))
                self.pure.setdefault(id(token.items), token.items)
                self.put_stream(token.items)
                start, end = Span(token.pos, 0), Span(token.close, 0)
                self.put_span(start)
                self.put_span(end)
                self.put_span(start)
                count += 1
            elif kind is PUNCT:
                text = token.text
                joint = token.value == "joint"
                if not joint and n + 1 < len(stream):
                    after = stream[n + 1]
                    joint = after.kind is PUNCT and after.pos == token.pos + len(text) != len(text)
                for at, char in enumerate(text):
                    self.out.append(bytes((1, ord(char), at + 1 < len(text) or joint)))
                    self.put_span(Span(token.pos + at, token.mark))
                count += len(text)
            elif kind is LIFETIME:
                self.out.append(b"\1'\1")
                self.put_place(token)
                self.out.append(b"\2")
                self.put_text(token.text[1:])
                self.out.append(b"\0")
                self.put_place(token)
                count += 2
            elif kind is IDENT or token.value[0] == "bool":
                self.out.append(b"\2")
                self.put_text(token.text)
                self.out.append(b"\1" if token.value == "raw" else b"\0")
                self.put_place(token)
                count += 1
            else:
                self.put_literal(token)
                count += 1
        self.out[head] = _SIZE.pack(count)

    # The call

    def question(self, streams):
        self.out = []
        for span in (self.mixed_site, self.call_site, self.mixed_site):
            self.put_span(span)
        for stream in streams:
            self.pure[id(stream)] = stream
            self.put_stream(stream)
        return b"".join(self.out)

    def result(self, content):
        self.data, self.at = content, 0
        if self.octet():
            text = self.maybe(self.text)
            raise RustError("the macro `" + self.macro.name + "` failed: " + (text or ""), self.site.pos)
        return self.finished(self.maybe(self.stream) or [])

    def answer(self, content):
        self.data, self.at, self.out = content, 2, [b"\0"]
        group = content[0]
        if group == 3:  # `Symbol` has a single function, and its number is not sent apart.
            self.at = 1
        function = _FUNCTIONS[group][content[1]]
        function(self)
        return b"".join(self.out)

    # What the program asks for

    def drop(self):
        del self.streams[self.number()]

    def nothing(self):
        pass

    def variable(self):
        self.out.append(b"\1")

    def literal(self):
        text = self.text()
        try:
            token = literal_token(text[1:] if text.startswith("-") else text, self.site.pos)
        except RustError:
            self.out.append(b"\1")
            return
        self.out.append(b"\0")
        kind, hashes, inside, suffix = literal_parts(token)
        self.out.append(bytes((_KINDS.index(kind),)))
        if kind in _RAW:
            self.out.append(bytes((hashes,)))
        self.put_text("-" + inside if text.startswith("-") else inside)
        self.put_maybe(suffix or None, self.put_text)
        self.put_span(self.call_site)

    def diagnostic(self):
        level, message = self.octet(), self.text()
        if level == 0:
            raise RustError(message, self.site.pos)
        self.out[0] = b"\0"

    def clone(self):
        self.put_stream(self.seen())

    def is_empty(self):
        self.out.append(b"\0" if self.seen() else b"\1")

    def expand_expression(self):
        self.seen()
        self.out.append(b"\1")

    def from_text(self):
        text = self.text()
        place, mark = self.site.pos, self.site.mark

        def moved(items):
            for token in items:
                token.pos = place
                if token.kind is GROUP:
                    token.close = place
                    moved(token.items)
                elif token.kind is not PUNCT:
                    token.mark = mark
            return items
        self.put_stream(moved(tokenize("<" + self.macro.name + ">", text)))

    def to_text(self):
        from .expansion import text_of
        self.put_text(text_of(self.finished(self.seen())))

    def from_tree(self):
        self.put_stream(_positive([self.tree()]))

    def join_trees(self):
        base, trees = self.maybe(self.stream) or [], self.several(self.tree)
        self.put_stream(base + _positive(trees))

    def join_streams(self):
        found = list(self.maybe(self.stream) or ())
        for stream in self.several(self.stream):
            found += stream
        self.put_stream(found)

    def into_trees(self):
        self.put_trees(self.stream())

    def describe(self):
        span = self.span()
        self.put_text("#%d bytes(%d..%d)" % (span.mark, span.pos, span.pos))

    def parent(self):
        self.span()
        self.out.append(b"\1")

    def same(self):
        self.put_span(self.span())

    def range(self):
        span = self.span()
        self.out.append(_SIZE.pack(span.pos) * 2)

    def line(self):
        self.out.append(_SIZE.pack(SOURCES.find(self.span().pos)[1]))

    def column(self):
        self.out.append(_SIZE.pack(SOURCES.find(self.span().pos)[2]))

    def file(self):
        self.put_text(SOURCES.find(self.span().pos)[0])

    def local_file(self):
        self.put_maybe(SOURCES.find(self.span().pos)[0], self.put_text)

    def join(self):
        first, _ = self.span(), self.span()
        self.put_maybe(first, self.put_span)

    def part(self):
        self.span()
        self.out.append(b"\1")

    def resolved_at(self):
        place, names = self.span(), self.span()
        self.put_span(Span(place.pos, names.mark, names.crate))

    def save(self):
        self.saved.append(self.span())
        self.out.append(_SIZE.pack(len(self.saved) - 1))

    def saved_span(self):
        self.put_span(self.saved[self.size()])

    def symbol(self):
        text = self.text()
        self.put_maybe(text if text.isidentifier() else None, self.put_text)

    # The result

    def finished(self, stream):
        """The tokens for the parser: joined punctuation, lifetimes, and no groups without delimiters."""
        found, at, count = [], 0, len(stream)
        while at < count:
            token = stream[at]
            at += 1
            kind = token.kind
            if kind is GROUP:
                if id(token.items) in self.pure and self.is_pure(token.items):
                    found.append(token)
                    continue
                items = self.finished(token.items)
                if token.delimiter == "" and token.value is None:
                    found += items
                else:
                    found.append(Group(token.delimiter, items, token.pos, token.close, token.value))
            elif kind is not PUNCT or token.value != "joint" and token.text != "'":
                found.append(token)
            elif token.text == "'":
                if at == count or stream[at].kind is not IDENT:
                    raise RustError("the macro `" + self.macro.name + "` wrote a lone `'`", self.site.pos)
                name = stream[at]
                at += 1
                found.append(Token(LIFETIME, "'" + name.text, name.pos, name.mark))
            else:
                text = token.text
                while at < count and stream[at].kind is PUNCT and text + stream[at].text in _LONG:
                    after = stream[at]
                    text += after.text
                    at += 1
                    if after.value != "joint":
                        break
                found.append(Token(PUNCT, text, token.pos))
        return found

    def is_pure(self, stream):
        """Whether the tokens come from the source as they are. Only groups that the macro has made can hide others."""
        return not any(t.kind is PUNCT and (t.value == "joint" or t.text == "'")
                       or t.kind is GROUP and (t.delimiter == "" and t.value is None or not self.is_pure(t.items))
                       for t in stream)


_FUNCTIONS = (
    (Server.drop, Server.variable, Server.nothing, Server.nothing, Server.literal, Server.diagnostic),
    (Server.drop, Server.clone, Server.is_empty, Server.expand_expression, Server.from_text, Server.to_text,
     Server.from_tree, Server.join_trees, Server.join_streams, Server.into_trees),
    (Server.describe, Server.parent, Server.same, Server.range, Server.same, Server.same, Server.line, Server.column,
     Server.file, Server.local_file, Server.join, Server.part, Server.resolved_at, Server.parent, Server.save,
     Server.saved_span),
    (Server.symbol,),
)
_LONG = frozenset("<<= >>= ... ..= :: -> => <- == != <= >= && || += -= *= /= %= ^= &= |= << >> ..".split())


def _positive(trees):
    """A negative number is two tokens."""
    if not any(t.kind is LITERAL and t.text.startswith("-") for t in trees):
        return trees
    found = []
    for token in trees:
        if token.kind is LITERAL and token.text.startswith("-"):
            found += (Token(PUNCT, "-", token.pos), literal_token(token.text[1:], token.pos))
        else:
            found.append(token)
    return found


def literal_parts(token):
    """The kind of a literal, the number of `#` around it, the text between its quotes, and its suffix."""
    kind, value, suffix = token.value
    text = token.text if token.pos else literal_text(token.value)
    if suffix:
        text = text[:-len(suffix)]
    if kind in ("integer", "float"):
        return kind, 0, text, suffix
    if kind in ("byte", "char"):
        return kind, 0, text[text.index("'") + 1:-1], suffix
    start = text.index('"')
    if "r" in text[:start]:
        hashes = text[:start].count("#")
        return "raw " + kind, hashes, text[start + 1:len(text) - 1 - hashes], suffix
    return kind, 0, text[start + 1:-1], suffix


def configured(context, tokens):
    """The tokens of an item without what `cfg` removes in it, as a derive macro sees them."""
    if not _conditional(tokens):
        return tokens
    found, at, count = [], 0, len(tokens)
    while at < count:
        start, attributes = at, []
        while at + 1 < count and tokens[at].kind is PUNCT and tokens[at].text == "#" and (
                tokens[at + 1].kind is GROUP and tokens[at + 1].delimiter == "["):
            attributes.append(tokens[at + 1])
            at += 2
        if attributes:
            kept = context.configured([
                Parser([], context, group.close).attribute(group, group.pos) for group in attributes])
            if kept is None:
                at = _after_element(tokens, at)
                continue
            for attribute in kept:
                found += attribute_tokens(attribute)
            continue
        token = tokens[at]
        at += 1
        if token.kind is GROUP and _conditional(token.items):
            token = Group(token.delimiter, configured(context, token.items), token.pos, token.close, token.value)
        found.append(token)
        assert at > start
    return found


def _conditional(tokens):
    return any(t.kind is GROUP and (_conditional(t.items) or t.delimiter == "[" and t.items and t.items[0].text in (
        "cfg", "cfg_attr")) for t in tokens)


def _after_element(tokens, at):
    """The place after a field, a variant or a parameter and the comma that follows it."""
    depth = 0
    while at < len(tokens):
        token = tokens[at]
        at += 1
        if token.kind is PUNCT:
            if token.text == "," and depth == 0:
                break
            if token.text in ("<", "<<"):
                depth += len(token.text)
            elif token.text in (">", ">>"):
                depth -= len(token.text)
    return at


def attribute_tokens(attribute):
    """An attribute as it stands in the source."""
    return [Token(PUNCT, "#", attribute.pos), Group("[", attribute.whole, attribute.pos, attribute.pos)]
