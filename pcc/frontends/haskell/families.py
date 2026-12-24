"""Type families, as classes whose last type follows from the others.

`type family F a b` is a class `F a b r` without methods, in which a and b determine r.
An equation `F Int b = [b]` is an instance `F Int b r` with r equal to `[b]`. Written
types keep `F a b` until they are complete. `TypeReader.settled` then puts a variable
in its place and adds the constraint `F a b r`. The solver does the rest.
"""
from ..source_tree import Node, SourceError
from .types import Class, match, replace, spine, unsupported


class Families:
    """The part of the elaborator that enters type families and their equations."""

    def declare_family(self, node, scope, own):
        """Enter a family, also one of a class. Returns it."""
        if node.kind == "data-family":
            raise unsupported(node, "a data family", "data-family")
        head = next(item for item in node.children if item.kind == "head")
        name, count = self.module_name + "." + head.value, len(head.children)
        family = Class(name, tuple(self.outer_variable() for _ in range(count + 1)))
        family.dependencies = ((tuple(range(count)), (count,)),)
        family.family = tuple(binder.value for binder in head.children)
        family.closed = any(item.kind == "equations" for item in node.children)
        if head.value in own.types:
            raise SourceError(node.position, f"{head.value} is defined twice")
        self.types.families[name] = own.types[head.value] = family
        scope.add("types", head.value, family)
        scope.add("types", name, family)
        return family

    def equation(self, node, scope):
        """Enter one equation and return its family."""
        left, right = node.children
        names = {name: self.outer_variable() for name in self.types.names(left)}
        for index, item in enumerate(_wildcards(left)):
            names[f"_{index}"], item.value = self.outer_variable(), f"_{index}"
        head, arguments = spine(self.types.read(left, scope, names))
        family = self.types.families.get(getattr(head, "name", None))
        if family is None or len(arguments) != len(family.family):
            raise SourceError(node.position, "an equation must give all arguments of a type family")
        return self.enter_equation(family, names, arguments, self.types.read(right, scope, names), node)

    def enter_equation(self, family, names, arguments, right, node):
        context, names = [], dict(names)

        def fresh():
            names[f"family {len(names)}"] = found = self.outer_variable()
            return found
        right = self.types.settled(right, fresh, context, node)
        result = names["result"] = self.outer_variable()
        self.new_instance(family, tuple(names.values()), tuple(context), (*arguments, result), node, ((result, right),))
        return family

    def associated(self, klass, types, body, scope, node):
        """Enter the equations of an instance, and the defaults of the class for those it lacks."""
        given, scope = set(), scope.child()
        for family in klass.families:  # Like a method, its name counts here even if it is not imported.
            scope.types[family.name.rsplit(".", 1)[-1]] = family
        for item in body:
            if item.kind == "type-instance":
                given.add(self.equation(item, scope))
            elif item.kind == "data-instance":
                raise unsupported(item, "a data family", "data-family")
        for family, default in klass.families.items():
            if default is None or family in given:
                continue
            by_name = dict(zip(klass.names, types))
            arguments = [by_name.get(name) or self.outer_variable() for name in family.family]
            left, right = default.children
            names = {name: self.outer_variable() for name in self.types.names(left)}
            found = {}
            for pattern, argument in zip(spine(self.types.read(left, klass.scope, names))[1], arguments):
                match(pattern, argument, found)
            right = replace(self.types.read(right, klass.scope, names), found)
            variables = {str(index): item for index, item in enumerate(_variables([*types, *arguments]))}
            self.enter_equation(family, variables, arguments, right, node)


def _variables(types):
    from ..inference import variables_of
    return tuple(dict.fromkeys(item for type_ in types for item in variables_of(type_)))


def _wildcards(node):
    """The wildcards of a left side, as nodes that become variables."""
    found = []
    for index, item in enumerate(node.children):
        if item.kind == "wildcard":
            node.children[index] = Node("var", item.position, "_")
            found.append(node.children[index])
        else:
            found.extend(_wildcards(item))
    return found
