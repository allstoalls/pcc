"""Class partial specializations with parameter packs.

N4659 [temp.class.spec], [temp.variadic], [temp.deduct.type]/5,9,10. In

    template<class R, class... A> struct S<R(A...)> { ... };

the arguments of a specialization give the number of elements of each pack: some
function type or template-id in them has that many parameters or arguments.
pack_expansion.py writes the definition out for these numbers, and it becomes an
ordinary partial specialization, a variant. class_template_partials.py matches
and orders the variants. At most one of a template's variants fits.
"""
from itertools import product

from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.pack_expansion import Expansion, Group, clauses, ellipsis, read, tokens_of, unsupported
from pcc.frontends.cpp.parameter_packs import balanced_end, class_body, header_end
from pcc.frontends.cpp.template_ordering import template_id
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, FunctionType, MemberPointerType, PointerType, ReferenceType, VolatileType,
)


def ahead(parser):
    """Whether the template parameters at the cursor have a pack and those of a partial specialization follow."""
    tokens = parser.cursor.tokens
    after, pack = header_end(tokens, parser.cursor.position)
    if not pack or tokens[after].value not in ("class", "struct"):
        return False
    from pcc.frontends.cpp.member_pointers import separator_at
    after += 1 + separator_at(tokens, after + 1)
    while tokens[after].kind == "ID" and separator_at(tokens, after + 1):
        after += 1 + separator_at(tokens, after + 1)
    return tokens[after].kind == "ID" and tokens[after + 1].value == "<"


def parse(parser, member_definition=None):
    """The partial specialization whose `template` is before the cursor, in a class if that has a definition."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    from pcc.frontends.cpp.class_templates import named_template
    from pcc.frontends.cpp.declarators import parse_qualified_name
    end = header_end(tokens, start)[0]
    parser.cursor.position = end + 1
    path = parse_qualified_name(parser.cursor, parser._identifier, reject_template_ids=False)
    name = path.identifier
    end = class_body(tokens, end)
    primary = (named_template(parser, parser.scope, path)
               if path.global_scope or len(path.parts) > 1 or name.value not in parser.scope.names
               else parser.scope.names[name.value])
    if primary is None or primary.kind != "class-template":
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "partial class template requires its primary declaration in this namespace", name.coord)
    parser.cursor.position = balanced_end(tokens, end) if tokens[end].value == "{" else end
    parser._expect(";")
    PartialPack(parser, primary, tokens[start - 1:parser.cursor.position], member_definition).declare()


class PartialPack:
    """One partial specialization with packs, and its variants."""

    def __init__(self, parser, primary, tokens, member_definition=None):
        self.parser, self.primary, self.scope = parser, primary, parser.scope
        from pcc.frontends.cpp.class_templates import definition_serial
        self.member_definition, self.retained = member_definition, parser.retained_parameters
        self.serial, self.variants_by_length = definition_serial(primary.dtype), {}
        saved = self._enter(tokens)
        try:
            self.keyword, self.header, self.key, *rest = read(parser, tokens)
            at = [isinstance(item, Group) for item in rest].index(True)
            self.path, self.name = rest[:at], rest[at - 1]
            self.arguments, *self.rest = rest[at:]
        finally:
            self._leave(saved)
        self.packs, parameters = {}, clauses(self.header.items)
        self.declared = len(parameters)
        for clause, _ in parameters:
            at = ellipsis(clause)
            if at:
                pack = clause[-1].value if len(clause) == at[0] + 2 else ""
                self.packs[pack] = self._places(self.arguments, pack, True)
                self._check(pack, clause[at[0]].coord)

    def _enter(self, tokens):
        from pcc.frontends.cpp.retained_class_templates import enter
        return enter(self.parser, tokens, self.scope, self.retained, self.serial)

    def _leave(self, saved):
        from pcc.frontends.cpp.retained_class_templates import leave
        leave(self.parser, saved)

    def _places(self, group, pack, top=False):
        """Each list with an expansion of the pack: (top level, bracket, other items, whether it is the last).

        The arguments of an alias template do not tell the number of other items in the type that it names.
        """
        found, parts = [], [clause for clause, _ in clauses(group.items) if clause and ellipsis(clause) != [0]]
        for clause in parts:
            if ellipsis(clause) == [len(clause) - 1] and any([token.value == pack for token in tokens_of(clause)]):
                if any([other is not clause and ellipsis(other) for other in parts]):
                    unsupported(group.opening.coord, "two packs in one list of a partial specialization are not implemented")
                others = None if group.alias else len(parts) - 1
                found.append((top, group.kind, others, clause is parts[-1]))
                continue
            for item in clause:
                if isinstance(item, Group):
                    found += self._places(item, pack)
        return found

    def _check(self, pack, coord):
        """[temp.class.spec]/8.3, [temp.deduct.type]/5: nothing would deduce another pack."""
        if not any([last for *_, last in self.packs[pack]]):
            raise CppDiagnostic("cpp.invalid-pack", "a pack of a partial specialization must end an argument list", coord)

    @property
    def names_all(self):
        """Whether the arguments are those of the primary template, as in `struct S<T, P...>`."""
        return len(self.packs) == 1 and next(iter(self.packs.values()))[0][0]

    def declare(self):
        lengths = (1,) * len(self.packs)
        self.canonical = self.variants_by_length[lengths] = self._bind(lengths)
        from pcc.frontends.cpp.templates import type_key
        self.identity = tuple(map(type_key, self.canonical.partial_arguments)), self.canonical.pack_elements
        partials = self.primary.dtype.partial_patterns
        for index, other in enumerate(partials):
            if getattr(other, "identity", None) == self.identity:
                if self.defines and other.defines:
                    raise CppDiagnostic("cpp.redeclaration", "duplicate class template partial specialization",
                                        self.name.coord)
                if not self.defines:
                    return
                partials[index] = self
        from pcc.frontends.cpp.class_template_partials import declared, match, require_unused
        require_unused(self.parser, self.primary, lambda arguments: any([
            match(variant, arguments) is not None for variant in self.variants(arguments)]), self.name.coord)
        declared(self.parser, self.primary, self, self.name.coord)

    @property
    def defines(self):
        """Whether a class body follows the arguments."""
        return any([isinstance(item, Group) and item.kind == "{" for item in self.rest])

    def _bind(self, lengths):
        """The partial specialization with these numbers of elements."""
        expansion = Expansion(self.parser, lengths)
        tokens = expansion.write_partial(self.keyword, self.header, [self.key, *self.path, self.arguments], self.rest)
        template = self.primary.dtype
        partials, template.partial_patterns = template.partial_patterns, []
        saved = self._enter(tokens)
        try:
            self.parser.partial_variant = self
            self.parser._template(member_definition=self.member_definition)
            variant, = template.partial_patterns
        finally:
            template.partial_patterns = partials
            self._leave(saved)
        variant.definition_serial, variant.pack_elements = self.serial, frozenset(expansion.elements)
        return variant

    def _without_body(self, lengths, error):
        """[temp.inst] A body expansion can fail even when its header
        matches. Ordering needs the header alone. Only completing this
        specialization requires its member declarations."""
        rest = self.rest
        for body, item in enumerate(rest):
            if isinstance(item, Group) and item.kind == "{":
                self.rest = [Group(item.opening, [], item.closing), *rest[body + 1:]]
                break
        else:
            raise error
        try:
            variant = self._bind(lengths)
            variant.pack_body_error = CppDiagnostic(error.code, error.message, error.coord)
            return variant
        except SubstitutionFailure:
            return None
        finally:
            self.rest = rest

    def variants(self, arguments):
        """The variants that can match these arguments."""
        found = {"<": set(), "(": set()}
        _lengths(arguments, found)
        candidates = []
        for places in self.packs.values():
            lengths = set()
            for top, bracket, others, _ in places:
                if others is None:
                    lengths.update(range(max(found["<"] | found["("], default=-1) + 1))
                else:
                    lengths.update([length - others for length in ([len(arguments)] if top else found.get(bracket, ()))])
            candidates.append(sorted([length for length in lengths if length >= 0]))
        for lengths in product(*candidates):
            if lengths not in self.variants_by_length:
                try:
                    self.variants_by_length[lengths] = self._bind(lengths)
                except SubstitutionFailure:
                    # An argument that names no parameter with these lengths
                    # is no type, so nothing matches (`void_t<typename C<P...>::type>`).
                    self.variants_by_length[lengths] = None
                except CppDiagnostic as error:
                    if error.code != "cpp.invalid-pack":
                        raise
                    self.variants_by_length[lengths] = self._without_body(lengths, error)
            if self.variants_by_length[lengths] is not None:
                yield self.variants_by_length[lengths]


def _lengths(types, found):
    """Collect the numbers of arguments and of function parameters in these types."""
    pending = list(types)
    while pending:
        dtype = pending.pop()
        if isinstance(dtype, (ConstType, VolatileType)):
            pending.append(dtype.base)
        elif isinstance(dtype, PointerType):
            pending.append(dtype.pointee)
        elif isinstance(dtype, ReferenceType):
            pending.append(dtype.referent)
        elif isinstance(dtype, ArrayType):
            pending.append(dtype.element)
        elif isinstance(dtype, MemberPointerType):
            pending += [dtype.owner, dtype.function]
        elif isinstance(dtype, FunctionType):
            found["("].add(len(dtype.parameters))
            pending += [dtype.result, *dtype.parameters]
        else:
            symbol, arguments = template_id(dtype)
            if symbol is not None:
                found["<"].add(len(arguments))
                pending += arguments
