"""CPython's argument errors for built-in methods bound by the compiler.

The compiler binds a few built-in methods to their CPython signature itself
(str.encode, int.to_bytes, int.from_bytes). A call that does not bind raises
the TypeError CPython's Argument Clinic parser ``_PyArg_UnpackKeywords``
(Python/getargs.c) raises, checked in its order: too many arguments, too many
positional arguments, too few positional-only arguments, a missing required
argument, an argument given by name and position, an unexpected keyword. The
runtime binder words native type members the same way
(pcc/runtime/py/py_func.py, ``_member_keywords_error``).
"""

from __future__ import annotations


def _count(count, noun):
    text = str(count) + " " + noun
    if count != 1:
        text = text + "s"
    return text


def clinic_keywords_error(name, positional, keyword_only, required, positional_only, nargs, keywords):
    """The TypeError text for ``name()`` called with ``nargs`` positional
    arguments and the keyword names ``keywords`` in call order, or "".

    ``positional`` names the parameters a position can fill: the first
    ``positional_only`` of them only by position, the first ``required`` of
    them required. ``keyword_only`` names the optional keyword-only ones.
    """
    maxpos = len(positional)
    maxargs = maxpos + len(keyword_only)
    given = nargs + len(keywords)
    if given > maxargs:
        noun = "argument"
        if nargs == 0:
            noun = "keyword argument"
        return name + "() takes at most " + _count(maxargs, noun) + " (" + str(given) + " given)"
    if nargs > maxpos:
        if maxpos == 0:
            return name + "() takes no positional arguments"
        how = "exactly "
        if required < maxpos:
            how = "at most "
        return (name + "() takes " + how + _count(maxpos, "positional argument")
                + " (" + str(nargs) + " given)")
    minimum = min(positional_only, required)
    if nargs < minimum:
        how = "exactly "
        if minimum < maxpos:
            how = "at least "
        return (name + "() takes " + how + _count(minimum, "positional argument")
                + " (" + str(nargs) + " given)")
    for index in range(max(nargs, positional_only), required):
        if positional[index] not in keywords:
            return (name + "() missing required argument '" + positional[index]
                    + "' (pos " + str(index + 1) + ")")
    if not keywords:
        return ""
    for index in range(positional_only, nargs):
        if positional[index] in keywords:
            return ("argument for " + name + "() given by name ('" + positional[index]
                    + "') and position (" + str(index + 1) + ")")
    named = list(positional[positional_only:]) + list(keyword_only)
    for key in keywords:
        if key not in named:
            return name + "() got an unexpected keyword argument '" + key + "'"
    return ""
