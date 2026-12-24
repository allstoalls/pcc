"""What every part of the parser shares: the token stream, names, blocks and checks of extensions."""
from ..source_tree import Node, SourceError, Token

OPERATOR_KINDS = frozenset(("varsym", "consym", "qvarsym", "qconsym"))
# Reserved tokens that no item of a block starts with. They end an implicit block, as does a binary operator.
_BLOCK_ENDS = frozenset((
    ")", "]", ",", "then", "else", "of", "in", "|", "=", "->", "=>", "<-", "..", "where", "}", "::", "|]", "||]", "#)",
    "|)", "by", "using", "-<", ">-", "-<<", ">>-", "`"))


def is_constructor_name(name):
    """Whether a possibly qualified name or operator names a constructor."""
    if name[0] == ":":
        return True
    last = name
    while True:
        head, dot, rest = last.partition(".")
        if not dot or not rest or not head or not head[0].isupper():
            break
        last = rest
    return last[0] == ":" or last[0] == "(" or last[0] == "[" or last[0].isupper()


class ParserBase:
    def __init__(self, stream, extensions):
        self.stream, self.extensions = stream, extensions
        # Nodes that only a pattern may contain, while the parser cannot tell a pattern from an expression.
        self.undecided = []

    # Tokens.

    def at(self, text):
        token = self.stream.current
        return token.text == text and token.kind == "reserved"

    def at_word(self, text):
        """An identifier with a special meaning in this place only."""
        token = self.stream.current
        return token.text == text and token.kind == "varid"

    def at_operator(self, text):
        token = self.stream.current
        return token.text == text and token.kind in ("varsym", "prefix", "tight")

    def at_prefix(self, text):
        token = self.stream.current
        return token.text == text and token.kind == "prefix"

    def at_semicolon(self):
        token = self.stream.current
        return token.text == ";" and token.kind in ("reserved", "virtual")

    def next_is(self, text, distance=1):
        token = self.stream.after_current(distance)
        return token.text == text and token.kind == "reserved"

    def take(self, text):
        if self.at(text):
            self.stream.advance()
            return True
        return False

    def take_word(self, text):
        if self.at_word(text):
            self.stream.advance()
            return True
        return False

    def expect(self, text):
        if not self.at(text):
            raise self.unexpected(text)
        return self.stream.advance()

    def unexpected(self, wanted):
        token = self.stream.current
        if token.kind == "virtual":
            found = "the end of the block" if token.text == "}" else "a new line of the block"
        else:
            found = token.text
        return SourceError(token.position, f"expected {wanted}, found {found}")

    def need(self, extension, position, what):
        if extension not in self.extensions:
            raise SourceError(position, f"{what} needs the {extension} extension")

    # Names. Operators in parentheses give the bare operator.

    def name(self, kinds, wanted, operators=()):
        """A name token of one of `kinds`, or an operator of one of the kinds `operators` in parentheses."""
        token = self.stream.current
        if token.kind in kinds:
            return self.stream.advance()
        if operators and token.kind == "reserved" and token.text == "(":
            operator = self.stream.after_current()
            if operator.kind in operators and self.next_is(")", 2):
                self.stream.advance()
                self.stream.advance()
                self.stream.advance()
                return Token(operator.kind, operator.text, token.position)
        raise self.unexpected(wanted)

    def variable(self):
        """var: an unqualified variable or a variable operator in parentheses."""
        token = self.name(("varid",), "a variable", ("varsym",))
        return Node("var", token.position, token.text)

    def constructor(self, qualified=False):
        """con or qcon, with the built-in ones: (), [], (,) and (#,#)."""
        token = self.stream.current
        if token.kind == "reserved" and token.text in ("(", "[", "(#"):
            built_in = self.built_in_constructor()
            if built_in is not None:
                return built_in
        kinds, operators = (("conid", "qconid"), ("consym", "qconsym")) if qualified else (("conid",), ("consym",))
        token = self.name(kinds, "a constructor", operators)
        return Node("con", token.position, token.text)

    def built_in_constructor(self):
        """A constructor written with brackets only, or None without consuming a token."""
        token, distance = self.stream.current, 1
        close = {"(": ")", "[": "]", "(#": "#)"}[token.text]
        if token.text != "[":
            while self.next_is(",", distance):
                distance += 1
        if not self.next_is(close, distance):
            return None
        for _ in range(distance + 1):
            self.stream.advance()
        return Node("con", token.position, token.text + "," * (distance - 1) + close)

    def variable_or_constructor(self):
        token = self.name(("varid", "conid"), "a name", ("varsym", "consym"))
        return Node("con" if is_constructor_name(token.text) else "var", token.position, token.text)

    def module_name(self):
        token = self.name(("conid", "qconid"), "a module name")
        return token

    def operator(self):
        """An operator in infix position or None: a symbol, or a name between backquotes."""
        token = self.stream.current
        if token.kind in OPERATOR_KINDS:
            self.stream.advance()
            return Node("operator", token.position, token.text)
        if token.kind == "reserved" and token.text == "`":
            self.stream.advance()
            word = self.stream.current
            if word.kind not in ("varid", "conid", "qvarid", "qconid") and not self.at("_"):
                raise self.unexpected("a name between backquotes")
            self.stream.advance()
            self.expect("`")
            return Node("operator", token.position, word.text)
        return None

    def string(self):
        token = self.stream.current
        if token.kind != "string":
            raise self.unexpected("a string")
        self.stream.advance()
        return token

    # Blocks.

    def block(self, item, ends=(), starts=()):
        """The results of `item` between explicit or virtual braces, separated by semicolons.

        `ends` names reserved tokens that end an implicit block of this sort in
        addition to those that end every block, and `starts` names those of the
        latter that start an item here.
        """
        stream, token, items = self.stream, self.stream.current, []
        if token.text != "{" or token.kind not in ("reserved", "virtual"):
            raise self.unexpected("a block")
        explicit = token.kind == "reserved"
        stream.advance()
        while True:
            while self.at_semicolon():
                stream.advance()
            if self.block_end(explicit, ends, starts):
                return items
            items.append(item())
            if self.at_semicolon():
                continue
            self.close_block(explicit)
            return items

    def block_end(self, explicit, ends, starts):
        """Whether the block ends where an item could start; its brace is consumed then."""
        token = self.stream.current
        if explicit:
            return self.take("}")
        if token.kind == "reserved" and token.text in starts:
            return False
        if token.kind == "virtual" and token.text == "}" or token.kind in ("eof", "pragma-end") \
                or token.kind == "reserved" and (token.text in _BLOCK_ENDS or token.text in ends) \
                or token.kind in OPERATOR_KINDS and token.text != "-":
            self.close_block(False)
            return True
        return False

    def close_block(self, explicit):
        """Consume the closing brace, or end an implicit block at a token that cannot continue it."""
        token = self.stream.current
        if explicit:
            if not self.take("}"):
                raise self.unexpected("; or }")
        elif token.kind == "virtual" and token.text == "}":
            self.stream.advance()
        elif not self.stream.close_implicit():
            raise self.unexpected("the end of the block")
