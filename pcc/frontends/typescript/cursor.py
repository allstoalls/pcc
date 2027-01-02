"""The current token of the parser, the grammar parameters in force and saved positions."""
from ..source_tree import Node, SourceError, SourceText
from .lexer import Scanner


class Code(Node):
    """A function or class. `text` is where it stands: (SourceText, start, end) in characters."""

    __slots__ = ("text",)


class Cursor:
    """One token of look-ahead over the scanner.

    `mark` and `reset` save and restore the whole state. The parser uses them for
    the few constructs that a fixed number of tokens cannot tell apart.
    """

    def __init__(self, text, filename, *, module_await=False):
        self.source = SourceText(text, filename)
        self.scanner = Scanner(self.source)
        self.markup = filename.endswith((".tsx", ".jsx"))
        # The parameters of the ECMAScript grammar.
        self.awaits = module_await  # `await` is an operator and not a name.
        self.yields = False  # `yield` is an operator and not a name.
        self.allows_in = True  # False in the head of a `for`, where `in` ends the expression.
        self.allows_conditional = True  # False after `extends` in a type, where `?` belongs to the outer type.
        self.top_level = True  # Outside every function, class member and namespace.
        self.returns = False  # Inside a function body.
        self.container = "file"  # "file", "namespace" or "block": where the current statement stands.
        self.ambient = filename.endswith((".d.ts", ".d.mts", ".d.cts"))
        # The first `{name = value}` that is valid only if a pattern is meant.
        self.pending_default = None
        # What the file turned out to be.
        self.module = False
        self.await_name = False  # `await` was read as a name where a module has an operator.
        self.not_arrows = set()  # Where an attempt to read an arrow function failed.
        self.arrow_failure = None  # The error of the attempt that got farthest.
        self.end = 0  # Where the last token passed ends.
        self.trailing_commas = set()  # The spreads with a comma after them, which a pattern does not allow.
        self.token = self.scanner.scan()

    def mark(self):
        return (self.scanner.start, self.scanner.offset, self.token, self.awaits, self.yields, self.allows_in,
                self.allows_conditional, self.top_level, self.returns, self.container, self.ambient,
                self.pending_default)

    def reset(self, state):
        (self.scanner.start, self.scanner.offset, self.token, self.awaits, self.yields, self.allows_in,
         self.allows_conditional, self.top_level, self.returns, self.container, self.ambient,
         self.pending_default) = state

    def advance(self):
        """Move to the next token and return the one passed."""
        passed = self.token
        self.end = self.scanner.offset
        self.token = self.scanner.scan()
        return passed

    def peek(self):
        """The token after the current one."""
        start, offset = self.scanner.start, self.scanner.offset
        following = self.scanner.scan()
        self.scanner.start, self.scanner.offset = start, offset
        return following

    def at(self, spelling):
        """Whether the token is this punctuator or this word, written without an escape."""
        return self.token.text == spelling

    def accept(self, spelling):
        """Pass the token if it has this spelling. The result is the token or None."""
        return self.advance() if self.token.text == spelling else None

    def expect(self, spelling):
        if self.token.text != spelling:
            raise self.unexpected(f"'{spelling}'")
        return self.advance()

    def at_less(self):
        """Whether the token is `<`. A `<<` is split, for `call<<T>(item: T) => void>()`."""
        if self.token.text == "<<":
            self.token = self.scanner.rescan_less(self.token)
        return self.token.text == "<"

    def unexpected(self, wanted):
        """The error for a token that is not what the grammar wants here."""
        token = self.token
        if token.kind == "end":
            found = "the end of the file"
        elif len(token.text) > 40 or "\n" in token.text:
            found = "a " + token.kind.replace("_", " ")
        else:
            found = f"'{token.text}'"
        return SourceError(token.position, f"expected {wanted}, found {found}")

    def node(self, kind, value=None, children=()):
        """A node at the current token."""
        return Node(kind, self.token.position, value, children)

    def code(self, kind, position, value, children, start):
        """A node that ends with the last token passed. Its text starts where `async` stands, or else at `start`."""
        node = Code(kind, position, value, children)
        start = next((child.position for child in children if child.kind == "modifier" and child.value == "async"), start)
        node.text = self.source, self.source.line_starts[start.line - 1] + start.column - 1, self.end
        return node

    # Names.

    def spelling(self):
        """The name written by the current token, with its escapes decoded."""
        return self.token.text if self.token.value is None else self.token.value

    def at_word(self):
        """Whether the token is a name, reserved or not."""
        return self.token.kind == "name" or self.token.kind == "reserved"

    def names_something(self, token):
        """Whether the token is a name that is free here for an identifier."""
        if token.kind != "name":
            return False
        return not (self.awaits and token.text == "await" or self.yields and token.text == "yield")

    def at_identifier(self):
        return self.names_something(self.token)

    def identifier(self, wanted="a name"):
        if not self.at_identifier():
            raise self.unexpected(wanted)
        if self.token.text == "await" and self.top_level:
            self.await_name = True
        node = self.node("identifier", self.spelling())
        self.advance()
        return node

    def word(self):
        """A name after a dot or in an import list, where a reserved word is an ordinary name."""
        if not self.at_word():
            raise self.unexpected("a name")
        node = self.node("identifier", self.spelling())
        self.advance()
        return node

    def private_name(self):
        node = self.node("private_name", self.spelling())
        self.advance()
        return node

    def literal(self):
        """The string, number, bigint or regular expression at the token."""
        node = self.node(self.token.kind, self.token.value)
        self.advance()
        return node

    def string(self, wanted="a string"):
        if self.token.kind != "string":
            raise self.unexpected(wanted)
        return self.literal()

    # Statement ends (ECMAScript 12.10).

    def at_statement_end(self):
        """Whether a semicolon is here, written or to be inserted."""
        return self.token.first or self.token.text in (";", "}", "")

    def end_statement(self):
        if self.token.text != ";" and not self.at_statement_end():
            raise self.unexpected("';'")
        self.accept(";")
