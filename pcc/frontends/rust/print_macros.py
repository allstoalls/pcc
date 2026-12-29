"""The bounded source expansion of std's println! and eprintln!, not their I/O.

rust-lang/rust@1.95.0/library/std/src/macros.rs: the empty arm prints a LF;
the general arm passes format_args_nl! to the defining crate's _print/_eprint.
Keep that hygienic target, the literal pieces and the Display arguments in order.
No Rust fmt::Arguments layout, stdio lock, panic, or host write is invented.
"""
from __future__ import annotations

from dataclasses import dataclass

from .builtin_macros import MacroExpansion
from .std_macros import Placeholder, format_arguments, macro_arguments


@dataclass(frozen=True)
class StdOutputExpansion(MacroExpansion):
    # A canonical library owner, not a Rust path resolved in the caller.
    callee: tuple[str, str, str]
    format_token: object
    literal_pieces: tuple[str, ...]
    # The argument shown after each piece but the last: an index into the node's
    # children, which are the written arguments and then the captured names.
    order: tuple[int, ...]
    # The captured names, in the order in which they are shown.
    captures: tuple[str, ...]
    source_span: tuple[int, int]
    module_scope: tuple[int, ...]

    def missing_runtime(self):
        return self.token.error(
            f'{self.name}! requires the owned {"::".join(self.callee)} and fmt::Arguments '
            'runtime (stream locking and write-error panic); std output is not implemented')


def _display_pieces(node, format_token):
    """The literal text around each placeholder, and the argument that each one shows."""
    texts, order = [''], []
    for piece in node.value.pieces:
        if isinstance(piece, str):
            texts[-1] += piece
            continue
        if piece != Placeholder(piece.argument, 'Display'):
            raise format_token.error('format specifications of println! and eprintln! are not implemented')
        order.append(piece.argument)
        texts.append('')
    return tuple(texts), tuple(order)


def expand_std_output(parser, token):
    from .attribute_metadata import offset
    from .syntax import Expr
    parser.expect('!')
    opener = parser.take()
    closer = {'(': ')', '[': ']', '{': '}'}.get(opener.text)
    if closer is None:
        raise opener.error(f'expected delimited input after {token.text}!')
    literal = None
    if parser.token.text == closer:
        parts, order, captures, args, children = ('\n',), (), (), (), []
        close = parser.expect(closer)
    else:
        literal = parser.token
        if literal.kind != 'string':
            raise literal.error(f'{token.text}! requires a format string literal; '
                                'format strings produced by other macros are not implemented')
        parser.take()
        if parser.token.text != closer:
            parser.expect(',')
        written = macro_arguments(parser, closer)
        close = parser.tokens[parser.pos - 1]
        node = format_arguments(parser, token, literal, written, newline=True)
        parts, order = _display_pieces(node, literal)
        children = node.children
        captures = tuple(children[index].value for index in order if index >= len(written))
        args = (literal.literal_value,)
    plan = StdOutputExpansion(
        token, token.text, args, None,
        ('std', 'io', '_print' if token.text == 'println' else '_eprint'),
        literal, parts, order, captures, (offset(parser, token), offset(parser, close) + 1), parser._macro_scope)
    parser.macro_expansions.append(plan)
    return Expr('std_output', token, plan, children)


def require_unshadowed_output(parser, first):
    # Path-based use bindings are module-wide, even if they follow the call.
    # No import may silently be treated as an implicit std macro. Our resolver
    # lacks a macro namespace, so even a potentially value-only alias rejects.
    # A glob can import a macro: the parser cannot assume its target has only
    # value/type declarations before the supplied modules have been resolved.
    if not parser.uses:
        return
    # A brace-terminal self import is known to import only a TYPE binding;
    # unlike a simple import, it cannot shadow a macro of the same name.
    globs = any(item.glob is not None for item in parser.uses)
    names = {item.binding.text for item in parser.uses
             if item.glob is None and item.group_self is None}
    for plan in parser.macro_expansions[first:]:
        if globs and (not isinstance(plan, StdOutputExpansion) or plan.module_scope == parser._macro_scope):
            raise plan.token.error(f'{plan.name}! with a glob import needs owned macro namespace resolution')
        if (isinstance(plan, StdOutputExpansion) and plan.module_scope == parser._macro_scope
                and plan.name in names):
            raise plan.token.error(f'{plan.name}! has a same-name import; explicit macro namespace '
                                   'resolution is required before selecting the std prelude')
