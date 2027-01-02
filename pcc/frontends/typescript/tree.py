"""The program without its types, with every name bound to its declaration.

`resolution` makes these nodes from the syntax tree and `lowering` reads them.
Each node keeps the position of its source for diagnostics.
"""
from dataclasses import dataclass, field


@dataclass(eq=False)
class Binding:
    """One declared variable, function, class or parameter."""
    name: str
    kind: str  # var, let, const, function, class, parameter, import or enum
    position: object
    function: object  # The Function that declares it, or None at the top of the module.
    clause: object = None  # The switch clause that declares it.
    ready: bool = False  # The walk has passed its initialization.
    assigned: bool = False  # Assigned anywhere but in its declaration.
    captured: bool = False  # Used by an inner function.
    early: bool = False  # A function made before the initialization uses the variable.
    early_value: bool = False  # The same, other than as the callee of a call.
    checked: bool = False  # Such a function can run too soon, so its reads need a check.
    pattern: bool = False  # Declared together with others by a pattern.
    valued: bool = False  # Used other than as the callee of a call.
    code: object = None  # The Function that it always names, if there is one.
    last_use: int = 0  # The place of its last use in the order of the walk.
    outermost: bool = False  # Declared at the top level of the module.
    origin: tuple = ()  # Of an import: the name of the file, and the name of its export or "*".


@dataclass(eq=False)
class Expression:
    position: object


@dataclass(eq=False)
class Constant(Expression):
    """A number, a str, a bool, None for `null` or `UNDEFINED`."""
    value: object


class Undefined:
    pass


UNDEFINED = Undefined()


@dataclass(eq=False)
class Name(Expression):
    binding: Binding
    unready: bool = False  # The variable is certainly not initialized yet.
    early: bool = False  # Read by a function made before the initialization.


@dataclass(eq=False)
class GlobalName(Expression):
    name: str
    member: object = None  # The position of `globalThis.name`, which is no error if the name is missing.


@dataclass(eq=False)
class This(Expression):
    pass


@dataclass(eq=False)
class Template(Expression):
    texts: list
    values: list


@dataclass(eq=False)
class Spread(Expression):
    value: object


@dataclass(eq=False)
class ArrayLiteral(Expression):
    items: list  # An expression, a Spread, or None for a hole.


@dataclass(eq=False)
class Member:
    """A member of a class or an object literal."""
    kind: str  # field, method, getter, setter or spread
    key: object  # A str, an Expression for a computed name, or a PrivateName.
    value: object
    static: bool = False
    position: object = None


@dataclass(eq=False)
class PrivateName:
    name: str
    serial: int  # Tells equal names of different classes apart.


@dataclass(eq=False)
class ObjectLiteral(Expression):
    members: list


@dataclass(eq=False)
class Parameter:
    target: object
    default: object = None


@dataclass(eq=False)
class Function(Expression):
    name: str = ""
    parameters: list = field(default_factory=list)
    rest: object = None
    body: object = None  # A Block, or an expression of an arrow function.
    arrow: bool = False
    own: object = None  # The binding of the name of a function expression.
    parent: object = None
    hoisted: list = field(default_factory=list)  # The `var` bindings.
    constructor: bool = False
    uses_this: bool = False  # Itself or an arrow function inside.
    arguments: object = None  # The implicit binding, only for functions that use it.
    generator: bool = False
    waits: bool = False  # It is async.
    constructs: bool = False  # `new` works with it: a declaration or expression with `function`.
    text: object = None  # (SourceText, start, end). Functions of the library have none and say that they are native.

    @property
    def expected(self):
        """The `length` of the function."""
        count = 0
        for parameter in self.parameters:
            if parameter.default is not None:
                break
            count += 1
        return count


@dataclass(eq=False)
class Class(Expression):
    name: str = ""
    binding: object = None  # The name inside of the class, or None.
    parent: object = None
    constructor: object = None  # A Function, or None.
    members: list = field(default_factory=list)  # Methods, accessors and fields, in order.
    statics: list = field(default_factory=list)  # Static fields and blocks, each run as a Function.
    text: object = None  # As that of a Function.


@dataclass(eq=False)
class Unary(Expression):
    operator: str
    operand: object


@dataclass(eq=False)
class Update(Expression):
    operator: str  # ++ or --
    prefix: bool
    target: object


@dataclass(eq=False)
class Binary(Expression):
    operator: str
    left: object
    right: object


@dataclass(eq=False)
class Logical(Expression):
    operator: str  # &&, || or ??
    left: object
    right: object


@dataclass(eq=False)
class Conditional(Expression):
    test: object
    yes: object
    no: object


@dataclass(eq=False)
class Assignment(Expression):
    operator: str
    target: object
    value: object


@dataclass(eq=False)
class Property(Expression):
    """`object.key` or `object[key]`. The key is that of a Member."""
    object: object
    key: object
    optional: bool = False


@dataclass(eq=False)
class SuperProperty(Expression):
    key: object


@dataclass(eq=False)
class Call(Expression):
    callee: object
    arguments: list
    optional: bool = False


@dataclass(eq=False)
class SuperCall(Expression):
    arguments: list
    parent: Class


@dataclass(eq=False)
class New(Expression):
    callee: object
    arguments: list


@dataclass(eq=False)
class Yield(Expression):
    value: object  # An expression or None.
    delegate: bool = False  # `yield*`
    waits: bool = False  # In an async generator.


@dataclass(eq=False)
class Await(Expression):
    value: object


@dataclass(eq=False)
class AsyncSource(Expression):
    """What a `for await` goes through."""

    value: object


@dataclass(eq=False)
class Chain(Expression):
    """Where the short circuit of a `?.` inside ends."""
    expression: object


@dataclass(eq=False)
class Sequence(Expression):
    items: list


# Patterns, in declarations and assignments. A target is a Name, a Property or a pattern.

@dataclass(eq=False)
class ArrayPattern(Expression):
    items: list  # A Parameter, or None for a skipped element.
    rest: object = None


@dataclass(eq=False)
class ObjectPattern(Expression):
    items: list  # (key, Parameter)
    rest: object = None


# Statements.

@dataclass(eq=False)
class Statement:
    position: object


@dataclass(eq=False)
class Block(Statement):
    statements: list
    bindings: list  # What the block declares, functions included.


@dataclass(eq=False)
class Functions(Statement):
    """Function declarations of one block, made together when the first of them can be used."""
    functions: list  # (Binding, Function)


@dataclass(eq=False)
class Evaluate(Statement):
    expression: object


@dataclass(eq=False)
class Declare(Statement):
    """`let target = value`. Without a value it is undefined, and a `var` keeps what it has."""
    target: object
    value: object


@dataclass(eq=False)
class ClassDeclaration(Statement):
    binding: Binding
    value: Class


@dataclass(eq=False)
class Enum(Statement):
    binding: Binding
    members: list


@dataclass(eq=False)
class If(Statement):
    test: object
    yes: object
    no: object


@dataclass(eq=False)
class Target(Statement):
    """A statement that a `break` or `continue` can name."""
    labels: tuple = ()
    assigned: set = field(default_factory=set)  # Variables that the statement assigns.
    returns: bool = False  # A `return` stands inside.
    escapes: bool = False  # A `break` or `continue` inside names a statement farther out.
    broken: bool = False  # A `break` ends it.
    continued: bool = False
    end: int = 0  # The order of its last use of a variable.
    function: object = None


@dataclass(eq=False)
class Loop(Target):
    """`while`, `do` and `for`. A missing part is None."""
    first: object = None
    test: object = None
    update: object = None
    body: object = None
    test_last: bool = False
    fresh: tuple = ()  # Bindings of a `let` that each iteration copies.


@dataclass(eq=False)
class ForOf(Target):
    target: object = None  # A Declare without a value, or an assignment target.
    source: object = None
    body: object = None
    keys: bool = False  # `for...in`.
    declares: tuple = ()


@dataclass(eq=False)
class Switch(Target):
    subject: object = None
    cases: list = field(default_factory=list)  # (test or None, statements)
    bindings: list = field(default_factory=list)


@dataclass(eq=False)
class Labeled(Target):
    body: object = None


@dataclass(eq=False)
class Try(Target):
    """Not a target of jumps itself. A missing part is None."""
    body: object = None
    parameter: object = None
    handler: object = None
    finalizer: object = None
    bindings: list = field(default_factory=list)  # The names in the parameter.
    in_body: frozenset = frozenset()  # Variables that the body assigns.
    protected: frozenset = frozenset()  # Those that the body or the handler assigns.


@dataclass(eq=False)
class Break(Statement):
    target: Target


@dataclass(eq=False)
class Continue(Statement):
    target: Target


@dataclass(eq=False)
class Return(Statement):
    value: object


@dataclass(eq=False)
class Throw(Statement):
    value: object


@dataclass
class Traits:
    """What the whole program uses."""
    defined: set  # Names of properties that it gives to objects.
    catches: bool  # Errors are values that a handler gets.
    closes: bool  # A loop that ends early can have to close its source.
    promises: bool  # Jobs can wait when the last statement has run.
    globals: frozenset = frozenset()  # Names that the program gives the global object.
    bigints: bool = False  # Values can be of the type bigint.
