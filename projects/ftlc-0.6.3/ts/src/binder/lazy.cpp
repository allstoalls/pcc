// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Ast {
static void build_node(Node* node) {
    auto file = get_source_file_of_node(node);
    auto p = Parser::get_parser();
    p->initialize_state({.file_name = file->file_name(), .path_key = file->path_key()}, file->text(), ScriptKindTS);
    p->context_flags = node->flags & NodeFlagsContextFlags;
    p->parsing_contexts = 1;
    p->scanner->reset_pos(node->pos());
    p->next_token();
    Node* full =
        node->kind == KindVariableDeclaration ? p->parse_variable_declaration_worker(true) : p->parse_statement();
    if (full->kind != node->kind || full->end() != node->end() || len(p->diagnostics))
        panic("a declaration was misread");
    Parser::put_parser(p);
    switch (node->kind) {
        case KindInterfaceDeclaration: {
            auto to = node->as_interface_declaration(), from = full->as_interface_declaration();
            to->type_parameters = from->type_parameters;
            to->heritage_clauses = from->heritage_clauses;
            to->members = from->members;
            break;
        }
        case KindClassDeclaration: {
            auto to = node->as_class_declaration(), from = full->as_class_declaration();
            to->ClassLikeBase::type_parameters = from->ClassLikeBase::type_parameters;
            to->ClassLikeBase::heritage_clauses = from->ClassLikeBase::heritage_clauses;
            to->ClassLikeBase::members = from->ClassLikeBase::members;
            break;
        }
        case KindTypeAliasDeclaration: {
            auto to = node->as_type_alias_declaration(), from = full->as_type_alias_declaration();
            to->type_parameters = from->type_parameters;
            to->type = from->type;
            break;
        }
        case KindFunctionDeclaration: {
            auto to = node->as_function_declaration(), from = full->as_function_declaration();
            to->FunctionLikeBase::type_parameters = from->FunctionLikeBase::type_parameters;
            to->FunctionLikeBase::parameters = from->FunctionLikeBase::parameters;
            to->FunctionLikeBase::type = from->FunctionLikeBase::type;
            break;
        }
        default: node->as_variable_declaration()->type = full->as_variable_declaration()->type;
    }
    each_child_of_node(node, [node](Node* child) {
        child->parent = node;
        return false;
    });
    auto b = Binder::get_binder();
    b->file = file;
    b->container = b->block_scope_container = file->as_node();
    b->unreachable_flow = b->new_flow_node(FlowFlagsUnreachable);
    b->current_flow = b->new_flow_node(FlowFlagsStart);
    b->bind_inside(node);
    Binder::put_binder(b);
}

void build_now(Symbol* symbol) {
    static Sync_::Mutex locks[64];
    auto is_lazy = [](Node* n) {
        return (std::atomic_ref(n->flags).load(std::memory_order_acquire) & NodeFlagsLazy) != NodeFlags(0);
    };
    auto was = building;
    building = true;
    for (Node* declaration : symbol->declarations()) {
        if (!is_lazy(declaration)) continue;
        auto main = declaration->symbol();
        auto& lock = locks[reinterpret_cast<uptr>(main) >> 4 & 63];
        lock.lock();
        if (main->is_lazy()) {
            for (Node* d : main->declarations())
                if (is_lazy(d)) build_node(d);
            for (Node* d : main->declarations())
                if (is_lazy(d))
                    std::atomic_ref(reinterpret_cast<u32&>(d->flags))
                        .fetch_and(~u32(NodeFlagsLazy), std::memory_order_release);
            std::atomic_ref(main->data->declaration_count).fetch_and(INT_MAX, std::memory_order_release);
        }
        lock.unlock();
    }
    std::atomic_ref(symbol->data->declaration_count).fetch_and(INT_MAX, std::memory_order_release);
    building = was;
    if (symbol->data->extra && symbol->data->extra->late) {
        LateMembers* late = symbol->data->extra->late;
        symbol->data->extra->late = nullptr;
        late->checker->merge_late(symbol, late->of);
    }
}

}
#if defined(__x86_64__)
asm(".globl build_far\nbuild_far: jmp build_near\n");
extern "C" [[gnu::cold]] void build_far(Ast::Symbol* symbol);
extern "C" [[gnu::used]] void build_near(Ast::Symbol* symbol) { Ast::build_now(symbol); }
void Ast::build(Symbol* symbol) { build_far(symbol); }
#else
void Ast::build(Symbol* symbol) { build_now(symbol); }
#endif
