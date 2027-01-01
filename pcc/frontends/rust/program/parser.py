"""The parser: token trees to the trees of `syntax` (Reference: items, statements and expressions, patterns, types).

A `Parser` reads one sequence of tokens and enters groups as it meets them. The `context` says how the tokens are to
be understood: it decides `cfg`, expands macros, and knows the edition. A macro call in a body is expanded as soon as
it is read, so its result is a part of the tree. A context never changes: a macro or an item in a block gives a new one
for the rest of the block.
"""
from __future__ import annotations

from .syntax import *
from .tokens import END, GROUP, IDENT, LIFETIME, LITERAL, PUNCT, RustError, Token, Unsupported

KEYWORDS = frozenset("""as break const continue crate else enum extern false fn for if impl in let loop match mod move
mut pub ref return self Self static struct super trait true type unsafe use where while async await dyn""".split())
_LATER_KEYWORDS = frozenset(("async", "await", "dyn"))  # Since 2018.
_PATH_WORDS = frozenset(("self", "Self", "super", "crate"))
_BINARY = {"||": 3, "&&": 4, "==": 5, "!=": 5, "<": 5, ">": 5, "<=": 5, ">=": 5, "|": 6, "^": 7, "&": 8,
           "<<": 9, ">>": 9, "+": 10, "-": 10, "*": 11, "/": 11, "%": 11}
_ASSIGNING = frozenset(("+=", "-=", "*=", "/=", "%=", "^=", "&=", "|=", "<<=", ">>="))
_AS, _UNARY = 12, 13
_BLOCKS = (If, Match, Block, While, Loop, For)
_ITEM_WORDS = frozenset(("fn", "struct", "enum", "trait", "impl", "mod", "use", "extern", "type", "pub"))


def ends_with_block(expression):
    """Whether the expression needs no semicolon as a statement."""
    return isinstance(expression, _BLOCKS)


class Parser:
    __slots__ = ("items", "at", "tok", "stack", "context", "edition", "end")

    def __init__(self, tokens, context, end=0):
        self.items, self.at, self.stack, self.context = tokens, 0, [], context
        self.edition = context.edition
        self.end = end or (tokens[-1].pos if tokens else 0)
        self.tok = tokens[0] if tokens else Token(END, "end of the input", self.end)

    # Tokens

    def advance(self):
        token = self.tok
        self.at += 1
        self.tok = (self.items[self.at] if self.at < len(self.items)
                    else Token(END, "end of the input", self.end))
        return token

    def peek(self, distance=1):
        at = self.at + distance
        return self.items[at] if at < len(self.items) else Token(END, "", self.end)

    def save(self):
        return self.at, self.tok

    def restore(self, saved):
        self.at, self.tok = saved

    def enter(self, group):
        """Continue in `group`, which is the token ahead."""
        self.stack.append((self.items, self.at, self.end))
        self.items, self.at, self.end = group.items, -1, group.close
        self.advance()

    def leave(self):
        if self.tok.kind is not END:
            self.unexpected("the end of the group")
        self.items, self.at, self.end = self.stack.pop()
        self.advance()

    def error(self, message, pos=None):
        raise RustError(message, self.tok.pos if pos is None else pos)

    def unexpected(self, wanted):
        text = {GROUP: self.tok.text or "a macro fragment"}.get(self.tok.kind, self.tok.text)
        self.error("expected " + wanted + ", found `" + text + "`")

    def is_punct(self, text):
        return self.tok.kind is PUNCT and self.tok.text == text

    def accept(self, text):
        """Take the punctuation `text`, which can also be the start of a longer token: `>` of `>>=`."""
        token = self.tok
        if token.kind is not PUNCT or not token.text.startswith(text):
            return False
        if token.text == text:
            self.advance()
        else:
            self.tok = Token(PUNCT, token.text[len(text):], token.pos + len(text), token.mark)
        return True

    def accept_whole(self, text):
        if self.tok.kind is PUNCT and self.tok.text == text:
            self.advance()
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.unexpected("`" + text + "`")

    def is_word(self, text, token=None):
        token = self.tok if token is None else token
        return token.kind is IDENT and token.text == text and token.value != "raw"

    def accept_word(self, text):
        if self.is_word(text):
            self.advance()
            return True
        return False

    def expect_word(self, text):
        if not self.accept_word(text):
            self.unexpected("`" + text + "`")

    def is_keyword(self, token):
        return (token.kind is IDENT and token.text in KEYWORDS and token.value != "raw"
                and (self.edition > 2015 or token.text not in _LATER_KEYWORDS))

    def is_name(self, token=None):
        token = self.tok if token is None else token
        return token.kind is IDENT and not self.is_keyword(token) and token.text != "$crate"

    def is_group(self, delimiter, token=None):
        token = self.tok if token is None else token
        return token.kind is GROUP and token.delimiter == delimiter

    def is_fragment(self, *kinds):
        return self.tok.kind is GROUP and self.tok.delimiter == "" and self.tok.value in kinds

    def name(self, what="a name"):
        if not self.is_name() and not self.is_word("_"):
            self.unexpected(what)
        return self.advance()

    def group(self, delimiter):
        if not self.is_group(delimiter):
            self.unexpected("`" + delimiter + "`")
        return self.tok

    def listed(self, delimiter, element):
        """The elements in the group ahead, between commas."""
        self.enter(self.group(delimiter))
        found = self.separated(element)
        self.leave()
        return found

    def separated(self, element):
        found = []
        while self.tok.kind is not END:
            value = element()
            if value is not None:
                found.append(value)
            if self.tok.kind is not END:
                self.expect(",")
        return found

    # Attributes

    def attributes(self, inner=False):
        """The active attributes ahead, or None if one of them removes what follows."""
        found = []
        while self.is_punct("#") and (self.is_group("[", self.peek()) if not inner else
                                      self.peek().text == "!" and self.is_group("[", self.peek(2))):
            pos = self.advance().pos
            if inner:
                self.advance()
            found.append(self.attribute(self.advance(), pos))
        return self.context.configured(found) if found else found

    def unless_removed(self, kept, parse):
        """What `parse` reads. `cfg` removes it unless `kept`: then it only needs the form of the language, so that
        its macros stay as they are and its items are not looked up."""
        if kept:
            return parse()
        crate = self.context.crate
        crate.removed += 1
        try:
            return parse()
        finally:
            crate.removed -= 1

    def attribute(self, group, pos):
        parser, unsafe = Parser(group.items, self.context, group.close), False
        while parser.is_fragment("meta"):
            parser = Parser(parser.tok.items, self.context, parser.tok.close)
        whole = parser.items
        if parser.is_word("unsafe") and parser.is_group("(", parser.peek()):
            parser.advance()
            parser = Parser(parser.tok.items, self.context, parser.tok.close)
            unsafe = True
        path = str(parser.path("module"))
        if "::prelude::" in path:  # The same as without the path, in what a macro writes.
            path = path.rpartition("::")[2]
        return Attribute(pos, path, parser.items[parser.at:], unsafe, whole)

    # Paths

    def lifetime_parameters(self):
        """`for<'a, 'b>` if it is ahead: the names."""
        if not self.is_word("for") or not (self.peek().kind is PUNCT and self.peek().text.startswith("<")):
            return ()
        self.advance()
        return tuple(p.name for p in self.generic_parameters())

    def path(self, style):
        """`style` is "expression" (`::<` starts arguments), "type" (`<` does) or "module" (there are none)."""
        pos, segments, absolute, qself, through, crate = self.tok.pos, [], False, None, 0, None
        if self.is_fragment("path"):
            token = self.tok
            inner = Parser(token.items, self.context, token.close)
            start = inner.path("type")
            self.advance()
            if not self.is_punct("::"):
                return start
            segments, absolute, qself, through, crate = (list(start.segments), start.absolute, start.qself,
                                                         start.through, start.crate)
            self.advance()
        elif self.is_fragment("ty"):
            token = self.tok
            qself = Parser(token.items, self.context, token.close).whole_type()
            self.advance()
            if isinstance(qself, PathType) and not self.is_punct("::"):
                return qself.path
            self.expect("::")
        elif self.tok.kind is PUNCT and self.tok.text.startswith("<") and style != "module":
            self.accept("<")
            qself = self.type()
            if self.accept_word("as"):
                trait = self.path("type")
                segments, absolute, crate = list(trait.segments), trait.absolute, trait.crate
                through = len(segments)
            self.expect(">")
            self.expect("::")
        elif self.accept_whole("::"):
            absolute = True
        if self.tok.kind is IDENT and self.tok.text == "$crate":
            crate = self.advance().value
            if not self.is_punct("::"):
                return Path(pos, segments, False, None, 0, crate)
            self.advance()
        while True:
            token = self.tok
            if token.kind is not IDENT or self.is_keyword(token) and token.text not in _PATH_WORDS:
                self.unexpected("a path")
            self.advance()
            segment = Segment(token.pos, token.text, token.mark)
            segments.append(segment)
            if style == "type":
                if (self.tok.kind is PUNCT and self.tok.text in ("<", "<<", "<-")
                        or self.is_punct("::") and self.peek().kind is PUNCT and self.peek().text in ("<", "<<", "<-")):
                    self.accept_whole("::")
                    segment.arguments = self.generic_arguments()
                elif self.is_group("(") and segment.name not in _PATH_WORDS:
                    segment.arguments = self.called_arguments()
                elif self.is_punct("::") and self.is_group("(", self.peek()):
                    self.advance()
                    segment.arguments = self.called_arguments()
            elif style == "expression" and self.is_punct("::") and self.peek().kind is PUNCT and (
                    self.peek().text in ("<", "<<", "<-")):
                self.advance()
                segment.arguments = self.generic_arguments()
            if not self.is_punct("::") or self.peek().kind is not IDENT or (
                    self.is_keyword(self.peek()) and self.peek().text not in _PATH_WORDS):
                break
            self.advance()
        return Path(pos, segments, absolute, qself, through, crate)

    def called_arguments(self):
        pos = self.tok.pos
        parameters = self.listed("(", self.type)
        result = self.type(plus=False) if self.accept_whole("->") else TupleType(pos, [])
        return Arguments(pos, [], [TupleType(pos, parameters)], [Constraint(pos, "Output", None, result)], True)

    def generic_arguments(self):
        pos = self.tok.pos
        self.expect("<")
        lifetimes, types, constraints = [], [], []
        while not (self.tok.kind is PUNCT and self.tok.text.startswith(">")):
            token = self.tok
            if token.kind is LIFETIME:
                lifetimes.append(self.advance().text)
            elif self.is_group("{") or token.kind is LITERAL or self.is_punct("-") or token.kind is IDENT and (
                    token.text in ("true", "false")):
                types.append(self.constant_argument())
            elif token.kind is IDENT and not self.is_keyword(token) and self.constraint(constraints):
                pass
            elif self.is_fragment("expr", "literal"):
                types.append(Lazy(token.pos, [self.advance()], self.context))
            else:
                types.append(self.type())
            if not self.accept(","):
                break
        self.expect(">")
        return Arguments(pos, lifetimes, types, constraints)

    def constant_argument(self):
        start = self.at
        pos = self.tok.pos
        self.accept_whole("-")
        self.advance()
        return Lazy(pos, self.items[start:self.at], self.context)

    def constraint(self, found):
        """`Name = T`, `Name<...> = T` or `Name: Bounds` if it is ahead."""
        after = self.peek()
        if after.kind is not PUNCT or not (after.text in ("=", ":", "==") or after.text.startswith("<")):
            return False
        saved = self.save()
        token = self.advance()
        arguments = None
        if self.tok.text.startswith("<"):
            arguments = self.generic_arguments()
        if self.accept_whole(":"):
            found.append(Constraint(token.pos, token.text, arguments, None, self.bounds()))
        elif self.accept_whole("="):
            if self.is_group("{") or self.tok.kind is LITERAL or self.is_punct("-"):
                value = self.constant_argument()
            else:
                value = self.type()
            found.append(Constraint(token.pos, token.text, arguments, value))
        else:
            self.restore(saved)
            return False
        return True

    # Types

    def whole_type(self):
        found = self.type()
        if self.tok.kind is not END:
            self.unexpected("the end of the type")
        return found

    def type(self, plus=True):
        """`plus` tells whether `A + B` can follow, which an edition before 2021 reads as a trait object."""
        token, pos = self.tok, self.tok.pos
        if token.kind is GROUP:
            if token.delimiter == "":
                if token.value == "tree":
                    return self.advance().items[0]
                if self.peek().kind is PUNCT and self.peek().text == "::" or token.value == "path":
                    return PathType(pos, self.path("type"))
                self.advance()
                return Parser(token.items, self.context, token.close).whole_type()
            if token.delimiter == "(":
                self.enter(token)
                elements, comma = [], False
                while self.tok.kind is not END:
                    elements.append(self.type())
                    comma = self.accept(",")
                    if not comma:
                        break
                self.leave()
                if len(elements) != 1 or comma:
                    return TupleType(pos, elements)
                if plus and self.is_punct("+") and isinstance(elements[0], PathType):
                    return DynType(pos, self.more_bounds([Bound(pos, elements[0].path)]))
                return elements[0]
            if token.delimiter == "[":
                self.enter(token)
                element = self.type()
                if self.accept_whole(";"):
                    length = Lazy(self.tok.pos, self.items[self.at:], self.context)
                    self.at = len(self.items)
                    self.tok = Token(END, "", self.end)
                    self.leave()
                    return ArrayType(pos, element, length)
                self.leave()
                return SliceType(pos, element)
            self.unexpected("a type")
        if token.kind is PUNCT:
            if self.accept_whole("!"):
                return NeverType(pos)
            if self.accept("&"):
                lifetime = self.advance().text if self.tok.kind is LIFETIME else None
                mutable = self.accept_word("mut")
                return RefType(pos, lifetime, mutable, self.type(plus=False))
            if self.accept_whole("*"):
                mutable = self.accept_word("mut")
                if not mutable:
                    self.expect_word("const")
                return PointerType(pos, mutable, self.type(plus=False))
            if token.text.startswith("<") or token.text == "::":
                return self.path_type(plus)
            if token.text == "?":
                return DynType(pos, self.bounds())
            self.unexpected("a type")
        if token.kind is LIFETIME:
            return DynType(pos, self.bounds())
        if self.is_word("_"):
            self.advance()
            return InferType(pos)
        lifetimes = self.lifetime_parameters()
        if self.is_word("fn") or self.is_word("extern") or self.is_word("unsafe") and self.peek().text != "<":
            return self.function_type(lifetimes)
        if lifetimes:
            return DynType(pos, self.more_bounds([Bound(pos, self.path("type"), None, "", lifetimes)]) if plus
                           else [Bound(pos, self.path("type"), None, "", lifetimes)])
        if self.is_word("impl"):
            self.advance()
            return ImplType(pos, self.bounds() if plus else [self.bound()])
        if self.is_word("dyn") and (self.edition > 2015 or not (
                self.peek().kind is PUNCT and self.peek().text in ("::", "<", ">", ",", ";", "=", "+")
                or self.peek().kind is END)):
            self.advance()
            return DynType(pos, self.bounds() if plus else [self.bound()])
        if self.is_word("builtin") and self.peek().text == "#":
            self.advance()
            self.advance()
            self.expect_word("pattern_type")
            self.enter(self.group("("))
            base = self.type()
            self.expect_word("is")
            pattern = self.type_pattern()
            self.leave()
            return PatternType(pos, base, pattern)
        return self.path_type(plus)

    def type_pattern(self):
        """The pattern of a pattern type. `!null` is the one that patterns do not have."""
        pos = self.tok.pos
        if self.accept_whole("!"):
            self.expect_word("null")
            return RangePattern(pos, Literal(pos, "integer", 1), None, False)
        return self.pattern()

    def path_type(self, plus):
        pos = self.tok.pos
        path = self.path("type")
        if self.is_punct("!") and self.peek().kind is GROUP and path.qself is None:
            self.advance()
            return MacroType(pos, MacroCall(pos, path, self.advance(), self.context))
        if plus and self.is_punct("+"):
            return DynType(pos, self.more_bounds([Bound(pos, path)]))
        return PathType(pos, path)

    def function_type(self, lifetimes):
        pos = self.tok.pos
        unsafe = self.accept_word("unsafe")
        abi = self.abi() if self.is_word("extern") else None
        self.expect_word("fn")
        variadic = False

        def parameter():
            nonlocal variadic
            if self.attributes() is None:
                return self.type() and None
            if self.accept_whole("..."):
                variadic = True
                return None
            if self.tok.kind is IDENT and self.peek().text == ":" and self.peek().kind is PUNCT:
                self.advance()
                self.advance()
                if self.accept_whole("..."):
                    variadic = True
                    return None
            return self.type()
        parameters = self.listed("(", parameter)
        result = self.type(plus=False) if self.accept_whole("->") else None
        return FunctionType(pos, parameters, result, unsafe, abi, variadic, lifetimes)

    def abi(self):
        self.expect_word("extern")
        if self.tok.kind is LITERAL and self.tok.value[0] == "string":
            return self.advance().value[1]
        if self.is_fragment("literal", "expr"):
            found = self.advance()
            while found.kind is GROUP:  # A macro can hand a literal on to another one.
                found = found.items[0]
            return found.value[1]
        return "C"

    # Generics

    def more_bounds(self, found):
        while self.accept_whole("+"):
            if self.tok.kind is END or self.tok.kind is PUNCT and self.tok.text[0] in ">,;=" or self.is_group("{") or (
                    self.is_word("where")):
                break
            bound = self.bound()
            if bound is not None:
                found.append(bound)
        return found

    def bounds(self):
        if self.tok.kind is END or self.tok.kind is PUNCT and self.tok.text[0] in ">,;=" or self.is_group("{") or (
                self.is_word("where")):
            return []
        bound = self.bound()
        return self.more_bounds([] if bound is None else [bound])

    def bound(self):
        pos = self.tok.pos
        if self.tok.kind is LIFETIME:
            return Bound(pos, None, self.advance().text)
        if self.is_group("("):
            self.enter(self.tok)
            found = self.bound()
            self.leave()
            return found
        if self.is_word("use"):
            self.advance()
            self.generic_arguments()
            return None
        lifetimes, modifier, negative = self.lifetime_parameters(), "", False
        while True:
            if self.accept_whole("?"):
                modifier = "?"
            elif self.accept_whole("!"):
                negative = True
            elif self.is_word("const"):
                self.advance()
                modifier = "const"
            elif self.is_word("async"):
                raise Unsupported("an async bound", pos)
            elif self.is_group("[") and len(self.tok.items) == 1 and self.is_word("const", self.tok.items[0]):
                self.advance()
                modifier = "[const]"
            elif self.is_punct("~") and self.is_word("const", self.peek()):
                self.advance()
                self.advance()
                modifier = "[const]"
            else:
                break
        lifetimes = lifetimes or self.lifetime_parameters()
        if self.is_fragment("ty"):
            token = self.advance()
            path = Parser(token.items, self.context, token.close).path("type")
        else:
            path = self.path("type")
        return Bound(pos, path, None, modifier, lifetimes, negative)

    def generic_parameters(self):
        found = []
        self.expect("<")
        while not (self.tok.kind is PUNCT and self.tok.text.startswith(">")):
            attributes = self.attributes()
            token = self.tok
            if token.kind is LIFETIME:
                self.advance()
                parameter = GenericParameter(token.pos, "lifetime", token.text,
                                             self.bounds() if self.accept_whole(":") else [])
            elif self.is_word("const"):
                self.advance()
                name = self.name()
                self.expect(":")
                parameter = GenericParameter(name.pos, "const", name.text, [], self.type(), mark=name.mark)
                if self.accept_whole("="):
                    if self.is_group("{") or self.tok.kind is LITERAL or self.is_punct("-"):
                        parameter.default = self.constant_argument()
                    else:
                        parameter.default = self.type()
            else:
                name = self.name("a generic parameter")
                parameter = GenericParameter(name.pos, "type", name.text, self.bounds() if self.accept_whole(":") else [],
                                             mark=name.mark)
                if self.accept_whole("="):
                    parameter.default = self.type()
            if attributes is not None:
                parameter.attributes = attributes
                found.append(parameter)
            if not self.accept(","):
                break
        self.expect(">")
        return found

    def generics(self):
        starts = self.tok.kind is PUNCT and self.tok.text.startswith("<")
        return Generics(self.generic_parameters() if starts else [], [])

    def where(self, generics):
        if not self.accept_word("where"):
            return
        while not (self.tok.kind is END or self.is_group("{") or self.tok.kind is PUNCT and self.tok.text in (";", "=")):
            kept = self.attributes() is not None
            pos = self.tok.pos
            if self.tok.kind is LIFETIME:
                name = self.advance().text
                self.expect(":")
                predicate = WherePredicate(pos, name, self.bounds())
            else:
                lifetimes = self.lifetime_parameters()
                type = self.type(plus=False)
                self.expect(":")
                predicate = WherePredicate(pos, type, self.bounds(), lifetimes)
            if kept:
                generics.where.append(predicate)
            if not self.accept(","):
                break

    # Patterns

    def pattern(self, alternatives=True):
        pos = self.tok.pos
        if not alternatives:
            return self.single_pattern()
        self.accept_whole("|")
        first = self.single_pattern()
        if not self.is_punct("|"):
            return first
        found = [first]
        while self.accept_whole("|"):
            found.append(self.single_pattern())
        return OrPattern(pos, found)

    def range_end(self):
        """The end of a range pattern, or None."""
        token = self.tok
        if token.kind is LITERAL or self.is_punct("-"):
            return self.pattern_literal()
        if token.kind is IDENT and (not self.is_keyword(token) or token.text in _PATH_WORDS) and token.text != "if" or (
                self.is_punct("::") or self.is_punct("<") or self.is_fragment("path", "ty")):
            return PathExpression(token.pos, self.path("expression"))
        if self.is_word("const") and self.is_group("{", self.peek()):
            return self.expression(_UNARY)
        if self.is_fragment("expr", "literal"):
            return self.expression(_UNARY)
        return None

    def pattern_literal(self):
        pos = self.tok.pos
        if self.accept_whole("-"):
            return Unary(pos, "-", self.literal())
        return self.literal()

    def after_low(self, pos, low):
        """What follows a constant in a pattern: the rest of a range, or None."""
        for text, inclusive in (("..=", True), ("...", True), ("..", False)):
            if self.is_punct(text):
                self.advance()
                high = self.range_end()
                if high is None and inclusive:
                    self.unexpected("the end of the range")
                return RangePattern(pos, low, high, inclusive)
        return None

    def single_pattern(self):
        token, pos = self.tok, self.tok.pos
        if token.kind is GROUP:
            if token.delimiter == "":
                if token.value in ("path", "ty"):
                    return self.path_pattern(pos)
                self.advance()
                parser = Parser(token.items, self.context, token.close)
                if token.value in ("expr", "literal"):
                    value = parser.whole_expression()
                    return self.after_low(pos, value) or LiteralPattern(pos, value)
                found = parser.pattern()
                if parser.tok.kind is not END:
                    parser.unexpected("the end of the pattern")
                return found
            if token.delimiter == "(":
                self.enter(token)
                elements, comma = [], False
                while self.tok.kind is not END:
                    elements.append(self.pattern())
                    comma = self.accept(",")
                    if not comma:
                        break
                self.leave()
                if len(elements) == 1 and not comma and not isinstance(elements[0], RestPattern):
                    return elements[0]
                return TuplePattern(pos, elements)
            if token.delimiter == "[":
                return SlicePattern(pos, self.listed("[", self.pattern))
            self.unexpected("a pattern")
        if token.kind is LITERAL or self.is_punct("-"):
            value = self.pattern_literal()
            return self.after_low(pos, value) or LiteralPattern(pos, value)
        if token.kind is PUNCT:
            if token.text in ("..", "..=", "..."):
                self.advance()
                high = self.range_end()
                return RestPattern(pos) if high is None else RangePattern(pos, None, high, token.text != "..")
            if self.accept("&"):
                mutable = self.accept_word("mut")
                return RefPattern(pos, self.single_pattern(), mutable)
            if token.text in ("::", "<", "<<"):
                return self.path_pattern(pos)
            self.unexpected("a pattern")
        if token.kind is not IDENT:
            self.unexpected("a pattern")
        word = token.text if token.value != "raw" else ""
        if word == "_":
            self.advance()
            return WildPattern(pos)
        if word in ("true", "false"):
            self.advance()
            return LiteralPattern(pos, Literal(pos, "bool", word == "true"))
        if word in ("ref", "mut"):
            reference = None
            if self.accept_word("ref"):
                reference = "ref mut" if self.accept_word("mut") else "ref"
                mutable = False
            else:
                self.advance()
                mutable = True
                if self.accept_word("ref"):
                    reference = "ref mut" if self.accept_word("mut") else "ref"
            name = self.name()
            return BindingPattern(pos, name.text, name.mark, reference, mutable, self.after_binding())
        if word == "box" and self.peek().kind in (IDENT, GROUP) and not self.is_group("{", self.peek()):
            self.advance()
            return BoxPattern(pos, self.single_pattern())
        if word == "const" and self.is_group("{", self.peek()):
            value = self.expression(_UNARY)
            return self.after_low(pos, value) or LiteralPattern(pos, value)
        if self.is_name():
            after = self.peek()
            if not (after.kind is PUNCT and after.text in ("::", "!", "..=", "...", "..")
                    or after.kind is GROUP and after.delimiter in ("(", "{")) or after.text == ".." and (
                        self.peek(2).kind is END):
                self.advance()
                return BindingPattern(pos, token.text, token.mark, None, False, self.after_binding())
        return self.path_pattern(pos)

    def after_binding(self):
        return self.single_pattern() if self.accept_whole("@") else None

    def path_pattern(self, pos):
        path = self.path("expression")
        if self.is_punct("!") and self.peek().kind is GROUP:
            self.advance()
            return self.context.expand(MacroCall(pos, path, self.advance(), self.context), "pattern")
        if self.is_group("("):
            return TupleStructPattern(pos, path, self.listed("(", self.pattern))
        if self.is_group("{"):
            rest = False

            def member():
                nonlocal rest
                kept = self.attributes() is not None
                start = self.tok.pos
                if self.accept_whole(".."):
                    rest = True
                    return None
                if (self.tok.kind in (IDENT, LITERAL)) and self.peek().kind is PUNCT and self.peek().text == ":":
                    name = self.advance().text
                    self.advance()
                    found = FieldPattern(start, name, self.pattern())
                else:
                    boxed = self.is_word("box") and self.advance()
                    reference = None
                    if self.accept_word("ref"):
                        reference = "ref mut" if self.accept_word("mut") else "ref"
                    mutable = self.accept_word("mut")
                    name = self.name()
                    inner = BindingPattern(name.pos, name.text, name.mark, reference, mutable)
                    found = FieldPattern(start, name.text, BoxPattern(start, inner) if boxed else inner)
                return found if kept else None
            fields = self.listed("{", member)
            return StructPattern(pos, path, fields, rest)
        return self.after_low(pos, PathExpression(pos, path)) or PathPattern(pos, path)

    # Expressions

    def literal(self):
        token = self.tok
        if token.kind is GROUP and token.delimiter == "" and token.value in ("literal", "expr"):
            self.advance()
            return Parser(token.items, self.context, token.close).pattern_literal()
        if token.kind is IDENT and token.text in ("true", "false"):
            self.advance()
            return Literal(token.pos, "bool", token.text == "true")
        if token.kind is not LITERAL:
            self.unexpected("a literal")
        self.advance()
        kind, value, suffix = token.value
        return Literal(token.pos, kind, value, suffix)

    def whole_expression(self):
        found = self.expression()
        if self.tok.kind is not END:
            self.unexpected("the end of the expression")
        return found

    def starts_expression(self, structs):
        """Whether an expression can begin here, after `return`, `break` or `..`."""
        token = self.tok
        if token.kind is END:
            return False
        if token.kind is GROUP:
            return token.delimiter != "{" or structs
        if token.kind is PUNCT:
            return token.text in ("-", "!", "*", "&", "&&", "|", "||", "<", "<<", "::", "..", "..=", "#")
        return token.kind is not IDENT or not self.is_keyword(token) or token.text not in (
            "as", "else", "in", "where", "impl")

    def expression(self, minimum=0, structs=True):
        """An expression whose operators bind at least as strongly as `minimum`.

        `structs` is false where `{` starts a block, as after `if`.
        """
        token, pos = self.tok, self.tok.pos
        if token.kind is PUNCT and token.text in ("..", "..="):
            self.advance()
            high = self.expression(3, structs) if self.starts_expression(structs) else None
            return Range(pos, None, high, token.text == "..=")
        return self.operators(self.prefix(structs), minimum, structs)

    def operators(self, left, minimum, structs):
        while True:
            token = self.tok
            if token.kind is not PUNCT:
                if token.kind is IDENT and token.text == "as" and token.value != "raw" and minimum <= _AS:
                    self.advance()
                    left = Cast(token.pos, left, self.type(plus=False))
                    continue
                return left
            text = token.text
            binding = _BINARY.get(text)
            if binding is not None:
                if binding < minimum:
                    return left
                self.advance()
                right = self.expression(binding + 1, structs)
                if binding == 5 and self.tok.kind is PUNCT and _BINARY.get(self.tok.text) == 5:
                    self.error("comparison operators cannot be chained")
                left = Binary(token.pos, text, left, right)
            elif text in ("..", "..=") and minimum <= 2:
                self.advance()
                high = self.expression(3, structs) if self.starts_expression(structs) else None
                left = Range(token.pos, left, high, text == "..=")
            elif text == "=" and minimum <= 1:
                self.advance()
                left = Assign(token.pos, left, self.expression(1, structs))
            elif text in _ASSIGNING and minimum <= 1:
                self.advance()
                left = AssignOperator(token.pos, text[:-1], left, self.expression(1, structs))
            else:
                return left

    def prefix(self, structs):
        token, pos = self.tok, self.tok.pos
        if token.kind is PUNCT:
            text = token.text
            if text in ("-", "!", "*"):
                self.advance()
                return Unary(pos, text, self.prefix(structs))
            if text in ("&", "&&"):
                self.accept("&")
                if self.is_word("raw") and (self.is_word("const", self.peek()) or self.is_word("mut", self.peek())) and not (
                        text == "&&"):
                    self.advance()
                    mutable = self.advance().text == "mut"
                    return Borrow(pos, mutable, True, self.prefix(structs))
                if text == "&&":
                    return Borrow(pos, False, False, self.prefix(structs))
                mutable = self.accept_word("mut")
                return Borrow(pos, mutable, False, self.prefix(structs))
            if text == "#":
                self.attributes()
                return self.prefix(structs)
        return self.postfix(self.primary(structs), structs)

    def postfix(self, value, structs=True):
        while True:
            token = self.tok
            if token.kind is PUNCT:
                if token.text == "?":
                    self.advance()
                    value = Try(token.pos, value)
                    continue
                if token.text == ".":
                    self.advance()
                    value = self.member(value)
                    continue
                return value
            if token.kind is GROUP and token.delimiter in ("(", "["):
                if token.delimiter == "(":
                    value = Call(token.pos, value, self.listed("(", self.argument))
                else:
                    self.enter(token)
                    index = self.expression()
                    self.leave()
                    value = Index(token.pos, value, index)
                continue
            return value

    def argument(self):
        kept = self.attributes() is not None
        value = self.unless_removed(kept, self.expression)
        return value if kept else None

    def member(self, base):
        token = self.tok
        if token.kind is LITERAL:
            self.advance()
            if token.value[0] == "float":  # `x.0.1`
                for part in token.text.split("."):
                    if part:
                        base = Field(token.pos, base, part)
                if token.text.endswith("."):
                    return self.member(base)
                return base
            return Field(token.pos, base, token.text)
        if self.is_word("await") and self.edition > 2015:
            self.advance()
            return Await(token.pos, base)
        if token.kind is GROUP and token.delimiter == "" and token.value in ("literal", "expr") and len(token.items) == 1:
            self.advance()
            return Field(token.pos, base, token.items[0].text)
        name = self.name("a member")
        segment = Segment(name.pos, name.text, name.mark)
        if self.is_punct("::"):
            self.advance()
            segment.arguments = self.generic_arguments()
            if not self.is_group("("):
                self.unexpected("`(`")
        if self.is_group("("):
            return MethodCall(name.pos, base, segment, self.listed("(", self.argument))
        return Field(name.pos, base, name.text)

    def primary(self, structs):
        token, pos = self.tok, self.tok.pos
        kind = token.kind
        if kind is LITERAL:
            return self.literal()
        if kind is GROUP:
            if token.delimiter == "":
                if token.value in ("path", "ty"):
                    return self.path_expression(structs)
                if token.value == "block":
                    return self.block()
                self.advance()
                return Parenthesized(pos, Parser(token.items, self.context, token.close).whole_expression())
            if token.delimiter == "(":
                self.enter(token)
                elements, comma = [], False
                while self.tok.kind is not END:
                    value = self.argument()
                    if value is not None:
                        elements.append(value)
                    comma = self.accept(",")
                    if not comma:
                        break
                self.leave()
                if len(elements) == 1 and not comma:
                    return Parenthesized(pos, elements[0])
                return Tuple(pos, elements)
            if token.delimiter == "[":
                return self.array(token)
            return self.block()
        if kind is LIFETIME:
            label = self.advance()
            self.expect(":")
            found = self.primary(True)
            if not isinstance(found, (Block, Loop, While, For)):
                self.error("a label needs a loop or a block", pos)
            found.label = label.text, label.mark
            return found
        if kind is PUNCT:
            if token.text in ("|", "||"):
                return self.closure(structs)
            if token.text in ("<", "<<", "::"):
                return self.path_expression(structs)
            if token.text == "#":
                self.attributes()
                return self.primary(structs)
            self.unexpected("an expression")
        if kind is END or token.value == "raw":
            return self.path_expression(structs) if kind is IDENT else self.unexpected("an expression")
        word = token.text
        method = _WORDS.get(word)
        if method is not None:
            found = method(self, structs)
            if found is not None:
                return found
        return self.path_expression(structs)

    def array(self, token):
        pos = token.pos
        self.enter(token)
        elements = []
        while self.tok.kind is not END:
            value = self.argument()
            if value is not None:
                elements.append(value)
            if self.is_punct(";") and len(elements) == 1:
                self.advance()
                length = Lazy(self.tok.pos, self.items[self.at:], self.context)
                self.items, self.at, self.end = self.stack.pop()
                self.advance()
                return Repeat(pos, elements[0], length)
            if self.tok.kind is not END:
                self.expect(",")
        self.leave()
        return Array(pos, elements)

    def path_expression(self, structs):
        pos = self.tok.pos
        path = self.path("expression")
        if self.is_punct("!") and self.peek().kind is GROUP and self.peek().delimiter:
            self.advance()
            return self.context.expand(MacroCall(pos, path, self.advance(), self.context), "expression")
        if self.is_group("{") and structs and self.names_struct(path):
            return self.struct_expression(pos, path)
        return PathExpression(pos, path)

    def names_struct(self, path):
        """Whether `path { ...` can be a struct expression. A block after a value is an error anyway."""
        items = self.tok.items
        if not items:
            return True
        first, second = items[0], items[1] if len(items) > 1 else None
        if first.kind is PUNCT:
            return first.text in ("..", "#")
        if first.kind is LITERAL:
            return second is not None and second.text == ":"
        return first.kind is IDENT and (second is None or second.kind is PUNCT and second.text in (":", ","))

    def struct_expression(self, pos, path):
        rest, fields = None, []
        self.enter(self.tok)
        while self.tok.kind is not END:
            kept = self.attributes() is not None
            start = self.tok.pos
            if self.accept_whole(".."):
                rest = True if self.tok.kind is END else self.expression()
                break
            name = self.advance()
            if name.kind not in (IDENT, LITERAL):
                self.error("expected the name of a field", name.pos)
            if self.accept_whole(":"):
                value = self.unless_removed(kept, self.expression)
            else:
                value = PathExpression(start, Path(start, [Segment(start, name.text, name.mark)]))
            if kept:
                fields.append(FieldValue(start, name.text, value))
            if self.tok.kind is not END:
                self.expect(",")
        self.leave()
        return StructExpression(pos, path, fields, rest)

    def condition(self):
        return self.expression(structs=False)

    def word_let(self, structs):
        pos = self.advance().pos
        pattern = self.pattern()
        self.expect("=")
        return Let(pos, pattern, None, self.expression(5, False))

    def word_if(self, structs):
        pos = self.advance().pos
        condition = self.condition()
        then, otherwise = self.block(), None
        if self.accept_word("else"):
            otherwise = self.word_if(True) if self.is_word("if") else self.block()
        return If(pos, condition, then, otherwise)

    def word_match(self, structs):
        pos = self.advance().pos
        value, arms = self.condition(), []
        self.enter(self.group("{"))
        self.attributes(inner=True)
        while self.tok.kind is not END:
            kept, start = self.attributes() is not None, self.tok.pos
            pattern, guard, body = self.unless_removed(kept, self.arm)
            if self.tok.kind is not END and not self.accept(",") and not ends_with_block(body):
                self.unexpected("`,`")
            if kept:
                arms.append(Arm(start, pattern, guard, body))
        self.leave()
        return Match(pos, value, arms)

    def arm(self):
        pattern = self.pattern()
        guard = self.expression() if self.accept_word("if") else None
        self.expect("=>")
        self.attributes()
        return pattern, guard, self.statement_expression()

    def statement_expression(self):
        """An expression that ends with its block if it begins with one, as a statement does."""
        if self.is_group("{") or self.is_fragment("block") or self.tok.kind is IDENT and self.tok.value != "raw" and (
                self.tok.text in ("if", "match", "loop", "while", "for", "unsafe")) or self.tok.kind is LIFETIME:
            first = self.primary(True)
            if ends_with_block(first):
                if self.is_punct(".") or self.is_punct("?"):
                    return self.operators(self.postfix(first), 0, True)
                return first
            return self.operators(self.postfix(first), 0, True)
        return self.expression()

    def word_loop(self, structs):
        pos = self.advance().pos
        return Loop(pos, self.block())

    def word_while(self, structs):
        pos = self.advance().pos
        condition = self.condition()
        return While(pos, condition, self.block())

    def word_for(self, structs):
        if self.peek().kind is PUNCT and self.peek().text.startswith("<"):
            return self.closure(structs)
        pos = self.advance().pos
        pattern = self.pattern()
        self.expect_word("in")
        value = self.condition()
        return For(pos, pattern, value, self.block())

    def word_unsafe(self, structs):
        self.advance()
        found = self.block()
        found.kind = "unsafe"
        return found

    def word_const(self, structs):
        after = self.peek()
        if self.is_group("{", after):
            pos = self.advance().pos
            tokens = [self.advance()]
            return Block(pos, [], Lazy(pos, tokens, self.context), "const")
        return self.closure(structs)

    def word_async(self, structs):
        if self.edition == 2015:
            return None
        after = 2 if self.is_word("move", self.peek()) else 1
        if not self.is_group("{", self.peek(after)):
            return self.closure(structs)
        pos = self.advance().pos
        move = self.accept_word("move")
        found = self.block()
        found.pos, found.kind, found.move = pos, "async", move
        return found

    def word_try(self, structs):
        if self.edition == 2015 or not self.is_group("{", self.peek()):
            return None
        pos = self.advance().pos
        found = self.block()
        found.pos, found.kind = pos, "try"
        return found

    def word_return(self, structs):
        pos = self.advance().pos
        return Return(pos, self.expression(1, structs) if self.starts_expression(structs) else None)

    def word_break(self, structs):
        pos = self.advance().pos
        label = None
        if self.tok.kind is LIFETIME and self.peek().text != ":":
            token = self.advance()
            label = token.text, token.mark
        return Break(pos, label, self.expression(1, structs) if self.starts_expression(structs) else None)

    def word_continue(self, structs):
        pos = self.advance().pos
        label = None
        if self.tok.kind is LIFETIME:
            token = self.advance()
            label = token.text, token.mark
        return Continue(pos, label)

    def word_true(self, structs):
        return self.literal()

    def word_underscore(self, structs):
        return Underscore(self.advance().pos)

    def word_builtin(self, structs):
        if self.peek().text != "#":
            return None
        pos = self.advance().pos
        self.advance()
        name = self.name().text
        self.enter(self.group("("))
        if name == "offset_of":
            operands = [self.type()]
            self.expect(",")
            operands += [self.items[self.at:]]
            self.items, self.at, self.end = self.stack.pop()
            self.advance()
            return Builtin(pos, name, operands)
        operands = [self.expression()]
        if self.accept(",") and self.tok.kind is not END:
            operands.append(self.type())
            self.accept(",")
        self.leave()
        return Builtin(pos, name, operands)

    def closure(self, structs):
        pos, kind = self.tok.pos, ""
        lifetimes = self.lifetime_parameters()
        self.accept_word("const")
        if self.accept_word("static"):
            kind = "static"
        if self.accept_word("async"):
            kind = "async"
        move = self.accept_word("move")
        parameters = []
        if not self.accept_whole("||"):
            self.expect("|")
            while not self.is_punct("|"):
                kept, start = self.attributes() is not None, self.tok.pos
                pattern = self.pattern(alternatives=False)
                parameter = ClosureParameter(start, pattern, self.type() if self.accept_whole(":") else None)
                if kept:
                    parameters.append(parameter)
                if not self.accept(","):
                    break
            self.expect("|")
        if self.accept_whole("->"):
            result = self.type(plus=False)
            body = self.block()
        else:
            result, body = None, self.expression(1, structs)
        return Closure(pos, parameters, result, body, move, kind, lifetimes)

    # Blocks

    def block(self):
        """The block ahead. The context gets a scope for its macros and items."""
        if self.is_fragment("expr", "stmt", "block") and len(self.tok.items) == 1:
            token = self.advance()
            return Parser(token.items, self.context, token.close).block()
        token = self.group("{")
        self.enter(token)
        found = self.block_body(token)
        self.leave()
        return found

    def block_body(self, token):
        found, outside = Block(token.pos, [], None, "", None, None, token.close), self.context
        self.context = outside.block(found, self.items)
        self.attributes(inner=True)
        self.statements(found)
        last = found.statements[-1] if found.statements and found.value is None else None
        if isinstance(last, ExpressionStatement) and not last.semicolon:
            found.value = found.statements.pop().expression  # What followed it was removed by `cfg`.
        self.context = outside
        return found

    def statements(self, block):
        statements = block.statements
        while self.tok.kind is not END:
            if self.accept_whole(";"):
                continue
            self.statement(block, statements)

    def finish_value(self, block, statements, expression):
        """`expression` is the value of the block if nothing follows it."""
        if self.accept_whole(";"):
            statements.append(ExpressionStatement(expression.pos, expression, True))
        elif self.tok.kind is END:
            block.value = expression
        elif ends_with_block(expression):
            statements.append(ExpressionStatement(expression.pos, expression, False))
        else:
            self.unexpected("`;` or `}`")

    def statement(self, block, statements):
        attributes = self.attributes()
        kept = attributes is not None and not self.context.crate.removed
        if not kept:
            block, statements = Block(self.tok.pos, []), []
        self.unless_removed(kept, lambda: self.statement_ahead(block, statements, attributes, kept))

    def statement_ahead(self, block, statements, attributes, kept):
        token = self.tok
        if self.is_word("super") and self.peek().text == "let":
            self.advance()
            statements.append(self.let())
            statements[-1].is_super = True
        elif self.is_word("let"):
            statements.append(self.let())
            return
        if self.is_fragment("stmt"):
            self.advance()
            parser = Parser(token.items, self.context, token.close)
            parser.statement(block, statements)
            if self.accept_whole(";") and block.value is not None:
                statements.append(ExpressionStatement(token.pos, block.value, True))
                block.value = None
            elif block.value is not None and self.tok.kind is not END:
                statements.append(ExpressionStatement(token.pos, block.value, False))
                block.value = None
            return
        if self.item_ahead():
            start = self.at
            for item in self.item(attributes or []):
                if kept:
                    self.context = self.context.local_item(item, block, self.items, start, self.at)
                    statements.append(ItemStatement(item.pos, item))
            return
        if token.kind is IDENT or self.is_punct("::"):
            call = self.macro_statement(block, statements, kept)
            if call:
                return
        expression = self.statement_expression()
        self.finish_value(block, statements, expression)

    def let(self):
        pos = self.advance().pos
        pattern = self.pattern()
        type = self.type() if self.accept_whole(":") else None
        value = otherwise = None
        if self.accept_whole("="):
            value = self.expression()
            if self.accept_word("else"):
                otherwise = self.block()
        if self.tok.kind is not END or not self.is_statement_fragment():
            self.expect(";")
        return Let(pos, pattern, type, value, otherwise)

    def is_statement_fragment(self):
        return not self.stack  # `$s:stmt` has no semicolon.

    def macro_statement(self, block, statements, kept):
        """`path! { ... }`, or `path!(...)` before a semicolon or the end: it gives statements."""
        saved = self.save()
        if self.is_keyword(self.tok) and self.tok.text not in _PATH_WORDS:
            return False
        at = 0
        while self.peek(at).kind is IDENT and self.peek(at + 1).text == "::" or self.peek(at).text == "::":
            at += 1
        if self.peek(at).kind is not IDENT or not (
                self.peek(at + 1).kind is PUNCT and self.peek(at + 1).text == "!"):
            return False
        path = self.path("module")
        self.advance()
        name = None
        if self.is_name() and str(path) == "macro_rules":
            name = self.advance()
        if self.tok.kind is not GROUP:
            self.restore(saved)
            return False
        group = self.advance()
        call = MacroCall(path.pos, path, group, self.context, name.text if name else None, name.mark if name else 0)
        if name is not None:
            if kept:
                self.context = self.context.define(call)
                statements.append(ItemStatement(call.pos, call))
            self.accept_whole(";")
            return True
        if group.delimiter != "{" and not self.is_punct(";") and self.tok.kind is not END or (
                group.delimiter == "{" and (self.is_punct(".") or self.is_punct("?"))):
            self.restore(saved)
            return False
        if not kept:
            self.accept_whole(";")
            return True
        semicolon = self.accept_whole(";")
        last = self.tok.kind is END
        self.context = self.context.expand_statements(call, block, statements, semicolon, last)
        return True

    # Items

    def item_ahead(self):
        token = self.tok
        if token.kind is GROUP and token.delimiter == "":
            return token.value in ("item", "vis")
        if token.kind is not IDENT or token.value == "raw":
            return False
        text, after = token.text, self.peek()
        if text in _ITEM_WORDS:
            if text == "impl" or text == "pub":
                return True
            return after.kind in (IDENT, LITERAL) or text in ("use", "extern", "fn") and after.kind is not END
        if text in ("const", "static"):
            return after.kind is IDENT and after.text not in ("move",) and not (
                after.text == "async" and self.peek(2).kind is not IDENT) and not (
                    text == "const" and after.text == "static")
        if text == "unsafe":
            return after.kind is IDENT
        if text == "async":
            return self.edition > 2015 and after.kind is IDENT and after.text in ("fn", "unsafe", "extern")
        if text == "union":
            return after.kind is IDENT and not self.is_keyword(after)
        if text in ("auto", "default", "safe"):
            return after.kind is IDENT and after.text in (
                "trait", "fn", "impl", "type", "const", "unsafe", "async", "extern", "static")
        if text == "macro":
            return after.kind is IDENT
        return False

    def module_body(self):
        """The inner attributes of a module and its items. The attributes are None if one removes the module."""
        attributes = self.attributes(inner=True)
        return attributes, self.items_until_end() if attributes is not None else []

    def items_until_end(self):
        """The items ahead. A macro call stays a `MacroItem` until the names are known."""
        found = []
        while self.tok.kind is not END:
            if self.accept_whole(";"):
                continue
            attributes = self.attributes()
            items = self.item(attributes or [])
            if attributes is not None:
                found += items
        return found

    def visibility(self):
        if self.is_fragment("vis"):
            token = self.advance()
            return Parser(token.items, self.context, token.close).visibility() if token.items else None
        if self.is_word("crate") and self.peek().text != "::":
            pos = self.advance().pos
            return Path(pos, [Segment(pos, "crate")])
        if not self.accept_word("pub"):
            return None
        if self.is_group("("):
            items = self.tok.items
            if len(items) == 1 and items[0].text in ("crate", "self", "super") or items and items[0].text == "in":
                self.enter(self.tok)
                self.accept_word("in")
                path = self.path("module")
                self.leave()
                return path
        return "pub"

    def item(self, attributes):
        """The items that one item means: several for `use a, b` in one declaration never, but none for a macro rule."""
        if self.is_fragment("item"):
            token = self.advance()
            parser = Parser(token.items, self.context, token.close)
            inner = parser.attributes()
            return [] if inner is None else parser.item(attributes + inner)
        pos, start = self.tok.pos, self.save()
        visibility = self.visibility()
        qualifiers, abi = set(), None
        while True:
            token, after = self.tok, self.peek()
            if token.kind is not IDENT or token.value == "raw":
                break
            text = token.text
            if text == "const" and after.kind is IDENT and after.text in (
                    "fn", "unsafe", "async", "extern", "trait", "impl", "auto", "safe") or (
                    text in ("async", "unsafe") and after.kind is IDENT) or (
                    text in ("default", "auto", "safe") and after.kind is IDENT and after.text != "!"
                    and after.kind is IDENT):
                qualifiers.add(text)
                self.advance()
            elif text == "extern" and (after.kind is LITERAL and self.is_word("fn", self.peek(2))
                                       or self.is_word("fn", after)):
                abi = self.abi()
            else:
                break
        token = self.tok
        word = token.text if token.kind is IDENT and token.value != "raw" else ""
        method = _ITEMS.get(word)
        if method is not None:
            common = pos, attributes, visibility
            if word in ("fn",):
                return [self.function(common, frozenset(qualifiers), abi)]
            found = method(self, common, qualifiers)
            if found is not None:
                return found if isinstance(found, list) else [found]
        if visibility is None and not qualifiers and (token.kind is IDENT or self.is_punct("::") or
                                                      self.is_fragment("path")):
            path = self.path("module")
            if self.is_punct("!"):
                self.advance()
                name = self.advance() if self.is_name() else None
                if self.tok.kind is not GROUP:
                    self.unexpected("the arguments of the macro")
                group = self.advance()
                self.accept_whole(";")
                call = MacroCall(pos, path, group, self.context, name.text if name else None, name.mark if name else 0)
                return [MacroItem(pos, attributes, None, "", 0, call)]
        self.restore(start)
        self.unexpected("an item")

    def function(self, common, qualifiers, abi):
        self.expect_word("fn")
        name = self.name("the name of the function")
        found = Fn(*common, name.text, name.mark, self.generics(), None, [], None, None, qualifiers, abi, False,
                   self.context)
        self.enter(self.group("("))
        first = True
        while self.tok.kind is not END:
            kept, start = self.attributes(), self.tok.pos
            receiver = self.receiver() if first else None
            if receiver is not None:
                if kept is not None:
                    found.receiver = receiver
            elif self.accept_whole("..."):
                found.variadic = True
            else:
                parameter = self.parameter(start, found)
                if kept is not None and parameter is not None:
                    parameter.attributes = kept
                    found.parameters.append(parameter)
            first = False
            if self.tok.kind is not END:
                self.expect(",")
        self.leave()
        if self.accept_whole("->"):
            found.result = self.type()
        self.where(found.generics)
        if self.is_group("{"):
            found.body = self.advance()
        elif self.is_fragment("block", "expr"):
            found.body = self.advance().items[0]
        else:
            self.expect(";")
        return found

    def parameter(self, start, function):
        saved = self.save()
        if self.edition == 2015 and not (self.peek().kind is PUNCT and self.peek().text == ":"):
            try:  # The parameter of a method in a trait can lack a name.
                type = self.type()
                if self.tok.kind is END or self.is_punct(","):
                    return Parameter(start, WildPattern(start), type)
            except RustError:
                pass
            self.restore(saved)
        pattern = self.pattern(alternatives=False)
        self.expect(":")
        if self.accept_whole("..."):
            function.variadic = True
            return Parameter(start, pattern, None)
        return Parameter(start, pattern, self.type())

    def receiver(self):
        saved, pos = self.save(), self.tok.pos
        lifetime, reference = None, self.accept("&")
        if reference and self.tok.kind is LIFETIME:
            lifetime = self.advance().text
        mutable = self.accept_word("mut")
        if not self.is_word("self") or self.peek().text == "::":
            self.restore(saved)
            return None
        self.advance()
        type = None
        if not reference and self.accept_whole(":"):
            type = self.type()
        return SelfParameter(pos, reference, mutable, type, lifetime)

    def fields(self):
        """The members in the group ahead, and their shape."""
        if self.is_group("{"):
            def member():
                attributes, pos = self.attributes(), self.tok.pos
                visibility, _ = self.visibility(), self.accept_word("unsafe")
                name = self.name("the name of a field")
                self.expect(":")
                type, default = self.type(), None
                if self.accept_whole("="):
                    default = self.lazy_until(",")
                return None if attributes is None else FieldDefinition(pos, attributes, visibility, name.text, type, default)
            return self.listed("{", member), "named"
        if self.is_group("("):
            number = 0

            def element():
                nonlocal number
                attributes, pos = self.attributes(), self.tok.pos
                visibility = self.visibility()
                type = self.type()
                if attributes is None:
                    return None
                number += 1
                return FieldDefinition(pos, attributes, visibility, str(number - 1), type)
            return self.listed("(", element), "tuple"
        return [], "unit"

    def lazy_until(self, *ends):
        """The expression up to the punctuation `ends` or the end of the group, unread."""
        start, pos = self.at, self.tok.pos
        while self.tok.kind is not END and not (self.tok.kind is PUNCT and self.tok.text in ends):
            self.advance()
        return Lazy(pos, self.items[start:self.at], self.context)

    def item_struct(self, common, qualifiers):
        kind = self.advance().text
        name = self.name()
        generics = self.generics()
        self.where(generics)
        fields, shape = self.fields()
        self.where(generics)
        if shape != "named":
            self.expect(";")
        return Struct(*common, name.text, name.mark, generics, fields, shape, kind)

    def item_union(self, common, qualifiers):
        return self.item_struct(common, qualifiers) if self.is_name(self.peek()) else None

    def item_enum(self, common, qualifiers):
        self.advance()
        name = self.name()
        generics = self.generics()
        self.where(generics)

        def variant():
            attributes, pos = self.attributes(), self.tok.pos
            self.visibility()
            token = self.name("the name of a variant")
            fields, shape = self.fields()
            discriminant = self.lazy_until(",") if self.accept_whole("=") else None
            return None if attributes is None else Variant(pos, attributes, token.text, fields, shape, discriminant)
        return Enum(*common, name.text, name.mark, generics, self.listed("{", variant))

    def item_trait(self, common, qualifiers):
        self.advance()
        name = self.name()
        generics = self.generics()
        found = Trait(*common, name.text, name.mark, generics, [], [], "unsafe" in qualifiers, "auto" in qualifiers,
                      False, "const" in qualifiers)
        if self.accept_whole("="):
            found.alias, found.bounds = True, self.bounds()
            self.where(generics)
            self.expect(";")
            return found
        if self.accept_whole(":"):
            found.bounds = self.bounds()
        self.where(generics)
        found.items = self.members()
        return found

    def members(self):
        self.enter(self.group("{"))
        self.attributes(inner=True)
        found = self.items_until_end()
        self.leave()
        return found

    def generics_ahead(self):
        """Whether the `<` after `impl` starts parameters, and not the path `<T as Trait>::Type`."""
        if not (self.tok.kind is PUNCT and self.tok.text.startswith("<")):
            return False
        first, second = self.peek(), self.peek(2)
        return (first.kind is LIFETIME or first.kind is PUNCT and first.text in (">", "#")
                or self.is_word("const", first)
                or first.kind is IDENT and second.kind is PUNCT and second.text[0] in ">,:=" and second.text != "::")

    def item_impl(self, common, qualifiers):
        self.advance()
        generics = Generics(self.generic_parameters(), []) if self.generics_ahead() else Generics([], [])
        constant = self.accept_word("const") or "const" in qualifiers
        negative = self.is_punct("!") and self.peek().kind is not GROUP and self.accept_whole("!")
        first, trait = self.type(), None
        if self.accept_word("for"):
            if not isinstance(first, PathType):
                self.error("expected a trait", first.pos)
            trait, first = first.path, self.type()
        self.where(generics)
        return Impl(*common, "", 0, generics, trait, first, self.members(), "unsafe" in qualifiers, negative, constant,
                    "default" in qualifiers)

    def item_module(self, common, qualifiers):
        self.advance()
        name = self.name()
        if self.accept_whole(";"):
            return ModuleItem(*common, name.text, name.mark, None, self.context)
        group = self.group("{")
        self.advance()
        return ModuleItem(*common, name.text, name.mark, group, self.context)

    def item_use(self, common, qualifiers):
        self.advance()
        trees = []
        self.use_tree(Path(self.tok.pos, []), trees)
        self.expect(";")
        return Use(*common, "", 0, trees)

    def use_tree(self, prefix, trees):
        pos, path = self.tok.pos, prefix
        if self.is_punct("::") and not prefix.segments:
            self.advance()
            path = Path(pos, [], True)
        while True:
            token = self.tok
            if self.accept_whole("*"):
                trees.append(UseTree(pos, path, None, 0, True))
                return
            if self.is_group("{"):
                self.enter(token)
                while self.tok.kind is not END:
                    self.use_tree(path, trees)
                    if self.tok.kind is not END:
                        self.expect(",")
                self.leave()
                return
            if self.is_fragment("path", "ident"):
                inner = Parser(token.items, self.context, token.close).path("type")
                self.advance()
                path = Path(path.pos, path.segments + inner.segments, path.absolute or inner.absolute, None, 0,
                            path.crate or inner.crate)
            elif token.kind is not IDENT or self.is_keyword(token) and token.text not in _PATH_WORDS:
                self.unexpected("a path")
            elif token.text == "$crate":
                self.advance()
                path = Path(path.pos, [], False, None, 0, token.value)
            elif self.is_word("self") and (path.segments or path.crate):
                self.advance()  # `a::{self}` names `a`.
                break
            else:
                self.advance()
                path = Path(path.pos, path.segments + [Segment(token.pos, token.text, token.mark)], path.absolute,
                            None, 0, path.crate)
            if not self.accept_whole("::"):
                break
        name, mark = path.segments[-1].name if path.segments else "$crate", token.mark
        if self.accept_word("as"):
            token = self.name()
            name, mark = token.text, token.mark
        trees.append(UseTree(pos, path, name, mark))

    def item_extern(self, common, qualifiers):
        if self.is_word("crate", self.peek()):
            self.advance()
            self.advance()
            crate = self.advance()
            name = self.name() if self.accept_word("as") else crate
            self.expect(";")
            return ExternCrate(*common, name.text, name.mark, crate.text)
        abi = self.abi()
        return Foreign(*common, "", 0, abi, self.members(), "unsafe" in qualifiers)

    def item_type(self, common, qualifiers):
        self.advance()
        name = self.name()
        generics = self.generics()
        found = TypeAlias(*common, name.text, name.mark, generics, [], None, "default" in qualifiers)
        if self.accept_whole(":"):
            found.bounds = self.bounds()
        self.where(generics)
        if self.accept_whole("="):
            found.type = self.type()
        self.where(generics)
        self.expect(";")
        return found

    def item_const(self, common, qualifiers):
        self.advance()
        name = self.name()
        generics = self.generics()
        type = self.type() if self.accept_whole(":") else None
        value = self.lazy_until(";") if self.accept_whole("=") else None
        if value is not None:  # A where clause stands after the value.
            for at, token in enumerate(value.tokens):
                if self.is_word("where", token):
                    Parser(value.tokens[at:], self.context).where(generics)
                    value.tokens = value.tokens[:at]
                    break
        self.where(generics)
        self.expect(";")
        return Const(*common, name.text, name.mark, generics, type, value, "default" in qualifiers)

    def item_static(self, common, qualifiers):
        self.advance()
        mutable = self.accept_word("mut")
        name = self.name()
        self.expect(":")
        type = self.type()
        value = self.lazy_until(";") if self.accept_whole("=") else None
        self.expect(";")
        return Static(*common, name.text, name.mark, type, value, mutable, frozenset(qualifiers))

    def item_macro(self, common, qualifiers):
        if self.peek().kind is not IDENT:
            return None
        self.advance()
        name = self.name()
        rules = [self.advance()]
        if rules[0].kind is not GROUP:
            self.error("expected the rules of the macro", rules[0].pos)
        if self.is_group("{") and rules[0].delimiter == "(":
            rules.append(self.advance())
        return MacroDefinition(*common, name.text, name.mark, rules, True, self.context)


_WORDS = {"let": Parser.word_let, "if": Parser.word_if, "match": Parser.word_match, "loop": Parser.word_loop,
          "while": Parser.word_while, "for": Parser.word_for, "unsafe": Parser.word_unsafe,
          "const": Parser.word_const, "async": Parser.word_async, "try": Parser.word_try,
          "return": Parser.word_return, "break": Parser.word_break, "continue": Parser.word_continue,
          "true": Parser.word_true, "false": Parser.word_true, "_": Parser.word_underscore,
          "builtin": Parser.word_builtin, "move": Parser.closure, "static": Parser.closure}
_ITEMS = {"fn": Parser.function, "struct": Parser.item_struct, "union": Parser.item_union, "enum": Parser.item_enum,
          "trait": Parser.item_trait, "impl": Parser.item_impl, "mod": Parser.item_module, "use": Parser.item_use,
          "extern": Parser.item_extern, "type": Parser.item_type, "const": Parser.item_const,
          "static": Parser.item_static, "macro": Parser.item_macro}


def parsed(lazy):
    """The expression of a `Lazy`."""
    if lazy.parsed is None:
        lazy.parsed = Parser(lazy.tokens, lazy.context, lazy.pos).whole_expression()
    return lazy.parsed
