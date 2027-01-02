// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

bool claim_task(Node* node) {
    if (repeating) repeated.add(node);
    if (claim(node) || repeating) return true;
    if (!sharing->left_out && !is_helper) {
        sharing->left_out = true;
        sharing->sure = Slices::clone(diagnostics.get_diagnostics_for_file(sharing->file));
    }
    return false;
}

void check_shared_elements(Slice<Node*> nodes) {
    if (entering) return;
    bool is_offered = false, is_whole = len(nodes) && is_source_file(nodes[0]->parent);
    for (int i = 0; i < len(nodes) && !sharing->is_done; ++i) {
        bool offers = !repeating && !is_offered && i < len(nodes) - 1 && (is_whole || SharedFile::idle);
        if (offers) {
            auto rest = make_slice<SharedFile::Task>(0, len(nodes) - i - 1);
            for (auto node : nodes.from(i + 1)) rest.push({node, false});
            sharing->offer(rest);
        }
        if (!is_offered && !repeating || claim_task(nodes[i])) check_source_element(nodes[i]);
        is_offered |= offers;
    }
}

void check_shared_deferred(SourceFile* file) {
    auto links = source_file_links.get(file);
    int at = 0, offered = 0;
    links->deferred_nodes.values()([&](Node* node) -> bool {
        if (sharing->is_done) return false;
        int first = max(offered, ++at), all = links->deferred_nodes.size();
        if (!repeating && all > first && (at == 1 || SharedFile::idle)) {
            auto rest = make_slice<SharedFile::Task>(0, all - first);
            int i = 0;
            links->deferred_nodes.values()([&](Node* other) -> bool {
                if (++i > first) rest.push({other, true});
                return true;
            });
            offered = all;
            sharing->offer(rest);
        }
        if (claim_task(node)) check_deferred_node(node);
        return true;
    });
    if (entered_file != file) put_off = links->deferred_nodes.m, entered_file = file;
    links->deferred_nodes = Collections::OrderedSet<Node*>{};
}

void enter(Node* task) {
    Slice<Node*> around{};
    for (auto node = task->parent.get(); node && node->parent; node = node->parent) around.push(node);
    entering = true;
    for (int i = len(around) - 1; i >= 0; --i) {
        auto node = around[i];
        bool was_listed = is_listed(node);
        if ((was_listed || put_off.has(node)) && entered.add_if_absent(node))
            was_listed ? (void)check_source_element(node) : check_deferred_node(node);
    }
    entering = false;
}

void check_task(SharedFile::Task task) {
    enter(task.node);
    if (task.is_deferred) check_deferred_node(task.node);
    else check_source_element(task.node);
}

Slice<Diagnostic*> finish_shared() {
    auto links = source_file_links.get(sharing->file);
    links->type_checked = false;
    clear(repeated.m);
    for (;;) {
        auto next = sharing->take(false);
        repeating = !next.node;
        if (repeating) {
            sharing->mu.lock();
            for (auto task : sharing->taken)
                if (!repeated.has(task.node)) next = task;
            bool is_over = !next.node && !len(sharing->tasks);
            if (is_over) sharing->is_done = true;
            sharing->mu.unlock();
            if (is_over) break;
            if (!next.node) continue;
            repeated.add(next.node);
        }
        check_task(next);
        check_shared_deferred(sharing->file);
    }
    repeating = false;
    produce_deferred_diagnostics();
    clear(reported_unreachable_nodes.m);
    links->type_checked = true;
    if (!sharing->file->is_declaration_file) {
        renamed_binding_elements_in_types.push_all(sharing->renamed_binding_elements);
        check_unused_renamed_binding_elements();
        links->identifier_check_nodes.push_all(sharing->identifier_check_nodes);
        if (checks_unused()) check_unused_identifiers(links->identifier_check_nodes);
    }
    auto found = sharing->found;
    found.push_all(diagnostics.get_diagnostics_for_file(sharing->file));
    sharing = nullptr;
    return found;
}

void rest_if_too_large() {
    if (thread_bytes() - bytes_before < usize(64) << 20 || variance_claims) return;
    while (!sharing->is_done || !is_awaited()) usleep(1000);
}

void help(SharedFile* shared) {
    auto file = shared->file;
    auto links = source_file_links.get(file);
    entered_file = file;
    links->deferred_nodes.values()([&](Node* node) -> bool {
        put_off.add(node);
        return true;
    });
    sharing = shared;
    is_helper = true;
    links->type_checked = false;
    renamed_binding_elements_in_types = nullptr;
    for (SharedFile::Task task; (task = shared->take(true)).node;) {
        bytes_before = thread_bytes();
        check_task(task);
        produce_deferred_diagnostics();
        Slice<SharedFile::Task> more{};
        links->deferred_nodes.values()([&](Node* node) -> bool {
            if (!is_claimed(node)) more.push({node, true});
            return true;
        });
        links->deferred_nodes = Collections::OrderedSet<Node*>{};
        shared->mu.lock();
        if (!shared->is_done) {
            shared->had_help = true;
            shared->taken =
                Core::filter(shared->taken, [&](SharedFile::Task other) { return other.node != task.node; });
            shared->tasks.push_all(more);
            shared->task_count = len(shared->tasks);
            shared->found.push_all(diagnostics.get_diagnostics_for_file(file));
            shared->found_globally.push_all(diagnostics.get_global_diagnostics());
            shared->identifier_check_nodes.push_all(links->identifier_check_nodes);
            shared->renamed_binding_elements.push_all(renamed_binding_elements_in_types);
        }
        shared->mu.unlock();
        links->identifier_check_nodes = nullptr, renamed_binding_elements_in_types = nullptr;
    }
    clear(reported_unreachable_nodes.m);
    sharing = nullptr;
    is_helper = false;
}
