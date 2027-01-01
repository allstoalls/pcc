"""From Rust sources to programs and extension modules, with pcc's back end and linker alone.

`Session` keeps what several builds share: the standard library, read from its sources, and the programs of procedural
macros and build scripts. Nothing here starts another compiler, an assembler or a linker.

This frontend has no borrow checker. It compiles what `rustc` accepts; it does not find out whether `rustc` would
accept a program. `UNCHECKED` says so, and whoever reports a build has to pass it on.
"""
from __future__ import annotations

import concurrent.futures
import glob
import hashlib
import multiprocessing
import os
import sys

from . import codegen, names, packages, procedural, scripts, traits, unwinding
from .bodies import check
from .target import configuration
from .tokens import RustError

UNCHECKED = "lifetimes and borrows are not checked"

_DEPTH = 100000  # Nested expressions, types and instances are read by recursion.
_PART = 1500000  # About how much intermediate code one process of the back end gets.


def _object(job):
    from pcc.backend.owned_object_emit import emit_owned_object

    text, triple = job
    sys.setrecursionlimit(30000)
    return emit_owned_object(text, triple)


def compiler_identity() -> str:
    """Changes with the sources of this compiler, for what is kept between runs."""
    state = hashlib.sha256()
    package = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(os.path.dirname(os.path.dirname(package)))
    for path in sorted(glob.glob(os.path.join(package, "*.py")) + glob.glob(os.path.join(root, "backend", "*.py"))):
        with open(path, "rb") as stream:
            state.update(os.path.basename(path).encode() + b"\0" + stream.read())
    return state.hexdigest()


def _exported(item) -> bool:
    """Whether others find the item by a name of the linker."""
    attributes = item.attributes
    if item.kind == "fn":
        return item.node.body is not None and (
            "no_mangle" in attributes or attributes.text("export_name") is not None)
    return item.kind == "static" and ("used" in attributes or item.node.value is not None and (
        "no_mangle" in attributes or attributes.text("export_name") is not None))


def check_bodies(crate):
    """Check every function of a crate, used or not. The crates that it depends on are checked as far as it uses them."""
    for item in list(crate.items):
        if item.kind == "fn" and item.node.body is not None:
            check(item)


class Session:
    """Builds for one target.

    `library` is the directory `library` of the sources of Rust's standard library, and each of `stores` has packages
    in directories named like `libc-0.2.185`. `archive` is pcc's runtime, where a program finds the functions of C.
    `directory` keeps the programs of macros and build scripts. `environment` is what build scripts see besides what
    Cargo promises.
    """

    def __init__(self, triple, library, stores, directory, archive, environment=(), jobs=4):
        self.triple, self.stores, self.directory, self.archive = triple, list(stores), directory, archive
        self.jobs = jobs
        if triple != "arm64-apple-darwin":
            raise RustError("whole Rust programs for " + triple + " are not supported yet")
        sys.setrecursionlimit(max(sys.getrecursionlimit(), _DEPTH))
        self.std, self.graph = packages.standard_library(triple, library, self.stores, macros=True)
        self.macros = procedural.Builder(
            os.path.join(directory, "programs"), lambda: (self.std, self.graph.order), self._tool, compiler_identity())
        self.scripts = scripts.Scripts(self.macros, os.path.join(directory, "output"), self._probe, environment)

    def _probe(self, text, edition, triple):
        """Check a small program that a build script asks about. It raises `RustError` for what is no program."""
        os.makedirs(self.directory, exist_ok=True)
        path = os.path.join(self.directory, "probe.rs")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(text)
        crate = names.Crate("probe", path, edition, configuration(triple), {})
        crate.read(self.std)
        self._world([crate])
        check_bodies(crate)

    def _world(self, crates):
        world = traits.Program()
        for crate in (*self.graph.order, *crates):
            world.add(crate)
        return world

    def _tool(self, emitter, path):
        """Write the program of an emitter to a path. The path appears when the program is complete."""
        image = self._image(self.objects(emitter))
        with open(path + ".new", "wb") as stream:
            stream.write(image)
        os.chmod(path + ".new", 0o755)
        os.replace(path + ".new", path)

    def objects(self, emitter, more=()) -> list:
        """The objects of everything that an emitter made, with the support for panics that unwind."""
        size = sum(map(len, emitter.unit.functions))
        texts = [*emitter.unit.texts(max(1, min(2 * self.jobs, size // _PART))), *more]
        jobs = [(text, self.triple) for text in texts]
        if len(jobs) == 1 or self.jobs == 1:
            made = [_object(job) for job in jobs]
        else:
            with concurrent.futures.ProcessPoolExecutor(
                    self.jobs, mp_context=multiprocessing.get_context("fork")) as pool:
                made = list(pool.map(_object, jobs))
        return [unwinding.support_object(self.triple), *made]

    def _image(self, objects):
        from pcc.backend.macho_exec import link_executable

        with open(self.archive, "rb") as stream:
            archive = stream.read()
        return link_executable(objects, archives=[archive])

    # What to build

    def source(self, path, edition=2024) -> bytes:
        """The program that one source file with a function `main` makes."""
        name = os.path.splitext(os.path.basename(path))[0].replace("-", "_")
        crate = names.Crate(name, path, edition, configuration(self.triple), {})
        crate.read(self.std)
        return self._image(self.objects(self._main(crate, self._world([crate]))))

    def _main(self, crate, world):
        check_bodies(crate)
        emitter = codegen.Emitter(world)
        found = [item for item in crate.items if item.path() == crate.name + "::main"]
        if not found:
            raise RustError("the crate `" + crate.name + "` has no function `main`")
        emitter.compile(found)
        return emitter

    def package(self, directory, features=()):
        """The crate of a package, and the graph with all crates that it uses."""
        graph = packages.Graph(
            self.triple, packages.Store(self.stores), packages.Lock(packages.lock_file(directory)), {},
            macros=self.macros, scripts=self.scripts)
        package = graph.store.at(directory)
        node = graph.require(package, features)
        if not os.path.exists(package.file):
            package.file = os.path.join(directory, "src", "main.rs")
        return graph.crate(node, self.std), graph

    def package_program(self, directory, features=()) -> bytes:
        """The program of a package with a `src/main.rs`."""
        crate, graph = self.package(directory, features)
        return self._image(self.objects(self._main(crate, self._world(graph.order))) + self.libraries(graph))

    def extension_objects(self, directory, features=()) -> list:
        """The objects of a library that C calls, such as an extension module of Python."""
        crate, graph = self.package(directory, features)
        emitter = codegen.Emitter(self._world(graph.order))
        check_bodies(crate)
        roots = [item for crate in graph.order for item in crate.items if _exported(item)]
        if not roots:
            raise RustError("the package in " + directory + " exports nothing")
        for item in roots:
            if item.kind == "static":
                emitter.static(item)
        emitter.compile([item for item in roots if item.kind == "fn"])
        interfaces = [crate.interface.unit() for crate in graph.order if crate.interface]
        return self.objects(emitter, [text for text in interfaces if text]) + self.libraries(graph)

    def libraries(self, graph) -> list:
        """The objects of the static libraries that build scripts made and named."""
        from pcc.backend.ar import read_members

        found = []
        for node in graph.nodes.values():
            if node.host or not node.output:
                continue
            places = [value.partition("=")[2] or value for name, value in node.output["link"]
                      if name == "rustc-link-search"]
            for name, value in node.output["link"]:
                kind, equal, library = value.partition("=")
                if name != "rustc-link-lib" or not equal or not kind.startswith("static"):
                    continue
                paths = [os.path.join(place, "lib" + library + ".a") for place in places]
                path = next((path for path in paths if os.path.exists(path)), None)
                if path is None:
                    raise RustError("the library `" + library + "` of `" + repr(node) + "` is in none of "
                                    + (", ".join(places) or "its directories, as it names none"))
                with open(path, "rb") as stream:
                    found += [data for _, data in read_members(stream.read())]
        return found

    def extension(self, directory, output, module, symbols, features=()) -> set:
        """Write an extension module. `symbols` is the C interface of Python that the runtime has; the answer is what
        the module uses of it."""
        from pcc.backend.macho_exec import _external_symbol_state
        from pcc.backend.owned_shared_link import write_shared_objects

        objects = self.extension_objects(directory, features)
        _, undefined = _external_symbol_state(objects)
        used = undefined & set(symbols)
        os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
        write_shared_objects(objects, output, target=self.triple, module_name=module, link_args=(), capi=sorted(used))
        return used
