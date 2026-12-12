"""Finite owned core Option/Result declarations (not loaded core source).

Identity is the pinned core enum, including defining variant order and generic
parameters. The existing PCC private enum storage is used; no niche layout,
foreign Rust ABI, Iterator, Try/From, lifetime variance or drop semantics are
claimed. Only admitted finite value payloads can reach lowering.
Source contracts: pinned rust-1.90.0/core_option.rs and core_result.rs;
Rust Reference names.preludes.std and patterns.ident.precedent (a path
pattern, including None, wins over a single-segment binding pattern).
"""
from dataclasses import dataclass

from .syntax import Enumeration, Token
from .types import TypeParameter


@dataclass(frozen=True)
class StandardEnumContract:
    name: str
    identity: str
    parameters: tuple[str, ...]
    variants: tuple[tuple[str, tuple[str, ...] | None], ...]


@dataclass(frozen=True)
class StandardEnumVariant:
    owner: StandardEnumContract
    name: str

    @property
    def payload(self):
        for name, payload in self.owner.variants:
            if name == self.name:
                return payload
        raise AssertionError('unknown canonical variant')


OPTION = StandardEnumContract('Option', '<pcc.core-option.finite.v1>', ('T',),
                              (('None', None), ('Some', ('T',))))
RESULT = StandardEnumContract('Result', '<pcc.core-result.finite.v1>', ('T', 'E'),
                              (('Ok', ('T',)), ('Err', ('E',))))
STANDARD_ENUM_TYPES = {entry.name: entry for entry in (OPTION, RESULT)}
STANDARD_ENUM_BY_ID = {entry.identity: entry for entry in STANDARD_ENUM_TYPES.values()}
STANDARD_ENUM_IDS = frozenset(STANDARD_ENUM_BY_ID)
STANDARD_ENUM_MODULES = {entry.name.lower(): entry for entry in STANDARD_ENUM_TYPES.values()}
STANDARD_ENUM_VARIANTS = {name: StandardEnumVariant(entry, name)
                          for entry in STANDARD_ENUM_TYPES.values() for name, _ in entry.variants}


def enum_declaration(identity):
    """Fresh canonical declaration metadata, with already-owned type variables."""
    entry = STANDARD_ENUM_BY_ID[identity]
    def token(name):
        return Token(name, 'name', 1, 1, source_path='<owned-core-enum-contract>')
    parameters = tuple(TypeParameter(identity, index, name)
                       for index, name in enumerate(entry.parameters))
    variables = dict(zip(entry.parameters, parameters))
    declaration = Enumeration(
        token(entry.name), [(token(name), None) for name, _ in entry.variants],
        discriminants={name: index for index, (name, _) in enumerate(entry.variants)},
        payloads={name: tuple(variables[p] for p in payload)
                  for name, payload in entry.variants if payload is not None},
        type_parameters=tuple(token(name) for name in entry.parameters),
        public=True)
    return declaration, parameters
