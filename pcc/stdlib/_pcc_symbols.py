"""The symbol tables of source that a compiled program compiles at run time.

``build`` finds the blocks of an ``ast`` tree and decides for each name of a
block whether it is a local variable, a cell that inner functions share, a
free variable of an outer one or a global. The rules and the errors are those
of CPython's ``symtable``.
"""

import _ast as ast
from _ast_parser import FUTURE_ANNOTATIONS, docstring

# The functions that count toward the recursion limit: one in every cycle of calls.
__pcc_recursion_counts__ = ("expression", "statement", "pattern", "analyze",)

# What a block does with a name.
GLOBAL = 1
LOCAL = 2
PARAMETER = 4
NONLOCAL = 8
USE = 16
FREE_IN_CLASS = 64
IMPORT = 128
ANNOTATED = 256
ITERATION = 512
TYPE_PARAMETER = 1024
COMPREHENSION_CELL = 2048
BOUND = LOCAL | PARAMETER | IMPORT | TYPE_PARAMETER

# Where a name lives.
LOCAL_NAME = 1
GLOBAL_NAME = 2         # by a global statement
UNBOUND_NAME = 3        # a global or builtin that no block binds
FREE_NAME = 4
CELL_NAME = 5

# Flags of compile() and of code objects.
TOP_LEVEL_AWAIT = 0x2000

_CLASS_CELLS = ("__class__", "__classdict__", "__conditional_annotations__")


class Block:
    """A module, function, class, comprehension or annotation block."""

    def __init__(self, kind, name, node, parent, private):
        # "module", "function", "class", "parameters" for type parameters,
        # "alias", "variable" for a type variable's bound, or "annotation".
        self.kind = kind
        self.name = name
        self.node = node
        self.place = node               # the statement or expression that has the line
        self.parent = parent
        self.private = private          # the class that mangles names here
        self.mangled_names = None       # if only some are mangled
        self.symbols = {}
        self.names = {}                 # the result: name -> *_NAME
        self.parameters = []
        self.children = []
        self.directives = {}            # global and nonlocal names -> node
        self.comprehension = ""         # "list", "set", "dict" or "generator"
        self.inlined = False
        self.sees_class = False
        self.generator = False
        self.coroutine = False
        self.varargs = False
        self.varkeywords = False
        self.nested = False
        self.has_docstring = False
        self.needs_class_cell = False
        self.needs_class_dict = False
        self.conditional_annotations = False
        self.has_annotations = False
        self.annotations = None         # the block of a class's or module's
        self.in_condition = False
        self.in_try = False
        self.in_unevaluated = False
        self.binds_iteration = False
        self.in_iterable = 0
        self.where = ""

    def is_function(self):
        return self.kind != "module" and self.kind != "class"

    def mangle(self, name):
        if self.private is None or name[:2] != "__" or (
                self.mangled_names is not None and name not in self.mangled_names):
            return name
        return mangled(self.private, name)


def mangled(private, name):
    """``name`` in the body of the class ``private`` (Language Reference 6.2.1)."""
    if private is None or name[:2] != "__" or name[-2:] == "__" or "." in name:
        return name
    private = private.lstrip("_")
    return "_" + private + name if private else name


class _Builder:
    def __init__(self, fail, warn, flags, last_future, optimize):
        self.fail = fail
        self.warn = warn
        self.flags = flags
        self.last_future = last_future
        self.optimize = optimize
        self.block = None
        self.top = None
        self.blocks = {}                # by the identity of their nodes
        self.in_finally = False
        self.in_loop = False

    # -- blocks ------------------------------------------------------------------

    def make(self, kind, name, node, private, key=None):
        block = Block(kind, name, node, self.block, private)
        parent = self.block
        if parent is not None:
            block.nested = parent.nested or parent.is_function()
        self.blocks[id(node) if key is None else key] = block
        return block

    def enter(self, block, is_child=True):
        parent = self.block
        if parent is not None:
            block.in_iterable = parent.in_iterable
            if block.kind != "class" and block.mangled_names is None:
                block.mangled_names = parent.mangled_names
            if is_child and not (block.kind == "annotation" and self.flags & FUTURE_ANNOTATIONS):
                parent.children.append(block)
        self.block = block
        return parent

    def define(self, name, flag, node, block=None):
        """Record ``flag`` for a name, in ``block`` if it is another one."""
        current = self.block
        name = current.mangle(name)
        if block is None:
            block = current
        value = block.symbols.get(name, 0)
        if flag & value & PARAMETER:
            self.fail("duplicate parameter '" + name + "' in function definition", node)
        if flag & value & TYPE_PARAMETER:
            self.fail("duplicate type parameter '" + name + "'", node)
        value |= flag
        if block.binds_iteration:
            if value & (GLOBAL | NONLOCAL):
                self.fail("comprehension inner loop cannot rebind assignment expression target '"
                          + name + "'", node)
            value |= ITERATION
        block.symbols[name] = value
        if flag & PARAMETER:
            block.parameters.append(name)
        elif flag & GLOBAL:
            symbols = self.top.symbols
            symbols[name] = symbols.get(name, 0) | GLOBAL

    def bind(self, name, node, flag=LOCAL):
        if name == "__debug__":
            self.fail("cannot assign to __debug__", node)
        self.define(name, flag, node)

    # -- statements --------------------------------------------------------------

    def statements(self, body):
        for node in body:
            self.statement(node)

    def conditional(self, *bodies):
        block = self.block
        outer = block.in_condition
        block.in_condition = True
        for body in bodies:
            self.statements(body)
        block.in_condition = outer

    def if_statement(self, node):
        """An If with all of its ``elif`` clauses."""
        block = self.block
        outer = block.in_condition
        while True:
            self.expression(node.test)
            block.in_condition = True
            self.statements(node.body)
            if len(node.orelse) != 1 or type(node.orelse[0]) is not ast.If:
                break
            node = node.orelse[0]
        self.statements(node.orelse)
        block.in_condition = outer

    def loop(self, node):
        outer = self.in_loop
        self.in_loop = True
        self.conditional(node.body)
        self.in_loop = outer
        self.conditional(node.orelse)

    def statement(self, node):
        kind = type(node)
        if kind is ast.Expr:
            self.expression(node.value)
        elif kind is ast.Assign:
            self.expressions(node.targets)
            self.expression(node.value)
        elif kind is ast.If:
            self.if_statement(node)
        elif kind is ast.While:
            self.expression(node.test)
            self.loop(node)
        elif kind is ast.For or kind is ast.AsyncFor:
            if kind is ast.AsyncFor:
                self.needs_coroutine("'async for' outside async function", node)
            self.expression(node.target)
            self.expression(node.iter)
            self.loop(node)
        elif kind is ast.Return:
            if self.in_finally:
                self.warn("'return' in a 'finally' block", node)
            self.expression(node.value)
        elif kind is ast.FunctionDef or kind is ast.AsyncFunctionDef:
            self.function(node, kind is ast.AsyncFunctionDef)
        elif kind is ast.ClassDef:
            self.class_definition(node)
        elif kind is ast.AugAssign:
            self.expression(node.target)
            self.expression(node.value)
        elif kind is ast.AnnAssign:
            self.annotated(node)
        elif kind is ast.With or kind is ast.AsyncWith:
            if kind is ast.AsyncWith:
                self.needs_coroutine("'async with' outside async function", node)
            block = self.block
            outer = block.in_condition
            block.in_condition = True
            for item in node.items:
                self.expression(item.context_expr)
                self.expression(item.optional_vars)
            self.statements(node.body)
            block.in_condition = outer
        elif kind is ast.Try or kind is ast.TryStar:
            self.try_statement(node)
        elif kind is ast.Raise:
            self.expression(node.exc)
            self.expression(node.cause)
        elif kind is ast.Assert:
            self.expression(node.test)
            self.expression(node.msg)
        elif kind is ast.Import or kind is ast.ImportFrom:
            self.imports(node, kind is ast.ImportFrom)
        elif kind is ast.Global or kind is ast.Nonlocal:
            self.declaration(node, kind is ast.Global)
        elif kind is ast.Delete:
            self.expressions(node.targets)
        elif kind is ast.Match:
            self.expression(node.subject)
            block = self.block
            outer = block.in_condition
            block.in_condition = True
            for case in node.cases:
                self.pattern(case.pattern)
                self.expression(case.guard)
                self.statements(case.body)
            block.in_condition = outer
        elif kind is ast.TypeAlias:
            self.type_alias(node)
        elif kind is ast.Break or kind is ast.Continue:
            if self.in_finally and not self.in_loop:
                self.warn("'" + ("break" if kind is ast.Break else "continue")
                          + "' in a 'finally' block", node)

    def needs_coroutine(self, message, node):
        block = self.block
        if block.kind == "module" and self.flags & TOP_LEVEL_AWAIT:
            block.coroutine = True
        elif not self.in_coroutine():
            self.fail(message, node)

    def in_coroutine(self):
        return self.block.coroutine and self.block.kind == "function" and not self.block.comprehension

    def try_statement(self, node):
        block = self.block
        condition, tried = block.in_condition, block.in_try
        block.in_condition = block.in_try = True
        self.statements(node.body)
        for handler in node.handlers:
            self.expression(handler.type)
            if handler.name is not None:
                self.bind(handler.name, handler)
            self.statements(handler.body)
        self.statements(node.orelse)
        in_finally, in_loop = self.in_finally, self.in_loop
        self.in_finally, self.in_loop = True, False
        self.statements(node.finalbody)
        self.in_finally, self.in_loop = in_finally, in_loop
        block.in_condition, block.in_try = condition, tried

    def annotated(self, node):
        block = self.block
        block.has_annotations = True
        target = node.target
        if type(target) is ast.Name:
            known = block.symbols.get(block.mangle(target.id), 0)
            if known & (GLOBAL | NONLOCAL) and block is not self.top and node.simple:
                self.fail("annotated name '" + target.id + "' can't be "
                          + ("global" if known & GLOBAL else "nonlocal"), node)
            if node.simple:
                self.bind(target.id, target, ANNOTATED | LOCAL)
            elif node.value is not None:
                self.bind(target.id, target)
        else:
            self.expression(target)
        self.annotation(node.annotation)
        self.expression(node.value)

    def annotation(self, node):
        """Visit an annotation of a variable in the block of all of them."""
        block = self.block
        unevaluated = block.is_function()
        if (block.kind == "module" or (block.kind == "class" and block.in_condition)) and (
                not block.conditional_annotations):
            block.conditional_annotations = True
            self.define("__conditional_annotations__", USE, node)
        inner = block.annotations
        if inner is None:
            inner = self.make("annotation", "__annotate__", block, block.private, ("annotations", id(block)))
            inner.place = node
            self.enter(inner)
            self.format_parameter(node)
            block.annotations = inner
            if block.kind == "class" and not self.flags & FUTURE_ANNOTATIONS:
                inner.sees_class = True
                block.needs_class_dict = True
                self.define("__classdict__", USE, node)
        else:
            self.enter(inner, False)
        inner.in_unevaluated = unevaluated
        self.expression(node)
        inner.in_unevaluated = False
        self.block = block

    def format_parameter(self, node):
        self.define(".format", PARAMETER, node)
        self.define(".format", USE, node)

    def imports(self, node, is_from):
        block = self.block
        if node.is_lazy:
            what = "from ... import" if is_from else "import"
            if block.in_try:
                self.fail("lazy " + what + " not allowed inside try/except blocks", node)
            if block.kind == "function":
                self.fail("lazy " + what + " not allowed inside functions", node)
            if block.kind == "class":
                self.fail("lazy " + what + " not allowed inside classes", node)
            if is_from and any(alias.name == "*" for alias in node.names):
                self.fail("lazy from ... import * is not allowed", node)
        for alias in node.names:
            if alias.name == "*":
                if block.kind != "module":
                    self.fail("import * only allowed at module level", alias)
            else:
                self.bind((alias.asname or alias.name).partition(".")[0], alias, IMPORT)
        if is_from and node.module == "__future__" and not node.level:
            last = self.last_future
            if last is None or node.lineno > last.lineno or (
                    node.lineno == last.end_lineno and node.col_offset > last.end_col_offset):
                self.fail("from __future__ imports must occur at the beginning of the file", node)

    def declaration(self, node, is_global):
        block = self.block
        what = "global" if is_global else "nonlocal"
        for name in node.names:
            known = block.symbols.get(block.mangle(name), 0)
            if known & (PARAMETER | LOCAL | USE | ANNOTATED):
                if known & PARAMETER:
                    message = "name '" + name + "' is parameter and " + what
                elif known & USE:
                    message = "name '" + name + "' is used prior to " + what + " declaration"
                elif known & ANNOTATED:
                    message = "annotated name '" + name + "' can't be " + what
                else:
                    message = "name '" + name + "' is assigned to before " + what + " declaration"
                self.fail(message, node)
            self.bind(name, node, GLOBAL if is_global else NONLOCAL)
            block.directives.setdefault(block.mangle(name), node)

    # -- functions, classes, types -----------------------------------------------

    def function(self, node, is_async):
        arguments = node.args
        self.bind(node.name, node)
        self.expressions(arguments.defaults)
        self.expressions(arguments.kw_defaults)
        self.expressions(node.decorator_list)
        outer = self.block
        if node.type_params:
            self.type_parameters(node, outer)
            self.define(".defaults", PARAMETER, node)
            if any(value is not None for value in arguments.kw_defaults):
                self.define(".kwdefaults", PARAMETER, node)
            for parameter in node.type_params:
                self.type_parameter(parameter)
        block = self.make("function", node.name, node, self.block.private)
        block.has_docstring = self.optimize < 2 and docstring(node.body) is not None
        self.function_annotations(node, block)
        around = self.enter(block)
        block.coroutine = is_async
        self.parameters(arguments)
        in_finally, in_loop = self.in_finally, self.in_loop
        self.in_finally = self.in_loop = False
        self.statements(node.body)
        self.in_finally, self.in_loop = in_finally, in_loop
        self.block = around
        self.block = outer

    def function_annotations(self, node, function):
        outer = self.block
        inner = self.make("annotation", "__annotate__", node.args, outer.private)
        inner.place = node
        self.enter(inner)
        self.format_parameter(node)
        inner.where = function.name
        if outer.sees_class or outer.kind == "class":
            inner.sees_class = True
            self.define("__classdict__", USE, node)
        for argument in _arguments(node.args):
            if argument.annotation is not None:
                inner.has_annotations = True
                self.expression(argument.annotation)
        if node.returns is not None:
            inner.has_annotations = True
            self.expression(node.returns)
        self.block = outer

    def parameters(self, arguments):
        for argument in arguments.posonlyargs + arguments.args + arguments.kwonlyargs:
            self.bind(argument.arg, argument, PARAMETER)
        if arguments.vararg is not None:
            self.bind(arguments.vararg.arg, arguments.vararg, PARAMETER)
            self.block.varargs = True
        if arguments.kwarg is not None:
            self.bind(arguments.kwarg.arg, arguments.kwarg, PARAMETER)
            self.block.varkeywords = True

    def class_definition(self, node):
        self.bind(node.name, node)
        self.expressions(node.decorator_list)
        outer = self.block
        if node.type_params:
            self.type_parameters(node, outer)
            block = self.block
            block.private = node.name
            block.mangled_names = set()
            for name in (".type_params", ".generic_base"):
                self.define(name, LOCAL | USE, node)
            for parameter in node.type_params:
                self.type_parameter(parameter)
        self.expressions(node.bases)
        self.keywords(node.keywords)
        block = self.make("class", node.name, node, node.name)
        around = self.enter(block)
        if node.type_params:
            self.define("__type_params__", LOCAL, node)
            self.define(".type_params", USE, node)
        block.has_docstring = self.optimize < 2 and docstring(node.body) is not None
        self.statements(node.body)
        self.block = around
        self.block = outer

    def type_parameters(self, node, outer):
        """Enter the block that holds the type parameters of ``node``."""
        name = node.name.id if type(node) is ast.TypeAlias else node.name
        block = self.make("parameters", name, node, outer.private, ("parameters", id(node)))
        self.enter(block)
        if outer.kind == "class":
            block.sees_class = True
            self.define("__classdict__", USE, node)

    def type_parameter(self, node):
        name = node.name
        block = self.block
        if name == "__debug__":
            self.fail("cannot assign to __debug__", node)
        if block.mangled_names is not None:
            block.mangled_names.add(name)
        self.define(name, TYPE_PARAMETER | LOCAL, node)
        kind = type(node).__name__
        bound = getattr(node, "bound", None)
        if name == "__classdict__":
            self.fail("reserved name '__classdict__' cannot be used for type parameter", node)
        if bound is not None:
            self.type_expression(bound, name, ("bound", id(node)), "a TypeVar constraint"
                                 if type(bound) is ast.Tuple else "a TypeVar bound")
        if node.default_value is not None:
            self.type_expression(node.default_value, name, ("default", id(node)), "a " + kind + " default")

    def type_expression(self, node, name, key, where, kind="variable"):
        outer = self.block
        block = self.make(kind, name, node, outer.private, key)
        self.enter(block)
        self.format_parameter(node)
        block.where = where
        block.sees_class = outer.sees_class or outer.kind == "class"
        if block.sees_class:
            self.define("__classdict__", USE, node)
        self.expression(node)
        self.block = outer

    def type_alias(self, node):
        self.expression(node.name)
        outer = self.block
        if node.type_params:
            self.type_parameters(node, outer)
            for parameter in node.type_params:
                self.type_parameter(parameter)
        self.type_expression(node.value, node.name.id, ("alias", id(node)), "", "alias")
        self.block = outer

    # -- expressions -------------------------------------------------------------

    def expressions(self, nodes):
        for node in nodes:
            if node is not None:
                self.expression(node)

    def expression(self, node):
        if node is None:
            return
        kind = type(node)
        if kind is ast.Name:
            block = self.block
            if block.in_unevaluated:
                return
            name = node.id
            if type(node.ctx) is ast.Load:
                self.define(name, USE, node)
                if name == "super" and block.is_function():
                    self.define("__class__", USE, node)
            elif type(node.ctx) is ast.Del and name == "__debug__":
                self.fail("cannot delete __debug__", node)
            else:
                self.bind(name, node)
        elif kind is ast.Constant:
            pass
        elif kind is ast.Attribute:
            if node.attr == "__debug__" and type(node.ctx) is not ast.Load:
                self.fail("cannot assign to __debug__" if type(node.ctx) is ast.Store
                          else "cannot delete __debug__", node)
            self.expression(node.value)
        elif kind is ast.Call:
            self.expression(node.func)
            self.expressions(node.args)
            self.keywords(node.keywords)
        elif kind is ast.BinOp:
            operands = []
            while type(node) is ast.BinOp:
                operands.append(node.right)
                node = node.left
            self.expression(node)
            while operands:
                self.expression(operands.pop())
        elif kind is ast.Compare:
            self.expression(node.left)
            self.expressions(node.comparators)
        elif kind is ast.Subscript:
            self.expression(node.value)
            self.expression(node.slice)
        elif kind is ast.Tuple or kind is ast.List or kind is ast.Set:
            self.expressions(node.elts)
        elif kind is ast.BoolOp or kind is ast.JoinedStr or kind is ast.TemplateStr:
            self.expressions(node.values)
        elif kind is ast.UnaryOp:
            while type(node) is ast.UnaryOp:
                node = node.operand
            self.expression(node)
        elif kind is ast.Dict:
            self.expressions(node.keys)
            self.expressions(node.values)
        elif kind is ast.IfExp:
            while type(node) is ast.IfExp:
                self.expression(node.test)
                self.expression(node.body)
                node = node.orelse
            self.expression(node)
        elif kind is ast.Starred:
            self.expression(node.value)
        elif kind is ast.FormattedValue or kind is ast.Interpolation:
            self.expression(node.value)
            self.expression(node.format_spec)
        elif kind is ast.Slice:
            self.expression(node.lower)
            self.expression(node.upper)
            self.expression(node.step)
        elif kind is ast.Lambda:
            arguments = node.args
            self.expressions(arguments.defaults)
            self.expressions(arguments.kw_defaults)
            outer = self.enter(self.make("function", "<lambda>", node, self.block.private))
            self.parameters(arguments)
            self.expression(node.body)
            self.block = outer
        elif kind is ast.ListComp:
            self.comprehended(node, "list", node.elt, None)
        elif kind is ast.SetComp:
            self.comprehended(node, "set", node.elt, None)
        elif kind is ast.DictComp:
            self.comprehended(node, "dict", node.key, node.value)
        elif kind is ast.GeneratorExp:
            self.comprehended(node, "generator", node.elt, None)
        elif kind is ast.NamedExpr:
            self.named(node)
        elif kind is ast.Yield or kind is ast.YieldFrom:
            self.refuse("yield expression", node)
            self.expression(node.value)
            block = self.block
            block.generator = True
            if block.comprehension:
                what = {"list": "list comprehension", "set": "set comprehension",
                        "dict": "dict comprehension", "generator": "generator expression"}
                self.fail("'yield' inside " + what[block.comprehension], node)
        elif kind is ast.Await:
            self.refuse("await expression", node)
            block = self.block
            if not (block.kind == "module" and self.flags & TOP_LEVEL_AWAIT):
                if not block.is_function():
                    self.fail("'await' outside function", node)
                if not block.comprehension and not self.in_coroutine():
                    self.fail("'await' outside async function", node)
            self.expression(node.value)
            block.coroutine = True

    def keywords(self, keywords):
        for keyword in keywords:
            if keyword.arg == "__debug__":
                self.fail("cannot assign to __debug__", keyword)
        for keyword in keywords:
            self.expression(keyword.value)

    def refuse(self, what, node):
        """Fail in an annotation or a type parameter."""
        block = self.block
        if block.kind == "annotation":
            self.fail(what + " cannot be used within an annotation", node)
        if block.kind == "variable":
            self.fail(what + " cannot be used within " + block.where, node)
        if block.kind == "alias":
            self.fail(what + " cannot be used within a type alias", node)
        if block.kind == "parameters":
            self.fail(what + " cannot be used within the definition of a generic", node)

    def comprehended(self, node, kind, element, value):
        first = node.generators[0]
        outer = self.block
        outer.in_iterable += 1
        self.expression(first.iter)
        outer.in_iterable -= 1
        names = {"list": "<listcomp>", "set": "<setcomp>", "dict": "<dictcomp>", "generator": "<genexpr>"}
        block = self.make("function", names[kind], node, outer.private)
        self.enter(block)
        block.comprehension = kind
        if first.is_async:
            block.coroutine = True
        self.define(".0", PARAMETER, node)
        self.iteration(first.target)
        self.expressions(first.ifs)
        for generator in node.generators[1:]:
            self.iteration(generator.target)
            block.in_iterable += 1
            self.expression(generator.iter)
            block.in_iterable -= 1
            self.expressions(generator.ifs)
            if generator.is_async:
                block.coroutine = True
        self.expression(value)
        self.expression(element)
        block.generator = kind == "generator"
        self.block = outer
        if block.coroutine and kind != "generator":
            if not self.in_coroutine() and not outer.comprehension and not (
                    outer.kind == "module" and self.flags & TOP_LEVEL_AWAIT):
                self.fail("asynchronous comprehension outside of an asynchronous function", node)
            outer.coroutine = True

    def iteration(self, target):
        block = self.block
        block.binds_iteration = True
        self.expression(target)
        block.binds_iteration = False

    def named(self, node):
        self.refuse("named expression", node)
        block = self.block
        if block.in_iterable:
            self.fail("assignment expression cannot be used in a comprehension iterable expression", node)
        if block.comprehension:
            self.extend_named(node.target)
        self.expression(node.value)
        self.expression(node.target)

    def extend_named(self, target):
        """Bind the target of a := in a comprehension in the block around."""
        name = target.id
        block = self.block
        while True:
            known = block.symbols.get(self.block.mangle(name), 0)
            if block.comprehension:
                if known & ITERATION and known & LOCAL:
                    self.fail("assignment expression cannot rebind comprehension iteration variable '"
                              + name + "'", target)
                block = block.parent
                continue
            if name == "__debug__":
                self.fail("cannot assign to __debug__", target)
            if block.kind == "function":
                self.define(name, GLOBAL if known & GLOBAL else NONLOCAL, target)
                self.block.directives.setdefault(self.block.mangle(name), target)
                self.define(name, LOCAL, target, block)
                return
            if block.kind == "module":
                self.define(name, GLOBAL, target)
                self.block.directives.setdefault(self.block.mangle(name), target)
                self.define(name, GLOBAL, target, block)
                return
            where = {"class": "in a class body", "parameters": "within the definition of a generic",
                     "alias": "in a type alias", "variable": "in a TypeVar bound"}
            self.fail("assignment expression within a comprehension cannot be used "
                      + where.get(block.kind, "within an annotation"), target)

    # -- patterns ----------------------------------------------------------------

    def pattern(self, node):
        kind = type(node)
        if kind is ast.MatchValue:
            self.expression(node.value)
        elif kind is ast.MatchSequence or kind is ast.MatchOr:
            for item in node.patterns:
                self.pattern(item)
        elif kind is ast.MatchStar:
            if node.name is not None:
                self.bind(node.name, node)
        elif kind is ast.MatchMapping:
            self.expressions(node.keys)
            for item in node.patterns:
                self.pattern(item)
            if node.rest is not None:
                self.bind(node.rest, node)
        elif kind is ast.MatchClass:
            self.expression(node.cls)
            for item in node.patterns:
                self.pattern(item)
            for index in range(len(node.kwd_attrs)):
                if node.kwd_attrs[index] == "__debug__":
                    self.fail("cannot assign to __debug__", node.kwd_patterns[index])
            for item in node.kwd_patterns:
                self.pattern(item)
        elif kind is ast.MatchAs:
            if node.pattern is not None:
                self.pattern(node.pattern)
            if node.name is not None:
                self.bind(node.name, node)

    # -- where the names live ----------------------------------------------------

    def analyze(self, block, bound, declared, type_names, around):
        """Fill ``block.names``. ``bound`` are the names that the functions
        around bind, None for a module, ``declared`` those that a global
        statement around names. Returns the names that the block or an inner
        one takes from a function around."""
        names = block.names
        local = set()
        free = set()
        is_class = block.kind == "class"
        for name in block.symbols:
            flags = block.symbols[name]
            if flags & GLOBAL:
                if flags & NONLOCAL:
                    self.fail("name '" + name + "' is nonlocal and global", block.directives[name])
                names[name] = GLOBAL_NAME
                declared.add(name)
                if bound is not None:
                    bound.discard(name)
            elif flags & NONLOCAL:
                if bound is None:
                    self.fail("nonlocal declaration not allowed at module level", block.directives[name])
                if name not in bound:
                    self.fail("no binding for nonlocal '" + name + "' found", block.directives[name])
                if name in type_names:
                    self.fail("nonlocal binding not allowed for type parameter '" + name + "'",
                              block.directives[name])
                names[name] = FREE_NAME
                free.add(name)
            elif flags & BOUND:
                names[name] = LOCAL_NAME
                local.add(name)
                declared.discard(name)
                if flags & TYPE_PARAMETER:
                    type_names.add(name)
                else:
                    type_names.discard(name)
            else:
                names[name] = self.resolved(name, bound, around)
                if names[name] == FREE_NAME:
                    free.add(name)
        # A leaf has no children that can capture locals, request
        # cells or contribute inlined names. Its own directives above
        # still have to be validated and resolved.
        if not block.children and not is_class:
            return free
        inner_bound = set(bound or ()) if is_class else set()
        inner_declared = set(declared) if is_class else None
        if is_class:
            inner_bound.update(_CLASS_CELLS)
        else:
            if block.is_function():
                inner_bound |= local
            if bound is not None:
                inner_bound |= bound
            inner_declared = declared
        inlined_cells = set()
        inner_free = set()
        children = []
        for child in block.children:
            class_block = None
            if child.sees_class:
                class_block = block if is_class else around
            child_free = self.analyze(
                child, set(inner_bound), set(inner_declared), set(type_names), class_block)
            if child.comprehension and not child.generator and not block.sees_class:
                self.inline(block, child, child_free, inlined_cells)
                child.inlined = True
                children.extend(child.children)
            else:
                children.append(child)
            inner_free |= child_free
        block.children = children
        if is_class:
            block.needs_class_cell = "__class__" in inner_free
            if "__classdict__" in inner_free:
                block.needs_class_dict = True
            if "__conditional_annotations__" in inner_free:
                block.conditional_annotations = True
            inner_free.difference_update(_CLASS_CELLS)
        elif block.is_function():
            for name in names:
                if names[name] == LOCAL_NAME and (name in inner_free or name in inlined_cells):
                    names[name] = CELL_NAME
                    inner_free.discard(name)
        for name in inlined_cells:
            block.symbols[name] |= COMPREHENSION_CELL
        for name in inner_free:
            if name in names:
                if is_class or block.sees_class:
                    block.symbols[name] |= FREE_IN_CLASS
            elif bound is None or name in bound:
                block.symbols[name] = 0
                names[name] = FREE_NAME
        return free | inner_free

    def resolved(self, name, bound, around):
        if around is not None and name != "__classdict__":
            flags = around.symbols.get(name, 0)
            if flags & GLOBAL:
                return GLOBAL_NAME
            if flags & BOUND and not flags & NONLOCAL:
                return UNBOUND_NAME
        if bound is not None and name in bound:
            return FREE_NAME
        return UNBOUND_NAME

    def inline(self, block, child, child_free, inlined_cells):
        """Let the names of a comprehension join those of ``block``, whose
        code runs it."""
        is_class = block.kind == "class"
        for name in list(child.symbols):
            flags = child.symbols[name]
            if flags & PARAMETER:
                continue
            where = child.names[name]
            if where == CELL_NAME or flags & COMPREHENSION_CELL:
                inlined_cells.add(name)
            if where == FREE_NAME and is_class and name in _CLASS_CELLS:
                where = child.names[name] = UNBOUND_NAME
                if not _free_inside(child, name):
                    child_free.discard(name)
            if name not in block.symbols:
                block.symbols[name] = flags
                block.names[name] = where
            elif not is_class:
                if where == FREE_NAME and flags & USE:
                    block.symbols[name] |= USE
                if block.symbols[name] & BOUND and not _free_inside(child, name):
                    child_free.discard(name)


def _free_inside(block, name):
    for child in block.children:
        if child.names.get(name) == FREE_NAME:
            return True
    return False


def _arguments(arguments):
    """The parameters in the order in which annotations are visited."""
    found = arguments.posonlyargs + arguments.args
    if arguments.vararg is not None:
        found.append(arguments.vararg)
    if arguments.kwarg is not None:
        found.append(arguments.kwarg)
    return found + arguments.kwonlyargs


def build(tree, fail, warn, flags, last_future, optimize):
    """The blocks of ``tree`` by the identity of their nodes."""
    builder = _Builder(fail, warn, flags, last_future, optimize)
    top = builder.make("module", "<module>", tree, None)
    builder.top = top
    builder.enter(top)
    if type(tree) is ast.Expression:
        builder.expression(tree.body)
    else:
        top.has_docstring = type(tree) is ast.Module and optimize < 2 and docstring(tree.body) is not None
        builder.statements(tree.body)
    builder.analyze(top, None, set(), set(), None)
    return builder.blocks
