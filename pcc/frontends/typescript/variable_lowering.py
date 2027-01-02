"""Terms, conditions and variables of the functional layer, on which the lowering of expressions builds."""
from pcc.ir.functional import Call, Field, Global, If, Int, Jump, Make, Special, Var

from . import tree
from .blocks import (
    CELL, FALSE, KEY, NOTHING, PRIVATE, TRUE, UNREADY, Block, Branch, Value, is_atom, negated, primitive, text_of,
)


class VariableLowering:

    # Helpers.

    def fresh(self, name):
        self.serial += 1
        return name + "." + str(self.serial)

    def let(self, term, kind=None, name="t"):
        """Evaluate a term here."""
        name = self.fresh(name)
        self.block.let(name, term)
        return Value(Var(name), kind)

    def do(self, term):
        self.block.let("_", term)

    def runtime(self, name, *arguments):
        """A call of a routine of the runtime."""
        self.program.need(name)
        return Call(Global(name), arguments)

    def plain(self, value):
        """The value as the program can keep it."""
        if value.kind == "condition":
            if isinstance(value.term, Int):
                return Value(TRUE if value.term.value else FALSE, "boolean")
            return Value(If(value.term, TRUE, FALSE), "boolean")
        return value

    def atom(self, value):
        """The value in a form that can be used more than once."""
        value = self.plain(value)
        return value if is_atom(value.term) else self.let(value.term, value.kind)

    def term(self, node):
        """An expression for one use."""
        return self.plain(self.expression(node)).term

    def atoms(self, nodes):
        return [self.atom(self.expression(node)).term for node in nodes]

    def not_ready(self, name):
        """The error of a variable that is used before its declaration."""
        return self.runtime("reference_error", text_of(f"Cannot access '{name}' before initialization"))

    def key(self, name):
        """The constant or integer that stands for the name of a property."""
        if name.isascii() and name.isdigit() and str(int(name)) == name and int(name) < 2 ** 32 - 1:
            return Int(int(name))
        return Special(KEY, self.program.key(name))

    def private(self, name):
        """The constant that stands for a private name."""
        self.program.privates[name.serial] = name.name
        return Special(PRIVATE, name.serial)

    # Conditions.

    def truth(self, value):
        """The integer 0 or 1 for a value in a condition."""
        term = value.term
        if value.kind == "condition":
            return term
        if value.kind == "boolean":
            return primitive("same_word", term, TRUE)
        if value.kind == "integer":
            return primitive("not_equal", term, Int(0))
        if value.kind == "undefined":
            return Int(0)
        return self.runtime("truthy", term)

    def test(self, node):
        """An expression as the test of a condition."""
        if isinstance(node, tree.Unary) and node.operator == "!":
            return negated(self.test(node.operand))
        if isinstance(node, tree.Logical) and node.operator != "??":
            first = self.test(node.left)

            def rest():
                return Value(self.test(node.right), "condition")

            def end():
                return Value(Int(1 if node.operator == "||" else 0), "condition")

            both = (rest, end) if node.operator == "&&" else (end, rest)
            return self.select(first, *both).term
        return self.truth(self.expression(node))

    def branch(self, run):
        saved = self.block, self.names
        self.block, self.names = Block(), dict(self.names)
        value = run()
        found = Branch(self.block, value, self.names)
        self.block, self.names = saved
        return found

    def changed(self, *branches):
        """The variables that have a new value in one of the branches."""
        return [binding for binding, value in self.names.items()
                if any(branch.names.get(binding) is not value for branch in branches)]

    def select(self, test, yes, no):
        """The value of one of two branches of an expression."""
        first, second = self.branch(yes), self.branch(no)
        kind = first.value.kind if first.value.kind == second.value.kind else None
        if kind is None:
            first.value, second.value = self.plain(first.value), self.plain(second.value)
        changed = self.changed(first, second)
        leaves = first.block.leaves or second.block.leaves
        if not changed and not leaves:
            term = If(test, first.block.close(first.value.term), second.block.close(second.value.term))
            if kind == "condition" and not first.block.steps and not second.block.steps:
                return Value(term, kind)
            return self.let(term, kind)
        name, result = self.fresh("join"), self.fresh("t")
        ends = [branch.block.close(Jump(name, (branch.value.term, *self.current(changed, branch.names))))
                for branch in (first, second)]
        self.block.leaves = self.block.leaves or leaves
        self.enter_join(name, changed, If(test, *ends), (result,))
        return Value(Var(result), kind)

    def current(self, bindings, names=None):
        """The terms of variables. One that is no longer in use can have any value."""
        names = self.names if names is None else names
        return [names.get(binding, NOTHING).term for binding in bindings]

    def enter_join(self, name, changed, term, results=()):
        """Go on where the jumps in `term` come together, with new names for the changed variables."""
        parameters = [self.fresh(binding.name) for binding in changed]
        self.block.steps.append(("join", name, (*results, *parameters), term))
        self.rename(changed, parameters)

    def rename(self, bindings, names):
        for binding, name in zip(bindings, names):
            self.names[binding] = Value(Var(name))

    # Variables.

    def storage(self, binding):
        """Where a variable lives: `value` or `cell`, and with `global` at the top of the module."""
        if binding in self.celled:
            return "cell"
        if binding.outermost:
            cell = binding.assigned or binding.checked or binding.pattern
            return "global cell" if cell else "global value"
        if self.is_known(binding):
            return "cell" if binding.early_value else "value"
        return "cell" if binding.captured and (binding.assigned or binding.early) else "value"

    def is_known(self, binding):
        """Whether the variable always names one function, whose code can be called directly."""
        return binding.code is not None and not binding.assigned and (binding.outermost or not binding.checked)

    def cell_of(self, binding):
        return Global(self.program.global_name(binding)) if binding.outermost else self.names[binding].term

    def read(self, node):
        binding = node.binding
        if node.unready:
            self.do(self.not_ready(binding.name))
            return NOTHING
        storage = self.storage(binding)
        if storage == "global value":
            return Value(Global(self.program.global_name(binding)))
        if storage == "value":
            return self.names[binding]
        value = self.let(Field(self.cell_of(binding), 0), None, binding.name)
        if node.early:
            self.check_ready(binding, value)
        return value

    def check_ready(self, binding, value):
        self.do(If(primitive("same_word", value.term, UNREADY), self.not_ready(binding.name), Int(0)))

    def write(self, node, value):
        """Assign to a variable that is already initialized."""
        binding = node.binding
        if node.unready:
            self.read(node)
        elif binding.kind in ("const", "enum") or binding.kind == "function" and binding.code is not None \
                and binding.code.own is binding:
            self.do(self.runtime("type_error", text_of("Assignment to constant variable.")))
        else:
            if node.early:
                self.check_ready(binding, self.let(Field(self.cell_of(binding), 0)))
            self.store(binding, value)

    def store(self, binding, value):
        if self.storage(binding) == "value":
            self.names[binding] = self.atom(value)
        else:
            self.do(primitive("assign_field", self.cell_of(binding), Int(0), self.plain(value).term))

    def start(self, binding, value):
        """Give a new variable of a block or function its first value."""
        if self.storage(binding) != "cell":
            self.store(binding, value)
        elif binding in self.names:
            self.store(binding, value)  # Made early, for a function that is older than the value.
        else:
            self.names[binding] = self.let(Make(CELL, (self.plain(value).term,)), None, binding.name)
