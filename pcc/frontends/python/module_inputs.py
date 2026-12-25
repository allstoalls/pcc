"""What a module's compile reads besides its worker's input files.

A codegen worker compiles one module from its lifted AST and the exports of
the modules it depends on. Code generation asks little else, and notes here
what it asks the file system and the program's module lists: a kept object is
reused only while the answers are the same (``module_object_cache``).
"""

from __future__ import annotations

_native_extensions: dict = {}
_source_files: dict = {}
_unrecorded: dict = {}
_program_questions: dict = {}


def provides_module(names, module_name: str) -> bool:
    """Whether ``names`` has the module, or a module below it."""
    below = module_name + "."
    for name in names:
        if name == module_name or name.startswith(below):
            return True
    return False


def settled_answer(answers, module_name: str):
    """The answer for a module or for the package at its start, or None."""
    found = answers.get(module_name)
    if found is None:
        found = answers.get(module_name.split(".", 1)[0])
    return found


class ProgramNames:
    """One of the program's module lists, which notes what it is asked."""

    def __init__(self, kind: str, names):
        self._kind = kind
        self._names = tuple(names)
        self._members = set(names)
        # Answers that are the same in every program, and so are not noted.
        self._settled: dict = {}

    def with_answers(self, answers):
        """This list with the settled answers ``{module: whether it has it}``."""
        names = ProgramNames(self._kind, self._names)
        names._settled = answers
        return names

    def __contains__(self, name) -> bool:
        if self._settled:
            settled = settled_answer(self._settled, str(name))
            if settled is not None:
                return settled
        found = name in self._members
        _program_questions[(self._kind, str(name))] = found
        return found

    def __len__(self) -> int:
        return len(self._names)

    def provides(self, module_name: str) -> bool:
        found = provides_module(self._names, module_name)
        _program_questions[(self._kind + " below", str(module_name))] = found
        return found

    def __iter__(self):
        note_unrecorded_input(self._kind)
        return iter(self._names)


def note_native_extension(module_name: str, found: bool) -> None:
    """A native extension was looked for in the package site roots."""
    _native_extensions[str(module_name)] = found


def note_source_file(path: str) -> None:
    """The text of a source file was read, for a traceback line or its source."""
    _source_files[str(path)] = True


def note_unrecorded_input(what: str) -> None:
    """Something was read whose state is not worth recording."""
    _unrecorded[str(what)] = True


def note_function_object(module_name: str, function_name: str, needed) -> bool:
    """Whether some module of the program uses a function as an object, where
    the answer decides what is compiled."""
    needed = bool(needed)
    _program_questions[("object", str(module_name) + ":" + str(function_name))] = needed
    return needed


def program_questions() -> list:
    """``(kind, name, answer)`` for each question put to the program."""
    return [(key[0], key[1], found) for key, found in _program_questions.items()]


def noted_inputs() -> tuple:
    """``(missing extensions, source files, whether all inputs are named)``."""
    missing = []
    complete = len(_unrecorded) == 0
    for name, found in _native_extensions.items():
        if found:
            # The extension's own state decides what is compiled for it.
            complete = False
        else:
            missing.append(name)
    return missing, list(_source_files), complete
