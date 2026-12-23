"""importlib.metadata over a folder of made-up distributions."""
import importlib.metadata as metadata
import os
import sys
import tempfile
from unittest.case import SkipTest, TestCase, skipIf

FILES = {
    "Sample_Pkg.one-1.2.dist-info/METADATA": (
        "Metadata-Version: 2.1\nName: Sample-Pkg.one\nVersion: 1.2\nClassifier: A\nClassifier: B\n"
        "Requires-Dist: other (>=1)\nRequires-Dist: more; extra == 'x'\n\nThe text.\nTwo lines.\n"
    ),
    "Sample_Pkg.one-1.2.dist-info/entry_points.txt": (
        "[console_scripts]\n# a comment\nrun = os.path:join\nlist = os:listdir [extra1, extra2]\n\n[other]\nrun = os\n"
    ),
    "Sample_Pkg.one-1.2.dist-info/RECORD": (
        'sample/__init__.py,sha256=abc,3\n"sample/a,b.py",,\nsample/gone.py,,\nSample_Pkg.one-1.2.dist-info/RECORD,,\n'
    ),
    "Sample_Pkg.one-1.2.dist-info/direct_url.json": '{"url": "file:///x", "dir_info": {"editable": true}}',
    "sample/__init__.py": "x=1",
    "sample/a,b.py": "",
    "older-0.5.egg-info/PKG-INFO": "Name: older\nVersion: 0.5\n",
    "older-0.5.egg-info/requires.txt": "first>=2\n\n[extra]\nsecond\n\n[more:python_version < '3']\nthird\n",
    "bare-3.dist-info/METADATA": "Name: bare\nVersion: 3\n",
}


def attempt(action, *args, **kwargs):
    try:
        return repr(action(*args, **kwargs))
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


with tempfile.TemporaryDirectory() as folder:
    for name, text in FILES.items():
        path = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as out:
            out.write(text)
    sys.path[:0] = [folder, os.path.join(folder, "missing")]
    dist = metadata.distribution("sample.pkg-one")
    print(dist.name, dist.version, metadata.version("SAMPLE_PKG_ONE"), dist.requires)
    info = dist.metadata
    print(info["name"], info.get_all("classifier"), info.get("License"), "version" in info, "license" in info)
    print(dist.origin.dir_info.editable, dist.origin.url, str(dist.locate_file("sample")) == os.path.join(folder, "sample"))
    print([(str(item), item.size, item.hash) for item in dist.files], dist.files[0].read_text())
    points = dist.entry_points
    print(list(points), sorted(points.names), sorted(points.groups))
    print(points["list"].module, points["list"].attr, points["list"].extras, points["run"].load() is os.path.join)
    print(points.select(group="other"), attempt(lambda: points["none"]))
    print(sorted(item.name for item in metadata.distributions(path=[folder])),
          sorted(point.name for point in metadata.entry_points(group="console_scripts") if point.module.startswith("os")))
    old = metadata.distribution("older")
    print(old.version, old.requires, old.files, old.origin, metadata.requires("bare"), metadata.files("bare"))
    print(attempt(metadata.distribution, "absent"), attempt(metadata.version, ""), attempt(metadata.metadata, "gone"))
    try:
        metadata.distribution("absent")
    except ModuleNotFoundError as error:
        print(type(error).__name__, error.name, error.args, isinstance(error, metadata.PackageNotFoundError))

print(issubclass(SkipTest, Exception), SkipTest.__name__, TestCase.__name__, callable(skipIf(True, "no")))
