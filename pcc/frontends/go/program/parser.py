"""A recursive-descent parser for Go (https://go.dev/ref/spec). The body of a function is read when it is needed."""
from __future__ import annotations

from . import syntax as s
from .tokens import GoError, Scanner, string_bytes

_PRECEDENCE = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 3, "<=": 3, ">": 3, ">=": 3, "+": 4, "-": 4, "|": 4, "^": 4,
               "*": 5, "/": 5, "%": 5, "<<": 5, ">>": 5, "&": 5, "&^": 5}
_ASSIGNMENTS = frozenset(("=", ":=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", "&^="))
_TYPE_STARTS = frozenset(("name", "[", "struct", "*", "interface", "func", "map", "chan", "<-", "("))


class Parser:
    def __init__(self, file, start=0, stop=None):
        self.file = file
        self.scan = Scanner(file, start, stop)
        self.level = 0  # Negative in the head of a statement, where `{` starts its body and no composite literal.

    # Tokens

    def error(self, message, pos=None):
        raise GoError("syntax error: " + message, self.file, self.scan.pos if pos is None else pos)

    def accept(self, kind):
        if self.scan.kind == kind:
            self.scan.next()
            return True
        return False

    def expect(self, kind):
        scan = self.scan
        if scan.kind != kind:
            self.error("found %r, expected %r" % (scan.value, kind))
        pos = scan.pos
        scan.next()
        return pos

    def name(self):
        scan = self.scan
        if scan.kind != "name":
            self.error("found %r, expected a name" % (scan.value,))
        value = scan.value
        scan.next()
        return value

    def end_of_statement(self, *closing):
        if self.scan.kind == ";":
            self.scan.next()
        elif self.scan.kind not in closing:
            self.error("unexpected %r at the end of a statement" % (self.scan.value,))

    # Files and declarations

    def file_declarations(self):
        """The name of the package, and the declarations."""
        self.expect("package")
        package = self.name()
        self.end_of_statement("end")
        found, scan = [], self.scan
        while scan.kind == "import":
            self.group(self.import_spec, found)
            self.end_of_statement("end")
        while scan.kind != "end":
            if scan.kind == "func":
                found.append(self.function())
            elif scan.kind in ("const", "var", "type"):
                self.declaration(found)
            elif scan.kind == "import":
                self.error("imports must appear before other declarations")
            elif scan.kind == ";":
                scan.next()
                continue
            else:
                self.error("non-declaration statement outside function body")
            self.end_of_statement("end")
        return package, found

    def group(self, one, found):
        """The specifications after a keyword, alone or between parentheses."""
        self.scan.next()
        if self.accept("("):
            count = 0
            while self.scan.kind != ")":
                one(found, count)
                count += 1
                self.end_of_statement(")")
            self.scan.next()
        else:
            one(found, 0)

    def declaration(self, found):
        kind = self.scan.kind
        if kind == "const":
            self.constants = (None, ())
        self.group({"const": self.const_spec, "var": self.var_spec, "type": self.type_spec}[kind], found)

    def import_spec(self, found, _):
        scan, name = self.scan, None
        pos = scan.pos
        if scan.kind == "name":
            name = self.name()
        elif scan.kind == ".":
            name = "."
            scan.next()
        if scan.kind != "string":
            self.error("missing import path")
        found.append(s.ImportDecl(pos, name, string_bytes(scan.value).decode()))
        scan.next()

    def names(self):
        found = [s.Ident(self.scan.pos, self.name())]
        while self.accept(","):
            found.append(s.Ident(self.scan.pos, self.name()))
        return found

    def const_spec(self, found, iota):
        pos, names = self.scan.pos, self.names()
        type = values = None
        if self.scan.kind in _TYPE_STARTS:
            type = self.type()
        if self.accept("="):
            values = self.expressions()
            self.constants = type, values
        else:
            type, values = self.constants
        found.append(s.ConstDecl(pos, names, type, values, iota))

    def var_spec(self, found, _):
        pos, names = self.scan.pos, self.names()
        type, values = None, ()
        if self.scan.kind != "=":
            type = self.type()
        if self.accept("="):
            values = self.expressions()
        found.append(s.VarDecl(pos, names, type, values))

    def type_spec(self, found, _):
        pos, name = self.scan.pos, self.name()
        parameters = self.type_parameters(True) if self.scan.kind == "[" else ()
        alias = self.accept("=")
        found.append(s.TypeDecl(pos, name, parameters, alias, self.type()))

    def type_parameters(self, ambiguous):
        """The list at hand, or () if `ambiguous` and the `[` starts the type of an array."""
        scan = self.scan
        before = scan.state()
        scan.next()
        found = []
        if scan.kind != "name":
            scan.restore(before)
            return ()
        while scan.kind != "]":
            names = [(scan.pos, self.name())]
            while self.accept(","):
                names.append((scan.pos, self.name()))
            if ambiguous and not found and len(names) == 1:
                unclear = scan.kind in ("*", "(")
                if scan.kind not in _TYPE_STARTS and scan.kind != "~":
                    scan.restore(before)
                    return ()
                try:
                    constraint = self.constraint()
                except GoError:
                    scan.restore(before)
                    return ()
                if scan.kind not in (",", "]") or (
                        unclear and scan.kind == "]" and not isinstance(constraint, s.InterfaceType)):
                    scan.restore(before)
                    return ()
            else:
                constraint = self.constraint()
            found += [(name, constraint, pos) for pos, name in names]
            if not self.accept(","):
                break
        self.expect("]")
        return tuple(found)

    def constraint(self):
        pos = self.scan.pos
        union = self.union()
        if len(union) == 1 and not union[0][0]:
            return union[0][1]
        return s.InterfaceType(pos, (), (union,))

    def union(self):
        terms = []
        while True:
            tilde = self.accept("~")
            terms.append((tilde, self.type()))
            if not self.accept("|"):
                return terms

    def function(self):
        pos, scan = self.scan.pos, self.scan
        scan.next()
        receiver = None
        if scan.kind == "(":
            receiver = self.parameters()
            if len(receiver) != 1:
                self.error("method has %d receivers" % len(receiver), pos)
            receiver = receiver[0]
        pos, name = scan.pos, self.name()
        parameters = self.type_parameters(False) if scan.kind == "[" else ()
        type = self.signature(pos)
        body = scan.skip_braces() if scan.kind == "{" else None
        return s.FuncDecl(pos, receiver, name, parameters, type, body)

    def signature(self, pos):
        parameters = self.parameters()
        scan = self.scan
        if scan.kind == "(":
            results = self.parameters()
        elif scan.kind in _TYPE_STARTS:
            at = scan.pos
            results = ((None, self.type(), at),)
        else:
            results = ()
        return s.FuncType(pos, parameters, results)

    def parameters(self):
        """(name or None, type, position) of each parameter."""
        scan = self.scan
        self.expect("(")
        entries, named = [], False
        while scan.kind != ")":
            pos = scan.pos
            if scan.kind == "...":
                entries.append((None, self.dots(), pos))
            else:
                first = self.type()
                if isinstance(first, s.Ident) and scan.kind not in (",", ")"):
                    named = True
                    entries.append((first.name, self.dots() if scan.kind == "..." else self.type(), pos))
                else:
                    entries.append((None, first, pos))
            if not self.accept(","):
                break
        self.expect(")")
        if not named:
            return tuple(entries)
        found, type = [], None
        for name, written, pos in reversed(entries):
            if name is None:
                if type is None or not isinstance(written, s.Ident):
                    self.error("mixed named and unnamed parameters", pos)
                found.append((written.name, type, pos))
            else:
                type = written
                found.append((name, type, pos))
        return tuple(reversed(found))

    def dots(self):
        pos = self.expect("...")
        return s.Ellipsis(pos, self.type())

    # Types

    def type(self):
        scan = self.scan
        kind, pos = scan.kind, scan.pos
        if kind == "name":
            found = s.Ident(pos, self.name())
            if scan.kind == ".":
                scan.next()
                found = s.Selector(pos, found, self.name())
            if scan.kind == "[":
                # `[` after the name of a parameter starts its type: `a []int`, `a [2]int`.
                before = scan.state()
                scan.next()
                if scan.kind not in ("]", "..."):
                    saved, self.level = self.level, self.level + 1
                    try:
                        arguments = self.type_arguments()
                    except GoError:
                        arguments = None
                    self.level = saved
                    if arguments is not None and scan.kind == "]":
                        scan.next()
                        if scan.kind not in _TYPE_STARTS or scan.kind == "(" or len(arguments) > 1:
                            return s.Index(pos, found, arguments)
                scan.restore(before)
            return found
        if kind == "*":
            scan.next()
            return s.Star(pos, self.type())
        if kind == "(":
            scan.next()
            found = self.type()
            self.expect(")")
            return s.Paren(pos, found)
        if kind == "[":
            return self.array_type()
        found = self.type_word()
        if found is None:
            self.error("unexpected %r, expected a type" % (scan.value,))
        return found

    def type_arguments(self):
        arguments = [self.type_or_expression()]
        while self.accept(","):
            if self.scan.kind == "]":
                break
            arguments.append(self.type_or_expression())
        return arguments

    def type_or_expression(self):
        return self.expression()

    def array_type(self):
        pos = self.expect("[")
        if self.accept("]"):
            return s.ArrayType(pos, None, self.type())
        if self.accept("..."):
            length = "..."
        else:
            saved, self.level = self.level, self.level + 1
            length = self.expression()
            self.level = saved
        self.expect("]")
        return s.ArrayType(pos, length, self.type())

    def type_word(self):
        """A type that starts with a keyword or an arrow, or None."""
        scan = self.scan
        kind, pos = scan.kind, scan.pos
        if kind == "struct":
            return self.struct_type()
        if kind == "interface":
            return self.interface_type()
        if kind == "func":
            scan.next()
            return self.signature(pos)
        if kind == "map":
            scan.next()
            self.expect("[")
            key = self.type()
            self.expect("]")
            return s.MapType(pos, key, self.type())
        if kind == "chan":
            scan.next()
            direction = "send" if self.accept("<-") else "both"
            return s.ChanType(pos, direction, self.type())
        if kind == "<-":
            scan.next()
            self.expect("chan")
            return s.ChanType(pos, "receive", self.type())
        return None

    def struct_type(self):
        scan = self.scan
        pos = scan.pos
        scan.next()
        self.expect("{")
        fields = []
        while scan.kind != "}":
            at = scan.pos
            found = []
            if scan.kind in ("*", "("):
                found.append((None, self.type(), at))
            else:
                name = self.name()
                if scan.kind in (";", "}", "string", "."):
                    type = s.Ident(at, name)
                    if self.accept("."):
                        type = s.Selector(at, type, self.name())
                        if scan.kind == "[":
                            scan.next()
                            arguments = self.type_arguments()
                            self.expect("]")
                            type = s.Index(at, type, arguments)
                    found.append((None, type, at))
                elif scan.kind == "[" and (arguments := self.embedded_arguments()) is not None:
                    found.append((None, s.Index(at, s.Ident(at, name), arguments), at))
                else:
                    names = [(name, at)]
                    while self.accept(","):
                        at = scan.pos
                        names.append((self.name(), at))
                    type = self.type()
                    found += [(name, type, at) for name, at in names]
            tag = b""
            if scan.kind == "string":
                tag = string_bytes(scan.value)
                scan.next()
            fields += [(name, type, tag, at) for name, type, at in found]
            self.end_of_statement("}")
        scan.next()
        return s.StructType(pos, tuple(fields))

    def embedded_arguments(self):
        """The arguments of an embedded generic type, or None before the type of a field that is an array."""
        scan = self.scan
        before = scan.state()
        scan.next()
        if scan.kind != "]":
            try:
                arguments = self.type_arguments()
                if scan.kind == "]":
                    scan.next()
                    if scan.kind in (";", "}", "string"):
                        return arguments
            except GoError:
                pass
        scan.restore(before)
        return None

    def interface_type(self):
        scan = self.scan
        pos = scan.pos
        scan.next()
        self.expect("{")
        methods, embedded = [], []
        while scan.kind != "}":
            if scan.kind == "name":
                before, at = scan.state(), scan.pos
                name = self.name()
                if scan.kind == "(":
                    methods.append((name, self.signature(at)))
                    self.end_of_statement("}")
                    continue
                scan.restore(before)
            embedded.append(self.union())
            self.end_of_statement("}")
        scan.next()
        return s.InterfaceType(pos, tuple(methods), tuple(embedded))

    # Expressions

    def expressions(self):
        found = [self.expression()]
        while self.accept(","):
            found.append(self.expression())
        return found

    def expression(self, limit=0):
        left, scan = self.unary(), self.scan
        while True:
            operator = scan.kind
            precedence = _PRECEDENCE.get(operator, 0)
            if precedence <= limit:
                return left
            pos = scan.pos
            scan.next()
            left = s.Binary(pos, operator, left, self.expression(precedence))

    def unary(self):
        scan = self.scan
        kind, pos = scan.kind, scan.pos
        if kind in ("+", "-", "!", "^", "&", "~"):
            scan.next()
            return s.Unary(pos, kind, self.unary())
        if kind == "*":
            scan.next()
            return s.Star(pos, self.unary())
        if kind == "<-":
            scan.next()
            x = self.unary()
            if isinstance(x, s.ChanType) and x.direction != "receive":
                return self.receive_type(pos, x)
            return s.Unary(pos, "<-", x)
        return self.primary()

    def receive_type(self, pos, type):
        """`<-chan T` was read as `<-` and `chan T`; the arrow of `<-chan<- T` belongs to the element."""
        if type.direction == "send":
            inner = type.element
            if not isinstance(inner, s.ChanType):
                self.error("unexpected <-, expected chan", pos)
            return s.ChanType(pos, "receive", self.receive_type(inner.pos, inner))
        return s.ChanType(pos, "receive", type.element)

    def operand(self):
        scan = self.scan
        kind, value, pos = scan.kind, scan.value, scan.pos
        if kind == "name":
            scan.next()
            return s.Ident(pos, value)
        if kind == "number":
            scan.next()
            return s.Number(pos, value)
        if kind == "string":
            scan.next()
            return s.String(pos, value)
        if kind == "rune":
            scan.next()
            return s.Rune(pos, value)
        if kind == "(":
            scan.next()
            saved, self.level = self.level, max(self.level, 0) + 1
            found = self.expression()
            self.level = saved
            self.expect(")")
            return s.Paren(pos, found)
        if kind == "func":
            scan.next()
            type = self.signature(pos)
            if scan.kind == "{":
                saved, self.level = self.level, 0
                body = self.block()
                self.level = saved
                return s.FuncLit(pos, type, body)
            return type
        if kind == "[":
            return self.array_type()
        found = self.type_word()
        if found is None:
            self.error("unexpected %r, expected an expression" % (value,))
        return found

    def primary(self):
        x, scan = self.operand(), self.scan
        while True:
            kind, pos = scan.kind, scan.pos
            if kind == ".":
                scan.next()
                if scan.kind == "(":
                    scan.next()
                    if self.accept("type"):
                        type = None
                    else:
                        type = self.type()
                    self.expect(")")
                    x = s.Assert(pos, x, type)
                else:
                    pos = scan.pos
                    x = s.Selector(pos, x, self.name())
            elif kind == "[":
                x = self.index(x)
            elif kind == "(":
                x = self.call(x)
            elif kind == "{" and self.literal_follows(x):
                x = self.composite(x)
            else:
                return x

    def literal_follows(self, x):
        if isinstance(x, (s.ArrayType, s.MapType, s.StructType)):
            return True
        if self.level < 0:
            return False
        if isinstance(x, s.Index):
            x = x.x
        if isinstance(x, s.Selector):
            x = x.x
        return isinstance(x, s.Ident)

    def index(self, x):
        scan = self.scan
        pos = self.expect("[")
        saved, self.level = self.level, max(self.level, 0) + 1
        parts, colons = [None], 0
        if scan.kind != ":":
            parts[0] = self.type_or_expression()
            if scan.kind == ",":
                while self.accept(","):
                    if scan.kind == "]":
                        break
                    parts.append(self.type_or_expression())
                self.level = saved
                self.expect("]")
                return s.Index(pos, x, parts)
        while scan.kind == ":" and colons < 2:
            colons += 1
            scan.next()
            parts.append(None if scan.kind in (":", "]") else self.expression())
        self.level = saved
        self.expect("]")
        if not colons:
            return s.Index(pos, x, parts)
        if colons == 2 and (parts[1] is None or len(parts) < 3 or parts[2] is None):
            self.error("middle and final index required in 3-index slice", pos)
        return s.Slice(pos, x, parts[0], parts[1], parts[2] if colons == 2 else None)

    def call(self, function):
        scan = self.scan
        pos = self.expect("(")
        saved, self.level = self.level, max(self.level, 0) + 1
        arguments, spread = [], False
        while scan.kind != ")":
            arguments.append(self.type_or_expression())
            if self.accept("..."):
                spread = True
                self.accept(",")
                break
            if not self.accept(","):
                break
        self.level = saved
        self.expect(")")
        return s.Call(pos, function, arguments, spread)

    def composite(self, type):
        scan = self.scan
        pos = self.expect("{")
        saved, self.level = self.level, 0
        elements = []
        while scan.kind != "}":
            value, key = self.element(), None
            if self.accept(":"):
                key, value = value, self.element()
            elements.append((key, value))
            if not self.accept(","):
                break
        self.level = saved
        self.expect("}")
        return s.Composite(pos if type is None else type.pos, type, elements)

    def element(self):
        return self.composite(None) if self.scan.kind == "{" else self.expression()

    # Statements

    def body(self):
        """The body of a function, which is all there is to read."""
        found = self.block()
        return found

    def block(self):
        pos = self.expect("{")
        statements = self.statements()
        end = self.expect("}")
        return s.Block(pos, statements, end)

    def statements(self):
        found, scan = [], self.scan
        while scan.kind not in ("}", "case", "default", "end"):
            statement = self.statement()
            if statement is not None:
                found.append(statement)
            self.end_of_statement("}")
        return found

    def statement(self):
        scan = self.scan
        kind, pos = scan.kind, scan.pos
        if kind == "name":
            before = scan.state()
            name = self.name()
            if scan.kind == ":":
                scan.next()
                inner = None if scan.kind == "}" else self.statement()
                return s.Labeled(pos, name, s.Empty(pos) if inner is None else inner)
            scan.restore(before)
            return self.simple()
        method = _STATEMENTS.get(kind)
        if method is not None:
            return method(self, pos)
        if kind in (";", "}"):
            return None
        return self.simple()

    def simple(self, ranges=False):
        """A simple statement. With `ranges`, `range` can stand on the right, and the result is then a Range."""
        scan = self.scan
        pos = scan.pos
        if ranges and scan.kind == "range":
            scan.next()
            return s.Range(pos, None, None, False, self.expression(), None)
        left = self.expressions()
        kind, pos = scan.kind, scan.pos
        if kind in _ASSIGNMENTS:
            scan.next()
            if ranges and scan.kind == "range" and kind in ("=", ":="):
                scan.next()
                if len(left) > 2:
                    self.error("range clause permits at most two iteration variables", pos)
                return s.Range(pos, left[0], left[1] if len(left) > 1 else None, kind == ":=", self.expression(), None)
            return s.Assign(pos, left, kind, self.expressions())
        if len(left) > 1:
            self.error("unexpected %r, expected := or = or comma" % (scan.value,))
        if kind in ("++", "--"):
            scan.next()
            return s.IncDec(pos, left[0], kind)
        if kind == "<-":
            scan.next()
            return s.Send(pos, left[0], self.expression())
        return s.ExprStmt(left[0].pos, left[0])

    def declaration_statement(self, pos):
        found = []
        self.declaration(found)
        return s.DeclStmt(pos, found)

    def go_statement(self, pos):
        return s.Go(pos, self.after_word())

    def defer_statement(self, pos):
        return s.Defer(pos, self.after_word())

    def after_word(self):
        self.scan.next()
        call = self.expression()
        while isinstance(call, s.Paren):
            call = call.x
        if not isinstance(call, s.Call):
            self.error("expression in go or defer must be function call", call.pos)
        return call

    def return_statement(self, pos):
        self.scan.next()
        return s.Return(pos, () if self.scan.kind in (";", "}") else self.expressions())

    def branch_statement(self, pos):
        word = self.scan.kind
        self.scan.next()
        label = self.name() if word != "fallthrough" and self.scan.kind == "name" else None
        return s.Branch(pos, word, label)

    def block_statement(self, pos):
        return self.block()

    def head(self):
        """The initial statement and the condition or tag of `if` and `switch`."""
        scan = self.scan
        scan.next()
        saved, self.level = self.level, -1
        init = last = None
        if scan.kind != "{":
            if scan.kind != ";":
                last = self.simple()
            if scan.kind == ";" and scan.value != "\n" or scan.kind == ";" and last is None:
                scan.next()
                init, last = last, None
                if scan.kind != "{":
                    last = self.simple()
            elif scan.kind == ";":  # A line ended the head: the `{` stands on the next one.
                self.error("unexpected newline, expected { after the clause")
        self.level = saved
        return init, last

    def if_statement(self, pos):
        init, condition = self.head()
        if not isinstance(condition, s.ExprStmt):
            self.error("missing condition in if statement", pos)
        then, otherwise = self.block(), None
        if self.accept("else"):
            if self.scan.kind == "if":
                otherwise = self.if_statement(self.scan.pos)
            elif self.scan.kind == "{":
                otherwise = self.block()
            else:
                self.error("else must be followed by if or statement block")
        return s.If(pos, init, condition.x, then, otherwise)

    def switch_statement(self, pos):
        init, tag = self.head()
        name = None
        x = tag
        if isinstance(x, s.Assign) and x.operator == ":=" and len(x.left) == len(x.right) == 1:
            name, x = x.left[0], x.right[0]
        elif isinstance(x, s.ExprStmt):
            x = x.x
        typed = isinstance(x, s.Assert) and x.type is None
        if not typed and tag is not None and not isinstance(tag, s.ExprStmt):
            self.error("switch expression must be an expression", pos)
        self.expect("{")
        clauses = []
        while self.scan.kind != "}":
            at = self.scan.pos
            if self.accept("default"):
                items = None
            else:
                self.expect("case")
                items = [self.type() if typed else self.expression()]
                while self.accept(","):
                    items.append(self.type() if typed else self.expression())
            self.expect(":")
            clauses.append(s.Clause(at, items, self.statements()))
        self.scan.next()
        if typed:
            return s.TypeSwitch(pos, init, name, x.x, clauses)
        return s.Switch(pos, init, x, clauses)

    def select_statement(self, pos):
        self.scan.next()
        self.expect("{")
        clauses = []
        while self.scan.kind != "}":
            at = self.scan.pos
            if self.accept("default"):
                communication = None
            else:
                self.expect("case")
                communication = self.simple()
            self.expect(":")
            clauses.append(s.CommClause(at, communication, self.statements()))
        self.scan.next()
        return s.Select(pos, clauses)

    def for_statement(self, pos):
        scan = self.scan
        scan.next()
        saved, self.level = self.level, -1
        init = condition = post = None
        if scan.kind != "{":
            if scan.kind != ";":
                init = self.simple(ranges=True)
            if isinstance(init, s.Range):
                self.level = saved
                init.body = self.block()
                init.pos = pos
                return init
            if scan.kind == ";":
                scan.next()
                if scan.kind != ";":
                    if scan.kind == "{":
                        self.error("expected for loop condition")
                    condition = self.simple()
                self.expect(";")
                if scan.kind != "{":
                    post = self.simple()
            else:
                init, condition = None, init
        self.level = saved
        if condition is not None:
            if not isinstance(condition, s.ExprStmt):
                self.error("the condition of a for statement must be an expression", pos)
            condition = condition.x
        return s.For(pos, init, condition, post, self.block())


_STATEMENTS = {
    "const": Parser.declaration_statement, "var": Parser.declaration_statement, "type": Parser.declaration_statement,
    "go": Parser.go_statement, "defer": Parser.defer_statement, "return": Parser.return_statement,
    "break": Parser.branch_statement, "continue": Parser.branch_statement, "goto": Parser.branch_statement,
    "fallthrough": Parser.branch_statement, "{": Parser.block_statement, "if": Parser.if_statement,
    "switch": Parser.switch_statement, "select": Parser.select_statement, "for": Parser.for_statement,
}


def parse_file(file):
    return Parser(file).file_declarations()


def parse_body(file, ends):
    return Parser(file, *ends).body()
