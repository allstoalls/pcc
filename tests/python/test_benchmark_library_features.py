"""CPython values for the standard-library portion of the Python feature inventory."""
import copyreg
import importlib
import json
from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[2]
FEATURES = ROOT / "benchmarks/python/features"
MODULES = ("library", "library_xml", "library_unicode", "library_binary", "library_support")


def test_library_features_in_an_isolated_directory(tmp_path, monkeypatch, capsys):
    inventory = json.loads((ROOT / "specs/features/python.json").read_bytes())
    expected = {row["id"] for row in inventory["features"]
                if row["id"].startswith(("python.stdlib.", "python.copy."))}
    expected.update(("python.imports.local-shadow", "python.generators.optional-receiver",
                     "python.builtins.locals-snapshot"))
    for name in MODULES:
        shutil.copyfile(FEATURES / (name + ".py"), tmp_path / (name + ".py"))
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        basic = importlib.import_module("library").CASES
        xml = importlib.import_module("library_xml").CASES
        unicode = importlib.import_module("library_unicode").CASES
        for name, start in (("core.unicode.hangul-table", 0xAC00),
                            ("core.unicode.cjk-range", 0x4E00)):
            operation, fixed = unicode[name]
            assert operation(64) == fixed
            assert operation(1024) == sum(range(start, start + 1024))
        for name, (operation, fixed) in importlib.import_module("library_binary").CASES.items():
            assert operation(0) == 0, name
            assert operation(64) == fixed == operation(8) * 8, name
        names = {name: item for name, item in unicode.items() if name.startswith("python.")}
        assert not basic.keys() & xml.keys()
        assert not (basic.keys() | xml.keys()) & names.keys()
        cases = basic | xml | names
        assert set(cases) == expected
        assert Path(sys.modules["library_support"].__file__).parent == tmp_path
        for feature, (operation, expected_64) in cases.items():
            before = copyreg.dispatch_table.copy()
            assert operation(0) == 0, feature
            first = operation(1)
            assert first > 0, feature
            result = operation(64)
            assert type(result) is int and result == expected_64, feature
            # All inputs repeat every eight rounds. The bound method also
            # rotates between normal exit, suppression and propagation.
            extra = 1 if feature == "python.stdlib.bound-generator-context" else 0
            assert operation(65) == expected_64 + first + extra, feature
            if feature == "python.stdlib.copyreg":
                assert copyreg.dispatch_table == before
        assert capsys.readouterr() == ("", "")
    finally:
        for name in MODULES:
            sys.modules.pop(name, None)
