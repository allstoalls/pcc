"""modulefinder over a small tree of source files."""
import modulefinder
import os
import shutil

FILES = {
    "main.py": "import alpha\nfrom pack import second, missing\nfrom pack.inner import *\nimport pack.first as pf\nimport nowhere\n"
               "lazy import later\ndef f():\n    global counted\n    counted = 1\n    import hidden\n    class C:\n        from alpha import value\nx, (y, z) = 1, (2, 3)\n",
    "alpha.py": "value = 1\nimport beta.gone\n",
    "beta.py": "",
    "hidden.py": "raise 1\n",
    "later.py": "import alpha\n",
    "broken.py": "def (:\n",
    "pack/__init__.py": "from . import first\nfrom .second import thing\n",
    "pack/first.py": "from ..pack import second\nimport broken\n",
    "pack/second.py": "thing = 5\n",
    "pack/inner/__init__.py": "one = two = 1\nfrom .deep import *\n",
    "pack/inner/deep.py": "three = 3\n",
    "space/part.py": "part = 1\n",
}
folder = os.path.abspath("modulefinder_tree")
try:
    for name, text in FILES.items():
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as file:
            file.write(text)
    finder = modulefinder.ModuleFinder([folder], excludes=["excluded"], replace_paths=[(folder, "/new")])
    finder.run_script(os.path.join(folder, "main.py"))
    for name in sorted(finder.modules):
        module = finder.modules[name]
        print(name, sorted(module.globalnames), sorted(module.starimports), module.__code__.co_filename,
              repr(module).replace(folder, "FOLDER"))
    print(sorted(finder.badmodules.items()))
    print(finder.any_missing(), finder.any_missing_maybe())
    finder.import_hook("space.part")
    print(finder.modules["space"].__path__ is not None, finder.modules["space.part"])
    try:
        finder.import_hook("nothing")
    except ImportError as error:
        print(type(error).__name__, error, error.name)
    finder.report()
finally:
    shutil.rmtree(folder)
