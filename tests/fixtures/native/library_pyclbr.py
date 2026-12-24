"""pyclbr reads the classes and functions of a module without importing it."""
import os
import pyclbr
import sys
import tempfile

SOURCES = {
    "shapes/__init__.py": "from .base import Shape\nfrom . import base as other\n\nclass Square(Shape, other.Named):\n    def area(self):\n        pass\n",
    "shapes/base.py": '''\
import lonely
from lonely import A as Ordered

class Shape:
    """A shape."""
    size = 1

    def area(self): pass

    @property
    def name(self):
        def inner():
            class Local: pass
        return inner

    async def later(self):
        pass

    class Part(object):
        def weigh(self): pass

class Named(Shape, Ordered, lonely.A, metaclass=type):
    def name(self): pass

async def load(a, b):
    def nested(): pass

@staticmethod
def plain(): pass

if True:
    def hidden(): pass
''',
    "lonely.py": "raise SystemExit\nfrom absent import thing\nclass A(thing): pass\ndef f(): pass\n",
}


def show(tree, indent=0):
    for name, item in sorted(tree.items(), key=lambda entry: getattr(entry[1], "lineno", -1)):
        if name == "__path__":
            print("  " * indent, name, [os.path.basename(path) for path in item])
            continue
        kind = type(item).__name__
        parent = None if item.parent is None else item.parent.name
        extra = ""
        if kind == "Class":
            extra = [base if isinstance(base, str) else (base.name, base.module) for base in item.super], item.methods
        else:
            extra = item.is_async
        print("  " * indent, kind, name, item.module, os.path.basename(item.file), item.lineno, item.end_lineno, parent, extra)
        show(item.children, indent + 1)


with tempfile.TemporaryDirectory() as folder:
    for path, text in SOURCES.items():
        path = os.path.join(folder, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
    for name in ("shapes.base", "shapes", "lonely"):
        print("==", name)
        show(pyclbr.readmodule_ex(name, [folder]))
    print(sorted(pyclbr.readmodule("shapes.base", [folder])))
    try:
        pyclbr.readmodule("absent_module", [folder])
    except ModuleNotFoundError as error:
        print(error, error.name)
    before = sys.argv
    sys.argv = ["pyclbr", os.path.join(folder, "lonely.py")]
    pyclbr._main()
    sys.argv = before
print(sorted(name for name in sys.modules if name in ("shapes", "lonely")))
tree = pyclbr.Class("m", "C", None, "m.py", 3)
print(tree.methods, tree.super, tree.end_lineno, pyclbr.Function("m", "f", "m.py", 4, parent=tree).parent.name)
print(tree.children["f"].is_async, tree.methods)
