"""Crates, modules and names (Reference: names; Rust 2018 paths).

Collecting a crate reads its modules in order, because `macro_rules!` has textual scope. A macro that is only found
through an import waits until everything else is read. Names are looked up on demand: an import is followed when
something asks for its name, so no order between imports is needed.
"""
from __future__ import annotations

import os

from .expansion import Context, builtin_name
from .macros import Macro, outer_mark
from .procedural import attribute_tokens, configured
from .parser import Parser, parsed
from .syntax import *
from .tokens import END, GROUP, SOURCES, RustError, tokenize

TYPES, VALUES, MACROS = "types", "values", "macros"
_KINDS = {Fn: "fn", Struct: "struct", Enum: "enum", Const: "const", Static: "static", TypeAlias: "type", Trait: "trait"}
PRIMITIVES = frozenset("""bool char str i8 i16 i32 i64 i128 isize u8 u16 u32 u64 u128 usize f16 f32 f64 f128""".split())


class Primitive:
    """A built-in type as what a path names."""
    __slots__ = ("name",)
    kind = "primitive"

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


_PRIMITIVES = {name: Primitive(name) for name in PRIMITIVES}


class Attributes:
    """The active attributes of an item by path."""
    __slots__ = ("found",)

    def __init__(self, attributes):
        found = {}
        for attribute in attributes:
            found.setdefault(attribute.path, []).append(attribute)
        self.found = found

    def __contains__(self, path):
        return path in self.found

    def get(self, path):
        return self.found.get(path, ())

    def text(self, path):
        """The string of `#[path = "text"]`."""
        for attribute in self.found.get(path, ()):
            if len(attribute.tokens) == 2 and attribute.tokens[1].value:
                value = attribute.tokens[1]
                return value.items[0].value[1] if value.kind == "group" else value.value[1]
            if len(attribute.tokens) == 4 and attribute.tokens[1].text == "stringify":
                return "".join(t.text for t in attribute.tokens[3].items)
        return None

    def words(self, path):
        """The words in `#[path(a, b = "c", d(e))]`: each word with the tokens that belong to it."""
        words = []
        for attribute in self.found.get(path, ()):
            if attribute.tokens and attribute.tokens[0].kind == "group":
                current = None
                for token in attribute.tokens[0].items:
                    if token.text == "," and token.kind == "punctuation":
                        current = None
                    elif current is None:
                        current = (token.text, [])
                        words.append(current)
                    else:
                        current[1].append(token)
        return words

    def has(self, path, word):
        return any(found == word for found, _ in self.words(path))


class Def:
    """An item. `parent` is the trait or the impl of an associated one, the enum of a variant.

    `kind` is "fn", "struct", "union", "enum", "variant", "const", "static", "type", "trait", "impl" or
    "foreign type". Later phases keep what they find out about it here.
    """

    def __init__(self, kind, name, node, module, visibility, parent=None, context=None):
        self.kind, self.name, self.node, self.module, self.visibility = kind, name, node, module, visibility
        self.parent, self.context, self.crate = parent, context, module.crate
        self.attributes = Attributes(node.attributes)
        self.members, self.tokens = {}, None

    @property
    def pos(self):
        return self.node.pos

    def path(self):
        if self.parent is not None:
            if self.parent.kind == "impl":
                return self.parent.path() + "::" + self.name
            return self.parent.path() + "::" + self.name
        name = self.name or "{impl#%d}" % self.number
        return self.module.path() + "::" + name

    def __repr__(self):
        return self.path()


class Binding:
    """What a name means, and the module in which it can be used (None: everywhere)."""
    __slots__ = ("entity", "visibility", "pos")

    def __init__(self, entity, visibility, pos=0):
        self.entity, self.visibility, self.pos = entity, visibility, pos


class Import:
    __slots__ = ("tree", "module", "visibility", "context", "found", "active", "used")

    def __init__(self, tree, module, visibility, context):
        self.tree, self.module, self.visibility, self.context = tree, module, visibility, context
        self.found, self.active = {}, set()


class Module:
    """`kind` is "module", or "block" for the items in a block."""
    kind = "module"

    def __init__(self, crate, parent, name, directory="", kind="module"):
        self.crate, self.parent, self.name, self.directory, self.kind = crate, parent, name, directory, kind
        self.names = {TYPES: {}, VALUES: {}, MACROS: {}}
        self.imports, self.globs, self.unnamed, self.cache, self.active = {}, [], [], {}, set()
        self.traits = None  # Those in scope, for `traits`.
        self.inline = False  # Whether it stands in the file of its parent.
        self.normal = self if kind == "module" else parent.normal
        self.attributes = Attributes([])

    def path(self):
        if self.parent is None:
            return self.name
        return self.parent.path() + "::" + self.name

    def __repr__(self):
        return self.path()

    def within(self, other):
        """Whether what is private to `other` can be used here."""
        module = self.normal
        if module.crate.privileged:
            return True
        while module is not None:
            if module is other:
                return True
            module = module.parent and module.parent.normal
        return False

    def define(self, namespace, name, entity, visibility, pos=0):
        table = self.names[namespace]
        if name in table and namespace != MACROS:
            raise RustError("the name `" + name + "` is defined several times", pos)
        table[name] = Binding(entity, visibility, pos)
        PROGRESS.count += 1

    def find(self, name, namespace):
        """The binding of a name in this module itself: an item, an import or a glob import. None if there is none."""
        binding = self.names[namespace].get(name)
        if binding is not None:
            return binding
        key = name, namespace
        cached = self.cache.get(key)
        if cached is not None and cached[0] == PROGRESS.count:
            return cached[1]
        if key in self.active:
            PROGRESS.cut += 1
            return None
        self.active.add(key)
        cut = PROGRESS.cut
        try:
            binding = self.imported(name, namespace)
        finally:
            self.active.discard(key)
        if binding is not None or PROGRESS.cut == cut:
            self.cache[key] = PROGRESS.count, binding
        return binding

    def imported(self, name, namespace):
        for item in self.imports.get(name, ()):
            binding = follow(item, namespace)
            if binding is not None:
                return Binding(binding.entity, item.visibility, item.tree.pos)
        found = None
        for item in self.globs:
            source = glob_source(item)
            if source is None or source is self:
                continue
            binding = source.find(name, namespace) if isinstance(source, Module) else _variant(source, name)
            if binding is None or binding.visibility is not None and not self.within(binding.visibility):
                continue
            if found is None:
                found = Binding(binding.entity, narrower(item.visibility, binding.visibility), item.tree.pos)
            elif found.entity is not binding.entity:
                return Binding(Ambiguous(name, found, binding), None, item.tree.pos)
        return found

    def lexical(self, name, namespace):
        """The meaning of a name where no path leads to it."""
        module = self
        while True:
            binding = module.find(name, namespace)
            if binding is not None:
                return binding
            if module.kind != "block":
                break
            module = module.parent
        crate = self.crate
        if namespace is TYPES:
            other = crate.externs.get(name)
            if other is not None:
                return Binding(other.root, None)
        elif namespace is MACROS:
            macro = crate.macro_prelude.get(name)
            if macro is not None:
                return Binding(macro, None)
        if crate.prelude is not None:
            binding = crate.prelude.find(name, namespace)
            if binding is not None:
                return binding
        if namespace is TYPES and name in _PRIMITIVES:
            return Binding(_PRIMITIVES[name], None)
        return None


class Ambiguous:
    """Two glob imports give a name different meanings. It is an error to use it."""
    kind = "ambiguous"

    def __init__(self, name, first, second):
        self.name, self.first, self.second = name, first, second


class _Progress:
    """`count` changes when a name is defined, and `cut` when a lookup met itself and gave up."""
    count = cut = 0


PROGRESS = _Progress()


def narrower(one, other):
    if one is None:
        return other
    if other is None:
        return one
    return one if one.within(other) else other


def _variant(entity, name):
    """The binding of a variant of an enum."""
    if entity.kind == "enum":
        variant = entity.members.get(name)
        if variant is not None:
            return Binding(variant, None, variant.pos)
    elif entity.kind == "trait":
        for namespace in (VALUES, TYPES):
            member = entity.members.get((namespace, name))
            if member is not None:
                return Binding(member, None, member.pos)
    return None


def glob_source(item):
    """The module or the enum whose names `use path::*` imports."""
    if "*" in item.found:
        return item.found["*"]
    if "*" in item.active:
        PROGRESS.cut += 1
        return None
    item.active.add("*")
    try:
        source = _container(item, item.tree.path.segments)
    finally:
        item.active.discard("*")
    if source is not None:
        if isinstance(source, Def) and source.kind == "type":
            source = source.crate.alias_target(source)
        item.found["*"] = source
    return source


def _container(item, segments):
    """What the segments of an imported path before the last one name."""
    path, module = item.tree.path, item.module
    crate = module.crate
    if path.crate is not None:
        current = path.crate.root
    elif path.absolute and crate.edition >= 2018:
        if not segments:
            return None
        other = crate.externs.get(segments[0].name)
        if other is None:
            raise RustError("cannot find the crate `" + segments[0].name + "`", segments[0].pos)
        current, segments = other.root, segments[1:]
    elif not segments:
        return crate.root if crate.edition < 2018 or path.absolute else module
    else:
        current, segments = _first(item, segments[0]), segments[1:]
    at = 0
    while current is not None and at < len(segments):
        segment = segments[at]
        if segment.name == "super":
            current = _parent(current, segment)
        elif isinstance(current, Module):
            binding = current.find(segment.name, TYPES)
            if binding is None:
                return None
            _check_access(binding, segment, module)
            current = binding.entity
        else:
            binding = _variant(current, segment.name)
            current = binding and binding.entity
        at += 1
    return current


def _parent(module, segment):
    module = module.normal.parent
    if module is None:
        raise RustError("there are too many `super` in the path", segment.pos)
    return module.normal


def _first(item, segment):
    name, module = segment.name, item.module
    if name == "self":
        return module.normal
    if name == "super":
        return _parent(module, segment)
    if name == "crate":
        return module.crate.root
    if module.crate.edition < 2018:
        binding = module.crate.root.find(name, TYPES)
        if binding is None:
            other = module.crate.externs.get(name)
            return other and other.root
        return binding.entity
    binding = module.lexical(name, TYPES)
    return binding and binding.entity


def _check_access(binding, segment, module):
    if isinstance(binding.entity, Ambiguous):
        raise RustError("`" + segment.name + "` is ambiguous between two glob imports", segment.pos)
    if binding.visibility is not None and not module.within(binding.visibility):
        raise RustError("`" + segment.name + "` is private to " + repr(binding.visibility), segment.pos)


def follow(item, namespace):
    """The binding that a single import finds in one namespace, or None."""
    if namespace in item.found:
        return item.found[namespace]
    if namespace in item.active:
        PROGRESS.cut += 1
        return None
    item.active.add(namespace)
    try:
        binding = _follow(item, namespace)
    finally:
        item.active.discard(namespace)
    if binding is not None:
        item.found[namespace] = binding
        item.found["used"] = True
    return binding


def _follow(item, namespace):
    path, module = item.tree.path, item.module
    segments = path.segments
    if not segments:  # `use $crate as name;`
        return Binding(path.crate.root, None) if namespace is TYPES and path.crate else None
    last = segments[-1]
    if last.name in ("self", "super", "crate"):
        if namespace is not TYPES:
            return None
        found = _container(item, segments)
        return found and Binding(found, None)
    if len(segments) == 1 and path.crate is None and not path.absolute and module.crate.edition >= 2018:
        if namespace is MACROS:
            macro = item.context.textual(last.name)
            if macro is not None:
                return Binding(macro, None if "macro_export" in macro.attributes else module.crate.root)
        return module.lexical(last.name, namespace)
    if len(segments) == 1 and (path.absolute or module.crate.edition < 2018) and path.crate is None:
        crate = module.crate
        if crate.edition < 2018:
            binding = crate.root.find(last.name, namespace)
            if binding is not None:
                return binding
        other = crate.externs.get(last.name) if namespace is TYPES else None
        return other and Binding(other.root, None)
    container = _container(item, segments[:-1])
    if container is None:
        return None
    if isinstance(container, Module):
        binding = container.find(last.name, namespace)
        if binding is not None and binding.visibility is not None and not module.within(binding.visibility):
            return None
        return binding
    if isinstance(container, (Def,)) and namespace is not MACROS:
        if container.kind == "type":
            container = container.crate.alias_target(container)
        return _variant(container, last.name)
    return None


def is_hidden(mark):
    """Whether `macro name` wrote a name, and not `macro_rules!`: only what the same expansion wrote can use it."""
    while mark:
        mark, macro = outer_mark(mark)
        if macro.declared and macro.builtin is None and "rustc_macro_transparency" not in macro.attributes:
            return True
    return False


def item_key(name, mark, module):
    """The key of an item among the names of a module. In a block it tells apart what different expansions wrote."""
    return name + "#" + str(mark) if module.kind == "block" and mark and is_hidden(mark) else name


def hidden_item(mark, module, name, namespace):
    """The binding of an item in the blocks around that the same expansion wrote, None if it wrote no such item."""
    key = name + "#" + str(mark)
    while module.kind == "block":
        found = module.names[namespace].get(key)
        if found is not None:
            return found
        module = module.parent
    return None


def definition_site(mark, module, name):
    """The module whose names a token means: that of the macro if `macro name` wrote it, and not `macro_rules!`."""
    block = module
    while block.kind == "block":  # The macro can also have written the item.
        if any(name in table for table in block.names.values()):
            return module
        block = block.parent
    while mark:
        mark, macro = outer_mark(mark)
        if macro.declared and macro.builtin is None and macro.module is not None and (
                "rustc_macro_transparency" not in macro.attributes):
            return macro.module
    return module


def resolve(path, namespace, module):
    """What a path names, and how many of its segments that takes: associated items follow a type.

    The caller has looked for local variables, generic parameters and `Self` before.
    """
    segments, hidden = path.segments, None
    if segments and segments[0].mark and path.crate is None:
        name, mark = segments[0].name, segments[0].mark
        hidden = hidden_item(mark, module, name, namespace if len(segments) == 1 else TYPES)
        if hidden is None:
            module = definition_site(mark, module, name)
    crate, count = module.crate, len(segments)
    if path.crate is not None:
        current, at = path.crate.root, 0
    elif path.absolute:
        name = segments[0].name
        if crate.edition < 2018:
            binding = crate.root.find(name, TYPES if count > 1 else namespace)
            current = binding.entity if binding else crate.externs.get(name) and crate.externs[name].root
        else:
            current = crate.externs.get(name) and crate.externs[name].root
        if current is None:
            raise RustError("cannot find the crate `" + name + "`", segments[0].pos)
        at = 1
    else:
        first = segments[0]
        at = 1
        if first.name == "self":
            current = module.normal
        elif first.name == "super":
            current = _parent(module, first)
        elif first.name == "crate":
            current = crate.root
        else:
            binding = hidden or module.lexical(first.name, namespace if count == 1 else TYPES)
            if binding is None:
                what = {TYPES: "type or module", VALUES: "value", MACROS: "macro"}[namespace if count == 1 else TYPES]
                raise RustError("cannot find the " + what + " `" + first.name + "` in this scope", first.pos,
                                "rust.unresolved")
            _check_access(binding, first, module)
            current = binding.entity
    primitive = _PRIMITIVES.get(segments[0].name) if at == 1 and isinstance(current, Module) else None
    while at < count:
        segment = segments[at]
        if not isinstance(current, Module):
            if isinstance(current, Def) and current.kind == "enum":
                variant = current.members.get(segment.name)
                if variant is not None:
                    return variant, at + 1
            return current, at
        if segment.name == "super":
            current = _parent(current, segment)
            at += 1
            continue
        if segment.name == "self":
            at += 1
            continue
        binding = current.find(segment.name, namespace if at == count - 1 else TYPES)
        if binding is None:
            if primitive is not None:
                return primitive, 1
            raise RustError("cannot find `" + segment.name + "` in " + repr(current), segment.pos, "rust.unresolved")
        _check_access(binding, segment, module)
        current = binding.entity
        at += 1
    if isinstance(current, Module) and namespace is TYPES and primitive is not None and count == 1:
        return primitive, 1
    return current, at


class Crate:
    """`externs` are the crates that a path can start with, `features` and `cfg` the configuration."""

    def __init__(self, name, file, edition, cfg, externs, env=None):
        self.name, self.file, self.edition, self.cfg = name, file, edition, cfg
        self.externs, self.env = dict(externs), env or {}
        self.root = Module(self, None, name, os.path.dirname(file))
        self.macro_prelude, self.prelude = {}, None
        self.removed = 0  # How many `cfg` attributes remove the code that is being read.
        self.library = None  # The standard library, whose crates `extern crate` can name.
        self.hidden = {}  # The crates that come with it and that it does not use itself.
        self.privileged = False  # Whether everything can be used here, private or not.
        self.procedural = False  # Whether macros of other crates can stand in attributes.
        self.interface = None  # The header that decides about the C side: see `interfaces`.
        self.impls, self.items, self.statics, self.anonymous = [], [], [], []
        self.lang, self.pending, self.modules = {}, [], []
        self.attributes, self.number = Attributes([]), 0
        self.alias_target = lambda alias: resolve(alias.node.type.path, TYPES, alias.module)[0]

    def __repr__(self):
        return self.name

    def visible_crates(self):
        """This crate and all that it uses, directly or not."""
        found = self.__dict__.get("seen_crates")
        if found is None:
            found, waiting = set(), [self]
            while waiting:
                crate = waiting.pop()
                if crate not in found:
                    found.add(crate)
                    waiting += [*crate.externs.values(), *crate.hidden.values()]
                    if crate.library is not None:
                        waiting.append(crate.library)
            self.seen_crates = found
        return found

    def read(self, prelude=None):
        """Collect all items. `prelude` is the crate of the standard library that this one uses."""
        with open(self.file, encoding="utf-8") as stream:
            tokens = tokenize(self.file, stream.read())
        context = Context(self, self.root, None, self.edition, 0)
        parser = Parser(tokens, context)
        attributes = parser.attributes(inner=True)
        if attributes is None:
            return self
        self.attributes = Attributes(attributes)
        if "no_core" in self.attributes:
            prelude = None
        elif prelude is not None:
            self.library = prelude
            if "no_std" in self.attributes and prelude.name == "std":
                prelude = prelude.externs["core"]
            self.externs.setdefault("core", prelude.externs.get("core", prelude))
            self.externs[prelude.name] = prelude
            self.macro_prelude.update(prelude.exported())
            prelude_module = prelude.root.find("prelude", TYPES).entity
            self.prelude = prelude_module.find("rust_%d" % self.edition, TYPES).entity
        self.collect(self.root, parser)
        self.settle()
        for constant in self.anonymous:  # Macros write `const _: () = {...}` around impls that count everywhere.
            parsed(constant.node.value)
        return self

    def exported(self):
        """The macros that `#[macro_use]` brings into scope, those that the crate passes on included."""
        found = {}
        for item in self.root.globs:
            source = glob_source(item) if item.visibility is None else None
            if isinstance(source, Module) and source.parent is None and source is not self.root:
                found.update(source.crate.exported())
        for name in (*self.root.imports, *self.root.names[MACROS]):
            binding = self.root.find(name, MACROS)
            if binding is not None and binding.visibility is None:
                found[name] = binding.entity
        return found

    # Collecting

    def collect(self, module, parser):
        """Add the items ahead. The parser's context has the macros that they define afterwards."""
        while parser.tok.kind is not END:
            if parser.accept_whole(";"):
                continue
            attributes = parser.attributes()
            start = parser.at
            items = parser.item(attributes or [])
            if attributes is not None:
                for item in items:
                    parser.context = self.add(module, item, parser.context, parser.items, start, parser.at)
        return parser.context

    def visibility(self, node, module):
        """The module in which an item can be used, None for a public one."""
        if node == "pub":
            return None
        if node is None:
            return module.normal
        entity, _ = resolve(node, TYPES, module)
        if not isinstance(entity, Module):
            raise RustError("the visibility must name a module", node.pos)
        return entity

    def add(self, module, item, context, tokens=None, start=0, end=0):
        """Define an item. It gives the context for what follows it. The tokens of the item go from `start` to `end`,
        with or without its attributes."""
        if self.procedural and tokens is not None:
            tokens = _without_attributes(tokens[start:end])
            if any(_is_open(a.path) for a in item.attributes):
                task = _Rewrite(module, item, context, tokens)
                if not task.run(self):
                    self.pending.append(task)
                return context
        return self.define(module, item, context, tokens)

    def define(self, module, item, context, tokens=None):
        """Define an item that no macro rewrites."""
        kind = type(item)
        if kind is MacroItem:
            return self.add_macro(module, item, context)
        if kind is ModuleItem:
            return self.add_module(module, item, context)
        if kind is Impl:
            self.add_impl(module, item, context)
            return context
        if kind is Use:
            self.add_use(module, item, context)
            return context
        visibility = self.visibility(item.visibility, module)
        if kind is Foreign:
            for member in item.items:
                self.add_foreign(module, member, item, context)
            return context
        if kind is ExternCrate:
            self.add_extern_crate(module, item, visibility)
            return context
        if kind is MacroDefinition:
            attributes = Attributes(item.attributes)
            macro = Macro(item.name, item.rules, self, True, builtin_name(attributes, item.name), attributes, module,
                          item.pos)
            module.define(MACROS, item.name, macro, visibility, item.pos)
            return context
        name = _KINDS[kind]
        if kind is Struct:
            name = item.kind
        if kind is Fn and "test" in Attributes(item.attributes):
            return context
        found = Def(name, item.name, item, module, visibility, None, context)
        found.tokens = tokens
        key = item_key(item.name, item.mark, module)
        self.items.append(found)
        if kind in (Struct, Enum):
            module.define(TYPES, key, found, visibility, item.pos)
            if kind is Struct and item.shape != "named":
                module.define(VALUES, key, found, visibility, item.pos)
            if kind is Enum:
                for index, variant in enumerate(item.variants):
                    member = Def("variant", variant.name, variant, module, visibility, found, context)
                    member.index = index
                    found.members[variant.name] = member
            self.derive(found, item.attributes, context)
        elif kind in (Trait, TypeAlias):
            module.define(TYPES, key, found, visibility, item.pos)
            if kind is Trait:
                self.add_members(found, item.items, context)
        elif item.name == "_":
            self.anonymous.append(found)
        else:
            module.define(VALUES, key, found, visibility, item.pos)
            if kind is Static:
                self.statics.append(found)
        self.note(found)
        return context

    def derive(self, item, attributes, context):
        self.pending += [_Derive(item, a, context) for a in attributes if a.path in _DERIVE]

    def note(self, item):
        """Remember what the compiler itself needs to know: `#[lang = "..."]`."""
        lang = item.attributes.text("lang")
        if lang is not None:
            self.lang[lang] = item

    def add_members(self, parent, items, context):
        """The items in a trait or an impl."""
        for item in items:
            kind = type(item)
            if kind is MacroItem:
                task = _Members(parent, item.call, context)
                if not task.run(self):
                    self.pending.append(task)
                continue
            name = {Fn: "fn", Const: "const", TypeAlias: "type"}.get(kind)
            if name is None:
                raise RustError("this item cannot stand here", item.pos)
            if parent.kind == "trait" or parent.node.trait is not None:
                visibility = None
            else:
                visibility = self.visibility(item.visibility, parent.module)
            member = Def(name, item.name, item, parent.module, visibility, parent, context)
            key = TYPES if name == "type" else VALUES, item.name
            if key in parent.members:
                raise RustError("`" + item.name + "` is defined several times", item.pos)
            parent.members[key] = member
            self.items.append(member)
            self.note(member)

    def add_impl(self, module, item, context):
        found = Def("impl", "", item, module, None, None, context)
        self.number += 1
        found.number = self.number
        self.add_members(found, item.items, context)
        self.impls.append(found)
        PROGRESS.count += 1

    def add_foreign(self, module, item, block, context):
        if type(item) is MacroItem:
            for inner in context.parser(item.call).module_body()[1]:
                self.add_foreign(module, inner, block, context)
            return
        visibility = self.visibility(item.visibility, module)
        name = {Fn: "fn", Static: "static", TypeAlias: "foreign type"}.get(type(item))
        if name is None:
            raise RustError("this item cannot stand in an extern block", item.pos)
        found = Def(name, item.name, item, module, visibility, None, context)
        found.foreign = block
        self.items.append(found)
        module.define(TYPES if name == "foreign type" else VALUES, item.name, found, visibility, item.pos)
        self.note(found)

    def add_use(self, module, item, context):
        visibility = self.visibility(item.visibility, module)
        for tree in item.trees:
            found = Import(tree, module, visibility, context)
            if tree.glob:
                module.globs.append(found)
            elif tree.name != "_":
                module.imports.setdefault(tree.name, []).append(found)
            else:
                module.unnamed.append(found)
        if any(a.path == "prelude_import" for a in item.attributes):
            self.prelude = glob_source(module.globs[-1])
        PROGRESS.count += 1

    def add_extern_crate(self, module, item, visibility):
        other = self if item.crate == "self" else self.externs.get(item.crate) or self.hidden_extern(item.crate)
        if other is None:
            raise RustError("cannot find the crate `" + item.crate + "`", item.pos)
        if item.name != "_":
            module.define(TYPES, item.name, other.root, visibility, item.pos)
            if module is self.root:
                self.externs.setdefault(item.name, other)
        for attribute in item.attributes:
            if attribute.path == "macro_use":
                self.macro_prelude.update(other.exported())

    def hidden_extern(self, name):
        """A crate of the standard library that only `extern crate` brings into scope."""
        if self.library is not None:
            if self.library.name == name:
                return self.library
            if name in self.library.hidden:
                return self.library.hidden[name]
        for other in (*self.externs.values(), *filter(None, [self.library])):
            found = other.externs.get(name)
            if found is not None:
                return found
        return None

    def add_module(self, module, item, context):
        attributes = Attributes(item.attributes)
        name = item.name
        if item.items is not None:
            path = attributes.text("path")
            inner = Module(self, module, name, os.path.join(module.directory, path or name))
            inner.inline = True
            parser = Parser(item.items.items, context.at(inner), item.items.close)
        else:
            file, directory = self.module_file(module, item, attributes)
            inner = Module(self, module, name, directory)
            with open(file, encoding="utf-8") as stream:
                parser = Parser(tokenize(file, stream.read()), context.at(inner))
        own = parser.attributes(inner=True)
        if own is None:
            return context
        inner.attributes = Attributes(item.attributes + own)
        module.define(TYPES, name, inner, self.visibility(item.visibility, module), item.pos)
        self.modules.append(inner)
        after = self.collect(inner, parser)
        return context.scoped(after.scope) if "macro_use" in inner.attributes else context

    def module_file(self, module, item, attributes):
        """Where the module is, and the directory of the modules in it."""
        path, name = attributes.text("path"), item.name
        here = SOURCES.find(item.pos)[0]
        if path is not None:
            file = os.path.join(module.directory if module.inline else os.path.dirname(here), path)
            return file, os.path.dirname(file)
        for file in (os.path.join(module.directory, name + ".rs"), os.path.join(module.directory, name, "mod.rs")):
            if os.path.exists(file):
                return file, os.path.join(module.directory, name)
        raise RustError("cannot find a file for the module `" + name + "`", item.pos)

    def add_macro(self, module, item, context):
        call = item.call
        if call.name is not None:
            context = context.define(call, Attributes(item.attributes))
            attributes = context.scope.macro.attributes
            if "macro_export" in attributes:
                self.root.names[MACROS][call.name] = Binding(context.scope.macro, None, call.pos)
                PROGRESS.count += 1
            return context
        macro = context.early_macro(call.path)
        if macro is None:
            context = context.wait()
            self.pending.append(_Call(module, call, context))
            return context
        return self.expand_items(module, call, macro, context)

    def expand_items(self, module, call, macro, context):
        parser = context.parser(call, macro)
        parser.attributes(inner=True)
        return context.scoped(self.collect(module, parser).scope)

    def settle(self):
        """Expand what had to wait for the names."""
        while self.pending:
            waiting, self.pending = self.pending, []
            left = [task for task in waiting if not task.run(self)]
            if len(left) == len(waiting) and not self.pending:
                left[0].fail()
            self.pending = left + self.pending


class _Call:
    """A macro call among items that waits for the name of the macro."""

    def __init__(self, module, call, context):
        self.module, self.call, self.context, self.error = module, call, context, None

    def run(self, crate):
        try:
            macro = self.context.outside().macro(self.call.path)
        except RustError as error:
            if error.code != "rust.unresolved":
                raise
            self.error = error
            return False
        self.context.scope.out = crate.expand_items(self.module, self.call, macro, self.context.outside()).scope
        return True

    def fail(self):
        raise self.error


class _Members:
    """A macro call in a trait or an impl."""

    def __init__(self, parent, call, context):
        self.parent, self.call, self.context, self.error = parent, call, context, None

    def run(self, crate):
        try:
            macro = self.context.macro(self.call.path)
        except RustError as error:
            if error.code != "rust.unresolved":
                raise
            self.error = error
            return False
        members = self.context.parser(self.call, macro).module_body()[1]
        crate.add_members(self.parent, members, self.context)
        PROGRESS.count += 1
        return True

    def fail(self):
        raise self.error


class _Derive:
    """`#[derive(...)]` on an item."""

    def __init__(self, item, attribute, context):
        self.item, self.context, self.error = item, context, None
        parser = Parser(attribute.tokens[0].items, context, attribute.tokens[0].close)
        self.paths = parser.separated(lambda: parser.path("module"))
        self.constant = attribute.path == "derive_const"

    def run(self, crate):
        left = []
        for path in self.paths:
            try:
                macro = self.context.macro(path)
            except RustError as error:
                if error.code != "rust.unresolved":
                    raise
                self.error = error
                left.append(path)
                continue
            if macro.write is not None:
                if macro.kind != "derive":
                    raise RustError("`" + macro.name + "` is not a derive macro", path.pos)
                node = self.item.node
                stream = [t for a in node.attributes if a.path not in _DERIVE for t in attribute_tokens(a)]
                stream += configured(self.context, self.item.tokens)
                crate.collect(self.item.module, self.context.written(macro, [stream], path))
                continue
            items, context = self.context.derived(macro, self.item, path.pos, self.constant)
            for item in items:
                crate.add(self.item.module, item, context)
        self.paths = left
        return not left

    fail = _Call.fail


class _Rewrite:
    """An item with attributes that the language does not know. Each is a macro that writes the item anew, or a name
    that one of the derive macros on the item reads."""

    def __init__(self, module, item, context, tokens):
        self.module, self.item, self.context, self.tokens, self.error = module, item, context, tokens, None

    def run(self, crate):
        attributes, helpers, missing = self.item.attributes, set(), None
        for attribute in attributes:
            if attribute.path in _DERIVE:
                parser = Parser(attribute.tokens[0].items, self.context, attribute.tokens[0].close)
                for path in parser.separated(lambda: parser.path("module")):
                    macro = self.find(path)
                    if macro is None:
                        missing = self.error
                    else:
                        helpers.update(macro.helpers)
        for at, attribute in enumerate(attributes):
            if not _is_open(attribute.path) or attribute.path in helpers:
                continue
            parser = Parser(attribute.whole, self.context)
            if parser.is_word("unsafe") and parser.is_group("(", parser.peek()):
                parser.enter(parser.advance() and parser.tok)
            path = parser.path("module")
            macro = self.find(path)
            if macro is None or macro.kind != "attribute":
                self.error = missing or self.error or RustError("cannot find the attribute `" + attribute.path + "`",
                                                                attribute.pos, "rust.unresolved")
                return False
            self.rewrite(crate, at, macro, path)
            return True
        crate.define(self.module, self.item, self.context, self.tokens)
        return True

    def find(self, path):
        try:
            return self.context.macro(path)
        except RustError as error:
            if error.code != "rust.unresolved":
                raise
            self.error = error
            return None

    def rewrite(self, crate, at, macro, path):
        item, attribute = self.item, self.item.attributes[at]
        before = item.attributes[:at]
        if any(a.path in _DERIVE for a in before):  # Their turn comes first.
            found = Def(item.kind if type(item) is Struct else _KINDS[type(item)], item.name, item, self.module, None,
                        None, self.context)
            found.tokens = self.tokens
            crate.derive(found, before, self.context)
        rest = [a for a in before if a.path not in _DERIVE] + item.attributes[at + 1:]
        stream = [t for a in rest for t in attribute_tokens(a)] + self.tokens
        inside = attribute.tokens[0].items if attribute.tokens and attribute.tokens[0].kind is GROUP else []
        crate.collect(self.module, self.context.written(macro, [inside, stream], path))

    fail = _Call.fail


def _without_attributes(tokens):
    """The tokens of an item after its attributes."""
    while len(tokens) == 1 and tokens[0].kind is GROUP and tokens[0].delimiter == "":
        tokens = tokens[0].items
    at = 0
    while at + 1 < len(tokens) and tokens[at].text == "#" and tokens[at + 1].kind is GROUP and (
            tokens[at + 1].delimiter == "["):
        at += 2
    return tokens[at:] if at else tokens


def _is_open(path):
    """Whether something else than the language can give an attribute its meaning."""
    if "::" in path:
        return path.partition("::")[0] not in _TOOLS
    return path not in _ATTRIBUTES and not path.startswith("rustc_")


_DERIVE = frozenset(("derive", "derive_const"))
_TOOLS = frozenset(("rustfmt", "clippy", "diagnostic", "miri", "rust_analyzer"))
_ATTRIBUTES = _DERIVE | frozenset("""alloc_error_handler allow allow_internal_unsafe allow_internal_unstable
    arbitrary_self_types_pointers automatically_derived bench cfg cfg_attr cfg_eval cold collapse_debuginfo
    compiler_builtins const_trait coroutine coverage crate_name crate_type debugger_visualizer default deny
    deprecated do_not_recommend doc expect export_name ffi_const ffi_pure forbid fundamental global_allocator ignore
    inline instruction_set lang link link_name link_ordinal link_section linkage loop_match macro_export macro_use
    marker may_dangle must_not_suspend must_use naked needs_allocator needs_panic_runtime no_builtins no_core
    no_implicit_prelude no_link no_main no_mangle no_sanitize no_std non_exhaustive optimize panic_handler
    panic_runtime path pointee prelude_import proc_macro proc_macro_attribute proc_macro_derive profiler_runtime
    recursion_limit repr sanitize should_panic splat stable target_feature test test_case thread_local
    track_caller type_const
    type_length_limit unsafe_op_in_unsafe_fn unstable used warn windows_subsystem""".split())
