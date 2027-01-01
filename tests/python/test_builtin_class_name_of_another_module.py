"""A name that a module does not bind is the builtin.

https://docs.python.org/3/reference/executionmodel.html#resolution-of-names
Another module of the program can have a class of the same name, as
google.auth.exceptions has OSError. Only its importers mean that class.
"""
from tests.python.program_comparison import assert_same_as_cpython


ERRORS = '''
class CredentialsError(Exception):
    pass


class OSError(CredentialsError, EnvironmentError):
    """Hides the builtin in this module only."""


def fail():
    raise OSError("mine")
'''

USES = '''
import errors


def own():
    try:
        errors.fail()
    except errors.OSError as error:
        return error


def plain():
    return OSError


class Both(errors.CredentialsError, OSError):
    pass


class Value((OSError,)[0]):
    pass


class Wrapped(errors.CredentialsError, OSError):
    def __init__(self, cause: OSError) -> None:
        self.cause = cause
        super().__init__(cause.errno, cause.strerror)

    def first(self, cause: OSError) -> OSError:
        return cause


def code(error: OSError) -> int:
    return error.errno


def caught(error):
    try:
        raise error
    except OSError:
        return "builtin"
    except Exception:
        return "other"
'''

RENAMED = '''
from errors import OSError as CredentialsOSError


def names(mine: CredentialsOSError, other: OSError):
    return isinstance(mine, CredentialsOSError), isinstance(other, CredentialsOSError), OSError is CredentialsOSError


class Derived(OSError):
    pass
'''

PROGRAM = '''
import renamed
import uses


def names(cls):
    return [base.__module__ + "." + base.__name__ for base in cls.__mro__]


print(type(uses.own()).__module__, uses.plain() is OSError)
for cls in (uses.Both, uses.Value, uses.Wrapped, uses.errors.OSError, renamed.Derived):
    print(names(cls))
made = uses.Wrapped(OSError(3, "gone"))
print(made.errno, uses.code(made), made.first(made.cause) is made.cause)
print(uses.caught(made), uses.caught(uses.own()), uses.caught(uses.errors.CredentialsError()))
print(renamed.names(uses.own(), made))
'''


def test_builtin_class_name_of_another_module(tmp_path, python_program_compiler, pcc_runtime_archive):
    files = {"errors.py": ERRORS, "uses.py": USES, "renamed.py": RENAMED, "main.py": PROGRAM}
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)
