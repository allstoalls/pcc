// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Ast {
using Places = Array<u16, 354>;
template <class Get> Places places(const Get& get) {
#define N(K, T) +requires(T* n) { get(n); }
    static_assert((0 NODES(N) LEAVES(N)) > 0, "no kind has this part: is the name of the field right?");
#undef N
    Places at{};
    auto base = uptr(4096);
#define N(K, T) \
    if constexpr (requires(T* n) { get(n); }) \
        at[Kind##K] = u16(reinterpret_cast<uptr>(get(static_cast<T*>(reinterpret_cast<Node*>(base)))) - base);
    NODES(N)
    LEAVES(N)
#undef N
    return at;
}

template <class T> INLINE T* place_in(Node* node, const Places& at) {
    auto offset = at[node->kind];
    return offset ? reinterpret_cast<T*>(reinterpret_cast<char*>(node) + offset) : nullptr;
}

COLD [[noreturn]] static void lacks(Node* node, const char* what) {
    panic(kind_string(node->kind) + " has no " + Str(what, int(strlen(what))));
}

template <class T> INLINE P<T>& part_of(Node* node, const Places& at, const char* what) {
    auto part = place_in<P<T>>(node, at);
    if (!part) lacks(node, what);
    return *part;
}

template <class T> INLINE T* part_or_null(Node* node, const Places& at) {
    auto part = place_in<P<T>>(node, at);
    return part ? part->get() : nullptr;
}

INLINE Slice<Node*> nodes_of(NodeList* list) { return list ? Slice<Node*>(list->nodes) : nullptr; }
#define FIELD_AS(name, field) \
    static const Places name##_at = places([](auto* n) \
                                               requires requires { n->field->loc; } \
                                           { return &n->field; });
#define FIELD(name) FIELD_AS(name, name)
#define BASE_FIELD(Base, name) \
    static const Places name##_at = places([]<class T>(T* n) \
                                               requires(requires { n->name->loc; } || std::is_base_of_v<Base, T>) \
                                           { \
                                               if constexpr (requires { n->name->loc; }) return &n->name; \
                                               else return &n->Base::name; \
                                           });
#define PART(T, name) \
    FIELD(name) \
    T* Node::name() { return part_of<T>(this, name##_at, #name); }
#define LIST(field, list, elements) \
    NodeList* Node::list() { return part_of<NodeList>(this, field##_at, #field); } \
    Slice<Node*> Node::elements() { return nodes_of(list()); }
FIELD(expression)
INLINE Node* Node::expression() { return part_of<Node>(this, expression_at, "Expression"); }
FIELD(initializer)
INLINE Node* Node::initializer() { return part_of<Node>(this, initializer_at, "Initializer"); }
PART(Node, tag_name)
PART(Node, label)
PART(Node, attributes)
PART(Node, module_specifier)
PART(Node, import_clause)
PART(Node, statement)
PART(Node, question_dot_token)
PART(Node, type_expression)
PART(Node, class_name)
PART(NodeList, children)
FIELD(arguments)
LIST(arguments, argument_list, arguments)
FIELD(type_arguments)
LIST(type_arguments, type_argument_list, type_arguments)
static const Places type_parameters_at =
    places([]<class T>(T* n)
               requires(requires { n->type_parameters->loc; }
                        || std::is_base_of_v<FunctionLikeBase, T> || std::is_base_of_v<ClassLikeBase, T>)
           {
               if constexpr (std::is_base_of_v<FunctionLikeBase, T>) return &n->FunctionLikeBase::type_parameters;
               else if constexpr (std::is_base_of_v<ClassLikeBase, T>) return &n->ClassLikeBase::type_parameters;
               else return &n->type_parameters;
           });
LIST(type_parameters, type_parameter_list, type_parameters)
BASE_FIELD(CaseOrDefaultClauseBase, statements)
LIST(statements, statement_list, statements)
FIELD(comment)
LIST(comment, comment_list, comments)
FIELD(properties)
LIST(properties, property_list, properties)
FIELD(elements)
LIST(elements, element_list, elements)
BASE_FIELD(ClassLikeBase, members)
NodeList* Node::member_list() { return part_of<NodeList>(this, members_at, "Members"); }

Slice<Node*> Node::members() {
    if (UNLIKELY((flags & NodeFlagsLazy) != NodeFlags(0))) build(symbol());
    return nodes_of(member_list());
}

FIELD(property_name)
Node* Node::property_name() { return part_or_null<Node>(this, property_name_at); }
BASE_FIELD(NamedMemberBase, postfix_token)
Node* Node::postfix_token() { return part_or_null<Node>(this, postfix_token_at); }
FIELD_AS(name, name_)
Node* Node::name() { return part_or_null<Node>(this, name_at); }
template <class T>
constexpr bool is_type_asked = !std::is_same_v<T, JSDocVariadicType> && !std::is_same_v<T, JSDocSignature>;

static const Places type_at =
    places([]<class T>(T* n)
               requires(is_type_asked<T> && (requires {
                            n->type->loc;
                        } || std::is_base_of_v<FunctionLikeBase, T> || std::is_same_v<T, JSDocParameterOrPropertyTag>))
           {
               if constexpr (std::is_base_of_v<FunctionLikeBase, T>) return &n->FunctionLikeBase::type;
               else if constexpr (std::is_same_v<T, JSDocParameterOrPropertyTag>) return &n->type_expression;
               else return &n->type;
           });
Node* Node::type() { return part_or_null<Node>(this, type_at); }

FIELD(question_token)

Node* Node::question_token() {
    if (auto token = part_or_null<Node>(this, question_token_at); token) return token;
    auto postfix = postfix_token();
    return postfix && postfix->kind == KindQuestionToken ? postfix : nullptr;
}

#define DATA(Part, getter) \
    static const Places getter##_at = places([](auto* n) \
                                                 requires requires { static_cast<Part*>(n); } \
                                             { return static_cast<Part*>(n); }); \
    Part* Node::getter() { return place_in<Part>(this, getter##_at); }
DATA(FlowNodeBase, flow_node_data)
DATA(DeclarationBase, declaration_data)
DATA(ExportableBase, exportable_data)
DATA(LocalsContainerBase, locals_container_data)
DATA(FunctionLikeBase, function_like_data)
DATA(ClassLikeBase, class_like_data)
DATA(BodyBase, body_data)
DATA(LiteralLikeNodeBase, literal_like_data)
DATA(TemplateLiteralLikeNodeBase, template_literal_like_data)
DATA(CaseOrDefaultClauseBase, case_or_default_clause_data)
FIELD_AS(modifiers, modifiers_)
ModifierList* Node::modifiers() { return part_or_null<ModifierList>(this, modifiers_at); }

struct MutableNode : Node {
    MutableNode() = default;
    MutableNode(const Node& b) : Node(b) {}
    void set_expression(Node* expr) { part_of<Node>(this, expression_at, "Expression") = expr; }

    void set_type(Node* t) { part_of<Node>(this, type_at, "Type") = t; }

    void set_initializer(Node* initializer) { part_of<Node>(this, initializer_at, "Initializer") = initializer; }

    void set_modifiers(ModifierList* modifiers) {
        if (auto part = place_in<P<ModifierList>>(this, modifiers_at); part) *part = modifiers;
    }
};

#undef DATA
#undef LIST
#undef PART
#undef BASE_FIELD
#undef FIELD

}
