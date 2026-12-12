"""Native attribute lookup retains ordinary dictionary semantics without a temporary key."""
from __future__ import annotations

import os
import subprocess

from pcc.frontends.python.pipeline import compile_python

SEMANTICS = "import gc\nimport sys\n\nclass Box:\n    def __getattr__(self, name):\n        if name == 'unknown':\n            return 17\n        raise AttributeError(name)\n\nclass Alias:\n    def __hash__(self):\n        return hash('mixed')\n    def __eq__(self, other):\n        return other == 'mixed'\n\nclass Descriptor:\n    def __get__(self, inst, owner):\n        return 19\n    def __set__(self, inst, val):\n        pass\n\nclass WithDescriptor:\n    flag = Descriptor()\n\n\ndef main() -> None:\n    assert sys.implementation.name == 'pcc'\n    box = Box()\n    setattr(box, 'alpha', [1, 2, 3])\n    setattr(box, '中国', 8)\n    assert getattr(box, '中国') == 8\n    saved = getattr(box, 'alpha')\n    assert getattr(box, 'alpha') is saved\n    for i in range(60):\n        setattr(box, 'extra' + str(i), i)\n    for i in range(0, 60, 2):\n        delattr(box, 'extra' + str(i))\n    for i in range(1, 60, 2):\n        assert getattr(box, 'extra' + str(i)) == i\n    gc.collect()\n    assert getattr(box, 'alpha') is saved\n    assert getattr(box, 'unknown') == 17\n    try:\n        getattr(box, 'missing')\n        assert False\n    except AttributeError:\n        pass\n    other = Box()\n    other.__dict__[Alias()] = 42\n    assert getattr(other, 'mixed') == 42\n    desc = WithDescriptor()\n    desc.__dict__['flag'] = 10\n    assert desc.flag == 19\n    print('native dynamic-name lookup exact, fallback, GC and descriptor witness')\n\nif __name__ == '__main__':\n    main()\n"

ALLOCATION = "import gc\nimport sys\nimport time\nfrom pcc.extern import extern, c_int64\nallocation_count = extern('pcc_gc_metric_allocation_count', (), c_int64)\n\nclass Box:\n    mixed = -1\n\ndef main() -> None:\n    assert sys.implementation.name == 'pcc'\n    box = Box()\n    name = 'mixed'\n    box.__dict__[name] = 3\n    data = {name: 3}\n    assert getattr(box, name) == 3\n    mode = sys.argv[1]\n    n: int = 20000\n    total: int = 0\n    gc.collect()\n    before: int = allocation_count()\n    start: int = time.perf_counter_ns()\n    if mode == 'attr':\n        for i in range(n):\n            total += getattr(box, name)\n    else:\n        for i in range(n):\n            total += data[name]\n    elapsed: int = time.perf_counter_ns() - start\n    alloc: int = allocation_count() - before\n    assert total == 60000\n    assert alloc <= 8, alloc\n    print('ALLOCATION_OK')\n\nif __name__ == '__main__':\n    main()\n"

def test_dynamic_attribute_exact_key_preserves_semantics_and_elides_allocation(
    tmp_path, threaded_pcc_runtime_archive, monkeypatch,
):
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    monkeypatch.setenv("PCC_REFCOUNT_KIND", "atomic")
    env = dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent/host-python", PCC_HOST_PCC="/nonexistent/host-pcc")
    for name, program, args, expected in (
        ("semantics", SEMANTICS, [], "native dynamic-name lookup exact, fallback, GC and descriptor witness\n"),
        ("allocation", ALLOCATION, ["attr"], "ALLOCATION_OK\n"),
    ):
        source, binary = tmp_path / (name + ".py"), tmp_path / name
        source.write_text(program)
        compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                       runtime_archive=str(threaded_pcc_runtime_archive))
        run = subprocess.run([str(binary), *args], capture_output=True, text=True,
                             timeout=30, env=env)
        assert (run.returncode, run.stdout, run.stderr) == (0, expected, ""), (name, run.returncode, run.stdout, run.stderr)
