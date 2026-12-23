"""The names that ``type_parameters`` gives what a program does not name.

One leading underscore: a name with two would be a class's private name.
"""

from __future__ import annotations

PREFIX = "_pcc_type_param_"
GENERIC = "_pcc_typing_generic"
PARAMETER = "_pcc_typing_parameter"
ALIAS = "_pcc_typing_alias"


def is_type_parameter(name: str) -> bool:
    return name.startswith(PREFIX)


def written_name(name: str) -> str:
    """The name the program has for a type parameter's variable."""
    if not name.startswith(PREFIX):
        return name
    rest = name[len(PREFIX):]
    return rest[rest.index("_") + 1:]
