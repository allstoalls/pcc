"""Readable rendering of core terms for diagnostics."""

from __future__ import annotations

from pcc.proof.terms import App, Const, Field, Lam, Meta, NatLit, Pi, Sort, Var, level_parts, map_levels, unapply


def _short(name):
    return name.rsplit(".", 1)[-1]


def _numeral(term):
    """The natural number a ``suc (suc ... zero)`` chain denotes, if any."""
    count = 0
    while True:
        if isinstance(term, NatLit):
            return count + term.value
        if isinstance(term, Const) and term.name == "zero":
            return count
        if isinstance(term, App) and isinstance(term.fn, Const) and term.fn.name == "suc":
            count += 1
            term = term.arg
            continue
        return None


def _integer(term):
    """The integer a constructor of ``Int`` on a literal denotes, if any."""
    if isinstance(term, App) and isinstance(term.fn, Const) and term.fn.name in ("nonneg", "negsuc"):
        number = _numeral(term.arg)
        if number is not None:
            return number if term.fn.name == "nonneg" else -number - 1
    return None


def _items(term):
    """The items of a list that is written out, if any."""
    items = []
    while True:
        head, args = unapply(term)
        if not isinstance(head, Const) or head.name not in ("nil", "cons"):
            return None
        if head.name == "nil":
            return items
        if len(args) != 3:
            return None
        items.append(args[1])
        term = args[2]


def _fresh(name, names):
    base = name if name and name != "_" else "x"
    candidate = base
    suffix = 1
    while candidate in names:
        candidate = f"{base}{suffix}"
        suffix += 1
    return candidate


def show(term, names=(), levels=()):
    """Render ``term``; ``names`` lists the context, innermost last.

    ``levels`` names the level parameters.
    """
    return _show(map_levels(term, lambda level: _level(level, levels)), list(names), False)


def _level(level, names):
    """A level as its source spells it."""
    constant, parts = level_parts(level)
    if not parts:
        return constant
    shown = [str(constant)] if constant else []
    for position, offset in parts:
        name = names[position] if 0 <= position < len(names) else f"?{-1 - position}"
        if position >= len(names):
            name = f"u{position}"
        shown.append(f"{name} + {offset}" if offset else name)
    text = shown[0]
    for item in shown[1:]:
        text = f"max({text}, {item})"
    return text


def _show(term, names, atom):
    numeral = _numeral(term)
    if numeral is None:
        numeral = _integer(term)
    if numeral is not None:
        return str(numeral)
    head, args = unapply(term)
    if isinstance(head, Const) and head.name.startswith("pack") and 2 * int(head.name[4:]) == len(args):
        shown = [_show(item, names, False) for item in args[len(args) // 2 :]]
        return f"({', '.join(shown)})"
    if isinstance(head, Const) and head.name == "text" and len(args) == 1:
        codes = [_numeral(item) for item in _items(args[0]) or ()]
        if _items(args[0]) is not None and None not in codes and all(code < 0x110000 for code in codes):
            return repr("".join(map(chr, codes)))
    items = _items(term)
    if items is not None:
        return f"[{', '.join(_show(item, names, False) for item in items)}]"
    if isinstance(term, Var):
        position = len(names) - 1 - term.index
        if 0 <= position < len(names):
            return names[position]
        return f"#{term.index}"
    if isinstance(term, Const):
        return _short(term.name)
    if isinstance(term, Sort):
        if isinstance(term.level, str) or term.level > 1:
            return f"Type[{term.level}]"
        return "Type1" if term.level else "Type"
    if isinstance(term, Meta):
        return f"?{term.ident}"
    if isinstance(term, App):
        head, args = unapply(term)
        if isinstance(head, Field):
            record = _show(args[0], names, True)
            head, args = f"{record}.{head.name or head.index}", args[1:]
            if not args:
                return head
            rendered = ", ".join(_show(arg, names, False) for arg in args)
            return f"{head}({rendered})"
        rendered = ", ".join(_show(arg, names, False) for arg in args)
        return f"{_show(head, names, True)}({rendered})"
    if isinstance(term, Lam):
        name = _fresh(term.name, names)
        text = f"lambda {name}: {_show(term.body, names + [name], False)}"
        return f"({text})" if atom else text
    if isinstance(term, Pi):
        domain = _show(term.domain, names, True)
        name = _fresh(term.name, names)
        codomain = _show(term.codomain, names + [name], False)
        if term.name in ("", "_"):
            text = f"Fn[{domain}, {codomain}]"
        else:
            text = f"Pi[{name}: {domain}, {codomain}]"
        return text
    return repr(term)
