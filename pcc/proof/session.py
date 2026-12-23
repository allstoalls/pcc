"""Checking modules: loading, imports and the built-in declarations.

A module's name decides what its importers and readers believe was checked, so
a name stands for one file in a session.  A second file with the same name, or
an import that two files could satisfy, is an error.  Names under ``pcc.proof``
always mean the files beside this one.
"""

from __future__ import annotations

import os

from pcc.proof.elaborate import BUILTIN_SCOPE, TUPLES, ElabError, Elaborator
from pcc.proof.kernel import Kernel
from pcc.proof.surface import SurfaceError, read_module
from pcc.proof.terms import App, Const, Leaf, Pi, Sort, Split, Var, level_max, level_parameter


class CheckError(Exception):
    def __init__(self, path, line, message, goals=()):
        super().__init__(f"{path}:{line}: {message}")
        self.path = path
        self.line = line
        self.message = message
        #: What is still to be written, for a declaration with ``...`` in it.
        self.goals = goals


def _repository_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Session:
    """One kernel and the modules checked against it."""

    prelude_module = "pcc.proof.prelude"
    builtin_module = "pcc.proof.runtime"
    trusted_package = "pcc.proof"

    def __init__(self, roots=()):
        self.kernel = Kernel()
        self.operators = {}
        self.fields = {"zero": 0, "suc": 1, "false": 0, "true": 0, "nonneg": 1, "negsuc": 1, "nil": 0, "cons": 2, "text": 1}
        self.fields.update({f"pack{count}": count for count in TUPLES})
        #: (family, field) -> its projection, or a ``Missing`` reason
        self.projections = {}
        self.modules = {}
        self.sources = {}  # module -> the real path it was read from
        self.reports = {}
        self.roots = [os.path.abspath(root) for root in roots]
        self.roots.append(_repository_root())
        self._loading = []
        self._bootstrap()

    def _bootstrap(self):
        """Naturals, integers, booleans and the conditional, declared through the kernel."""
        kernel = self.kernel
        nat = Const("Nat")
        boolean = Const("Bool")
        kernel.add_data("Nat", 0, Sort(0), [("zero", nat), ("suc", Pi("n", nat, nat))])
        kernel.add_data("Bool", 0, Sort(0), [("false", boolean), ("true", boolean)])
        integer = Const("Int")
        kernel.add_data(
            "Int", 0, Sort(0),
            [("nonneg", Pi("n", nat, integer)), ("negsuc", Pi("n", nat, integer))],
        )
        # Python's lists, as values that nothing changes.
        element = Sort(level_parameter(0))

        def listed(index):
            return App(Const("list", (level_parameter(0),)), Var(index))

        kernel.add_data(
            "list", 1, Pi("A", element, element),
            [
                ("nil", Pi("A", element, listed(0))),
                ("cons", Pi("A", element, Pi("head", Var(0), Pi("tail", listed(1), listed(2))))),
            ],
            1,
        )
        for count in TUPLES:
            self._declare_tuple(count)
        kernel.add_data(
            "str", 0, Sort(0), [("text", Pi("codes", App(Const("list", (0,)), nat), Const("str")))]
        )
        codes_type = Pi("s", Const("str"), App(Const("list", (0,)), nat))
        kernel.add_function("codes", codes_type, 1, Split(0, (("text", Leaf(Var(0))),)))
        # ite : Pi (A: Type) (b: Bool) (x: A) (y: A). A, with ite A true x y = x.
        ite_type = Pi("A", Sort(level_parameter(0)), Pi("b", boolean, Pi("x", Var(1), Pi("y", Var(2), Var(3)))))
        ite_tree = Split(1, (("false", Leaf(Var(0))), ("true", Leaf(Var(1)))))
        kernel.add_function("ite", ite_type, 4, ite_tree, 1)
        self.modules[self.builtin_module] = dict(BUILTIN_SCOPE)

    def _declare_tuple(self, count):
        """``tuple[A, B]`` for ``count`` items, a record with one field for each."""
        name = f"tuple{count}"
        universes = [Sort(level_parameter(index)) for index in range(count)]
        result = Const(name, tuple(level_parameter(index) for index in range(count)))
        for index in range(count):
            result = App(result, Var(2 * count - 1 - index))
        maker = result
        for index in reversed(range(count)):
            maker = Pi(f"item{index}", Var(count - 1), maker)
        level = level_parameter(0)
        for index in range(1, count):
            level = level_max(level, level_parameter(index))
        kind = Sort(level)
        for index in reversed(range(count)):
            maker = Pi(f"A{index}", universes[index], maker)
            kind = Pi(f"A{index}", universes[index], kind)
        self.kernel.add_data(name, count, kind, [(f"pack{count}", maker)], count)

    def _accelerate_prelude(self):
        """Let the kernel run prelude arithmetic on literals natively.

        The kernel accepts each function only if its definition is the
        reference one, so a prelude that differs just stays unaccelerated.
        """
        prefix = self.prelude_module + "."
        for operation in ("add", "mul", "monus", "lt", "le", "nat_eq"):
            self.kernel.accelerate(operation, prefix + operation, adder=prefix + "add")

    # -- locating modules ----------------------------------------------------

    def is_trusted_name(self, module):
        package = self.trusted_package
        return module == package or module.startswith(package + ".")

    def find(self, module, importer="<import>", line=0):
        """The only file that ``module`` can name, or ``None``."""
        relative = module.replace(".", os.sep)
        roots = [_repository_root()] if self.is_trusted_name(module) else self.roots
        found = []
        for root in roots:
            for candidate in (
                os.path.join(root, relative + ".py"),
                os.path.join(root, relative, "__init__.py"),
            ):
                if os.path.isfile(candidate):
                    path = os.path.realpath(candidate)
                    if path not in found:
                        found.append(path)
        if len(found) > 1:
            raise CheckError(
                importer, line, f"module {module} is ambiguous: {found[0]} and {found[1]}"
            )
        return found[0] if found else None

    def _require_source(self, module, path, importer, line):
        """Fail unless ``module``, already loaded, was read from ``path``."""
        known = self.sources.get(module)
        if known is not None and path is not None and known != path:
            raise CheckError(
                importer, line, f"module {module} is {known} here, and {path} is another file"
            )

    def module_name(self, path):
        """The dotted name of ``path``, and the root that name is relative to."""
        path = os.path.abspath(path)
        directory = os.path.dirname(path)
        parts = [os.path.splitext(os.path.basename(path))[0]]
        while os.path.isfile(os.path.join(directory, "__init__.py")):
            parts.append(os.path.basename(directory))
            directory = os.path.dirname(directory)
        if parts[0] == "__init__":
            parts = parts[1:]
        return ".".join(reversed(parts)), directory

    # -- checking ------------------------------------------------------------

    def load(self, module, importer="<import>", line=0):
        """The exported scope of ``module``, checking it first if needed."""
        path = self.find(module, importer, line)
        if module in self.modules:
            self._require_source(module, path, importer, line)
            return self.modules[module]
        if module in self._loading:
            raise CheckError(importer, line, f"import cycle through {module}")
        if path is None:
            raise CheckError(importer, line, f"cannot find module {module}")
        return self._check(path, module)

    def check_file(self, path):
        """Check the module at ``path``; returns its dotted name."""
        module, root = self.module_name(path)
        real = os.path.realpath(path)
        if self.is_trusted_name(module) and real != self.find(module):
            raise CheckError(path, 0, f"the name {module} is reserved for pcc's own file")
        if module == self.builtin_module:
            raise CheckError(path, 0, f"{module} is built into the checker and is not checked")
        if root not in self.roots:
            self.roots.insert(0, root)
        if module in self.modules:
            if module not in self.sources:
                raise CheckError(path, 0, f"module {module} is already loaded from elsewhere")
            self._require_source(module, real, path, 0)
        else:
            self._check(real, module)
        return module

    def check_source(self, module, source, path="<source>"):
        """Check ``source`` as module ``module``; returns its exported scope."""
        if self.is_trusted_name(module):
            raise CheckError(path, 0, f"the name {module} is reserved for pcc's own file")
        if module in self.modules or module in self._loading:
            raise CheckError(path, 0, f"module {module} is already loaded")
        return self._check_source(path, module, source)

    def _check(self, path, module):
        try:
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
        except OSError as error:
            raise CheckError(path, 0, f"cannot read: {error.strerror}")
        scope = self._check_source(path, module, source)
        self.sources[module] = path
        return scope

    def _check_source(self, path, module, source):
        try:
            surface = read_module(source, module, path)
        except SurfaceError as error:
            raise CheckError(error.path, error.line, error.message)
        self._loading.append(module)
        try:
            if module != self.prelude_module and self.prelude_module not in self._loading:
                self.load(self.prelude_module, path, 0)
            elaborator = Elaborator(self, module, path)
            try:
                elaborator.run(surface)
            except ElabError as error:
                raise CheckError(path, error.line, error.message, error.goals)
            if not self.kernel.idle:
                raise CheckError(path, 0, "internal error: a declaration was left unfinished")
            self.modules[module] = elaborator.scope
            self.reports[module] = (path, list(elaborator.checked))
            if module == self.prelude_module:
                self._accelerate_prelude()
        finally:
            self._loading.pop()
        return self.modules[module]
