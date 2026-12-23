"""String ordering, int-to-text and young collections agree with CPython."""
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

ORDER_PROGRAM = r'''
def sign(left, right):
    return (left > right) - (left < right)


def pieces():
    # Lengths around the four- and eight-byte steps of the comparison, and
    # code points whose UTF-8 bytes are above 0x7f in every position.
    alphabet = ["\x00", "\x01", "a", "b", "\x7f", "\x80", "\xff", "\u0100",
                "\u07ff", "\u0800", "\ud7ff", "\ue000", "\uffff", "\U00010000",
                "\U0010ffff"]
    state = 20261223

    def below(limit):
        nonlocal state
        state = (state * 1103515245 + 12345) % 2147483648
        return state // 65536 % limit

    def text(limit):
        return "".join([alphabet[below(len(alphabet))] for _ in range(below(limit))])

    result = []
    for _ in range(4000):
        prefix = text(10)
        result.append((prefix + text(6), prefix + text(6)))
    return result


def main():
    total = 0
    for left, right in pieces():
        order = sign(left, right)
        by_points = sign([ord(item) for item in left], [ord(item) for item in right])
        if order != by_points or (left == right) != (order == 0):
            print("wrong", ascii(left), ascii(right), order, by_points)
        if (left <= right) != (order <= 0) or (left >= right) != (order >= 0):
            print("wrong bounds", ascii(left), ascii(right))
        total = total * 3 % 1000003 + order + 1
    print(total)
    words = ["word" + str(index * 7919 % 1000) for index in range(1000)]
    words += [word[:4] for word in words[:3]] + ["", "w", "word1", "word10", "word1\x00"]
    ordered = sorted(words)
    print(ordered[:12], ordered[-3:], len(ordered))
    print(all(left <= right for left, right in zip(ordered, ordered[1:])))
    print(sorted(words, reverse=True) == ordered[::-1], min(words) == "", max(words))
    same = "shared" + str(1)
    print(same < same, same <= same, sorted([same, same]) == [same, same])


main()
'''

INT_PROGRAM = r'''
def main():
    values = [0, 1, 9, 10, 11, 99, 100, 101, 999, 1000, 1001, 123456789]
    for power in range(0, 25):
        for offset in (-1, 0, 1):
            values.append(10 ** power + offset)
    for power in (30, 31, 32, 59, 60, 61, 62, 63, 64, 65):
        for offset in (-1, 0, 1):
            values.append(2 ** power + offset)
    for value in values:
        text = str(value)
        negative = str(-value)
        if int(text) != value or int(negative) != -value or f"{value}" != text:
            print("wrong", value)
        print(text, negative, repr(-value))


main()
'''

# Young collections with more newcomers than the view's node array holds, a
# finalizer that takes a complete snapshot while the young view exists, one
# that resurrects its object, weak references, and references from young
# objects to older ones and back.
YOUNG_PROGRAM = r'''
import gc
import weakref

EVENTS = []
KEPT = []


class Node:
    def __init__(self, name, other=None):
        self.name = name
        self.other = other
        self.items = [self, other]


class Looking(Node):
    def __del__(self):
        EVENTS.append(("looking", self.name, any(item is KEPT for item in gc.get_objects())))


class Returning(Node):
    def __del__(self):
        EVENTS.append(("returning", self.name))
        KEPT.append(self)


def cycle(kind, name):
    left = kind(name)
    right = kind(name + "'", left)
    left.other = right
    return weakref.ref(left), weakref.ref(right)


def main():
    old = [Node("old" + str(index)) for index in range(50)]
    gc.collect()
    for size in (10, 3000, 9000, 20000, 9000, 10):
        # Disabled collection lets the newcomers pile up past the array.
        gc.disable()
        live = [Node(index, old[index % 50]) for index in range(size)]
        for index in range(0, size, 7):
            old[index % 50].other = live[index]
        dead = [cycle(Node, "dead" + str(index)) for index in range(size // 10)]
        gc.enable()
        extra = [[index] for index in range(6000)]
        gc.collect()
        print(size, sum(first() is None and second() is None for first, second in dead),
              sum(node.other is old[index % 50] and node.items[0] is node
                  for index, node in enumerate(live)), len(extra))
        print(sum(node.other is not None and node.other.items[0] is node.other for node in old))
    references = [cycle(Looking, "seen"), cycle(Returning, "back")]
    gc.collect()
    print(sorted(EVENTS))
    print([reference() is None for reference in references[0]], sorted(node.name for node in KEPT))
    print(KEPT[0].other.other is KEPT[0], KEPT[0].items[0] is KEPT[0])
    del references
    KEPT.clear()
    gc.collect()
    print(len(EVENTS), len(old), gc.garbage)


main()
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program", [
    ("order", ORDER_PROGRAM), ("int_text", INT_PROGRAM), ("young", YOUNG_PROGRAM),
])
def test_compiled_program_matches_cpython(tmp_path, name, program):
    source = tmp_path / (name + ".py")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    assert "wrong" not in expected.stdout
    binary = tmp_path / name
    compile_python(str(source), str(binary))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert actual.returncode == 0, actual.stderr
    assert actual.stdout == expected.stdout
