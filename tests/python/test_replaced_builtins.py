"""What replaces a builtin, and which reads the replacement reaches."""

from pathlib import Path

import pytest

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python import replaced_builtins as replaced


@pytest.mark.parametrize("source, names", [
    ("import builtins\nbuiltins.open = f\n", ["open"]),
    ("import builtins as b\nb.open: object = f\nif b.input == f: pass\n", ["open"]),
    ("import builtins\nsetattr(builtins, 'log', f)\ngetattr(builtins, 'len')\n", ["log"]),
    ("import builtins\npatch.object(builtins, \"print\")\n", ["print"]),
    ("import builtins\nvars(builtins)['a'] = 1\nbuiltins.__dict__[\"b\"] = 2\nx = vars(builtins)['c'] == 3\n", ["a", "b"]),
    ("@patch('builtins.open')\ndef test(fake): pass\n", ["open"]),
    ("import builtins\nbuiltins.eval = f\nbuiltins.__import__ = f\nprint(builtins.len)\n", []),
    ("import builtins\nmonkeypatch.setattr('builtins.input', f)\nkind = 'builtins.tuple'\n", ["input"]),
    ("open = 3\n", []),
])
def test_replacements_are_found_in_the_text(source, names):
    assert replaced.replaced_names(source) == names


def test_the_compiler_replaces_no_builtin():
    root = Path(replaced.__file__).resolve().parents[2]
    texts = [path.read_text(encoding="utf-8") for path in root.rglob("*.py") if root / "stdlib" not in path.parents]
    assert len(texts) > 1000
    assert [name for text in texts for name in replaced.replaced_names(text)] == []


def test_every_module_that_reads_the_name_is_a_reader():
    sources = [("main", "import builtins\nbuiltins.open = f\n"), ("reader", "open('x')\n"), ("other", "x.open()\n_\n")]
    assert replaced.readers_of_replaced(sources, False) == {"reader": ["builtins.open"]}
    assert replaced.readers_of_replaced(sources, True)["other"] == ["builtins._"]
    assert replaced.readers_of_replaced(sources[1:], False) == {}
    assert replaced.add_readers({"reader": ["hook"]}, sources, False) == {"reader": ["hook", "builtins.open"]}


def _names(node, found):
    if isinstance(node, pp._Name):
        found.append(node.ident)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _names(item, found)
    elif hasattr(node, "__dataclass_fields__"):
        for field in node.__dataclass_fields__:
            _names(getattr(node, field), found)
    return found


@pytest.mark.parametrize("source, live", [
    ("x = open\n", True),
    ("def f(): return [open(n) for n in y]\n", True),
    ("def f(): return f'{open:>{open}}'\n", True),
    ("class C:\n    x = open\n    def f(self): return lambda: open\n", True),
    ("class C:\n    open = 1\n    def f(self): return open\n", True),
    ("def f(open): return open\n", False),
    ("def f():\n    open = 1\n    def g(): return open\n", False),
    ("f = lambda open: open\nx = [open for open in y]\n", False),
    ("def f(): return open\ndef open(): pass\n", False),
    ("def f[T](x: T): return x.open\n", False),
    ("def f(x: open, y: list[open]) -> open: z: open = x\n", False),
])
def test_only_reads_of_the_builtin_change(source, live):
    module = pp.parse(source)
    replaced.rename_replaced(module, ["other", "builtins.open"])
    found = _names(module.body, [])
    assert (replaced.PREFIX + "open" in found) is live
    if live and "open = 1" not in source:
        assert "open" not in found


def test_the_name_that_codegen_looks_up():
    assert replaced.live_name(replaced.PREFIX + "open") == "open"
    assert replaced.live_name("open") == ""
