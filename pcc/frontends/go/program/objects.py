"""What the names of a Go program stand for: packages, and the declarations in them, resolved when they are used."""
from __future__ import annotations

from . import syntax as s
from . import types as t
from .tokens import GoError

_RESOLVING = object()


class Object:
    kind = ""

    def __init__(self, name, package, file, node):
        self.name, self.package, self.file, self.node = name, package, file, node
        self._type = None

    def __repr__(self):
        return "<%s %s>" % (self.kind, self.path())

    def path(self):
        return (self.package.path + "." if self.package is not None else "") + self.name

    def __reduce__(self):
        return _find, (self.package.path, self.name)

    def checker(self):
        from .checker import Checker
        return Checker(self.package, self.file)

    def once(self, find):
        """`find()`, kept. The object must not need itself for it."""
        if self._type is None:
            self._type = _RESOLVING
            try:
                self._type = find()
            except BaseException:
                self._type = None
                raise
        elif self._type is _RESOLVING:
            raise GoError("invalid recursive declaration of " + self.name, self.file, self.node.pos)
        return self._type


class PackageName(Object):
    kind = "package"

    def __init__(self, name, package, file, node, target):
        super().__init__(name, package, file, node)
        self.target = target


class Builtin(Object):
    kind = "builtin"


class Constant(Object):
    kind = "constant"

    def __init__(self, name, package, file, node, index, checker=None):
        super().__init__(name, package, file, node)
        self.index, self._checker = index, checker

    def resolve(self):
        """(type, value)"""
        return self.once(self._resolve)

    def _resolve(self):
        checker = self._checker or self.checker()
        return checker.constant_declaration(self.node, self.index)


class Variable(Object):
    """A variable of a package. `node` is its declaration, and the variable is the name `index` there."""
    kind = "variable"

    def __init__(self, name, package, file, node, index):
        super().__init__(name, package, file, node)
        self.index = index
        self.linkname = None

    @property
    def type(self):
        return self.once(self._resolve)

    def _resolve(self):
        checker = self.checker()
        if self.node.type is not None:
            return checker.type(self.node.type)
        values = self.node.values
        if len(values) == len(self.node.names):
            return t.default(checker.value(checker.expression(values[self.index])).type)
        found = checker.expression(values[0], results=len(self.node.names))
        elements = found.type.elements
        if len(elements) != len(self.node.names):
            raise GoError("assignment mismatch", self.file, self.node.pos)
        return t.default(elements[self.index])

    def symbol(self):
        return self.linkname or self.package.symbol + "." + (
            self.name if self.name != "_" else "_%d_%d" % (self.file.index, self.node.names[self.index].pos))

    def __reduce__(self):
        return _find, (self.package.path, self.name if self.name != "_" else
                       ("_", self.file.index, self.node.names[self.index].pos))


class TypeName(Object):
    """A declared type. Inside of a function, `checker` knows the names around it."""
    kind = "type"

    def __init__(self, name, package, file, node, checker=None, identity=None):
        super().__init__(name, package, file, node)
        self._checker, self.identity = checker, identity
        self.parameters = node.parameters if node is not None else ()
        self.alias = node.alias if node is not None else False
        self.methods = {}
        self._parameter_types = None

    def generic_types(self):
        """The type parameters, for signatures that do not know the arguments yet."""
        if self._parameter_types is None:
            self._parameter_types = parameter_types(self, self.parameters, self.checker())
        return self._parameter_types

    def bound(self, arguments):
        checker = self._checker or self.checker()
        if self.parameters:
            checker = checker.bind({name: a for (name, _, _), a in zip(self.parameters, arguments, strict=True)})
        return checker

    def type(self, arguments=()):
        if self.alias:
            if self.parameters:
                return self.bound(arguments).type(self.node.type)
            return self.once(lambda: self.bound(()).type(self.node.type))
        return t.named(self, arguments)

    def underlying_of(self, type):
        found, seen = self.bound(type.arguments).type(self.node.type), {self}
        while found.named:
            if found.declaration in seen:
                raise GoError("invalid recursive type " + self.name, self.file, self.node.pos)
            if found._underlying is not None:
                return found._underlying
            seen.add(found.declaration)
            found = found.declaration.bound(found.arguments).type(found.declaration.node.type)
        return found

    def text(self, type, package, go):
        if self.package is None:
            return self.name
        name = package(self.package) + "." + self.name
        if self.identity is not None and package(self.package) == self.package.path:
            name = self.identity
        if type.arguments:
            name += "[" + ",".join(t.symbol(a) if a.named else go(a) for a in type.arguments) + "]"
        return name

    def reduce(self, type):
        if self.identity is not None:
            return _local, (self.package.path, self.name, self.identity), type.underlying, None, None, _set_underlying
        if self.package is None:
            return _universe, (self.name,)
        return t.named, (self, type.arguments)


class Method:
    """A method that a type declares."""
    __slots__ = ("function", "pointer")

    def __init__(self, function, pointer):
        self.function, self.pointer = function, pointer


class FunctionName(Object):
    """A function or a method. `base` is the declared type of the receiver."""
    kind = "function"

    def __init__(self, name, package, file, node, base=None, pointer=False, receiver_names=()):
        super().__init__(name, package, file, node)
        self.base, self.pointer, self.receiver_names = base, pointer, receiver_names
        self.parameters = node.parameters
        self._parameter_types = {}
        self.linkname = None
        self.instances = {}
        self.identity = None

    def path(self):
        prefix = self.package.symbol + "."
        if self.base is not None:
            return prefix + ("(*%s)." if self.pointer else "%s.") % self.base.name + self.name
        return prefix + self.name + (self.identity or "")

    def generic_types(self, receiver_arguments=()):
        """The type parameters, for signatures that do not know the arguments yet. Those of a method can have constraints
        that name the type parameters of its receiver."""
        found = self._parameter_types.get(receiver_arguments)
        if found is None:
            checker = self.checker().bind(dict(zip(self.receiver_names, receiver_arguments)))
            found = self._parameter_types[receiver_arguments] = parameter_types(self, self.parameters, checker)
        return found

    def generic_signature(self, receiver_arguments=()):
        """The type of the function with its type parameters for what nobody has given."""
        return self.instance(receiver_arguments, self.generic_types(receiver_arguments)).type

    def instance(self, receiver_arguments=(), arguments=()):
        key = receiver_arguments, arguments
        found = self.instances.get(key)
        if found is None:
            found = self.instances[key] = Instance(self, receiver_arguments, arguments)
        return found

    def __reduce__(self):
        return _find_function, (self.package.path, self.base and self.base.name, self.name, self.identity)


def parameter_types(owner, parameters, checker):
    found = tuple(t.Parameter(name, owner) for name, _, _ in parameters)
    inner = checker.bind({p.name: p for p in found})
    for parameter, (_, constraint, _) in zip(found, parameters):
        parameter.constraint = inner.constraint(constraint)
    return found


class Instance:
    """A function with the arguments for its type parameters and those of its receiver."""
    __slots__ = ("function", "receiver_arguments", "arguments", "_type", "_symbol", "_receiver")

    def __init__(self, function, receiver_arguments, arguments):
        self.function, self.receiver_arguments, self.arguments = function, receiver_arguments, arguments
        self._type = self._symbol = self._receiver = None

    def __reduce__(self):
        return FunctionName.instance, (self.function, self.receiver_arguments, self.arguments)

    def checker(self):
        function = self.function
        bound = dict(zip(function.receiver_names, self.receiver_arguments))
        bound.update(zip([p[0] for p in function.parameters], self.arguments))
        return function.checker().bind(bound)

    @property
    def type(self):
        """The signature, without the receiver."""
        if self._type is None:
            self._type = self.checker().type(self.function.node.type)
        return self._type

    @property
    def receiver(self):
        if self._receiver is None and self.function.base is not None:
            base = t.named(self.function.base, self.receiver_arguments)
            self._receiver = t.pointer(base) if self.function.pointer else base
        return self._receiver

    def symbol(self):
        if self._symbol is None:
            function = self.function
            if function.linkname is not None:
                self._symbol = function.linkname
            else:
                name = function.package.symbol + "."
                if function.base is not None:
                    base = function.base.name
                    if self.receiver_arguments:
                        base += "[" + ",".join(map(t.symbol, self.receiver_arguments)) + "]"
                    name += "(*" + base + ")." if function.pointer else base + "."
                name += function.name + (function.identity or "")
                if self.arguments:
                    name += "[" + ",".join(map(t.symbol, self.arguments)) + "]"
                self._symbol = name
        return self._symbol


class Local:
    """A variable of a function."""
    __slots__ = ("name", "type", "owner", "pos", "addressed", "captured", "escapes", "writes", "place", "loop", "used")
    kind = "local"

    def __init__(self, name, type, owner, pos):
        self.name, self.type, self.owner, self.pos = name, type, owner, pos
        self.addressed = self.captured = self.escapes = self.loop = self.used = False
        self.writes, self.place = 0, None


class Scope:
    __slots__ = ("names", "outer")

    def __init__(self, outer=None):
        self.names, self.outer = {}, outer

    def find(self, name):
        scope = self
        while scope is not None:
            found = scope.names.get(name)
            if found is not None:
                return found
            scope = scope.outer
        return None


class Package:
    """The parsed files of a package. `program` finds the packages that it imports."""

    def __init__(self, path, program, version=(1, 27)):
        self.path, self.program, self.version = path, program, version
        self.symbol = path  # `main` for the program.
        self.name, self.standard, self.directory = None, False, None
        self.files, self.names, self.blanks = [], {}, {}
        self.initializers, self.variables = [], []  # Functions `init`, and declarations of variables in order.
        self.imports = []
        self.assertions = []

    def __reduce__(self):
        return _find_package, (self.path,)

    def read(self, files):
        """Take the declarations of parsed files: (file, name of the package, declarations)."""
        methods = []
        for file, name, declarations in files:
            file.package, file.index = self, len(self.files)
            self.files.append(file)
            if self.name is None:
                self.name = name
            elif name != self.name:
                raise GoError("package " + name + "; expected package " + self.name, file, 0)
            dots = []
            for node in declarations:
                self._declare(file, node, methods, dots)
            file.dots = dots
        for file, node in methods:
            self._method(file, node)

    def _add(self, name, found, file, pos):
        if name == "_":
            return
        if name in self.names:
            raise GoError(name + " redeclared in this block", file, pos)
        self.names[name] = found

    def _declare(self, file, node, methods, dots):
        if isinstance(node, s.FuncDecl):
            if node.receiver is not None:
                methods.append((file, node))
            elif node.name == "init" or node.name == "_":
                found = FunctionName(node.name, self, file, node)
                if node.name == "init":
                    found.identity = ".%d" % len(self.initializers)
                    self.initializers.append(found)
            else:
                self._add(node.name, FunctionName(node.name, self, file, node), file, node.pos)
        elif isinstance(node, s.ConstDecl):
            for index, name in enumerate(node.names):
                self._add(name.name, Constant(name.name, self, file, node, index), file, name.pos)
        elif isinstance(node, s.VarDecl):
            found = []
            for index, name in enumerate(node.names):
                one = Variable(name.name, self, file, node, index)
                found.append(one)
                if name.name == "_":
                    self.blanks["_", file.index, name.pos] = one
                self._add(name.name, one, file, name.pos)
            self.variables.append((file, node, found))
        elif isinstance(node, s.TypeDecl):
            self._add(node.name, TypeName(node.name, self, file, node), file, node.pos)
        elif isinstance(node, s.ImportDecl):
            if node.path == "C":
                raise GoError("import \"C\" is not supported", file, node.pos)
            target = self.program.import_from(self, node.path, file, node.pos)
            if target not in self.imports:
                self.imports.append(target)
            if node.name == ".":
                dots.append(target)
            elif node.name != "_":
                file.imports[node.name or target.name] = PackageName(node.name or target.name, self, file, node, target)

    def _method(self, file, node):
        name, type, pos = node.receiver
        while isinstance(type, s.Paren):
            type = type.x
        pointer = isinstance(type, s.Star)
        if pointer:
            type = type.x
        while isinstance(type, s.Paren):
            type = type.x
        names = ()
        if isinstance(type, s.Index):
            names = tuple(a.name for a in type.arguments)
            type = type.x
        base = self.names.get(type.name)
        if not isinstance(base, TypeName):
            raise GoError("undefined: " + type.name, file, pos)
        seen = 0
        while base.alias:
            inner = base.node.type
            base, seen = self.names.get(getattr(inner, "name", None)), seen + 1
            if not isinstance(base, TypeName) or seen > 50:
                raise GoError("invalid receiver type", file, pos)
        found = FunctionName(node.name, self, file, node, base, pointer, names)
        if node.name == "_":
            return
        if node.name in base.methods:
            raise GoError("method %s.%s already declared" % (base.name, node.name), file, node.pos)
        base.methods[node.name] = found

    def find(self, name, file):
        found = self.names.get(name)
        if found is None:
            found = file.imports.get(name)
            if found is None:
                for package in file.dots:
                    if name[0].isupper() and name in package.names:
                        return package.names[name]
        return found


# Objects that other processes name

_program = None


def use_program(program):
    global _program
    _program = program
    _locals.clear()  # The types inside of functions belong to the program before.


def _find_package(path):
    return _program.packages[path]


def _find(path, name):
    package = _program.packages[path]
    return package.blanks[name] if isinstance(name, tuple) else package.names[name]


def _find_function(path, base, name, identity):
    package = _program.packages[path]
    if base is not None:
        return package.names[base].methods[name]
    if name == "init":
        return next(f for f in package.initializers if f.identity == identity)
    return package.names[name]


def _universe(name):
    from .universe import SCOPE
    return SCOPE[name].type()


_locals = {}


def local_type(package, name, identity, file=None, node=None, checker=None):
    """The one declaration of a type inside of a function that `identity` names."""
    found = _locals.get(identity)
    if found is None:
        found = _locals[identity] = TypeName(name, package, file, node, checker, identity)
    return found


def _local(path, name, identity):
    return t.named(local_type(_program.packages[path], name, identity))


def _set_underlying(type, underlying):
    if type._underlying is None:
        type._underlying = underlying
