"""Classes as terms of the functional layer.

A class object holds the code of its constructor, which gets an object that
exists already: `new` makes it with the prototype of the class it names, and
`super(...)` runs the code of the parent on the same object. An object is its
own only link to the class, through the prototype. The prototype does not
refer back to the class, so a class is no reference cycle.
"""
from pcc.ir.functional import Call, Field, Global, Int, Lambda, Make, Var

from . import tree
from .blocks import CLASS, NOTHING, OBJECT_PROTOTYPE, PACKED, UNDEFINED, Value
from .frame_lowering import FrameLowering
from .names import unsupported

HIDDEN = 1  # A property that enumeration skips.


class ClassLowering(FrameLowering):

    def lower_class(self, node):
        saved = self.home
        if node.binding is not None:
            self.open_scope([node.binding])
        value = self.atom(self.class_value(node, node.binding))
        if node.binding is not None:
            self.start(node.binding, value)
        self.static_parts(node, value)
        self.home = saved
        return value

    def run_classdeclaration(self, node):
        saved = self.home
        value = self.atom(self.class_value(node.value, node.binding))
        self.start(node.binding, value)
        if node.binding.outermost:
            value = Value(Global(self.program.global_name(node.binding)))
            if self.storage(node.binding) == "global cell":
                value = self.read(tree.Name(node.position, node.binding))
        self.static_parts(node.value, value)
        self.home = saved

    def class_value(self, node, binding):
        """The class object without its static fields. It leaves `home` for the static parts."""
        parent = NOTHING
        if node.parent is not None:
            parent = self.shared(self.let(self.runtime("check_parent", self.term(node.parent))), binding, "parent")
        # A name computed for a field starts a new definition, which sees only globals.
        split = any(member.kind == "field" and isinstance(member.key, tree.Expression) for member in node.members)
        above = parent.term if node.parent is not None else OBJECT_PROTOTYPE
        info = Int(self.program.info(node.name, node.constructor.expected if node.constructor is not None else 0,
                                     text=node.text))
        prototype = self.let(self.runtime("new_prototype", above, info), None, "prototype")
        prototype = (self.shared(prototype, binding, "prototype") if split else prototype).term
        statics = None
        if any(member.static and not member.kind.startswith("static_") for member in node.members):
            statics = self.let(self.runtime("new_statics"), None, "statics")
            statics = (self.shared(statics, binding, "statics") if split else statics).term
        fields = []
        for member in node.members:
            if member.kind == "field":
                key = member.key
                if isinstance(key, tree.Expression):
                    # A computed name is evaluated once, with the class.
                    key = self.shared(self.let(self.runtime("to_key", self.term(key))), binding, "key")
                fields.append((key, member))
            elif not member.kind.startswith("static_"):
                self.home = (parent if node.parent is not None else None, member.static)
                holder = statics if member.static else prototype
                if member.static and member.key == "name":
                    raise unsupported(member.value.position, "static-name", "a static method called 'name'")
                key = self.member_key(member.key)
                if member.kind == "method":
                    self.do(self.runtime("define", holder, key, self.member_value(member, key)))
                else:
                    self.accessor(holder, member, key, Int(HIDDEN))
        self.home = (parent if node.parent is not None else None, False)
        code, kind = self.constructor(node, parent, fields)
        value = self.let(Make(CLASS, (code, kind, info, UNDEFINED if statics is None else statics, prototype,
                                      parent.term)))
        self.do(self.runtime("link_constructor", value.term))
        if node.parent is not None and not self.library:
            self.do(self.runtime("link_view_class", value.term))
        return value

    def shared(self, value, binding, name):
        """A part of a class that its functions use. At the top of the module it is a global."""
        if binding is None or not binding.outermost:
            return value
        name = self.fresh(binding.name + "." + name)
        self.program.define(name, self.block.close(value.term))
        self.block = type(self.block)()
        return Value(Global(name))

    def constructor(self, node, parent, fields):
        """(code, how it takes its arguments). Without a constructor the parent's code runs."""
        function = node.constructor
        if function is None:
            if node.parent is None:
                return Lambda((self.fresh("this"),), UNDEFINED, node.name or "constructor"), Int(0)
            return self.let(Field(parent.term, 0)).term, self.let(Field(parent.term, 1)).term

        def initialize():
            for key, member in fields:
                key = key.term if isinstance(key, Value) else self.member_key(key)
                value = UNDEFINED if member.value is None else self.member_value(member, key)
                self.do(self.runtime("define", self.this.term, key, value))

        saved_initialize, self.initialize = self.initialize, initialize
        if function.body is None and node.parent is not None:
            this, arguments = self.fresh("this"), self.fresh("arguments")
            saved = self.block, self.this
            self.block, self.this = type(self.block)(), Value(Var(this))
            result = self.let(self.runtime("call_packed", parent.term, Var(this), Var(arguments)))
            self.do(self.runtime("no_other_object", result.term))
            initialize()
            body = self.block.close(UNDEFINED)
            self.block, self.this = saved
            self.initialize = saved_initialize
            return Lambda((this, arguments), body, node.name or "constructor"), Int(PACKED)
        code = self.code(function, initialize if node.parent is None else None)
        self.initialize = saved_initialize
        return code, Int(self.kind_of(function))

    def lower_supercall(self, node):
        initialize = self.initialize
        result = self.let(self.passed("call", (self.home[0].term, self.this.term), node.arguments))
        self.do(self.runtime("no_other_object", result.term))
        initialize()
        return NOTHING

    def static_parts(self, node, value):
        """Run static fields and blocks, which can use the finished class."""
        saved = self.this
        self.home = (self.home[0], True)
        for member in node.members:
            if not member.kind.startswith("static_"):
                continue
            self.this = value
            if member.kind == "static_block":
                self.do(Call(self.code(member.value), (value.term,)))
                continue
            key = self.member_key(member.key)
            found = UNDEFINED if member.value is None else self.member_value(member, key)
            self.do(self.runtime("define", value.term, key, found))
        self.this = saved
