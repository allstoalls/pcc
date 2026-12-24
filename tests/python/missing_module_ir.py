"""The ModuleNotFoundError raises of emitted IR."""
import re


def missing_modules(text, body=None):
    """The module names that ``body`` (default: all of ``text``) raises
    ModuleNotFoundError for; ``text`` holds the name constants."""
    names = {}
    for symbol, encoded in re.findall(r'^(@\.import\.missing[\w.]*) = [^\n]*? c"([^"]*)\\00"', text, re.M):
        names[symbol] = re.sub(r"\\([0-9A-Fa-f]{2})", lambda match: chr(int(match.group(1), 16)), encoded)
    raised = re.findall(r"@py_raise_module_not_found\(ptr (@\.import\.missing[\w.]*),", text if body is None else body)
    return [names[symbol] for symbol in raised]
