"""Stable, source-located diagnostics for the owned C++ frontend."""


class CppDiagnostic(ValueError):
    def __init__(self, code, message, coord):
        self.code = code
        self.message = message
        self.coord = coord
        super().__init__(f"{coord}: {code}: {message}")


class SubstitutionFailure(CppDiagnostic):
    """[temp.deduct]/8: a type that these template arguments cannot form.

    The candidate function template is then not viable. A definition that is
    instantiated on the way reports a CppDiagnostic instead, which is an error.
    """


def noted(error, note):
    """The same diagnostic with a note after its message."""
    kind = SubstitutionFailure if isinstance(error, SubstitutionFailure) else CppDiagnostic
    return kind(error.code, error.message + " (" + note + ")", error.coord)
