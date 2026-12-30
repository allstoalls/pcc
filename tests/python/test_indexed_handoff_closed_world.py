"""Compile the real handoff provider, verify its closure, and emit AArch64.

This is a host-pcc0 compile-only gate. It builds no runtime, links no program,
executes no emitted code, and makes no Stage1 or native-behavior claim.
"""

import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import re
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
PROVIDER = "pcc.frontends.python.pipeline_indexed_handoff"
SOURCE = ROOT / "pcc/frontends/python/pipeline_indexed_handoff.py"
# warnings is CPython's _py_warnings over the _warnings port. It names re,
# functools and inspect inside functions that no provider here calls, so none
# of them is linked.
WARNINGS_MODULES = {
    "warnings", "_py_warnings", "_warnings", "_contextvars", "_thread", "linecache", "_pcc_type_alias",
    # sys.implementation is built by the owned SimpleNamespace provider.
    "sys", "_namespace", "pcc.driver.python_target", "_pcc_audit",
}
# _thread.exit is an owned function, not the interactive site builtin.
# Keep those providers' independent source/positive admission obligations.
SITE_EXIT_PROVIDERS = {"_pcc_site", "_sitebuiltins"}
# An import of a module that is not linked is looked up where it runs, so no
# function is a stub.
COROUTINE_WARNING = "user__py_warnings__warn_unawaited_coroutine"
HASH_MODULES = {"hashlib", "_hashlib", "_blake2", "_hash_blocks"}
# json.encoder writes a frozendict as an object.
JSON_MODULES = {"json", "json.decoder", "json.encoder", "json.scanner", "_pcc_frozendict"}
# os over the posix port, without the parts that a program links when it
# spawns processes, walks by descriptor or expands a user's directory.
OS_MODULES = {
    "os", "posix", "_posix_darwin", "_posixcall", "_pcc_warn", "posixpath", "genericpath", "stat", "errno",
    "pcc.stdlib._structseq",
}
EXPECTED_CLOSURE_MODULES = {PROVIDER, *HASH_MODULES, *JSON_MODULES, *OS_MODULES, *WARNINGS_MODULES}
SECTION = re.compile(r"^; ---- module: ([A-Za-z_][\w.]*) ----$", re.M)
DEFINITION = re.compile(r'^define[^\n]*@"?([A-Za-z_][\w.$]*)"?\(', re.M)
CPY_CALL = re.compile(r'\b(?:call|invoke)\b[^\n]*@"?py_cpy_')
NOT_IMPLEMENTED = re.compile(r'@"?py_exc_new"?\(\s*i64\s+11\s*,')


def _provider_source(name):
    if name == PROVIDER:
        return SOURCE
    if name == "pcc.stdlib._structseq":
        return ROOT / "pcc/stdlib/_structseq.py"
    if name == "pcc.driver.python_target":
        return ROOT / "pcc/driver/python_target.py"
    if name == "json":
        return ROOT / "pcc/stdlib/json/__init__.py"
    return ROOT / "pcc/stdlib" / (name.replace(".", "/") + ".py")


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _function(text, symbol):
    # A header must name THIS function. Never consume a later definition when
    # the requested function was reduced to a declaration or omitted entirely.
    pattern = (r'^define[^\n]*@"?' + re.escape(symbol)
               + r'"?\([^\n]*\)[^\n]*\{\n(?P<body>.*?)^\}')
    matches = list(re.finditer(pattern, text, re.M | re.S))
    assert len(matches) == 1, (symbol, "missing or duplicate definition")
    match = matches[0]
    body = match.group("body")
    assert not re.search(r"^define\b", body, re.M), (symbol, "unterminated definition")
    assert "strict.nolib" not in body, (symbol, "strict no-libpython stub")
    assert "@py_cpy_" not in body and '@"py_cpy_' not in body, symbol
    assert "NotImplementedError" not in body and not NOT_IMPLEMENTED.search(body), (
        symbol, "NotImplementedError fallback")
    assert re.search(r"\bcall\b", body), (symbol, "empty/return-only helper")
    return match


def _check_namespace_provider_linkage(text, markers, names):
    # The owned provider defines the class descriptor and real constructor;
    # sys imports that identity rather than defining a competing class.
    def module_text(name):
        index = names.index(name)
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        return text[markers[index].end():end]
    namespace_text = module_text("_namespace")
    assert re.search(r'^@"?\.class\._namespace\.SimpleNamespace"? = global ptr null$', namespace_text, re.M)
    assert re.search(r'^@"?\.class\._namespace\.SimpleNamespace"? = external global ptr$', module_text("sys"), re.M)
    _function(namespace_text, "user__namespace_SimpleNamespace___init__")


def _check_body_guard(provider_text, symbol):
    """Negative controls mutate an actual emitted helper, not a fake export."""
    original = _function(provider_text, symbol)
    header = original.group(0).split("\n", 1)[0]
    replacements = (
        "",  # Must not accidentally match the following helper.
        "declare ptr @" + symbol + "()\n",
        header + "\nentry:\n  ret ptr null\n}",
        header + "\nstrict.nolib.stub:\n  call void @py_raise(ptr null)\n  ret ptr null\n}",
        header + "\nentry:\n  call ptr @py_cpy_import(ptr null)\n  ret ptr null\n}",
        # The native fallback stores exception kind 11, not necessarily the
        # human-readable exception name inside the function's IR body.
        header + "\nentry:\n  call ptr @py_exc_new(i64 11, ptr null)\n  ret ptr null\n}",
    )
    for replacement in replacements:
        mutated = (provider_text[:original.start()] + replacement
                   + provider_text[original.end():])
        with pytest.raises(AssertionError):
            _function(mutated, symbol)
    return len(replacements)


def _check_strict_stub_inventory(text):
    stubs = {definition.group(1) for definition in re.finditer(
        DEFINITION.pattern + r"(?:(?!^\})[^\n]*\n)*?[^\n]*strict\.nolib\.stub", text, re.M)}
    assert not stubs, ("closure contains native fallback stub", stubs)
    assert not CPY_CALL.search(text), "closure contains a CPython fallback call"


def _check_coroutine_warning_import_branch(text):
    # Handoff never calls this independent provider. Verify actual native
    # control flow: only a non-None origin looks traceback up, which is not linked.
    body = _function(text, COROUTINE_WARNING).group("body")
    parts = re.split(r"^([\w.$]+):\s*\n", body, flags=re.M)
    assert not parts[0].strip() and len(parts) % 2 == 1
    blocks = dict(zip(parts[1::2], parts[2::2]))
    assert len(blocks) == (len(parts) - 1) // 2
    edges = {}
    for label, block in blocks.items():
        tail = block.strip().splitlines()[-1].strip()
        if tail.startswith("br "):
            edges[label] = re.findall(r"label %([\w.$]+)", tail)
            assert len(edges[label]) == (2 if tail.startswith("br i1 ") else 1)
            assert set(edges[label]) <= blocks.keys()
        else:
            assert tail.startswith("ret ") or tail == "unreachable", tail
            edges[label] = []

    def reachable(start, blocked=()):
        seen = set()
        stack = [start]
        while stack:
            label = stack.pop()
            if label not in seen and label not in blocked:
                seen.add(label)
                stack.extend(edges[label])
        return seen

    attr, = re.findall(r"(%[\w.$]+) = call ptr \(ptr, ptr\) @py_obj_getattr\([^\n]*@\.pyattr\.cr_origin,", body)
    (identity_label, identity), = [(label, match) for label, block in blocks.items()
        for match in re.finditer(
            r"(?P<none>%[\w.$]+) = load ptr, ptr @py_None\n"
            r"  (?P<eq>%[\w.$]+) = icmp eq ptr " + re.escape(attr) + r", (?P=none)\n"
            r"  (?P<neg>%[\w.$]+) = xor i1 (?P=eq), 1\n"
            r"(?:[^\n]*\n)*?  br i1 (?P=neg), label %(?P<yes>[\w.$]+), label %(?P<no>[\w.$]+)", block)]
    yes = reachable(identity.group("yes"))
    no = reachable(identity.group("no"))
    assert identity_label in reachable(next(iter(blocks)))
    (lookup_label, module_name), = [(label, match.group(1)) for label, block in blocks.items()
        for match in re.finditer(r"@py_import_unlinked\(ptr @[\w.$]+, ptr (@[\w.$]+), ptr \1,", block)]
    traceback_bytes = "".join("\\%02X" % ord(c) for c in "traceback\0")
    assert re.search(r"^" + re.escape(module_name) + r" = internal constant \[10 x i8\] c\""
                     + re.escape(traceback_bytes) + r"\"$", text, re.M)
    assert lookup_label in yes - no
    assert lookup_label not in reachable(next(iter(blocks)), (identity_label,))
    linecache_label, = [label for label, block in blocks.items()
        if re.search(r"(?P<address>%[\w.$]+) = getelementptr inbounds \[10 x i8\], ptr @\.pcc\.compiled\.mod\.linecache, i32 0, i32 0\n"
                     r"(?:[^\n]*\n)*?[^\n]*@py_compiled_module_import_by_name\(ptr (?P=address)\)", block)]
    assert linecache_label in yes - no and lookup_label in reachable(linecache_label)
    # What the import raises leaves the function.
    failed, imported = edges[lookup_label]
    assert "err.exit" in reachable(failed)

    # The explicit keyword call now uses the single rooted keyword ABI.
    # Follow the actual receiver, callable and lookup-time signature snapshot
    # through that call rather than requiring the former packed-argument pair.
    (receiver_label, receiver), = [(label, m.group(1)) for label, block in blocks.items()
        for m in re.finditer(r"@pcc_gc_root_copy\(ptr (%[\w.$]+), ptr @\.modvar\._py_warnings\._wm\)", block)]
    (method_label, lookup), = [(label, match) for label, block in blocks.items()
        for match in re.finditer(
            r"(?P<owner>%[\w.$]+) = load ptr, ptr " + re.escape(receiver) + r"\n"
            r"(?:[^\n]*\n)*?  (?P<fun>%[\w.$]+) = call ptr \(ptr, ptr, ptr, ptr\) @py_obj_load_method_snapshot\(ptr (?P=owner), ptr getelementptr inbounds \(\[5 x i8\], ptr @\.pyattr\.warn, i32 0, i32 0\), ptr (?P<loaded_self>%[\w.$]+), ptr (?P<snapshot>%[\w.$]+)\)\n"
            r"  store ptr (?P=fun), ptr (?P<slot>%[\w.$]+)", block)]
    (invoke_label, invoke), = [(label, match) for label, block in blocks.items()
        for match in re.finditer(
            r"(?P<status>%[\w.$]+) = call i64 \(ptr, ptr, ptr, i64, ptr, ptr\) @py_obj_call_keywords_borrowed_roots\(ptr (?P<callable>%[\w.$]+), ptr (?P<self>%[\w.$]+), ptr (?P<array>%[\w.$]+), i64 (?P<count>\d+), ptr (?P<output>%[\w.$]+), ptr (?P<snapshot>%[\w.$]+)\)", block)]
    assert invoke.group("callable") == lookup.group("slot")
    assert invoke.group("snapshot") == lookup.group("snapshot")
    assert int(invoke.group("count")) == 1 + 256 * 3
    assert len({invoke.group(name) for name in ("callable", "self", "array", "output", "snapshot")}) == 5

    # Look up _wm.warn once. Only a bound lookup transfers the original
    # receiver to the same separately initialized self slot passed to invoke.
    # The no-receiver alternative leaves that slot empty and rejoins the call.
    loaded_self = re.escape(lookup.group("loaded_self"))
    bound_self = re.escape(invoke.group("self"))
    entry = next(iter(blocks))
    allocation_label, = [label for label, block in blocks.items()
        if re.search(bound_self + r" = alloca ptr\n  store ptr null, ptr " + bound_self + r"\n", block)]
    assert allocation_label in reachable(entry)
    assert invoke_label not in reachable(entry, (allocation_label,))
    (bind_label, bind), = [(label, match) for label, block in blocks.items()
        for match in re.finditer(
            r"(?P<active>%[\w.$]+) = load ptr, ptr " + loaded_self + r"\n"
            r"  (?P<bound>%[\w.$]+) = icmp ne ptr (?P=active), null\n"
            r"  store ptr null, ptr " + loaded_self + r"\n"
            r"  br i1 (?P=bound), label %(?P<yes>[\w.$]+), label %(?P<no>[\w.$]+)", block)]
    bound, ready = bind.group("yes"), bind.group("no")
    assert bound in reachable(bind_label) and ready in reachable(bound)
    (move_label, move), = [(label, match.group(0)) for label, block in blocks.items()
        for match in re.finditer(r"@pcc_gc_root_move\(ptr " + bound_self + r", ptr " + re.escape(receiver) + r"\)", block)]
    loaded_receiver, = re.findall(r"(%[\w.$]+) = load ptr, ptr " + re.escape(receiver) + r"\n", blocks[bound])
    (scalar_label, scalar), = [(label, match.group(0)) for label, block in blocks.items()
        for match in re.finditer(r"store ptr " + re.escape(loaded_receiver) + r", ptr " + bound_self
            + r"\n  store ptr null, ptr " + re.escape(receiver) + r"\n", block)]
    assert {move_label, scalar_label} <= reachable(bound, (ready,))
    assert not ({move_label, scalar_label} & reachable(ready))
    assert all(ready in reachable(label) for label in (move_label, scalar_label))
    assert invoke_label in reachable(ready)
    assert method_label in reachable(receiver_label) and bind_label in reachable(method_label)
    assert invoke_label not in reachable(entry, (method_label,))

    # The packed argument count is not sufficient: prove that the actual
    # seven-entry vector passed to invoke carries four distinct value roots
    # followed by the three keyword names in the exact source order.
    array = re.escape(invoke.group("array"))
    assert re.search(array + r" = alloca \[7 x ptr\]\n", blocks[allocation_label])
    writes = list(re.finditer(
        r"(?P<cell>%[\w.$]+) = getelementptr \[7 x ptr\], ptr " + array + r", i32 0, i32 (?P<index>\d+)\n"
        r"  store ptr (?P<value>[^\n]+), ptr (?P=cell)\n", blocks[invoke_label]))
    assert [int(w.group("index")) for w in writes] == list(range(7))
    assert len(re.findall(r"getelementptr \[7 x ptr\], ptr " + array + r",", body)) == 7
    assert all(w.end() <= invoke.start() for w in writes)
    roots = [w.group("value") for w in writes[:4]]
    assert len(set(roots)) == 4 and all(re.fullmatch(r"%[\w.$]+", root) for root in roots)
    assert all(re.search(re.escape(root) + r" = alloca ptr\n", blocks[allocation_label]) for root in roots)
    keyword_globals = []
    keyword_symbols = []
    for name, write in zip(("category", "stacklevel", "source"), writes[4:]):
        symbol, = re.findall(r"^bitcast \(ptr (@[\w.$]+) to ptr\)$", write.group("value"))
        global_line, = re.findall(r"^" + re.escape(symbol) + r" = internal global [^\n]+$", text, re.M)
        encoded = "".join("\\%02X" % ord(c) for c in name + "\0")
        assert re.search(r"\[" + str(len(name) + 1) + r" x i8\] c\"" + re.escape(encoded) + r"\" \}$", global_line)
        keyword_globals.append(global_line)
        keyword_symbols.append(symbol)
    assert len(set(keyword_symbols)) == 3

    required = {receiver_label, method_label, bind_label, invoke_label}
    assert required <= no and required <= reachable(imported)
    assert not (required & reachable(entry, (identity_label,)))
    assert invoke_label not in reachable(failed)
    return identity.group(0), module_name, receiver, lookup.group(0), {
        "invoke": invoke.group(0), "callable": invoke.group("callable"), "snapshot": invoke.group("snapshot"),
        "self": invoke.group("self"), "move": move, "scalar": scalar, "bind": bind.group(0),
        "keyword_globals": keyword_globals, "keyword_symbols": keyword_symbols,
        "first_keyword_write": writes[4].group(0),
    }


def _check_coroutine_warning_negative_controls(text):
    body = _function(text, COROUTINE_WARNING).group(0)
    identity, module_name, receiver, lookup, route = _check_coroutine_warning_import_branch(text)
    # Retain the actual body and all referenced constants for compact mutants.
    module_global, = re.findall(r"^" + re.escape(module_name) + r" = [^\n]+$", text, re.M)
    witness = "\n".join([module_global] + route["keyword_globals"] + [body])
    assert _check_coroutine_warning_import_branch(witness)
    _check_strict_stub_inventory(body)
    with pytest.raises(AssertionError):
        _check_strict_stub_inventory(
            body + "\ndefine ptr @a_stub() {\nstrict.nolib.stub:\n  call void @py_raise(ptr null)\n  ret ptr null\n}")
    with pytest.raises(AssertionError):
        _check_strict_stub_inventory(body.replace("@py_obj_load_method_snapshot", "@py_cpy_load_method_snapshot"))
    branch = re.search(r"br i1 (%[\w.$]+), label %([\w.$]+), label %([\w.$]+)", identity)
    assert branch is not None
    original = branch.group(0)
    mutations = (
        (original, "br i1 " + branch.group(1) + ", label %" + branch.group(3) + ", label %" + branch.group(2)),
        (original, "br label %" + branch.group(2)),
        (module_global, module_global.replace("\\74\\72", "\\70\\71", 1)),
        ("ptr " + receiver + ", ptr @.modvar._py_warnings._wm", "ptr " + receiver + ", ptr @wrong_owner"),
        (lookup, lookup.replace("@.pyattr.warn", "@.pyattr.wrong")),
        (route["invoke"], route["invoke"].replace("ptr " + route["callable"], "ptr %wrong_callable", 1)),
        (route["invoke"], route["invoke"].replace("ptr " + route["snapshot"], "ptr %wrong_snapshot", 1)),
        (route["invoke"], route["invoke"].replace("ptr " + route["self"], "ptr %wrong_self", 1)),
        (route["invoke"], route["invoke"].replace("i64 769,", "i64 513,", 1)),
        (route["invoke"], route["invoke"].replace("@py_obj_call_keywords_borrowed_roots", "@wrong_invoke", 1)),
        (route["invoke"], route["invoke"] + "\n  " + route["invoke"]),
        (route["move"], route["move"].replace("ptr " + receiver, "ptr %wrong_receiver", 1)),
        (route["scalar"], route["scalar"].replace("ptr " + receiver, "ptr %wrong_receiver", 1)),
        (route["bind"], route["bind"].replace("icmp ne ptr", "icmp eq ptr", 1)),
        (route["first_keyword_write"], route["first_keyword_write"].replace(route["keyword_symbols"][0], route["keyword_symbols"][1], 1)),
        (route["first_keyword_write"], route["first_keyword_write"].replace("i32 0, i32 4", "i32 0, i32 5", 1)),
    )
    for original, replacement in mutations:
        assert original != replacement and witness.count(original) == 1
        with pytest.raises((AssertionError, ValueError)):
            _check_coroutine_warning_import_branch(witness.replace(original, replacement))
    return 3 + len(mutations)


def test_handoff_owned_import_census_source_policy(tmp_path, monkeypatch):
    """Exact source imports and discovery, without a compiler or runtime."""
    expected_imports = {
        PROVIDER: {"hashlib", "json", "os"},
        "hashlib": {"_blake2", "_hashlib"},
        "_blake2": {"_hash_blocks"},
        "_hashlib": {"_hash_blocks"},
        "_hash_blocks": {"__future__", "pcc.extern"},
        # The package's own submodules are relative imports.
        "json": {".decoder", ".encoder", "warnings"},
        "json.decoder": {"json", "sys", "pcc.extern"},
        "json.encoder": {"sys", "pcc.extern"},
        "json.scanner": set(),
        "_pcc_frozendict": {"_pcc_type_alias", "pcc.extern", "sys"},
        "os": {"_os_fwalk", "_os_generic", "_os_programs", "abc", "nt", "ntpath", "os.path", "pcc.extern",
               "pcc.unsafe", "posix", "posixpath", "stat", "sys"},
        "posix": {"_os_generic", "_posix_darwin", "_posix_linux", "_posix_programs", "_posix_system",
                  "_posixcall", "pcc.extern", "pcc.stdlib", "pcc.unsafe", "sys"},
        "_posix_darwin": {"_posixcall", "pcc.unsafe"},
        "_posixcall": {"_pcc_warn", "pcc.extern", "pcc.unsafe", "sys"},
        "_pcc_warn": {"pcc.extern", "pcc.unsafe", "sys"},
        "posixpath": {"errno", "genericpath", "os", "posix", "pwd", "stat", "sys"},
        "genericpath": {"_pcc_warn", "os", "stat"},
        "stat": {"_stat", "sys"},
        "errno": {"sys"},
        "warnings": {"_py_warnings", "_warnings", "sys"},
        "_py_warnings": {"_contextvars", "_thread", "builtins", "functools", "inspect", "linecache", "re",
                         "sys", "traceback", "tracemalloc", "types"},
        "_warnings": {"_contextvars", "_py_warnings", "_thread", "sys"},
        "_contextvars": {"_thread", "pcc.extern"},
        "_thread": {"pcc.extern", "sys"},
        "linecache": {"pcc.extern", "sys"},
        "_pcc_type_alias": {"__future__", "pcc.extern"},
        "pcc.stdlib._structseq": {"pcc.extern"},
        # sys has lazy import-system and tracing attributes in addition to
        # _sys_tools. None of the handoff providers requests those names.
        "sys": {"__future__", "_imp", "_namespace", "_pcc_breakpoint", "_pcc_watch", "_sys_tools",
                "_sys_windows", "pcc.driver.python_target", "pcc.extern", "sys"},
        "_namespace": {"__future__", "pcc.extern"},
        "_pcc_site": {"_sitebuiltins", "sys"},
        "_sitebuiltins": {"os", "pydoc", "pydoc", "sys", "_pyrepl.pager"},
        "_pcc_audit": set(),
        "pcc.driver.python_target": set(),
    }
    # The source census also covers the real positive site-exit owners, not
    # merely the subset admitted by this particular handoff.
    assert not (SITE_EXIT_PROVIDERS & EXPECTED_CLOSURE_MODULES)
    assert set(expected_imports) == EXPECTED_CLOSURE_MODULES | SITE_EXIT_PROVIDERS
    trees = {}
    for name, expected in expected_imports.items():
        path = _provider_source(name)
        tree = ast.parse(path.read_bytes(), filename=str(path))
        trees[name] = tree
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level:
                assert name.split(".")[0] == "json" and node.level == 1, (name, "review new relative provider import")
                imports.update(["." + node.module] if node.module
                               else ("." + alias.name for alias in node.names))
            elif isinstance(node, ast.ImportFrom):
                imports.add(node.module)
        assert imports == expected, (name, "review changed owned imports", imports)
    # A bool as a descriptor warns (os.fsync), through the port's own module.
    assert any(isinstance(node, ast.ImportFrom) and node.module == "_pcc_warn"
               and [alias.name for alias in node.names] == ["warn"]
               for node in trees["_posixcall"].body)
    # os.stat_result owns a tuple payload plus a hidden-field provider.
    # Keep the exact child import, not a broad approval of pcc.stdlib.
    assert any(isinstance(node, ast.ImportFrom) and node.module == "pcc.stdlib"
               and [alias.name for alias in node.names] == ["_structseq"]
               for node in ast.walk(trees["posix"]))
    # sys constructs its implementation object from this provider, not a
    # second private class or the broader types module. Bind the exact edge.
    assert any(isinstance(node, ast.ImportFrom) and node.module == "_namespace"
               and ("SimpleNamespace", "_SimpleNamespace") in [(alias.name, alias.asname) for alias in node.names]
               for node in trees["sys"].body)
    assert any(isinstance(node, ast.Assign)
               and any(isinstance(target, ast.Name) and target.id == "implementation" for target in node.targets)
               and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
               and node.value.func.id == "_SimpleNamespace" for node in trees["sys"].body)
    namespace_class, = [node for node in trees["_namespace"].body
                        if isinstance(node, ast.ClassDef) and node.name == "SimpleNamespace"]
    assert any(isinstance(node, ast.Assign)
               and any(isinstance(target, ast.Name) and target.id == "__module__" for target in node.targets)
               and isinstance(node.value, ast.Constant) and node.value.value == "types"
               for node in namespace_class.body)
    # Both sys wrappers dispatch to the same implicit audit provider.
    assert {"audit", "addaudithook"} <= {
        node.func.attr for node in ast.walk(trees["sys"])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name) and node.func.value.id == "_native_sys"
    }
    # Read literal policy tables without importing PCC or invoking discovery.
    path = ROOT / "pcc/frontends/python/pipeline_import_policy.py"
    tree = ast.parse(path.read_bytes(), filename=str(path))
    tables = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in {
                "NATIVE_BUILTIN_IMPORTS", "REQUIRED_COMPILED_STDLIB_PROVIDERS",
                "SCAFFOLD_IMPORT_MODULES",
            }:
                value = node.value
                assert isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
                assert value.func.id == "frozenset" and len(value.args) == 1 and not value.keywords
                tables[target.id] = ast.literal_eval(value.args[0])
    native = tables["NATIVE_BUILTIN_IMPORTS"]
    required = tables["REQUIRED_COMPILED_STDLIB_PROVIDERS"]
    scaffold = tables["SCAFFOLD_IMPORT_MODULES"]
    assert "os" in required
    assert {"hashlib", "json", "warnings", "types", "pcc.stdlib._structseq"}.isdisjoint(native)
    assert {"types", "pcc.stdlib._structseq"}.isdisjoint(scaffold)
    # re is compiled from its owned provider; sys stays a native module.
    assert "sys" in native and "re" not in native
    assert {"re", "sys"}.isdisjoint(required)
    # The JSON native fast path adds an extern declaration, not a provider.
    assert "pcc.extern" in scaffold and "pcc.extern" not in required
    assert "pcc.extern" not in EXPECTED_CLOSURE_MODULES
    # The bare textual name exit occurs in _thread's definition and alias.
    # Its actual body raises SystemExit; it never calls site.Quitter.
    thread = trees["_thread"]
    index, exit_def = next((i, node) for i, node in enumerate(thread.body)
                           if isinstance(node, ast.FunctionDef) and node.name == "exit")
    assert ast.dump(exit_def.body[-1]) == ast.dump(ast.parse("raise SystemExit").body[0])
    alias_index, = (i for i, node in enumerate(thread.body)
                    if ast.dump(node) == ast.dump(ast.parse("exit_thread = exit").body[0]))
    assert index < alias_index
    site = trees["_pcc_site"]
    for name in ("exit", "quit"):
        assert any(ast.dump(node) == ast.dump(ast.parse(f'{name} = Quitter("{name}", _eof)').body[0])
                   for node in site.body)
    assert any(isinstance(node, ast.ImportFrom) and node.module == "_sitebuiltins"
               and [alias.name for alias in node.names] == ["Quitter", "_Helper"] for node in site.body)
    from pcc.frontends.python import pipeline, pipeline_dependency_closure as closure
    from pcc.frontends.python.builtin_function_values import SITE_BUILTIN_MODULES
    assert SITE_BUILTIN_MODULES["exit"] == SITE_BUILTIN_MODULES["quit"] == "_pcc_site"
    assert closure._linked_provider_edges("_thread", ["_pcc_site", "_types"]) == ["_types"]
    sys_functions = {node.name: node for node in trees["sys"].body if isinstance(node, ast.FunctionDef)}
    assert any(isinstance(node, ast.Assign)
               and any(isinstance(target, ast.Name) and target.id == "_IMPORT_SYSTEM_NAMES" for target in node.targets)
               and ast.literal_eval(node.value) == ("meta_path", "path_hooks", "path_importer_cache")
               for node in trees["sys"].body)
    assert any(isinstance(node, ast.If)
               and ast.dump(node.test) == ast.dump(ast.parse("name in _IMPORT_SYSTEM_NAMES", mode="eval").body)
               and any(isinstance(child, ast.Import) and [alias.name for alias in child.names] == ["_imp"]
                       for child in node.body)
               for node in ast.walk(sys_functions["__getattr__"]))
    for name in ("gettrace", "getprofile", "settrace", "setprofile"):
        assert any(isinstance(node, ast.Import) and [alias.name for alias in node.names] == ["_pcc_watch"]
                   for node in ast.walk(sys_functions[name]))
    warning_fn, = [node for node in trees["_py_warnings"].body
                   if isinstance(node, ast.FunctionDef) and node.name == "_warn_unawaited_coroutine"]
    origin, = [node for node in warning_fn.body if isinstance(node, ast.If)
               and ast.dump(node.test) == ast.dump(ast.parse("coro.cr_origin is not None", mode="eval").body)]
    assert any(isinstance(node, ast.Import) and [alias.name for alias in node.names] == ["linecache", "traceback"]
               for node in origin.body) and not origin.orelse
    warn_call, = [node.value for node in warning_fn.body[warning_fn.body.index(origin) + 1:]
                  if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                  and ast.dump(node.value.func) == ast.dump(ast.parse("_wm.warn", mode="eval").body)]
    assert [ast.dump(value) for value in warn_call.args] == [ast.dump(ast.Name(id="msg", ctx=ast.Load()))]
    assert {kw.arg: ast.dump(kw.value) for kw in warn_call.keywords} == {
        "category": ast.dump(ast.Name(id="RuntimeWarning", ctx=ast.Load())),
        "stacklevel": ast.dump(ast.Constant(value=2)), "source": ast.dump(ast.Name(id="coro", ctx=ast.Load())),
    }
    assert closure._linked_provider_edges("_py_warnings", ["linecache", "traceback"]) == ["linecache"]
    assert closure._linked_provider_edges("sys", ["_imp", "_pcc_watch", "_namespace"]) == ["_namespace"]
    assert "_pcc_watch" in closure._named_provider_edges("probe", "import sys\nsys.settrace(None)\n")
    assert "_imp" in closure._named_provider_edges("probe", "import sys\nprint(sys.meta_path)\n")

    # Exercise the actual source discoverer on this exact target. Neither
    # source paths nor names are inferred from a different host's stdlib.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(ROOT))
    monkeypatch.setenv("PCC_REPO_ROOT", str(ROOT))
    monkeypatch.delenv("PCC_PY_STDLIB_ROOT", raising=False)
    monkeypatch.delenv("PCC_PACKAGE_SITE", raising=False)
    home = tmp_path / "empty-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    previous = pipeline.select_provider_platform("arm64-apple-darwin")
    try:
        def discover(path, module, recursive):
            paths, names = closure._prepare_multi_source_compile_closure(
                [str(path)], [module], recursive_stdlib=recursive,
                ir_scaffold_mode="on", entry_module=module)
            assert len(paths) == len(names) == len(set(names))
            return {name: Path(path).resolve() for name, path in zip(names, paths)}

        assert discover(SOURCE, PROVIDER, False) == {
            name: _provider_source(name).resolve() for name in EXPECTED_CLOSURE_MODULES}
        # The bare builtins still own their site providers. Qualified thread
        # exit, on the other hand, finds the actual _thread source owner.
        for module, source, providers in (
            ("thread_exit", "import _thread\n_thread.exit()\n",
             {"_thread", "sys", "_pcc_audit", "_namespace", "pcc.driver.python_target"}),
            ("bare_exit", "exit(3)\n", SITE_EXIT_PROVIDERS),
            ("bare_quit", "quit(3)\n", SITE_EXIT_PROVIDERS),
        ):
            path = tmp_path / (module + ".py")
            path.write_text(source, encoding="utf-8")
            assert discover(path, module, True) == {
                module: path.resolve(),
                **{name: _provider_source(name).resolve() for name in providers},
            }
    finally:
        pipeline.restore_provider_platform(previous)


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
@pytest.mark.usefixtures("precise_stackmap_tables")
def test_handoff_provider_closed_world_aarch64(tmp_path, monkeypatch):
    assert sys.platform == "darwin" and platform.machine() == "arm64", (
        "this independent gate requires the Darwin arm64 CI runner")
    from pcc.frontends.python.pipeline_targets import host_target_triple

    _check_handoff_provider_closed_world_aarch64(tmp_path, monkeypatch, host_target_triple())


def _check_handoff_provider_closed_world_aarch64(tmp_path, monkeypatch, target):
    """The same owned compile-only checks, parameterized by the target."""
    from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_module
    from pcc.frontends.python.pipeline import compile_python_multi
    from pcc.frontends.python import pipeline_import_policy as policy
    from pcc.tools.runtime_archive_provenance import codegen_checksum
    from tests.owned_ir_validation import verify_ir_bundle, verify_ir_text

    source = SOURCE.read_bytes()
    tree = ast.parse(source, filename=str(SOURCE))
    declared = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
    assert declared and len(declared) == len(set(declared))
    assert not any(isinstance(node, ast.AsyncFunctionDef) for node in tree.body)
    imports = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
               for alias in node.names}
    assert imports == {"hashlib", "json", "os"}, "review the changed import closure"
    assert not any(isinstance(node, ast.ImportFrom) for node in ast.walk(tree))
    assert "os" in policy.REQUIRED_COMPILED_STDLIB_PROVIDERS
    assert "os" in policy.NATIVE_BUILTIN_IMPORTS_WITH_COMPILED_PROVIDER
    assert {"hashlib", "json"}.isdisjoint(policy.NATIVE_BUILTIN_IMPORTS)
    sources = {PROVIDER: SOURCE, **{name: _provider_source(name)
                                  for name in sorted(imports)}}
    # The whole closure includes os.stat_result's hidden fields, warnings and
    # the modules of hashlib and json.
    for name in sorted(EXPECTED_CLOSURE_MODULES - {PROVIDER}):
        sources[name] = _provider_source(name)
    assert set(sources) == EXPECTED_CLOSURE_MODULES
    source_hashes = {name: _sha256(path.read_bytes()) for name, path in sources.items()}
    assert target.startswith(("arm64-apple-darwin", "aarch64-apple-darwin")), target
    options = dict(emit_llvm_only=True, target_triple=target,
                   ir_scaffold_mode="on", backend="self", recursive_stdlib=False)
    # One in-process frontend path, with owned default passes. These are env
    # settings only: no fake exports, private reassembly, or compiler patching.
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "1")
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_JOBS", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "0")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "0")
    monkeypatch.delenv("PCC_PYTHON_IR_PASSES", raising=False)
    monkeypatch.delenv("PCC_PYTHON_IR_PASS_SKIP_MODULE_PREFIXES", raising=False)
    receipt = {
        "schema": "pcc.indexed-handoff-closed-world.v1", "status": "RUNNING",
        "scope": "host pcc0 public closed-world IR; owned whole-output verification; "
                 "real helper indexed AArch64 assembly emission only",
        "native_execution": False, "runtime_built": False,
        "provider": PROVIDER, "options": options,
        "source_sha256": source_hashes, "test_sha256": _sha256(Path(__file__).read_bytes()),
        "declared_functions": declared, "verified_functions": [],
        "codegen_sha256": codegen_checksum(), "phase": "compile",
    }
    output = tmp_path / "indexed-handoff-closure.ll"
    try:
        assert re.fullmatch(r"[0-9a-f]{64}", receipt["codegen_sha256"]), "unknown codegen identity"
        # ONLY the real helper is supplied. Public import policy must admit
        # all owned providers itself; nothing is reconstructed by the test.
        compile_python_multi([str(SOURCE)], str(output), module_names=[PROVIDER],
                             entry_module=PROVIDER, **options)
        with output.open("rb") as stream:
            receipt["ir_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        text = output.read_text(encoding="utf-8")
        receipt["phase"] = "closure-and-bodies"
        markers = list(SECTION.finditer(text))
        assert markers and not text[:markers[0].start()].strip()
        names = [match.group(1) for match in markers]
        assert len(names) == len(set(names)), "duplicate provider sections"
        assert set(names) == set(sources), (
            "unexpected/missing owned provider", set(names) ^ set(sources))
        receipt["closure_modules"] = names
        _check_namespace_provider_linkage(text, markers, names)
        # Reject native fallback stubs and executed CPython dependencies in
        # the entire closure. Legitimate provider exception branches remain
        # legal; NotImplementedError rejection is specific to helper bodies.
        _check_strict_stub_inventory(text)
        warning_index = names.index("_py_warnings")
        warning_end = (markers[warning_index + 1].start()
                       if warning_index + 1 < len(markers) else len(text))
        warning_text = text[markers[warning_index].end():warning_end]
        receipt["coroutine_warning_negative_controls"] = _check_coroutine_warning_negative_controls(warning_text)
        del warning_text
        receipt["phase"] = "owned-whole-output-verification"
        verified_names, definitions = verify_ir_bundle(text, target=target)
        assert tuple(names) == verified_names, "owned verifier omitted a provider section"
        assert definitions == Counter(DEFINITION.findall(text)), (
            "owned parser omitted or duplicated a definition")
        receipt["verified_closure_definition_count"] = sum(definitions.values())
        receipt["verified_closure_modules"] = list(verified_names)
        # Only the helper needs subsequent machine emission. The bundle
        # verifier has already checked every independent provider in turn.
        provider_index = names.index(PROVIDER)
        provider_end = (markers[provider_index + 1].start()
                        if provider_index + 1 < len(markers) else len(text))
        provider_text = text[markers[provider_index].end():provider_end]
        del markers, text
        receipt["phase"] = "closure-and-bodies"
        for name in declared:
            symbol = "user_" + PROVIDER.replace(".", "_") + "_" + name
            _function(provider_text, symbol)
            receipt["verified_functions"].append(name)
        receipt["body_guard_negative_controls"] = _check_body_guard(
            provider_text, "user_" + PROVIDER.replace(".", "_") + "_" + declared[0])
        receipt["phase"] = "indexed-aarch64-emission"
        provider_module = verify_ir_text(provider_text)
        assert provider_module.triple == target
        assert Counter(function.name for function in provider_module.functions) == Counter(
            DEFINITION.findall(provider_text)), "owned parser omitted a helper definition"
        assert all(function.indexed_kernel is not None for function in provider_module.functions)
        # Direct real emitter call: BackendUnavailable or any other failure
        # propagates. There is no text-emitter, external-tool, or skip fallback.
        assembly = emit_aarch64_darwin_indexed_module(provider_module, optimize=False)
        for name in declared:
            label = "_user_" + PROVIDER.replace(".", "_") + "_" + name + ":"
            assert re.search(r"^" + re.escape(label) + r"\s*$", assembly, re.M), label
        (tmp_path / "indexed-handoff-closure.s").write_text(assembly, encoding="utf-8")
        receipt["assembly_sha256"] = _sha256(assembly.encode("utf-8"))
        receipt["provider_ir_sha256"] = _sha256(provider_text.encode("utf-8"))
        # Reuse this exact existing real provider producer. No second frontend
        # or bootstrap; freeze the same verified module for independent arms.
        from pcc.backend.self_backend_indexed_codec import encode_indexed_module_file
        from tests.python.test_aarch64_indexed_production_differential import (
            assert_indexed_production_differential,
        )
        pidx = tmp_path / "indexed-handoff-provider.pidx"
        # The ASM path may retire/mutate native tables: obtain a fresh decode
        # from the exact same checked source, rather than reusing its owner.
        differential_module = verify_ir_text(provider_text)
        encode_indexed_module_file(str(pidx), differential_module)
        function_count = len(differential_module.functions)
        del differential_module
        receipt["production_differential"] = assert_indexed_production_differential(
            pidx, function_count,
        )
        assert receipt["production_differential"]["functions"] == function_count
        assert source_hashes == {name: _sha256(path.read_bytes()) for name, path in sources.items()}
        assert receipt["verified_functions"] == declared
        receipt.update(status="PASS", phase="complete")
    except Exception as error:
        receipt.update(status="FAIL", error=type(error).__name__ + ": " + str(error))
        raise
    finally:
        (tmp_path / "indexed-handoff-closed-world.json").write_text(
            json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
