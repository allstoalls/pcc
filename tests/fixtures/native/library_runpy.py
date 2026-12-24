"""runpy, pkgutil and zipimport over source files found at run time."""
import importlib
import os
import pkgutil
import runpy
import shutil
import sys
import tempfile
import zipfile
import zipimport

folder = os.path.realpath(tempfile.mkdtemp())


def write(name, text):
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as stream:
        stream.write(text)
    return path


def clean(value):
    return str(value).replace(folder, "<folder>")


def show(label, call):
    try:
        print(label, clean(call()))
    except BaseException as error:
        print(label, type(error).__name__, clean(error))


script = write("script.py", '"""Doc."""\nimport sys\nprint("script", __name__, __package__, __spec__, __file__ == sys.argv[0])\ndef double(x):\n    return x * factor\nresult = double(21)\n')
got = runpy.run_path(script, init_globals={"factor": 2}, run_name="ran")
print(got["result"], got["__name__"], clean(got["__file__"]), got["__doc__"], "ran" in sys.modules)
write("pack/__init__.py", "__path__ = __import__('pkgutil').extend_path(__path__, __name__)\nname = __name__\n")
write("pack/__main__.py", 'import sys\nfrom . import tool\nprint("main of", __package__, __name__, tool.kind, __spec__.name)\n')
write("pack/tool.py", 'kind = "tool"\nif __name__ != "pack.tool":\n    print("tool as", __name__, __package__)\n')
write("pack/sub/__init__.py", "")
write("pack/sub/deep.py", "deep = 1\n")
write("pack/data.txt", "some data\n")
sys.path.insert(0, folder)
print(sorted(runpy.run_module("pack.tool")))
print(runpy.run_module("pack", run_name="__main__", alter_sys=True)["tool"].kind)
show("run missing", lambda: runpy.run_module("nothing_here"))
show("run missing path", lambda: runpy.run_path(os.path.join(folder, "gone.py")))
import pack

print([(info.name, info.ispkg, type(info.module_finder).__name__) for info in pkgutil.iter_modules([folder])])
print([info.name for info in pkgutil.walk_packages(pack.__path__, "pack.")])
print(pkgutil.get_data("pack", "data.txt"), pkgutil.resolve_name("pack.sub.deep:deep"), pkgutil.resolve_name("os.path.join") is os.path.join)
print(type(pkgutil.get_importer(folder)).__name__, pkgutil.get_importer(script))
show("resolve", lambda: pkgutil.resolve_name("pack:nothing"))

archive = os.path.join(folder, "lib.zip")
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as target:
    target.writestr("zipped.py", '"""In a zip."""\nvalue = 7\nplace = __file__\n')
    target.writestr("zpack/__init__.py", "from .part import part\n")
    target.writestr("zpack/part.py", "part = __name__\n")
    target.writestr("zpack/info.txt", "zip data")
    target.writestr("__main__.py", 'import zipped\nprint("zip main", __name__, zipped.value)\n')
sys.path.insert(0, archive)
import zipped
import zpack

print(zipped.value, clean(zipped.place), zipped.__doc__, zpack.part, type(zipped.__loader__).__name__)
print(pkgutil.get_data("zpack", "info.txt"), [(m.name, m.ispkg) for m in pkgutil.iter_modules([archive])])
importer = zipimport.zipimporter(archive)
print(clean(importer), importer.is_package("zpack"), importer.is_package("zipped"), clean(importer.get_filename("zpack")))
print(importer.get_source("zipped").splitlines()[1], importer.find_spec("absent"), clean(importer.archive), repr(importer.prefix))
show("zip error", lambda: zipimport.zipimporter(os.path.join(folder, "none.zip")))
show("zip missing", lambda: importer.get_code("absent"))
show("zip data", lambda: importer.get_data(os.path.join(archive, "nothing")))
sys.path.remove(archive)
print(sorted(runpy.run_path(archive))[:3])
sys.path.remove(folder)
shutil.rmtree(folder)
