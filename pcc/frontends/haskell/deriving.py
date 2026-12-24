"""The methods of derived instances, as Haskell source.

Names that start with `pcc'` are those of the library, whatever the module has
in scope. The text is parsed and checked like a written instance.
"""
from ..inference import variables_of
from ..source_tree import SourceError
from .types import spine


TRUE, EQUAL = "pcc'true", "pcc'equal"


def constructor_name(info):
    return info.short


def prefix(name):
    return "(" + name + ")" if name.startswith(":") else name


def pattern(info, letter):
    names = [letter + str(index) for index in range(info.arity)]
    return "(" + " ".join([prefix(constructor_name(info)), *names]) + ")", names


def _eq(data):
    lines = []
    for info in data.constructors:
        left, names = pattern(info, "a")
        right, others = pattern(info, "b")
        body = None
        for a, b in reversed(list(zip(names, others))):
            body = f"pcc'eq {a} {b}" if body is None else f"pcc'both (pcc'eq {a} {b}) ({body})"
        lines.append(f"(==) {left} {right} = {body or TRUE}")
    if len(data.constructors) > 1:
        lines.append("(==) _ _ = pcc'false")
    return lines or ["(==) _ _ = pcc'true"]


def _ord(data):
    if all(not info.arity for info in data.constructors):
        if not data.constructors:
            return ["compare _ _ = pcc'equal"]
        return ["compare a b = pcc'compareInt (pcc'constant a) (pcc'constant b)",
                "(<) a b = pcc'lessInt (pcc'constant a) (pcc'constant b)"]
    lines = []
    for info in data.constructors:
        left, names = pattern(info, "a")
        right, others = pattern(info, "b")
        body = None
        for a, b in reversed(list(zip(names, others))):
            body = f"pcc'compare {a} {b}" if body is None else f"pcc'thenCompare (pcc'compare {a} {b}) ({body})"
        lines.append(f"compare {left} {right} = {body or EQUAL}")
    if len(data.constructors) > 1:
        lines.append("compare a b = pcc'compareInt (index a) (index b) where {")
        lines.extend(f"  index {pattern(info, 'c')[0]} = {info.index};" for info in data.constructors)
        lines.append(" }")
    return _joined(lines)


def _joined(lines):
    """Join the lines of a `where` block to the line that opens it."""
    result = []
    for line in lines:
        if result and (line.startswith(" ") or line.startswith("  ")):
            result[-1] += line
        else:
            result.append(line)
    return result


def _show(data):
    lines = []
    for info in data.constructors:
        name = constructor_name(info)
        left, names = pattern(info, "a")
        if not names:
            lines.append(f'showsPrec _ {left} = pcc\'showString "{prefix(name)}"')
            continue
        level, fixity = 10, None
        if info.fields:
            parts = [f'pcc\'showString "{prefix(name)} {{"']
            for index, (field, a) in enumerate(zip(info.fields, names)):
                field = field if field[0].isalpha() or field[0] == "_" else "(" + field + ")"
                parts.append(f'pcc\'showString "{", " if index else ""}{field} = "')
                parts.append(f"pcc'showsPrec 0 {a}")
            parts.append('pcc\'showString "}"')
        elif name.startswith(":") and len(names) == 2:
            fixity = getattr(info, "fixity", None) or ("infixl", 9)
            level = fixity[1]
            parts = [f"pcc'showsPrec {level + 1} a0", f'pcc\'showString " {name} "', f"pcc'showsPrec {level + 1} a1"]
        else:
            parts = [f'pcc\'showString "{prefix(name)} "']
            for index, a in enumerate(names):
                if index:
                    parts.append('pcc\'showString " "')
                parts.append(f"pcc'showsPrec 11 {a}")
        body = parts[-1]
        for part in reversed(parts[:-1]):
            body = f"pcc'compose ({part}) ({body})"
        lines.append(f"showsPrec d {left} = pcc'showParen (pcc'lessInt {level} d) ({body})")
    return lines or ['showsPrec _ _ = pcc\'showString ""']


def _enum(data):
    names = [constructor_name(info) for info in data.constructors]
    last = len(names) - 1
    lines = ["fromEnum a = pcc'constant a",
             f"toEnum n = if pcc'validTag n {last} then pcc'fromConstant n else pcc'badEnum",
             f"succ a = if pcc'lessInt (pcc'constant a) {last} then pcc'fromConstant (pcc'plusInt (pcc'constant a) 1)"
             " else pcc'badSucc",
             "pred a = if pcc'lessInt 0 (pcc'constant a) then pcc'fromConstant (pcc'plusInt (pcc'constant a) (-1))"
             " else pcc'badPred",
             f"enumFrom a = pcc'enumConstants (pcc'constant a) {last}",
             "enumFromTo a b = pcc'enumConstants (pcc'constant a) (pcc'constant b)",
             f"enumFromThen a b = pcc'enumThen (pcc'constant a) (pcc'constant b) "
             f"(if pcc'lessInt (pcc'constant b) (pcc'constant a) then 0 else {last})",
             "enumFromThenTo a b c = pcc'enumThen (pcc'constant a) (pcc'constant b) (pcc'constant c)"]
    return lines


def _bounded(data):
    if all(not info.arity for info in data.constructors):
        first, last = data.constructors[0], data.constructors[-1]
        return [f"minBound = {constructor_name(first)}", f"maxBound = {constructor_name(last)}"]
    info, = data.constructors
    return [" ".join([f"{name} =", prefix(constructor_name(info)), *(["pcc'" + name] * info.arity)])
            for name in ("minBound", "maxBound")]


def _ix(data):
    return ["range (a, b) = pcc'enumConstants (pcc'constant a) (pcc'constant b)",
            "index (a, b) c = pcc'indexConstants (pcc'constant a) (pcc'constant b) (pcc'constant c)",
            "inRange (a, b) c = pcc'both (pcc'notLess (pcc'constant c) (pcc'constant a)) "
            "(pcc'notLess (pcc'constant b) (pcc'constant c))"]


class _Mapped:
    """How a derived Functor, Foldable or Traversable reaches the last type parameter."""

    def __init__(self, data, inner):
        self.variable, self.inner, self.serial = data.parameters[-1], inner, 0

    def step(self, type_, backwards=False):
        """A function for values of the type, or None when the parameter does not occur.

        The argument of a function goes `backwards`: from the new type to the old one.
        """
        if self.variable not in variables_of(type_):
            return None
        head, arguments = spine(type_)
        if head is self.variable:
            if backwards or arguments:
                raise SourceError("a derived instance", "the last type parameter is used in a way that has no Functor")
            return "f"
        name = getattr(head, "name", "")
        if name == "->" and self.inner == "pcc'fmap":
            before, after = (self.step(item, backwards is not turned) or "pcc'id"
                             for item, turned in zip(arguments, (True, False)))
            return f"(pcc'around {before} {after})"
        if name[:2] == "(,":
            return self.tuple(name, [self.step(item, backwards) for item in arguments])
        below = self.step(arguments[-1], backwards)
        return None if below is None else f"({self.inner} {below})"

    def tuple(self, name, steps):
        self.serial += 1
        names = [f"t{self.serial}_{index}" for index in range(len(steps))]
        left = "(" + ", ".join(names) + ")"
        if self.inner == "pcc'fmap":
            return f"(\\{left} -> (" + ", ".join(
                item if step is None else f"{step} {item}" for item, step in zip(names, steps)) + "))"
        if self.inner == "pcc'traverse":
            return f"(\\{left} -> " + self.collected(name, names, steps) + ")"
        body = f"r{self.serial}"
        for item, step in reversed(list(zip(names, steps))):
            body = body if step is None else f"({step} {item} {body})"
        return f"(\\{left} r{self.serial} -> {body})"

    @staticmethod
    def collected(function, names, steps):
        body = "pcc'pure " + prefix(function)
        for item, step in zip(names, steps):
            body = f"pcc'apply# ({body}) " + (f"(pcc'pure {item})" if step is None else f"({step} {item})")
        return body


def _functor(data):
    lines, mapped = [], _Mapped(data, "pcc'fmap")
    for info in data.constructors:
        left, names = pattern(info, "a")
        steps = [mapped.step(type_) for type_ in info.parameters]
        lines.append(f"fmap f {left} = " + " ".join([prefix(constructor_name(info)), *(
            a if step is None else f"({step} {a})" for a, step in zip(names, steps))]))
    return lines


def _foldable(data):
    lines, mapped = [], _Mapped(data, "pcc'flipFoldr")
    for info in data.constructors:
        left, names = pattern(info, "a")
        body = "z"
        for a, type_ in reversed(list(zip(names, info.parameters))):
            step = mapped.step(type_)
            if step is not None:
                body = f"({step} {a} {body})"
        lines.append(f"foldr f z {left} = {body}")
    return lines


def _traversable(data):
    lines, mapped = [], _Mapped(data, "pcc'traverse")
    for info in data.constructors:
        left, names = pattern(info, "a")
        steps = [mapped.step(type_) for type_ in info.parameters]
        lines.append(f"traverse f {left} = " + mapped.collected(constructor_name(info), names, steps))
    return lines


def _read(data):
    choices = []
    for info in data.constructors:
        name, count, level = constructor_name(info), info.arity, 10
        _, names = pattern(info, "a")
        if info.fields:
            level, steps = 11, [*_tokens(name), "{"]
            for index, (field, a) in enumerate(zip(info.fields, names)):
                steps += [","] * bool(index) + [*_tokens(field), "=", (a, 0)]
            steps.append("}")
        elif name.startswith(":") and count == 2:
            level = (info.fixity or ("infixl", 9))[1]
            steps = [("a0", level + 1), name, ("a1", level + 1)]
        else:
            steps = [*_tokens(name), *((a, 11) for a in names)]
        parts = []
        for index, step in enumerate(steps):
            text = f'("{step}", r{index + 1}) <- pcc\'lex r{index}' if isinstance(step, str) else \
                f"({step[0]}, r{index + 1}) <- pcc'readsPrec {step[1]} r{index}"
            parts.append(text)
        value = " ".join([prefix(name), *names])
        nested = f"(pcc'lessInt {level} d)" if count else "pcc'false"
        choices.append(f"pcc'readParen {nested} (\\r0 -> [({value}, r{len(steps)}) | {', '.join(parts)}]) r")
    body = "[]"
    for choice in reversed(choices):
        body = choice if body == "[]" else f"pcc'append ({choice}) ({body})"
    return [f"readsPrec d r = {body}"]


def _data(data):
    lines, unfolded, known = [], "pcc'wrongConstr c", []
    for index, info in reversed(list(enumerate(data.constructors, 1))):
        left, names = pattern(info, "a")
        folded = f"(z {prefix(constructor_name(info))})"
        for a in names:
            folded = f"(k {folded} {a})"
        lines.append(f"gfoldl k z {left} = {folded}")
        lines.append(f"toConstr x@{left} = pcc'indexConstr (pcc'dataTypeOf x) {index}")
        whole = "(k " * len(names) + f"(z {prefix(constructor_name(info))})" + ")" * len(names)
        unfolded = whole if index == len(data.constructors) else \
            f"case pcc'constrIndex c of {{ {index} -> {whole}; _ -> {unfolded} }}"
        fields = ", ".join(f'"{name}"' for name in info.fields or ())
        shown = constructor_name(info)
        known.insert(0, f'("{shown}", [{fields}], {"True" if shown.startswith(":") else "False"})')
    lines.sort()  # The clauses of a function are neighbours.
    lines.append(f"gunfold k z c = {unfolded}")
    lines.append(f"dataTypeOf _ = pcc'derivedType \"{data.name}\" [{', '.join(known)}]")
    return lines


def _tokens(name):
    return [name] if name[0].isalpha() or name[0] == "_" else ["(", name, ")"]


_MAKERS = {
    "Eq": _eq, "Ord": _ord, "Show": _show, "Enum": _enum, "Bounded": _bounded, "Ix": _ix, "Read": _read,
    "Functor": _functor, "Foldable": _foldable, "Traversable": _traversable, "Data": _data,
}


def instance_text(klass, data):
    """The body of the instance, or None when the class cannot be derived."""
    if klass not in _MAKERS:
        return None
    return "\n".join(line + ";" for line in _MAKERS[klass](data))
