"""Names of a star import that the module also defines itself."""
import functools

import star_imported_names

try:
    from star_imported_names import *
except ImportError:
    LIMIT = 0

    class Record:
        def kind(self):
            return "own"

    def conventions():
        return {}

    def compare(left, right):
        return None

_conventions = conventions
_overrides = {}


@functools.wraps(_conventions)
def conventions():
    found = _conventions()
    found.update(_overrides)
    return found


def order(*values):
    return [compare(a, b) for a in values for b in values]


print(conventions(), order(1, 2), LIMIT, Record().kind())
print(_conventions is star_imported_names.conventions, conventions is star_imported_names.conventions)
print(compare is star_imported_names.compare, Record is star_imported_names.Record)
_overrides["point"] = ","
print(conventions(), conventions.__name__)

try:
    from star_imported_names import *
except ImportError:
    pass
print(conventions is star_imported_names.conventions, conventions())


def compare(left, right):
    return "own"


print(compare(1, 2), order(1), compare is star_imported_names.compare)
