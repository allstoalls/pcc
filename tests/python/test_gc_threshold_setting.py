"""PCC_GC_THRESHOLD has the effect of gc.set_threshold, so a test that sets it runs under the collector."""

from __future__ import annotations

import os
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = '''
import gc
class Node:
    def __init__(self, number):
        self.number = number
        self.me = self
def main():
    first = gc.get_threshold()
    kept = []
    for number in range(20000):
        node = Node(number)
        if number % 100 == 0:
            kept.append([number, {"node": node}])
    total = sum(item[1]["node"].number for item in kept)
    collections = sum(generation["collections"] for generation in gc.get_stats())
    gc.set_threshold(7)
    print(first[0], total, collections, gc.get_threshold()[0])
main()
'''


@pytest.mark.integration
def test_the_setting_is_the_threshold_that_the_collector_uses(tmp_path, pcc_runtime_archive):
    source = tmp_path / "pressure.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "pressure"
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))

    def run(setting):
        environment = {name: value for name, value in os.environ.items() if name != "PCC_GC_THRESHOLD"}
        if setting is not None:
            environment["PCC_GC_THRESHOLD"] = setting
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
        assert (result.returncode, result.stderr) == (0, ""), (setting, result)
        threshold, total, collections, changed = map(int, result.stdout.split())
        assert (total, changed) == (1990000, 7), setting
        return threshold, collections

    usual = run(None)
    assert usual[0] == 2000 and usual[1] > 0
    assert run("") == run("x") == run("-1") == run("10 ") == usual
    assert run("0") == (0, 0)
    assert run("99999999999999999999") == (2147483647, 0)
    threshold, collections = run("1")
    assert threshold == 1 and collections > 10 * usual[1]
