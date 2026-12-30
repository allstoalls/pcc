"""Files in reference cycles, next to CPython: closed once, errors reported, and written.

CPython finalizes a text file, its buffer and the raw file one by one. When a
lower one comes first, the upper one finds itself closed and drops what it had
buffered without a word. The files of pcc share one stream, so nothing is lost.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = '''
import gc
import json
import os
import sys

folder = sys.argv[1]
result = []
written = []
reports = []


def note(report):
    reports.append(report.exc_type.__name__)


sys.unraisablehook = note


def is_open(fd):
    try:
        os.fstat(fd)
    except OSError:
        return False
    return True


def content(path):
    with open(path, "rb") as file:
        return file.read().decode()


def itself(file):
    file.me = file


def through_the_layers(file):
    file.buffer.raw.top = file


def in_a_list(file):
    box = [file]
    box.append(box)
    file.box = box


def with_two_names(file):
    file.first = {"file": file}
    file.second = (file, file.first)


def leave(path, mode, buffering, link):
    file = open(path, mode, buffering)
    file.write("kept" if "b" not in mode else b"kept")
    link(file)
    return file.fileno()


def closed_by_the_program(path):
    with open(path, "w") as file:
        file.write("kept")
        file.me = file


def given_away(path):
    file = open(path, "w")
    file.write("kept")
    file.me = file
    return file.detach()


def an_error(path, collected):
    file = open(path, "w")
    file.write("lost")
    os.close(file.fileno())
    if collected:
        file.me = file


gc.collect()
gc.disable()
number = 0
for mode, buffering, link in [
    ("w", -1, itself), ("w", -1, through_the_layers), ("w", -1, in_a_list), ("w+", -1, with_two_names),
    ("wb", -1, itself), ("wb", -1, in_a_list), ("wb", 0, itself), ("ab", -1, with_two_names),
]:
    number += 1
    path = folder + "/" + str(number)
    fd = leave(path, mode, buffering, link)
    before = is_open(fd)
    gc.collect()
    result.append([number, before, is_open(fd)])
    written.append(content(path))

closed_by_the_program(folder + "/closed")
gc.collect()
result.append(content(folder + "/closed"))

below = given_away(folder + "/given")
gc.collect()
below.write(b" on")
below.close()
result.append(content(folder + "/given"))

try:
    raise KeyError("on its way")
except KeyError as error:
    for collected in (False, True):
        an_error(folder + "/error", collected)
        gc.collect()
        result.append([list(reports), str(error)])
        del reports[:]

for turn in range(200):
    leave(folder + "/many", "w", -1, itself)
    if turn % 50 == 49:
        gc.collect()
probe = os.open(folder + "/many", os.O_RDONLY)
result.append(probe < 50)
os.close(probe)
print(json.dumps([result, written]))
'''


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_a_file_in_a_cycle_ends_as_in_cpython(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "files.py", tmp_path / "files"
    source.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(source), str(binary), runtime_archive=pcc_runtime_archive)
    outputs = []
    for name, command in (("host", [sys.executable, "-c", PROGRAM]), ("native", [str(binary)])):
        folder = tmp_path / name
        folder.mkdir()
        ran = subprocess.run([*command, str(folder)], capture_output=True, text=True, timeout=60)
        assert ran.returncode == 0, ran.stderr
        result, written = json.loads(ran.stdout)
        outputs.append((result, ran.stderr))
    assert outputs[0] == outputs[1]
    assert written == ["kept"] * 8  # of the compiled program
