"""Objects kept between compiles: what reuses one, and what must not."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest

from pcc.frontends.python import module_inputs, module_object_cache as cache
from pcc.frontends.python import pipeline_packages
from pcc.frontends.python import pipeline_exports
from pcc.frontends.python.pipeline_exports import _write_native_exports_wire

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("app", "alpha", "beta", "gamma")


def exported(**functions):
    return {name: {"kind": "func", "symbol": "user_" + name, "note": note}
            for name, note in functions.items()}


@pytest.fixture
def program(tmp_path, monkeypatch):
    """Four modules: app imports alpha and gamma, alpha imports beta."""
    for name in list(os.environ):
        if name.startswith("PCC_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_LIBRARY_OBJECTS", "0")  # the checkout may have a compiled library
    monkeypatch.setenv(cache.DIRECTORY_ENV, str(tmp_path / "objects"))
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(tmp_path / "site"))
    monkeypatch.setattr(cache, "_compiler_identity", lambda _path, _directory: Program.compiler)
    monkeypatch.setattr(Program, "compiler", "one compiler")
    for part in ("site", "ast", "work"):
        (tmp_path / part).mkdir()
    return Program(tmp_path)


class Program:
    compiler = "one compiler"

    def __init__(self, root):
        self.root = root
        self.names = NAMES
        self.entry = "app"
        self.inits = NAMES[1:]
        self.exports = {name: exported(**{name + "_f": "1"}) for name in NAMES}
        for name in NAMES:
            self.exports[name][name + "_c"] = {"kind": "class", "class_name": name + "_c"}
        self.imports = {"app": ("alpha", "gamma"), "alpha": ("beta",), "beta": (), "gamma": ()}
        self.derived = {}
        self.contextual = ()
        self.surface = {}
        for index, name in enumerate(NAMES):
            (root / (name + ".py")).write_text("# " + name + "\n")
            (root / "ast" / f"module_{index}.json").write_text('{"name": "' + name + '"}')

    def open(self):
        names = list(self.names)
        path = self.root / "native_exports.json"
        _write_native_exports_wire(
            str(path), json.loads(json.dumps(self.exports)), self.derived, (), self.imports,
            self.contextual, self.surface)
        return cache.open_program(
            [str(self.root / (name + ".py")) for name in names], names, str(path),
            str(self.root / "ast"), entry_module=self.entry, sibling_inits=self.inits,
            ir_scaffold_mode="on", executable="pcc")

    def compile(self, selected=("alpha", "beta"), index=1, contents=b"object", inputs=()):
        """What a worker of alpha leaves, kept."""
        work = self.root / "work"
        (work / "object.pco").write_bytes(contents)
        lines = [cache._SCHEMA, *("module\t\t" + name for name in selected), *inputs]
        Path(cache.inputs_path(str(work), index)).write_text("\n".join(lines), newline="\n")
        self.open().store(index, str(work), str(work / "object.pco"), False, True, 123)

    def kept(self, index=1):
        found = self.open().read(index)
        return None if found is None else found[3]


def test_an_unchanged_module_is_reused_with_its_facts(program):
    assert program.kept() is None
    program.compile(contents=b"\n\nobject\0\xff\n\n")
    assert program.open().read(1) == (False, True, 123, b"\n\nobject\0\xff\n\n")
    assert program.kept(0) is None and program.kept(2) is None


CHANGES = {
    "source": lambda p: (p.root / "alpha.py").write_text("# other\n"),
    "ast": lambda p: (p.root / "ast/module_1.json").write_text("{}"),
    "own exports": lambda p: p.exports.update(alpha=exported(alpha_f="2")),
    "exports it reads": lambda p: p.exports.update(beta=exported(beta_f="2")),
    "its imports": lambda p: p.imports.update(alpha=("beta", "gamma")),
    "derived classes": lambda p: p.derived.update(alpha_c=("gamma", "C")),
    "entry": lambda p: setattr(p, "entry", "alpha"),
    "surface": lambda p: (setattr(p, "contextual", ("alpha",)), p.surface.update(gamma={})),
    "compiler": lambda p: setattr(Program, "compiler", "another compiler"),
}


@pytest.mark.parametrize("change", CHANGES)
def test_whatever_its_worker_reads_makes_it_compile_again(program, change):
    program.compile()
    assert program.kept() == b"object"
    CHANGES[change](program)
    assert program.kept() is None


@pytest.mark.parametrize("name,value", [
    ("PCC_PYTHON_IR_PASSES", "none"), ("PCC_TARGET_TRIPLE", "x86_64-unknown-linux-gnu"),
    ("PCC_SOME_NEW_SETTING", "1"),
])
def test_another_setting_compiles_again(program, monkeypatch, name, value):
    program.compile()
    monkeypatch.setenv(name, value)
    assert program.kept() is None
    monkeypatch.delenv(name)
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "3")
    assert program.kept() == b"object"


def test_modules_it_does_not_read_may_change(program):
    program.compile()
    program.exports["app"] = exported(app_f="2", another="1")
    program.exports["gamma"] = exported(gamma_f="2")
    program.imports["app"] = ("alpha",)
    # It reads what beta exports, and nothing of beta's own imports.
    program.imports["beta"] = ("gamma",)
    (program.root / "app.py").write_text("# edited\n")
    assert program.kept() == b"object"


def test_programs_share_the_modules_they_both_import(program):
    program.compile()
    program.compile(selected=("app", "alpha", "beta", "gamma"), index=0, contents=b"entry")
    assert program.kept(0) == b"entry"
    # Another program: more modules, another order and other classes.
    (program.root / "other.py").write_text("# other\n")
    (program.root / "ast/module_4.json").write_text("{}")
    program.names = NAMES + ("other",)
    program.inits = ("other",) + NAMES[1:]
    program.exports["other"] = exported(other_f="1")
    program.derived["beta_c"] = ("other", "C")
    assert program.kept() == b"object"
    # The entry module starts every module of its program.
    assert program.kept(0) is None


def test_exports_that_name_a_module_of_the_new_program_compile_again(program):
    program.exports["beta"]["beta_f"].update(owning_module="other", note="1")
    program.exports["beta"]["other"] = {"kind": "func", "name": "other", "field_names": ("other",)}
    program.compile()
    assert program.kept() == b"object"
    (program.root / "other.py").write_text("")
    (program.root / "ast/module_4.json").write_text("{}")
    program.names = NAMES + ("other",)
    program.exports["other"] = {}
    assert program.kept() is None
    program.compile(selected=("alpha", "beta", "other"))
    assert program.kept() == b"object"


def test_a_method_named_like_a_module_does_not_refer_to_it():
    known = {"copy", "json"}
    row = {"C": {"kind": "class", "class_name": "copy", "field_names": ["copy", "json"],
                 "methods": [{"name": "copy", "args": ["int", False]}], "docstring": "json"}}
    seen = []
    converted = pipeline_exports._native_export_from_owned_wire_collect_refs(
        json.loads(json.dumps(row)), known, set(), seen)
    assert seen == [] and converted == pipeline_exports._native_export_from_wire(row)
    row["C"]["methods"][0]["owning_module"] = "copy"
    row["C"]["return_ty"] = ["class", "Decoder", "json", [], []]
    pipeline_exports._native_export_from_owned_wire_collect_refs(row, known, set(), seen)
    assert seen == ["copy", "json"]


def test_an_export_named_like_a_module_does_not_refer_to_it():
    exports = {"keyword": {"kind": "class", "class_name": "keyword", "base_names": ["AST"]},
               "decode": {"kind": "function", "ret_ty": ["class", "Decoder", "json", [], []]}}
    seen = []
    converted = pipeline_exports._row_module_references(
        json.loads(json.dumps(exports)), {"keyword", "decode", "json"}, seen)
    assert seen == ["json"] and converted == pipeline_exports._native_export_from_wire(exports)


@pytest.mark.parametrize("question,change", [
    ("program\tno\tother", {"names": NAMES + ("other",)}),
    ("program\tyes\tgamma", {"names": NAMES[:3]}),
    ("program below\tno\tother", {"names": NAMES + ("other.part",)}),
    ("program below\tyes\tgamma", {"names": NAMES[:3]}),
    ("inits\tyes\tgamma", {"inits": NAMES[1:3]}),
    ("inits\tno\tother", {"inits": NAMES[1:] + ("other",)}),
    ("inits below\tno\tother", {"inits": NAMES[1:] + ("other.part",)}),
    ("inits below\tyes\tgamma", {"inits": NAMES[1:3]}),
])
def test_an_answer_about_the_program_that_changed_compiles_again(program, question, change):
    program.compile(inputs=(question,))
    assert program.kept() == b"object"
    if "names" in change:
        (program.root / (change["names"][-1] + ".py")).write_text("")
        (program.root / "ast/module_4.json").write_text("{}")
        for name in set(change["names"]) - set(program.exports):
            program.exports[name] = {}
        for name in set(program.exports) - set(change["names"]):
            del program.exports[name]
            program.imports["app"] = ("alpha",)
    for name, value in change.items():
        setattr(program, name, value)
    assert program.kept() is None


def test_function_objects_count_where_they_were_asked_about(program):
    program.exports["gamma"]["gamma_f"]["kind"] = "function"
    program.compile(contents=b"any use")
    program.exports["beta"]["beta_f"]["needs_object"] = True
    assert program.kept() == b"any use"
    shutil.rmtree(program.root / "objects")
    program.compile(contents=b"used", inputs=("object\tyes\tbeta:beta_f",))
    assert program.kept() == b"used"
    del program.exports["beta"]["beta_f"]["needs_object"]
    assert program.kept() is None
    # A worker that saw another answer than the shared exports keeps nothing.
    program.compile(contents=b"wrong", inputs=("object\tyes\tbeta:beta_f",))
    assert program.kept() is None
    program.compile(contents=b"unused", inputs=("object\tno\tbeta:beta_f",))
    assert program.kept() == b"unused"


def test_module_lists_note_what_they_are_asked(monkeypatch):
    noted, unrecorded = {}, {}
    monkeypatch.setattr(module_inputs, "_program_questions", noted)
    monkeypatch.setattr(module_inputs, "_unrecorded", unrecorded)
    names = module_inputs.ProgramNames("program", ["json", "json.decoder", "re"])
    assert "json" in names and "copy" not in names and len(names) == 3 and names
    assert names.provides("json") and not names.provides("js")
    assert module_inputs.note_function_object("re", "sub", 1) is True
    assert module_inputs.program_questions() == [
        ("program", "json", True), ("program", "copy", False),
        ("program below", "json", True), ("program below", "js", False), ("object", "re:sub", True)]
    assert not unrecorded and list(names) == ["json", "json.decoder", "re"]
    assert unrecorded == {"program": True}


def test_teardown_iteration_preserves_order_and_records_the_list_read(monkeypatch):
    import ast
    from types import SimpleNamespace

    source = ROOT / "pcc/frontends/python/codegen/module_lifecycle_lowering.py"
    tree = ast.parse(source.read_text())
    main = next(node for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef) and node.name == "_emit_program_main")
    loops = [node for node in ast.walk(main) if isinstance(node, ast.For)
             and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                     and call.func.attr == "_emit_module_teardown_call"
                     for call in ast.walk(node))]
    assert len(loops) == 1
    code = compile(ast.Module(body=loops, type_ignores=[]), str(source), "exec")

    names = ("alpha", "beta", "gamma")
    unrecorded = {}
    monkeypatch.setattr(module_inputs, "_unrecorded", unrecorded)
    for collection in (names, module_inputs.ProgramNames("inits", names)):
        calls = []
        host = SimpleNamespace(_sibling_module_inits=collection,
                               _emit_module_teardown_call=calls.append)
        exec(code, {"self": host})
        assert calls == ["gamma", "beta", "alpha"]
    assert unrecorded == {"inits": True}


def test_each_set_of_exports_keeps_its_object(program):
    for number in "12345678":
        program.exports["beta"] = exported(beta_f=number)
        program.compile(contents=number.encode())
    for number in "87654321":
        program.exports["beta"] = exported(beta_f=number)
        assert program.kept() == number.encode()
        time.sleep(0.01)
    # Eight are kept, and 8 is the one used longest ago.
    program.exports["beta"] = exported(beta_f="9")
    program.compile(contents=b"9")
    seen = []
    for number in "123456789":
        program.exports["beta"] = exported(beta_f=number)
        seen.append(program.kept())
    assert seen == [b"1", b"2", b"3", b"4", b"5", b"6", b"7", None, b"9"]


def test_a_native_extension_that_appears_compiles_again(program, monkeypatch):
    # A compile that another test ran in this process may have left its own.
    monkeypatch.setattr(module_inputs, "_unrecorded", {})
    monkeypatch.setattr(module_inputs, "_native_extensions", {})
    assert pipeline_packages.resolve_pcc_native_extension_path("fast.speedups") is None
    assert module_inputs.noted_inputs()[::2] == (["fast.speedups"], True)
    program.compile(inputs=("extension\t\tfast.speedups",))
    assert program.kept() == b"object"
    (program.root / "site/fast").mkdir()
    (program.root / "site/fast/speedups.so").touch()
    assert program.kept() is None
    assert pipeline_packages.resolve_pcc_native_extension_path("fast.speedups")
    assert module_inputs.noted_inputs()[::2] == ([], False)


def test_a_source_file_it_quotes_compiles_again_when_edited(program):
    quoted = program.root / "gamma.py"
    program.compile(inputs=("file\t\t" + str(quoted),))
    assert program.kept() == b"object"
    quoted.write_text("# moved\n")
    assert program.kept() is None
    quoted.unlink()
    assert program.kept() is None


def test_a_worker_that_cannot_name_its_inputs_keeps_nothing(program, monkeypatch):
    path = cache.inputs_path(str(program.root / "work"), 1)
    monkeypatch.setattr(module_inputs, "_unrecorded", {})
    monkeypatch.setattr(module_inputs, "_program_questions", {("inits", "b"): True})
    monkeypatch.setattr(module_inputs, "_native_extensions", {"a": False})
    monkeypatch.setattr(module_inputs, "_source_files", {"/f\udcff.py": True})
    cache.write_worker_inputs(path, {"alpha": {}, "beta": {}})
    assert Path(path).read_bytes() == (
        cache._SCHEMA.encode() + b"\nmodule\t\talpha\nmodule\t\tbeta\nextension\t\ta\n"
        b"file\t\t/f\xff.py\ninits\tyes\tb")
    os.unlink(path)
    module_inputs.note_unrecorded_input("pcc.driver")
    cache.write_worker_inputs(path, {"alpha": {}})
    assert not os.path.exists(path)
    (program.root / "object.pco").write_bytes(b"object")
    program.open().store(1, str(program.root / "work"), str(program.root / "object.pco"), False, False, 1)
    # Nor does a report naming a module the program does not have.
    program.compile(selected=("alpha", "delta"))
    assert program.kept() is None and not (program.root / "objects").exists()


@pytest.mark.parametrize("damage", [
    lambda data: data[:-1], lambda data: data[:-1] + b"!", lambda data: b"", lambda data: b"\n\n",
    lambda data: data.replace(b"v2", b"v0", 1),
])
def test_a_damaged_object_is_removed(program, damage):
    program.compile()
    [path] = (program.root / "objects").rglob("*.pcm")
    path.write_bytes(damage(path.read_bytes()))
    assert program.kept() is None and not path.exists()
    program.compile()
    assert program.kept() == b"object"


def test_a_cache_that_cannot_be_used_only_costs_a_compile(program, monkeypatch):
    blocked = program.root / "blocked"
    blocked.write_text("a file")
    monkeypatch.setenv(cache.DIRECTORY_ENV, str(blocked / "objects"))
    program.compile()
    program.open().limit_size()
    assert program.kept() is None and blocked.read_text() == "a file"
    monkeypatch.setattr(cache, "_compiler_identity", lambda _path, _directory: "")
    assert program.open() is None


@pytest.mark.parametrize("name,value", [
    (cache.DIRECTORY_ENV, "off"), (cache.DIRECTORY_ENV, "0"), ("PCC_SELF_BACKEND_OBJECT_CACHE", "0"),
    ("PCC_DIRECT_INDEXED_KERNEL_EMIT", "0"), ("PCC_PY_FRONTEND_WORKER_TIMING", "1"),
    ("PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", "stage1"), ("PCC_DEBUG_SELF_IR_DUMP_DIR", "/dump"),
])
def test_compiles_whose_work_is_the_point_keep_nothing(program, monkeypatch, name, value):
    assert cache.cache_directory() == str(program.root / "objects")
    monkeypatch.setenv(name, value)
    assert cache.cache_directory() == "" and program.open() is None


def test_under_a_memory_guard_only_a_named_directory_keeps_objects(program, monkeypatch):
    """A stage build under the guard compiles everything. A guarded test run
    names its directory, or each of its programs compiles the library again."""
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", "/guard")
    assert cache.cache_directory() == str(program.root / "objects")
    program.compile()
    assert program.kept() is not None
    monkeypatch.delenv(cache.DIRECTORY_ENV)
    monkeypatch.setenv("HOME", str(program.root))
    assert cache.cache_directory() == "" and program.open() is None
    monkeypatch.delenv("PCC_WORKER_TREE_STATE_PATH")
    assert cache.cache_directory() == str(program.root / ".cache/pcc/module-objects")


def test_the_objects_unused_for_longest_go_first(program, tmp_path):
    objects = tmp_path / "objects"
    for number in range(8):
        path = objects / "aa" / str(number) / "x.pcm"
        path.parent.mkdir(parents=True)
        path.write_bytes(bytes(100))
        os.utime(path, (1000 + (number * 3) % 8, 1000 + (number * 3) % 8))
    cache.sweep(str(objects), 800)
    assert len(list(objects.rglob("*.pcm"))) == 8
    cache.sweep(str(objects), 400)
    left = {path.stat().st_mtime for path in objects.rglob("*.pcm")}
    assert left == {1005, 1006, 1007} and len(list((objects / "aa").iterdir())) == 3


def test_a_missing_or_unindexed_exports_file_keeps_nothing(program):
    path = program.root / "native_exports.json"
    program.open()
    for text in ('{"schema": "x"}', "", "garbage"):
        path.write_text(text)
        assert cache.open_program(
            [], [], str(path), "", entry_module="", sibling_inits=(), ir_scaffold_mode="",
            executable="") is None
    assert cache.open_program(
        [], [], str(path) + "x", "", entry_module="", sibling_inits=(), ir_scaffold_mode="",
        executable="") is None


@pytest.mark.integration
def test_an_edit_compiles_one_module_to_the_same_program(tmp_path):
    """An edited program is the program a compile without the cache makes."""
    (tmp_path / "helper.py").write_text(
        "import textwrap\nclass Base:\n    def name(self):\n        return 'base'\n"
        "def fill(text):\n    return textwrap.fill(text, 9)\n")
    app = tmp_path / "app.py"
    program = ("import helper\nclass Mine(helper.Base):\n    pass\n"
               "print(helper.fill('one two three'), Mine().name(){})\n")
    env = dict(os.environ, PCC_NO_AUTO_PCC1="1", PYTHONPATH=str(ROOT))
    for name in ("PCC_WORKER_TREE_STATE_PATH", "PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY"):
        env.pop(name, None)

    def build(setting):
        out, profile = tmp_path / "app", tmp_path / "profile.json"
        done = subprocess.run(
            [sys.executable, "-m", "pcc", "--backend", "self", "--profile-json", str(profile),
             str(app), "-o", str(out)],
            env=dict(env, PCC_MODULE_OBJECT_CACHE_DIR=setting), capture_output=True, text=True,
            timeout=300)
        assert done.returncode == 0, done.stderr
        counters = json.loads(profile.read_text())
        ran = subprocess.run([out], capture_output=True, text=True, timeout=30)
        exports_kept.append(find(counters, "multi_frontend_kept_export_hits"))
        return hashlib.sha256(out.read_bytes()).hexdigest(), ran.stdout, find(counters, "multi_frontend_kept_object_hits")

    def find(value, name):
        if isinstance(value, dict):
            if name in value:
                return value[name]
            for item in value.values():
                found = find(item, name)
                if found is not None:
                    return found
        return None

    exports_kept = []
    objects = str(tmp_path / "objects")
    app.write_text(program.format(""))
    first = build(objects)
    assert first[1:] == ("one two\nthree base\n", 0)
    modules = len(list(Path(objects).rglob("*.pcm")))
    assert build(objects) == (first[0], first[1], modules)
    app.write_text(program.format(", 1 + 1"))
    edited = build(objects)
    assert edited[1:] == ("one two\nthree base 2\n", modules - 1)
    assert build("off")[:2] == edited[:2]
    # helper's class facts change what its subclass's module compiles.
    helper = tmp_path / "helper.py"
    helper.write_text(helper.read_text().replace("'base'", "'other'"))
    changed = build(objects)
    assert changed[1] == "one two\nthree other 2\n" and changed[2] >= modules - 2
    assert build("off")[:2] == changed[:2]
    # The export workers parse only the edited module, whatever reads it.
    assert exports_kept == [0, modules, modules - 1, None, modules - 1, None]


@pytest.mark.integration
def test_a_compile_that_fails_keeps_the_objects_it_finished(tmp_path):
    """One module is refused; the next compile makes that one and few others."""
    refused = tmp_path / "small.py"
    refused.write_text("from pcc.unsafe import cstr\nclass Row:\n    size = 2\ndef word(text):\n    return cstr(text)\n")
    app = tmp_path / "app.py"
    app.write_text("import textwrap, small\nprint(textwrap.fill('one two', 4), small.Row().size)\n")
    env = dict(os.environ, PCC_NO_AUTO_PCC1="1", PYTHONPATH=str(ROOT),
               PCC_MODULE_OBJECT_CACHE_DIR=str(tmp_path / "objects"))
    for name in ("PCC_WORKER_TREE_STATE_PATH", "PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY"):
        env.pop(name, None)
    command = [sys.executable, "-m", "pcc", "--backend", "self", str(app), "-o", str(tmp_path / "app")]
    failed = subprocess.run(command, env=env, capture_output=True, text=True, timeout=300)
    assert failed.returncode and "string literal" in failed.stderr, failed.stderr
    kept = len(list((tmp_path / "objects").rglob("*.pcm")))
    refused.write_text("class Row:\n    size = 2\n")
    done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    assert subprocess.run([tmp_path / "app"], capture_output=True, text=True, timeout=30).stdout == "one\ntwo 2\n"
    modules = len({path.parent for path in (tmp_path / "objects").rglob("*.pcm")})
    assert modules > 20 and kept > modules // 2, (kept, modules)


@pytest.mark.integration
def test_a_kept_module_follows_what_others_do_to_it(tmp_path):
    """Another module assigns a kept module's function, and a star import
    reads a kept module's names."""
    (tmp_path / "provider.py").write_text(
        "def hook():\n    return 'own'\ndef call():\n    return hook()\n")
    (tmp_path / "names.py").write_text("def first():\n    return 'names'\n")
    (tmp_path / "chosen.py").write_text(
        "try:\n    from names import *\nexcept ImportError:\n    def first():\n        return 'fallback'\n"
        "def second():\n    return first()\n")
    app = tmp_path / "app.py"
    plain = "import provider\nimport chosen\nprint(provider.call(), chosen.second())\n"
    replacing = plain.replace("print(", "provider.hook = lambda: 'replaced'\nprint(")
    env = dict(os.environ, PCC_NO_AUTO_PCC1="1", PYTHONPATH=str(ROOT))
    for name in ("PCC_WORKER_TREE_STATE_PATH", "PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY"):
        env.pop(name, None)

    def build(setting):
        done = subprocess.run(
            [sys.executable, "-m", "pcc", "--backend", "self", str(app), "-o", str(tmp_path / "app")],
            env=dict(env, PCC_MODULE_OBJECT_CACHE_DIR=setting), capture_output=True, text=True, timeout=300)
        assert done.returncode == 0, done.stderr
        ran = subprocess.run([tmp_path / "app"], capture_output=True, text=True, timeout=30)
        return hashlib.sha256((tmp_path / "app").read_bytes()).hexdigest(), ran.stdout

    objects = str(tmp_path / "objects")
    for program, output in ((plain, "own names\n"), (replacing, "replaced names\n")):
        app.write_text(program)
        fresh = build("off")
        assert fresh[1] == output
        assert build(objects) == fresh and build(objects) == fresh
    app.write_text(plain)
    assert build(objects)[1] == "own names\n"
    (tmp_path / "names.py").write_text("other = 1\n")
    assert build(objects) == build("off")
