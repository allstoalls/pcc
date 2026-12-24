"""The syntax of OCaml: a scanner and a parser, without typing or code generation."""
from pcc.frontends.source_tree import SourceError
from pcc.frontends.ocaml.modules import ModuleParser


def parse_source(text, filename):
    """The tree of an implementation, or of an interface when `filename` ends in `.mli`."""
    parser = ModuleParser(text, filename)
    try:
        return parser.interface() if filename.endswith(".mli") else parser.implementation()
    except RecursionError:
        raise SourceError(parser.token.position, "brackets or definitions are nested too deeply",
                          code="ocaml.unsupported.nesting-depth") from None
