"""Count the instructions of one round of a loop in a native program, by function.

    python3 scripts/step_instructions.py PROGRAM SYMBOL [--listing FILE]

Loads ``step_instructions.c`` into PROGRAM, which must still be in its loop after
``--wait`` seconds, and takes its main thread through ``--count`` instructions one at a
time. A round goes from one call of SYMBOL to the next, so SYMBOL is a function that the
loop calls once. For the runtime of pcc compile the program with the archive to look at.
``--listing`` writes the instructions of that round in the order in which they ran.

The count has no noise, so it also shows a difference of one instruction, and on a busy
machine. It is not a time: a load that misses a cache counts as much as an add. Only
macOS on arm64. It stops and ends the process that it starts and touches no other.
"""

from __future__ import annotations

import argparse
import bisect
import collections
import itertools
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

STEPPER = Path(__file__).with_suffix(".c")


def output_of(*command) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def traced(program: str, count: int, wait: float) -> list[int]:
    """The addresses of the instructions that ran, as the file has them."""
    with tempfile.TemporaryDirectory() as folder:
        library, found = Path(folder, "stepper.dylib"), Path(folder, "addresses")
        output_of("cc", "-O1", "-dynamiclib", "-o", str(library), str(STEPPER))
        settings = {"STEP_OUT": str(found), "STEP_COUNT": str(count), "STEP_WAIT": str(round(wait * 1000)), "DYLD_INSERT_LIBRARIES": str(library)}
        done = subprocess.run(
            [os.path.abspath(program)], env={**os.environ, **settings}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=wait + 60,
        )
        if not found.exists():
            raise SystemExit(f"{program} ended before it was stepped: {done.stderr.strip()}")
        moved, *addresses = (int(word, 16) for word in found.read_text().split())
    return [address - moved for address in addresses]


class Functions:
    """The functions of a program, which pcc may put into several sections of code."""

    def __init__(self, program: str):
        self.sections = {
            name: range(int(start, 16), int(start, 16) + int(size, 16)) for name, start, size in re.findall(
                r"sectname (__text\S*)\n\s*segname __TEXT\n\s*addr (\S+)\n\s*size (\S+)", output_of("otool", "-l", program),
            )
        }
        named = [line.split(None, 2) for line in output_of("nm", "-n", program).splitlines() if line[:1] == "0"]
        self.names = {int(address, 16): name for address, kind, name in named if kind in "tTsS" and self.has(int(address, 16))}
        self.starts = sorted(self.names)

    def has(self, address: int) -> bool:
        return any(address in section for section in self.sections.values())

    def __call__(self, address: int) -> str:
        return self.names[self.starts[bisect.bisect_right(self.starts, address) - 1]] if self.has(address) else "(system)"

    def start(self, symbol: str) -> int:
        for address in self.starts:
            if self.names[address] in (symbol, "_" + symbol):
                return address
        raise SystemExit(f"no function {symbol}")


def rounds(addresses: list[int], first: int) -> list[list[int]]:
    """The whole rounds, each from one visit of ``first`` to the next."""
    marks = [index for index, address in enumerate(addresses) if address == first]
    return [addresses[start:end] for start, end in itertools.pairwise(marks)]


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("program")
    parser.add_argument("symbol")
    parser.add_argument("--count", type=int, default=7000, help="instructions to step, about 30000 a second")
    parser.add_argument("--wait", type=float, default=0.7, help="seconds before the first one")
    parser.add_argument("--listing", help="write the instructions of the round here")
    given = parser.parse_args(arguments)
    functions = Functions(given.program)
    found = rounds(traced(given.program, given.count, given.wait), functions.start(given.symbol))
    if not found:
        raise SystemExit(f"fewer than two calls of {given.symbol} in {given.count} instructions")
    lengths = sorted(map(len, found))
    # The round in the middle: a growing table or a collection makes a few of them longer.
    one = next(item for item in found if len(item) == lengths[len(lengths) // 2])
    print(f"{len(one)} instructions in a round; {len(found)} rounds of {lengths[0]} to {lengths[-1]}")
    for name, number in collections.Counter(map(functions, one)).most_common():
        print(f"{number:6} {name}")
    if given.listing:
        text = {
            int(at, 16): " ".join(words.split()) for section in functions.sections
            for at, words in re.findall(r"^([0-9a-f]{16})\s+(.*)$", output_of("otool", "-v", "-s", "__TEXT", section, given.program), re.M)
        }
        with open(given.listing, "w", encoding="utf-8") as listing:
            for name, inside in itertools.groupby(one, functions):
                print(name, file=listing)
                for address in inside:
                    print(f"  {address:x} {text.get(address, '?')}", file=listing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
