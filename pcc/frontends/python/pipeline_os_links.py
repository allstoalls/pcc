"""Which programs need the rare parts of ``os``.

``os`` has some 400 names, and few programs use the ones that start programs,
walk folders by descriptor or read the limits of the system. Those are modules
of their own: ``os`` and ``posix`` take their names when the program holds
them. A program holds a part when it may name one of the part's names.

This module reads the source text of every other module of the program. A use
``os.name`` asks for the part that defines ``name``. The module in any other
place (``dir(os)``, ``tools = os``, a string "os") asks for all parts, as does
code that can reach a module by a name made at run time. Text inside strings
counts too, which costs a link and changes nothing else.
"""

from __future__ import annotations

# The modules that make up os. Their own uses of each other are not counted.
_FAMILY = (
    "os", "nt", "posix", "posixpath", "ntpath", "genericpath", "stat", "_posixcall", "_os_fwalk",
    "_os_generic", "_os_programs", "_posix_darwin", "_posix_linux", "_posix_programs", "_posix_programs_darwin",
    "_posix_programs_linux", "_posix_system", "_posix_system_darwin", "_posix_system_linux",
)

# Each part with the files that define its names, and more names that need it.
_PARTS = (
    ("_posix_system", ("_posix_system", "_posix_system_darwin", "_posix_system_linux"), ("process_cpu_count",)),
    ("_posix_programs", ("_posix_programs", "_posix_programs_darwin", "_posix_programs_linux"), ()),
    ("_os_programs", ("_os_programs",), ("_execvpe", "_spawnvef", "_wrap_close")),
    ("_os_fwalk", ("_os_fwalk",), ()),
    ("_os_generic", ("_os_generic",), ("PathLike", "DirEntry")),
    ("pwd", (), ("expanduser",)),
    ("resource", (), ("wait3", "wait4")),
)

# Sets that hold functions of several parts.
_ALL_NAMES = ("supports_fd", "supports_dir_fd", "supports_effective_ids", "supports_follow_symlinks")

# Ways to a module or its names that the text does not show.
_DYNAMIC = (
    ".modules", "import_module", "resolve_name", "__import__", "globals(", "locals(", "vars(", "__dict__", "getmembers",
    "exec_module",
)
_DYNAMIC_WORDS = ("eval", "exec", "builtins")


def _word_character(ch):
    return ch.isalnum() or ch == "_"


def _word_at(source, start):
    end = start
    while end < len(source) and _word_character(source[end]):
        end += 1
    return source[start:end]


def _has_word(source, word):
    position = source.find(word)
    while position >= 0:
        end = position + len(word)
        if ((position == 0 or not _word_character(source[position - 1]))
                and (end == len(source) or not _word_character(source[end]))):
            return True
        position = source.find(word, end)
    return False


def _line_around(source, position):
    start = source.rfind("\n", 0, position) + 1
    end = source.find("\n", position)
    return source[start:] if end < 0 else source[start:end]


def _is_import(source, position):
    """Whether the statement around ``position`` is an import on one line."""
    start = max(source.rfind("\n", 0, position), source.rfind(";", 0, position)) + 1
    text = source[start:position].lstrip()
    if text.startswith(">>> "):  # an example in a docstring
        text = text[4:]
    return text.startswith("import ") or text.startswith("from ")


def _imported_names(source, position):
    """The names of ``from os import ...`` after ``position``."""
    text = _line_around(source, position)
    text = text[text.find(" import ") + 8:]
    if text.lstrip().startswith("("):
        start = source.find("(", position)
        end = source.find(")", start)
        text = source[start + 1:] if end < 0 else source[start + 1:end]
    elif text.rstrip().endswith("\\"):
        return ["*"]
    names = []
    for line in text.split("\n"):
        for item in line.split("#", 1)[0].split(","):
            words = item.split()
            if words:
                names.append(words[0])
    return names


def _imports_os(source):
    for text in ("import os", "import posix", "from os", "from posix"):
        if text in source:
            return True
    return False


def _aliases(source):
    """The names that the module text gives to os and posix."""
    found = ["os"]
    if "import posix" in source or "from posix" in source:
        found.append("posix")
    for name in ("os", "posix"):
        mark = name + " as "
        position = source.find(mark)
        while position >= 0:
            if position == 0 or not _word_character(source[position - 1]):
                alias = _word_at(source, position + len(mark))
                if alias and alias not in found:
                    found.append(alias)
            position = source.find(mark, position + 1)
    return found


def _tested_name(source, position, end):
    """The literal name of ``hasattr(os, "name")`` or ``getattr(os, "name"``,
    or None."""
    if not source.startswith(", ", end) or source[max(0, position - 8):position] not in ("hasattr(", "getattr("):
        return None
    quote = source[end + 2:end + 3]
    name = _word_at(source, end + 3)
    after = end + 3 + len(name)
    if quote not in ("'", '"') or not name or source[after:after + 2] not in (quote + ")", quote + ","):
        return None
    return name


def _is_test(source, position, end):
    """Whether a library module only binds the name, asks whether it holds
    the module or compares ``os.name`` with it."""
    return (source.startswith((" = ", " and hasattr("), end)
            or source.endswith(("os.name == '", 'os.name == "'), 0, position))


def _is_deletion(line, alias):
    """Whether the statement ``del os, sys`` only unbinds the name."""
    if not line.startswith("del "):
        return False
    for item in line[4:].split("#", 1)[0].split(","):
        if item.strip() == alias:
            return True
    return False


def _is_no_use(source, position, end):
    """Whether a library module has the word in a comment, in a name such as
    ``/etc/os-release`` or in a class that binds it to itself, ``os = os``."""
    if source.startswith(("-", "/"), end):
        return True
    alias = source[position:end]
    before = source[source.rfind("\n", 0, position) + 1:position]
    if before.strip() == alias + " =" and (end == len(source) or source[end] in " \n"):
        return True
    return "#" in before and "'" not in before and '"' not in before


def _quoted_words(source):
    """The words that are whole strings in the text."""
    words = []
    for quote in ("'", '"'):
        position = source.find(quote)
        while position >= 0:
            word = _word_at(source, position + 1)
            position += 1 + len(word)
            if word and source.startswith(quote, position):
                words.append(word)
            position = source.find(quote, position)
    return words


def _names_of(source, library):
    """The names of os that a module uses, or None when it uses the module in
    another way. A library module calls what it tests for, and a name that it
    computes is one of its own strings."""
    used = []
    for alias in _aliases(source):
        size = len(alias)
        position = source.find(alias)
        while position >= 0:
            end = position + size
            if ((position == 0 or not _word_character(source[position - 1]))
                    and (end == len(source) or not _word_character(source[end]))):
                line = _line_around(source, position).strip()
                tested = _tested_name(source, position, end)
                if line.startswith("from " + alias + " import "):
                    used.extend(_imported_names(source, position))
                elif line.startswith("#") or position > 0 and source[position - 1] == "`":
                    pass
                elif tested is not None:
                    if not library:
                        used.append(tested)
                elif library and source.startswith(", ", end) and source.endswith("getattr(", 0, position):
                    used.extend(_quoted_words(source))
                elif library and _is_test(source, position, end):
                    pass
                elif end < len(source) and source[end] == ".":
                    name = _word_at(source, end + 1)
                    if not library or name != "__file__":
                        used.append(name)
                elif _is_deletion(line, alias) or library and _is_no_use(source, position, end):
                    pass
                elif not (_is_import(source, position) or source.startswith(" as ", end)):
                    return None
            position = source.find(alias, end)
    for name in used:
        if name in ("", "*") or name.startswith("__"):
            return None
    return used


def _defined_names(source):
    """The public names that a part's file binds at its top level."""
    names = []
    for line in source.split("\n"):
        if line.startswith("def ") or line.startswith("class "):
            found = [_word_at(line, line.find(" ") + 1)]
        else:
            found = line.split(" = ")[:-1]
            if not found or line.startswith((" ", "#")):
                continue
        for name in found:
            if name and not name.startswith("_"):
                names.append(name)
    return names


def reaches_names_at_run_time(source):
    """Whether a module of the application can reach modules or their names
    in a way that its text does not show."""
    if "pickle.load" in source or "Unpickler(" in source:
        return True  # a pickle can name any function
    if ("from sys import" in source and "modules" in source
            or "from pickle import" in source and ("load" in source or "Unpickler" in source)):
        return True
    for text in _DYNAMIC:
        if text in source:
            return True
    for word in _DYNAMIC_WORDS:
        if _has_word(source, word):
            return True
    return False


def os_names_used(module_name, source, library):
    """The names that one module of the program needs of os, or None when it
    may need any."""
    if module_name in _FAMILY:
        return []
    library = library or module_name.startswith("pcc.")
    # A message of datetime spells pickle.load; it does not import pickle.
    if (module_name != "pickle" and ("pickle.load" in source or "Unpickler(" in source)
            and (not library or "import pickle" in source or "from pickle " in source)):
        return None  # a pickle can name any function
    if not library and reaches_names_at_run_time(source):
        return None
    found = ["expanduser"] if "expanduser" in source else []
    if "os" not in source or library and not _imports_os(source):
        return found
    used = _names_of(source, library)
    if used is None:
        return None
    for name in used:
        if library:
            # The library tests the sets for the function it is about to
            # call, and registers fork hooks only where fork exists.
            if name in _ALL_NAMES or name == "register_at_fork":
                continue
            if name in ("PathLike", "DirEntry") and name + "[" not in source:
                continue
        elif name in _ALL_NAMES:
            return None
        if name not in found:
            found.append(name)
    return found


class OsLinks:
    """The parts of os that one program needs. ``read`` returns the source of
    a library module, or None."""

    def __init__(self, read):
        self._read = read
        self._names = {}
        self._every = False

    def add(self, names):
        """Take what ``os_names_used`` found in a module into account."""
        if names is None:
            self._every = True
            return
        for name in names:
            self._names[name] = True

    def modules(self):
        """The parts to link, for a program that holds os or posix."""
        if self._every:
            return [part[0] for part in _PARTS]
        linked = []
        if not self._names:
            return linked
        for module_name, files, more in _PARTS:
            for name in more:
                if name in self._names:
                    linked.append(module_name)
                    break
            else:
                for file_name in files:
                    source = self._read(file_name)
                    if source is not None and self._any(_defined_names(source)):
                        linked.append(module_name)
                        break
        return linked

    def _any(self, names):
        for name in names:
            if name in self._names:
                return True
        return False
