"""TypeScript syntax trees: a scanner and a parser, without types or code generation."""
from .statements import parse_source

__all__ = ["parse_source"]
