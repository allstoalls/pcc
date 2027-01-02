"""Read where a program on macOS says how many threads it has.

``python -m pcc.proof.extract_darwin_threads`` reads the package and prints
``pcc/proof/darwin_threads_source.py``: whether ``pcc_sole_thread`` is written
where the moves of ``sole_thread.py`` say. A test repeats this.

macOS enters a program through its loader, and every library there can start a
thread, unlike on Linux (``extract_sole_thread.py``). A thread that runs no code
of pcc does not matter. One can only do so when it is started with a function of
pcc, by the runtime or by foreign code. So the word is taken back before the
runtime starts a thread and before foreign code that could get such a function
runs for the first time: a C extension, a library that a program chose, or a
function that a module of the program declares by itself.

This translator is trusted. It knows a write by the name of the word in a store,
a library by the literal name with which it is opened, and a function of the
system by the name in ``extern``. ``QUIET`` lists the libraries that pcc's own
modules open: they call back only while a call of theirs runs, on the thread
that made it.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract_counts_word import OFF
from pcc.proof.extract_one_runs import ONE, ZERO
from pcc.proof.extract_sole_thread import ALONE, OWNER, PACKAGE, RUNTIME, WORD, plain, says, without_text

LIFECYCLE = os.path.join("frontends", "python", "codegen", "module_lifecycle_lowering.py")
SPEAKER = os.path.join("frontends", "python", "codegen", "process_threads.py")
START = ("freestanding_darwin_posix.py", "pcc_os_thread_create")
EXTENSION = ("py_extension_loader_runtime.py", "_native_extension_import_into")
#: What it calls to open one, and nobody else does.
OPENS_ONE = "_open_retained_extension_image"
CURL = ("py_http_runtime.py", "_open_system_libcurl")
#: Files of other systems. Their names of the loader's and the thread functions are their own definitions.
ELSEWHERE = ("freestanding_linux_", "freestanding_windows", "freestanding_c_linux_", "freestanding_wasm64_")
OPENS = frozenset({"dynamic_library_open", "dynamic_library_open_global", "darwin_library_open_first"})
LOOKS = "darwin_libsystem_symbol"
QUIET = (
    "/usr/lib/libSystem.B.dylib", "/usr/lib/libz.", "/usr/lib/libbz2.", "/usr/lib/libsqlite3.", "/usr/lib/libedit.",
    "/usr/lib/libncurses.", "/usr/lib/libpanel.", "liblzma.5.dylib", "libzstd.1.dylib", "libssl.3.dylib",
    "/System/Library/Frameworks/SystemConfiguration.framework/SystemConfiguration", "libcurl.4.dylib", "libcurl.dylib",
)
#: The functions of libSystem that make a thread for the caller, or run a function on another one.
SPAWNERS = ("pthread_create", "thrd_create", "dispatch_", "aio_", "lio_", "notify_register", "xpc_", "bsdthread")
#: What pcc's own modules open themselves: a quiet library, a framework in which the linker only looks names
#: up, and what the other modules hand to ``open_library``.
OWN_OPENS = {
    os.path.join("stdlib", "_clibrary.py"): [
        "dynamic_library_open(_bytes_data(name), 'darwin')", "dynamic_library_open(_bytes_data(name), 'linux')"],
    os.path.join("stdlib", "_socket_darwin.py"): [
        "_dynamic_library_open(_k.bytes_address(b'/usr/lib/libSystem.B.dylib\\x00'), 'darwin')"],
    os.path.join("backend", "macho_shared.py"): ["darwin_library_open_first(path)"],
}
#: Not for macOS, and the kernels' runtime: the module that the compiler adds to the program declares it with ``extern``.
NOT_ASKED = (os.path.join("stdlib", "_socket_windows.py"), os.path.join("gpu_runtime", "metal_device.py"))
#: A file without any of these has nothing to read: a name in ``extern`` is one literal.
HINTS = (*OPENS, "_clibrary", *(quote + name for name in SPAWNERS for quote in "'\""))
#: The first thing that ``main`` may do before it says that it is alone, and the last that does not count.
BEFORE_MAIN = {
    "self._emit_module_top_init(body)", "self._open_python_activation(fn, True)",
    "self.builder.call(self.runtime['pcc_gc_register_precise_stackmap_table'], [table])",
}


def parsed(path):
    with open(path, encoding="utf-8") as handle:
        return ast.parse(handle.read(), path)


def functions(tree):
    return {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}


def called(node, name):
    return [item for item in ast.walk(node) if isinstance(item, ast.Call) and plain(item.func).split(".")[-1] == name]


def body_text(function):
    return [plain(statement) for statement in without_text(function.body)] if function is not None else []


def said_before(body, wanted, said=False):
    """Whether every call that ``wanted`` accepts comes after the word was taken back, in its own or an outer block."""
    for statement in body:
        if plain(statement) == says(-1):
            said = True
            continue
        blocks = [getattr(statement, field) for field in ("body", "orelse", "finalbody") if getattr(statement, field, None)]
        inner = {id(node) for block in blocks for item in block for node in ast.walk(item)}
        here = [node for node in ast.walk(statement) if id(node) not in inner and wanted(node)]
        if here and not said:
            return False
        if not all(said_before(block, wanted, said) for block in blocks):
            return False
    return True


def is_open(node):
    return isinstance(node, ast.Call) and plain(node.func).lstrip("_") in OPENS


def main_says_it(lifecycle, speaker):
    """Whether ``main`` says it before it emits a call that could run code of the program, and nobody else does."""
    main = functions(lifecycle).get("_emit_program_main")
    speaks = "if not self.emit_cpy_main_exitcode:\n    emit_process_alone(self)"
    if main is None or body_text(main).count(speaks) != 1:
        return False
    emitted = set()
    for statement in without_text(main.body):
        if plain(statement) == speaks:
            break
        emitted.update(
            plain(node) for node in ast.walk(statement) if isinstance(node, ast.Call)
            and (plain(node.func).startswith("self._emit") or plain(node.func).startswith("self._open") or plain(node.func).startswith("self.builder"))
        )
    says_it = functions(speaker).get("emit_process_alone")
    return (
        emitted <= BEFORE_MAIN and len(called(lifecycle, "emit_process_alone")) == 1
        and body_text(says_it) == ["if says_threads(host):\n    host.builder.call(host.runtime['pcc_process_alone'], [])"]
    )


def start_says_it(trees):
    """Whether the runtime has one place that starts a thread, and it takes the word back first."""
    tree = trees.get(START[0])
    function = functions(tree).get(START[1]) if tree else None
    names = [
        (name, target.id) for name, other in trees.items() for node in other.body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and plain(node.value.func) == "extern"
        and node.value.args and isinstance(node.value.args[0], ast.Constant) and str(node.value.args[0].value).startswith(SPAWNERS)
        for target in node.targets
    ]
    if function is None or len(names) != 1 or names[0][0] != START[0]:
        return False
    uses = sum(isinstance(node, ast.Name) and node.id == names[0][1] and isinstance(node.ctx, ast.Load) for node in ast.walk(tree))
    return body_text(function)[:3] == [OFF, ZERO, says(-1)] and uses == 1 and len(called(function, names[0][1])) == 1


def literals(node):
    """The names in a tuple of byte strings, or None."""
    if not isinstance(node, ast.Tuple) or not all(isinstance(item, ast.Constant) and isinstance(item.value, bytes) for item in node.elts):
        return None
    return [item.value.decode("ascii").rstrip("\0") for item in node.elts]


def quiet(names):
    return names is not None and all(any(known in name for known in QUIET) for name in names)


def runtime_announces(trees):
    """Whether each library that the runtime opens on macOS is quiet, or opened after the word was taken back."""
    extension = functions(trees[EXTENSION[0]]).get(EXTENSION[1])
    # macOS and iOS, "darwin" and "ios".
    gate = f"if load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105:\n    {OFF}\n    {ZERO}\n    {says(-1)}"
    text = body_text(extension)
    if gate not in text or "init = linked_init" not in text or text.index(gate) > text.index("init = linked_init"):
        return False
    after = text[text.index(gate):]
    if any("dynamic_library_open" in statement for statement in text):
        return False
    calls = [node for statement in after for node in called(ast.parse(statement), OPENS_ONE)]
    if not calls or len(calls) != sum(len(called(tree, OPENS_ONE)) for tree in trees.values()):
        return False
    for name, tree in trees.items():
        opened = [node for node in ast.walk(tree) if is_open(node)]
        # A foreign FILE* still belongs to its originating C library. Only
        # after the PCC-owned stream path has returned may these two bridges
        # ask dyld for the matching host operation.
        lookups = called(tree, LOOKS)
        if lookups:
            if name != "py_capi_misc_runtime.py" or len(lookups) != 2:
                return False
            for function, symbol, direct in (
                ("pcc_capi_file_write", "fwrite", "fwrite_c(data, 1, n, fp)"),
                ("pcc_capi_file_flush", "fflush", "fflush_c(fp)"),
            ):
                statements = body_text(functions(tree).get(function))
                guard = "if _is_pcc_owned_file(fp) != 0:\n    return " + direct
                lookup = f"host_{symbol} = darwin_libsystem_symbol(cstr('{symbol}'))"
                if guard not in statements or lookup not in statements:
                    return False
                if statements.index(guard) >= statements.index(lookup):
                    return False
        if name == EXTENSION[0]:
            if len(opened) != len([node for node in ast.walk(functions(tree)[OPENS_ONE]) if is_open(node)]):
                return False
        elif name == CURL[0]:
            darwin = functions(tree)[CURL[1]].body[1]
            here = [node for item in darwin.body for node in ast.walk(item) if is_open(node)]
            if plain(darwin.test) != "_is_darwin() != 0" or not quiet([node.args[0].args[0].value for node in here]):
                return False
        elif not all(said_before(function.body, is_open) for function in functions(tree).values()):
            return False
    return True


def package_files(package):
    """The package's modules that a program runs, without the runtime and the proof tools."""
    for folder, folders, names in os.walk(package):
        relative = os.path.relpath(folder, package)
        folders[:] = sorted(name for name in folders if name != "__pycache__" and os.path.normpath(os.path.join(relative, name)) not in (
            os.path.join("runtime", "py"), "proof"))
        for name in sorted(names):
            if name.endswith(".py"):
                yield os.path.normpath(os.path.join(relative, name)), os.path.join(folder, name)


def package_is_quiet(package):
    """Whether pcc's own modules declare no function that starts a thread and open the quiet libraries alone.

    ``_ctypes`` is the exception, and it takes the word back before it opens the first one.
    """
    for name, path in package_files(package):
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        if not any(word in text for word in HINTS):
            continue
        tree = ast.parse(text, path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and plain(node.func) in ("extern", "_extern") and node.args and isinstance(node.args[0], ast.Constant):
                if str(node.args[0].value).startswith(SPAWNERS):
                    return False
        if name in NOT_ASKED:
            continue
        if [plain(node) for node in ast.walk(tree) if is_open(node)] != OWN_OPENS.get(name, []):
            return False
        if name == os.path.join("stdlib", "_ctypes.py"):
            body = [plain(statement) for statement in tree.body]
            announce = "if _DARWIN:\n    _foreign_code_may_run()"
            declared = "_foreign_code_may_run = extern('pcc_process_foreign', (), c_void)"
            first = next((index for index, statement in enumerate(body) if "_open_library((" in statement), -1)
            if announce not in body or declared not in body or not body.index(declared) < body.index(announce) < first:
                return False
            continue
        names = [item.asname or item.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module == "_clibrary"
                 for item in node.names if item.name == "open_library"]
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and plain(node.func) in names and not quiet(literals(node.args[0])):
                return False
    return True


def modules_announce(lifecycle, speaker):
    """Whether a module's code starts with the question if it can call foreign code."""
    speaks = "emit_foreign_access(self)"
    places = functions(lifecycle)
    top, main = places.get("_emit_module_top_init"), places.get("_emit_program_main")
    if top is None or main is None or len(called(lifecycle, "emit_foreign_access")) != 2:
        return False
    text = body_text(top)
    runs = "self._emit_stmts(tuple(body))"
    if text.count(speaks) != 1 or runs not in text or text.index(speaks) > text.index(runs):
        return False
    first = [statement for statement in without_text(main.body) if isinstance(statement, ast.If) and plain(statement.test) == "not by_name"
             and plain(statement.body[0]) == speaks]
    says_it = (
        "if says_threads(host) and imports_raw_access(host.ast_module.body) and (not belongs_to_pcc("
        "getattr(host, '_module_source_path', '') or '')):\n    host.builder.call(host.runtime['pcc_process_foreign'], [])"
    )
    return len(first) == 1 and body_text(functions(speaker).get("emit_foreign_access")) == [says_it]


def owner_says_no_more(trees):
    """Whether the two entries write 1 over 0 and -1 over anything, and no other place writes 1 on macOS."""
    entries = functions(trees[OWNER])
    alone, name_of_it = ALONE
    ones = sum(
        isinstance(node, ast.Call) and plain(node) == says(1) for name, tree in trees.items() for node in ast.walk(tree)
    )
    return (
        body_text(functions(trees[alone]).get(name_of_it)) == [f"if load_i32(global_addr('{WORD}'), 0) == 0:\n    {says(1)}\n    {ONE}\n    publish_counts_alone()"]
        and body_text(entries.get("pcc_process_foreign")) == [OFF, ZERO, says(-1)] and ones == 1
        and not any(isinstance(node, ast.Constant) and node.value == name_of_it and name != alone
                    for name, tree in trees.items() for node in ast.walk(tree))
    )


def runtime_files(root):
    """The runtime's files for macOS that name the word, a library to open or a function that starts threads."""
    trees = {}
    for name in sorted(os.listdir(root)):
        if name.endswith(".py") and not name.startswith(ELSEWHERE):
            with open(os.path.join(root, name), encoding="utf-8") as handle:
                text = handle.read()
            if any(word in text for word in (WORD, "pcc_process_alone", LOOKS, *HINTS)):
                trees[name] = ast.parse(text, name)
    return trees


def translate(root=RUNTIME, package=PACKAGE, lifecycle=None, speaker=None):
    trees = runtime_files(root)
    lifecycle = parsed(lifecycle or os.path.join(package, LIFECYCLE))
    speaker = parsed(speaker or os.path.join(package, SPEAKER))
    parts = [HEADER]
    for title, text, value in (
        ("main_says_one_before_all", "A Python program's main writes 1 before it runs any code of the program.", main_says_it(lifecycle, speaker)),
        ("runtime_start_says_more_first", "The runtime's one place that starts a thread has written -1.", start_says_it(trees)),
        ("runtime_announces_foreign_code", "The runtime writes -1 before it runs an extension or opens a library that is not quiet.", runtime_announces(trees)),
        ("own_modules_are_quiet", "pcc's own modules can start no thread but through the runtime, or write -1 first.", package_is_quiet(package)),
        ("modules_announce_foreign_code", "A module of the program that can call foreign code writes -1 before its first statement.", modules_announce(lifecycle, speaker)),
        ("nobody_else_says_one", "1 is written over 0 by that main alone.", owner_says_no_more(trees)),
    ):
        parts.append(f'\n\ndef {title}() -> Bool:\n    """{text}"""\n    return {value}\n')
    return "".join(parts)


HEADER = '''"""Where a program on macOS says how many threads it has.

Written by ``python -m pcc.proof.extract_darwin_threads``. Do not edit: change
the source and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
