"""Native ``collections.abc`` import and Mapping mixin surface."""
from __future__ import annotations

import os
import subprocess


def test_collections_abc_mapping_surface_no_libpython(tmp_path):
    source = tmp_path / "prog.py"
    source.write_text(
        "from collections.abc import Callable, Collection, Iterator, Mapping, Sequence\n"
        "class Values(Mapping):\n"
        "    def __init__(self):\n"
        "        self.data = {'a': 1, 'b': 2}\n"
        "    def __getitem__(self, key):\n"
        "        return self.data[key]\n"
        "    def __iter__(self):\n"
        "        return iter(self.data)\n"
        "    def __len__(self):\n"
        "        return len(self.data)\n"
        "values = Values()\n"
        "print(values.get('a'), values.get('z', 9))\n"
        "print(list(values.keys()), len(values.keys()), 'a' in values.keys())\n"
        "print(list(values.items()), ('b', 2) in values.items())\n"
        "print(list(values.values()), type(values.values()).__name__)\n"
        "print(Callable.__name__, Collection.__name__, Iterator.__name__, Sequence.__name__)\n",
        encoding="utf-8",
    )
    executable = tmp_path / "prog_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    build = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(source),
            "-o",
            str(executable),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        env=env,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=20, env=env
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "1 9",
        "['a', 'b'] 2 True",
        "[('a', 1), ('b', 2)] True",
        "[1, 2] ValuesView",
        "Callable Collection Iterator Sequence",
    ]


def test_sys_version_guarded_collections_abc_class_alias_no_libpython(tmp_path):
    source = tmp_path / "prog.py"
    source.write_text(
        "import sys\n"
        "if sys.version_info >= (3, 12):\n"
        "    from collections.abc import Buffer as _Buffer\n"
        "else:\n"
        "    class _Buffer:\n"
        "        pass\n"
        "print(_Buffer.__name__)\n",
        encoding="utf-8",
    )
    executable = tmp_path / "prog_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    build = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(source),
            "-o",
            str(executable),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        env=env,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=20, env=env
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "Buffer"


def test_collections_abc_mutable_mixins_and_register_no_libpython(tmp_path):
    # C extensions take these from collections.abc: protobuf's upb registers
    # its containers with MutableSequence/MutableMapping and copies
    # MutableMapping's methods onto its map types.  CPython 3.14 prints the
    # same lines.
    source = tmp_path / "prog.py"
    source.write_text(
        'import collections.abc\n'
        '\n'
        '\n'
        'class Box(collections.abc.MutableMapping):\n'
        '    def __init__(self):\n'
        '        self.data = {}\n'
        '\n'
        '    def __getitem__(self, key):\n'
        '        return self.data[key]\n'
        '\n'
        '    def __setitem__(self, key, value):\n'
        '        self.data[key] = value\n'
        '\n'
        '    def __delitem__(self, key):\n'
        '        del self.data[key]\n'
        '\n'
        '    def __iter__(self):\n'
        '        return iter(list(self.data))\n'
        '\n'
        '    def __len__(self):\n'
        '        return len(self.data)\n'
        '\n'
        '\n'
        'class Row(collections.abc.MutableSequence):\n'
        '    def __init__(self):\n'
        '        self.items = []\n'
        '\n'
        '    def __getitem__(self, index):\n'
        '        return self.items[index]\n'
        '\n'
        '    def __setitem__(self, index, value):\n'
        '        self.items[index] = value\n'
        '\n'
        '    def __delitem__(self, index):\n'
        '        del self.items[index]\n'
        '\n'
        '    def __len__(self):\n'
        '        return len(self.items)\n'
        '\n'
        '    def insert(self, index, value):\n'
        '        self.items.insert(index, value)\n'
        '\n'
        '\n'
        'b = Box()\n'
        'b.update({"a": 1}, c=3)\n'
        'print(sorted(b.keys()), b.setdefault("d", 4), b.pop("a"), b.pop("zz", 9))\n'
        'print(b == {"c": 3, "d": 4}, b != {"c": 3}, len(b))\n'
        'b.clear()\n'
        'print(len(b))\n'
        'r = Row()\n'
        'r.extend([1, 2, 3])\n'
        'r.append(4)\n'
        'r.reverse()\n'
        'print(r.items, r.pop(), r.items)\n'
        'r.remove(3)\n'
        'r += [7]\n'
        'print(r.items, r.index(7), r.count(2))\n'
        'print(collections.abc.MutableSequence.register(int) is int)\n'
        'print(collections.abc.MutableMapping.register(dict) is dict)\n',
        encoding="utf-8",
    )
    executable = tmp_path / "prog_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    build = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(source),
            "-o",
            str(executable),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        env=env,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=20, env=env
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "['a', 'c'] 4 1 9",
        'True True 2',
        '0',
        '[4, 3, 2] 1 [4, 3, 2]',
        '[4, 2, 7] 2 1',
        'True',
        'True',
    ]
