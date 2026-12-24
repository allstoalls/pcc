"""Calling a weak reference while another thread drops the last reference."""

import subprocess
import textwrap

import pytest

PROGRAM = """
    import threading
    import weakref


    class Item:
        def __init__(self, number):
            self.number = number
            self.pair = [number, number]


    def replace(slots, index):
        for number in range(30000):
            item = Item(number)
            slots[index] = weakref.ref(item)
            item = None


    def read(slots, stop, wrong):
        while not stop.is_set():
            for ref in slots:
                item = ref()
                if item is not None and item.pair != [item.number, item.number]:
                    wrong.append(item)


    first = Item(0)
    slots = [weakref.ref(first)] * 3
    stop = threading.Event()
    wrong = []
    readers = [threading.Thread(target=read, args=(slots, stop, wrong)) for _ in range(3)]
    writers = [threading.Thread(target=replace, args=(slots, index)) for index in range(3)]
    for thread in readers + writers:
        thread.start()
    for thread in writers:
        thread.join()
    stop.set()
    for thread in readers:
        thread.join()
    print(len(wrong), [ref() for ref in slots])
"""


@pytest.mark.integration
def test_reference_or_none(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(textwrap.dedent(PROGRAM), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    for _ in range(3):
        run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
        assert (run.returncode, run.stdout, run.stderr) == (0, "0 [None, None, None]\n", "")
