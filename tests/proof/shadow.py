"""The second checker beside the kernel, in every proof test.

``follow`` replaces the kernel's three deciding methods for the length of a
test.  Each declaration the kernel decides is written as certificate lines and
given to :mod:`pcc.proof.recheck`, which must accept or reject it as well.
"""

from __future__ import annotations

from pcc.proof import kernel as kernel_module
from pcc.proof import recheck
from pcc.proof.certificate import Writer, certificate_lines

Kernel = kernel_module.Kernel


class Disagreement(AssertionError):
    """The two checkers reached different verdicts."""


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
            checker.forget()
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
    add_data, finish_functions = Kernel.add_data, Kernel.finish_functions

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

    def shadowed_data(self, name, nparams, type_term, constructors, nlevels=0):
        if not self.idle:
            return add_data(self, name, nparams, type_term, constructors, nlevels)
        constructors = tuple(constructors)
        decide(
            self,
            lambda: add_data(self, name, nparams, type_term, constructors, nlevels),
            lambda writer: writer.data(name, nlevels, nparams, type_term, constructors),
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

    monkeypatch.setattr(Kernel, "add_data", shadowed_data)
    monkeypatch.setattr(Kernel, "finish_functions", shadowed_functions)
    return shadows
