"""C++ ordinary-name lookup, independent of lexer token classification.

Only declarations whose semantics are implemented are installed. In particular,
a local value hides an outer type name; searching onwards for a typedef would
misparse C++ declaration/expression ambiguities.
"""

from types import MappingProxyType

from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.types import (
    ConstType, ReferenceType, array_type, is_enum_type, mangle_function, mangle_object, pointer_type, unqualified,
)
from pcc.frontends.cpp.templates import (
    TypeParameter, deduce, mangle_instance, names_member_types, same_signature, same_type, substitute,
)


_serials = [0]


def declaration_serial():
    """The serial of the latest declaration, in source order."""
    return _serials[0]


def retained_serial(scope):
    """What the tokens of a signature or a body that is kept now can name later ([temp.nondep]/1)."""
    horizon = scope.global_scope().definition_horizon
    return declaration_serial() if horizon is None else horizon


def next_declaration_serial():
    # A namespace using-declaration or using-directive changes lookup
    # even if it reuses existing symbols without allocating a new one.
    _serials[0] += 1
    return _serials[0]


class Symbol:
    def __init__(self, name, kind, coord, c_name=None, arity=None,
                 dtype="int", parameters=None):
        self.serial = next_declaration_serial()
        self.name = name
        self.kind = kind
        self.coord = coord
        self.c_name = c_name if c_name is not None else name
        self.arity = arity
        self.defined = False
        self.dtype = dtype
        self.parameters = parameters
        # The classes that name this function as a friend.
        self.friend_of = []
        self.variadic = False
        self.constexpr = False
        self.constexpr_function = False
        # The type that a conversion function gives, and whether it is explicit.
        self.conversion_type = None
        self.conversion_explicit = False
        # The definition that a call in a constant expression evaluates
        # (constant_calls.py), and the value of a parameter meanwhile.
        self.constant_body = None
        self.evaluated_value = None
        # Whether this is `this` in the evaluation of a call.
        self.evaluated_object = False
        # The placeholder in the declared result type, what a use calls to
        # replace it, and the definition that this binds (deduced_results.py).
        self.deduced_result = self.result_binder = self.bound_definition = None
        self.awaited_result = False  # Whether the C declaration waits for the end of the class.
        self.binding_result = False
        self.require_order = None  # Checks, among the bodies of a class, that a use follows the function.
        self._nonthrowing = False
        # What decides `nonthrowing` when it is first needed, and what does so
        # for the specializations of a template (exception_specifications.py).
        self.nonthrowing_condition = None
        self.bind_condition = None
        self.noreturn = False
        self.only_declaration = False  # A friend with default arguments cannot be declared again ([dcl.fct.default]/4).
        self.weak = False  # `__attribute__((weak))` on some declaration: a definition elsewhere may replace this one.
        self.thread_function = None  # What a use of this thread_local object calls (thread_objects.py).
        self.address_name = None  # The C parameter that points to the object (class_parameters.py).
        self.method_ref_qualifier = None  # "&" or "&&" after the parameters of a member function.
        self.member_alignment = 0  # What `alignas` requests for a data member.
        self.bit_width = 0  # The width of a data member that is a bit-field.
        self.overloads = []
        self.template_parameters = ()
        self.alias_template_ids = ()  # Those in a template's signature whose arguments its types do not show.
        self.scalar_reference_template = False
        self.called_through_pointer = False  # Stands for the unnamed function behind a pointer.
        self.deleted_template = False
        self.template_origin = None
        self.template_arguments = ()
        # The parameter that this name of a value or of a template stands for.
        self.template_parameter = None
        # What a class using-declaration makes this symbol stand for (member_using.py).
        self.used_member = None
        self.pattern = None
        # The tokens of a template body that each instantiation binds, and the template-head before it.
        self.retained_body, self.definition_parameters = None, ()
        self.member_tokens = None  # The body of a member template that is also bound to typed Patterns.
        self.kept_definition = None  # What bind_tokens needs of such a function template of a namespace.
        # Substitutes template arguments into the signature. Only function
        # templates of that kind have it, defined or not.
        self.bind_signature_type = None
        # For a function template with a parameter pack (parameter_packs.py):
        # its declarations and the position of the pack, or, for the
        # template that the numbers of elements give, those numbers and the
        # function and template parameters from a pack.
        self.pack_template = self.pack_position = self.pack_variant = None
        # Why another such template cannot be called.
        self.pack_gap = None
        self.pack_elements, self.pack_parameters, self.pack_placeholder = (), frozenset(), False
        self.parameter_symbols = []
        # An in-class definition whose signature awaits a member class (pending_signatures.py).
        self.awaiting_definition = None
        # Objects of the body for named parameters that the C function lacks.
        self.parameter_objects = ()
        # Canonical template declarations bind the shared registry's value
        # view. Speculative signatures have no independent writable cache.
        self.instances = MappingProxyType({})
        self.owner = None
        self.namespace_scope = None
        self.internal_linkage = False
        # A member function that is static in this unit whatever its class is.
        self.static_definition = False
        # Whether a declaration of this function says `inline`.
        self.explicit_inline = False
        # The names of the block statics that the units defining this function share.
        self.shared_statics, self.local_classes = {}, {}  # How often a name has been used in this function.
        # Function type/name and external object-name language linkage belong
        # to semantic identity, not a post-lowering symbol-name patch.
        # Object types themselves do not acquire language linkage.
        # None means no specification.
        self.requested_language_linkage = None
        self.language_linkage = "C++"
        self.declaration_scopes = []
        # Constant-expression proof belongs to this declaration identity, not
        # to its spelling or C AST. Publish only after successful initialization.
        self._constant_fact = None
        self.initialization_complete = False
        # An inline constant: its address constant, used by value only, or the
        # initializer of an object that its first use defines.
        self._constant_node = None
        self._constant_referent = None  # What a reference with a constant initializer is bound to.
        self._inline_object = None
        # Evaluates the initializer in the class of a static member of a class
        # template, which gives those four, when one is needed (static_data_members.py).
        self.awaited_constant = None
        # Reads the definition of a static member of a class template at its first
        # use, and whether a use came first (outside_members.py).
        self.template_definition = None
        self.used_before_definition = self.constinit = False
        # What binds the body of this member function of a class template.
        self.class_template_instance = None
        self.explicitly_specialized = False
        self.definition_error = None  # Of a variable template specialization, for its other uses.
        self.inline_variable = False

    @property
    def body_parameters(self):
        """The template parameters with the names that the definition gives them ([temp.param]/6)."""
        return self.definition_parameters or self.template_parameters

    def bind_constant(self):
        """[temp.inst]/3: a use instantiates the initializer."""
        awaited = self.awaited_constant
        if awaited is None:
            return
        self.awaited_constant = self._recursive_constant
        try:
            awaited()
        except CppDiagnostic:
            self.awaited_constant = awaited
            raise
        self.awaited_constant = None

    def _recursive_constant(self):
        raise CppDiagnostic("cpp.invalid-constexpr-object", "the value of '" + self.name + "' depends on itself",
                            self.coord)

    @property
    def constant_fact(self):
        if self.awaited_constant is not None:
            self.bind_constant()
        return self._constant_fact

    @constant_fact.setter
    def constant_fact(self, value):
        self._constant_fact = value

    @property
    def constant_node(self):
        if self.awaited_constant is not None:
            self.bind_constant()
        return self._constant_node

    @constant_node.setter
    def constant_node(self, value):
        self._constant_node = value

    @property
    def constant_referent(self):
        if self.awaited_constant is not None:
            self.bind_constant()
        return self._constant_referent

    @constant_referent.setter
    def constant_referent(self, value):
        self._constant_referent = value

    @property
    def inline_object(self):
        if self.awaited_constant is not None:
            self.bind_constant()
        return self._inline_object

    @inline_object.setter
    def inline_object(self, value):
        self._inline_object = value

    @property
    def nonthrowing(self):
        """Whether the function is declared not to throw."""
        condition = self.nonthrowing_condition
        if condition is not None:
            self.nonthrowing_condition = self._recursive_condition
            try:
                self._nonthrowing = condition()
                self.nonthrowing_condition = None
            except CppDiagnostic:
                self.nonthrowing_condition = condition
                raise
        return self._nonthrowing

    def _recursive_condition(self):
        raise CppDiagnostic("cpp.recursive-exception-specification",
                            "the exception specification of '" + self.name + "' depends on itself", self.coord)

    @nonthrowing.setter
    def nonthrowing(self, value):
        self._nonthrowing = value


# What can have the name of a class or an enumeration of the same scope ([basic.scope.hiding]/2).
HIDES_TAGS = ("value", "function", "member", "enumerator")


class Scope:
    """Lexical scopes plus a namespace graph; directives do not copy names.

    Qualified lookup follows [namespace.qual], stopping at direct/inline
    members. Unqualified lookup instead places each active transitive directive
    at its nearest common namespace ancestor ([namespace.udir]).
    """
    # Whether the unit is C++20, for the global scope.
    cpp20 = False
    # Whether the calling convention passes an empty class as a byte (empty_values.py), for the global scope.
    empty_byte = False
    # The function whose parameters and body this scope holds.
    function_symbol = None
    # Whether this scope reads the declarator of a specialization or an explicit instantiation (inheritance.py).
    unchecked_access = False
    # Each FriendName of this scope with the class that has the friend.
    friend_names = None
    # The template parameters of a specialization while a definition after the class renames them (outside_members.py).
    own_names = None
    # The template template parameters by the names that stand for their arguments here.
    template_names = MappingProxyType({})

    def __init__(self, parent=None, kind=None, name=None, inline=False, anonymous=False):
        self.parent = parent
        self.kind = kind or ("namespace" if parent is None else "block")
        self.name = name
        self.names = {}
        self.hidden_tags = {}  # Classes and enumerations whose name an object or a function also has here.
        self.forbidden_redeclarations = frozenset()
        self.using_directives = []
        self.inline_namespaces = []
        self.inline = inline
        self.anonymous = anonymous
        self.unnamed_namespace = None
        self.using_history = {}  # For each name the serials of its using-declarations and what it denoted before.
        self.directive_serials = {}
        # Functions of this namespace that only blocks and friend declarations have declared.
        self.hidden_functions = []
        if parent is None:
            # While a retained template body is bound: the last declaration
            # that ordinary lookup in a namespace can find.
            self.definition_horizon = None
            self.c_linkage_functions = {}
            self.c_linkage_objects = {}
        self.internal_linkage = anonymous or (parent is not None and parent.internal_linkage)

    def namespace(self):
        scope = self
        while scope.kind != "namespace":
            scope = scope.parent
        return scope

    def global_scope(self):
        scope = self
        while scope.parent is not None:
            scope = scope.parent
        return scope

    def namespace_path(self):
        scope = self.namespace()
        if scope.parent is None:
            return ()
        return scope.parent.namespace_path() + (scope.name,)

    def tag(self, name):
        """The declaration here that a class or an enumeration with this name repeats or conflicts with."""
        found = self.hidden_tags.get(name) or self.names.get(name)
        return None if found is not None and found.kind in HIDES_TAGS else found

    def hide_tag(self, name):
        """[basic.scope.hiding]/2: an object or a function hides a class or an enumeration of the same scope.

        Returns another declaration of the name.
        """
        previous = self.names.get(name)
        if previous is None or not (getattr(previous, "class_declaration", False)
                                    or getattr(previous, "enum_declaration", False)):
            return previous
        self.hidden_tags[name] = self.names.pop(name)
        return None

    def _declared(self, name, horizon, kinds=None):
        """The declaration of `name` here, as ordinary lookup finds it, or as one for certain kinds does."""
        symbol = self._visible(name, horizon)
        if self.hidden_tags and kinds is not None and not self._accepted(symbol, kinds):
            hidden = self.hidden_tags.get(name)
            if hidden is not None and (horizon is None or self.kind != "namespace" or hidden.serial <= horizon):
                return hidden
        return symbol

    def _visible(self, name, horizon):
        symbol = self.names.get(name)
        if horizon is None or symbol is None or self.kind != "namespace":
            return symbol
        symbol = next((earlier for serial, earlier in self.using_history.get(name, ()) if serial > horizon), symbol)
        if symbol is None:
            return None
        if symbol.kind != "function":
            return symbol if symbol.serial <= horizon else None
        visible = [candidate for candidate in symbol.overloads if candidate.serial <= horizon]
        if len(visible) == len(symbol.overloads):
            return symbol
        if not visible:
            return None
        group = Symbol(name, "function", visible[0].coord)
        group.overloads = visible
        return group

    def _nominated(self, horizon):
        if horizon is None or not self.directive_serials:
            return self.using_directives
        return [namespace for namespace in self.using_directives
                if self.directive_serials.get(namespace, 0) <= horizon]

    @staticmethod
    def _accepted(symbol, kinds):
        return symbol is not None and (kinds is None or symbol.kind in kinds)

    @staticmethod
    def _merge(symbols, name, coord=None):
        unique = []
        for symbol in symbols:
            if symbol not in unique:
                unique.append(symbol)
        if not unique:
            return None
        if len(unique) == 1:
            return unique[0]
        if all(symbol.kind == "function" for symbol in unique):
            group = Symbol(name, "function", coord or unique[0].coord)
            for symbol in unique:
                for candidate in symbol.overloads:
                    if candidate not in group.overloads:
                        group.overloads.append(candidate)
            return group
        if all(symbol.kind == "type" and same_type(symbol.dtype, unique[0].dtype)
               for symbol in unique):
            return unique[0]
        if all(symbol.kind in ("namespace", "namespace-alias")
               and symbol.namespace_scope is unique[0].namespace_scope for symbol in unique):
            return unique[0]
        raise CppDiagnostic("cpp.ambiguous-name", "ambiguous name '" + name + "'",
                            coord or unique[-1].coord)

    def _inline_set(self):
        result = [self]
        for child in self.inline_namespaces:
            result.extend(child._inline_set())
        return result

    def _qualified_symbols(self, name, kinds, visited):
        if self in visited:
            return []
        visited.add(self)
        scopes = self._inline_set()
        horizon = self.global_scope().definition_horizon
        direct = [symbol for symbol in [scope._declared(name, horizon, kinds) for scope in scopes]
                  if self._accepted(symbol, kinds)]
        if direct:
            return direct
        if self.kind == "class":
            # [class.qual]/1 with [class.member.lookup]: C::m also finds
            # members of the bases of C.
            definition = getattr(getattr(self, "class_type", None), "definition", None)
            if definition is not None and definition.bases:
                from pcc.frontends.cpp.base_graph import find_member
                inherited = find_member(definition, name)[0]
                if self._accepted(inherited, kinds):
                    return [inherited]
        found = []
        for scope in scopes:
            for nominated in scope._nominated(horizon):
                found.extend(nominated._qualified_symbols(name, kinds, visited))
        return found

    def lookup_qualified(self, name, coord=None, kinds=None):
        return self._merge(self._qualified_symbols(name, kinds, set()), name, coord)

    @staticmethod
    def _common_namespace(first, second):
        ancestors = []
        while first is not None:
            ancestors.append(first)
            first = first.parent
        while second not in ancestors:
            second = second.parent
        return second

    def lookup(self, name, coord=None, kinds=None, stop_at=None, members=True):
        """Unqualified lookup. Without `members` it ignores those of classes ([over.match.oper]/3)."""
        scope = self
        injected = {}
        horizon = self.global_scope().definition_horizon
        while scope is not None:
            # Transitive directives act as if written at the original active
            # directive, not as ordinary parent lookup in the nominated scope.
            pending = list(scope._nominated(horizon))
            visited = set()
            while pending:
                nominated = pending.pop()
                if nominated in visited:
                    continue
                visited.add(nominated)
                common = self._common_namespace(scope.namespace(), nominated)
                symbol = nominated._declared(name, horizon, kinds)
                if self._accepted(symbol, kinds):
                    injected.setdefault(common, []).append(symbol)
                pending.extend(nominated._nominated(horizon))
            found = list(injected.get(scope, ()))
            direct = scope._declared(name, horizon, kinds) if members or scope.kind != "class" else None
            if direct is None and scope.kind == "class" and members:
                # [class.member.lookup]: names of a base are members of the
                # derived class scope unless hidden there.
                class_type = getattr(scope, "class_type", None)
                definition = getattr(class_type, "definition", None)
                if definition is not None and definition.bases:
                    from pcc.frontends.cpp.inheritance import injected_base, visible_member
                    direct = getattr(class_type, "declaration_symbol", None)
                    if direct is None or direct.name != name:  # [class]/2: its own name hides that of a base.
                        direct = visible_member(definition, name)
                    if direct is None:
                        direct = injected_base(definition, name, coord)
                if getattr(class_type, "cpp_class_pattern", False) and class_type.bases:
                    from pcc.frontends.cpp.base_graph import find_member
                    if find_member(class_type.bases[0].dtype, name)[0] is not None:
                        # [temp.dep]/3 finds it in the nondependent base; the
                        # typed member Patterns have no base-subobject access yet.
                        raise CppDiagnostic("cpp.unsupported.class-templates",
                                            "base members named in class template members are not implemented", coord)
            if self._accepted(direct, kinds):
                found.append(direct)
            if found:
                return self._merge(found, name, coord)
            if scope is stop_at:
                break
            scope = scope.parent
        return None

    def _names_bound_template(self, name, symbol):
        """Is this the parameter name, as opposed to the original member?

        [temp.arg.template] The binding retains the argument's canonical
        declaration. Access to the declaration was checked where the
        argument was named. Only the parameter is named inside its user.
        """
        if symbol is None or symbol.kind not in ("class-template", "alias-template"):
            return False
        scope = self
        while scope is not None:
            if name in scope.names:
                return name in scope.template_names and scope.names[name] is symbol
            scope = scope.parent
        return False

    def resolve_name(self, name, namespace_only=False, qualifier_only=False,
                     elaborated_type=False):
        """Resolve a parsed path without replacing it by a flattened spelling."""
        qualifier_kinds = ("namespace", "namespace-alias", "type", "template-type")
        if elaborated_type:
            qualifier_kinds += ("class-template",)
        final_kinds = (("type", "template-type", "class-template") if elaborated_type else
                       ("namespace", "namespace-alias") if namespace_only else
                       qualifier_kinds if qualifier_only else None)
        scope = self.global_scope() if name.global_scope else self
        symbol = None
        for index, part in enumerate(name.parts):
            kinds = final_kinds if index == len(name.parts) - 1 else qualifier_kinds
            symbol = (scope.lookup(part, name.coord, kinds) if index == 0 and not name.global_scope
                      else scope.lookup_qualified(part, name.coord, kinds))
            if elaborated_type and symbol is None:
                injected = getattr(scope, "class_type", None)
                if injected is not None and part == injected.name:
                    # [class.qual]/2 keeps an elaborated injected-class-name
                    # a type, not a constructor. Reuse its canonical symbol.
                    symbol = getattr(injected, "declaration_symbol", None)
            if symbol is None and index and (kinds is None or "type" in kinds):
                definition = getattr(getattr(scope, "class_type", None), "definition", None)
                # [class.qual]/2: `S::S` names the constructor where the lookup does not ignore functions.
                constructor = kinds is None and definition is not None and part == definition.dtype.name
                if definition is not None and definition.bases and not constructor:
                    from pcc.frontends.cpp.inheritance import injected_base
                    symbol = injected_base(definition, part, name.coord, qualified=True)
            naming = (getattr(scope, "class_type", None) if index or name.global_scope
                      else getattr(symbol, "found_through", None))
            if index or name.global_scope or not self._names_bound_template(part, symbol):
                self.check_named_member_access(symbol, name.coord, naming)
            if symbol is not None and symbol.used_member is not None and symbol.kind not in ("function", "member"):
                symbol = symbol.used_member
            if index != len(name.parts) - 1:
                if symbol is not None and symbol.kind in ("template-type", "class-template"):
                    raise CppDiagnostic("cpp.unsupported.dependent-lookup",
                                        "dependent qualified lookup requires template/class semantics", name.coord)
                if (symbol is not None and symbol.kind == "type"
                        and getattr(unqualified(symbol.dtype), "cpp_class_type", False)):
                    owner = unqualified(symbol.dtype)
                    complete_layout = getattr(owner, "complete_layout", None)
                    if complete_layout is not None and not owner.complete:
                        from pcc.frontends.cpp.template_id_members import being_read
                        if not being_read(owner):
                            complete_layout(name.coord)
                    definition = owner.definition
                    if definition is None:
                        raise CppDiagnostic("cpp.incomplete-class",
                                            "class-qualified lookup requires a class definition", name.coord)
                    scope = definition.scope
                    continue
                if symbol is not None and symbol.kind == "type" and is_enum_type(symbol.dtype):
                    scope = unqualified(symbol.dtype).scope
                    continue
                if (symbol is not None and symbol.kind == "type"
                        and getattr(unqualified(symbol.dtype), "cpp_class_pattern", False)):
                    # [temp.dep.type]/1, [class.qual]: the injected-class-name of a
                    # class template names the current instantiation, whose
                    # members are known at the definition.
                    scope = unqualified(symbol.dtype).owner.member_scope
                    continue
                if symbol is None or symbol.namespace_scope is None:
                    # [temp.deduct]/8: a type without members can be a template argument.
                    kind = SubstitutionFailure if symbol is not None and symbol.kind == "type" else CppDiagnostic
                    raise kind("cpp.not-a-namespace", "'" + part + "' does not name a namespace", name.coord)
                scope = symbol.namespace_scope
        return symbol

    def declarator_qualifier(self, qualifier):
        """What the qualifier of a declarator-id names, and the accesses to check from the declared member.

        [class.access]/6: the member that is declared can name the classes around it.
        """
        lookup = Scope(self)
        lookup.deferred_member_access = []
        return lookup.resolve_name(qualifier, qualifier_only=True), lookup.deferred_member_access

    def check_named_member_access(self, symbol, coord, naming=None):
        """A name without an object expression: its implicit object, if any, is
        `this` of the lexically enclosing class, which may be derived from the
        member's class ([class.access.base]/5, [class.protected]).

        `naming` is the class before the `::` of a qualified name. The member
        must be accessible as one of that class. The access of a function is
        checked after overload resolution, by the call.
        """
        owner = getattr(symbol, "class_owner", None)
        if naming is not None and owner is not None and naming is not owner and symbol.kind not in ("function", "member"):
            deferred = getattr(self, "deferred_member_access", None)
            if deferred is not None:
                deferred.append((symbol, coord, naming))
                return
            from pcc.frontends.cpp.inheritance import require_member_access
            require_member_access(self, symbol, naming, None, coord)
            return
        if (owner is not None and getattr(symbol, "access", "public") != "public"
                and getattr(self, "deferred_member_access", None) is None):
            from pcc.frontends.cpp.inheritance import is_proper_base, lexical_classes, member_accessible
            for lexical in lexical_classes(self):
                if is_proper_base(owner, lexical) and member_accessible(
                        self, owner, symbol.access, lexical, lexical):
                    return
        self.check_member_access(symbol, coord)

    def check_member_access(self, symbol, coord):
        """Check the selected declaration, not a nominal type's alias history.

        A lexically enclosing class has access, and so does a class or a function
        that the member's class names as a friend. Friendship is checked by
        identity and is not propagated through another friend. A friend of a
        derived class can call a protected static function of the base that it
        names in the derived class. The class that names it is not known here.
        """
        if symbol is None or getattr(symbol, "access", "public") == "public":
            return
        owner = getattr(symbol, "class_owner", None)
        if owner is None:
            return
        deferred = getattr(self, "deferred_member_access", None)
        if deferred is not None:
            # The declaration parser resolves the owner after its return type.
            # Retain symbols, not spellings: later lookup cannot change access.
            deferred.append((symbol, coord, None))
            return
        from pcc.frontends.cpp.inheritance import AccessContext, friend_of_derived, member_or_friend
        context = AccessContext(self)
        if member_or_friend(context, owner) or (symbol.access == "protected" and symbol.kind == "function"
                                                and symbol.method_static and friend_of_derived(context, owner)):
            return
        raise CppDiagnostic("cpp.member-access",
                            "'" + symbol.name + "' is a " + symbol.access + " member", coord)

    def is_type_name(self, name):
        symbol = self.lookup(name)
        return symbol is not None and symbol.kind in ("type", "template-type")

    def open_namespace(self, name, coord, inline=False):
        if self.kind != "namespace":
            raise CppDiagnostic("cpp.namespace-scope", "namespace definition requires namespace scope", coord)
        if name is None:
            previous = self.unnamed_namespace
        else:
            candidates = [scope.names[name] for scope in self._inline_set() if name in scope.names]
            existing = self._merge(candidates, name, coord)
            if existing is not None and existing.kind != "namespace":
                raise CppDiagnostic("cpp.namespace-conflict", "namespace name conflicts with a declaration", coord)
            previous = existing.namespace_scope if existing is not None else None
        if previous is not None:
            if inline and not previous.inline:
                raise CppDiagnostic("cpp.namespace-inline-mismatch", "non-inline namespace cannot become inline", coord)
            return previous
        child = Scope(self, "namespace", name or "_GLOBAL__N_1", inline, name is None)
        if name is None:
            self.unnamed_namespace = child
        else:
            symbol = Symbol(name, "namespace", coord)
            symbol.owner, symbol.namespace_scope = self, child
            self.names[name] = symbol
        if inline:
            self.inline_namespaces.append(child)
        if inline or name is None:
            self.add_using_directive(child)
        return child

    def add_using_directive(self, namespace):
        if namespace not in self.using_directives:
            self.using_directives.append(namespace)
            if self.kind == "namespace":
                self.directive_serials[namespace] = next_declaration_serial()

    def add_using_declaration(self, symbol, coord):
        if symbol.name in self.forbidden_redeclarations:
            raise CppDiagnostic("cpp.redeclaration", "a name from the parentheses of the statement is redeclared in its outermost block", coord)
        if symbol.kind in ("namespace", "namespace-alias"):
            raise CppDiagnostic("cpp.using-namespace-name", "using-declaration cannot name a namespace", coord)
        if getattr(symbol, "class_owner", None) is not None:
            raise CppDiagnostic("cpp.using-class-member",
                                "a class member using-declaration requires a derived class scope", coord)
        if symbol.kind == "enumerator" and symbol.enum_type.scoped:
            raise CppDiagnostic("cpp.using-scoped-enumerator",
                                "C++17 using-declarations cannot name a scoped enumerator", coord)
        hidden = self.lookup_lexical(symbol.name)
        if hidden is not None and (hidden.kind in ("template-type", "template-value")
                                   or hidden.template_parameter is not None):
            raise CppDiagnostic("cpp.template-parameter-shadowing",
                                "using-declaration shadows a template parameter", coord)
        previous = self.names.get(symbol.name)
        if previous is not None and previous.kind == symbol.kind == "function":
            for own in previous.overloads:
                for imported in symbol.overloads:
                    if (own is not imported and (own.owner is self or self in own.declaration_scopes)
                            and not own.template_parameters and not imported.template_parameters
                            and own.parameters == imported.parameters
                            and own.variadic == imported.variadic):
                        raise CppDiagnostic("cpp.using-declaration-conflict",
                                            "imported function conflicts with a local declaration", coord)
        merged = self._merge([s for s in (previous, symbol) if s is not None], symbol.name, coord)
        # [namespace.udecl] Reimporting a type that is already visible does
        # not move its point of declaration past a retained template body.
        # Function groups still need a new snapshot when overloads change.
        if previous is merged and merged.kind == "type":
            return
        if merged.kind == "function":
            snapshot = Symbol(symbol.name, "function", coord)
            snapshot.overloads = list(merged.overloads)
            merged = snapshot
        self.using_history.setdefault(symbol.name, []).append((next_declaration_serial(), previous))
        self.names[symbol.name] = merged

    def lookup_lexical(self, name):
        """Check declaration conflicts without consulting using-directives."""
        scope = self
        while scope is not None:
            if name in scope.names:
                return scope.names[name]
            scope = scope.parent
        return None

    def declare(self, symbol):
        if symbol.name in self.forbidden_redeclarations:
            raise CppDiagnostic("cpp.redeclaration", "a name from the parentheses of the statement is redeclared in its outermost block", symbol.coord)
        hidden = self.lookup_lexical(symbol.name)
        if hidden is not None and (hidden.kind in ("template-type", "template-value")
                                   or hidden.template_parameter is not None):
            raise CppDiagnostic("cpp.template-parameter-shadowing",
                                f"declaration shadows template parameter '{symbol.name}'", symbol.coord)
        previous = self.hide_tag(symbol.name) if symbol.kind in HIDES_TAGS else self.names.get(symbol.name)
        if previous is not None:
            if previous.kind == symbol.kind == "type" and same_type(previous.dtype, symbol.dtype):
                return previous
            if previous.kind in HIDES_TAGS and symbol.name not in self.hidden_tags and (
                    getattr(symbol, "class_declaration", False) or getattr(symbol, "enum_declaration", False)):
                symbol.owner = self
                self.hidden_tags[symbol.name] = symbol
                return symbol
            raise CppDiagnostic(
                "cpp.redeclaration", f"redeclaration of '{symbol.name}'", symbol.coord
            )
        symbol.owner = self
        self.names[symbol.name] = symbol
        return symbol

    def declare_namespace_object(self, symbol, definition, storage=None):
        if self.kind != "namespace":
            raise CppDiagnostic("cpp.unsupported.block-storage",
                                "non-namespace object linkage is not implemented", symbol.coord)
        root = self.global_scope()
        previous = self.hide_tag(symbol.name)
        if previous is not None:
            if (previous.owner is not self and self not in previous.declaration_scopes
                    and not (symbol.requested_language_linkage == "C"
                             and previous.language_linkage == "C")):
                raise CppDiagnostic("cpp.using-declaration-conflict",
                                    "object declaration conflicts with an imported entity", symbol.coord)
            if not getattr(previous, "namespace_object", False):
                raise CppDiagnostic("cpp.redeclaration", "object name conflicts with a declaration", symbol.coord)
            if getattr(previous, "thread_local", False) != getattr(symbol, "thread_local", False):
                raise CppDiagnostic("cpp.invalid-storage-specifier",
                                    "object declarations must agree on thread_local", symbol.coord)
            # A later declaration may complete this object's outer bound.
            # Keep the incomplete type itself intact for aliases and other
            # objects. Different element types or known bounds still conflict.
            merge_bound = (array_type(previous.dtype) and array_type(symbol.dtype)
                           and (previous.dtype.bound is None or symbol.dtype.bound is None)
                           and same_type(previous.dtype.element, symbol.dtype.element))
            if not merge_bound and not same_type(previous.dtype, symbol.dtype):
                raise CppDiagnostic("cpp.conflicting-object-type",
                                    "object redeclaration has a different type", symbol.coord)
            if storage == "static" and not previous.internal_linkage:
                raise CppDiagnostic("cpp.conflicting-linkage",
                                    "static declaration follows an external object declaration", symbol.coord)
            if (not previous.internal_linkage and symbol.requested_language_linkage is not None
                    and symbol.requested_language_linkage != previous.language_linkage):
                raise CppDiagnostic("cpp.conflicting-language-linkage",
                                    "object redeclared with different language linkage", symbol.coord)
            if previous.internal_linkage and symbol.requested_language_linkage == "C":
                # [dcl.link]/5; both C++17 references reject a C-linkage
                # redeclaration of an internal-linkage (C++-linkage) object.
                raise CppDiagnostic("cpp.conflicting-language-linkage",
                                    "C-linkage redeclaration of an internal-linkage object", symbol.coord)
            if definition and previous.defined:
                raise CppDiagnostic("cpp.redefinition", "object has more than one definition", symbol.coord)
            if merge_bound and previous.dtype.bound is None:
                previous.dtype = symbol.dtype
            if definition:
                previous.defined = True
            if self not in previous.declaration_scopes:
                previous.declaration_scopes.append(self)
            return previous
        symbol.namespace_object = True
        symbol.defined = definition
        element = symbol.dtype
        while array_type(element):
            element = element.element  # an array of const elements is const-qualified
        # [basic.link]/3.2: an inline const variable keeps external linkage.
        local_name = storage == "static" or (isinstance(element, ConstType) and storage != "extern"
                                             and not symbol.inline_variable)
        symbol.internal_linkage = local_name or self.internal_linkage
        # [dcl.link] specifies the language of external variable *names*.
        # In particular a block-form static/const object does not join the
        # cross-namespace C registry merely because it is lexically in "C".
        symbol.language_linkage = (symbol.requested_language_linkage or "C++") if not symbol.internal_linkage else "C++"
        canonical = root.c_linkage_objects.get(symbol.name)
        if self is root and (canonical is not None or symbol.name in root.c_linkage_functions):
            if not (symbol.language_linkage == "C" and canonical is not None):
                raise CppDiagnostic("cpp.c-linkage-name-conflict",
                                    "a global object cannot share a distinct C entity's name", symbol.coord)
        if symbol.language_linkage == "C":
            global_object = root.names.get(symbol.name)
            if (symbol.name in root.c_linkage_functions
                    or getattr(global_object, "namespace_object", False)
                    and global_object.owner is root and global_object is not canonical):
                raise CppDiagnostic("cpp.c-linkage-name-conflict",
                                    "a C object conflicts with a C function or distinct global object", symbol.coord)
            if canonical is not None:
                if not same_type(canonical.dtype, symbol.dtype):
                    raise CppDiagnostic("cpp.conflicting-c-linkage-type",
                                        "C object declarations across namespaces have different types", symbol.coord)
                if definition and canonical.defined:
                    raise CppDiagnostic("cpp.redefinition", "C object has more than one definition", symbol.coord)
                if definition:
                    canonical.defined = True
                if self not in canonical.declaration_scopes:
                    canonical.declaration_scopes.append(self)
                self.names[symbol.name] = canonical
                return canonical
            root.c_linkage_objects[symbol.name] = symbol
            symbol.c_name = symbol.name
        else:
            symbol.c_name = mangle_object(symbol.name, self.namespace_path(), local_name)
        symbol.declaration_scopes.append(self)
        return self.declare(symbol)

    @staticmethod
    def _check_function_contract(previous, symbol):
        if previous.constexpr != symbol.constexpr or previous.constexpr_function != symbol.constexpr_function:
            raise CppDiagnostic("cpp.conflicting-constexpr", "function declarations must agree on constexpr", symbol.coord)
        if previous.nonthrowing != symbol.nonthrowing:
            raise CppDiagnostic("cpp.conflicting-exception-specification", "function declarations have different exception specifications", symbol.coord)
        if previous.only_declaration:
            raise CppDiagnostic("cpp.invalid-friend", "a friend declaration with a default argument is the only "
                                "declaration of the function", symbol.coord)
        if symbol.weak and previous.defined and not previous.weak:
            raise CppDiagnostic("cpp.unsupported.attributes", "the attribute 'weak' after the definition of '"
                                + symbol.name + "' is not implemented", symbol.coord)
        previous.weak = previous.weak or symbol.weak
        if symbol.noreturn and not previous.noreturn:
            raise CppDiagnostic("cpp.invalid-noreturn", "the first declaration of a noreturn function must carry the attribute", symbol.coord)

    def declare_function(self, symbol, definition):
        if self.hidden_functions:
            from pcc.frontends.cpp.block_functions import redeclare
            redeclare(self, symbol)
        previous = self.hide_tag(symbol.name)
        if previous is not None:
            if previous.kind != "function":
                raise CppDiagnostic(
                    "cpp.redeclaration", f"'{symbol.name}' is not a function", symbol.coord
                )
            # Global main has the same externally visible entry name for
            # both admitted signatures; [basic.start.main]/3 forbids overloading
            # it. Ordinary same-signature declarations still reconcile below.
            if self.parent is None and symbol.name == "main":
                for candidate in previous.overloads:
                    if candidate.owner is self and (
                            candidate.parameters != symbol.parameters
                            or candidate.variadic != symbol.variadic):
                        raise CppDiagnostic("cpp.redeclaration",
                                            "global main cannot be overloaded", symbol.coord)
            for candidate in previous.overloads:
                if bool(candidate.template_parameters) != bool(symbol.template_parameters):
                    continue
                if symbol.template_parameters:
                    if not same_signature(candidate, symbol):
                        continue
                elif (candidate.parameters != symbol.parameters
                      or candidate.variadic != symbol.variadic):
                    continue
                if (candidate.owner is not self and self not in candidate.declaration_scopes
                        and not (symbol.requested_language_linkage == "C"
                                 and candidate.language_linkage == "C")):
                    raise CppDiagnostic("cpp.using-declaration-conflict",
                                        "declaration conflicts with an imported function", symbol.coord)
                # [dcl.link]/1: only a name with external linkage has a language
                # linkage. A function declared static keeps its internal linkage.
                if (symbol.requested_language_linkage is not None and not candidate.internal_linkage
                        and symbol.requested_language_linkage != candidate.language_linkage):
                    raise CppDiagnostic("cpp.conflicting-language-linkage",
                                        "function redeclared with different language linkage", symbol.coord)
                self._check_function_contract(candidate, symbol)
                if symbol.internal_linkage and not candidate.internal_linkage:
                    raise CppDiagnostic("cpp.conflicting-function-linkage",
                                        "an earlier declaration gives the function external linkage", symbol.coord)
                if not symbol.template_parameters and candidate.dtype != symbol.dtype:
                    raise CppDiagnostic("cpp.return-type-overload",
                                        "functions cannot differ only in return type", symbol.coord)
                if symbol.deleted_template:
                    raise CppDiagnostic("cpp.deleted-definition-not-first",
                                        "a deleted definition must be the first declaration", symbol.coord)
                if definition and candidate.defined:
                    raise CppDiagnostic("cpp.redefinition",
                                        f"redefinition of '{symbol.name}'", symbol.coord)
                if symbol.template_parameters and not getattr(candidate, "pack_placeholder", False):
                    from pcc.frontends.cpp.template_defaults import merge_defaults
                    merge_defaults(candidate.template_parameters, symbol.template_parameters, ordered=False)
                if definition:
                    candidate.defined = True
                if self not in candidate.declaration_scopes:
                    candidate.declaration_scopes.append(self)
                return candidate
        symbol.language_linkage = symbol.requested_language_linkage or "C++"
        if symbol.language_linkage == "C":
            global_object = self.global_scope().names.get(symbol.name)
            if (symbol.name in self.global_scope().c_linkage_objects
                    or getattr(global_object, "namespace_object", False)
                    and global_object.owner is self.global_scope()):
                raise CppDiagnostic("cpp.c-linkage-name-conflict",
                                    "a C function cannot share a C or global object's name", symbol.coord)
            registry = self.global_scope().c_linkage_functions
            canonical = registry.get(symbol.name)
            if canonical is not None:
                self._check_function_contract(canonical, symbol)
                if (canonical.parameters != symbol.parameters or canonical.dtype != symbol.dtype
                        or canonical.variadic != symbol.variadic):
                    raise CppDiagnostic("cpp.conflicting-c-linkage-type",
                                        "a C-linkage function cannot be overloaded across namespaces", symbol.coord)
                if definition and canonical.defined:
                    raise CppDiagnostic("cpp.redefinition",
                                        "C-linkage function already has a definition", symbol.coord)
                symbol = canonical
            else:
                registry[symbol.name] = symbol
            symbol.c_name = symbol.name
        elif not symbol.template_parameters:
            symbol.c_name = mangle_function(
                symbol.name, symbol.parameters, self.namespace_path(), symbol.variadic,
                local_name=symbol.internal_linkage,
            )
        if previous is None:
            previous = Symbol(symbol.name, "function", symbol.coord)
            self.names[symbol.name] = previous
        if symbol not in previous.overloads:
            previous.overloads.append(symbol)
        if symbol.owner is None:
            symbol.owner = self
            symbol.internal_linkage = symbol.internal_linkage or self.namespace().internal_linkage
        if self not in symbol.declaration_scopes:
            symbol.declaration_scopes.append(self)
        if definition:
            symbol.defined = True
        return symbol


def argument_dependent_lookup(name, arguments, ordinary, coord):
    """ADL for classes, their complete base chains and type template arguments.

    N4659 [basic.lookup.argdep]/2: aliases add no namespace; non-type
    arguments add no associated entities. Follow type structure without
    requesting layout, including function types appearing as type arguments.
    Follow the bases already bound on a complete class. A pointer or
    reference to an incomplete specialization instantiates it only if its
    template declares friends, which are found through the class ([temp.inst]/1).
    """
    if ordinary is not None and (ordinary.kind != "function" or getattr(ordinary, "block_declared", False)):
        return ordinary
    from pcc.frontends.cpp.base_graph import direct_bases
    from pcc.frontends.cpp.templates import VALUE_ARGUMENTS, TemplateName
    from pcc.frontends.cpp.types import FunctionType
    namespaces, classes = [], []
    pending = list(arguments)
    seen_types = set()
    while pending:
        dtype = unqualified(pending.pop())
        if dtype in seen_types:
            continue
        seen_types.add(dtype)
        if isinstance(dtype, TemplateName):
            namespaces.append(dtype.declaration_scope.namespace())
            classes.append(getattr(dtype.declaration_scope, "class_type", None))
            continue
        if isinstance(dtype, ReferenceType):
            pending.append(dtype.referent)
            continue
        if pointer_type(dtype) or array_type(dtype):
            pending.append(dtype.element if array_type(dtype) else dtype.pointee)
            continue
        if isinstance(dtype, FunctionType):
            pending.extend(dtype.parameters)
            pending.append(dtype.result)
            continue
        if getattr(dtype, "cpp_class_type", False) or is_enum_type(dtype):
            namespace = dtype.declaration_scope
            if namespace is None:
                raise CppDiagnostic("cpp.unsupported.associated-lookup",
                                    "nominal type has no recorded declaring namespace for ADL", coord)
            namespaces.append(namespace.namespace())
            classes.append(getattr(namespace, "class_type", None))
            if getattr(dtype, "cpp_class_type", False):
                if not dtype.complete and dtype.friends_need_layout:
                    dtype.complete_layout(coord)
                classes.append(dtype)
                if dtype.complete:
                    pending.extend(direct_bases(dtype))
            pending.extend(argument for argument in getattr(dtype, "template_arguments", ())
                           if not isinstance(argument, VALUE_ARGUMENTS))
            enclosing = getattr(dtype, "enclosing_class", None)
            if enclosing is not None:
                pending.append(enclosing)
    candidates = [] if ordinary is None else [ordinary]
    visited = set()
    while namespaces:
        namespace = namespaces.pop()
        if namespace in visited:
            continue
        visited.add(namespace)
        symbol = namespace.names.get(name)
        if symbol is not None and symbol.kind == "function":
            candidates.append(symbol)
        # Unlike ordinary qualified lookup, ADL ignores using-directives.
        namespaces.extend(namespace.inline_namespaces)
        if namespace.inline and namespace.parent is not None:
            namespaces.append(namespace.parent)
    # [basic.lookup.argdep]/4: a friend function is visible through the class that declares it.
    friends = Symbol(name, "function", coord)
    for dtype in classes:
        for friend in getattr(getattr(dtype, "definition", None), "friend_functions", ()):
            if (friend.symbol.name == name and friend.symbol.owner in visited
                    and getattr(friend.symbol, "class_owner", None) is None and friend.symbol not in friends.overloads):
                friends.overloads.append(friend.symbol)
    if friends.overloads:
        candidates.append(friends)
    return Scope._merge(candidates, name, coord)


def function_specialization(origin, bindings, explicit_arguments=None):
    """The declaration of `origin` for these template arguments."""
    specialization = origin.instances.get(bindings)
    if specialization is not None:
        return specialization
    if getattr(origin, "constructor", False):
        if getattr(origin, "specialize_inherited", None) is not None:
            return origin.specialize_inherited(bindings)
        from pcc.frontends.cpp.constructor_templates import specialize
        return specialize(origin, bindings)
    bind = origin.bind_signature_type or substitute
    specialization = Symbol(origin.name, "function", origin.coord,
                            c_name=mangle_instance(origin, bindings),
                            arity=len(origin.parameters), dtype=bind(origin.dtype, bindings),
                            parameters=tuple(bind(p, bindings) for p in origin.parameters))
    specialization.template_origin, specialization.noreturn = origin, origin.noreturn
    specialization.template_arguments = bindings
    specialization.explicit_template_arguments = explicit_arguments
    specialization.constexpr, specialization.variadic = origin.constexpr, origin.variadic
    from pcc.frontends.cpp.exception_specifications import specialize as specialize_exceptions
    specialize_exceptions(specialization, origin)
    # A specialization belongs to its declaration's namespace, not the scope
    # importing or calling the template. In particular, unnamed-namespace
    # instances remain TU-local.
    specialization.owner = origin.owner
    from pcc.frontends.cpp.function_arguments import internal
    specialization.internal_linkage = origin.internal_linkage or internal(bindings)
    return specialization


class ViableCandidates:
    """The viable candidates of a call with the ranks of their conversions, and what the ranking reads."""

    def __init__(self, arguments, source_arguments, arrays, null_constants, viable, errors, packed=()):
        self.arguments, self.source_arguments, self.arrays = arguments, source_arguments, arrays
        self.null_constants, self.viable, self.errors = null_constants, viable, errors
        self.packed = packed  # The specializations for which takes_pack() is true.


def resolve_overload(group, arguments, types, coord, null_constants=None, lvalues=None,
                     explicit_arguments=None, *, user_conversions=True):
    """Select a unique best viable candidate, using a per-argument partial order.

    Without `user_conversions` the arguments are those of a converting
    constructor ([over.best.ics]/4).
    """
    return best_viable(group.name, viable_candidates(
        group, arguments, types, coord, null_constants, lvalues, explicit_arguments,
        user_conversions=user_conversions), types, coord)


def viable_candidates(group, arguments, types, coord, null_constants=None, lvalues=None,
                      explicit_arguments=None, *, user_conversions=True):
    """[over.match.viable], after the deduction of each template."""
    from pcc.frontends.cpp import array_references
    from pcc.frontends.cpp.parameter_packs import expanded
    lvalue_arrays = array_references.lvalue_arrays(arguments)
    offered = arguments  # A constructor that takes an array by reference can convert an argument.
    source_arguments, arrays = array_references.separate(arguments)
    group = expanded(group, source_arguments, explicit_arguments)
    arguments = [unqualified(argument) for argument in source_arguments]
    if lvalues is None and any(isinstance(t, ReferenceType)
                               for candidate in group.overloads for t in candidate.parameters):
        raise CppDiagnostic("cpp.unsupported.references",
                            "reference overload resolution requires source value categories", coord)
    lvalues = [False] * len(arguments) if lvalues is None else lvalues
    if null_constants is None:
        null_constants = [False] * len(arguments)
    if any(getattr(candidate, "scalar_reference_template", False) for candidate in group.overloads):
        if len(group.overloads) != 1:
            raise CppDiagnostic("cpp.unsupported.references",
                                "reference-template overload ordering is not implemented", coord)
    from pcc.frontends.cpp.template_template_parameters import takes_pack
    viable, packed = [], []
    binding_errors = []
    for candidate in group.overloads:
        if explicit_arguments is not None and not candidate.template_parameters:
            continue
        count = len(candidate.parameters)
        if len(arguments) < count:
            defaults = getattr(candidate, "default_arguments", ())
            if len(defaults) != count or any(value is None for value in defaults[len(arguments):]):
                continue
        elif len(arguments) > count and not candidate.variadic:
            continue
        if candidate.template_parameters:
            try:
                scalar_reference = getattr(candidate, "scalar_reference_template", False)
                cv_sources = scalar_reference or candidate.bind_signature_type is not None
                bindings = deduce(candidate, (source_arguments if cv_sources else arguments)[:count],
                                  explicit_arguments, types,
                                  lvalues=[any(pair) for pair in zip(lvalues, lvalue_arrays)],
                                  omitted_arguments=len(arguments) < count, arrays=arrays)
                if scalar_reference and bindings is not None:
                    for formal in candidate.parameters:
                        if isinstance(formal, ReferenceType):
                            referent = substitute(formal.referent, bindings)
                            if (isinstance(referent, ConstType) or not types.arithmetic_operand(referent)
                                    or is_enum_type(referent) or not types.value_lowering_supported(referent)):
                                raise CppDiagnostic("cpp.unsupported.references",
                                                    "reference template specialization requires mutable builtin scalar referents", coord)
            except CppDiagnostic as error:
                if not isinstance(error, SubstitutionFailure):
                    binding_errors.append(error)
                continue
            if bindings is None or not names_member_types(candidate, bindings):
                continue
            given = len(explicit_arguments or ())
            takes = takes_pack(candidate.template_parameters[given:], bindings[given:])
            try:
                candidate = function_specialization(candidate, bindings, explicit_arguments)
            except SubstitutionFailure:
                continue
            if takes:
                packed.append(candidate)
        ranks = []
        for index, (source, destination, null) in enumerate(zip(arguments, candidate.parameters, null_constants)):
            if index == 0 and getattr(candidate, "neutral_object", False):
                # [over.match.funcs]/4: a static member's implicit object
                # parameter matches any object, with no conversion.
                ranks.append(0)
                continue
            if isinstance(destination, ReferenceType):
                from pcc.frontends.cpp.references import conversion_rank
                source = array_references.source_type(offered[index], arrays[index], destination)
                lvalue = lvalue_arrays[index] if source is arrays[index] else lvalues[index]
                rank = conversion_rank(source, destination, lvalue, types, null,
                                       user_conversions=user_conversions)
            else:
                from pcc.frontends.cpp.references import value_conversion_rank
                rank = value_conversion_rank(source if arrays[index] is None else offered[index], destination, types,
                                             null, lvalue=lvalues[index], user_conversions=user_conversions)
            if rank is None:
                break
            ranks.append(rank)
        if len(ranks) == len(candidate.parameters) and candidate.variadic:
            ranks.extend([3] * (len(arguments) - len(candidate.parameters)))
        if len(ranks) == len(arguments):
            viable.append((candidate, ranks))
    return ViableCandidates(arguments, source_arguments, arrays, null_constants, viable, binding_errors, packed)


def _hides_inherited(candidate, other, count):
    """[over.match.best]/1: a constructor of a class D is better than one of a base of D with the same parameter types."""
    if getattr(other, "constructor_inherited", None) is None:
        return False
    owners = []
    for symbol in (candidate, other):
        while getattr(symbol, "constructor_inherited", None) is not None:
            symbol = symbol.constructor_inherited
        owners.append(getattr(symbol, "class_owner", None))
    from pcc.frontends.cpp.inheritance import is_proper_base
    return (owners[0] is not None and is_proper_base(owners[1], owners[0])
            and candidate.parameters[:count] == other.parameters[:count])


def best_viable(name, found, types, coord):
    """[over.match.best]. Summing conversion costs is wrong: better on one argument and
    worse on another makes candidates incomparable, not a numerical tie-break.

    A candidate's `rewritten` is 1 for a rewritten candidate of C++20 and 2 for one
    whose parameters are in reversed order (rewritten_comparisons.py).
    """
    from pcc.frontends.cpp import array_references
    arguments, source_arguments, arrays = found.arguments, found.source_arguments, found.arrays
    null_constants, viable, binding_errors = found.null_constants, found.viable, found.errors
    if not viable:
        if binding_errors and all(error.code == binding_errors[0].code for error in binding_errors):
            raise binding_errors[0]
        raise CppDiagnostic("cpp.no-viable-overload",
                            f"no viable overload for '{name}'", coord)
    best = []
    potential_template_winners = []
    for candidate, ranks in viable:
        beats_all = True
        could_beat_all = True
        for other, other_ranks in viable:
            if other is candidate:
                continue
            comparisons = []
            for index, (source, null) in enumerate(zip(arguments, null_constants)):
                first_ellipsis = index >= len(candidate.parameters)
                second_ellipsis = index >= len(other.parameters)
                if first_ellipsis or second_ellipsis:
                    comparisons.append(int(first_ellipsis) - int(second_ellipsis))
                elif index == 0 and (getattr(candidate, "neutral_object", False)
                                     or getattr(other, "neutral_object", False)):
                    # [over.match.best]/1: a static member's ICS1 is neither
                    # better nor worse than any other candidate's.
                    comparisons.append(0)
                else:
                    first, second = candidate.parameters[index], other.parameters[index]
                    order = (None if arrays[index] is None else
                             array_references.compare(source, arrays[index], first, second, types))
                    if order is not None:
                        comparisons.append(order)
                    elif (isinstance(first, ReferenceType) or isinstance(second, ReferenceType)
                            or getattr(source, "cpp_braced_list", False) or getattr(source, "cpp_overload_set", False)
                            or any(getattr(dtype, "cpp_class_type", False)
                                   for dtype in (source, unqualified(first), unqualified(second)))):
                        from pcc.frontends.cpp.references import compare
                        comparisons.append(compare(source_arguments[index], first, second, types, null))
                    else:
                        comparisons.append(types.compare_conversions(source, first, second, null))
            no_worse = all(value <= 0 for value in comparisons)
            better = any(value < 0 for value in comparisons)
            non_template_preferred = (candidate.template_origin is None
                                      and other.template_origin is not None)
            if no_worse and (better or non_template_preferred):
                continue
            rewritten, other_rewritten = (getattr(item, "rewritten", 0) for item in (candidate, other))
            if (no_worse and not better and candidate.template_origin is None and other.template_origin is None
                    and (rewritten < other_rewritten or _hides_inherited(candidate, other, len(arguments)))):
                continue
            if (no_worse and not better
                    and candidate.template_origin is not None
                    and other.template_origin is not None):
                if (candidate in found.packed) != (other in found.packed):
                    if other in found.packed:
                        continue
                    beats_all = could_beat_all = False
                    break
                # Call-context partial ordering compares the declaration
                # patterns, not the coincidentally equal instantiated types.
                from pcc.frontends.cpp.template_ordering import compare_template_order
                origin = candidate.template_origin
                implicit_objects = len(candidate.parameters) - len(origin.parameters)
                order = compare_template_order(origin, other.template_origin, len(arguments) - implicit_objects,
                                               (rewritten == 2, other_rewritten == 2))
                from pcc.frontends.cpp.deduction_guides import rank
                if order == -1 or order == 0 and (rewritten < other_rewritten
                                                  or _hides_inherited(candidate, other, len(arguments))
                                                  or rank(origin) < rank(other.template_origin)):
                    continue
                if order is None:
                    # This unresolved tie could become a win, but a third
                    # candidate with a better conversion can still rule it out.
                    beats_all = False
                    continue
            # Incomparable or worse conversion sequences cannot be rescued
            # by template partial ordering. Known equal patterns have no win.
            beats_all = False
            could_beat_all = False
            break
        if beats_all:
            best.append(candidate)
        elif could_beat_all:
            potential_template_winners.append(candidate)
    if len(best) != 1:
        if potential_template_winners:
            raise CppDiagnostic("cpp.unsupported.template-ordering",
                                "partial ordering of these function templates is not implemented", coord)
        raise CppDiagnostic("cpp.ambiguous-overload",
                            f"ambiguous overload for '{name}'", coord)
    selected = best[0]
    for error in binding_errors:
        if error.code.startswith("cpp.unsupported."):
            # This candidate was not examined, so it could be the better one.
            # Nothing is better than a function that takes the arguments as they are.
            if selected.template_origin is not None or any(
                    ranks != [0] * len(ranks) for candidate, ranks in viable if candidate is selected):
                raise error
    from pcc.frontends.cpp.deleted_functions import require_usable
    # [dcl.fct.def.delete]/2: even in unevaluated expressions, but
    # only *after* normal overload resolution has selected the function.
    require_usable(selected, coord)
    from pcc.frontends.cpp.deduced_results import use
    use(selected, coord)
    return selected
