"""Which programs need the rare imports of library modules.

Some functions of the library import a module only when they run, and few
programs can run them: only a program that pickles a logger needs pickle for
logging. The rows below say which import that is and what the application has
to write to reach it. A row counts when a module of the application has one of
its names as a word anywhere in its text, which costs a link at worst.

Every row counts for a program that can reach names its text does not show:
one that runs source text, looks modules up by a name made at run time, or
loads pickles. The same holds for a module that names the library module and
computes the name for ``getattr``; every module has builtins to name.
"""

from __future__ import annotations

from pcc.frontends.python.pipeline_os_links import _has_word, reaches_names_at_run_time

# Whoever starts something with a host name, runs a function in a thread or
# sends a file. The other parts of asyncio start no thread pool.
_ASYNCIO_THREAD_POOL = (
    "create_connection", "create_datagram_endpoint", "create_server", "getaddrinfo", "getnameinfo", "open_connection",
    "run_in_executor", "sendfile", "set_default_executor", "sock_connect", "sock_sendfile", "start_server",
    "to_thread",
)
# What copies or pickles an object, and so calls its __reduce__.
_REDUCERS = (
    "InterpreterPoolExecutor", "ProcessPoolExecutor", "__reduce__", "__reduce_ex__", "asdict", "astuple", "copy",
    "deepcopy", "multiprocessing", "pickle", "shelve",
)
# What hands a pattern to re: a pattern may hold \N{name}.
_PATTERNS = (
    "Template", "assertRaisesRegex", "assertRegex", "assertNotRegex", "assertWarnsRegex", "filterwarnings", "re",
)

# (library module, the modules it imports then, names of the application,
# library modules that ask for it themselves, whether the names are keywords,
# which ``**`` can pass unseen).
_ROWS = (
    # A program that names eval, exec or compile has the module anyway.
    ("builtins", ("_pcc_eval",), ("__builtins__", "__self__", "builtins", "f_builtins", "getmodule"),
     ("_pcc_eval", "annotationlib", "code", "doctest", "pdb", "pydoc", "rlcompleter", "site", "unittest.mock"), False),
    ("asyncio.base_events", ("concurrent.futures.thread",), _ASYNCIO_THREAD_POOL, (), False),
    ("logging", ("pickle",), _REDUCERS, (), False),
    ("re._parser", ("unicodedata",), _PATTERNS, (), False),
    ("socket", ("array",), ("recv_fds", "send_fds"), (), False),
    ("subprocess", ("grp", "pwd"), ("extra_groups", "group", "user"), (), True),
    # The union of a sentinel and a type.
    ("_pcc_sentinel", ("_typing_forms",), ("KW_ONLY", "MISSING", "sentinel"), (), False),
)


def rare_rows_used(module_name, source, library):
    """The numbers of the rows that a module of the program asks for, or None
    when it may ask for any."""
    found = []
    if library:
        for number, row in enumerate(_ROWS):
            if module_name in row[3]:
                found.append(number)
        return found
    if reaches_names_at_run_time(source):
        return None
    computes = _computes_attribute(source)
    for number, row in enumerate(_ROWS):
        if _names_row(source, row, computes):
            found.append(number)
    return found


def _names_row(source, row, computes):
    for name in row[2]:
        if name in source and _has_word(source, name):
            return True
    owner = row[0].split(".", 1)[0]
    if owner == "builtins":
        return computes  # the globals of any module lead there
    return (computes or row[4] and "**" in source) and owner in source


def _computes_attribute(source):
    """Whether a ``getattr`` or ``attrgetter`` gets a name that is no literal,
    or is handed on."""
    for reader in ("getattr", "attrgetter", "methodcaller"):
        position = source.find(reader)
        while position >= 0:
            end = position + len(reader)
            if (position == 0 or not (source[position - 1].isalnum() or source[position - 1] in "_")) and (
                    not _takes_literal(source, end, reader)):
                return True
            position = source.find(reader, end)
    return False


def _takes_literal(source, start, reader):
    if not source.startswith("(", start):
        # An import of the function reads nothing yet.
        line = source[source.rfind("\n", 0, start) + 1:start].lstrip()
        return line.startswith(("from ", "import "))
    text = source[start + 1:start + 200]
    if reader == "getattr":
        text = text[text.find(",") + 1:]
    return text.lstrip()[:1] in ("'", '"')


class RareLinks:
    """The rare imports that one program needs."""

    def __init__(self):
        self._used = {}
        self._every = False

    def add(self, rows):
        """Take what ``rare_rows_used`` found in a module into account."""
        if rows is None:
            self._every = True
            return
        for number in rows:
            self._used[number] = True

    def modules(self, linked):
        """The modules to link into a program that holds ``linked``."""
        # Source text that runs can name anything.
        every = self._every or "_pcc_eval" in linked
        found = []
        for number, row in enumerate(_ROWS):
            if row[0] in linked and (every or number in self._used):
                found.extend(row[1])
        return found


def rare_imports(module_name):
    """The imports of a library module that the rows above decide."""
    found = []
    for row in _ROWS:
        if row[0] == module_name:
            found.extend(row[1])
    return found
