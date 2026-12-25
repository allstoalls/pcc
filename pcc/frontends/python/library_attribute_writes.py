"""What modules of pcc's library assign in other modules of the library.

``logging.captureWarnings`` sets ``warnings.showwarning``. A module keeps a
name that another one assigns as a variable, and every reader loads it as one.
A library module is compiled for any program (library_objects), so these names
are variables whether or not a program has the module that assigns them.
tests/python/test_library_objects.py compares the table with the library.
"""

LIBRARY_ATTRIBUTE_WRITES = (
    ("_colorize", "can_colorize"),
    ("_pcc_type_alias", "_union_member"),
    ("builtins", "_"), ("builtins", "copyright"), ("builtins", "credits"), ("builtins", "exit"),
    ("builtins", "help"), ("builtins", "license"), ("builtins", "quit"),
    ("linecache", "getlines"),
    ("multiprocessing.process", "ORIGINAL_DIR"),
    ("pdb", "set_trace"),
    ("sys", "__interactivehook__"), ("sys", "_home"), ("sys", "argv"), ("sys", "displayhook"),
    ("sys", "last_exc"), ("sys", "last_traceback"), ("sys", "last_type"), ("sys", "meta_path"),
    ("sys", "path"), ("sys", "path_hooks"), ("sys", "path_importer_cache"), ("sys", "ps1"), ("sys", "ps2"),
    ("sys", "stderr"), ("sys", "stdin"), ("sys", "stdout"),
    ("unittest.result", "buffer"), ("unittest.result", "failfast"), ("unittest.result", "tb_locals"),
    ("warnings", "showwarning"),
)


def library_attribute_writes(library_modules) -> list:
    """The rows for a program with these library modules."""
    return [(module, name) for module, name in LIBRARY_ATTRIBUTE_WRITES if module in library_modules]
