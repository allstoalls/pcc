"""The second checker beside the kernel, in every proof test.

``follow`` replaces the kernel's deciding methods for the length of a
test.  Each declaration the kernel decides is written as certificate lines and
given to :mod:`pcc.proof.recheck`, which must accept or reject it as well.
"""

from __future__ import annotations

from pcc.proof import kernel as kernel_module
from pcc.proof import recheck
from pcc.proof.certificate import Writer, certificate_lines
from pcc.proof.terms import mentions_const, tree_terms

Kernel = kernel_module.Kernel


class Disagreement(AssertionError):
    """The two checkers reached different verdicts."""


def withdrawn(checker):
    """Forget what followed from names that may now be declared differently.

    A certificate never takes a name back, so the checker itself keeps the
    types of closed terms.
    """
    checker.forget()
    checker._closed_types = {}


class Shadow:
    """The certificate reader that follows one kernel."""

    def __init__(self, kernel):
        # A session made before the test has declarations already.
        self.reader = recheck.Reader()
        for line in certificate_lines(kernel)[1:-1]:
            self.reader.line(line.split(" "))
        self.compared = 0

    def verdict(self, lines):
        """None if the second checker accepts a declaration, else its reason."""
        self.reader.terms, self.reader.trees = [], []
        checker = self.reader.checker
        kept = [dict(table) for table in (checker.families, checker.makers, checker.functions)]
        try:
            for line in lines:
                self.reader.line(line.split(" "))
            return None
        except recheck.Rejected as error:
            checker.families, checker.makers, checker.functions = kept
            checker.group = ()
            withdrawn(checker)
            return str(error)

    def compare(self, lines, refusal):
        """``refusal`` is the kernel's error, or None when it accepted."""
        self.compared += 1
        reason = self.verdict(lines)
        if (reason is None) != (refusal is None):
            raise Disagreement(f"kernel: {refusal or 'accepted'}; recheck: {reason or 'accepted'}\n{lines[-1]}")


def follow(monkeypatch):
    """Compare every verdict from here on; returns the shadows made."""
    shadows = {}
    add_families, finish_functions = Kernel.add_families, Kernel.finish_functions
    add_helper, abort = Kernel.add_helper, Kernel.abort

    def shadow(kernel):
        if kernel not in shadows:
            shadows[kernel] = Shadow(kernel)
        return shadows[kernel]

    def decide(kernel, action, write):
        """Run ``action``; both checkers must agree about what ``write`` gives."""
        beside = shadow(kernel)
        writer = Writer()
        try:
            line = write(writer)
            lines = writer.lines[1:] + [line]
        except Exception:
            lines = None  # not a core declaration, which only the kernel sees
        refusal = None
        try:
            action()
        except kernel_module.KernelError as error:
            refusal = error
        if lines is not None:
            beside.compare(lines, refusal)
        elif refusal is None:
            raise Disagreement("the kernel accepted what a certificate cannot say")
        if refusal is not None:
            raise refusal

    def shadowed_families(self, families, nparams, nlevels=0):
        if not self.idle:
            return add_families(self, families, nparams, nlevels)
        families = [(name, type_term, tuple(constructors)) for name, type_term, constructors in families]
        decide(
            self,
            lambda: add_families(self, families, nparams, nlevels),
            lambda writer: writer.families(nlevels, nparams, families),
        )

    def shadowed_functions(self, bodies):
        bodies = tuple(bodies)
        pending = self._pending
        if pending != ("function", tuple(name for name, _ in bodies)):
            return finish_functions(self, bodies)
        headers = [self.sig.functions[name] for name, _ in bodies]
        decide(
            self,
            lambda: finish_functions(self, bodies),
            lambda writer: writer.functions(
                headers[0].nlevels,
                [(info.name, info.arity, info.type, tree) for info, (_, tree) in zip(headers, bodies)],
            ),
        )

    def shadowed_helper(self, name, type_term, arity, tree):
        group = self._pending[1] if self._pending else ()
        if any(mentions_const(term, other) for term in (type_term, *tree_terms(tree)) for other in group):
            return add_helper(self, name, type_term, arity, tree)
        nlevels = self.sig.functions[group[0]].nlevels
        answers = []
        decide(
            self,
            lambda: answers.append(add_helper(self, name, type_term, arity, tree)),
            lambda writer: writer.functions(nlevels, [(name, arity, type_term, tree)]),
        )
        return answers[0]

    def shadowed_abort(self):
        dropped = tuple(self._helpers)
        abort(self)
        if dropped:
            checker = shadow(self).reader.checker
            for name in dropped:
                del checker.functions[name]
            withdrawn(checker)

    monkeypatch.setattr(Kernel, "add_helper", shadowed_helper)
    monkeypatch.setattr(Kernel, "abort", shadowed_abort)
    monkeypatch.setattr(Kernel, "add_families", shadowed_families)
    monkeypatch.setattr(Kernel, "finish_functions", shadowed_functions)
    return shadows
