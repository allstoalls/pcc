"""Configuration, macro calls and the built-in macros (Reference: conditional compilation, macros; library: macros)."""
from __future__ import annotations

import os

from .macros import Macro, Skim
from .parser import Parser
from .syntax import *
from .target import LIBRARY_VERSION
from .tokens import (CLOSING, END, GROUP, IDENT, LIFETIME, LITERAL, PUNCT, SOURCES, Group, RustError, Token,
                     Unsupported, literal_text, tokenize)


class Scope:
    """The macros with textual scope: a list of definitions, the last one first.

    `waiting` says that this stands for a call that waits for its macro. As long as `out` is itself, it is not known
    which macros the call defines.
    """
    __slots__ = ("macro", "parent", "waiting", "out")

    def __init__(self, macro, parent, waiting=False):
        self.macro, self.parent, self.waiting, self.out = macro, parent, waiting, self


class Undetermined(RustError):
    """The name depends on a macro call that has not been expanded."""


class Context:
    """Where tokens stand: the crate and the module, the macros in scope, and the edition that they are written in.

    `site` is the place of the outermost macro call around them. It never changes. Every method that would change it
    gives a new context.
    """
    __slots__ = ("crate", "module", "scope", "edition", "site", "depth")

    def __init__(self, crate, module, scope, edition, site, depth=0):
        self.crate, self.module, self.scope = crate, module, scope
        self.edition, self.site, self.depth = edition, site, depth

    def scoped(self, scope):
        return Context(self.crate, self.module, scope, self.edition, self.site, self.depth)

    def at(self, module):
        return Context(self.crate, module, self.scope, self.edition, self.site, self.depth)

    # Configuration

    def configured(self, attributes):
        """The attributes that are active, or None if a `cfg` removes what they stand on."""
        found = []
        for attribute in attributes:
            if attribute.path == "cfg":
                if not self.predicate(_inside(attribute)):
                    return None
            elif attribute.path == "cfg_attr":
                inside = _inside(attribute)
                at = next((n for n, t in enumerate(inside) if t.kind is PUNCT and t.text == ","), len(inside))
                if self.predicate(inside[:at]):
                    parser = Parser(inside[at + 1:], self, attribute.pos)
                    while parser.tok.kind is not END:
                        start = parser.at
                        while parser.tok.kind is not END and not parser.is_punct(","):
                            parser.advance()
                        more = self.configured([parser.attribute(
                            Group("[", parser.items[start:parser.at], attribute.pos, attribute.pos), attribute.pos)])
                        if more is None:
                            return None
                        found += more
                        parser.accept(",")
            else:
                found.append(attribute)
        return found

    def predicate(self, tokens):
        """The value of a configuration predicate."""
        tokens = flat(tokens)
        if not tokens or tokens[0].kind is not IDENT:
            raise RustError("expected a configuration predicate", tokens[0].pos if tokens else 0)
        name, rest = tokens[0].text, tokens[1:]
        if not rest:
            if name in ("true", "false"):
                return name == "true"
            return (name, None) in self.crate.cfg
        if rest[0].kind is GROUP:
            parts, part = [], []
            for token in rest[0].items:
                if token.kind is PUNCT and token.text == ",":
                    parts.append(part)
                    part = []
                else:
                    part.append(token)
            if part:
                parts.append(part)
            if name == "all":
                return all([self.predicate(p) for p in parts])
            if name == "any":
                return any([self.predicate(p) for p in parts])
            if name == "not" and len(parts) == 1:
                return not self.predicate(parts[0])
            if name == "target":
                return all([self.predicate([Token(IDENT, "target_" + p[0].text, p[0].pos), *p[1:]]) for p in parts])
            if name == "version":
                return tuple(map(int, parts[0][0].value[1].split("."))) <= LANGUAGE_VERSION
        elif len(rest) == 2 and rest[0].text == "=" and rest[1].kind is LITERAL and rest[1].value[0] == "string":
            return (name, rest[1].value[1]) in self.crate.cfg
        raise RustError("invalid configuration predicate `" + name + "`", tokens[0].pos)

    # Macros

    def textual(self, name):
        """The macro with textual scope of this name, or None."""
        scope = self.scope
        while scope is not None:
            if scope.waiting:
                if scope.out is scope:
                    raise Undetermined("cannot find the macro `" + name + "`", self.site, "rust.unresolved")
                if scope.out is not scope.parent:
                    scope = scope.out
                    continue
            elif scope.macro.name == name:
                return scope.macro
            scope = scope.parent
        return None

    def macro(self, path):
        """The macro that a path names."""
        from .names import MACROS, resolve
        if len(path.segments) == 1 and path.crate is None and not path.absolute:
            macro = self.textual(path.segments[0].name)
            if macro is not None:
                return macro
        found, _ = resolve(path, MACROS, self.module)
        if not isinstance(found, Macro):
            raise RustError("`" + str(path) + "` is not a macro", path.pos)
        return found

    def early_macro(self, path):
        """The macro if it is known before the crate has been read."""
        if len(path.segments) > 1 or path.crate is not None:
            first = path.crate if path.crate is not None else self.crate.externs.get(path.segments[0].name)
            return self.macro(path) if first not in (None, self.crate) else None
        try:
            return self.textual(path.segments[0].name)
        except Undetermined:
            return None

    def wait(self):
        return self.scoped(Scope(None, self.scope, True))

    def outside(self):
        """The context before the call that this one waits for."""
        return self.scoped(self.scope.parent)

    def define(self, call, attributes=None):
        """The context after `macro_rules! name { ... }`."""
        from .names import Attributes
        attributes = attributes or Attributes([])
        macro = Macro(call.name, [call.tokens], self.crate, False, builtin_name(attributes, call.name), attributes,
                      self.module, call.pos)
        macro.edition = self.edition
        return self.scoped(Scope(macro, self.scope))

    def parser(self, call, macro=None):
        """A parser for what a macro call writes."""
        result = self.run(call, macro or self.macro(call.path))
        if isinstance(result, Parser):
            return result
        raise RustError("`" + str(call.path) + "!` cannot stand here", call.pos)

    def run(self, call, macro):
        """The expansion of a call: a parser for the tokens, or the tree that a built-in macro means."""
        if self.depth > 512:
            raise RustError("recursion limit reached while expanding `" + macro.name + "!`", call.pos)
        site = self.site or call.pos
        if macro.builtin is not None:
            function = BUILTINS.get(macro.builtin)
            if function is None:
                raise Unsupported("the built-in macro `" + macro.builtin + "!`", site)
            result = function(self, call, site)
            if not isinstance(result, list):
                return result
            edition = self.edition
        elif macro.write is not None:
            if macro.kind != "function":
                raise RustError("`" + macro.name + "` is not a macro to call with `!`", call.pos)
            return self.written(macro, [call.tokens.items], call.path)
        else:
            result, edition = macro.expand(call.tokens, site), macro.edition
        return Parser(result, Context(self.crate, self.module, self.scope, edition, site, self.depth + 1), site)

    def written(self, macro, streams, path):
        """A parser for what a procedural macro writes. `path` names it."""
        name = path.segments[-1]
        result = macro.write(streams, Token(IDENT, name.name, name.pos, name.mark), self)
        site = self.site or name.pos
        return Parser(result, Context(self.crate, self.module, self.scope, self.edition, site, self.depth + 1), site)

    def derived(self, macro, item, pos, constant):
        """The items that a built-in derive macro writes, and the context that they stand in."""
        from .derives import derive
        if macro.builtin is None:
            raise RustError("`" + macro.name + "` is not a derive macro", pos)
        context = Context(self.crate, self.module, self.scope, 2021, pos, self.depth + 1)
        found = derive(macro.builtin, item, pos, constant, core_of(self))
        for one in found:
            one.items = Parser(one.items, context, pos).items_until_end()
        return found, context

    def expand(self, call, kind):
        """The tree that a macro call means as an "expression", a "pattern" or a "type"."""
        if self.crate.removed:
            return {"expression": Tuple, "type": TupleType}[kind](call.pos, []) if kind != "pattern" else (
                WildPattern(call.pos))
        result = self.run(call, self.macro(call.path))
        if not isinstance(result, Parser):
            return result
        if kind == "expression":
            if result.tok.kind is END:
                return Tuple(call.pos, [])
            result.attributes()
            found = result.expression()
            result.accept_whole(";")
        elif kind == "pattern":
            found = result.pattern()
        else:
            found = result.type()
        if result.tok.kind is not END:
            result.unexpected("the end of the expansion of `" + str(call.path) + "!`")
        return found

    # Blocks

    def block(self, block, tokens):
        """The context in a block. One with items gets a module of its own, which the blocks in it lead to."""
        for token in tokens:
            if token.kind is IDENT and token.text in _ITEM_WORDS or token.kind is GROUP and token.value == "item":
                return self.items_of(block)
        return self

    def items_of(self, block):
        from .names import Module
        if block.items is None:
            block.items = Module(self.crate, self.module, "{block}", self.module.directory, "block")
        return self if self.module is block.items else self.at(block.items)

    def local_item(self, item, block, tokens, start, end):
        """The context after an item in a block."""
        context = self.items_of(block)
        context = self.crate.add(block.items, item, context, tokens, start, end)
        self.crate.settle()
        return context

    def expand_statements(self, call, block, statements, semicolon, last):
        """Add the statements that a macro call writes to a block."""
        result = self.run(call, self.macro(call.path))
        context = self
        if isinstance(result, Parser):
            result.statements(block)
            context = self.scoped(result.context.scope)
            if result.context.module is not self.module:
                context = context.at(result.context.module)
            value = block.value
        else:
            value = result
        if value is not None:
            block.value = None
            if last and not semicolon:
                block.value = value
            else:
                statements.append(ExpressionStatement(value.pos, value, semicolon))
        return context


_ITEM_WORDS = frozenset("const enum extern fn impl macro mod static struct trait type union use".split())
LANGUAGE_VERSION = tuple(map(int, LIBRARY_VERSION[0].split(".")[:2]))


def builtin_name(attributes, name):
    """What the compiler calls a macro that it implements itself, or None."""
    if "rustc_builtin_macro" not in attributes:
        return None
    words = attributes.words("rustc_builtin_macro")
    return words[0][0] if words else name


def _inside(attribute):
    if not attribute.tokens or attribute.tokens[0].kind is not GROUP:
        raise RustError("`" + attribute.path + "` needs arguments", attribute.pos)
    return attribute.tokens[0].items


def flat(tokens):
    """The tokens without the marks of macro fragments."""
    if not any(t.kind is GROUP and t.delimiter == "" for t in tokens):
        return tokens
    found = []
    for token in tokens:
        if token.kind is GROUP and token.delimiter == "":
            found += flat(token.items)
        else:
            found.append(token)
    return found


# The text of tokens

_CLOSED_LEFT = frozenset((".", ",", ";", "?", ")", "]"))
_CLOSED_RIGHT = frozenset((".", "!", "&", "$", "~", "@", "#"))


def text_of(tokens):
    """What `stringify!` gives: the tokens as they stand in the source, or with the usual spaces."""
    parts, before, end = [], None, None
    for token in tokens:
        fragment = token.kind is GROUP and token.delimiter == ""
        if token.kind is GROUP:
            inside = text_of(token.items)
            text = inside if fragment else (
                "{ " + inside + " }" if token.delimiter == "{" and inside else token.delimiter + inside
                + CLOSING[token.delimiter])
        else:
            text = _spelling(token)
        if before is not None and text and _spaced(before, token, end):
            parts.append(" ")
        parts.append(text)
        before = token
        end = (token.close + 1 if token.kind is GROUP and not fragment else token.pos + len(_spelling(token))
               if not fragment else None)
    return "".join(parts)


def _spelling(token):
    if token.kind is IDENT and token.value == "raw":
        return "r#" + token.text
    if token.kind is LITERAL and token.pos == 0:
        return literal_text(token.value)
    return token.text


def _spaced(before, token, end):
    if end is not None and token.pos and end <= token.pos <= end + 200:
        return end != token.pos
    left, right = before.text, token.text
    if token.kind is PUNCT and right in _CLOSED_LEFT or before.kind is PUNCT and left in _CLOSED_RIGHT:
        return False
    if "::" in (left, right) and PUNCT in (before.kind, token.kind):
        return False
    if token.kind is GROUP and token.delimiter in ("(", "[") and before.kind is IDENT:
        return False
    if token.kind is PUNCT and right in (":", "!") and before.kind is IDENT:
        return False
    return True


# The built-in macros. Each gets the context of the call, the call and the place of the outermost one.

def string_token(text, pos):
    return Token(LITERAL, literal_text(("string", text, "")), pos, 0, ("string", text, ""))


def punct(text, pos):
    return Token(PUNCT, text, pos)


def word(text, pos):
    return Token(IDENT, text, pos)


def _literals(context, call):
    """The arguments of `concat!` and the like, which are literals or macros that write some."""
    parser = Parser(call.tokens.items, context, call.tokens.close)
    found = []
    for value in parser.separated(parser.expression):
        found.append(_literal(value))
    return found


def _literal(value):
    while isinstance(value, Parenthesized):
        value = value.value
    if isinstance(value, Unary) and value.operator == "-" and isinstance(value.operand, Literal):
        inner = value.operand
        return Literal(value.pos, inner.kind, "-" + inner.value if inner.kind == "float" else -inner.value)
    if not isinstance(value, Literal):
        raise RustError("expected a literal", value.pos)
    return value


def _one_string(context, call):
    values = _literals(context, call)
    if not values or values[0].kind != "string":
        raise RustError("`" + str(call.path) + "!` needs a string", call.pos)
    return values[0].value


def _concat(context, call, site):
    parts = []
    for literal in _literals(context, call):
        kind, value = literal.kind, literal.value
        if kind in ("bytes", "byte", "c string"):
            raise RustError("cannot concatenate a byte string literal", literal.pos)
        parts.append(chr(value) if kind == "char" else ("true" if value else "false") if kind == "bool" else str(value))
    return [string_token("".join(parts), site)]


def _concat_bytes(context, call, site):
    parser, parts = Parser(call.tokens.items, context, call.tokens.close), []

    def add(value):
        if isinstance(value, Array):
            for element in value.elements:
                add(element)
            return
        literal = _literal(value)
        parts.append(literal.value if literal.kind == "bytes" else bytes((literal.value,)))
    for value in parser.separated(parser.expression):
        add(value)
    value = b"".join(parts)
    return [Token(LITERAL, repr(value), site, 0, ("bytes", value, ""))]


def _stringify(context, call, site):
    return [string_token(text_of(call.tokens.items), site)]


def _compile_error(context, call, site):
    raise RustError(_one_string(context, call), site)


def _line(context, call, site):
    return [Token(LITERAL, "", site, 0, ("integer", SOURCES.find(site)[1], "u32"))]


def _column(context, call, site):
    return [Token(LITERAL, "", site, 0, ("integer", SOURCES.find(site)[2], "u32"))]


def _file(context, call, site):
    return [string_token(SOURCES.find(site)[0], site)]


def _module_path(context, call, site):
    return [string_token(context.module.normal.path(), site)]


def _cfg(context, call, site):
    items = call.tokens.items
    if items and items[-1].text == ",":
        items = items[:-1]
    return [word("true" if context.predicate(items) else "false", site)]


def _cfg_select(context, call, site):
    items, at = call.tokens.items, 0
    if len(items) == 1 and items[0].kind is GROUP and items[0].delimiter == "{":
        items = items[0].items
    while at < len(items):
        start = at
        while at < len(items) and not (items[at].kind is PUNCT and items[at].text == "=>"):
            at += 1
        rule, at = items[start:at], at + 1
        if at < len(items) and items[at].kind is GROUP and items[at].delimiter == "{":
            body, at = items[at].items, at + 1
        else:
            parser = Parser(items, Skim(context.edition))
            parser.at, parser.tok = at, items[at]
            parser.expression()
            body, at = items[at:parser.at], parser.at
        if at < len(items) and items[at].text == "," and items[at].kind is PUNCT:
            at += 1
        if len(rule) == 1 and rule[0].text == "_" or context.predicate(rule):
            return body
    raise RustError("no rule of `cfg_select!` applies", site)


def _path_of(context, call, site):
    name = _one_string(context, call)
    return name if os.path.isabs(name) else os.path.join(os.path.dirname(SOURCES.find(call.pos)[0]), name)


def _include(context, call, site):
    name = _path_of(context, call, site)
    try:
        with open(name, encoding="utf-8") as stream:
            return tokenize(name, stream.read())
    except OSError as error:
        raise RustError("cannot read `" + name + "`: " + str(error), site) from None


def _include_str(context, call, site):
    name = _path_of(context, call, site)
    try:
        with open(name, encoding="utf-8", newline="") as stream:
            return [string_token(stream.read(), site)]
    except OSError as error:
        raise RustError("cannot read `" + name + "`: " + str(error), site) from None


def _include_bytes(context, call, site):
    name = _path_of(context, call, site)
    try:
        with open(name, "rb") as stream:
            return [punct("&", site), punct("*", site), Token(LITERAL, "", site, 0, ("bytes", stream.read(), ""))]
    except OSError as error:
        raise RustError("cannot read `" + name + "`: " + str(error), site) from None


def _env(context, call, site):
    values = _literals(context, call)
    value = context.crate.env.get(values[0].value)
    if value is None:
        raise RustError(values[1].value if len(values) > 1 else
                        "environment variable `" + values[0].value + "` is not defined at compile time", site)
    return [string_token(value, site)]


def crate_path(crate, names, pos):
    """The tokens of `$crate::a::b`."""
    found = [Token(IDENT, "$crate", pos, 0, crate)]
    for name in names.split("::"):
        found += [punct("::", pos), word(name, pos)]
    return found


def core_of(context):
    return context.crate.externs.get("core", context.crate)


def _option_env(context, call, site):
    value = context.crate.env.get(_literals(context, call)[0].value)
    core = core_of(context)
    if value is None:
        kind = [punct("&", site), Token(LIFETIME, "'static", site), word("str", site)]
        return [*crate_path(core, "option::Option::None", site), punct("::", site), punct("<", site), *kind,
                punct(">", site)]
    return [*crate_path(core, "option::Option::Some", site), Group("(", [string_token(value, site)], site, site)]


def _panicking(crate_name, what):
    """`panic!` and `unreachable!` mean another macro in each edition."""
    def expand(context, call, site):
        crate = core_of(context)
        if crate_name == "std":
            crate = context.crate.externs.get("std", context.crate)
        year = "2021" if context.edition >= 2021 else "2015"
        return [*crate_path(crate, "panic::" + what + "_" + year, site), punct("!", site), call.tokens]
    return expand


def _assert(context, call, site):
    parser = Parser(call.tokens.items, Skim(context.edition), call.tokens.close)
    parser.expression()
    condition, rest = call.tokens.items[:parser.at], []
    if parser.accept(","):
        rest = call.tokens.items[parser.at:]
    core = core_of(context)
    if rest:
        year = "2021" if context.edition >= 2021 else "2015"
        failed = [*crate_path(core, "panic::panic_" + year, site), punct("!", site), Group("(", rest, site, site)]
    else:
        message = "assertion failed: " + text_of(condition)
        failed = [*crate_path(core, "panicking::panic", site), Group("(", [string_token(message, site)], site, site)]
    return [word("if", site), punct("!", site), Group("", condition, call.tokens.pos, call.tokens.close, "expr"),
            Group("{", failed, site, site)]


def _type_ascribe(context, call, site):
    parser = Parser(call.tokens.items, context, call.tokens.close)
    value = parser.expression()
    parser.expect(",")
    return Builtin(site, "type_ascribe", [value, parser.type()])


def _pattern_type(context, call, site):
    parser = Parser(call.tokens.items, context, call.tokens.close)
    base = parser.type()
    parser.expect_word("is")
    return PatternType(site, base, parser.type_pattern())


def _deref(context, call, site):
    parser = Parser(call.tokens.items, context, call.tokens.close)
    return DerefPattern(site, parser.pattern())


def _assembly(name):
    def expand(context, call, site):
        from .assembly import expand
        return expand(name, Parser(call.tokens.items, context, call.tokens.close), site)
    return expand


def _global_assembly(context, call, site):
    raise Unsupported("`global_asm!`", site)


# Format strings

@node
class Placeholder:
    """`{argument:options}`. A width or a precision is a number, or ("argument", index)."""
    pos: int
    argument: int
    trait: str
    fill: str = " "
    align: str = ""
    sign: str = ""
    alternate: bool = False
    zero: bool = False
    hexadecimal: str = ""
    width: object = None
    precision: object = None


_TRAITS = {"": "display", "?": "debug", "x": "lower_hex", "X": "upper_hex", "o": "octal", "b": "binary",
           "e": "lower_exp", "E": "upper_exp", "p": "pointer"}


def _format(newline=False, constant=False):
    def expand(context, call, site):
        items = call.tokens.items
        parser = Parser(items, context, call.tokens.close)
        if parser.tok.kind is END:
            raise RustError("requires at least a format string argument", site)
        start = parser.tok
        template = parser.expression()
        while start.kind is GROUP and start.delimiter == "" and len(start.items) == 1:
            start = start.items[0]
        mark = start.mark if start.kind is LITERAL else None
        while isinstance(template, (Parenthesized, Block)):
            template = template.value
        if not isinstance(template, Literal) or template.kind != "string":
            raise RustError("the format argument must be a string literal", template.pos)
        arguments, names = [], {}
        while parser.accept(",") and parser.tok.kind is not END:
            if parser.tok.kind is IDENT and parser.peek().kind is PUNCT and parser.peek().text == "=":
                name = parser.advance().text
                parser.advance()
                if name in names:
                    raise RustError("duplicate argument named `" + name + "`", parser.tok.pos)
                names[name] = len(arguments)
            elif names:
                raise RustError("positional arguments cannot follow named arguments", parser.tok.pos)
            arguments.append(parser.expression())
        if parser.tok.kind is not END:
            parser.unexpected("`,`")
        text = template.value + "\n" if newline else template.value
        return _Template(text, arguments, names, template.pos, mark, site, constant).read()
    return expand


class _Template:
    """A reader of a format string."""

    def __init__(self, text, arguments, names, pos, mark, site, constant):
        self.text, self.arguments, self.names, self.pos, self.mark = text, arguments, names, pos, mark
        self.site, self.constant = site, constant
        self.positional, self.next, self.used = len(arguments), 0, set()

    def error(self, message):
        raise RustError("invalid format string: " + message, self.pos)

    def read(self):
        text, at, pieces, literal, count = self.text, 0, [], [], len(self.arguments)
        while at < len(text):
            c = text[at]
            if c in "{}" and text[at + 1:at + 2] == c:
                literal.append(c)
                at += 2
            elif c == "{":
                end = text.find("}", at)
                # The fill can be a brace: `{:}>3}`.
                if end >= 0 and text[at + 1:end].endswith(":") and text[end + 1:end + 2] in ("<", "^", ">"):
                    end = text.find("}", end + 1)
                if end < 0:
                    self.error("expected `}` but the string was terminated")
                if literal:
                    pieces.append("".join(literal))
                    literal = []
                pieces.append(self.placeholder(text[at + 1:end]))
                at = end + 1
            elif c == "}":
                self.error("unmatched `}` found")
            else:
                stop = at
                while stop < len(text) and text[stop] not in "{}":
                    stop += 1
                literal.append(text[at:stop])
                at = stop
        if literal:
            pieces.append("".join(literal))
        unused = [n for n in range(count) if n not in self.used]
        if unused:
            raise RustError("the format string does not use this argument", self.arguments[unused[0]].pos)
        found = FormatArguments(self.site, pieces, self.arguments)
        return found

    def named(self, name):
        index = self.names.get(name)
        if index is None:
            if self.mark is None:
                self.error("there is no argument named `" + name + "`")
            index = self.names[name] = len(self.arguments)
            path = Path(self.pos, [Segment(self.pos, name, self.mark)])
            self.arguments.append(PathExpression(self.pos, path))
        self.used.add(index)
        return index

    def numbered(self, index):
        if index >= self.positional and index not in self.names.values() or index >= len(self.arguments):
            self.error("it refers to the argument %d, but there are %d" % (index, self.positional))
        self.used.add(index)
        return index

    def count(self, text):
        """A width or a precision at the start of `text`, and what follows it."""
        at = 0
        while at < len(text) and (text[at].isalnum() or text[at] == "_"):
            at += 1
        if at and text[at:at + 1] == "$":
            name = text[:at]
            index = self.numbered(int(name)) if name.isdigit() else self.named(name)
            return ("argument", index), text[at + 1:]
        digits = 0
        while digits < len(text) and text[digits].isdigit():
            digits += 1
        return (int(text[:digits]) if digits else None), text[digits:]

    def placeholder(self, text):
        name, colon, options = text.partition(":")
        name = name.strip()
        found = Placeholder(self.pos, 0, "")
        if colon:
            options = options.rstrip()
            if options[1:2] and options[1] in "<^>":
                found.fill, found.align, options = options[0], options[1], options[2:]
            elif options[:1] and options[0] in "<^>":
                found.align, options = options[0], options[1:]
            if options[:1] and options[0] in "+-":
                found.sign, options = options[0], options[1:]
            if options[:1] == "#":
                found.alternate, options = True, options[1:]
            if options[:1] == "0" and options[1:2] != "$":
                found.zero, options = True, options[1:]
            found.width, options = self.count(options)
            if options[:1] == ".":
                if options[1:2] == "*":
                    found.precision, options = ("argument", self.numbered(self.next)), options[2:]
                    self.next += 1
                else:
                    found.precision, options = self.count(options[1:])
            if options in ("x?", "X?"):
                found.hexadecimal, options = options[0], "?"
            if options not in _TRAITS:
                self.error("unknown format trait `" + options + "`")
            found.trait = _TRAITS[options]
        else:
            found.trait = "display"
        if not name:
            found.argument = self.numbered(self.next)
            self.next += 1
        else:
            found.argument = self.numbered(int(name)) if name.isdigit() else self.named(name)
        return found


BUILTINS = {
    "concat": _concat, "concat_bytes": _concat_bytes, "stringify": _stringify, "compile_error": _compile_error,
    "line": _line, "column": _column, "file": _file, "module_path": _module_path, "cfg": _cfg,
    "cfg_select": _cfg_select, "include": _include, "include_str": _include_str, "include_bytes": _include_bytes,
    "env": _env, "option_env": _option_env, "core_panic": _panicking("core", "panic"),
    "std_panic": _panicking("std", "panic"), "unreachable": _panicking("core", "unreachable"), "assert": _assert,
    "format_args": _format(), "const_format_args": _format(constant=True), "format_args_nl": _format(newline=True),
    "type_ascribe": _type_ascribe, "pattern_type": _pattern_type, "deref": _deref, "asm": _assembly("asm"),
    "naked_asm": _assembly("naked_asm"), "global_asm": _global_assembly,
}
