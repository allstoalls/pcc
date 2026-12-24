"""Conditional directives, macros and includes of files with the CPP extension.

A directive starts with `#` in the first column. Every input line gives one
output line, so line numbers stay those of the file; a line whose macros expand
has the columns of the expanded text, and those columns drive layout. Macro
bodies and arguments are plain text: there is no stringizing and no token
pasting. Definitions come from the caller. An undefined name in `#if` is 0.
"""
from ..source_tree import Position, SourceError, SourceText

_NAME_START = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_")
_NAME = _NAME_START | frozenset("0123456789")
_SPACE = " \t\f\v\r"
_INCLUDE_DEPTH = 60


class ExpandedSource(SourceText):
    """Preprocessed text whose positions name the file and the line of origin."""

    def __init__(self, lines, filename):
        super().__init__("\n".join([line for line, _, _ in lines]), filename)
        self.origins = [(origin, number) for _, origin, number in lines]

    def position(self, offset):
        place = super().position(offset)
        origin, number = self.origins[place.line - 1]
        return Position(origin, number, place.column)


class Macro:
    def __init__(self, parameters, body):
        self.parameters, self.body = parameters, body  # parameters is None for an object-like macro.


class _Condition:
    """One open #if: whether its group is active, whether one was taken, and whether #else was seen."""

    def __init__(self, position, outer, active):
        self.position, self.outer = position, outer
        self.active, self.taken, self.last = outer and active, active, False


def preprocess(text, filename, definitions=None, headers=None):
    """Expand `text` with `definitions` ({"NAME" or "NAME(a,b)": body}) and `headers` ({name: text})."""
    run = _Preprocessor(headers or {})
    for spelling, body in (definitions or {}).items():
        name, separator, rest = spelling.partition("(")
        parameters = None
        if separator:
            parameters = [item.strip() for item in rest.rstrip().removesuffix(")").split(",") if item.strip()]
        run.macros[name.strip()] = Macro(parameters, str(body))
    run.file(text, filename)
    return ExpandedSource(run.output, filename)


class _Preprocessor:
    def __init__(self, headers):
        self.headers = headers
        self.macros = {}
        self.output = []
        self.once = set()
        self.depth = 0

    def file(self, text, filename):
        lines = text.replace("\r\n", "\n").split("\n")
        conditions = []
        comment = None  # The position of an open C comment.
        string = False  # The previous line ended inside a string gap.
        number = 0
        while number < len(lines):
            first = number
            line = lines[number]
            number += 1
            position = Position(filename, first + 1, 1)
            directive = comment is None and line.startswith("#")
            if directive:
                while line.endswith("\\") and number < len(lines):
                    line = line[:-1].rstrip(_SPACE) + " " + lines[number].lstrip(_SPACE)
                    number += 1
            line, comment = _without_comments(line, comment, position)
            if directive and comment is not None:
                # The comment of a directive may continue on later lines, which are blank then.
                while comment is not None and number < len(lines):
                    rest, comment = _without_comments(lines[number], comment, comment)
                    line += " " + rest
                    number += 1
            if directive and self.directive(line, position, conditions):
                for blank in range(first, number):
                    self.output.append(("", filename, blank + 1))
                continue
            if conditions and not conditions[-1].active:
                self.output.append(("", filename, first + 1))
                continue
            expanded, number, string = self.text_line(line, lines, number, string, position)
            self.output.append((expanded, filename, first + 1))
            for blank in range(first + 1, number):
                self.output.append(("", filename, blank + 1))
        if comment is not None:
            raise SourceError(comment, "unterminated C comment")
        if conditions:
            raise SourceError(conditions[-1].position, "unterminated #if")

    def text_line(self, line, lines, number, string, position):
        """The expanded line, the next line's number and whether a string gap is open."""
        if not string and not self.mentions_macro(line):
            return line, number, _open_string(line, string)
        single, complete, still_open = self.expand(line, frozenset(), string)
        if complete:
            return single, number, still_open
        # A macro call may close on a later line. If it never does, the name is ordinary text.
        joined, after = line, number
        while after < len(lines) and not lines[after].startswith("#"):
            joined += " " + lines[after]
            after += 1
            expanded, complete, joined_open = self.expand(joined, frozenset(), string)
            if complete:
                return expanded, after, joined_open
        return single, number, still_open

    def mentions_macro(self, line):
        offset, end = 0, len(line) if self.macros else 0
        while offset < end:
            if line[offset] in _NAME_START:
                start = offset
                while offset < end and line[offset] in _NAME:
                    offset += 1
                if line[start:offset] in self.macros:
                    return True
            else:
                offset += 1
        return False

    # Macro expansion.

    def expand(self, line, hidden, string=False):
        """(text, whether every macro call was closed, whether a string is open at the end)."""
        pieces, offset, end, complete = [], 0, len(line), True
        while offset < end:
            char = line[offset]
            if string or char == '"':
                start = offset
                offset += 0 if string else 1
                string = True
                while offset < end:
                    if line[offset] == "\\":
                        offset += 2
                    elif line[offset] == '"':
                        offset += 1
                        string = False
                        break
                    else:
                        offset += 1
                if string and not line.endswith("\\"):
                    string = False
                pieces.append(line[start:offset])
            elif char == "'" and _quote_literal(line, offset):
                pieces.append(line[offset:offset + _quote_literal(line, offset)])
                offset += _quote_literal(line, offset)
            elif char in _NAME_START:
                start = offset
                while offset < end and line[offset] in _NAME:
                    offset += 1
                name = line[start:offset]
                macro = self.macros.get(name)
                if macro is None or name in hidden:
                    pieces.append(name)
                    continue
                body = macro.body
                if macro.parameters is not None:
                    arguments, after = _arguments(line, offset)
                    if arguments is None:
                        complete = complete and after != end
                        pieces.append(name)
                        continue
                    offset = after
                    if not macro.parameters and arguments == [""]:
                        arguments = []
                    if len(arguments) != len(macro.parameters):
                        pieces.append(line[start:offset])
                        continue
                    values = {}
                    for parameter, argument in zip(macro.parameters, arguments):
                        values[parameter] = self.expand(argument.strip(), hidden)[0]
                    body = _substitute(body, values)
                pieces.append(self.expand(body, hidden | {name})[0])
            elif char in "0123456789":
                start = offset
                while offset < end and line[offset] in _NAME:
                    offset += 1
                pieces.append(line[start:offset])
            else:
                pieces.append(char)
                offset += 1
        return "".join(pieces), complete, string

    # Directives.

    def directive(self, line, position, conditions):
        """Execute a directive line; False when the line only looks like one."""
        rest = line[1:].lstrip(_SPACE)
        if not rest:
            return True
        if rest[0] not in _NAME_START:
            return False  # A script line, a line marker, or the end of a pragma: the scanner's business.
        length = 0
        while length < len(rest) and rest[length] in _NAME:
            length += 1
        name, rest = rest[:length], rest[length:].strip(_SPACE)
        active = not conditions or conditions[-1].active
        if name in ("if", "ifdef", "ifndef"):
            value = active and self.condition(name, rest, position)
            conditions.append(_Condition(position, active, value))
        elif name in ("elif", "elifdef", "elifndef", "else", "endif"):
            if not conditions:
                raise SourceError(position, f"#{name} without #if")
            open_group = conditions[-1]
            if name == "endif":
                conditions.pop()
                return True
            if open_group.last:
                raise SourceError(position, f"#{name} after #else")
            open_group.last = name == "else"
            if open_group.taken or not open_group.outer:
                open_group.active = False
            else:
                value = name == "else" or self.condition(name.removeprefix("el"), rest, position)
                open_group.active = open_group.taken = value
        elif not active:
            return True
        elif name == "define":
            self.define(rest, position)
        elif name == "undef":
            self.macros.pop(rest, None)
        elif name == "include":
            self.include(rest, position)
        elif name == "error":
            raise SourceError(position, f"#error {rest}")
        elif name == "pragma":
            if rest == "once":
                self.once.add(position.filename)
        elif name in ("warning", "line", "ident"):
            return True
        elif name in ("include_next", "import"):
            raise SourceError(position, f"#{name} is not supported", code="haskell.unsupported.cpp-directive")
        else:
            raise SourceError(position, f"unknown preprocessor directive #{name}")
        return True

    def condition(self, name, rest, position):
        if name in ("ifdef", "ifndef"):
            if not rest or rest[0] not in _NAME_START:
                raise SourceError(position, f"#{name} needs a macro name")
            length = 0
            while length < len(rest) and rest[length] in _NAME:
                length += 1
            return (rest[:length] in self.macros) == (name == "ifdef")
        return _ConditionParser(self, rest, position).result() != 0

    def define(self, rest, position):
        length = 0
        while length < len(rest) and rest[length] in _NAME:
            length += 1
        name = rest[:length]
        if not name or name[0] not in _NAME_START:
            raise SourceError(position, "#define needs a macro name")
        parameters, body = None, rest[length:]
        if body.startswith("("):
            inside, separator, body = body[1:].partition(")")
            if not separator:
                raise SourceError(position, f"unterminated parameter list of macro {name}")
            parameters = [item.strip() for item in inside.split(",") if item.strip()]
            for item in parameters:
                if item == "..." or item.endswith("..."):
                    raise SourceError(position, f"macro {name} has a variable number of arguments",
                                      code="haskell.unsupported.cpp-variadic-macro")
        self.macros[name] = Macro(parameters, body.strip(_SPACE))

    def include(self, rest, position):
        if rest[:1] not in ('"', "<"):
            rest = self.expand(rest, frozenset())[0].strip(_SPACE)
        closing = {'"': '"', "<": ">"}.get(rest[:1])
        finish = rest.find(closing, 1) if closing else -1
        if finish < 0:
            raise SourceError(position, "#include needs a quoted or bracketed name")
        name = rest[1:finish]
        text = self.headers.get(name)
        if text is None:
            raise SourceError(position, f"no text was supplied for the included file {name}",
                              code="haskell.unsupported.cpp-include")
        if name in self.once:
            return
        if self.depth >= _INCLUDE_DEPTH:
            raise SourceError(position, f"{name} is included recursively")
        self.depth += 1
        self.file(text, name)
        self.depth -= 1


def _without_comments(line, comment, position):
    """The line without C comments, and the position of a comment that stays open."""
    if comment is None and "/*" not in line:
        return line, None
    pieces, offset = [], 0
    while True:
        if comment is not None:
            finish = line.find("*/", offset)
            if finish < 0:
                return "".join(pieces), comment
            offset, comment = finish + 2, None
        start = _comment_start(line, offset)
        if start < 0:
            pieces.append(line[offset:])
            return "".join(pieces), None
        pieces.append(line[offset:start])
        comment = Position(position.filename, position.line, start + 1)
        offset = start + 2


def _quote_literal(line, offset):
    """The length of a character literal of the double quote at `offset`, or 0."""
    if line.startswith("'\"'", offset):
        return 3
    return 4 if line.startswith("'\\\"'", offset) else 0


def _comment_start(line, offset):
    string = False
    while offset < len(line):
        char = line[offset]
        if string and char == "\\":
            offset += 1
        elif char == '"':
            string = not string
        elif not string and char == "'" and _quote_literal(line, offset):
            offset += _quote_literal(line, offset) - 1
        elif not string and char == "/" and line.startswith("/*", offset):
            return offset
        offset += 1
    return -1


def _open_string(line, string):
    """Whether the line ends in a string gap that continues on the next line."""
    if not line.endswith("\\"):
        return False
    offset = 0
    while offset < len(line):
        char = line[offset]
        if string and char == "\\":
            offset += 1
        elif char == '"':
            string = not string
        elif not string and char == "'" and _quote_literal(line, offset):
            offset += _quote_literal(line, offset) - 1
        offset += 1
    return string


def _arguments(line, offset):
    """(argument texts, end offset), or (None, end of the line for an open call, else the call's offset)."""
    while offset < len(line) and line[offset] in _SPACE:
        offset += 1
    if offset >= len(line) or line[offset] != "(":
        return None, 0
    depth, start, arguments = 1, offset + 1, []
    offset += 1
    while offset < len(line):
        char = line[offset]
        if char == '"':
            offset += 1
            while offset < len(line) and line[offset] != '"':
                offset += 2 if line[offset] == "\\" else 1
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if not depth:
                arguments.append(line[start:offset])
                return arguments, offset + 1
        elif char == "," and depth == 1:
            arguments.append(line[start:offset])
            start = offset + 1
        offset += 1
    return None, len(line)


def _substitute(body, values):
    pieces, offset = [], 0
    while offset < len(body):
        if body[offset] in _NAME:
            start = offset
            while offset < len(body) and body[offset] in _NAME:
                offset += 1
            word = body[start:offset]
            pieces.append(values.get(word, word))
        else:
            pieces.append(body[offset])
            offset += 1
    return "".join(pieces)


# Binary operators of #if by precedence level, loosest first.
_LEVELS = (("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="), ("<=", ">=", "<", ">"), ("<<", ">>"), ("+", "-"),
           ("*", "/", "%"))
_OPERATORS = ("||", "&&", "==", "!=", "<=", ">=", "<<", ">>", "|", "^", "&", "<", ">", "+", "-", "*", "/", "%", "!",
              "~", "(", ")", "?", ":", ",")


class _ConditionParser:
    """The integer expression of one #if or #elif."""

    def __init__(self, owner, text, position):
        self.owner, self.position = owner, position
        self.items = self.words(owner.expand(self.evaluate_defined(text), frozenset())[0])
        self.index = 0

    def error(self, message):
        return SourceError(self.position, message)

    def evaluate_defined(self, text):
        """Replace `defined X` before macros expand."""
        items, result, index = self.words(text), [], 0
        while index < len(items):
            if items[index] != "defined":
                result.append(items[index])
                index += 1
                continue
            name = items[index + 1:index + 2]
            index += 2
            if name == ["("]:
                name = items[index:index + 1]
                if items[index + 1:index + 2] != [")"]:
                    raise self.error("defined needs one macro name")
                index += 2
            if not name or name[0][0] not in _NAME_START:
                raise self.error("defined needs one macro name")
            result.append("1" if name[0] in self.owner.macros else "0")
        return " ".join(result)

    def words(self, text):
        items, offset = [], 0
        while offset < len(text):
            char = text[offset]
            if char in _SPACE:
                offset += 1
            elif char in _NAME:
                start = offset
                while offset < len(text) and text[offset] in _NAME:
                    offset += 1
                items.append(text[start:offset])
            else:
                operator = next((item for item in _OPERATORS if text.startswith(item, offset)), None)
                if operator is None:
                    raise self.error(f"unexpected {char} in #if")
                items.append(operator)
                offset += len(operator)
        return items

    def result(self):
        value = self.choice()
        if self.index < len(self.items):
            raise self.error(f"unexpected {self.items[self.index]} in #if")
        return value

    def take(self, text):
        if self.index < len(self.items) and self.items[self.index] == text:
            self.index += 1
            return True
        return False

    def choice(self):
        value = self.binary(0)
        if self.take("?"):
            first = self.choice()
            if not self.take(":"):
                raise self.error("missing : in #if")
            second = self.choice()
            return first if value else second
        return value

    def binary(self, level):
        if level == len(_LEVELS):
            return self.unary()
        left = self.binary(level + 1)
        while self.index < len(self.items) and self.items[self.index] in _LEVELS[level]:
            operator = self.items[self.index]
            self.index += 1
            left = self.apply(operator, left, self.binary(level + 1))
        return left

    def apply(self, operator, left, right):
        if operator == "||":
            return int(left != 0 or right != 0)
        if operator == "&&":
            return int(left != 0 and right != 0)
        if operator in ("/", "%"):
            if right == 0:
                # The operand of a short-circuited && is evaluated here too, so a zero divisor is not an error.
                return 0
            quotient = abs(left) // abs(right)
            quotient = quotient if (left < 0) == (right < 0) else -quotient
            return quotient if operator == "/" else left - quotient * right
        if operator == "|":
            return left | right
        if operator == "^":
            return left ^ right
        if operator == "&":
            return left & right
        if operator == "==":
            return int(left == right)
        if operator == "!=":
            return int(left != right)
        if operator == "<=":
            return int(left <= right)
        if operator == ">=":
            return int(left >= right)
        if operator == "<":
            return int(left < right)
        if operator == ">":
            return int(left > right)
        if operator == "<<":
            return left << (right & 63)
        if operator == ">>":
            return left >> (right & 63)
        if operator == "+":
            return left + right
        if operator == "-":
            return left - right
        return left * right

    def unary(self):
        if self.take("!"):
            return int(self.unary() == 0)
        if self.take("-"):
            return -self.unary()
        if self.take("+"):
            return self.unary()
        if self.take("~"):
            return ~self.unary()
        if self.take("("):
            value = self.choice()
            if not self.take(")"):
                raise self.error("missing ) in #if")
            return value
        if self.index >= len(self.items):
            raise self.error("#if needs an expression")
        word = self.items[self.index]
        self.index += 1
        if word[0] in "0123456789":
            return self.number(word)
        if word[0] not in _NAME_START:
            raise self.error(f"unexpected {word} in #if")
        if self.index < len(self.items) and self.items[self.index] == "(":
            raise self.error(f"the function-like macro {word} is not defined")
        return 0

    def number(self, word):
        digits = word.lower().rstrip("ul")
        base = 10
        if digits.startswith("0x"):
            digits, base = digits[2:], 16
        elif digits.startswith("0b"):
            digits, base = digits[2:], 2
        elif digits.startswith("0") and len(digits) > 1:
            digits, base = digits[1:], 8
        value = 0
        for digit in digits:
            place = "0123456789abcdef".find(digit)
            if place < 0 or place >= base:
                raise self.error(f"invalid number {word} in #if")
            value = value * base + place
        if not digits:
            raise self.error(f"invalid number {word} in #if")
        return value
