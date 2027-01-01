"""`macro_rules!` and `macro`: matching, transcription and hygiene (Reference: macros by example).

A matcher is a small program. All ways to match advance over the input together, as in rustc, so that a macro means the
same here: a fragment is parsed only when it is the one way to go on, and an error in it is an error of the call.
"""
from __future__ import annotations

from .parser import KEYWORDS, Parser
from .syntax import Tuple, WildPattern
from .tokens import END, GROUP, IDENT, LIFETIME, LITERAL, PUNCT, Group, RustError, Token

# Hygiene. A mark is the number of (the mark that the token had in the macro, the expansion that copied it).
_MARKS, _NUMBERS = [None], {}


class Expansion:
    """One use of a macro. It gives the names that the macro wrote their marks."""
    __slots__ = ("macro", "marks")

    def __init__(self, macro):
        self.macro, self.marks = macro, {}

    def mark(self, old):
        new = self.marks.get(old)
        if new is None:
            _MARKS.append((old, self))
            new = self.marks[old] = len(_MARKS) - 1
        return new


def outer_mark(mark):
    """The mark in the macro that wrote the name, and that macro."""
    old, expansion = _MARKS[mark]
    return old, expansion.macro


class Skim:
    """A context for finding where a fragment ends: nothing is expanded or removed."""
    __slots__ = ("edition", "removed")

    def __init__(self, edition):
        self.edition, self.removed = edition, 0

    @property
    def crate(self):
        return self

    def configured(self, attributes):
        return attributes

    def block(self, block, tokens):
        return self

    def define(self, call):
        return self

    def local_item(self, item, block, tokens, start, end):
        return self

    def expand(self, call, kind):
        return WildPattern(call.pos) if kind == "pattern" else Tuple(call.pos, [])

    def expand_statements(self, call, block, statements, semicolon, last):
        return self


# Matchers

TOKEN, OPEN, CLOSE, VARIABLE, REPEAT, AGAIN, DONE = range(7)
_FRAGMENTS = frozenset("""block expr expr_2021 ident item lifetime literal meta pat pat_param path stmt tt ty vis""".split())


def _compile_matcher(items, program, names):
    at, count = 0, len(items)
    while at < count:
        token = items[at]
        at += 1
        if token.kind is GROUP and token.delimiter:
            program.append((OPEN, token.delimiter))
            _compile_matcher(token.items, program, names)
            program.append((CLOSE,))
        elif token.kind is PUNCT and token.text == "$" and at < count and items[at].kind is GROUP and (
                items[at].delimiter == "("):
            inside, own = items[at], []
            at += 1
            separator, operator = None, items[at] if at < count else None
            if operator is not None and not (operator.kind is PUNCT and operator.text in ("*", "+", "?")):
                separator = operator
                at += 1
                operator = items[at] if at < count else None
            if operator is None or operator.text not in ("*", "+", "?"):
                raise RustError("expected one of `*`, `+` or `?` after the repetition", inside.close)
            at += 1
            start = len(program)
            program.append(None)
            _compile_matcher(inside.items, program, own)
            program.append((AGAIN, start + 1, operator.text, separator))
            program[start] = (REPEAT, len(program), operator.text, tuple(own))
            names += own
        elif token.kind is PUNCT and token.text == "$" and at < count and items[at].kind is IDENT and (
                items[at].text != "crate"):
            if at + 2 >= count or items[at + 1].text != ":" or items[at + 2].kind is not IDENT:
                raise RustError("missing fragment specifier of `$" + items[at].text + "`", items[at].pos)
            name, kind = items[at].text, items[at + 2].text
            if kind not in _FRAGMENTS:
                raise RustError("invalid fragment specifier `" + kind + "`", items[at + 2].pos)
            at += 3
            program.append((VARIABLE, name, kind))
            names.append(name)
        else:
            program.append((TOKEN, token.kind, token.text))


_EXPRESSION_WORDS = frozenset("""async break const continue false for if loop match move return true unsafe while static
self Self super crate""".split())
_TYPE_WORDS = frozenset("for impl fn unsafe extern dyn self Self super crate".split())
_PATH_WORDS = frozenset(("self", "Self", "super", "crate"))
_EXPRESSION_MARKS = frozenset(("!", "-", "*", "|", "||", "&", "&&", "..", "...", "..=", "<", "<<", "::", "#"))
_TYPE_MARKS = frozenset(("!", "*", "&", "&&", "?", "<", "<<", "::"))
_PATTERN_MARKS = frozenset(("&", "&&", "-", "..", "...", "..=", "::", "<", "<<"))


def _word(token, allowed):
    return token.value == "raw" or token.text not in KEYWORDS or token.text in allowed


def _may_start(kind, token, edition):
    """Whether a fragment of this kind can begin with the token."""
    what, text = token.kind, token.text
    if kind == "tt":
        return what is not END
    if kind in ("item", "stmt"):
        return what is not END
    if kind == "ident":
        return what is IDENT and text != "_" and text != "$crate"
    if kind == "lifetime":
        return what is LIFETIME
    if what is END:
        return False
    if what is GROUP and text == "":
        fragment = token.value
        if kind == "vis":
            return True
        if kind in ("expr", "expr_2021"):
            return fragment in ("expr", "literal", "path", "block", "ty")
        if kind == "literal":
            return fragment == "literal"
        if kind in ("pat", "pat_param"):
            return fragment in ("pat", "pat_param", "literal", "expr", "path", "ty")
        return fragment == kind or kind == "ty" and fragment == "path" or kind == "path" and fragment == "ty"
    if kind == "vis":
        return what in (IDENT, LIFETIME) or what is PUNCT and (text == "," or text in _TYPE_MARKS) or (
            what is GROUP and text in "([")
    if kind == "block":
        return what is GROUP and text == "{"
    if kind in ("expr", "expr_2021"):
        if what is IDENT:
            if text == "_":
                return kind == "expr" and edition >= 2024
            return _word(token, _EXPRESSION_WORDS) or text == "$crate"
        return what in (LITERAL, LIFETIME, GROUP) or text in _EXPRESSION_MARKS
    if kind == "literal":
        return what is LITERAL or what is PUNCT and text == "-" or what is IDENT and text in ("true", "false")
    if kind == "ty":
        return (what is IDENT and _word(token, _TYPE_WORDS) or what is LIFETIME or what is GROUP and text in "(["
                or what is PUNCT and text in _TYPE_MARKS)
    if kind in ("path", "meta"):
        return what is IDENT and _word(token, _PATH_WORDS) or what is PUNCT and (
            text == "::" or kind == "path" and text in ("<", "<<"))
    if what is IDENT:
        return _word(token, _PATH_WORDS | {"ref", "mut", "true", "false", "const"})
    return what is LITERAL or what is GROUP and text in "([" or what is PUNCT and (
        text in _PATTERN_MARKS or text == "|" and kind == "pat" and edition >= 2021)


def _parse_fragment(kind, parser):
    if kind == "expr" or kind == "expr_2021":
        parser.attributes()
        parser.expression()
    elif kind == "ty":
        parser.type()
    elif kind == "path":
        parser.path("type")
    elif kind == "pat":
        parser.pattern(alternatives=parser.edition >= 2021)
    elif kind == "pat_param":
        parser.pattern(alternatives=False)
    elif kind == "literal":
        parser.pattern_literal()
    elif kind == "vis":
        parser.visibility()
    elif kind == "block":
        parser.advance()
    elif kind == "meta":
        if parser.is_fragment("meta") or parser.is_word("unsafe") and parser.advance():
            parser.advance()
            return
        parser.path("module")
        if parser.tok.kind is GROUP and parser.tok.delimiter:
            parser.advance()
        elif parser.accept_whole("="):
            parser.expression()
    elif kind == "item":
        parser.attributes()
        parser.item([])
    else:  # A statement without its semicolon.
        parser.attributes()
        if parser.is_word("let"):
            parser.advance()
            parser.pattern()
            if parser.accept_whole(":"):
                parser.type()
            if parser.accept_whole("="):
                parser.expression()
                if parser.accept_word("else"):
                    parser.block()
        elif parser.item_ahead():
            parser.item([])
        else:
            parser.expression()


class Mismatch(Exception):
    """The input does not have the form of a rule. It names the token that no way to match accepts."""

    def __init__(self, token):
        self.token = token


def match(program, group, edition):
    """What the variables of a matcher stand for. A repeated one has a list."""
    items, at, stack = group.items, 0, []
    end = Token(END, "", group.close)
    skim = Skim(edition)
    threads = [(0, None)]
    while True:
        token = items[at] if at < len(items) else end
        kind, text = token.kind, token.text
        waiting, following, finished, seen = [], [], None, threads
        while seen:
            pc, events = seen.pop()
            while True:
                step = program[pc]
                what = step[0]
                if what == TOKEN:
                    if kind is step[1] and text == step[2]:
                        following.append((pc + 1, events))
                elif what == VARIABLE:
                    if _may_start(step[2], token, edition):
                        waiting.append((pc, events))
                elif what == OPEN:
                    if kind is GROUP and text == step[1]:
                        following.append((pc + 1, events))
                elif what == CLOSE:
                    if kind is END:
                        following.append((pc + 1, events))
                elif what == REPEAT:
                    events = (("begin", step[3]), events)
                    if step[2] != "+":
                        seen.append((step[1], (("end",), events)))
                    events = (("next",), events)
                    pc += 1
                    continue
                elif what == AGAIN:
                    _, start, operator, separator = step
                    if operator != "?":
                        if separator is None:
                            seen.append((start, (("next",), events)))
                        elif kind is separator.kind and text == separator.text:
                            following.append((start, (("next",), events)))
                    events = (("end",), events)
                    pc += 1
                    continue
                elif kind is END and not stack:
                    if finished is not None:
                        raise RustError("the macro can match its input in several ways", token.pos)
                    finished = events
                    if finished is None:
                        finished = ()
                break
        if finished is not None:
            return _bindings(finished)
        if waiting and (following or len(waiting) > 1):
            raise RustError("local ambiguity when calling the macro: several ways to parse", token.pos)
        if waiting:
            pc, events = waiting[0]
            _, name, fragment = program[pc]
            if fragment in ("tt", "ident", "lifetime"):
                value = token
                at += 1
            else:
                parser = Parser(items, skim, end.pos)
                parser.at, parser.tok = at, token
                _parse_fragment(fragment, parser)
                used = items[at:parser.at]
                if parser.at < len(items) and parser.tok is not items[parser.at]:  # It took the first half of `>>`.
                    whole, rest = items[parser.at], parser.tok
                    used.append(Token(PUNCT, whole.text[:-len(rest.text)], whole.pos, whole.mark))
                    items, at = [rest, *items[parser.at + 1:]], 0
                else:
                    at = parser.at
                value = Group("", used, token.pos, used[-1].pos if used else token.pos,
                              "expr" if fragment == "expr_2021" else fragment)
            threads = [(pc + 1, (("value", name, value), events))]
        elif following:
            threads = following
            if kind is GROUP:
                stack.append((items, at + 1, end))
                items, at, end = token.items, 0, Token(END, "", token.close)
            elif kind is END:
                items, at, end = stack.pop()
            else:
                at += 1
        else:
            raise Mismatch(token)


def _bindings(events):
    order = []
    while events:
        event, events = events
        order.append(event)
    found = {}
    enclosing = []
    for event in reversed(order):
        what = event[0]
        if what == "value":
            found[event[1]] = event[2]
        elif what == "begin":
            enclosing.append((found, event[1], []))
            found = None
        elif what == "next":
            if found is not None:
                enclosing[-1][2].append(found)
            found = {}
        else:
            outside, names, rounds = enclosing.pop()
            if found is not None:
                rounds.append(found)
            for name in names:
                outside[name] = [r[name] for r in rounds]
            found = outside
    return found


# Transcription

COPY, INNER, INSERT, REPETITION, CRATE, COUNT, INDEX, LENGTH, IGNORE, CONCAT = range(10)


def _own_macros(items):
    """The body under `#[macro_export(local_inner_macros)]`: `name!` in it means `$crate::name!`."""
    out = []
    for at, token in enumerate(items):
        if token.kind is GROUP:
            token = Group(token.delimiter, _own_macros(token.items), token.pos, token.close, token.value)
        elif token.kind is IDENT and token.text != "macro_rules" and at + 1 < len(items) and (
                items[at + 1].kind is PUNCT and items[at + 1].text == "!") and (
                at == 0 or items[at - 1].text not in ("::", "$")):
            out += [Token(PUNCT, "$", token.pos), Token(IDENT, "crate", token.pos), Token(PUNCT, "::", token.pos)]
        out.append(token)
    return out


def _compile_body(items, names):
    """The steps to write a body, and the variables that it uses."""
    steps, used, at, count = [], [], 0, len(items)
    while at < count:
        token = items[at]
        at += 1
        if token.kind is GROUP:
            inner, own = _compile_body(token.items, names)
            steps.append((INNER, token, inner))
            used += own
            continue
        if not (token.kind is PUNCT and token.text == "$" and at < count):
            steps.append((COPY, token))
            continue
        after = items[at]
        if after.kind is IDENT and after.text in names:
            steps.append((INSERT, after.text, after.pos))
            used.append(after.text)
            at += 1
        elif after.kind is IDENT and after.text == "crate":
            steps.append((CRATE,))
            at += 1
        elif after.kind is PUNCT and after.text == "$":
            steps.append((COPY, after))
            at += 1
        elif after.kind is GROUP and after.delimiter == "(":
            separator, operator = None, items[at + 1] if at + 1 < count else None
            at += 2
            if operator is not None and not (operator.kind is PUNCT and operator.text in ("*", "+", "?")):
                separator, operator = operator, items[at] if at < count else None
                at += 1
            if operator is None or operator.text not in ("*", "+", "?"):
                raise RustError("expected one of `*`, `+` or `?` after the repetition", after.close)
            inner, own = _compile_body(after.items, names)
            steps.append((REPETITION, inner, separator, tuple(dict.fromkeys(own)), after.pos))
            used += own
        elif after.kind is GROUP and after.delimiter == "{":
            steps.append(_metavariable(after, names, used))
            at += 1
        else:
            steps.append((COPY, token))
    return steps, used


def _metavariable(group, names, used):
    """`${count(x)}` and the like."""
    items = group.items
    if len(items) != 2 or items[1].kind is not GROUP:
        raise RustError("expected a metavariable expression", group.pos)
    what, arguments = items[0].text, [t for t in items[1].items if not (t.kind is PUNCT and t.text in ("$", ","))]
    if what in ("count", "ignore"):
        name = arguments[0].text
        if name not in names:
            raise RustError("`" + name + "` is not a variable of this macro", group.pos)
        if what == "ignore":
            used.append(name)
            return IGNORE,
        return COUNT, name, arguments[1].value[1] if len(arguments) > 1 else None
    if what in ("index", "len"):
        return INDEX if what == "index" else LENGTH, arguments[0].value[1] if arguments else 0
    if what == "concat":
        used += [t.text for t in arguments if t.kind is IDENT and t.text in names]
        return CONCAT, arguments
    raise RustError("unknown metavariable expression `" + what + "`", group.pos)


def _count(value, depth):
    if not isinstance(value, list):
        return 1
    return len(value) if depth == 0 else sum(_count(v, None if depth is None else depth - 1) for v in value)


class _Transcriber:
    __slots__ = ("crate", "mark", "site", "rounds")

    def __init__(self, macro, site):
        self.crate, self.mark, self.site, self.rounds = macro.crate, Expansion(macro).mark, site, []

    def write(self, steps, values, out):
        site = self.site
        for step in steps:
            what = step[0]
            if what == COPY:
                token = step[1]
                kind = token.kind
                mark = self.mark(token.mark) if kind is not PUNCT and token.text != "$crate" else 0
                out.append(Token(kind, token.text, site, mark, token.value))
            elif what == INSERT:
                value = values[step[1]]
                if isinstance(value, list):
                    raise RustError("variable `" + step[1] + "` is still repeating at this depth", site)
                out.append(value)
            elif what == INNER:
                inside = []
                self.write(step[2], values, inside)
                group = step[1]
                out.append(Group(group.delimiter, inside, site, site, group.value))
            elif what == REPETITION:
                self.repeat(step, values, out)
            elif what == CRATE:
                out.append(Token(IDENT, "$crate", site, 0, self.crate))
            elif what == CONCAT:
                parts = []
                for token in step[1]:
                    value = values.get(token.text, token) if token.kind is IDENT else token
                    parts.append(value.value[1] if value.kind is LITERAL and value.value[0] == "string" else value.text)
                out.append(Token(IDENT, "".join(parts), site, self.mark(0)))
            elif what == COUNT:
                self.number(_count(values[step[1]], step[2]), out)
            elif what != IGNORE:
                if step[1] >= len(self.rounds):
                    raise RustError("this metavariable expression is outside of a repetition", site)
                self.number(self.rounds[-1 - step[1]][what == LENGTH], out)

    def number(self, value, out):
        out.append(Token(LITERAL, str(value), self.site, 0, ("integer", value, "")))

    def repeat(self, step, values, out):
        _, inner, separator, names, pos = step
        repeated = [n for n in names if isinstance(values[n], list)]
        if not repeated:
            raise RustError("this repetition has no variable that repeats", pos)
        count = len(values[repeated[0]])
        for name in repeated[1:]:
            if len(values[name]) != count:
                raise RustError("`" + repeated[0] + "` repeats %d times, but `" % count + name
                                + "` repeats %d times" % len(values[name]), self.site)
        self.rounds.append(None)
        for index in range(count):
            if index and separator is not None:
                out.append(Token(separator.kind, separator.text, self.site, 0, separator.value))
            self.rounds[-1] = index, count
            self.write(inner, {**values, **{n: values[n][index] for n in repeated}}, out)
        self.rounds.pop()


class Macro:
    """A macro by example, or the name of a built-in one. `rules` is the group that declares it."""
    kind, helpers = "function", ()
    write = None  # What runs a procedural macro.

    def __init__(self, name, rules, crate, declared=False, builtin=None, attributes=(), module=None, pos=0):
        self.name, self.source, self.crate, self.declared = name, rules, crate, declared
        self.builtin, self.attributes, self.module, self.pos = builtin, attributes, module, pos
        self.edition, self.rules = crate.edition, None

    def __repr__(self):
        return self.name + "!"

    def compiled(self):
        """The rules as (program, steps) in order."""
        if self.rules is not None:
            return self.rules
        rules, source = [], self.source
        if self.declared and len(source) == 2:
            pairs = [(source[0], source[1])]
        else:
            items, at, pairs = source[0].items, 0, []
            while at < len(items):
                if at + 2 >= len(items) or items[at].kind is not GROUP or items[at + 1].text != "=>" or (
                        items[at + 2].kind is not GROUP):
                    raise RustError("expected `(matcher) => { body }`", items[at].pos)
                pairs.append((items[at], items[at + 2]))
                at += 3
                if at < len(items):
                    if items[at].text not in (";", ","):
                        raise RustError("expected `;`", items[at].pos)
                    at += 1
        for left, right in pairs:
            program, names = [], []
            _compile_matcher(left.items, program, names)
            program.append((DONE,))
            body = right.items
            if "macro_export" in self.attributes and self.attributes.has("macro_export", "local_inner_macros"):
                body = _own_macros(body)
            rules.append((program, _compile_body(body, frozenset(names))[0]))
        self.rules = rules
        return rules

    def expand(self, group, site):
        """The tokens that the macro writes for the input."""
        furthest = None
        for program, steps in self.compiled():
            try:
                values = match(program, group, self.edition)
            except Mismatch as mismatch:
                if furthest is None or mismatch.token.pos > furthest.pos:
                    furthest = mismatch.token
                continue
            out = []
            _Transcriber(self, site).write(steps, values, out)
            return out
        found = "the end of the input" if furthest is None or furthest.kind is END else "`" + repr(furthest) + "`"
        raise RustError("no rule of `" + self.name + "!` expects " + found, furthest.pos if furthest else site)
