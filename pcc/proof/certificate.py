"""Writing what the kernel accepted as a certificate for :mod:`pcc.proof.recheck`.

This module is not trusted: a certificate that says something else than the
kernel accepted is either rejected or proves what it says.

A certificate is text.  A line that defines a term or a case tree gets the
next number, counted separately from 0, and later lines use that number:

=======================================  =====================================
``v INDEX``                              bound variable
``s LEVEL``                              universe
``c NAME LEVEL...``                      declared name
``a FN ARG``, ``l TYPE BODY``,           application, function,
``p TYPE BODY``, ``n NUMBER``            function type, natural number
``leaf TERM``                            the result of a case
``split POSITION (NAME TREE)...``        cases of a context variable
``with TERM MOTIVE TREE                  a case on an expression, with the
(POSITION TYPE)...``                     variables whose types mention it
``data NAME LEVELS PARAMETERS TYPE       an inductive family
(CONSTRUCTOR TYPE)...``
``functions LEVELS                       functions that may call each other
(NAME ARITY TYPE TREE)...``
``end COUNT``                            the number of declarations
=======================================  =====================================

A level is ``CONSTANT`` or ``CONSTANT,PARAMETER:ADDED,...``, their maximum.
"""

from __future__ import annotations

from pcc.proof.terms import App, Const, Lam, Leaf, NatLit, Pi, Sort, Split, Var, level_parts

HEADER = "pcc-proof-certificate 1"


class Writer:
    """Numbers terms and trees and collects the lines that define them."""

    def __init__(self):
        self.lines = [HEADER]
        self.terms = {}  # line -> number
        self.trees = {}

    @staticmethod
    def name(text):
        if not text or any(char.isspace() for char in text):
            raise ValueError(f"{text!r} cannot be written in a certificate")
        return text

    @staticmethod
    def level(level):
        constant, parts = level_parts(level)
        return ",".join([str(constant)] + [f"{position}:{added}" for position, added in parts])

    def _define(self, table, line):
        number = table.get(line)
        if number is None:
            number = len(table)
            table[line] = number
            self.lines.append(line)
        return str(number)

    def term(self, term):
        if isinstance(term, Var):
            line = f"v {term.index}"
        elif isinstance(term, Sort):
            line = f"s {self.level(term.level)}"
        elif isinstance(term, Const):
            if not isinstance(term.levels, tuple):
                raise ValueError(f"{term!r} cannot be written in a certificate")
            line = " ".join(["c", self.name(term.name)] + [self.level(level) for level in term.levels])
        elif isinstance(term, NatLit):
            line = f"n {term.value}"
        elif isinstance(term, App):
            line = f"a {self.term(term.fn)} {self.term(term.arg)}"
        elif isinstance(term, Lam):
            line = f"l {self.term(term.domain)} {self.term(term.body)}"
        elif isinstance(term, Pi):
            line = f"p {self.term(term.domain)} {self.term(term.codomain)}"
        else:
            raise ValueError(f"{term!r} cannot be written in a certificate")
        return self._define(self.terms, line)

    def tree(self, tree):
        if isinstance(tree, Leaf):
            line = f"leaf {self.term(tree.body)}"
        elif isinstance(tree, Split):
            words = ["split", str(tree.level)]
            for name, subtree in tree.branches:
                words += [self.name(name), self.tree(subtree)]
            line = " ".join(words)
        else:
            words = ["with", self.term(tree.scrutinee), self.term(tree.motive), self.tree(tree.body)]
            for level, term in tree.rebinds:
                words += [str(level), self.term(term)]
            line = " ".join(words)
        return self._define(self.trees, line)

    def data(self, name, nlevels, nparams, type_term, constructors):
        """The line that declares a family."""
        words = ["data", self.name(name), str(nlevels), str(nparams), self.term(type_term)]
        for cname, ctype in constructors:
            words += [self.name(cname), self.term(ctype)]
        return " ".join(words)

    def functions(self, nlevels, members):
        """The line that declares functions: ``(name, arity, type, tree)`` each."""
        words = ["functions", str(nlevels)]
        for name, arity, type_term, tree in members:
            words += [self.name(name), str(arity), self.term(type_term), self.tree(tree)]
        return " ".join(words)


def certificate_lines(kernel):
    """The certificate of everything ``kernel`` accepted, as a list of lines."""
    writer = Writer()
    signature = kernel.sig
    count = 0
    for names in kernel.accepted:
        first = names[0]
        if first in signature.datas:
            data = signature.datas[first]
            constructors = [(name, signature.constructors[name].type) for name in data.constructors]
            line = writer.data(first, data.nlevels, data.nparams, data.type, constructors)
        else:
            infos = [signature.functions[name] for name in names]
            line = writer.functions(
                infos[0].nlevels, [(info.name, info.arity, info.type, info.tree) for info in infos]
            )
        writer.lines.append(line)
        count += len(names)
    writer.lines.append(f"end {count}")
    return writer.lines
