"""Items leave a deque at both ends in the order that they have in CPython.

The deque keeps its items in the middle of one list and moves them when an end
has no room left, so the programs grow and shrink it past many such moves.
"""

import subprocess
import sys
import textwrap

PROGRAM = """
    import collections


    def step(state):
        return (state * 1103515245 + 12345) % 2 ** 31


    def run(state, top, maxlen):
        queue, made, trace = collections.deque(maxlen=maxlen), 0, 0
        filling = True
        for _ in range(6000):
            state = step(state)
            if filling and len(queue) >= top or not queue:
                filling = not queue
            choice = (state >> 8) % 10
            if choice < 8 if filling else choice < 2:
                if state >> 20 & 1:
                    queue.append(made)
                else:
                    queue.appendleft(made)
                made += 1
            elif queue:
                gone = queue.pop() if state >> 20 & 1 else queue.popleft()
                trace = (trace * 31 + gone + len(queue)) % 1000003
            if choice == 9 and queue:
                trace = (trace * 31 + queue[len(queue) // 2] + queue[0] + queue[-1]) % 1000003
        return trace, list(queue)


    for top in (1, 2, 5, 31, 32, 33, 34, 70, 400):
        print(top, run(top, top, None))
        print(top, run(top + 7, top, top))

    fifo = collections.deque(range(40))
    print([fifo.popleft() for _ in range(40)], len(fifo))
    lifo = collections.deque()
    lifo.extendleft(range(40))
    print([lifo.pop() for _ in range(40)], len(lifo))
    for take in (fifo.pop, fifo.popleft):
        try:
            take()
        except IndexError as error:
            print(error)
    items = collections.deque([1, 2, 3])
    try:
        for item in items:
            items.popleft()
    except RuntimeError as error:
        print(error, items)
    """


def test_ends_match_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / "ends.py", tmp_path / "ends.out"
    source.write_text(textwrap.dedent(PROGRAM), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, "")
