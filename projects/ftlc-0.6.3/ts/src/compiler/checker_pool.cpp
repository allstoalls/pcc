// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Compiler {
CheckerAssociationPolicy get_checker_association_policy(int total_weight, int declaration_weight, int checker_count) {
    if (should_prioritize_source_files(total_weight, declaration_weight, checker_count)) {
        return CheckerAssociationPolicy{.prioritize_source_files = true,
                                        .source_file_weight_multiplier = 1,
                                        .balance_penalty_multiplier = checker_association_prioritized_source_penalty};
    }
    if (checker_count > 1) {
        return CheckerAssociationPolicy{
            .source_file_weight_multiplier = checker_association_source_file_weight_multiplier,
            .balance_penalty_multiplier = checker_association_balance_penalty_multiplier};
    }
    return CheckerAssociationPolicy{.source_file_weight_multiplier = 1, .balance_penalty_multiplier = 1};
}

Slice<int> get_checker_associations_in_order(Slice<int> file_weights, Slice<Slice<int>> adjacent_files,
                                             Slice<int> file_order, int checker_count, int penalty_multiplier) {
    if (len(file_weights) == 0) return nullptr;
    int total_weight = 0;
    int max_file_weight = 0;
    int edge_count = 0;
    for (auto [i, weight] : enumerate(file_weights)) {
        total_weight += weight;
        max_file_weight = max<int>(max_file_weight, weight);
        edge_count += len(adjacent_files[i]);
    }
    auto associations = make_slice<int>(len(file_weights));
    for (int i = 0; i < len(associations); ++i) associations[i] = -1;
    auto checker_weights = make_slice<int>(checker_count);
    auto average_checker_weight = (total_weight + checker_count - 1) / checker_count;
    auto max_checker_weight = max<int>(max_file_weight, average_checker_weight + average_checker_weight / 100);
    auto total_weight_float = double(total_weight);
    auto alpha = double(penalty_multiplier) * double(edge_count / 2) * Math::sqrt(double(checker_count))
        / (total_weight_float * Math::sqrt(total_weight_float));
    auto neighbor_counts = make_slice<int>(checker_count);
    for (int position = 0; position < len(file_weights); ++position) {
        auto file_index = position;
        if (file_order != nullptr) file_index = file_order[position];
        clear(neighbor_counts);
        for (auto adjacent_file : adjacent_files[file_index])
            if (auto checker_index = associations[adjacent_file]; checker_index >= 0) neighbor_counts[checker_index]++;
        int best_checker = -1;
        auto best_score = Math::inf(-1);
        for (auto [checker_index, checker_weight] : enumerate(checker_weights)) {
            if (checker_weight + file_weights[file_index] > max_checker_weight) continue;
            auto old_weight = double(checker_weight);
            auto new_weight = double(checker_weight + file_weights[file_index]);
            auto new_penalty = double(new_weight * Math::sqrt(new_weight));
            auto old_penalty = double(old_weight * Math::sqrt(old_weight));
            auto penalty = double(alpha * (new_penalty - old_penalty));
            auto score = double(neighbor_counts[checker_index]) - penalty;
            if (score > best_score
                || score == best_score && (best_checker < 0 || checker_weight < checker_weights[best_checker])) {
                best_checker = checker_index;
                best_score = score;
            }
        }
        if (best_checker < 0) {
            best_checker = 0;
            for (auto [checker_index, checker_weight] : enumerate(checker_weights.from(1)))
                if (checker_weight < checker_weights[best_checker]) best_checker = checker_index + 1;
        }
        associations[file_index] = best_checker;
        checker_weights[best_checker] += file_weights[file_index];
    }
    return associations;
}

Slice<int> get_checker_association_order(Slice<int> file_weights, Slice<bool> is_declaration_file,
                                         bool prioritize_source_files) {
    if (!prioritize_source_files) return nullptr;
    auto file_order = make_slice<int>(len(file_weights));
    for (int i = 0; i < len(file_order); ++i) file_order[i] = i;
    Sort::slice(file_order, [&](int i, int j) -> bool {
        auto left = file_order[i];
        auto right = file_order[j];
        if (is_declaration_file[left] != is_declaration_file[right]) return !is_declaration_file[left];
        if (file_weights[left] != file_weights[right]) return file_weights[left] > file_weights[right];
        return left < right;
    });
    return file_order;
}

int get_checker_association_base_weight(int node_count, int text_length) {
    return max<int>(node_count + text_length / checker_association_text_weight_divisor, 1);
}

bool should_prioritize_source_files(int total_weight, int declaration_weight, int checker_count) {
    return declaration_weight * checker_count * 2 <= total_weight;
}

Slice<int> get_checker_association_weights(Slice<int> base_weights, Slice<int> import_counts) {
    int total_base_weight = 0;
    int total_imports = 0;
    for (auto [i, base_weight] : enumerate(base_weights)) {
        total_base_weight += base_weight;
        total_imports += import_counts[i];
    }
    int import_weight = total_imports > 0 ? max<int>(total_base_weight / total_imports, 1) : 0;
    auto file_weights = make_slice<int>(len(base_weights));
    for (auto [i, base_weight] : enumerate(base_weights))
        file_weights[i] = base_weight + import_counts[i] * import_weight;
    return file_weights;
}

static bool is_checked(Program* program, SourceFile* f) {
    return !program->skip_type_checking(f) && !program->is_source_file_default_library(f->path_key());
}

static int checked_nodes(Program* program) {
    int nodes = 0;
    for (auto file : program->files)
        if (is_checked(program, file) || file->is_known && !file->known_declarations) nodes += file->node_count;
    return nodes;
}

static int default_checker_count(Program* program) {
    int threads = thread_count(), to_check = 0;
    for (auto file : program->files) to_check += is_checked(program, file);
    if (to_check < 2) return 1;
    if (threads < 6) return min<int>(threads, 4);
    int nodes = checked_nodes(program), wanted = min<int>(max<int>(nodes / 15000, nodes / 7500 - 8), 32);
    int count = min<int>(threads, max<int>(4, wanted));
    double files = double(arena_bytes());
    if (files > 2e8) count = max<int>(min<double>(count, (memory_limit() / 2 - files) / (files / 10)), 4);
    return count;
}

static double thread_seconds() {
#if defined(__wasm__)
    return 0;
#else
    timespec t;
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t);
    return double(t.tv_sec) + double(t.tv_nsec) / 1e9;
#endif
}

static double seconds() {
    timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return double(t.tv_sec) + double(t.tv_nsec) / 1e9;
}

struct FileQueues {
    CheckerPool* pool{};
    Slice<SourceFile*> files;
    bool shared{};
    Slice<int> nodes{};
    struct alignas(64) Queue {
        Sync_::Mutex mu{};
        Slice<int> left{};
        Slice<int> checked{};
        double time = 0, nodes = 0;
        std::atomic<Checker::SharedFile*> open{nullptr};
    };
    Queue* queues{};
    int count{};
    Slice<Slice<int>> imports{}, importers{};
    Sync_::Once imports_once{};
    Slice<double> began{}, took{};
    Slice<Slice<int>> done{};
    Slice<Slice<double>> longest{};
    Slice<int> doing{};
    std::atomic<int> unfinished{0}, undeclared{0};
    Sync_::Mutex mu{};
    void add_imports() {
        int n = len(files);
        imports = make_slice<Slice<int>>(n), importers = make_slice<Slice<int>>(n);
        repeats = make_slice<double>(n), needs = make_slice<double>(n), is_own = make_slice<bool>(n);
        auto index = make_map<SourceFile*, int>(n);
        for (auto [i, file] : enumerate(files)) index.set(file, i);
        for (auto [i, file] : enumerate(files))
            for (auto [_, resolved] : pool->program->result_of(file->path_key()).resolutions_in_file)
                if (resolved && Module::ResolvedModule::is_resolved(resolved))
                    if (auto [j, ok] = index.find(pool->program->get_source_file_for_resolved_module(resolved)); ok)
                        imports[i].push(j), importers[j].push(i);
    }
    Slice<double> repeats{}, needs{};
    Slice<bool> is_own{};
    static Slice<double> cleared(Slice<double> times) {
        std::fill(times.begin(), times.end(), 0);
        return times;
    }
    static void raise(Slice<double> times, Slice<Slice<int>> along, int i, double time) {
        if (times[i] >= time) return;
        times[i] = time;
        for (int j : along[i]) raise(times, along, j, time);
    }
    template <class F>
    static void raise_all(Slice<double> times, Slice<Slice<int>> along, Slice<int> from, const F& time_of) {
        Slices::sort_func(from, [&](int a, int b) { return Cmp::compare(time_of(b), time_of(a)); });
        for (int i : from) raise(times, along, i, time_of(i));
    }
    bool is_own_work(int i, double time) {
        if (is_own[i]) return true;
        raise(cleared(needs), importers, i, 1);
        int quick = 0, slow = 0;
        for (int j = 0; j < len(files); ++j)
            if (j != i && needs[j] && took[j] && began[j] < began[i] + time) (took[j] < time / 4 ? quick : slow)++;
        return is_own[i] = quick > 3 && quick > slow * 3;
    }
    void finished(int me, int i) {
        auto& mine = queues[me];
        mine.mu.lock();
        mine.checked.push(i);
        if (shared && nodes[i]) {
            took[i] = seconds() - began[i], mine.time += took[i], mine.nodes += nodes[i];
            done[me].push(i);
        }
        mine.mu.unlock();
        if (nodes[i]) unfinished--;
    }
    double all_time() {
        double sum = 1e-6;
        for (int c = 0; c < count; ++c) sum += queues[c].time;
        return sum;
    }
    double time_per_node() {
        double sum = 1;
        for (int c = 0; c < count; ++c) sum += queues[c].nodes;
        return all_time() / sum;
    }
    void take(int me, int from, double theirs) {
        double now = seconds(), mine = 0, repeated = 0, per_node = time_per_node(), per_checker = all_time() / count;
        auto& mine_for = longest[me];
        if (!mine_for.n) mine_for = make_slice<double>(len(files));
        raise_all(mine_for, imports, done[me], [&](int i) { return took[i]; });
        done[me] = nullptr;
        auto time_of = [&](int i) { return took[i] ? took[i] : began[i] ? now - began[i] : 0; };
        Slice<int> not_mine{};
        for (int i = 0; i < len(files); ++i)
            if (double time = time_of(i); time > theirs * .3 && len(importers[i]) && mine_for[i] < time / 2
                && !(time > per_checker / 10 && is_own_work(i, time)))
                not_mine.push(i);
        raise_all(cleared(repeats), importers, not_mine,
                  time_of);
        Slice<int> rest{}, taken{};
        auto& other = queues[from];
        other.mu.lock();
        for (int i : other.left) {
            double time = nodes[i] * per_node, more = max(repeated, repeats[i]);
            if (nodes[i] && mine + time * 1.2 + more < theirs)
                taken.push(i), mine += time, theirs -= time, repeated = more;
            else rest.push(i);
        }
        other.left = rest;
        other.mu.unlock();
        queues[me].mu.lock();
        queues[me].left.push_all(taken);
        queues[me].mu.unlock();
        for (int i : taken) pool->file_associations.set(files[i], pool->checkers[me]);
    }
    double still_to_do(int i) {
        if (i < 0) return 0;
        double so_far = seconds() - began[i];
        return max(nodes[i] * time_per_node() - so_far, so_far / 4);
    }
    int pop(int me) {
        auto& mine = queues[me];
        mine.mu.lock();
        int i = len(mine.left) ? mine.left[--mine.left.n] : -1;
        mine.mu.unlock();
        return i;
    }
    int take_from_others(int me) {
        imports_once.run([&] { add_imports(); });
        mu.lock();
        Defer d_([&] { mu.unlock(); });
        auto tried = make_slice<bool>(count);
        for (;;) {
            int most = 0, from = -1;
            for (int c = 0; c < count; ++c) {
                int sum = 0;
                queues[c].mu.lock();
                for (int i : queues[c].left) sum += nodes[i];
                queues[c].mu.unlock();
                if (!tried[c] && sum > most) most = sum, from = c;
            }
            if (from < 0) return -1;
            tried[from] = true;
            take(me, from, most * time_per_node() + still_to_do(doing[from]));
            if (int i = pop(me); i >= 0) return i;
        }
    }
    int next(int me) {
        doing[me] = -1;
        int i = pop(me);
        if (i < 0 && shared) i = take_from_others(me);
        if (i >= 0 && shared && nodes[i]) began[i] = seconds(), doing[me] = i;
        return i;
    }
    static constexpr int few_nodes = 8000;
    Slice<Diagnostic*> check(int me, int i, Checker::SharedFile*& helped) {
        auto c = pool->checkers[me];
        if (pool->program->skip_type_checking(files[i])) return nullptr;
        if (!shared || nodes[i] < few_nodes) return c->get_diagnostics(files[i]);
        auto file = c->sharing = create<Checker::SharedFile>();
        file->file = files[i];
        queues[me].open = file;
        c->get_diagnostics(files[i]);
        auto found = c->finish_shared();
        queues[me].open = nullptr;
        if (len(file->found_globally)) {
            mu.lock();
            pool->found_by_helpers.push_all(file->found_globally);
            mu.unlock();
        }
        if (file->had_help || file->left_out) helped = file;
        return found;
    }
    Checker::SharedFile* with_tasks(int me) {
        Checker::SharedFile* best = nullptr;
        int most = 0;
        for (int c = 0; c < count; ++c)
            if (auto file = queues[c].open.load())
                if (int tasks = file->task_count) {
                    if (pool->checkers[me]->entered_file == file->file) return file;
                    if (tasks > most) most = tasks, best = file;
                }
        return best;
    }
    int next_checked(int me) {
        int from = me, most = 0, i = -1;
        for (int c = 0; shared && !len(queues[me].checked) && c < count; ++c)
            if (int n = len(queues[c].checked); n > most) most = n, from = c;
        auto& queue = queues[from];
        queue.mu.lock();
        if (auto& of = queue.checked; len(of)) {
            i = of[from == me ? 0 : len(of) - 1];
            of = from == me ? of.from(1) : of.to(len(of) - 1);
        }
        queue.mu.unlock();
        if (i >= 0 && from != me) pool->file_associations.set(files[i], pool->checkers[me]);
        return i;
    }
};

struct CheckerPool {
    Program* program{};
    Sync_::Once create_checkers_once{};
    Slice<Checker::Checker*> checkers{};
    Slice<Checker::Checker*> spare{};
    HashMap<SourceFile*, Checker::Checker*> file_associations{};
    bool big = false;
    double busiest = 0;
    Slice<Slice<Diagnostic*>>
        after_checking{};
    Slice<Diagnostic*> found_by_helpers{}, found_again{};
    void create_checkers() {
        create_checkers_once.run([&]() {
            auto checker_count = len(checkers);
            big = checker_count > 1 && checked_nodes(program) > 20000;
            auto wg = new_work_group(work_group_concurrency(program->single_threaded()));
            for (int i = 0; i < checker_count; ++i) {
                wg->queue(own([=, this]() mutable {
                    checkers[i] = Checker::new_checker(program);
                    if (i < 64) checkers[i]->flow_bit = u64(1) << i;
                }));
            }
            wg->run_and_wait();
            auto associations = make_slice<int>(len(program->files));
            if (big) {
                i64 all = checked_nodes(program) + 1, before = 0;
                for (auto [i, file] : enumerate(program->files)) {
                    int nodes = is_checked(program, file) ? file->node_count : 0;
                    associations[i] = int((before + nodes / 2) * checker_count / all);
                    before += nodes;
                }
            } else if (checker_count > 1) {
                auto base_weights = make_slice<int>(len(program->files));
                auto import_counts = make_slice<int>(len(program->files));
                auto is_declaration_file = make_slice<bool>(len(program->files));
                int total_base_weight = 0;
                int declaration_base_weight = 0;
                for (auto [i, file] : enumerate(program->files)) {
                    auto base_weight = get_checker_association_base_weight(
                        file->node_count + (file->parse_options().lazy ? len(file->text()) / 16 : 0),
                        len(file->text()));
                    total_base_weight += base_weight;
                    if (file->is_declaration_file) declaration_base_weight += base_weight;
                    base_weights[i] = base_weight;
                    import_counts[i] = len(file->imports());
                    is_declaration_file[i] = file->is_declaration_file;
                }
                auto policy = get_checker_association_policy(total_base_weight, declaration_base_weight, checker_count);
                if (policy.source_file_weight_multiplier != 1) {
                    for (auto [i, declaration] : enumerate(is_declaration_file))
                        if (!declaration) base_weights[i] *= policy.source_file_weight_multiplier;
                }
                auto file_weights = get_checker_association_weights(base_weights, import_counts);
                auto adjacent_files = get_import_adjacency();
                auto file_order =
                    get_checker_association_order(file_weights, is_declaration_file, policy.prioritize_source_files);
                associations = get_checker_associations_in_order(file_weights, adjacent_files, file_order,
                                                                 checker_count, policy.balance_penalty_multiplier);
            }
            file_associations = make_map<SourceFile*, Checker::Checker*>(len(program->files));
            for (auto [i, file] : enumerate(program->files)) file_associations.set(file, checkers[associations[i]]);
        });
    }

    Slice<Slice<int>> get_import_adjacency() {
        auto file_indices = make_map<SourceFile*, int>(len(program->files));
        for (auto [i, file] : enumerate(program->files)) file_indices.set(file, i);
        auto adjacent_files = make_slice<Slice<int>>(len(program->files));
        for (auto [file_index, file] : enumerate(program->files)) {
            for (auto [_, resolved] : program->result_of(file->path_key()).resolutions_in_file) {
                if (!resolved || !Module::ResolvedModule::is_resolved(resolved)) continue;
                auto imported_file = program->get_source_file_for_resolved_module(resolved);
                auto [imported_index, ok] = file_indices.find(imported_file);
                if (!ok || imported_index == file_index) continue;
                adjacent_files[file_index].push(imported_index);
                adjacent_files[imported_index].push(file_index);
            }
        }
        return adjacent_files;
    }

    void for_each_checker_parallel(Func<void(int, Checker::Checker*)> cb) {
        create_checkers();
        auto wg = new_work_group(work_group_concurrency(program->single_threaded()));
        for (auto [idx, checker] : enumerate(checkers)) wg->queue(own([=]() mutable { cb(idx, checker); }));
        wg->run_and_wait();
    }

    Slice<Diagnostic*> get_global_diagnostics() {
        create_checkers();
        auto global_diagnostics = make_slice<Slice<Diagnostic*>>(len(checkers));
        for_each_checker_parallel([&](int idx, Checker::Checker* checker_) {
            global_diagnostics[idx] = after_checking.n ? after_checking[idx] : checker_->get_global_diagnostics();
        });
        global_diagnostics.push(found_by_helpers);
        global_diagnostics.push(found_again);
        return sort_and_deduplicate_diagnostics(Slices::concat(global_diagnostics));
    }

    Slice<Diagnostic*> check_again(SourceFile* file) {
        static Sync_::Mutex mu;
        Checker::Checker* c{};
        mu.lock();
        if (len(spare)) c = spare[--spare.n];
        mu.unlock();
        if (!c) {
            c = Checker::new_checker(program);
            c->is_alone = true;
        }
        auto found = c->get_diagnostics(file);
        mu.lock();
        found_again.push_all(c->get_global_diagnostics());
        spare.push(c);
        mu.unlock();
        return found;
    }

    void for_each_checker_group_do(Slice<SourceFile*> files, bool single_threaded,
                                   Func<void(int, Slice<Diagnostic*>, Checker::SharedFile*)> on_checked,
                                   Func<bool(SourceFile*)> and_then) {
        program->bind_source_files();
        create_checkers();
        auto checker_count = len(checkers);
        after_checking = make_slice<Slice<Diagnostic*>>(checker_count);
        auto& queues = *build<FileQueues>([&](FileQueues& o_) {
            o_.pool = this, o_.files = files;
            o_.shared = big && !program->options()->checkers && !single_threaded;
        });
        queues.queues = new FileQueues::Queue[usize(checker_count)], queues.count = checker_count;
        queues.nodes = make_slice<int>(len(files));
        for (int i = len(files) - 1; i >= 0; --i) {
            queues.nodes[i] = is_checked(program, files[i]) ? files[i]->node_count : 0;
            queues.queues[Slices::index(checkers, file_associations[files[i]])].left.push(i);
        }
        queues.began = make_slice<double>(len(files)), queues.took = make_slice<double>(len(files));
        queues.done = make_slice<Slice<int>>(checker_count), queues.longest = make_slice<Slice<double>>(checker_count);
        queues.doing = make_slice<int>(checker_count);
        for (int& i : queues.doing) i = -1;
        for (int count : queues.nodes) queues.unfinished += count > 0;
        queues.undeclared = len(files);
        bool is_last_use = program->options()->no_emit == TSTrue && !program->find_more_to_check;
        auto caller = pthread_self();
        auto q = &queues;
        auto wg = new_work_group(work_group_concurrency(single_threaded));
        for (int checker_idx = 0; checker_idx < checker_count; ++checker_idx) {
            wg->queue(own([=, this]() mutable {
                auto start = thread_seconds();
                static Sync_::Mutex mu;
                Defer at_end([&] {
                    mu.lock();
                    busiest = max<double>(busiest, thread_seconds() - start);
                    mu.unlock();
                });
                auto c = checkers[checker_idx];
                for (int i; (i = q->next(checker_idx)) >= 0;) {
                    Checker::SharedFile* helped{};
                    auto found = q->check(checker_idx, i, helped);
                    on_checked(i, found, helped);
                    q->finished(checker_idx, i);
                }
                after_checking[checker_idx] = c->get_global_diagnostics();
                if (!q->shared) {
                    for (int i; and_then != nullptr && (i = q->next_checked(checker_idx)) >= 0;)
                        if (!and_then(files[i])) return;
                    return;
                }
                bool may_help = !is_last_use || !pthread_equal(pthread_self(), caller);
                if (is_last_use && may_help) do_not_wait();
                auto help_with_file = [&] {
                    auto file = may_help ? q->with_tasks(checker_idx) : nullptr;
                    if (!file) return false;
                    Checker::SharedFile::idle--;
                    c->help(file);
                    Checker::SharedFile::idle++;
                    return true;
                };
                auto look_at_declarations = [&] {
                    int i = and_then != nullptr ? q->next_checked(checker_idx) : -1;
                    if (i < 0) return false;
                    if (!and_then(files[i])) q->undeclared = 0;
                    --q->undeclared;
                    return true;
                };
                Checker::SharedFile::idle++;
                while (q->unfinished
                       || and_then != nullptr && q->undeclared > 0)
                    if (!(checker_idx % 2 ? help_with_file() || look_at_declarations()
                                          : look_at_declarations() || help_with_file()))
                        if (!wg->run_next()) usleep(20);
                Checker::SharedFile::idle--;
            }));
        }
        wg->run_and_wait();
    }
};

CheckerPool* new_checker_pool(Program* program) {
    int count = default_checker_count(program);
    if (program->single_threaded()) count = 1;
    else if (auto c = program->options()->checkers; c) count = *c;
    count = max<int>(min<int>(count, len(program->files), 256), 1);
    many_checkers = count > 1;
    return create(CheckerPool{.program = program, .checkers = make_slice<Checker::Checker*>(count)});
}

}
