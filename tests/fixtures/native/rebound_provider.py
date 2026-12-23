"""What the program imports; it takes names of its own the same way."""
try:
    from no_such_module import Stopped
except ImportError:
    class Stopped(Exception):
        "no module"

try:
    from os import no_such_name as pick
except ImportError:
    def pick(values: list) -> int:
        return max(values)


class Provided(Exception):
    "from the provider"


class Shape:
    kind = "provider"

    def __init__(self, a, b):
        self.a = a
        self.b = b
        self.extra = "extra"

    def describe(self):
        return "provider:" + str(self.a) + ":" + str(self.b)


def typed(x: int) -> str:
    return "provider" + str(x)


def plain(x):
    return ["provider", x]
