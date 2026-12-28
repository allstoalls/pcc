"""Call real stream builtins with reproducible noninteractive inputs."""

import io
import sys


def call_input(count: int) -> int:
    total = 0
    previous = sys.stdin
    sys.stdin = io.StringIO("ok\n" * count)
    try:
        for i in range(count):
            total += len(input())
    finally:
        sys.stdin = previous
    return total


def call_open(count: int) -> int:
    total = 0
    for i in range(count):
        with open(__file__, "rb") as stream:
            total += stream.read(3) == b'"""'
    return total


def call_print(count: int) -> int:
    total = 0
    output = io.StringIO()
    for i in range(count):
        print(i, file=output)
    total = len(output.getvalue())
    return total


CASES = {
    "core.builtin.input": (call_input, 128),
    "core.builtin.open": (call_open, 64),
    "core.builtin.print": (call_print, 182),
}
