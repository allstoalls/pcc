"""A lookup that finds its key at the first place of the probe order answers there.

Keys that share a place, a hash or most of their text, a place whose entry was
deleted, and keys of other types that equal the one looked for have to go on to
the whole probe. The program runs the same work before and after it starts a
thread: with one thread the tables are read without their locks.
"""

import subprocess
import sys
import textwrap

PROGRAM = '''
import threading


class Name(str):
    pass


class Odd(str):
    def __eq__(self, other):
        return str(other).endswith("odd")

    def __hash__(self):
        return hash("odd")


class Alike:
    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        return self.value == other

    def __hash__(self):
        return hash(self.value)


def texts():
    """Texts of every short length that differ in one place."""
    found = []
    for length in range(19):
        base = "abcdefghijklmnopqrs"[:length]
        found.append(base)
        for at in range(length):
            found.append(base[:at] + "Z" + base[at + 1:])
    return found


def of_texts():
    words = texts()
    table = {}
    for number, word in enumerate(words):
        table[word] = number
    seen = []
    for word in words:
        copy = "".join(list(word))
        seen.append((table[copy], table.get(copy + "!"), copy in table, table.get(copy[:-1] + "Y")))
    return len(table), seen


def of_numbers():
    table = {number: str(number) for number in range(-40, 40)}
    seen = [table[number] for number in range(-40, 40)]
    seen += [table.get(True), table.get(1.0), table.get(-1), table.get(-2), table.get(2.5), table.get(1 << 70), table.get("1")]
    table[1 << 70] = "big"
    table[-1] = "minus"
    table[True] = "true"
    return seen, table[1 << 70], table[-1], table[-2], table[1], table.get(Alike(7)), list(table)[:3]


def of_deleted():
    table = {}
    for number in range(200):
        table["k" + str(number)] = number
        table[number * 8] = number
    for number in range(0, 200, 3):
        del table["k" + str(number)]
        del table[number * 8]
    seen = [table.get("k" + str(number)) for number in range(200)] + [table.get(number * 8) for number in range(200)]
    for number in range(0, 200, 6):
        table["k" + str(number)] = -number
    return seen, [table.get("k" + str(number)) for number in range(200)], len(table)


def of_equal_keys():
    table = {Name("one"): 1, Alike("two"): 2, "three": 3, Alike(4): 4, 5: 5}
    seen = [table.get("one"), table.get("two"), table.get(Name("three")), table.get(4), table.get(Alike(5)), table.get(Alike("three"))]
    table["one"] = 10
    table["two"] = 20
    table[4] = 40
    odd = {Odd("x"): "odd"}
    seen += [odd.get("odd"), odd.get("even"), "odd" in odd]
    odd["odd"] = "again"
    return seen, list(table.values()), len(table), list(odd.values())


def of_owned_values():
    table = {}
    for number in range(50):
        table["v" + str(number)] = [number]
    kept = [table["v" + str(number)] for number in range(50)]
    for number in range(50):
        table["v" + str(number)] = None
    made = [table.setdefault("w" + str(number), [number]) for number in range(5)]
    popped = table.pop("w3"), table.pop("w3", "gone")
    return kept[:3], sum(item[0] for item in kept), made, popped


def everything():
    return [of_texts(), of_numbers(), of_deleted(), of_equal_keys(), of_owned_values()]


alone = everything()
for part in alone:
    print(part)

results = [None, None]


def work(place):
    results[place] = everything()


workers = [threading.Thread(target=work, args=(place,)) for place in range(2)]
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
print(results[0] == alone, results[1] == alone, everything() == alone)
'''

#: Transactions on two containers and on all of them, before the first thread, across its start and with it.
CONTAINERS = '''
import threading

shared, table, numbers = [], {}, set()


def work(number):
    for i in range(3000):
        shared.append(number * 10000 + i)
        table[number * 10000 + i] = i
        numbers.add(number * 10000 + i)
        if i % 3 == 0:
            table.pop(number * 10000 + i)
            numbers.discard(number * 10000 + i)


def summary():
    return len(shared), sum(shared), len(table), sum(table.values()), len(numbers), sum(numbers)


def two():
    left, right = [1, 2, 3], [4, 5]
    left.extend(right)
    right[:] = left
    left += left
    joined = {1: 2}
    joined.update({3: 4})
    both = {1, 2} | {3}
    both |= {4}
    both &= {1, 4, 9}
    return left, right, joined, sorted(both), left == right, left < right


work(1)
print(summary(), two())
threads = [threading.Thread(target=work, args=(number,)) for number in range(2, 5)]
for thread in threads:
    thread.start()
work(5)
for thread in threads:
    thread.join()
print(summary(), two())
work(6)
print(summary(), two(), sorted(shared)[-1])
'''


def run_both(tmp_path, compiler, archive, program, name):
    source, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    source.write_text(textwrap.dedent(program), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compiler(str(source), str(binary), backend="self", runtime_archive=archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_a_dict_finds_what_the_whole_probe_finds(tmp_path, python_program_compiler, pcc_runtime_archive):
    expected, native = run_both(tmp_path, python_program_compiler, pcc_runtime_archive, PROGRAM, "places")
    assert native == expected


def test_containers_stay_whole_when_threads_start(tmp_path, python_program_compiler, pcc_runtime_archive):
    expected, native = run_both(tmp_path, python_program_compiler, pcc_runtime_archive, CONTAINERS, "containers")
    assert native == expected
