"""Source languages without a command-line program entry yet.

`pcc FILE`, `python -m pcc FILE` and `pcc1 FILE` share this table (all three
reach cli_core in process). A file of a listed language fails here with an
explicit boundary instead of being parsed as C. These are the languages of the
final list in docs/project-intent.md that pcc cannot compile yet: Scala has no
frontend, the others have only a parser. Go, Rust and Java have program routes
(pcc/driver/cli_go_program.py, cli_rust_program.py, cli_java_program.py), which
cli_core imports on use and native pcc1 contains. The plan that removes the
rows is "Command-line entry" in docs/multilanguage-roadmap.md.
"""

ROADMAP = "docs/multilanguage-roadmap.md, Command-line entry"

# (suffix, language, what the program entry still needs)
_PENDING = (
    (".scala", "Scala", "pcc has no Scala frontend; projects/spark-4.3.0 is its target"),
    (".ts", "TypeScript", "pcc parses TypeScript but does not compile it; the pcc-node runtime sources are its target"),
    (".tsx", "TypeScript", "pcc parses TypeScript but does not compile it; the pcc-node runtime sources are its target"),
    (".ss", "Scheme", "pcc parses Scheme but does not compile it; projects/ChezScheme-10.4.1 is its target"),
    (".ml", "OCaml", "pcc parses OCaml but does not compile it; projects/ocaml-5.5.2 is its target"),
    (".mli", "OCaml", "pcc parses OCaml but does not compile it; projects/ocaml-5.5.2 is its target"),
    (".pl", "Prolog", "pcc parses Prolog but does not compile it; projects/scryer-prolog-0.10.0 is its target"),
    (".hs", "Haskell", "pcc parses Haskell but does not compile it; projects/ghc-9.14.2 is its target"),
)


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
