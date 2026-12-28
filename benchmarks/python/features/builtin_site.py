"""Exercise the site-provided help function without a terminal or a pager."""

import io
import sys


def example(value):
    """Return the successor of this integer."""
    return value + 1


def call_help(count: int) -> int:
    total = 0
    previous = sys.stdout
    try:
        for i in range(count):
            output = io.StringIO()
            sys.stdout = output
            help(example)
            total += "Return the successor" in output.getvalue()
    finally:
        sys.stdout = previous
    return total


CASES = {
    "core.builtin.help": (call_help, 64),
}
