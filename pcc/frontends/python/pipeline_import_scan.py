"""Bootstrap-safe textual import discovery helpers."""

from __future__ import annotations

import hashlib

from pcc.frontends.python import source_question as _source_question
from pcc.frontends.python.builtin_function_values import (
    PYTHON_BUILTIN_CLASSES,
    SITE_BUILTIN_CALL_MODULES,
    SITE_BUILTIN_MODULES,
)
from pcc.frontends.python.library_facts import LIBRARY_ENUM_SOURCES
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.program_annotations import (
    program_keeps_enums, program_question, program_reads_annotations, set_program_has_enum, set_program_reads_annotations,
)
from pcc.frontends.python.py_parse import reads_annotations
from pcc.frontends.python.typing_values import (
    COMPILE_TIME_DECORATORS, FINAL_MARK, RUNTIME_BASES, STAR_NAMES, VALUE_MODULES,
)


def _source_class_names(source: str) -> list[str]:
    """The names the ``class`` statements of ``source`` define."""
    names: list[str] = []
    for raw_line in source.splitlines():
        text = raw_line.lstrip()
        if not text.startswith("class "):
            continue
        rest = text[len("class "):].lstrip()
        end = 0
        while end < len(rest) and (rest[end] == "_" or rest[end].isalnum()):
            end += 1
        if end > 0 and rest[:end] not in names:
            names.append(rest[:end])
    return names


def _private_import_spellings(spec: str, class_names: list[str]) -> list[str]:
    """The spellings an imported module ``spec`` has inside the classes of a
    source.

    In a class ``import __m`` imports ``_C__m`` (Language Reference 6.2.1,
    private name mangling). A textual scan does not know which class encloses
    a line, so it offers the spelling for every class; discovery keeps the
    ones that resolve to a module.
    """
    bare = spec.lstrip(".")
    dots = spec[: len(spec) - len(bare)]
    out: list[str] = []
    for class_name in class_names:
        mangled = mangle_private_name(class_name, bare)
        if mangled != bare and dots + mangled not in out:
            out.append(dots + mangled)
    return out

def _header_ends(code: str, depth: int) -> bool:
    """Whether the ``def`` or ``class`` header that ``code`` starts or, at a
    bracket ``depth``, continues ends on this line. Its body can follow."""
    if code.endswith(":") and depth + code.count("(") - code.count(")") <= 0:
        return True
    for character in code:
        if character in "([{":
            depth += 1
        elif character in ")]}":
            depth -= 1
        elif character == ":" and depth <= 0:
            return True
    return False


def _source_module_scope_lines(
    source: str,
    *,
    include_class_bodies: bool = False,
) -> list[tuple[str, bool]]:
    """Classify source lines as module-scope, including control-flow suites.

    Package initialization commonly nests imports under a module-level
    ``try``/``if``/``else``.  Leading whitespace alone cannot distinguish
    those eager imports from lazy imports inside a function or class.  This
    small bootstrap-safe indentation scanner masks function/class suites while
    retaining module-level control-flow suites for closure discovery.
    """
    out: list[tuple[str, bool]] = []
    blocked_indent = -1
    blocked_header_complete = False
    blocked_paren_depth = 0
    for raw_line in source.splitlines():
        stripped = raw_line.strip()
        indent = len(raw_line) - len(raw_line.lstrip())
        if blocked_indent >= 0:
            if not blocked_header_complete:
                code = stripped.split("#", 1)[0].rstrip()
                blocked_header_complete = _header_ends(code, blocked_paren_depth)
                blocked_paren_depth += code.count("(") - code.count(")")
                out.append((raw_line, False))
                continue
            if not stripped or stripped.startswith("#"):
                out.append((raw_line, False))
                continue
            if indent > blocked_indent:
                out.append((raw_line, False))
                continue
            blocked_indent = -1
            blocked_header_complete = False
            blocked_paren_depth = 0

        code = stripped.split("#", 1)[0].rstrip()
        opens_local_scope = code.startswith("def ") or code.startswith("async def ")
        if not include_class_bodies and code.startswith("class "):
            opens_local_scope = True
        if opens_local_scope:
            blocked_indent = indent
            blocked_paren_depth = code.count("(") - code.count(")")
            blocked_header_complete = _header_ends(code, 0)
            out.append((raw_line, False))
            continue
        out.append((raw_line, True))
    return out


def _import_after_header(statement: str) -> str:
    """The import that follows the header of a one-line suite, as in
    ``try: import m``, else ``statement``."""
    colon = statement.find(":")
    while colon >= 0:
        rest = statement[colon + 1:].lstrip()
        if rest.startswith(("import ", "from ")):
            return rest
        colon = statement.find(":", colon + 1)
    return statement


def _shares_its_line(text: str) -> bool:
    """Whether an import statement is not the whole of its line ``text``."""
    if "import" not in text and not text.startswith("from "):
        return False
    if text.endswith("\\") or ";" in text:
        return True
    return ":" in text and not text.startswith(("import ", "from "))


def _source_import_lines(source: str, top_level_only: bool) -> list[tuple[str, bool]]:
    """The lines of a source and whether each runs with the module.

    An import that shares its line, or that a backslash continues, has a line
    of its own here. The rest of such a line is left out.
    """
    if top_level_only:
        lines = _source_module_scope_lines(source)
    else:
        lines = [(line, True) for line in source.splitlines()]
    shared = False
    for line, _with_module in lines:
        if ("import" in line or "\\" in line) and _shares_its_line(line.strip()):
            shared = True
            break
    if not shared:
        return lines
    masked = _source_import_discovery_text(source).splitlines()
    if len(masked) != len(lines):
        return lines
    out: list[tuple[str, bool]] = []
    index = 0
    while index < len(lines):
        line, with_module = lines[index]
        text = masked[index].strip()
        index += 1
        if not _shares_its_line(text):
            out.append((line, with_module))
            continue
        while text.endswith("\\") and index < len(lines):
            text = text[:-1].rstrip() + " " + masked[index].strip()
            index += 1
        for statement in text.split(";"):
            statement = _import_after_header(statement.strip())
            if statement.startswith(("import ", "from ")):
                out.append((statement, with_module))
    return out


# One closure asks about the same source in up to nine passes. What a source
# imports is a function of its text alone, so keep each answer; the callers
# get copies.
_IMPORT_SPECS: dict[tuple[str, str], list[str]] = {}
_IMPORT_FROM_SPECS: dict[tuple[bool, str], list[tuple[str, list[str]]]] = {}
_SCANS_KEPT = 1024


def _iter_source_import_specs(source: str, *, top_level_only: bool) -> list[str]:
    """The modules that ``_scan_import_specs`` finds, scanned once per source."""
    if type(source) is not str:
        return _scan_import_specs(source, top_level_only)
    question = ("imports" if top_level_only else "imports in any scope") + program_question()
    key = (question, source)
    kept = _IMPORT_SPECS.get(key)
    if kept is None:
        if len(_IMPORT_SPECS) >= _SCANS_KEPT:
            _IMPORT_SPECS.clear()
        kept = _source_question.answer(question, source, lambda: _scan_import_specs(source, top_level_only))
        _IMPORT_SPECS[key] = kept
    return list(kept)


def _identifier_end(text: str, start: int) -> int:
    end = start
    while end < len(text) and (text[end] == "_" or text[end].isalnum()):
        end += 1
    return end


def _source_imported_module_names(masked_source: str) -> dict[str, str]:
    """Map each name that an ``import`` statement binds to its module.

    ``import a.b`` binds ``a``. A name bound in any scope counts for the
    whole source, since discovery only looks for candidates.
    """
    bound: dict[str, str] = {}
    for raw_line in masked_source.replace(";", "\n").splitlines():
        line = raw_line.strip()
        if not line.startswith("import "):
            continue
        for item in line[len("import "):].split(","):
            words = item.split()
            if len(words) == 3 and words[1] == "as":
                bound[words[2]] = words[0]
            elif len(words) == 1:
                root = words[0].split(".")[0]
                bound[root] = root
    return bound


def _source_module_attribute_names(masked_source: str) -> list[tuple[str, str]]:
    """The dotted names that a source reads through its imported modules:
    ``np.ma.array`` after ``import numpy as np`` gives ``numpy``, ``ma.array``."""
    names: list[tuple[str, str]] = []
    imported = _source_imported_module_names(masked_source)
    # An import statement names modules, not attributes of a bound one.
    lines: list[str] = []
    for line in masked_source.replace(";", "\n").splitlines():
        words = line.split(None, 1)
        if not words or words[0] not in ("import", "from"):
            lines.append(line)
    masked_source = "\n".join(lines)
    for bound, module in imported.items():
        start = masked_source.find(bound + ".")
        while start >= 0:
            end = start + len(bound)
            before = masked_source[start - 1] if start > 0 else " "
            if not (before.isalnum() or before == "_" or before == "."):
                while end < len(masked_source) and masked_source[end] == ".":
                    stop = _identifier_end(masked_source, end + 1)
                    if stop == end + 1:
                        break
                    end = stop
                name = masked_source[start + len(bound) + 1:end]
                if name and (module, name) not in names:
                    names.append((module, name))
            start = masked_source.find(bound + ".", end)
    return names


def _source_defines_module_getattr(source: str) -> bool:
    """Whether a module has its own ``__getattr__(name)`` (PEP 562).

    A class's method also takes ``self``. The definition can be nested in a
    module-level ``if`` or ``try``.
    """
    start = source.find("def __getattr__(")
    while start >= 0:
        opening = start + len("def __getattr__(")
        closing = source.find(")", opening)
        if closing >= 0 and "," not in source[opening:closing].rstrip().rstrip(","):
            return True
        start = source.find("def __getattr__(", opening)
    return False


def _source_uses_builtin_generic_alias(source: str) -> bool:
    """Whether ``source`` subscripts a builtin generic type (``tuple[...]``).

    Native ``list[int]``, ``tuple[A | B, ...]`` and unions of types are
    built by the owned ``_pcc_type_alias``, which the runtime imports on first
    use (py_builtin_generic_alias); the module must be in the program.
    """
    if _source_uses_type_union(source):
        return True
    if ".__class_getitem__" in source:
        return True
    for name in ("list[", "tuple[", "dict[", "set[", "frozenset[", "type[", "memoryview["):
        start = source.find(name)
        while start >= 0:
            before = source[start - 1] if start > 0 else " "
            if not (before.isalnum() or before == "_" or before == "."):
                return True
            start = source.find(name, start + 1)
    for base in ("(list", "(tuple", "(dict", "(set", "(frozenset"):
        # class Table(dict): Table[int] inherits the member.
        opening = source.find(base)
        while opening >= 0:
            end = opening + len(base)
            words = source[source.rfind("\n", 0, opening) + 1:opening].split()
            if (source[end:end + 1] in (")", ",") and len(words) == 2 and words[0] == "class"
                    and words[1] + "[" in source):
                return True
            opening = source.find(base, end)
    if ")[" not in source and "][" not in source:
        return False
    for line in source.splitlines():
        # class Table(make()[int]): what is subscripted is known at run time.
        if (")[" in line or "][" in line) and line.lstrip().startswith("class "):
            return True
    return False


_UNION_TYPE_NAMES = (
    "None", "int", "str", "float", "bool", "bytes", "list", "dict", "set", "frozenset", "tuple",
    "type", "object", "complex", "bytearray",
)


def _names_type(word: str) -> bool:
    """Whether ``word``, an operand of ``|``, looks like a type: a builtin
    one or a name in CapWords. A constant such as O_CREAT does not."""
    name = word.split(".")[-1]
    if name in _UNION_TYPE_NAMES:
        return True
    return bool(name) and name[0].isupper() and name.isidentifier() and name.upper() != name


def _in_annotation(head: str) -> bool:
    """Whether the text after ``head``, the start of a line, is part of an
    annotation. ``name: `` on a line of its own counts as one; in a dict
    display over several lines it is not."""
    colon = head.rfind(":")
    after = head[colon + 1:]
    if "->" in after:
        return True
    if colon < 0 or "=" in after:
        return False
    before = head[:colon].rstrip()
    start = len(before)
    while start > 0 and (before[start - 1].isalnum() or before[start - 1] in "_."):
        start -= 1
    lead = before[:start].strip()
    if start == len(before) or before[start:] in ("else", "try", "finally", "lambda", "except"):
        return False
    return not lead or (lead[-1] in "(,*" and "{" not in lead)


def _source_uses_type_union(source: str) -> bool:
    """Whether ``source`` evaluates ``A | None`` or another union of types.

    An annotation counts only where something can evaluate it: the module
    names a reader and does not keep the texts.
    """
    if "|" not in source:
        return False
    evaluated = (reads_annotations(source) or program_reads_annotations()) and "import annotations" not in source
    for line in source.splitlines():
        at = line.find("|")
        while at >= 0:
            if not evaluated and _in_annotation(line[:at]):
                at = line.find("|", at + 1)
                continue
            before = line[:at].split()
            after = line[at + 1:].split()
            left = before[-1].split("(")[-1].split("[")[-1] if before else ""
            right = after[0].split(")")[0].split(",")[0].split("]")[0].split(":")[0] if after else ""
            if _names_type(left) or _names_type(right):
                return True
            at = line.find("|", at + 1)
    return False


def _source_uses_typing_runtime(source: str) -> bool:
    """Whether ``source`` uses typing's run-time Generic, Protocol or TypeVar.

    pcc resolves typing imports at compile time; the values of these names
    (a TypeVar object, the Generic base of ``class Box(Generic[T])``) come
    from the owned ``_typing`` module, which the runtime imports on first
    use (py_typing_attr); the module must be in the program.
    """
    if _mentions_typing_name(source, ("Generic", "Protocol", "TypeVar")):
        return True
    return _type_parameter_kinds(source) > 0


def _typing_imports(text: str) -> tuple:
    """(local name -> typing's name, the names of the module itself) that the
    import statements of ``text`` bind."""
    names = {}
    modules = []
    pending = ""
    collecting = False
    for line in text.splitlines():
        stripped = line.strip()
        if collecting:
            pending += stripped
            if ")" not in stripped:
                continue
            collecting = False
        elif stripped.startswith("from typing import"):
            pending = stripped[len("from typing import"):].strip()
            if pending.startswith("(") and ")" not in pending:
                collecting = True
                continue
        else:
            if stripped.startswith("import ") and "typing" in stripped:
                for item in stripped[len("import "):].split(","):
                    words = item.split()
                    if words and words[0] == "typing":
                        modules.append(words[-1])
            continue
        for item in pending.strip("()").split(")")[0].split(";")[0].split(","):
            words = item.split()
            if words and words[0] == "*":
                for name in VALUE_MODULES:
                    if name in STAR_NAMES and name in text:
                        names[name] = name
            elif words:
                names[words[-1]] = words[0]
    return names, modules


def _base_is_typing_name(head: str, names, modules) -> bool:
    """Whether the end of ``head``, the start of a class statement, is inside
    a base such as ``Mapping[str, `` that names a form of typing."""
    start = head.find("(") + 1
    depth = 0
    for index in range(start, len(head)):
        letter = head[index]
        if letter in "[(":
            depth += 1
        elif letter in "])":
            depth -= 1
        elif letter == "," and depth == 0:
            start = index + 1
    root = head[start:].split("[")[0].strip()
    if "[" in head[start:] and names.get(root, root.split(".")[-1]) in ("Generic", "Protocol"):
        return False
    return not root or root in names or root.split(".")[0] in modules


def _replaces_stub(lines, at: int) -> bool:
    """Whether a later def of its block replaces the one that the decorator
    in line ``at`` belongs to (method_decorators.drop_superseded_overloads)."""
    depth = len(lines[at]) - len(lines[at].lstrip())
    name = ""
    for line in lines[at + 1:]:
        code = line.strip()
        if not code:
            continue
        if len(line) - len(line.lstrip()) < depth:
            return False
        if len(line) - len(line.lstrip()) > depth:
            continue
        head = code[len("async "):].lstrip() if code.startswith("async ") else code
        if head.startswith("def "):
            defined = _leading_name(head[len("def "):].lstrip())
            if name == defined:
                return True
            name = name or defined
    return False


def typing_decorator_modules(source: str) -> list[str]:
    """The owned module of ``overload`` and ``final`` when ``source`` applies
    one of them at run time (typing_values.py): ``@overload`` on a def that no
    later one replaces, ``@final`` in a module that names ``__final__``. Only
    the source with its literals and all its statements tells."""
    marks_final = FINAL_MARK in source
    if "typing" not in source or not marks_final and "overload" not in source:
        return []
    text = _source_import_discovery_text(source)
    names, modules = _typing_imports(text)
    applied = {}
    for name in COMPILE_TIME_DECORATORS:
        for local in names:
            if names[local] == name:
                applied[local] = name
        for module in modules:
            applied[module + "." + name] = name
    lines = text.splitlines()
    for at, line in enumerate(lines):
        line = line.strip()
        name = applied.get(line[1:].strip()) if line[:1] == "@" else None
        if name == "final" and marks_final or name == "overload" and not _replaces_stub(lines, at):
            return [VALUE_MODULES[name]]
    return []


def _source_typing_value_modules(source: str) -> list[str]:
    """The owned modules that hold the names of typing ``source`` evaluates
    (typing_values.py): each one outside an annotation. It includes every
    use that the rewrite of the syntax tree finds, and may include more."""
    if "typing" not in source:
        return []
    text = _source_import_discovery_text(source)
    names, modules = _typing_imports(text)
    spellings = []
    for local in names:
        if names[local] in VALUE_MODULES:
            spellings.append((local, names[local]))
    for module in modules:
        for name in VALUE_MODULES:
            if module + "." + name in text:
                spellings.append((module + "." + name, name))
    found = []
    if modules and "getattr(" in source:
        for name in VALUE_MODULES:
            if VALUE_MODULES[name] not in found and _reads_member(source, modules, name):
                found.append(VALUE_MODULES[name])
    if not spellings:
        return found
    evaluated = (reads_annotations(source) or program_reads_annotations()) and "import annotations" not in source
    importing = False
    for line in text.splitlines():
        stripped = line.strip()
        if importing or stripped.startswith("from typing import"):
            importing = "(" in stripped and ")" not in stripped or importing and ")" not in stripped
            continue
        for spelling, name in spellings:
            owner = VALUE_MODULES[name]
            if owner in found:
                continue
            at = line.find(spelling)
            while at >= 0:
                if _evaluates_typing_name(line, at, spelling, name, names, modules, evaluated):
                    found.append(owner)
                    break
                at = line.find(spelling, at + 1)
    if "__all__" in source:
        for local in names:
            if names[local] in VALUE_MODULES and VALUE_MODULES[names[local]] not in found and ('"' + local + '"' in source or "'" + local + "'" in source):
                found.append(VALUE_MODULES[names[local]])
    return found


def typing_namespace_modules(source: str) -> list[str]:
    """``_pcc_typing_names`` if ``source`` puts its imports of typing into its
    namespace (typing_namespace.py). That the module belongs to pcc's library,
    which never does, is not known here."""
    if "typing" not in source or not (program_reads_annotations() or (
            "import annotations" in source and reads_annotations(source))):
        return []
    names, modules = _typing_imports(_source_import_discovery_text(source))
    return ["_pcc_typing_names"] if names or modules else []


def _source_reads_typing_module(source: str) -> bool:
    """Whether ``source`` uses the module typing as a value, or a name of it
    that typing_values.py leaves to the module: ``getattr(typing, name)``,
    ``typing.__all__``."""
    if "typing" not in source:
        return False
    text = _source_import_discovery_text(source)
    modules = _typing_imports(text)[1]
    if not modules:
        return False
    literals = source.splitlines()
    for number, line in enumerate(text.splitlines()):
        if line.strip().startswith(("import ", "from ", "del ")):
            continue
        for module in modules:
            at = line.find(module)
            while at >= 0:
                end = at + len(module)
                rest = line[end:].lstrip()
                if (at > 0 and (line[at - 1].isalnum() or line[at - 1] in "_.")
                        or rest[:1] == "=" and rest[:2] != "=="
                        or line[end:end + 1].isalnum() or line[end:end + 1] == "_"):
                    pass
                elif rest[:1] == ".":
                    member = _leading_name(rest[1:].lstrip())
                    if member not in STAR_NAMES and member not in VALUE_MODULES:
                        return True
                elif not line[:at].endswith("getattr(") or not _names_literal(literals[number][end:]):
                    return True
                at = line.find(module, end)
    return False


def _leading_name(text: str) -> str:
    end = 0
    while end < len(text) and (text[end].isalnum() or text[end] == "_"):
        end += 1
    return text[:end]


def _names_literal(rest: str) -> bool:
    """Whether ``rest``, what follows ``getattr(typing``, is ``, "Any")`` or
    the like, which _reads_member finds."""
    rest = rest.lstrip(", ")
    return (rest[:1] in ("'", '"') and _leading_name(rest[1:]) in VALUE_MODULES
            and rest[len(_leading_name(rest[1:])) + 2:].lstrip()[:1] == ")")


def _reads_member(source: str, modules, name: str) -> bool:
    """Whether ``source`` holds ``getattr(typing, "name")``."""
    for module in modules:
        read = "getattr(" + module + ", "
        if read + '"' + name + '"' in source or read + "'" + name + "'" in source:
            return True
    return False


def _evaluates_typing_name(line, at, spelling, name, names, modules, evaluated) -> bool:
    head = line[:at]
    rest = line[at + len(spelling):at + len(spelling) + 1]
    if head and (head[-1].isalnum() or head[-1] in "_.") or rest and (rest.isalnum() or rest == "_"):
        return False
    before = head.strip()
    if before == "@" and name in COMPILE_TIME_DECORATORS:
        return False
    if name == "cast" and rest == "(":
        # A simple projection does not need the runtime function. Strings
        # are blank in this scan. Keep the binder for unpacking, keywords,
        # uncertain arity and calls spanning lines.
        args, close, _suffix = line[at + len(spelling) + 1:].partition(")")
        hint, comma, value = args.partition(",")
        if close and comma and value.strip().isidentifier() and (not hint.strip() or hint.strip().isidentifier()):
            return False
    if before.startswith("class ") and "(" in before and name != "TypedDict" and name not in RUNTIME_BASES:
        return not _base_is_typing_name(head, names, modules)
    return evaluated or not _in_annotation(head)


def _type_parameter_kinds(source: str) -> int:
    """Bits: 1 when a line starts like ``type A =``, ``def f[T]`` or
    ``class C[T]``, 2 when such a list has a ``*Ts`` or ``**P``, 4 when one is
    of a type alias, whose subscript makes a types.GenericAlias.

    A string that holds such a line counts too; the module is then included
    without a use."""
    found = 0
    for word in ("type ", "def ", "class "):
        start = source.find(word)
        while start >= 0:
            index = start - 1
            while index >= 0 and source[index] in " \t":
                index = index - 1
            if index < 0 or source[index] in "\n;:" or word == "def " and source[start - 6:start] == "async ":
                end = start + len(word)
                while end < len(source) and source[end] == " ":
                    end = end + 1
                name = end
                while end < len(source) and (source[end].isalnum() or source[end] == "_"):
                    end = end + 1
                if end > name:
                    if word == "type ":
                        while end < len(source) and source[end] == " ":
                            end = end + 1
                        if source[end:end + 1] == "=" and source[end:end + 2] != "==":
                            found |= 1
                    if source[end:end + 1] == "[":
                        found |= 5 if word == "type " else 1
                        if _has_starred_parameter(source, end + 1):
                            found |= 2
            start = source.find(word, start + 1)
    return found


def _has_starred_parameter(source: str, at: int) -> bool:
    """Whether an item of the list that starts at ``at`` starts with ``*``."""
    depth = 1
    first = True
    while at < len(source) and depth > 0:
        letter = source[at]
        if letter == "*" and depth == 1 and first:
            return True
        if letter in "[(":
            depth += 1
        elif letter in "])":
            depth -= 1
        if letter == ",":
            first = True
        elif letter not in " \t\r\n\\":
            first = False
        at += 1
    return False


def _mentions_typing_name(source: str, names: tuple[str, ...]) -> bool:
    if "typing" not in source:
        return False
    for name in names:
        start = source.find(name)
        while start >= 0:
            before = source[start - 1] if start > 0 else " "
            end = start + len(name)
            after = source[end] if end < len(source) else " "
            if (not (before.isalnum() or before == "_")
                    and not (after.isalnum() or after == "_")):
                return True
            start = source.find(name, start + 1)
    return False


def _source_calls_sys_audit(source: str) -> bool:
    """Whether ``source`` calls ``sys.audit`` or ``sys.addaudithook``.

    Such a call runs the function of that name in the owned ``_pcc_audit``
    module (native_system), which must then be in the program. Any receiver
    counts, so ``import sys as s; s.audit(...)`` does too.
    """
    return ".audit(" in source or ".addaudithook(" in source


def _source_uses_vthread_scope(source: str) -> bool:
    """Whether ``source`` imports ``pcc.virtual_thread`` and names ``scope``.

    ``with vt.scope()`` is lowered to the owned ``_pcc_vthread_scope`` module
    (vthread_scope_lowering), which must then be in the program.
    """
    if "virtual_thread" not in source or "scope" not in source:
        return False
    through_module = ".scope(" in source
    for raw_line in source.splitlines():
        line = raw_line.strip()
        if line.startswith("from pcc.virtual_thread import"):
            return True
        if through_module and (
                line.startswith("import ") and "pcc.virtual_thread" in line
                or line.startswith("from pcc import")):
            return True
    return False


def _source_uses_vthread_loop(source: str) -> bool:
    """Whether ``source`` imports ``pcc.virtual_thread`` and may name
    ``event_loop`` of it or wait for ``asyncio.run_coroutine_threadsafe``.

    vthread_loop_lowering turns both into calls of the owned
    ``_pcc_vthread_loop`` module, which must then be in the program.
    """
    if "virtual_thread" not in source:
        return False
    if "event_loop" not in source and "run_coroutine_threadsafe" not in source:
        return False
    for raw_line in source.splitlines():
        line = raw_line.strip()
        if (line.startswith("from pcc.virtual_thread import")
                or line.startswith("import ") and "pcc.virtual_thread" in line
                or line.startswith("from pcc import")):
            return True
    return False


_EVALUATOR_BUILTINS = ("compile", "eval", "exec")


def _lifts_without_enum(source: str) -> bool:
    from pcc.frontends.python.enum_class_bodies import imports_enum
    from pcc.frontends.python.py_lift import parse_and_lift
    # The answer is kept for the text. _scan_import_specs adds what the
    # program changes.
    outer, has_enum = set_program_reads_annotations(False), set_program_has_enum(False)
    try:
        return not imports_enum(parse_and_lift(source, "<enum-import-scan>", "<scan>").body)
    except Exception:
        # Compiling the source reports why it does not lift.
        return False
    finally:
        set_program_reads_annotations(outer)
        set_program_has_enum(has_enum)


def _is_library_enum_source(source: str) -> bool:
    return hashlib.sha256(source.encode("utf-8", "surrogatepass")).hexdigest() in LIBRARY_ENUM_SOURCES


def keep_library_enums(source: str, scanned: str) -> None:
    """Let the enums of ``scanned``, what the search for imports reads of a
    library module's ``source``, stay classes of ``enum`` as those of the
    module do."""
    if scanned is not source and "enum" in scanned and _is_library_enum_source(source):
        _LIBRARY_ENUM_TEXTS[scanned] = True


def _source_expands_every_enum(source: str) -> bool:
    """Whether ``source`` imports ``enum`` only for enums of literals.

    intenum_classes makes their members in the module itself and drops the
    import, so the ``enum`` module need not be in the program. ``source`` must
    be the original text: a masked string is no literal.
    """
    if "enum" not in source or "class " not in source:
        return False
    imported = False
    for line in source.splitlines():
        if "enum" in line and ("from enum " in line or "import " in line
                               and "enum" in line.replace(",", " ").replace(";", " ").split()):
            imported = True
            break
    if not imported:
        return False
    known = _ENUM_EXPANSION_CACHE.get(source)
    if known is not None:
        return known
    # A library module's enums stay classes of enum in every program
    # (intenum_classes). Only the text is known here.
    known = (source not in _LIBRARY_ENUM_TEXTS and not _is_library_enum_source(source)
             and _source_question.answer("enums expand", source, lambda: _lifts_without_enum(source)))
    if len(_ENUM_EXPANSION_CACHE) >= _SCAN_CACHE_MAX_ENTRIES:
        _ENUM_EXPANSION_CACHE.clear()
    _ENUM_EXPANSION_CACHE[source] = known
    return known


def _source_yields(source: str) -> bool:
    """Whether ``source`` has a ``yield`` that no other word precedes on its
    line: ``yield`` begins a statement or follows ``=``, ``(`` or ``:``."""
    start = source.find("yield")
    while start >= 0:
        before = source[:start].rpartition("\n")[2].rstrip(" \t") if start > 0 else ""
        attached = before and (source[start - 1].isalnum() or source[start - 1] == "_")
        if not attached and not (before and (before[-1].isalnum() or before[-1] == "_")):
            return True
        start = source.find("yield", start + 5)
    return False


def _source_uses_async_generators(source: str) -> bool:
    """Whether ``source`` may hold an async generator, or names ``aiter`` or
    ``anext``. The owned ``_pcc_async`` module implements them all.

    Async generators are ``async def`` functions that yield, and generator
    expressions with an ``async for`` clause or an ``await``.
    """
    if _source_names_builtin(source, ("aiter", "anext")):
        return True
    if "async" not in source:
        return False
    defines = False
    awaits = False
    loops = False
    for line in source.splitlines():
        code = line.strip()
        if code.startswith("async def "):
            defines = True
        elif code.startswith("async for ") and code.split("#", 1)[0].rstrip().endswith(":"):
            continue
        elif "async for " in code and not code.startswith("#"):
            return True
        if "await" in code:
            awaits = True
        if code.startswith("for "):
            if not code.split("#", 1)[0].rstrip().endswith(":"):
                loops = True
        elif " for " in code:
            loops = True
    if not defines:
        return False
    return (awaits and loops) or _source_yields(source)


def _without_enum_imports(masked: str) -> str:
    """``masked`` with each import of ``enum`` on lines of its own blanked. One
    that shares its line with another statement stays: the program then has a
    module it does not run."""
    out: list[str] = []
    within = False
    for line in masked.splitlines():
        code = line.strip()
        words = code.split()
        if within:
            within = ")" not in code
            line = ""
        elif ";" not in code and code.startswith("from ") and words[1:3] == ["enum", "import"]:
            within = "(" in code and ")" not in code
            line = ""
        elif ";" not in code and code.startswith("import ") and "enum" in code:
            kept = [item for item in code[7:].split(",") if item.split()[:1] != ["enum"]]
            indent = line[:len(line) - len(line.lstrip())]
            line = indent + "import " + ",".join(kept) if kept else ""
        out.append(line)
        out.append("\n")
    return "".join(out)


def _function_declaration_name(source, start, end):
    """Only the identifier in a def header, never defaults or annotations."""
    if end >= len(source) or source[end] not in "( \t[":
        return False
    cursor = start
    while cursor and source[cursor - 1] in " \t":
        cursor -= 1
    return (cursor != start and cursor >= 3 and source[cursor - 3:cursor] == "def"
            and (cursor == 3 or source[cursor - 4] in " \t\n\r\f"))


def _source_uses_except_star(source: str) -> bool:
    """Whether ``source`` may hold an ``except*`` clause, whose expansion
    imports the owned ``_pcc_exception_groups`` module."""
    start = source.find("except")
    while start >= 0:
        end = start + len("except")
        while end < len(source) and source[end] in " \t":
            end += 1
        if end < len(source) and source[end] == "*":
            return True
        start = source.find("except", end)
    return False


def _source_uses_template_strings(source: str) -> bool:
    """Whether ``source`` may hold a ``t"..."`` literal, whose object the
    owned ``_templatelib`` makes."""
    if not _holds_template_prefix(source, True):
        return False
    # The masked text has a blank where the literal was, after its prefix.
    masked = _source_import_discovery_text(source).splitlines()
    for number, line in enumerate(source.splitlines()):
        if _holds_template_prefix(line, True) and _holds_template_prefix(masked[number], False):
            return True
    return False


def _holds_template_prefix(text: str, quoted: bool) -> bool:
    """Whether a template string's prefix stands before a quote, or before
    the blank of the masked text."""
    for prefix in ("t", "T", "tr", "tR", "Tr", "TR"):
        for after in ('"', "'") if quoted else (" ",):
            start = text.find(prefix + after)
            while start >= 0:
                before = start
                if len(prefix) == 1 and before > 0 and text[before - 1] in "rR":
                    before -= 1
                # After a quote, a backslash or an option's dash it is text.
                if before == 0 or not (text[before - 1].isalnum() or text[before - 1] in "_\"'\\-"):
                    return True
                start = text.find(prefix + after, start + 1)
    return False


def _renamed_import(source: str, start: int, end: int) -> bool:
    """Whether the name is imported from a module under another name, as in
    ``from re import compile as re_compile``."""
    if source[end : end + 4] != " as ":
        return False
    line = source[source.rfind("\n", 0, start) + 1 : start].strip()
    return line.startswith("from ") and " import" in line and not line.startswith("from builtins ")


def _source_names_builtin(source: str, names: tuple[str, ...]) -> bool:
    """Whether ``source`` names one of the builtins ``names``.

    The module's injected wrapper imports the owned module behind such a
    builtin when the name is read, so the module must be in the program.
    ``builtins.eval`` counts, ``sys.exit`` and other attributes do not, nor
    does a name that an assignment binds or a call has as a keyword, nor one
    in a line that is a comment.
    """
    for name in names:
        start = source.find(name)
        while start >= 0:
            before = source[start - 1] if start > 0 else " "
            if start >= 9 and source[start - 9 : start] == "builtins.":
                before = " "
            end = start + len(name)
            after = source[end] if end < len(source) else " "
            if (not (before.isalnum() or before == "_" or before == ".")
                    and not (after.isalnum() or after == "_")):
                if (type(source) is str and name in _EVALUATOR_BUILTINS
                        and (_function_declaration_name(source, start, end)
                             or _renamed_import(source, start, end))):
                    start = source.find(name, end)
                    continue
                while after == " ":
                    end += 1
                    after = source[end] if end < len(source) else ""
                if ((after != "=" or source[end + 1 : end + 2] == "=")
                        and not source[source.rfind("\n", 0, start) + 1 : start].lstrip().startswith("#")):
                    return True
            start = source.find(name, start + 1)
    return False


def _source_may_call_builtin(source: str, name: str) -> bool:
    """Whether code of ``source``, not a string or a comment, calls the builtin
    ``name``, or reads it where no parameter or variable of that name shows.
    A module that defines or imports the name has its own."""
    code = _source_import_discovery_text(source)
    called = read = bound = False
    end = 0
    start = code.find(name)
    while start >= 0:
        end = start + len(name)
        before = code[start - 1] if start > 0 else " "
        after = code[end] if end < len(code) else " "
        if (before.isalnum() or after.isalnum() or before == "_" or after == "_"
                or before == "." and code[max(start - 9, 0):start] != "builtins."):
            start = code.find(name, end)
            continue
        while end < len(code) and code[end] in " \t":
            end += 1
        following = code[end : end + 2]
        head = code[code.rfind("\n", 0, start) + 1 : start].lstrip()
        if head in ("def ", "class ", "async def ") or head.startswith(("import ", "from ")):
            return False
        if following.startswith("("):
            called = True
        elif (following.startswith(":") or following.startswith("=") and following != "=="
                or head.startswith(("def ", "async def ", "for ")) or "lambda" in head):
            bound = True
        else:
            read = True
        start = code.find(name, end)
    return called or read and not bound


def _formatted_source_needs_evaluator(source):
    """Read the literal scan that produced the mask. Keep a conservative
    fallback if a caller replaced that scan or the cache was evicted."""
    if type(source) is not str:
        return False
    active = _FORMATTED_EVALUATOR_CACHE.get(source)
    if active is not None:
        return active
    return "{" in source and _source_names_builtin(source, _EVALUATOR_BUILTINS)


def _scan_import_specs(source: str, top_level_only: bool) -> list[str]:
    """Return module names from simple ``import mod[, other]`` lines,
    ``_pcc_type_alias`` for a module that builds builtin generic aliases,
    ``_typing`` for one that uses typing's run-time classes,
    the modules of the other names of typing that it evaluates,
    ``_pcc_typing_names`` for one whose namespace gets these names,
    ``_pcc_audit`` for one that calls ``sys.audit`` or ``sys.addaudithook``,
    ``_pcc_vthread_scope`` for one that uses ``pcc.virtual_thread.scope``,
    ``_pcc_vthread_loop`` for one that uses ``pcc.virtual_thread.event_loop``,
    the module of each builtin that site adds, such as ``exit``, and ``pydoc``
    for one that may call ``help``,
    ``pdb`` for one that calls ``breakpoint``,
    the module of each builtin class written in Python it names,
    ``_pcc_exception_groups`` for one that may hold an ``except*`` clause,
    ``_templatelib`` for one that may hold a template string,
    ``_pcc_async`` for one that may hold an async generator, ``enum`` for one
    whose enums the program's readers of annotations see, and
    ``_pcc_eval`` for one that names ``compile``, ``eval`` or ``exec`` or calls a
    loader's ``exec_module``."""
    out: list[str] = []
    type_parameters = _type_parameter_kinds(source)
    if type_parameters & 4 or "TypeAliasType" in source or _source_uses_builtin_generic_alias(source):
        out.append("_pcc_type_alias")
    if _source_uses_typing_runtime(source):
        out.append("_typing")
    if type_parameters & 2:
        out.append("_typing_params")
    out.extend(_source_typing_value_modules(source))
    out.extend(typing_decorator_modules(source))
    out.extend(typing_namespace_modules(source))
    # Dependency discovery precedes class lifting. Include the owned factory
    # even if the source only imports NamedTuple (possibly under an alias).
    if "NamedTuple" in source and "class" in source and _mentions_typing_name(source, ("NamedTuple",)):
        out.append("collections")
    if _source_calls_sys_audit(source):
        out.append("_pcc_audit")
    if _source_uses_vthread_scope(source):
        out.append("_pcc_vthread_scope")
    if _source_uses_vthread_loop(source):
        out.append("_pcc_vthread_loop")
    for name in SITE_BUILTIN_MODULES:
        if SITE_BUILTIN_MODULES[name] not in out and _source_names_builtin(source, (name,)):
            out.append(SITE_BUILTIN_MODULES[name])
    for name in SITE_BUILTIN_CALL_MODULES:
        if (SITE_BUILTIN_CALL_MODULES[name] not in out and _source_names_builtin(source, (name,))
                and _source_may_call_builtin(source, name)):
            out.append(SITE_BUILTIN_CALL_MODULES[name])
    if _source_names_builtin(source, ("breakpoint",)):
        out.append("_pcc_breakpoint")
        out.append("pdb")
    for name in sorted(PYTHON_BUILTIN_CLASSES):
        if _source_names_builtin(source, (name,)):
            out.append(PYTHON_BUILTIN_CLASSES[name])
    if _source_uses_except_star(source):
        out.append("_pcc_exception_groups")
    if _source_uses_template_strings(source):
        # The second is for a copy or a pickle of a template.
        out.extend(("_templatelib", "string.templatelib"))
    if _source_uses_async_generators(source):
        out.append("_pcc_async")
    if _source_names_builtin(source, _EVALUATOR_BUILTINS) or ".exec_module(" in source:
        # A loader's exec_module runs its source file with the same module.
        out.append("_pcc_eval")
    if program_keeps_enums() and _source_expands_every_enum(source):
        # intenum_classes leaves the enums of such a program alone.
        out.append("enum")
    lines = _source_import_lines(source, top_level_only)
    for raw_line, at_module_scope in lines:
        if top_level_only and not at_module_scope:
            continue
        stripped = raw_line.strip()
        if not stripped.startswith("import "):
            continue
        rest = stripped[len("import ") :]
        if "#" in rest:
            rest = rest.split("#", 1)[0].strip()
        for item in rest.split(","):
            item = item.strip()
            if not item:
                continue
            if " as " in item:
                item = item.split(" as ", 1)[0].strip()
            if item:
                out.append(item)
    class_names = None
    for item in tuple(out):
        if not item.startswith("__"):
            continue
        if class_names is None:
            class_names = _source_class_names(source)
        for spelling in _private_import_spellings(item, class_names):
            if spelling not in out:
                out.append(spelling)
    return out


def _literal_import_call_lines(source, markers, *, top_level_only):
    """Retain raw argument suffixes only for calls outside literals/comments."""
    scope_lines = _source_module_scope_lines(_source_import_discovery_text(source))
    out = []
    continued_quote = ""
    # The native indexed zip lowering must see already-evaluated iterables:
    # splitting the source inside its subscript would repeat the whole scan
    # for every row. As in Python zip(), evaluate the input once.
    raw_lines = source.splitlines()
    for raw_line, (_masked_line, at_module_scope) in zip(raw_lines, scope_lines):
        remaining = raw_line
        calls = []
        if continued_quote:
            found, remaining = _source_after_unescaped_delimiter(remaining, continued_quote)
            if not found:
                out.append((raw_line, False, calls))
                continue
            continued_quote = ""
        while remaining:
            selected = ""
            position = -1
            for candidate in ["#", "'", '\"'] + markers:
                candidate_position = remaining.find(candidate)
                if candidate_position >= 0 and (position < 0 or candidate_position < position):
                    selected = candidate
                    position = candidate_position
            if position < 0 or selected == "#":
                break
            remaining = remaining[position:]
            if selected in markers:
                remaining = remaining[len(selected):]
                if not top_level_only or at_module_scope:
                    calls.append(remaining)
                continue
            delimiter = selected * 3 if remaining.startswith(selected * 3) else selected
            found, remaining = _source_after_unescaped_delimiter(remaining[len(delimiter):], delimiter)
            if not found:
                continued_quote = delimiter
                break
        out.append((raw_line, not top_level_only or at_module_scope, calls))
    del raw_lines
    if "importlib." in source:
        # Reuse the production parser's replacement-field split. F-string
        # literal text is data; only its actual expressions execute calls.
        from pcc.frontends.python.py_lex import Lexer, TK_STRING
        from pcc.frontends.python.py_parse import Parser
        parser = Parser("", filename="<import-discovery>")
        for token in Lexer(source, filename="<import-discovery>").tokenize():
            if token.kind != TK_STRING or not parser._string_is_f(token.text):
                continue
            if top_level_only and not scope_lines[token.line - 1][1]:
                continue
            for text, is_expression in parser._fstring_source_parts(token.text, token.line):
                if is_expression:
                    expression = parser._split_fstring_expr_parts(text).expr
                    out.extend(_literal_import_call_lines(
                        expression, markers, top_level_only=False,
                    ))
    return out


def _literal_import_name(rest):
    rest = rest.strip()
    quote = rest[:1]
    if quote not in ("'", '\"'):
        return ""
    rest = rest[1:]
    if quote not in rest:
        return ""
    name = rest.split(quote, 1)[0]
    return name if name and not name.startswith(".") else ""


def _iter_source_importlib_literal_specs(
    source: str,
    *,
    top_level_only: bool,
) -> list[str]:
    """Retain canonical literal imports from real source calls only."""
    # Every supported call marker (including f-string expressions) needs this
    # literal prefix. Preserve custom string/truth callbacks on the old path.
    marker = "importlib.import_module("
    if type(source) is str and type(top_level_only) is bool:
        if "from importlib import" in source:
            marker = "import_module("
        elif "importlib." not in source:
            return []
    out: list[str] = []
    for _line, _active, calls in _literal_import_call_lines(
        source, [marker], top_level_only=top_level_only,
    ):
        for rest in calls:
            name = _literal_import_name(rest)
            if name:
                out.append(name)
    return out


def _iter_source_importlib_resource_literal_specs(
    source: str,
    *,
    top_level_only: bool,
) -> list[str]:
    """Retain canonical resource anchors, including multiline first arguments."""
    # Every supported call marker (including f-string expressions) needs this
    # literal prefix. Preserve custom string/truth callbacks on the old path.
    if type(source) is str and type(top_level_only) is bool and "importlib." not in source:
        return []
    api_names = (
        "files", "contents", "is_resource", "open_binary", "open_text",
        "path", "read_binary", "read_text",
    )
    markers = ["importlib.resources." + name + "(" for name in api_names]
    out: list[str] = []
    pending_first_argument = False
    for raw_line, active, calls in _literal_import_call_lines(
        source, markers, top_level_only=top_level_only,
    ):
        if not active:
            continue
        if pending_first_argument:
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            pending_first_argument = False
            name = _literal_import_name(stripped)
            if name:
                out.append(name)
        for rest in calls:
            stripped = rest.strip()
            if not stripped or stripped.startswith("#"):
                pending_first_argument = True
                continue
            name = _literal_import_name(rest)
            if name:
                out.append(name)
    return out


def _append_source_import_from_spec(specs, stmt: str) -> None:
    stmt = stmt.strip()
    if not stmt.startswith("from "):
        return
    rest = stmt[5:]
    split_token = " import "
    split_idx = rest.find(split_token)
    if split_idx < 0:
        return
    module_spec = rest[:split_idx].strip()
    names_spec = rest[split_idx + len(split_token) :].strip()
    if not module_spec:
        return
    if "#" in names_spec:
        names_spec = names_spec.split("#", 1)[0].strip()
    if names_spec.startswith("(") and names_spec.endswith(")"):
        names_spec = names_spec[1:-1].strip()
    imported_names = []
    saw_star = False
    for raw_name in names_spec.split(","):
        raw_name = raw_name.strip()
        if not raw_name:
            continue
        if raw_name == "*":
            # ``from pkg import *`` — record the MODULE so it is discovered and
            # compiled natively (the star binding itself is handled by the
            # AST-based import lowering, which already binds all public exports
            # of a native sibling).  Without recording the spec, a ``*``-only
            # import produced no discovery entry, the module was never compiled,
            # and the import fell through to ``py_cpy_import`` (no-libpython gate
            # tripped).  No imported NAME is recorded, so the submodule-candidate
            # loops below add nothing spurious.  See investigation
            # docs/investigations/python-star-import-no-libpython.md
            saw_star = True
            continue
        if " as " in raw_name:
            raw_name = raw_name.split(" as ", 1)[0].strip()
        imported_names.append(raw_name)
    if imported_names or saw_star:
        specs.append((module_spec, imported_names))


def _iter_source_import_from_specs(
    source: str, *, top_level_only: bool
) -> list[tuple[str, list[str]]]:
    """What ``_scan_import_from_specs`` finds, scanned once per source."""
    if type(source) is not str:
        return _scan_import_from_specs(source, top_level_only)
    key = (bool(top_level_only), source)
    kept = _IMPORT_FROM_SPECS.get(key)
    if kept is None:
        if len(_IMPORT_FROM_SPECS) >= _SCANS_KEPT:
            _IMPORT_FROM_SPECS.clear()
        kept = _source_question.answer(
            "names imported" if top_level_only else "names imported in any scope", source,
            lambda: _scan_import_from_specs(source, top_level_only),
        )
        _IMPORT_FROM_SPECS[key] = kept
    return [(module_spec, list(names)) for module_spec, names in kept]


def _scan_import_from_specs(source: str, top_level_only: bool) -> list[tuple[str, list[str]]]:
    """Return ``[(module_spec, [imported_name...]), ...]`` from source text.

    Keep this intentionally narrow: package-closure discovery only needs
    textual ``from ... import ...`` statements, not full Python AST
    fidelity. Avoiding CPython AST objects here keeps the compiled
    bootstrap path away from fragile runtime attribute walks.
    """
    specs: list[tuple[str, list[str]]] = []
    pending = ""
    pending_active = False
    paren_depth = 0

    lines = _source_import_lines(source, top_level_only)
    for raw_line, at_module_scope in lines:
        stripped = raw_line.strip()
        if not pending_active:
            if not stripped:
                continue
            if top_level_only and not at_module_scope:
                continue
            if not stripped.startswith("from "):
                continue
            pending = stripped
            pending_active = True
            paren_depth = stripped.count("(") - stripped.count(")")
            if paren_depth <= 0 and not stripped.endswith("\\"):
                _append_source_import_from_spec(specs, pending)
                pending = ""
                pending_active = False
        else:
            if "#" in stripped:
                stripped = stripped.split("#", 1)[0].rstrip()
            pending = pending + " " + stripped
            paren_depth += stripped.count("(") - stripped.count(")")
            if paren_depth <= 0 and not stripped.endswith("\\"):
                _append_source_import_from_spec(specs, pending)
                pending = ""
                pending_active = False

    if pending_active:
        _append_source_import_from_spec(specs, pending)
    class_names = None
    for module_spec, imported_names in tuple(specs):
        private = module_spec.lstrip(".").startswith("__")
        for imported_name in imported_names:
            if imported_name.startswith("__"):
                private = True
        if not private:
            continue
        if class_names is None:
            class_names = _source_class_names(source)
        # A class mangles the module and the imported names with one owner.
        for class_name in class_names:
            bare = module_spec.lstrip(".")
            spelling = module_spec[: len(module_spec) - len(bare)] + mangle_private_name(class_name, bare)
            names: list[str] = []
            for imported_name in imported_names:
                names.append(mangle_private_name(class_name, imported_name))
            if spelling != module_spec or names != imported_names:
                specs.append((spelling, names))
    return specs


def _without_attribute_error_handler_imports(source: str) -> str:
    """Leave strict package fallback imports for runtime diagnostics.

    Compatibility shims commonly try a modern attribute and import a legacy
    module only from ``except AttributeError``. Pulling that legacy module into
    the closed-world source set makes an unreachable Python-2 fallback part of
    the no-libpython claim. The import statement remains in compiled code; if
    the primary path really is unavailable it raises the normal strict import
    diagnostic instead of silently disappearing.
    """
    if type(source) is str and "except AttributeError" not in source:
        # Without the literal prefix no handler can match. Preserve the
        # original split/join result (including line endings and one-line
        # identity), but do not strip every line or build a second list.
        return "".join(source.splitlines(keepends=True))
    out: list[str] = []
    handler_indent = -1
    for raw_line in source.splitlines(keepends=True):
        stripped = raw_line.strip()
        indent = len(raw_line) - len(raw_line.lstrip())
        if handler_indent >= 0 and stripped and indent <= handler_indent:
            handler_indent = -1
        if stripped.startswith("except AttributeError") and stripped.endswith(":"):
            handler_indent = indent
            out.append(raw_line)
            continue
        if (
            handler_indent >= 0
            and indent > handler_indent
            and (stripped.startswith("import ") or stripped.startswith("from "))
        ):
            out.append("\n" if raw_line.endswith("\n") else "")
            continue
        out.append(raw_line)
    return "".join(out)


def _source_after_unescaped_delimiter(
    source: str,
    delimiter: str,
) -> tuple[bool, str]:
    """Return text after the next unescaped delimiter, if present."""
    remaining = source
    while delimiter in remaining:
        before, _separator, after = remaining.partition(delimiter)
        trailing_slashes = len(before) - len(before.rstrip("\\"))
        if trailing_slashes % 2 == 0:
            return True, after
        remaining = after
    return False, ""


def _source_import_discovery_line(
    raw_line: str,
    continued_quote: str,
    formatted=None,
) -> tuple[str, str]:
    """Mask literals/comments in one line without codepoint indexing."""
    out: list[str] = []
    remaining = raw_line
    if continued_quote:
        found, remaining = _source_after_unescaped_delimiter(
            remaining,
            continued_quote,
        )
        if formatted is not None and formatted[0] and not formatted[1]:
            if _source_names_builtin(raw_line, _EVALUATOR_BUILTINS):
                formatted[1] = True
        if not found:
            return "", continued_quote
        if formatted is not None:
            formatted[0] = False
        out.append(" ")
        continued_quote = ""

    while remaining:
        marker = ""
        marker_pos = -1
        for candidate in ("#", "'", '"'):
            candidate_pos = remaining.find(candidate)
            if candidate_pos >= 0 and (marker_pos < 0 or candidate_pos < marker_pos):
                marker = candidate
                marker_pos = candidate_pos
        if marker_pos < 0:
            out.append(remaining)
            break
        prefix = remaining[:marker_pos]
        out.append(prefix)
        if marker == "#":
            break

        after_marker = remaining[marker_pos:]
        delimiter = marker
        triple_delimiter = marker + marker + marker
        if after_marker.startswith(triple_delimiter):
            delimiter = triple_delimiter
        after_open = after_marker[len(delimiter) :]
        found, remaining = _source_after_unescaped_delimiter(
            after_open,
            delimiter,
        )
        # Imports ignore string contents, but a formatted expression can
        # still read a builtin. Only inspect the actual literal on this
        # pass. Keep the text mask and all its line boundaries unchanged.
        if (formatted is not None and not formatted[1]
                and (prefix.endswith(("f", "F", "t", "T"))
                     or prefix[-2:].lower() in ("fr", "tr"))):
            formatted[0] = not found
            end = len(after_open) - len(remaining)
            candidate = after_open[:end]
            left = candidate.find("{")
            right = candidate.rfind("}")
            if found and left >= 0 and candidate.count("{") != candidate.count("}"):
                # A replacement field can reuse the enclosing quote. The
                # simple import mask may have stopped inside its expression.
                candidate = after_open
            elif found and 0 <= left < right:
                candidate = candidate[left:right]
            if not found or left >= 0:
                if _source_names_builtin(candidate, _EVALUATOR_BUILTINS):
                    formatted[1] = True
        out.append(" ")
        if not found:
            continued_quote = delimiter
            break
    return "".join(out), continued_quote


# Closure discovery rescans each source about ten times across its passes
# (2,505 scans of 256 files for pcc itself).  Both transforms below are pure
# functions of the text, so memoize them; the bound keeps a long-lived
# process that compiles many programs from growing without limit.
_SCAN_CACHE_MAX_ENTRIES = 4096
_DISCOVERY_TEXT_CACHE: dict = {}
# Not empty: the cached texts are of a program that reads annotations.
_DISCOVERY_TEXT_KEEPS_ENUM: list = []
_FORMATTED_EVALUATOR_CACHE: dict = {}
_WITHOUT_TYPE_CHECKING_CACHE: dict = {}
_WITHOUT_IMPLEMENTATION_CACHE: dict = {}
_ENUM_EXPANSION_CACHE: dict = {}
_LIBRARY_ENUM_TEXTS: dict = {}
_OWNED_DISCOVERY_TEXT_CACHE: dict = _DISCOVERY_TEXT_CACHE
_OWNED_FORMATTED_EVALUATOR_CACHE: dict = _FORMATTED_EVALUATOR_CACHE
_OWNED_WITHOUT_TYPE_CHECKING_CACHE: dict = _WITHOUT_TYPE_CHECKING_CACHE
_OWNED_WITHOUT_IMPLEMENTATION_CACHE: dict = _WITHOUT_IMPLEMENTATION_CACHE


def release_owned_coordinator_lexical_caches() -> bool:
    """Release pure discovery snapshots after the selfhost coordinator's last use.

    The ordinary direct readers remain memoized and already tolerate cache
    clears at their size bound. Never clear a caller-replaced cache object.
    The coordinator calls this only after its complete closure/init ordering;
    worker processes own independent lexical caches.
    """
    if (_DISCOVERY_TEXT_CACHE is not _OWNED_DISCOVERY_TEXT_CACHE
            or _FORMATTED_EVALUATOR_CACHE is not _OWNED_FORMATTED_EVALUATOR_CACHE
            or _WITHOUT_TYPE_CHECKING_CACHE is not _OWNED_WITHOUT_TYPE_CHECKING_CACHE
            or _WITHOUT_IMPLEMENTATION_CACHE is not _OWNED_WITHOUT_IMPLEMENTATION_CACHE):
        return False
    _DISCOVERY_TEXT_CACHE.clear()
    _FORMATTED_EVALUATOR_CACHE.clear()
    _WITHOUT_TYPE_CHECKING_CACHE.clear()
    _WITHOUT_IMPLEMENTATION_CACHE.clear()
    _ENUM_EXPANSION_CACHE.clear()
    return True


def _false_implementation_guard(line, alias, implementation):
    """Recognize the literal comparison already folded by native codegen.

    More complex expressions deliberately remain in the dependency closure.
    The caller proves the alias with an immediately preceding local import.
    """
    if not line.startswith("if ") or ":" not in line:
        return False
    condition = line[3:].split(":", 1)[0].strip()
    for operator in ("==", "!="):
        parts = condition.split(operator)
        if len(parts) != 2 or parts[0].strip() != alias + ".implementation.name":
            continue
        literal = parts[1].strip()
        if len(literal) < 2 or literal[0] not in ("'", '"') or literal[-1] != literal[0]:
            continue
        value = literal[1:-1]
        # No escapes, embedded delimiters or executable expression suffixes.
        # Unknown spellings stay conservative rather than guessing a value.
        if not value or not value.replace("_", "").isalnum():
            continue
        equal = value == implementation
        return not equal if operator == "==" else equal
    return False


# The names that ``sys.<name>`` reads without the provider: the values of
# attr_load_lowering._native_sys_attribute_projection and the functions of
# native_system.py. ``implementation`` has only its name and cache_tag.
_NATIVE_SYS_NAMES = frozenset({
    "__stderr__", "__stdin__", "__stdout__", "_getframe", "addaudithook", "argv", "audit", "base_prefix",
    "byteorder", "exc_info", "exception", "executable", "exit", "getdefaultencoding",
    "getfilesystemencodeerrors", "getfilesystemencoding", "getrecursionlimit", "implementation", "intern",
    "maxsize", "maxunicode", "modules", "path", "platform", "prefix", "setrecursionlimit", "stderr",
    "stdin", "stdout", "version", "version_info",
})


def _name_end(source, start: int) -> int:
    end = start
    while end < len(source) and (source[end].isalnum() or source[end] == "_"):
        end += 1
    return end


def _is_stored(source, start: int, end: int) -> bool:
    """Whether the attribute at ``source[start:end]`` is the target of a
    statement. Text that only looks so counts too."""
    after = end
    while source[after:after + 1] in (" ", "\t"):
        after += 1
    if source[after:after + 1] == "=":
        return source[after + 1:after + 2] != "="
    for operator in ("+=", "-=", "*=", "/=", "//=", "%=", "@=", "&=", "|=", "^=", "**=", "<<=", ">>="):
        if source.startswith(operator, after):
            return True
    before = source[source.rfind("\n", 0, start) + 1:start].strip()
    if before == "" or before.endswith(",") and all(part.strip(" \t()[]*").replace(".", "").isidentifier()
                                                    for part in before[:-1].split(",")):
        # The first names of a sequence of targets, or an annotated one.
        return source[after:after + 1] in (",", ":", ")", "]")
    word = before.split()[-1]
    return word in ("as", "del", "for")


def _sys_members_need_module(source, alias) -> bool:
    """Whether a ``sys.<name>`` in ``source`` is what only the provider has:
    a value the runtime does not know, or a variable the program assigns."""
    start = source.find(alias + ".")
    while start >= 0:
        first = start + len(alias) + 1
        end = _name_end(source, first)
        if end > first and (start == 0 or not (source[start - 1].isalnum() or source[start - 1] in "_.")):
            name = source[first:end]
            if name not in _NATIVE_SYS_NAMES:
                return True
            if name not in ("stdin", "stdout", "stderr", "path", "argv") and _is_stored(source, start, end):
                return True
            member = source[end + 1:_name_end(source, end + 1)] if source[end:end + 1] == "." else ""
            if name == "implementation" and member not in ("name", "cache_tag"):
                return True
            if name == "version_info" and member not in ("major", "minor", "micro"):
                # The bare value is a sys.version_info. A plain tuple does for
                # a comparison, an item and a slice.
                while source[end:end + 1] in (" ", "\t"):
                    end += 1
                follows = source[end:end + 1]
                if follows != "[" and follows != "<" and follows != ">" and source[end:end + 2] not in ("==", "!="):
                    return True
        start = source.find(alias + ".", start + 1)
    return False


_ORDINARY_BASES = (
    "object", "type", "int", "float", "complex", "str", "bytes", "bytearray", "list", "tuple",
    "dict", "set", "frozenset", "BaseException", "Exception", "abc.ABC", "ABC",
    "metaclass=ABCMeta", "metaclass=abc.ABCMeta",
)


def _body_may_have_own_namespace(header):
    """Whether a ``class`` line leaves its metaclass open: ``type`` and
    ``ABCMeta`` give the body a plain dictionary without foreign names."""
    if "(" not in header:
        return False
    if ")" not in header:
        return True
    for base in header[header.index("(") + 1:header.rindex(")")].split(","):
        base = base.strip()
        if base and base not in _ORDINARY_BASES and not base.startswith("_collections_abc."):
            return True
    return False


def _class_body_reads(source, alias):
    """Whether a class body that may have its own namespace reads ``alias``.

    The name is looked up in that namespace first, and then as an attribute of
    the module that is running, so the module object has to exist.
    """
    scopes = []
    in_header = False
    for line in _source_import_discovery_text(source).splitlines():
        code = line.strip()
        if not code:
            continue
        indent = len(line) - len(line.lstrip())
        if not in_header:
            while scopes and indent <= scopes[-1][0]:
                scopes.pop()
        if scopes and scopes[-1][1] and alias + "." in code:
            return True
        if in_header:
            in_header = not code.endswith(":")
        elif code.startswith("class "):
            scopes.append((indent, _body_may_have_own_namespace(code)))
            in_header = "(" in code and ")" not in code
        elif code.startswith(("def ", "async def ")):
            scopes.append((indent, False))
            in_header = "(" in code and not code.endswith(":") and ")" not in code
    return False


def sys_import_needs_module(source):
    """Keep direct builtin projections cheap in a shallow or deferred import.

    A bare use of the module (including as a call argument) requires the
    actual provider. Prove the simple dotted-only case without an AST.
    Complex imports and uncertain uses conservatively keep the provider.
    """
    if source.count("import sys") != 1:
        return True
    for line in _source_import_discovery_text(source).splitlines():
        if "import sys" not in line:
            continue
        parts = line.split()
        if parts == ["import", "sys"]:
            alias = "sys"
        elif len(parts) == 4 and parts[:3] == ["import", "sys", "as"]:
            alias = parts[3]
        else:
            return True
        # Consult unmasked text for uses: an f-string can carry the module
        # itself. Extra matches in comments can only add a dependency.
        return (source.count(alias) != 1 + source.count(alias + ".")
                or _sys_members_need_module(source, alias)
                or _class_body_reads(source, alias))
    return True


def _without_inactive_implementation_imports(source, *, implementation="pcc"):
    """Mask a proven-false implementation suite for dependency discovery.

    Only a single-line ``import sys [as alias]`` immediately before the guard
    in the same block establishes identity. Global aliases, parameters,
    reassignments, compound guards and uncertain syntax keep all imports.
    This is intentionally narrower than general constant propagation and
    never edits the source consumed by Python or native code generation.
    """
    if ".implementation.name" not in source:
        return source
    key = (source, implementation)
    cached = _WITHOUT_IMPLEMENTATION_CACHE.get(key)
    if cached is not None:
        return cached
    masked_lines = _source_import_discovery_text(source).splitlines()
    out = []
    alias = ""
    import_indent = -1
    guard_indent = -1
    guard_has_pass = False
    bracket_depth = 0
    continued_statement = False
    # Materialize the iterable once, before indexed zip normalization.
    # Large source files must not allocate their full line list per row.
    raw_lines = source.splitlines(keepends=True)
    for raw_line, masked_line in zip(raw_lines, masked_lines):
        code = masked_line.strip()
        indent = len(raw_line) - len(raw_line.lstrip())
        if "\t" in raw_line[:indent]:
            # Do not infer Python's mixed tab/space block columns here.
            return source
        newline = "\n" if raw_line.endswith("\n") else ""
        if (code and guard_indent >= 0 and indent <= guard_indent
                and bracket_depth == 0 and not continued_statement):
            guard_indent = -1
            guard_has_pass = False
        if guard_indent >= 0:
            if raw_line.strip() and not guard_has_pass:
                out.append(raw_line[:indent] + "pass" + newline)
                guard_has_pass = True
            else:
                out.append(newline)
            bracket_depth += (
                masked_line.count("(") + masked_line.count("[") + masked_line.count("{")
                - masked_line.count(")") - masked_line.count("]") - masked_line.count("}")
            )
            continued_statement = masked_line.rstrip().endswith("\\")
            continue
        if alias and code and indent == import_indent and code.startswith("if "):
            inline_mask = masked_line.split(":", 1)[-1]
            simple_inline = (
                inline_mask.count("(") == inline_mask.count(")")
                and inline_mask.count("[") == inline_mask.count("]")
                and inline_mask.count("{") == inline_mask.count("}")
                and not inline_mask.rstrip().endswith("\\")
            )
            if simple_inline and _false_implementation_guard(raw_line.strip(), alias, implementation):
                header, inline_body = raw_line.split(":", 1)
                if inline_body.split("#", 1)[0].strip():
                    out.append(header + ": pass" + newline)
                else:
                    out.append(raw_line)
                    guard_indent = indent
                    guard_has_pass = False
                alias = ""
                continue
        if code:
            alias = ""
            parts = code.split()
            if parts == ["import", "sys"]:
                alias = "sys"
            elif len(parts) == 4 and parts[:3] == ["import", "sys", "as"]:
                candidate = parts[3]
                if candidate.replace("_", "").isalnum():
                    alias = candidate
            import_indent = indent
        out.append(raw_line)
    del raw_lines
    result = "".join(out)
    if len(_WITHOUT_IMPLEMENTATION_CACHE) >= _SCAN_CACHE_MAX_ENTRIES:
        _WITHOUT_IMPLEMENTATION_CACHE.clear()
    _WITHOUT_IMPLEMENTATION_CACHE[key] = result
    return result


def _without_inactive_runtime_imports(source):
    return _without_inactive_implementation_imports(
        _without_type_checking_imports(source)
    )


def _without_lazy_keyword(text: str) -> str:
    """Spell ``lazy import m`` as the import it becomes at the first use."""
    if "lazy" not in text:
        return text
    lines: list[str] = []
    for line in text.splitlines(keepends=True):
        words = line.split(None, 2)
        if len(words) == 3 and words[0] == "lazy" and words[1] in ("import", "from"):
            line = line[:len(line) - len(line.lstrip())] + line.lstrip()[4:].lstrip()
        lines.append(line)
    return "".join(lines)


def _source_import_discovery_text(source: str) -> str:
    """Mask strings/comments while preserving source layout.

    Import closure discovery needs lexical import statements, not a typed AST.
    Keeping newlines and indentation lets the caller distinguish module/class
    initialization from deferred function bodies. An import of ``enum`` that
    lifting drops is blank, but not in a program whose enums stay classes of
    ``enum`` (program_annotations).
    """
    if program_keeps_enums() != bool(_DISCOVERY_TEXT_KEEPS_ENUM):
        _DISCOVERY_TEXT_CACHE.clear()
        _FORMATTED_EVALUATOR_CACHE.clear()
        if program_keeps_enums():
            _DISCOVERY_TEXT_KEEPS_ENUM.append(True)
        else:
            _DISCOVERY_TEXT_KEEPS_ENUM.clear()
    cached = _DISCOVERY_TEXT_CACHE.get(source)
    if cached is not None:
        return cached
    out: list[str] = []
    continued_quote = ""
    # State holds whether the continued quote is formatted and whether
    # any formatted string has named a source-evaluation builtin.
    formatted = None
    if (type(source) is str and "{" in source
            and ("compile" in source or "eval" in source or "exec" in source)):
        formatted = [False, False]
    for raw_line in source.splitlines():
        masked_line, continued_quote = _source_import_discovery_line(
            raw_line,
            continued_quote,
            formatted,
        )
        out.append(masked_line)
        out.append("\n")
    masked = _without_lazy_keyword("".join(out))
    if not program_keeps_enums() and _source_expands_every_enum(source):
        masked = _without_enum_imports(masked)
    if len(_DISCOVERY_TEXT_CACHE) >= _SCAN_CACHE_MAX_ENTRIES:
        _DISCOVERY_TEXT_CACHE.clear()
        _FORMATTED_EVALUATOR_CACHE.clear()
    if type(source) is str:
        _FORMATTED_EVALUATOR_CACHE[source] = formatted is not None and formatted[1]
    _DISCOVERY_TEXT_CACHE[source] = masked
    return masked


def _changed_without_type_checking(source: str):
    """What ``_without_type_checking_imports`` returns, or None for ``source``."""
    masked = _without_type_checking_imports_uncached(source)
    return None if masked == source else masked


def _without_type_checking_imports(source: str) -> str:
    cached = _WITHOUT_TYPE_CHECKING_CACHE.get(source)
    if cached is not None:
        return cached
    masked = _source_question.answer(
        "without type checking", source, lambda: _changed_without_type_checking(source),
    )
    if masked is None:
        masked = source
    if len(_WITHOUT_TYPE_CHECKING_CACHE) >= _SCAN_CACHE_MAX_ENTRIES:
        _WITHOUT_TYPE_CHECKING_CACHE.clear()
    _WITHOUT_TYPE_CHECKING_CACHE[source] = masked
    return masked


def _without_type_checking_imports_uncached(source: str) -> str:
    """Mask imports guarded by ``typing.TYPE_CHECKING``.

    The code generator already folds these guards to ``False``.  Dependency
    discovery must apply the same boundary; otherwise type-only imports can
    pull host stdlib/package providers into a runtime closure even though no
    emitted path can execute them.  Preserve line count and block syntax so
    both the lexical and lifted-AST scanners can consume the result.
    """
    typing_aliases: set[str] = set()
    flag_aliases: set[str] = set()
    pending_typing_import = ""
    collecting_typing_import = False

    def record_typing_imports(rest: str) -> None:
        for item in rest.split(","):
            item = item.strip()
            if not item:
                continue
            if " as " in item:
                imported_name, alias = item.split(" as ", 1)
                if imported_name.strip() == "TYPE_CHECKING":
                    flag_aliases.add(alias.strip())
            elif item == "TYPE_CHECKING":
                flag_aliases.add("TYPE_CHECKING")

    # Reuse the import-discovery lexer so strings and comments cannot create
    # false aliases.  Accumulate the ordinary parenthesized import form too;
    # real build tools commonly format long typing imports over several lines.
    alias_source = _source_import_discovery_text(source)
    for raw_line in alias_source.splitlines():
        stripped = raw_line.strip()
        if collecting_typing_import:
            if ")" in stripped:
                before_close = stripped.split(")", 1)[0]
                record_typing_imports(pending_typing_import + before_close)
                pending_typing_import = ""
                collecting_typing_import = False
            else:
                pending_typing_import += stripped
            continue
        if stripped.startswith("import "):
            rest = stripped[len("import ") :]
            for item in rest.split(","):
                item = item.strip()
                if not item:
                    continue
                if " as " in item:
                    module_name, alias = item.split(" as ", 1)
                    if module_name.strip() == "typing":
                        typing_aliases.add(alias.strip())
                elif item == "typing":
                    typing_aliases.add("typing")
        elif stripped.startswith("from typing import "):
            rest = stripped[len("from typing import ") :].strip()
            if rest.startswith("("):
                rest = rest[1:]
                if ")" in rest:
                    record_typing_imports(rest.split(")", 1)[0])
                else:
                    pending_typing_import = rest
                    collecting_typing_import = True
            else:
                record_typing_imports(rest)

    if type(source) is str and not typing_aliases and not flag_aliases:
        # No guard can match. Keep the original split/join result, including
        # line endings and single-line identity, without the second line list.
        return "".join(source.splitlines(keepends=True))

    out: list[str] = []
    guard_indent = -1
    guard_has_pass = False
    for raw_line in source.splitlines(keepends=True):
        stripped = raw_line.strip()
        indent = len(raw_line) - len(raw_line.lstrip())
        if stripped and guard_indent >= 0 and indent <= guard_indent:
            guard_indent = -1
            guard_has_pass = False

        if guard_indent >= 0:
            newline = "\n" if raw_line.endswith("\n") else ""
            if stripped and not guard_has_pass:
                out.append(raw_line[:indent] + "pass" + newline)
                guard_has_pass = True
            else:
                out.append(newline)
            continue

        matched_guard = False
        if stripped.startswith("if ") and ":" in stripped:
            condition, inline_body = stripped[3:].split(":", 1)
            condition = condition.strip()
            while (
                len(condition) >= 2
                and condition.startswith("(")
                and condition.endswith(")")
            ):
                condition = condition[1:-1].strip()
            if condition in flag_aliases:
                matched_guard = True
            else:
                for alias in typing_aliases:
                    if condition == alias + ".TYPE_CHECKING":
                        matched_guard = True
                        break
            if matched_guard:
                if inline_body.strip():
                    newline = "\n" if raw_line.endswith("\n") else ""
                    out.append(raw_line[:indent] + "if " + condition + ": pass" + newline)
                else:
                    out.append(raw_line)
                    guard_indent = indent
                    guard_has_pass = False
                continue

        out.append(raw_line)
    return "".join(out)



# The private closure composition may omit the marker-absent attribute
# filter's value-identical split/join only when no replacement reader or cache
# can observe the input object. The public filter itself retains its exact
# identity and custom-string behavior.
_OWNED_ATTRIBUTE_MASK_FILTER = _without_attribute_error_handler_imports
_OWNED_RUNTIME_MASK_FILTER = _without_inactive_runtime_imports
_OWNED_TYPE_MASK_FILTER = _without_type_checking_imports
_OWNED_TYPE_MASK_UNCACHED = _without_type_checking_imports_uncached
_OWNED_IMPLEMENTATION_MASK_FILTER = _without_inactive_implementation_imports
_OWNED_IMPLEMENTATION_GUARD = _false_implementation_guard
_OWNED_DISCOVERY_MASK_FILTER = _source_import_discovery_text
_OWNED_DISCOVERY_MASK_LINE = _source_import_discovery_line
_OWNED_DISCOVERY_DELIMITER = _source_after_unescaped_delimiter


def _owned_attribute_mask_noop_available(source) -> bool:
    if type(source) is not str or "except AttributeError" in source:
        return False
    try:
        return (
            _without_attribute_error_handler_imports is _OWNED_ATTRIBUTE_MASK_FILTER
            and _without_inactive_runtime_imports is _OWNED_RUNTIME_MASK_FILTER
            and _without_type_checking_imports is _OWNED_TYPE_MASK_FILTER
            and _without_type_checking_imports_uncached is _OWNED_TYPE_MASK_UNCACHED
            and _without_inactive_implementation_imports is _OWNED_IMPLEMENTATION_MASK_FILTER
            and _false_implementation_guard is _OWNED_IMPLEMENTATION_GUARD
            and _source_import_discovery_text is _OWNED_DISCOVERY_MASK_FILTER
            and _source_import_discovery_line is _OWNED_DISCOVERY_MASK_LINE
            and _source_after_unescaped_delimiter is _OWNED_DISCOVERY_DELIMITER
            and _DISCOVERY_TEXT_CACHE is _OWNED_DISCOVERY_TEXT_CACHE
            and _WITHOUT_TYPE_CHECKING_CACHE is _OWNED_WITHOUT_TYPE_CHECKING_CACHE
            and _WITHOUT_IMPLEMENTATION_CACHE is _OWNED_WITHOUT_IMPLEMENTATION_CACHE
        )
    except NameError:
        return False
