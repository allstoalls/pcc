"""The import system: finders, loaders, specs and source files found at run time."""
import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile

folder = os.path.realpath(tempfile.mkdtemp())


def write(name, text):
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as stream:
        stream.write(text)
    return path


def clean(value):
    return str(value).replace(folder, "<folder>").replace(os.path.dirname(os.path.abspath(__file__)), "<here>")


def show(label, call):
    try:
        print(label, clean(call()))
    except BaseException as error:
        print(label, type(error).__name__, clean(error), getattr(error, "name", "-"), clean(getattr(error, "path", "-")))


print([getattr(finder, "__name__", type(finder).__name__) for finder in sys.meta_path if "Linked" not in finder.__name__])
print(len(sys.path_hooks) > 0, type(sys.path_importer_cache).__name__)
show("missing", lambda: importlib.import_module("nosuch_module"))
show("missing below", lambda: importlib.import_module("nosuch.module"))
show("not a package", lambda: importlib.import_module("os.path.x"))
show("spec missing", lambda: importlib.util.find_spec("nosuch_module"))
spec = importlib.util.find_spec("json")
print(spec.name, spec.origin.endswith("json/__init__.py"), spec.parent, spec.has_location, len(spec.submodule_search_locations))
show("spec sys", lambda: importlib.util.find_spec("sys"))
show("spec builtin", lambda: importlib.machinery.BuiltinImporter.find_spec("sys"))

write("late_one.py", '"""Doc of late_one."""\nimport sys\nvalue = 41\nprint("late_one runs", __name__, __package__ == "", __spec__.name, type(__loader__).__name__)\n\ndef add(n):\n    return value + n\n\nclass Thing:\n    def hello(self):\n        return "hello from " + __name__\n')
write("late_pkg/__init__.py", 'print("late_pkg runs", __package__, __path__ == list(__path__))\nfrom . import inner\nfrom .inner import leaf as renamed\n')
write("late_pkg/inner.py", 'from .. import nothing\n'.replace("from .. import nothing\n", "") + 'leaf = "leaf"\nname = __name__\n')
write("late_pkg/other.py", 'from .inner import leaf\nfrom late_pkg import inner\nwhole = leaf + inner.name\n')
write("bad_syntax.py", "x = = 1\n")
write("raises.py", "before = 1\nraise ValueError('from raises')\n")
write("space/part.py", "where = __name__\n")
sys.path.insert(0, folder)
importlib.invalidate_caches()

import late_one

print(late_one.add(1), late_one.Thing().hello(), late_one.__doc__, clean(late_one.__file__))
print(late_one.__spec__.origin == late_one.__file__, late_one.__spec__.name)
import late_pkg.other as other

print(other.whole, sys.modules["late_pkg"].renamed, "late_pkg.inner" in sys.modules)
from late_pkg import inner, other as again

print(inner.leaf, again is other)
show("bad syntax", lambda: importlib.import_module("bad_syntax"))
show("raises", lambda: importlib.import_module("raises"))
print("raises" in sys.modules, "bad_syntax" in sys.modules)
show("from missing", lambda: __import__("late_one", fromlist=("nothing",)))
try:
    from late_one import nothing
except ImportError as error:
    print(type(error).__name__, clean(error), error.name, error.name_from)
try:
    from late_pkg import nothing
except ImportError as error:
    print(type(error).__name__, clean(error), error.name, error.name_from)
import space.part

print(space.part.where, type(space.__spec__.loader).__name__, getattr(space, "__file__", None), clean(list(space.__path__)))

write("late_one.py", 'value = 100\nprint("late_one runs again", "add" in globals())\n')
print(importlib.reload(late_one) is late_one, late_one.value, late_one.add(1))


class Virtual(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Modules that exist nowhere but here."""

    def find_spec(self, fullname, path, target=None):
        if fullname.startswith("virtual"):
            return importlib.machinery.ModuleSpec(fullname, self, is_package=fullname == "virtual")
        return None

    def create_module(self, spec):
        print("create", spec.name)
        return None

    def exec_module(self, module):
        print("exec", module.__name__, module.__package__)
        module.answer = len(module.__name__)


finder = Virtual()
sys.meta_path.insert(0, finder)
import virtual.deep

print(virtual.answer, virtual.deep.answer, virtual.__spec__.loader is finder, virtual.__path__)
from virtual import third

print(third.answer)
del sys.modules["virtual.third"]
print(importlib.import_module(".third", "virtual") is third)
sys.meta_path.remove(finder)

path = write("elsewhere/direct.py", "print('direct', __name__, __file__ == __spec__.origin)\nresult = sum(range(5))\n")
spec = importlib.util.spec_from_file_location("direct_name", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(module.result, "direct_name" in sys.modules, clean(module))
loader = importlib.machinery.SourceFileLoader("again_name", path)
print(loader.is_package("again_name"), clean(loader.get_filename("again_name")), loader.get_source("again_name").count("\n"))
code = loader.get_code("again_name")
print(type(code).__name__, code.co_name, clean(code.co_filename))
show("wrong name", lambda: loader.get_filename("other"))
print(importlib.util.resolve_name(".x", "a.b"), importlib.util.resolve_name("..x", "a.b"))
show("beyond", lambda: importlib.util.resolve_name("...x", "a.b"))
lazy_spec = importlib.util.spec_from_file_location("lazy_name", path)
lazy_spec.loader = importlib.util.LazyLoader(lazy_spec.loader)
lazy = importlib.util.module_from_spec(lazy_spec)
lazy_spec.loader.exec_module(lazy)
print("lazy made", type(lazy).__name__)
print(lazy.result, type(lazy).__name__)
sys.path.remove(folder)
shutil.rmtree(folder)
