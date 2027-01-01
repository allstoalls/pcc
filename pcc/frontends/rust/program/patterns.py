"""The types of patterns, and the variables that they bind (Reference: patterns, binding modes)."""
from __future__ import annotations

from .inference import Local
from .items import fields
from .methods import Methods
from .names import VALUES, Def
from .syntax import *
from .tokens import Unsupported
from .types import U8, UNIT, USIZE, array_of, make, reference, slice_of, substitute, tuple_of, value, variable

_PEELED = (StructPattern, TupleStructPattern, TuplePattern, SlicePattern, RangePattern, BoxPattern, DerefPattern)


class Patterns(Methods):
    """The part of the check of a body that is about patterns.

    `scope` is a linked list of the variables: ((name, mark), local, scope before it). The definition of a macro is in
    it as (None, position, scope before it), because a name in that macro means what it did there.
    """
    scope, declared, depth = None, None, 0

    def declare(self, name, mark, type, mutable, pos):
        found = Local(name, type, mutable, pos, self.depth)
        self.tables.locals.append(found)
        self.scope = (name, mark), found, self.scope
        return found

    def local(self, name, mark):
        """The variable that a name means, or None."""
        from .macros import outer_mark
        scope = self.scope
        while scope is not None:
            key, found, scope = scope
            if key is None:
                while mark:
                    outer, macro = outer_mark(mark)
                    if macro.pos != found:
                        break
                    mark = outer
            elif key[0] == name and (key[1] == mark or name == "self"):
                return found
        return None

    def bind_pattern(self, node, type):
        """Check a pattern for values of a type and declare its variables."""
        before, self.declared = self.declared, {}
        self.pattern(node, type, "move")
        self.declared = before

    def constant_name(self, node):
        """The constant or the unit struct that a bare name in a pattern means, or None for a new variable."""
        if node.reference is not None or node.mutable or node.inner is not None:
            return None
        binding = self.module.lexical(node.name, VALUES)
        entity = binding and binding.entity
        if isinstance(entity, Def) and (entity.kind == "const" or entity.kind in ("struct", "variant")
                                        and entity.node.shape == "unit"):
            return entity
        return None

    def pattern(self, node, type, mode):
        kind = node.__class__
        entity = self.constant_name(node) if kind is BindingPattern else None
        path = None
        if kind is PathPattern:
            path = self.pattern_path(node, node.path)
            entity = path[1]
        peel = kind in _PEELED or kind is LiteralPattern and not self.is_reference_literal(node.value) or (
            entity is not None and entity.kind != "const")
        if peel:
            type, mode = self.peel(node, type, mode)
        self.tables.types[node] = type
        if entity is not None:
            if path is None:
                path = "const" if entity.kind == "const" else "unit", entity, self.fresh(entity.parent if (
                    entity.kind == "variant") else entity, node.pos)
            self.path_pattern(node, path, type)
        else:
            _CHECK[kind](self, node, type, mode)

    def peel(self, node, type, mode):
        """A pattern that is not one for references looks through them, and its variables become references."""
        steps = []
        type = self.known(type)
        while type.kind == "ref":
            steps.append(type)
            mode = "ref" if not type.extra or mode == "ref" else "ref mut"
            type = self.known(type.args[0])
        if steps:
            self.tables.implicit[node] = steps
        return type, mode

    def is_reference_literal(self, node):
        if isinstance(node, Literal):
            return node.kind in ("string", "bytes", "c string")
        return isinstance(node, Block)

    # Kinds

    def wild(self, node, type, mode):
        pass

    def binding(self, node, type, mode):
        if node.reference is not None:
            how = node.reference
        elif node.mutable:
            how = "move"
        else:
            how = mode
        found = type if how == "move" else reference(type, how == "ref mut")
        key = node.name, node.mark
        local = self.declared.get(key)
        if local is None:
            local = self.declared[key] = self.declare(node.name, node.mark, found, node.mutable, node.pos)
        else:
            self.equal(local.type, found, node.pos)
        self.tables.resolved[node] = local
        self.tables.modes[node] = how
        if node.inner is not None:
            self.pattern(node.inner, type, mode)

    def literal(self, node, type, mode):
        value = node.value
        if isinstance(value, Literal) and value.kind == "bytes":
            known = self.known(type)
            if known.kind == "ref" and self.known(known.args[0]).kind == "slice":
                self.equal(type, reference(slice_of(U8)), node.pos)
                self.tables.types[value] = self.engine.resolve(type)
                return
        found = self.expression(value, type)
        self.equal(type, found, node.pos)

    def range(self, node, type, mode):
        for end in (node.low, node.high):
            if end is not None:
                self.equal(type, self.expression(end, type), node.pos)

    def ref(self, node, type, mode):
        known = self.known(type)
        if known.kind != "ref":
            inner = variable("type", node.pos)
            self.equal(type, reference(inner, node.mutable), node.pos)
            known = self.known(type)
        elif bool(known.extra) != bool(node.mutable):
            self.mismatch(type, reference(known.args[0], node.mutable), node.pos)
        self.pattern(node.inner, known.args[0], "move")

    def rest_of(self, elements):
        """The position of `..` among the elements, or None."""
        at = [n for n, e in enumerate(elements) if isinstance(e, RestPattern) or isinstance(e, BindingPattern) and (
            isinstance(e.inner, RestPattern))]
        if len(at) > 1:
            self.error("`..` can only be used once in a pattern", elements[at[1]].pos)
        return at[0] if at else None

    def matched(self, node, elements, types, mode):
        """Check elements against types, where `..` stands for those that are left out."""
        rest = self.rest_of(elements)
        if rest is None and len(elements) != len(types) or rest is not None and len(elements) - 1 > len(types):
            self.error("the pattern has %d fields, but the value has %d" % (len(elements), len(types)), node.pos)
        for number, element in enumerate(elements):
            if number == rest:
                continue
            index = number if rest is None or number < rest else number - len(elements) + len(types)
            self.pattern(element, types[index], mode)

    def tuple(self, node, type, mode):
        rest = self.rest_of(node.elements)
        known = self.known(type)
        if known.kind != "tuple":
            if rest is not None:
                known = self.must_know(type, node.pos)
                self.mismatch(known, UNIT, node.pos)
            known = tuple_of([variable("type", e.pos) for e in node.elements])
            self.equal(type, known, node.pos)
            self.tables.types[node] = known
        self.matched(node, node.elements, known.args, mode)

    def slice(self, node, type, mode):
        known = self.must_know(type, node.pos)
        rest = self.rest_of(node.elements)
        if known.kind == "array":
            element, length = known.args[0], self.engine.resolve(known.args[1])
            if length.kind == "infer" and rest is None:
                self.equal(length, value(len(node.elements), USIZE), node.pos)
            tail = None
            if rest is not None:
                length = self.engine.evaluated(length)
                if length.kind != "value":
                    raise Unsupported("a slice pattern with `..` for an array of unknown length", node.pos)
                tail = array_of(element, length.item - len(node.elements) + 1)
        elif known.kind == "slice":
            element = known.args[0]
            tail = known
        else:
            self.error("expected an array or a slice, found `" + repr(self.engine.resolve(known)) + "`", node.pos)
        for number, one in enumerate(node.elements):
            if number != rest:
                self.pattern(one, element, mode)
            elif isinstance(one, BindingPattern):
                bound = BindingPattern(one.pos, one.name, one.mark, one.reference, one.mutable)
                self.tables.extra[one] = bound
                self.tables.types[one] = self.tables.types[bound] = tail
                self.binding(bound, tail, mode)

    def path_pattern(self, node, path, type):
        """A constant, or a struct or variant without fields."""
        kind, item, args = path
        self.tables.resolved[node] = path
        if kind == "const":
            from .items import type_of
            self.equal(type, self.normalize(substitute(type_of(item), args), node.pos), node.pos)
        elif kind == "unit":
            owner = item.parent if item.kind == "variant" else item
            self.equal(type, make("adt", owner, args), node.pos)
        else:
            self.error("expected a pattern, found `" + repr(item) + "`", node.pos)

    def pattern_path(self, node, path):
        found = self.resolve_value(path, node.pos)
        if found[0] not in ("const", "unit"):
            if found[0] == "constructor":
                self.error("`" + str(path) + "` has fields that the pattern must name", node.pos)
            self.error("expected a constant or a variant, found `" + str(path) + "`", node.pos)
        return found

    def tuple_struct(self, node, type, mode):
        kind, item, args = self.resolve_value(node.path, node.pos)
        if kind != "constructor":
            self.error("expected a tuple struct or a tuple variant, found `" + str(node.path) + "`", node.pos)
        owner = item.parent if item.kind == "variant" else item
        self.equal(type, make("adt", owner, args), node.pos)
        self.tables.resolved[node] = kind, item, args
        self.matched(node, node.elements, self.field_types(item, args, node.pos), mode)

    def field_types(self, item, args, pos):
        return [self.normalize(substitute(f.type, args), pos) for f in fields(item)]

    def struct(self, node, type, mode):
        item, args = self.struct_path(node.path)
        owner = item.parent if item.kind == "variant" else item
        self.equal(type, make("adt", owner, args), node.pos)
        self.tables.resolved[node] = "struct", item, args
        table, seen = {f.name: f for f in fields(item)}, set()
        for one in node.fields:
            found = table.get(one.name)
            if found is None:
                self.error("`" + repr(item) + "` does not have a field named `" + one.name + "`", one.pos)
            if one.name in seen:
                self.error("the field `" + one.name + "` is bound several times in the pattern", one.pos)
            seen.add(one.name)
            self.accessible(found, one.pos)
            self.tables.resolved[one] = found.index
            self.pattern(one.pattern, self.normalize(substitute(found.type, args), one.pos), mode)
        if not node.rest and item.kind != "union" and len(seen) != len(table):
            left = [n for n in table if n not in seen]
            self.error("the pattern does not mention the field `" + left[0] + "`", node.pos)

    def accessible(self, field, pos):
        if field.visibility is not None and not self.module.within(field.visibility):
            self.error("the field `" + field.name + "` is private", pos)

    def alternatives(self, node, type, mode):
        for one in node.alternatives:
            self.pattern(one, type, mode)

    def box(self, node, type, mode):
        known = self.must_know(type, node.pos)
        if not self.is_box(known):
            self.error("expected a `Box`, found `" + repr(self.engine.resolve(known)) + "`", node.pos)
        self.pattern(node.inner, known.args[0], mode)

    def deref(self, node, type, mode):
        raise Unsupported("a `deref!` pattern", node.pos)

    def guarded(self, node, type, mode):
        raise Unsupported("a guard inside a pattern", node.pos)

    def rest(self, node, type, mode):
        self.error("`..` is not allowed here", node.pos)


_CHECK = {WildPattern: Patterns.wild, BindingPattern: Patterns.binding, LiteralPattern: Patterns.literal,
          RangePattern: Patterns.range, RefPattern: Patterns.ref, TuplePattern: Patterns.tuple,
          SlicePattern: Patterns.slice, TupleStructPattern: Patterns.tuple_struct, StructPattern: Patterns.struct,
          OrPattern: Patterns.alternatives, BoxPattern: Patterns.box, DerefPattern: Patterns.deref,
          GuardPattern: Patterns.guarded, RestPattern: Patterns.rest}
