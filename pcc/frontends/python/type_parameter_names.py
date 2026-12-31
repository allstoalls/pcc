"""The names that a rewrite gives what a program does not name.

One leading underscore: a name with two would be a class's private name.
"""

from __future__ import annotations

PREFIX = "_pcc_type_param_"
GENERIC = "_pcc_typing_generic"
PARAMETER = "_pcc_typing_parameter"
LIST_PARAMETER = "_pcc_typing_list_parameter"
EVALUATOR = "_pcc_type_evaluator_"
CLASS_CELL = "_pcc_type_namespace_"
CLASS_EVALUATOR = "_pcc_class_evaluator"
ALIAS = "_pcc_typing_alias"
TEMPLATE = "_pcc_template"
INTERPOLATION = "_pcc_interpolation"

# The global that holds the run-time object of typing's name
# (typing_values.py).
TYPING_VALUE = "_pcc_typing_value_"
# The owned modules that define the names of typing at run time
# (typing_values.VALUE_MODULES says which defines which).
TYPING_MODULES = (
    "_typing", "_typing_aliases", "_typing_cache", "_typing_collections", "_typing_contexts", "_typing_dicts",
    "_typing_forms", "_typing_hints", "_typing_params", "_typing_patterns", "_typing_protocols",
    "_typing_tuples",
)


def typing_value(name: str) -> str:
    return TYPING_VALUE + name


def is_type_parameter(name: str) -> bool:
    return name.startswith(PREFIX)


def written_name(name: str) -> str:
    """The name the program has for a type parameter's variable."""
    if not name.startswith(PREFIX):
        return name
    rest = name[len(PREFIX):]
    return rest[rest.index("_") + 1:]
