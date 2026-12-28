"""Program file types shared by pcc, python -m pcc and pcc1."""

ROADMAP = "docs/multilanguage-roadmap.md, Command-line entry"

# (suffix, language, what the program entry still needs)
_PENDING = (
    (".mli", "OCaml", "an interface declares a signature. Compile its .ml implementation as the program"),
)


_FUNCTIONAL = {
    ".ts": "typescript", ".tsx": "typescript",
    ".ss": "scheme", ".scm": "scheme",
    ".ml": "ocaml", ".pl": "prolog", ".hs": "haskell",
}


def functional_language(path: str) -> str:
    """Choose only known frontends, never derive an import from a file name."""
    dot = path.rfind(".")
    return _FUNCTIONAL.get(path[dot:].lower(), "") if dot >= 0 else ""


def pending_language_entry(path: str):
    """Return (language, reason) when PATH's language has no CLI entry, else None."""
    lower = (path or "").lower()
    index = 0
    while index < len(_PENDING):
        suffix, language, reason = _PENDING[index]
        if lower.endswith(suffix):
            return language, reason
        index += 1
    return None


GO_SUFFIX = ".go"
RUST_SUFFIX = ".rs"


def is_go_program(path: str) -> bool:
    return (path or "").lower().endswith(GO_SUFFIX)


def is_rust_program(path: str) -> bool:
    return (path or "").lower().endswith(RUST_SUFFIX)


def is_scala_program(path: str) -> bool:
    return (path or "").lower().endswith(".scala")


def is_java_program(path: str) -> bool:
    return (path or "").lower().endswith(".java")


def pending_language_message(path: str) -> str:
    """The CLI error for PATH, or "" when its language is not pending."""
    found = pending_language_entry(path)
    if found is None:
        return ""
    language, reason = found
    return ("Error: " + language + " source " + path
            + " has no command-line program entry yet: " + reason
            + " (" + ROADMAP + ")")
