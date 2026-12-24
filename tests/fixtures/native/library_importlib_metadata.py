"""importlib.metadata and importlib.resources."""
import importlib.metadata as metadata
import importlib.resources as resources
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
    return str(value).replace(folder, "<folder>")

def show(label, call):
    try:
        print(label, clean(call()))
    except BaseException as error:
        print(label, type(error).__name__, clean(error))

write("sample_pkg-1.2.3.dist-info/METADATA", "Metadata-Version: 2.1\nName: sample-pkg\nVersion: 1.2.3\nSummary: A sample\nKeywords: a,b\nClassifier: One\nClassifier: Two\nRequires-Python: >=3.9\nRequires-Dist: other (>=1)\nRequires-Dist: extra-one ; extra == 'x'\nProvides-Extra: x\n\nThe long\ndescription.\n")
write("sample_pkg-1.2.3.dist-info/entry_points.txt", "[console_scripts]\nsample = sample_pkg.cli:main\nother = sample_pkg.cli:Tool.run [x]\n\n[plugins]\none = sample_pkg\n")
write("sample_pkg-1.2.3.dist-info/RECORD", "sample_pkg/__init__.py,sha256=abc,12\nsample_pkg/cli.py,,\nsample_pkg-1.2.3.dist-info/METADATA,,\n")
write("sample_pkg-1.2.3.dist-info/top_level.txt", "sample_pkg\n")
write("sample_pkg/__init__.py", "kind = 'sample'\n")
write("sample_pkg/cli.py", "def main():\n    return 'main ran'\nclass Tool:\n    @staticmethod\n    def run():\n        return 'tool ran'\n")
write("sample_pkg/data/words.txt", "one\ntwo\n")
write("sample_pkg/data/__init__.py", "")
sys.path.insert(0, folder)
print(metadata.version("sample-pkg"), metadata.version("Sample_Pkg"))
distribution = metadata.distribution("sample-pkg")
data = metadata.metadata("sample-pkg")
print(data["Name"], data.get_all("Classifier"), sorted(set(data)))
show("missing key", lambda: data["Missing"])
print(data.json)
print(metadata.requires("sample-pkg"))
points = metadata.entry_points(group="console_scripts")
print([(p.name, p.value, p.group, p.module, p.attr, p.extras) for p in points if p.name in ("sample", "other")])
print(points["sample"].load()(), points["other"].load()())
print(sorted(metadata.entry_points().groups & {"console_scripts", "plugins"}), metadata.entry_points(name="one")["one"].load().kind)
files = metadata.files("sample-pkg")
print([str(f) for f in files], files[0].hash, files[0].size, files[1].read_text().splitlines()[0], clean(files[1].locate()))
print(distribution.name, distribution.version, metadata.packages_distributions().get("sample_pkg"))
show("missing", lambda: metadata.version("no-such-distribution"))
show("read", lambda: distribution.read_text("top_level.txt"))

root = resources.files("sample_pkg.data")
print(clean(root), sorted(item.name for item in root.iterdir() if item.name != "__pycache__"), (root / "words.txt").read_text())
print(root.joinpath("words.txt").read_bytes(), (root / "words.txt").is_file(), (root / "none").exists() if hasattr(root, "exists") else None)
with resources.as_file(root / "words.txt") as path:
    print(clean(path), path.read_text())
print(resources.read_text("sample_pkg.data", "words.txt"), resources.is_resource("sample_pkg.data", "words.txt"))
with resources.open_text("sample_pkg.data", "words.txt") as stream:
    print(stream.readline())
show("missing resource", lambda: (root / "gone.txt").read_text())

sys.path.remove(folder)
shutil.rmtree(folder)
