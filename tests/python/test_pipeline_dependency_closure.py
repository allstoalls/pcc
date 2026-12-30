"""Focused contracts for the extracted dependency-closure pipeline seam."""

from __future__ import annotations

import sys

import pytest


def test_pipeline_dependency_closure_facade_has_single_function_owners():
    from pcc.frontends.python import pipeline
    from pcc.frontends.python import pipeline_dependency_closure as closure

    for name in (
        "_validate_package_site_native_abi",
        "_top_level_import_targets",
        "_package_import_targets",
        "_collect_relative_module_closure",
        "_collect_multi_source_relative_closure",
        "_filter_ir_scaffold_closure",
        "_prepare_multi_source_compile_closure",
        "_classify_python_import",
        "_expand_recursive_stdlib",
        "_order_module_inits",
    ):
        assert getattr(pipeline, name) is getattr(closure, name)


def test_package_import_targets_follow_real_relative_source(tmp_path):
    from pcc.frontends.python.pipeline_dependency_closure import _package_import_targets

    package = tmp_path / "pkg"
    package.mkdir()
    entry = package / "entry.py"
    sibling = package / "sibling.py"
    entry.write_text("from .sibling import answer\n", encoding="utf-8")
    sibling.write_text("answer = 42\n", encoding="utf-8")

    targets = _package_import_targets(
        str(entry),
        "pkg.entry",
        root_dir=str(tmp_path),
    )
    assert targets == [(str(sibling), "pkg.sibling")]


def test_import_classification_uses_shared_policy_tables():
    from pcc.frontends.python.pipeline_dependency_closure import _classify_python_import

    assert _classify_python_import("typing") == "compile_time_only"
    assert _classify_python_import("os") == "builtin_native_dispatch"
    assert (
        _classify_python_import("myapp.worker", native_modules={"myapp.worker"})
        == "native_user_module"
    )


def test_owned_full_body_bulk_mask_is_exact_on_source_line_boundaries():
    from pcc.frontends.python import pipeline_dependency_closure as closure

    def legacy(masked):
        return "".join(line.replace(":", "\n").replace(";", "\n") + "\n"
                       for line in masked.splitlines())

    cases = ["", "\n", "\n\n", "import a", "import a\n", "import a\r\n",
             "import a\rfrom b import c", "if True: import a; import b",
             "def f():\n    import hidden\nclass C:\n    import eager",
             "text = \"colon:semicolon;import ghost\" # import comment",
             "text = '''unterminated\nimport ghost", "from pkg import (a,\n b",
             "bad = \"unterminated", "from p import a;# comment:ignored"]
    for sep in ("\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
        cases.append("if True: import a" + sep + "from b import c;" + sep)
    for source in cases:
        masked = closure._source_import_discovery_text(
            closure._without_inactive_runtime_imports(source))
        assert not masked or masked.endswith("\n")
        assert closure._absolute_import_scan_source(masked, True, True) == legacy(masked)
        assert closure._absolute_import_scan_source(masked, True, False) == legacy(masked)


def test_absolute_discovery_bulk_only_owned_full_body_and_observers_keep_order(monkeypatch):
    from pcc.frontends.python import pipeline_dependency_closure as closure

    calls = []
    original_scan = closure._absolute_import_scan_source
    original_direct = closure._iter_source_import_specs
    original_from = closure._iter_source_import_from_specs

    def scan(masked, include_bodies, canonical):
        calls.append(("scan", include_bodies, canonical))
        return original_scan(masked, include_bodies, canonical)

    def direct(source, *, top_level_only):
        calls.append(("direct", source, top_level_only))
        return original_direct(source, top_level_only=top_level_only)

    def from_specs(source, *, top_level_only):
        calls.append(("from", source, top_level_only))
        return original_from(source, top_level_only=top_level_only)

    monkeypatch.setattr(closure, "_absolute_import_scan_source", scan)
    monkeypatch.setattr(closure, "_iter_source_import_specs", direct)
    monkeypatch.setattr(closure, "_iter_source_import_from_specs", from_specs)
    source = "import first; from package import child\ndef f():\n    import deferred\n"
    eager, lazy = closure._source_absolute_import_discovery_pair(source)
    assert eager == ["first", "package", "package.child"]
    assert lazy == ["first", "deferred", "package", "package.child"]
    assert [call[0] for call in calls] == ["scan", "direct", "from", "scan", "direct", "from"]
    assert calls[0] == ("scan", False, False)
    assert calls[3] == ("scan", True, True)
    assert calls[1][1:] == calls[2][1:] and calls[4][1:] == calls[5][1:]
    calls.clear()

    # A substituted mask may contain noncanonical line endings or no final LF.
    # Preserve the actual historical scan text and reader order in that case.
    custom_mask = "import custom\r\nfrom changed import x;import last"
    monkeypatch.setattr(closure, "_source_import_discovery_text", lambda source: custom_mask)
    got = closure._source_absolute_imports_for_discovery(source, include_function_bodies=True)
    old_scan = "".join(line.replace(":", "\n").replace(";", "\n") + "\n"
                       for line in custom_mask.splitlines())
    assert got == ["custom", "last", "changed", "changed.x"]
    assert calls == [("scan", True, False), ("direct", old_scan, False), ("from", old_scan, False)]


def test_ir_scaffold_link_provider_is_only_added_for_linked_closures():
    """pipeline.py and codegen modules emit user_pcc_ir_ir_* calls, so a
    linked closure needs pcc.ir.ir as their link provider.  A per-module
    request (emit-only, not auto-closed) does not link: adding the provider
    there made pipeline.py a two-source compile, which --python-library
    rejects ("python_library mode only supports a single Python source")."""
    from pathlib import Path

    from pcc.frontends.python import pipeline
    from pcc.frontends.python.pipeline_dependency_closure import _filter_ir_scaffold_closure

    root = Path(pipeline.__file__).resolve().parents[3]
    source = str(root / "pcc/frontends/python/pipeline.py")
    module = "pcc.frontends.python.pipeline"
    linked = _filter_ir_scaffold_closure([source], [module], ir_scaffold_mode="on")
    assert linked[1] == [module, "pcc.ir.ir"]
    per_module = _filter_ir_scaffold_closure(
        [source], [module], ir_scaffold_mode="on", link_providers=False,
    )
    assert per_module == ([source], [module])
    # The compat scaffold is still replaced by its provider, not kept.
    compat = str(root / "pcc/ir/compat.py")
    replaced = _filter_ir_scaffold_closure(
        [compat], ["pcc.ir.compat"], ir_scaffold_mode="on", link_providers=False,
    )
    assert replaced[1] == ["pcc.ir.ir"]


def test_python_library_emit_request_for_pipeline_is_one_source():
    from pathlib import Path

    from pcc.frontends.python import pipeline

    root = Path(pipeline.__file__).resolve().parents[3]
    source = str(root / "pcc/frontends/python/pipeline.py")
    module = pipeline._module_name_from_src(source)
    sources, modules, recursive = pipeline._prepare_single_source_compile_closure(
        source, module, emit_llvm_only=True, ir_scaffold_mode="on",
        recursive_stdlib=False, python_library=True,
    )
    assert (sources, modules, recursive) == ([source], [module], False)
    # An executable build still closes over the provider.
    sources, modules, _recursive = pipeline._prepare_single_source_compile_closure(
        source, module, emit_llvm_only=False, ir_scaffold_mode="on",
        recursive_stdlib=False, python_library=False,
    )
    assert "pcc.ir.ir" in modules


def test_program_outside_the_pcc_tree_gets_the_ir_scaffold_provider(tmp_path):
    """A program elsewhere resolves pcc.ir.compat from the pcc tree, as a
    program inside it does. Its ON-mode closure held only the program, so
    the link failed on every user_pcc_ir_ir_* call."""
    from pcc.frontends.python import pipeline

    program = tmp_path / "builds_ir.py"
    program.write_text(
        "from pcc.ir.compat import ir\n"
        "print(ir.IntType(64))\n",
        encoding="utf-8",
    )
    source = str(program)

    def closure(mode, emit_llvm_only=False):
        return pipeline._prepare_single_source_compile_closure(
            source, "__main__", emit_llvm_only=emit_llvm_only,
            ir_scaffold_mode=mode, recursive_stdlib=False, python_library=False,
        )[1]

    on = closure("on")
    assert on[0] == "builds_ir"
    assert "pcc.ir.ir" in on
    # The provider's own imports come with it, as they do inside the tree.
    assert "pcc.ir.direct_indexed_kernel" in on
    assert "pcc.ir.compat" not in on
    # OFF mode compiles the interface itself, like a program inside the tree.
    off = closure("off")
    assert "pcc.ir.compat" in off
    assert "pcc.ir.ir" in off
    # An emit-only request is not closed over its imports.
    assert closure("on", emit_llvm_only=True) == ["__main__"]
    # No other pcc module is admitted through this route.
    other = tmp_path / "imports_compiler.py"
    other.write_text("from pcc.kernel_ir import ir_types\n", encoding="utf-8")
    left_out = pipeline._prepare_single_source_compile_closure(
        str(other), "__main__", emit_llvm_only=False, ir_scaffold_mode="on",
        recursive_stdlib=False, python_library=False,
    )[1]
    assert left_out == ["imports_compiler"]


def test_builtin_type_projections_keep_dynamic_namespace_observers(tmp_path):
    from pcc.frontends.python import pipeline

    entry = tmp_path / "consumer.py"

    def selected(source):
        entry.write_text(source, encoding="utf-8")
        paths, names, recursive = pipeline._prepare_single_source_compile_closure(
            str(entry), "consumer", emit_llvm_only=False, ir_scaffold_mode="on",
            recursive_stdlib=False, python_library=False,
        )
        return set(pipeline._prepare_multi_source_compile_closure(
            paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on",
        )[1])

    imports = "import builtins\nfrom builtins import object as Root\n"
    direct = "def root(x):\n    cls = builtins.object\n    return isinstance(x, builtins.object) and cls is Root\n"
    assert selected(imports + direct) == {"consumer"}
    assert selected("from builtins import int as Number\nprint(Number(3))\n") == {"consumer"}
    assert selected("from builtins import abs, open\nprint(abs(-3), open)\n") == {"consumer"}
    assert selected("import builtins\nprint(builtins.open is open, builtins.abs(-3))\n") == {"consumer"}
    for use in (
        "value = builtins", "value = getattr(builtins, 'object')",
        "builtins.object = int", "del builtins.object", "builtins.object, x = int, 1",
        "value = builtins.eval", "value = globals()['builtins']", "value = vars()",
        "print(f'{builtins.__name__}')", "from builtins import eval", "import builtins as ns",
        "import sys\nprint(sys.modules)", "import builtins\nprint(builtins)",
    ):
        assert {"builtins", "_pcc_eval"} <= selected(imports + direct + use + "\n"), use
    observer = tmp_path / "observer.py"
    observer.write_text("import consumer\nprint(consumer.builtins)\n", encoding="utf-8")
    entry.write_text(imports + direct, encoding="utf-8")
    closure = pipeline._prepare_multi_source_compile_closure(
        [str(entry), str(observer)], ["consumer", "observer"],
        recursive_stdlib=False, ir_scaffold_mode="on",
    )
    assert {"builtins", "_pcc_eval"} <= set(closure[1])


@pytest.mark.parametrize("module", ("gzip", "io", "json", "operator", "os", "pathlib", "re", "shutil", "tarfile", "zipfile"))
def test_library_modules_do_not_bring_the_compiler_for_a_builtin(tmp_path, module):
    """These modules name ``builtins`` for ``open`` or ``abs`` alone. The
    provider of that module holds eval(), and with it a parser."""
    from pcc.frontends.python import pipeline

    entry = tmp_path / "consumer.py"
    entry.write_text("import " + module + "\nprint(" + module + ")\n", encoding="utf-8")
    paths, names, recursive = pipeline._prepare_single_source_compile_closure(
        str(entry), "consumer", emit_llvm_only=False, ir_scaffold_mode="on",
        recursive_stdlib=False, python_library=False,
    )
    closure = pipeline._prepare_multi_source_compile_closure(
        paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on",
    )[1]
    assert module in closure
    assert not {"builtins", "_pcc_eval", "_ast_parser"} & set(closure)


def test_only_direct_weak_reference_calls_can_omit_the_container_provider(tmp_path):
    from pcc.frontends.python import pipeline

    entry = tmp_path / "consumer.py"

    def selected(source):
        entry.write_text(source, encoding="utf-8")
        paths, names, recursive = pipeline._prepare_single_source_compile_closure(
            str(entry), "consumer", emit_llvm_only=False, ir_scaffold_mode="on",
            recursive_stdlib=False, python_library=False,
        )
        return set(pipeline._prepare_multi_source_compile_closure(
            paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on",
        )[1])

    direct = ("import weakref\ndef observe(x, callback):\n"
              "    return weakref.ref(x), weakref.ref(x, callback)\n")
    assert selected(direct) == {"consumer"}
    for use in (
        "value = weakref", "value = weakref.ref", "weakref.WeakSet()",
        "weakref.ref = object", "del weakref.ref", "vars(weakref)",
        "from weakref import ref", "weakref.ref()", "weakref.ref(x, callback=f)",
        "weakref.ref(*args)", "weakref.proxy(x)", "weakref.proxy(x, f)", "weakref.ref(weakref)",
        "import builtins\nbuiltins.globals()", "from builtins import globals as g\ng()",
        "def other(weakref):\n    return weakref.ref(x)",
    ):
        assert {"weakref", "_weakrefset"} <= selected(direct + use + "\n"), use
    observer = tmp_path / "observer.py"
    observer.write_text("import consumer\nprint(consumer.weakref)\n", encoding="utf-8")
    entry.write_text(direct, encoding="utf-8")
    closure = pipeline._prepare_multi_source_compile_closure(
        [str(entry), str(observer)], ["consumer", "observer"],
        recursive_stdlib=True, ir_scaffold_mode="on",
    )
    assert {"weakref", "_weakrefset"} <= set(closure[1])


def test_weakref_provider_closure_is_independent_of_visible_compiler(tmp_path, monkeypatch):
    from pathlib import Path

    from pcc.frontends.python import pipeline

    root = Path(pipeline.__file__).resolve().parents[3]
    (tmp_path / "pyproject.toml").write_text("")
    entry = tmp_path / "program.py"
    entry.write_text("import gc\nimport weakref\n", encoding="utf-8")

    def discover(site):
        monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
        paths, names, recursive = pipeline._prepare_single_source_compile_closure(
            str(entry), "program", emit_llvm_only=False, ir_scaffold_mode="on",
            recursive_stdlib=False, python_library=False,
        )
        paths, names = pipeline._prepare_multi_source_compile_closure(
            paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on",
        )
        return list(zip(names, paths, strict=True))

    isolated = discover(tmp_path)
    assert {name for name, _ in isolated} == {
        "program", "weakref", "_weakref", "_weakrefset", "itertools",
        "_collections_abc", "collections", "collections.abc", "keyword", "_pcc_frozendict",
        "types", "_types", "_pcc_async", "_pcc_type_alias", "_thread",
        "sys", "_namespace", "_pcc_audit", "pcc.driver.python_target",
    }
    # The CI build directory sees the enclosing checkout. A package site
    # exposes the same sources without depending on host symlink privileges.
    assert discover(root) == isolated


@pytest.mark.parametrize("text", (
    "import pwd, os\n",  # from pcc.stdlib import _structseq
    "import threading\nprint(eval(input()))\n",  # the parser's modules import each other
    "import asyncio\n",
))
def test_library_modules_do_not_bring_in_a_visible_compiler(tmp_path, monkeypatch, text):
    """A program inside the checkout compiled the package pcc with everything
    its initializer imports, and importing os in a circle then failed."""
    from pathlib import Path

    from pcc.frontends.python import pipeline_dependency_closure as closure

    program = tmp_path / "prog.py"
    program.write_text(text)

    def discover(site):
        monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
        paths, names = [str(program)], ["prog"]
        for recursive in (False, True):  # a build resolves the closure's own sources again
            paths, names = closure._prepare_multi_source_compile_closure(
                paths, names, ir_scaffold_mode="on", recursive_stdlib=recursive, entry_module="prog")
        return set(names)

    isolated = discover(tmp_path)
    assert "pcc" not in isolated
    assert discover(Path(closure.__file__).resolve().parents[3]) == isolated


@pytest.mark.parametrize("module", ("operator", "types", "copyreg"))
def test_small_modules_do_not_bring_in_the_parser(tmp_path, monkeypatch, module):
    from pcc.frontends.python import pipeline

    monkeypatch.setenv("PCC_PACKAGE_SITE", str(tmp_path))
    (tmp_path / "pyproject.toml").write_text("")
    entry = tmp_path / "program.py"
    entry.write_text("import " + module + "\n", encoding="utf-8")
    paths, names, recursive = pipeline._prepare_single_source_compile_closure(
        str(entry), "program", emit_llvm_only=False, ir_scaffold_mode="on",
        recursive_stdlib=False, python_library=False,
    )
    paths, names = pipeline._prepare_multi_source_compile_closure(
        paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on",
    )
    assert module in names
    assert not {"builtins", "_pcc_eval", "re", "os", "functools"} & set(names)


def test_stdlib_declarations_preserve_alternate_package_parents(tmp_path):
    from pathlib import Path

    from pcc.frontends.python import pipeline_dependency_closure as closure

    package = tmp_path / "pcc"
    package.mkdir()
    parent = package / "__init__.py"
    leaf = package / "extern.py"
    parent.write_text("initialized = True\n")
    leaf.write_text("extern = 42\n")
    provider = Path(closure.__file__).resolve().parents[2] / "stdlib/types.py"
    targets = closure._top_level_import_targets(
        str(tmp_path), "from pcc.extern import extern\n",
        top_level_only=True, importer_src=str(provider),
    )
    assert targets == [(str(parent), "pcc"), (str(leaf), "pcc.extern")]


def test_program_below_a_checkout_does_not_compile_the_extern_declarations(tmp_path):
    """The build directory of a checkout is an ordinary place for a program."""
    from pathlib import Path

    from pcc.frontends.python import pipeline_dependency_closure as closure

    root = Path(closure.__file__).resolve().parents[3]
    below = root / "build" / "extern-closure" / tmp_path.name
    below.mkdir(parents=True)
    try:
        found = {}
        for place in (tmp_path, below):
            program = place / "caller.py"
            program.write_text("from pcc.extern import extern, c_int64\n"
                               "probe = extern('probe', (), c_int64)\nprint(probe())\n")
            found[place] = closure._collect_relative_module_closure(
                str(program), recurse_same_package_absolute=True)[1]
        assert found[tmp_path] == found[below] == ["caller"]
    finally:
        (below / "caller.py").unlink(missing_ok=True)
        below.rmdir()

    # A module of the compiler package itself keeps the dependency.
    importer = str(root / "pcc/backend/native_object.py")
    targets = closure._top_level_import_targets(
        str(root), "from pcc.extern import extern\n", top_level_only=True, importer_src=importer)
    assert "pcc.extern" in [name for _, name in targets]


@pytest.mark.parametrize("call, expected", (
    ("__import__(name)", True),
    ("__import__(name, level=0)", True),
    ("__import__('os' if name else 'sys')", True),
    ("__import__('os')", False),
    ("__import__(\"os.path\", None)", False),
    ("__import__('encodings.' + name)", False),
    ("__import__('' + name)", True),
    ("print('__import__(name)')", False),
))
def test_an_import_by_a_computed_name_brings_the_builtins_module(tmp_path, call, expected):
    """``__import__(name)`` may be given "builtins", which every program has
    in sys.modules. The provider comes only when a name is computed."""
    from pcc.frontends.python import pipeline

    entry = tmp_path / "consumer.py"
    entry.write_text("def load(name):\n    return " + call + "\n\n\nprint(load)\n", encoding="utf-8")
    paths, names, recursive = pipeline._prepare_single_source_compile_closure(
        str(entry), "consumer", emit_llvm_only=False, ir_scaffold_mode="on",
        recursive_stdlib=False, python_library=False,
    )
    closure = pipeline._prepare_multi_source_compile_closure(
        paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on",
    )[1]
    assert ("builtins" in closure) is expected


def test_program_importing_time_does_not_compile_the_extern_declarations(tmp_path):
    """time uses pcc.stdlib._structseq, a module of the compiler's package.

    Its ``from pcc.extern import ...`` counted as a same-package import, so a
    two-line program compiled pcc.extern, types, re, os and 20 more modules.
    """
    from pcc.frontends.python import pipeline_dependency_closure as closure

    program = tmp_path / "prog.py"
    program.write_text("import time\nprint(time.time_ns() > 0)\n")
    modules = closure._prepare_multi_source_compile_closure(
        [str(program)], ["prog"], ir_scaffold_mode="on", recursive_stdlib=True,
        entry_module="prog")[1]
    assert {"prog", "time", "pcc.stdlib._structseq"} <= set(modules)
    assert not {"pcc.extern", "types", "re", "os"} & set(modules)


@pytest.mark.parametrize("text, limit, linked, absent", (
    ("print(1)\n", 1, (), ()),
    ("import sys\nprint(sys.argv)\n", 6, (), ("time",)),
    ("import sys\nprint(sys.flags)\n", 6, ("sys",), ("time", "_strptime")),
    ("import time\nprint(time.time())\n", 14, ("time",), ("_strptime", "calendar", "locale")),
    ("import time\nprint(time.strptime('1', '%d'))\n", 63, ("_strptime",), ("argparse",)),
    ("import datetime\nprint(datetime.date.today())\n", 30, ("datetime",), ("_strptime", "calendar")),
    ("from datetime import datetime as moment\nprint(moment.strptime('1', '%d'))\n", 63, ("_strptime",), ("argparse",)),
    ("print(eval('1 + 2'))\n", 57, ("_pcc_eval", "_ast_errors", "_templatelib"), ("inspect", "string", "types", "pcc.frontends.python.py_parse")),
    ("import ast\nprint(ast.parse('a'))\n", 51, ("_ast_parser",), ("inspect", "_ast_unparse", "_pcc_tree", "re")),
    ("import ast\nprint(ast.unparse(ast.parse('a')))\n", 55, ("_ast_unparse",), ("inspect", "_pcc_tree", "re")),
    ("import ast\nexec(compile(ast.parse('a = 1'), '', 'exec'))\n", 62, ("_pcc_tree",), ("inspect", "re")),
    ("import typing\nprint(1)\n", 2, ("typing",), ("_typing",)),
    ("import typing\nprint(typing.List[int])\n", 5, ("_typing_forms",), ("_typing_hints", "annotationlib")),
    ("from typing import NamedTuple\nprint(NamedTuple('P', []))\n", 16, ("_typing_tuples",), ("annotationlib",)),
    ("from typing import Generic, TypeVar\nT = TypeVar('T')\nclass P(Generic[T]): pass\n", 3, ("_typing",),
     ("_typing_forms", "annotationlib")),
    ("import typing\nprint(getattr(typing, input()))\n", 76, ("typing", "_typing_tuples", "_typing_hints"), ("argparse",)),
    ("import typing\nexec('x = 1')\n", 85, ("_typing_tuples", "_typing_hints", "_typing_protocols"), ("argparse",)),
    ("import zipfile\n", 97, ("zipfile",), ("_pcc_eval", "py_compile")),
    ("import compileall\ncompileall.compile_dir('a')\n", 120, ("_pcc_eval",), ("argparse", "concurrent.futures")),
    ("import pyclbr\nprint(pyclbr.readmodule('a'))\n", 84 + (sys.platform == "win32"), ("tokenize",), ("argparse", "_pcc_tree")),
    ("from xml.sax.saxutils import escape\nprint(escape('<'))\n", 53, ("xml.sax.saxutils",),
     ("urllib.parse", "pyexpat", "socket", "_pcc_eval")),
    ("import xml.sax\nprint(xml.sax.parseString(b'<a/>', None))\n", 178, ("pyexpat", "urllib.request"), ()),
    ("import json, re, enum, collections\n", 32, ("json", "re"), ("os", "_strptime", "dataclasses")),
    # CPython has 148 modules in sys.modules after the same program.
    ("import asyncio\nasyncio.run(asyncio.sleep(0))\n", 128, ("asyncio.runners",),
     ("asyncio.sslproto", "ssl", "concurrent.futures.process", "concurrent.futures.interpreter", "multiprocessing",
      "concurrent.futures.thread", "ctypes", "difflib", "datetime", "pickle", "unicodedata", "array", "pwd", "_pcc_eval")),
    ("import asyncio\nprint(asyncio.start_server(print, ssl=None))\n", 152, ("asyncio.sslproto", "ssl"), ("multiprocessing",)),
    ("import concurrent.futures as futures\nprint(futures.ProcessPoolExecutor)\n", 212,
     ("concurrent.futures.process", "multiprocessing"), ()),
))
def test_small_programs_link_few_modules(tmp_path, text, limit, linked, absent):
    """sys lists "_strptime" among the names of all modules. That counted as a
    use of time.strptime, and a program importing json linked 97 modules."""
    from pcc.frontends.python import pipeline

    entry = tmp_path / "prog.py"
    entry.write_text(text, encoding="utf-8")
    paths, names, recursive = pipeline._prepare_single_source_compile_closure(
        str(entry), "prog", emit_llvm_only=False, ir_scaffold_mode="on",
        recursive_stdlib=False, python_library=False,
    )
    names = pipeline._prepare_multi_source_compile_closure(
        paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on", entry_module="prog",
    )[1]
    assert set(linked) <= set(names)
    assert not set(absent) & set(names)
    # The limits count the modules on macOS. Linux has more parts of time and socket.
    parts = {"_time_search", "_socket_inet", "_socket_names"}
    assert len(set(names) - parts) <= limit, sorted(names)


def test_named_links_of_a_program_whose_name_ends_like_a_library_module(tmp_path):
    """``_ast`` is part of ``ast``; ``print_ast`` is a program that uses it."""
    from pcc.frontends.python import pipeline_dependency_closure as closure

    source = "import ast\nprint(ast.dump(ast.parse('a')))\n"
    assert closure._named_provider_edges("print_ast", source) == ["_colorize"]
    assert closure._named_provider_edges("_ast", source) == []


def test_tables_of_the_compiler_bring_no_library_module_into_it():
    """The compiler's tables spell the names of library modules and codecs.
    They counted as uses, and the compiler linked 200 modules more, pydoc and
    asyncio among them."""
    import ast
    from pathlib import Path

    from pcc.frontends.python import pipeline_codec_links as codecs
    from pcc.frontends.python import pipeline_dependency_closure as closure

    roots = ["pcc.frontends.python.pipeline_frontend_workers", "pcc.frontends.python.pipeline_self_backend_link"]
    checkout = Path(__file__).resolve().parents[2]
    paths, names = closure._prepare_multi_source_compile_closure(
        [str(checkout / (name.replace(".", "/") + ".py")) for name in roots], roots,
        recursive_stdlib=False, ir_scaffold_mode="on", entry_module=roots[0],
    )
    assert {"subprocess", "json", "pcc.frontends.python.pipeline_dependency_closure"} <= set(names)
    assert not {"asyncio", "csv", "encodings.big5", "pydoc", "smtplib", "xml.sax"} & set(names)
    # The compiler encodes text with codecs that have native code, so it needs no module for them.
    for path, name in zip(paths, names):
        if not name.startswith("pcc.frontends.") and not name.startswith("pcc.backend."):
            continue
        for call in ast.walk(ast.parse(Path(path).read_text(encoding="utf-8"))):
            if not isinstance(call, ast.Call):
                continue
            used = [word.value for word in call.keywords if word.arg == "encoding"]
            if isinstance(call.func, ast.Attribute) and call.func.attr in ("encode", "decode"):
                used += call.args[:1]
            for value in used:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    assert codecs._normalized(value.value) in codecs._NATIVE_NAMES, (name, call.lineno, value.value)
