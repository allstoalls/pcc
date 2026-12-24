"""The syntax of Haskell: source text to a tree. `programs.elaborate` checks a program and prepares its code.

README.md says what is parsed, what compiles, and what the arguments of `parse_source` are.
"""
from ..source_tree import SourceError, SourceText
from .extensions import DEFAULT_LANGUAGE, enabled_extensions
from .fixity import resolve_fixities
from .layout import Layout
from .lexer import Scanner
from .module_parser import ModuleParser
from .preprocessor import preprocess

__all__ = ("parse_source", "resolve_fixities")


def program_part(text, filename):
    """The program of a literate file, at its places: lines after `>` and between \\begin{code} and \\end{code}."""
    result, inside = [], False
    for line in text.split("\n"):
        if line.startswith(("\\begin{code}", "\\end{code}")):
            inside, line = line[1] == "b", ""
        elif not inside:
            line = " " + line[1:] if line.startswith(">") else line if line.startswith("#") else ""
        result.append(line)
    if inside:
        raise SourceError(SourceText(text, filename).position(len(text)), "\\end{code} is missing")
    return "\n".join(result)


def parse_source(text, filename, language=DEFAULT_LANGUAGE, extensions=(), definitions=None, headers=None):
    """Parse one module, a .hs, .lhs or .hs-boot file, and return its `module` node.

    `language` and `extensions` are what the build description gives: a language
    name and switches such as "MagicHash" or "NoStarIsType". Pragmas of the file
    apply after them. `definitions` and `headers` serve files with CPP: macro
    bodies by "NAME" or "NAME(a,b)", and the texts of included files by name.
    """
    if filename.endswith(".lhs"):
        text = program_part(text, filename)
    source = SourceText(text, filename)
    scanner = Scanner(source)
    header = scanner.header()
    enabled = enabled_extensions(language, (*extensions, *header.switches))
    if "CPP" in enabled:
        macros = dict(definitions or {})
        macros.update(header.definitions)
        source = preprocess(text, filename, macros, headers)
        scanner = Scanner(source)
        header = scanner.header()
        enabled = enabled_extensions(language, (*extensions, *header.switches))
    if "AlternativeLayoutRule" in enabled:
        raise SourceError(source.position(0), "the alternative layout rule is not supported",
                          code="haskell.unsupported.alternative-layout")
    ignored = scanner.ignored
    scanner = Scanner(source, enabled)
    scanner.scan(header.end)
    stream = Layout(scanner.tokens, scanner.columns, "NondecreasingIndentation" in enabled, "RelaxedLayout" in enabled)
    try:
        return ModuleParser(stream, enabled).module(header.pragmas + ignored + scanner.ignored)
    except RecursionError:
        raise SourceError(stream.current.position, "the program is nested too deeply",
                          code="haskell.unsupported.nesting-depth") from None
