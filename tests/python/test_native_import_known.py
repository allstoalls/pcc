"""An import of a module that has run answers from sys.modules, whatever a program did to it."""

import subprocess
import sys

FILES = {
    "shop/__init__.py": "names = []\n",
    "shop/part.py": "import shop\n\nshop.names.append('part')\nvalue = len(shop.names)\n",
    "shop/part_with_a_much_longer_name_of_its_own.py": "import shop\n\nshop.names.append('long')\nvalue = 'long'\n",
    "ring_a.py": "import ring_b\n\nname = 'a'\n\n\ndef other():\n    import ring_b\n    return ring_b.name\n",
    "ring_b.py": "import ring_a\n\nseen = hasattr(ring_a, 'name')\nname = 'b'\n\n\ndef other():\n    import ring_a\n    return ring_a.name\n",
    "main.py": '''
import gc
import sys
import types


def part():
    from shop import part
    return part


def value():
    from shop.part import value
    return value


def long_one():
    import shop.part_with_a_much_longer_name_of_its_own as module
    return module.value


def shop_names():
    import shop
    return shop.names


def tell(what, call):
    try:
        print(what, call())
    except (ImportError, AttributeError) as error:
        print(what, type(error).__name__, error)


for _ in range(3):
    tell("part", lambda: part().value)
    tell("value", value)
    tell("long", long_one)
    tell("names", shop_names)
first = part()
print(part() is first, first is sys.modules["shop.part"], type(first).__name__)

# Another object under the name, None, and none at all.
sys.modules["shop.part"] = other = types.SimpleNamespace(value="other")
tell("replaced", value)
sys.modules["shop.part"] = None
tell("none", value)
sys.modules["shop.part"] = first
tell("back", value)
del sys.modules["shop.part"]
tell("again", value)
tell("names", shop_names)
print(sys.modules["shop.part"] is first)

# What the spec says of a module that importlib runs, or never ran.
now = sys.modules["shop.part"]
for running in (True, False, 0, "", "x", None):
    now.__spec__._initializing = running
    tell("running", value)
    tell("running", value)
del now.__spec__._initializing
tell("no word", value)
tell("no word", value)
spec, now.__spec__ = now.__spec__, None
tell("no spec", value)
now.__spec__ = types.SimpleNamespace()
tell("empty spec", value)
tell("empty spec", value)
now.__spec__ = spec

import ring_a
import ring_b
print(ring_a.other(), ring_b.other(), ring_b.seen)


def many():
    for _ in range(20000):
        import shop.part
        import ring_a
        from shop import names
    return names, ring_a.name


counts = []
for _ in range(3):
    print(many())
    counts.append(sys.getrefcount(ring_a))
print(counts[1] - counts[0], counts[2] - counts[1])
gc.collect()
print(many(), part().value, long_one())
''',
}


def test_an_import_gives_the_entry_of_sys_modules(tmp_path, python_program_compiler, pcc_runtime_archive):
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    source, binary = tmp_path / "main.py", tmp_path / "main.out"
    expected = subprocess.run([sys.executable, str(source)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout.splitlines() == expected.stdout.splitlines()
