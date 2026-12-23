"""Publish native builtin objects for module attributes and dynamic lookups.

Bare references reuse the compiler's ordinary builtin function wrappers,
exception classes and type caches. Updating the live module dictionary also
publishes names which cannot be assignment targets in Python.
"""

globals().update({
    "False": False, "True": True, "None": None, "NotImplemented": NotImplemented,
    "abs": abs, "all": all, "any": any, "ascii": ascii, "bin": bin,
    "bool": bool, "bytearray": bytearray, "bytes": bytes, "callable": callable,
    "chr": chr, "classmethod": classmethod, "compile": compile, "complex": complex,
    "delattr": delattr, "dict": dict, "divmod": divmod, "enumerate": enumerate,
    "eval": eval, "exec": exec, "filter": filter, "float": float,
    "format": format, "frozendict": frozendict, "frozenset": frozenset, "getattr": getattr,
    "hasattr": hasattr, "hash": hash, "hex": hex, "id": id, "input": input,
    "int": int, "isinstance": isinstance, "issubclass": issubclass, "iter": iter,
    "len": len, "list": list, "map": map, "max": max, "memoryview": memoryview,
    "min": min, "next": next, "object": object, "oct": oct, "open": open,
    "ord": ord, "pow": pow, "print": print, "property": property,
    "range": range, "repr": repr, "reversed": reversed, "round": round,
    "set": set, "setattr": setattr, "slice": slice, "sorted": sorted,
    "staticmethod": staticmethod, "str": str, "sum": sum, "super": super,
    "tuple": tuple, "type": type, "zip": zip,
})
