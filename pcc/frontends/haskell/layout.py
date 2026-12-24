"""The layout algorithm: virtual braces and semicolons between scanner and parser.

A block opens after `where`, `let`, `of`, `do`, `mdo`, `rec`, `\\case`, `\\cases`
and `[d|` unless an explicit `{` follows. The first token of a line then gives a
virtual `;` at the column of the block and a virtual `}` left of it. `if` before
`|` opens a context without semicolons. The rest is the parse-error rule: the
parser calls `close_implicit` when the token at hand cannot continue the block.
"""
from ..source_tree import SourceError, Token

_BLOCK_WORDS = frozenset(("where", "let", "of", "rec", "case", "cases", "[d|"))
_DO_WORDS = frozenset(("do", "mdo"))
_EXPLICIT = 0  # The context of explicit braces; implicit contexts hold a column from 1.


class Layout:
    """The token stream of one file. `current` is the next token, virtual or not."""

    def __init__(self, tokens, columns, nondecreasing=False, relaxed=False):
        self.tokens, self.columns = tokens, columns
        self.nondecreasing, self.relaxed = nondecreasing, relaxed
        self.index = 0  # The next scanned token.
        self.contexts = []  # (column or _EXPLICIT, whether lines give semicolons)
        self.line_start = False  # The next scanned token starts a line and was not compared yet.
        self.opening = None  # "block", "do" or "if" after the word that may open a block.
        self.empty_block = False  # A virtual `{` was given for a block with nothing in it.
        self.current = None
        self.compute()

    def virtual(self, text):
        return Token("virtual", text, self.tokens[self.index].position)

    def compute(self):
        """Set `current` from the next scanned token and the contexts."""
        token, column = self.tokens[self.index], self.columns[self.index]
        opening, self.opening = self.opening, None
        if self.empty_block:
            self.empty_block, self.line_start = False, True
            self.current = self.virtual("}")
            return
        is_reserved = token.kind == "reserved"
        if opening is not None and is_reserved and token.text == "{":
            if self.contexts and self.contexts[-1][0] >= column and not self.relaxed:
                raise SourceError(token.position, "the block must be indented more than the enclosing block")
        elif opening in ("block", "do"):
            self.open(0 if token.kind == "eof" else column, opening == "do")
            return
        elif opening == "if" and is_reserved and token.text == "|":
            enclosing = self.contexts[-1][0] if self.contexts else 0
            if column > enclosing:
                self.contexts.append((column, False))
            else:
                self.empty_block = True
        if opening is None and self.line_start and self.contexts and token.kind != "eof":
            margin, separated = self.contexts[-1]
            if margin != _EXPLICIT and column < margin:
                self.contexts.pop()
                self.current = self.virtual("}")
                return
            if margin == column and separated:
                self.line_start = False
                self.current = self.virtual(";")
                return
        self.line_start = False
        self.current = token

    def open(self, column, is_do=False):
        enclosing = self.contexts[-1][0] if self.contexts else 0
        self.current = self.virtual("{")
        if column > enclosing or is_do and self.nondecreasing and column == enclosing and column:
            self.contexts.append((column, True))
            self.line_start = False
        else:
            self.empty_block = True

    def open_file(self):
        """Open the block of a file without a module header."""
        self.open(self.columns[self.index])

    def advance(self):
        """Consume `current` and return it."""
        token = self.current
        if token.kind != "virtual":
            if token.kind == "reserved":
                self.after_reserved(token)
            if self.index + 1 < len(self.tokens):
                self.index += 1
                if self.tokens[self.index].first:
                    self.line_start = True
        self.compute()
        return token

    def after_reserved(self, token):
        text = token.text
        if text == "{":
            self.contexts.append((_EXPLICIT, False))
        elif text == "}":
            if not self.contexts or self.contexts[-1][0] != _EXPLICIT:
                raise SourceError(token.position, "unexpected }")
            self.contexts.pop()
        elif text in _DO_WORDS:
            self.opening = "do"
        elif text in _BLOCK_WORDS:
            before = self.tokens[self.index - 1] if self.index else None
            if text not in ("case", "cases") or before is not None and before.kind == "reserved" \
                    and before.text == "\\":
                self.opening = "block"
        elif text == "if":
            self.opening = "if"

    def close_implicit(self):
        """The parse-error rule: end the innermost block before `current`. False for explicit braces."""
        if not self.contexts or self.contexts[-1][0] == _EXPLICIT:
            return False
        self.contexts.pop()
        return True

    def after_current(self, distance=1):
        """The scanned token `distance` places after `current`, without its layout."""
        index = self.index + distance - (1 if self.current.kind == "virtual" else 0)
        return self.tokens[min(index, len(self.tokens) - 1)]
