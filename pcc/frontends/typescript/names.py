"""Remove the types and bind every name: scopes and the uses of variables.

The walk visits code in the order in which it can first run: a function
declaration stands where the first statement mentions it. So a variable that
is `ready` when the walk meets a use in an inner function is initialized
whenever that function runs, and needs neither a cell nor a check.
"""
from ..source_tree import SourceError
from . import tree
from .modules import AMBIGUOUS, File, Required, missing_export
from .namespaces import SPACE, STAR
from .tree import UNDEFINED, Binding, Constant, Name

SYSTEM = "pcc:system"  # The module for functions of the system. `runtime_system.py` describes it.
SYSTEM_NAMES = ("call", "textOf", "argumentBytes", "inspect", "format", "runJobs", "atEnd", "context", "setContext", "platform", "arch")

ERASED = ("as", "satisfies", "non_null", "instantiation", "parenthesized")
LEXICAL = ("let", "const", "class", "parameter", "enum")
CONSTANTS = {"null": None, "true": True, "false": False}
UNSUPPORTED = {
    "bigint": ("bigint", "bigint values"),
    "tagged_template": ("tagged-template", "tagged templates"),
    "meta_property": ("meta-property", "'new.target' and 'import.meta'"),
}


def unsupported(position, slug, what):
    return SourceError(position, f"{what} cannot be compiled yet", code="typescript.unsupported." + slug)


def number_text(value):
    """The spelling of a number as JavaScript converts it to a string."""
    if value != value:
        return "NaN"
    if value in (float("inf"), float("-inf")):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    if value < 0:
        return "-" + number_text(-value)
    # Python also prints the shortest digits that read back as the number.
    mantissa, _, exponent = repr(float(value)).partition("e")
    whole, _, fraction = mantissa.partition(".")
    fraction = "" if fraction == "0" else fraction
    digits, point = whole + fraction, len(whole) + int(exponent or 0)
    point -= len(digits) - len(digits.lstrip("0"))
    digits = digits.lstrip("0").rstrip("0")
    if len(digits) <= point <= 21:
        return digits + "0" * (point - len(digits))
    if 0 < point <= 21:
        return digits[:point] + "." + digits[point:]
    if -6 < point <= 0:
        return "0." + "0" * -point + digits
    power = f"e{'+' if point > 0 else '-'}{abs(point - 1)}"
    return digits[0] + ("." + digits[1:] if len(digits) > 1 else "") + power


class Scope:
    def __init__(self, parent, function, clause=None):
        self.parent, self.function, self.clause = parent, function, clause
        self.names = {}

    def outermost(self):
        return self if self.parent is None else self.parent.outermost()

    def find(self, name):
        scope = self
        while scope is not None:
            if name in scope.names:
                return scope.names[name]
            scope = scope.parent
        return None


class NameResolver:

    def __init__(self, file=None):
        self.file = file       # The File with the imports, or None for a text on its own.
        self.scope = Scope(None, None)
        self.function = None   # The innermost Function, also an arrow function.
        self.targets = []      # Statements around the current one, inside of the function.
        self.defining = []     # Bindings whose own functions cannot run before they are set.
        self.privates = []     # name -> PrivateName, one table per class around.
        self.this_state = None  # "missing" before the `super(...)` of a derived constructor.
        self.home = None       # The Class whose `super` is visible, or None.
        self.super_call = None  # The class whose constructor allows `super(...)` just here.
        self.space_calls = []  # (Binding, position) of the calls of functions as members of a namespace.
        self.defined = set()   # Names of properties that the program itself gives to objects.
        self.order = 0
        self.serial = 0

    # Names.

    def declare(self, name, kind, position, *, code=None, ready=False, redeclares=()):
        known = self.scope.names.get(name)
        if known is not None:
            if known.kind in redeclares:
                return known
            raise SourceError(position, f"'{name}' is already declared in this scope")
        outermost = self.scope.parent is None
        binding = Binding(name, kind, position, self.function, self.scope.clause, ready, code=code,
                          outermost=outermost)
        self.scope.names[name] = binding
        return binding

    def reference(self, node, *, called=False, assigned=False):
        """The use of a name. The binding learns who uses it and when."""
        binding = self.scope.find(node.value)
        if node.value == "arguments":
            scope = self.scope
            while scope is not None and "arguments" not in scope.names:
                owner = scope.function
                if owner is not None and not owner.arrow and scope.parent.function is not owner:
                    if assigned:
                        raise SourceError(node.position, "cannot assign to 'arguments' in strict code")
                    if owner.arguments is None:
                        owner.arguments = Binding("arguments", "arguments", node.position, owner, ready=True)
                    binding = owner.arguments
                    break
                scope = scope.parent
        if binding is None:
            if node.value == "arguments":
                raise unsupported(node.position, "arguments", "'arguments' outside a function")
            if node.value == "undefined" and not assigned:
                return Constant(node.position, UNDEFINED)
            return tree.GlobalName(node.position, node.value)
        if binding.kind == "import":
            if binding.origin[0] == SYSTEM:
                return self.system_value(binding, node.position, assigned)
            binding = self.imported(binding)
            if isinstance(binding, (Required, File)) and assigned:
                raise unsupported(node.position, "import-assignment", "an assignment to an import")
            if isinstance(binding, Required):
                return self.required_value(binding, node.position, called)
            if isinstance(binding, File):
                return self.space_value(binding, node.position)
        return self.use(binding, node.position, called, assigned)

    def system_value(self, binding, position, assigned):
        """What a program imports from the module for functions of the system."""
        name = binding.origin[1]
        if name == "*":
            raise unsupported(position, "namespace-object", "a namespace as a value")
        if name not in SYSTEM_NAMES:
            raise missing_export(binding.position, SYSTEM, name)
        if assigned:
            raise unsupported(position, "import-assignment", "an assignment to an import")
        self.promises = self.promises or name in ("runJobs", "atEnd", "context", "setContext")
        return tree.GlobalName(position, f"{SYSTEM}.{name}")

    def load_call(self, file, position):
        """The call that runs a CommonJS file unless it has started, and gives its `module.exports`."""
        return tree.Call(position, self.use(file.names["*load*"], position, called=True), [])

    def required_value(self, found, position, called=False):
        """The expression for an import from a CommonJS file."""
        value = self.use(found.binding, position)
        if found.name == "=" or found.name == "default" and found.interop == "node":
            return value
        if found.name == "*":
            return self.space_value(found, position)
        self.defined.add(found.name)
        part = tree.Property(position, value, found.name)
        if found.name == "default" and found.interop == "default":
            marked = tree.Chain(position, tree.Property(position, value, "__esModule", True))
            return tree.Conditional(position, marked, part, value)
        # The call of an import has no receiver.
        return tree.Sequence(position, [Constant(position, None), part]) if called else part

    def space_value(self, found, position):
        """The expression for the object with all exports of a File, or of the CommonJS file of a Required."""
        if isinstance(found, File):
            return tree.Call(position, self.use(found.space(SPACE), position, called=True), [])
        if found.interop == "none":
            return self.use(found.binding, position)
        name = SPACE if found.interop == "node" else STAR
        if found.binding is not None and (found.source, name) not in found.owner.stars_used:
            found.owner.stars_used.append((found.source, name))
        return tree.Call(position, self.use(found.source.space(name), position, called=True), [])

    def imported(self, binding):
        """The variable of another file that an import names."""
        specifier, export = binding.origin
        if self.file is None or specifier not in self.file.links:
            raise unsupported(binding.position, "import", f"an import of a value from '{specifier}'")
        found = self.file.follow(binding)
        if found is None or found is AMBIGUOUS:
            raise missing_export(binding.position, specifier, export)
        return found

    def namespace_member(self, node):
        """The variable that `space.name` stands for if `space` names all exports of a file, or None.

        It is `undefined` for a name that the file does not export, a Required for a CommonJS file, and a File
        for a name that stands for another namespace.
        """
        first, key = node.children[0], node.children[1]
        binding = self.scope.find(first.value) if first.kind == "identifier" else None
        if node.kind != "member" or binding is None or binding.kind != "import" or self.file is None:
            return None
        file = self.file.follow(binding)
        if isinstance(file, Required) and file.name == "*":
            return Required(file.binding, key.value, file.owner, file.source)
        if not isinstance(file, File):
            return None
        found = file.exported(key.value)
        if found is None or found is AMBIGUOUS:
            return UNDEFINED
        return found

    def use(self, binding, position, called=False, assigned=False):
        self.order += 1
        binding.last_use = self.order
        name = Name(position, binding)
        if binding.clause is not None and not self.inside_clause(binding.clause):
            raise unsupported(position, "switch-scope", "a variable of another clause of the 'switch'")
        if not called:
            binding.valued = True
        if binding.function is not self.function:
            binding.captured = True
            if not binding.ready or binding.outermost and self.file is not None and self.file.shared:
                binding.early = True
                binding.early_value = binding.early_value or not called
                if binding.kind in LEXICAL and binding not in self.defining:
                    binding.checked = name.early = True
        elif not binding.ready and binding.kind in LEXICAL:
            name.unready = True
        if assigned:
            if binding.kind == "class":
                raise unsupported(position, "class-assignment", "an assignment to a class")
            if binding.outermost and self.scope.outermost().names.get(binding.name) is not binding:
                raise unsupported(position, "import-assignment", "an assignment to an import")
            binding.assigned = True
            self.note_assignment(binding)
        return name

    def inside_clause(self, clause):
        scope = self.scope
        while scope is not None:
            if scope.clause is clause:
                return True
            scope = scope.parent
        return False

    def note_assignment(self, binding):
        if binding.function is self.function:
            for target in self.targets:
                target.assigned.add(binding)
