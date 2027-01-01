"""From Go sources to a program, with pcc's back end and linker alone.

Only what the program can reach is compiled. Processes compile functions in parallel, and the first one finds out from
their answers what else is needed. A method of a type is needed when a call through an interface, or `reflect`, can
reach it.
"""
from __future__ import annotations

import concurrent.futures
import gc
import heapq
import multiprocessing
import os
import sys
import traceback

from . import descriptors, lookup
from . import types as t
from .codegen import Body, write_wrapper
from .emission import Module
from .initialization import initial, package_code
from .packages import Program
from .statements import function_body
from .tokens import GoError
from .values import mangled, shape

UNCHECKED = "unused variables, unused imports and missing return statements are not reported"

LIBRARY_VERSION = "go1.27.5"  # The files in `library` take the place of some of this version.

_ERRORS, _WAY = 30, 20  # How many errors a message shows, and how many users of each.
_BATCH = 40000  # Bytes of source that one process gets at a time.
_TYPES = 1500  # Descriptors in one object.
_ROWS = 1 << 12  # Functions in one piece of the table of functions. The library knows the number.

_program = None


class Answer:
    """What a compiled module needs from others."""
    __slots__ = ("uses", "types", "tabs", "variables", "called", "reflected", "missing", "functions", "errors",
                 "path", "pieces", "size")

    def __init__(self, module):
        self.uses, self.types, self.tabs = list(module.uses.items()), list(module.types), list(module.tabs)
        self.variables = [one.symbol() for one in module.variables]
        self.called, self.reflected, self.missing = list(module.called), list(module.reflected), list(module.missing)
        self.functions, self.errors = module.functions_of_go, []
        self.path, self.pieces, self.size = None, {}, 0


def compile_items(items, path):
    """Compile work items into an object at the path."""
    module, pieces, errors = Module(_program), {}, []
    for item in items:
        kind = item[0]
        module.user = item[1].symbol() if kind == "function" else " ".join(map(str, item))
        try:
            if kind == "function":
                instance = item[1]
                body = function_body(instance)
                Body(module).write_function(body, mangled(instance.symbol()))
            elif kind == "wrapper":
                write_wrapper(module, *item[1:], descriptors.wrapper_name(*item[1:]))
            else:
                package = _program.packages[item[1]]
                module, pieces = package_code(_program, package)
        except GoError as error:
            if error.file is None and kind == "function":
                error = error.at(item[1].function.file, item[1].function.node.pos)
            errors.append((module.user, str(error)))
        except Exception as error:
            if os.environ.get("PCC_GO_TRACE"):
                traceback.print_exc()
            errors.append((module.user, "internal error in " + module.user + ": " + repr(error)))
    answer = Answer(module)
    for symbol, piece in pieces.items():
        answer.pieces[symbol] = Answer(piece), (piece.data, piece.functions, piece.declared, piece.defined, piece.roots)
    answer.errors = errors
    if not errors:
        text = module.text()
        answer.size = len(text)
        _write(text, path)
        answer.path = path
    return answer


def _write(text, path):
    from pcc.backend.owned_object_emit import emit_owned_object

    if os.environ.get("PCC_GO_KEEP_IR"):
        with open(path + ".ll", "w", encoding="utf-8") as stream:
            stream.write(text)
    data = emit_owned_object(text, _program.triple)
    with open(path, "wb") as stream:
        stream.write(data)
    return path


class Build:
    def __init__(self, program, main, directory, jobs=4, report=None):
        global _program
        self.program, self.main, self.directory, self.jobs = program, main, directory, jobs
        _program = program
        self.report = report or (lambda text: None)
        self.pending, self.known = [], set()
        self.objects, self.pieces, self.data = [], {}, {}
        self.types, self.kept, self.waiting, self.called = {}, {}, {}, set()
        self.reflected, self.tabs, self.wanted = set(), {}, {}
        self.missing, self.functions = {}, []
        self.errors = []
        self.users = {}  # Who needed a function first, for messages.
        self.serial = 0

    # What is needed

    def need(self, item):
        key = mangled(item[1].symbol()) if item[0] == "function" else item
        if key not in self.known:
            self.known.add(key)
            self.pending.append(item)

    def need_type(self, type):
        work = [type]
        while work:
            one = work.pop()
            if one in self.types:
                continue
            self.types[one] = True
            work += descriptors.children(one)
            if isinstance(one.underlying, t.Interface):
                for row in one.underlying.methods:
                    self.call(row)
                continue
            for name, package, found in lookup.method_set(one):
                key = name, package, lookup.signature(found)
                self.waiting.setdefault(key, []).append(one)
                if key in self.called or package is None and (None in self.reflected or name in self.reflected):
                    self.keep(one, key)

    def call(self, key):
        """A call through an interface: every method that it can reach stays in the program."""
        if key not in self.called:
            self.called.add(key)
            for type in self.waiting.get(key, ()):
                self.keep(type, key)

    def keep(self, type, key):
        rows = self.kept.setdefault(type, {})
        if key[:2] in rows:
            return
        item = descriptors.method_code(type, *key[:2])
        name = mangled(item[1].symbol()) if item[0] == "function" else descriptors.wrapper_name(*item[1:])
        if item[0] == "function" and item[1].function.node.body is None:
            item = "function", self._body(item[1])
            name = mangled(item[1].symbol())
        rows[key[:2]] = name, None
        self.need(item)
        self.need_type(key[2])

    def _body(self, instance):
        found = self.program.definition(instance.symbol())
        if found is None:
            raise GoError("no body for the method " + instance.symbol())
        return found.instance()

    def reflect(self, name):
        if name in self.reflected:
            return
        self.reflected.add(name)
        for key in list(self.waiting):
            if key[1] is None and (name is None or key[0] == name):
                for type in list(self.waiting[key]):
                    self.keep(type, key)

    def absorb(self, answer):
        for one, user in answer.uses:
            self.users.setdefault(one.symbol(), user)
            self.need(("function", one))
        for one in answer.types:
            self.need_type(one)
        for one in answer.tabs:
            if one not in self.tabs:
                self.tabs[one] = True
                self.need_type(one[0])
                self.need_type(one[1])
        for one in answer.called:
            self.call(one)
        for one in answer.reflected:
            self.reflect(one)
        for one in answer.missing:
            self.missing[one] = True
        self.functions += answer.functions
        for symbol, piece in answer.pieces.items():
            self.pieces[symbol] = piece
            if symbol in self.wanted and symbol not in self.data:
                self.variable(symbol)
        for symbol in answer.variables:
            self.variable(symbol)

    def variable(self, symbol):
        self.wanted[symbol] = True
        found = self.pieces.get(symbol)
        if found is not None and symbol not in self.data:
            self.data[symbol] = found[1]
            self.absorb(found[0])

    # Work

    def order(self):
        """The packages in the order of their initialization: again and again the first by path that is ready."""
        needs, users = {}, {}
        for package in self.program.order:
            imports = {one for one in package.imports if one.path != "unsafe"}
            if package.path != "runtime" and package not in self._below():
                imports.add(self.program.packages["runtime"])
            needs[package] = len(imports)
            for one in imports:
                users.setdefault(one, []).append(package)
        ready = [package.path for package, count in needs.items() if not count]
        heapq.heapify(ready)
        found = []
        while ready:
            package = self.program.packages[heapq.heappop(ready)]
            found.append(package)
            for one in users.get(package, ()):
                needs[one] -= 1
                if not needs[one]:
                    heapq.heappush(ready, one.path)
        if len(found) != len(needs):
            raise GoError("internal error: packages that import each other")
        return found

    def _below(self):
        """What the runtime itself imports."""
        if not hasattr(self, "_under"):
            found, work = set(), [self.program.packages["runtime"]]
            while work:
                for one in work.pop().imports:
                    if one not in found:
                        found.add(one)
                        work.append(one)
            self._under = found
        return self._under

    def batches(self):
        """Take work for one process from what is pending."""
        taken, size = [], 0
        while self.pending and size < _BATCH:
            if self.pending[-1][0] == "package":
                return taken or [self.pending.pop()]
            item = self.pending.pop()
            taken.append(item)
            size += 300 if item[0] == "wrapper" else 200 + _length(item[1].function.node)
        return taken

    def place(self):
        self.serial += 1
        return os.path.join(self.directory, "%05d.o" % self.serial)

    def run(self):
        """Compile everything, and give the paths of all objects."""
        os.makedirs(self.directory, exist_ok=True)
        runtime = self.program.packages["runtime"]
        self.packages = self.order()
        for package in reversed(self.packages):
            self.need(("package", package.path))
        for name in (*descriptors.FUNCTIONS, "start", "unreachableMethod", "memmove", "memfill"):
            self.need(("function", runtime.names[name].instance()))
        if "reflect" in self.program.packages:
            self.need(("function", self.program.packages["reflect"].names["calledstub"].instance()))
        self.need(("function", self.main.names["main"].instance()))
        if self.jobs == 1:
            while self.pending:
                items = self.batches()
                if items:
                    self.done(compile_items(items, self.place()))
            self.check()
            self.finish(lambda function, rows: [function(*row) for row in rows])
        else:
            gc.collect()
            gc.freeze()
            with concurrent.futures.ProcessPoolExecutor(
                    self.jobs, mp_context=multiprocessing.get_context("fork")) as pool:
                running = set()
                while self.pending or running:
                    while self.pending and len(running) < self.jobs + 2:
                        items = self.batches()
                        if items:
                            running.add(pool.submit(compile_items, items, self.place()))
                    finished, running = concurrent.futures.wait(
                        running, return_when=concurrent.futures.FIRST_COMPLETED)
                    for one in finished:
                        self.done(one.result())
                self.check()
                self.finish(lambda function, rows: list(pool.map(function, *zip(*rows))))
        return self.objects

    def way(self, symbol):
        """The functions through which the program reaches one."""
        found = []
        while symbol is not None and symbol not in found:
            found.append(symbol)
            symbol = self.users.get(symbol)
        return found

    def check(self):
        """Report what is wrong with the program, if anything is."""
        if self.errors:
            texts = [text + "".join("\n\tneeded by " + one for one in self.way(user)[1:_WAY])
                     for user, text in self.errors[:_ERRORS]]
            if len(self.errors) > _ERRORS:
                texts.append("and %d more errors" % (len(self.errors) - _ERRORS))
            raise GoError("\n".join(texts))

    def done(self, answer):
        self.errors += answer.errors
        self.objects.append(answer.path)
        self.absorb(answer)
        self.report("%d objects, %d functions known, %d types, %d pending" % (
            len(self.objects), len(self.known), len(self.types), len(self.pending)))

    def finish(self, each):
        """The data of the program: variables, descriptors, and the lists with which the runtime finds them."""
        for symbol in self.wanted:
            if symbol not in self.data:
                raise GoError("no variable " + symbol)
        texts, tables = [], descriptors.Tables(self.program)
        tables.add(self.types)
        module, roots = Module(self.program), []
        for data, functions, declared, defined, own in self.data.values():
            module.data += data
            module.functions += functions
            module.declared.update(declared)
            module.defined |= defined
            roots += own
            if len(module.data) > 20000:
                texts.append(module.text())
                module = Module(self.program)
        texts.append(module.text())
        module = Module(self.program)
        for number, type in enumerate(list(self.types)):
            tables.descriptor(module, type, self.kept.get(type, {}))
            if number % _TYPES == _TYPES - 1:
                texts.append(module.text())
                module = Module(self.program)
        names = []
        for type, interface in self.tabs:
            rows = self.kept.get(type, {})
            codes = [rows[name, package][0] if (name, package) in rows else mangled("runtime.unreachableMethod")
                     for name, package, _ in interface.methods]
            tables.table(module, type, interface, codes)
            names.append("itab." + mangled(t.symbol(type)) + "$" + mangled(t.symbol(interface)))
        texts.append(module.text())
        module = Module(self.program)
        tables.lists(module, names)
        module.define("roots.go", "constant { i64, [%d x { ptr, i64 }] } { i64 %d, [%d x { ptr, i64 }] [%s] }, align 8"
                      % (len(roots), len(roots), len(roots), ", ".join(
                          "{ ptr, i64 } { ptr " + module.external(name) + ", i64 %d }" % size for name, size in roots)))
        first = [module.external(initial(package)) for package in self.packages]
        tables.numbers(module, "initial.go", first)
        module.define("main.go", "constant ptr " + module.external(mangled(self.main.names["main"].instance().symbol()))
                      + ", align 8")
        texts += self.function_table(module)
        module.functions.append("define i32 @main(i32 %count, ptr %arguments) {\nentry:\n  call void "
                                + module.code(mangled("runtime.start"), shape((t.INT32, t.POINTER), ()))
                                + "(i32 %count, ptr %arguments)\n  ret i32 0\n}")
        module.functions += [
            "define ptr @memmove(ptr %to, ptr %from, i64 %size) {\nentry:\n  call void "
            + module.code(mangled("runtime.memmove"), shape((t.POINTER, t.POINTER, t.UINTPTR), ()))
            + "(ptr %to, ptr %from, i64 %size)\n  ret ptr %to\n}",
            "define ptr @memset(ptr %to, i32 %with, i64 %size) {\nentry:\n  %byte = trunc i32 %with to i8\n  call void "
            + module.code(mangled("runtime.memfill"), shape((t.POINTER, t.UINT8, t.UINTPTR), ()))
            + "(ptr %to, i8 %byte, i64 %size)\n  ret ptr %to\n}"]
        texts.append(module.text())
        self.objects += each(_write, [(text, self.place()) for text in texts])

    def function_table(self, main):
        """{ code, name, file, line } of every function in Go, for what asks who called it. The rows are in pieces, which
        the back end can write at the same time; `main` gets their addresses. Gives the texts of the pieces."""
        pieces, texts = [], []
        for start in range(0, len(self.functions), _ROWS):
            module, rows = Module(self.program), []
            for name, symbol, file, line in self.functions[start:start + _ROWS]:
                where = module.string(file.encode("utf-8", "surrogateescape") + b"\0")[1]
                text = module.string(symbol.encode("utf-8", "surrogateescape") + b"\0")[1]
                rows.append("{ ptr, ptr, ptr, i64 } { ptr " + module.external(name) + ", ptr " + text + ", ptr " + where
                            + ", i64 " + str(line) + " }")
            piece = "functions.go.%d" % len(pieces)
            module.define(piece, "constant [%d x { ptr, ptr, ptr, i64 }] [" % len(rows) + ", ".join(rows) + "], align 8")
            texts.append(module.text())
            pieces.append("ptr " + main.external(piece))
        main.define("functions.go", "constant { i64, [%d x ptr] } { i64 %d, [%d x ptr] [%s] }, align 8" % (
            len(pieces), len(self.functions), len(pieces), ", ".join(pieces)))
        return texts


def _length(node):
    body = node.body
    return body[1] - body[0] if isinstance(body, tuple) else 1000


def library_version(root):
    """The version of Go whose library is in the directory `src`, or ""."""
    try:
        with open(os.path.join(root, "..", "VERSION"), encoding="utf-8") as stream:
            return stream.readline().strip()
    except OSError:
        return ""


def build(directory, output, *, triple="arm64-apple-darwin", root, stores=(), tags=(), go_mod=None, work, jobs=4,
          report=None):
    """Write the program of the package in `directory`."""
    from pcc.backend.macho_exec import link_executable

    found = library_version(root)
    if found != LIBRARY_VERSION:
        raise GoError("the library in " + str(root) + " is " + (found or "of an unknown version") + ", not "
                      + LIBRARY_VERSION)
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))
    program = Program(triple, root, directory, stores, tags, go_mod)
    program.import_from(None, "runtime")
    main = program.main_package(directory)
    made = Build(program, main, work, jobs, report)
    paths = made.run()
    found = []
    for path in paths:
        with open(path, "rb") as stream:
            found.append(stream.read())
    image = link_executable(found, archives=[])
    with open(output + ".new", "wb") as stream:
        stream.write(image)
    os.chmod(output + ".new", 0o755)
    os.replace(output + ".new", output)
    return made
