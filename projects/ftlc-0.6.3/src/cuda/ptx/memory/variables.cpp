// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

struct SpecialRegisters {
    Module& m;
    Function* fn[4][3] = {};
    UnorderedMap<i64, int> which;

    explicit SpecialRegisters(Module& mod) : m(mod) {
        static constexpr const char* names[] = {"threadIdx", "blockIdx", "blockDim", "gridDim"};
        static constexpr const char* regs[] = {"tid", "ctaid", "ntid", "nctaid"};
        for (usize g = 0; g < m.globals.size(); ++g)
            for (int k = 0; k < 4; ++k)
                if (m.globals[g].name == names[k]) which[i64(g)] = k;
        if (which.empty()) return;
        for (int k = 0; k < 4; ++k)
            for (int a = 0; a < 3; ++a) {
                auto* f = arena().make<Function>();
                f->name = String("%") + regs[k] + "." + "xyz"[a];
                f->ptx = arena().make<String>("ptx:mov.u32 %0, " + f->name + ";")->c_str();
                f->ret_ty = Ty::I32, f->undefined = true, f->attrs = FnAttr::Const;
                fn[k][a] = f;
            }
    }
    bool run(Function& f) {
        if (which.empty()) return false;
        bool any = false;
        for (Inst* i : insts_of(f)) {
            if (i->op != Op::Load) continue;
            auto [g, off] = base_offset(i->ops[0]);
            if (g->op != Op::GlobalAddr) continue;
            auto it = which.find(g->imm);
            if (it == which.end() || (off & 3) || off < 0 || off > 8 || i->ty != Ty::I32) continue;
            i->op = Op::Call, i->mem = Ty::None, i->mem_signed = false, i->tbaa = 0;
            i->ops.clear();
            i->callee = fn[it->second][off / 4];
            touch(i);
            any = true;
        }
        return any;
    }
    void copy_addressed(Function& f) {
        if (which.empty()) return;
        bool addressed[4] = {};
        Vec<Inst*> places;
        auto is_place = [&](const Inst* i) { return i->op == Op::GlobalAddr && which.contains(i->imm); };
        for (Inst* i : insts_of(f)) {
            if (is_place(i)) places.push_back(i);
            if (is_place(base_offset(i).base)) continue;
            for (const Inst* o : i->ops)
                if (const Inst* g = base_offset(o).base; is_place(g)) addressed[which.at(g->imm)] = true;
        }
        Block* entry = f.blocks[0];
        auto leads = [](const Inst* i) {
            return i->is_const() || i->op == Op::FConst || i->op == Op::GlobalAddr || i->op == Op::Alloca
                || i->op == Op::Arg;
        };
        for (int k = 0; k < 4; ++k) {
            if (!addressed[k]) continue;
            Inst* copy = IRBuilder(f).at_index(entry, 0).make(Op::Alloca, ptr_ty);
            set_imm(copy, 12), copy->set_align(4);
            usize at = 0;
            while (leads(entry->insts[at])) ++at;
            IRBuilder ib = IRBuilder(f).at_index(entry, at);
            for (int a = 0; a < 3; ++a) {
                Inst* v = ib.make(Op::Call, Ty::I32);
                v->callee = fn[k][a];
                ib.store(Ty::I32, ib.offset(copy, 4 * a), v);
            }
            for (Inst* i : places)
                if (which.at(i->imm) == k) set_form(i, Op::Copy, {copy});
        }
    }
};

class ArraysInRegisters {
   public:
    explicit ArraysInRegisters(Function& f) : f_(f) {}
    bool run();

   private:
    struct Access {
        Inst* i;
        Inst* index;
        i64 at;
    };
    struct Array {
        i64 count = 0;
        Vec<Access> uses;
        Ty mem = Ty::None;
        bool good = true;
        bool scattered = false;
        i64 words() const { return count * ty_size(mem) / 4; }
    };
    struct Place {
        Inst* base = nullptr;
        Inst* index = nullptr;
        i64 scale = 0, off = 0;
        bool good = true, deep = false;
    };
    using Steps = std::unordered_map<const Inst*, Inst*>;

    Function& f_;
    std::unordered_map<const Inst*, Array> arrays_;
    std::unordered_map<const Inst*, Inst*> value_of_;
    Vec<u32> operand_uses_;

    bool once(const Inst* i) const { return operand_uses_[usize(i->id)] == 1; }
    static bool by_data(const Inst* v, std::unordered_set<const Inst*>& seen);
    static void add_term(Place& p, Inst* v, int depth);
    void note_operand(Inst* i, usize k);
    Inst* stepped(const Array& a, const Access& u) const;
    static i64 cost(const Array& a, const Steps& steps);
    static bool is_large_histogram(const Array& a);
    void choose_element(Inst* array, const Array& a, const Access& u, const Steps& steps);
    Inst* choose_by_bits(IRBuilder& ib, Inst* index, Vec<Inst*> elements) const;
};

bool ArraysInRegisters::by_data(const Inst* v, std::unordered_set<const Inst*>& seen) {
    if (v->is_const() || v->op == Op::Arg || !seen.insert(v).second) return false;
    if (v->op == Op::Load || v->op == Op::Call) return true;
    return any_of(v->ops, [&](const Inst* o) { return by_data(o, seen); });
}

void ArraysInRegisters::add_term(Place& p, Inst* v, int depth) {
    if (depth > 8) p.good = false, p.deep = true;
    else if (v->is_const()) p.off += v->imm;
    else if (v->op == Op::Alloca && !p.base) p.base = v;
    else if (v->op == Op::Add) add_term(p, v->ops[0], depth + 1), add_term(p, v->ops[1], depth + 1);
    else if (p.index) p.good = false;
    else {
        p.scale = 1;
        if (v->op == Op::Shl && v->ops[1]->is_const() && v->ops[1]->imm < 5)
            p.scale = i64{1} << v->ops[1]->imm, v = v->ops[0];
        else if (v->op == Op::Mul && v->ops[1]->is_const()) p.scale = v->ops[1]->imm, v = v->ops[0];
        p.index = v;
    }
}

void ArraysInRegisters::note_operand(Inst* i, usize k) {
    Place p;
    if (i->ops[k]->ty == ptr_ty) add_term(p, i->ops[k], 0);
    if (!p.base) {
        if (p.deep)
            for (auto& [array, a] : arrays_) a.good = false;
        return;
    }
    const auto it = arrays_.find(p.base);
    if (it == arrays_.end()) return;
    Array& a = it->second;
    const bool load = i->op == Op::Load, store = i->op == Op::Store;
    const i64 size = load || store ? ty_size(i->mem) : 0;
    const bool whole = (load && i->ty == i->mem) || (store && k == 0 && i->ops[1]->ty == i->mem);
    if (!whole || !p.good || (size != 4 && size != 8) || (a.mem != Ty::None && a.mem != i->mem) || p.off % size
        || (p.index && p.scale != size)) {
        a.good = false;
        return;
    }
    a.mem = i->mem, a.count = p.base->imm / size;
    if (!p.index && (p.off < 0 || p.off >= a.count * size)) a.good = false;
    std::unordered_set<const Inst*> seen;
    if (p.index && !a.scattered) a.scattered = by_data(p.index, seen);
    a.uses.push_back({i, p.index, p.off / size});
}

Inst* ArraysInRegisters::stepped(const Array& a, const Access& u) const {
    Inst* v = u.i->op == Op::Store && u.index ? u.i->ops[1] : nullptr;
    if (!v || v->block != u.i->block || !once(v)
        || (v->op != Op::Add && v->op != Op::Sub && v->op != Op::FAdd && v->op != Op::FSub))
        return nullptr;
    for (const Access& l : a.uses) {
        if (l.i->op != Op::Load || l.index != u.index || l.at != u.at || l.i->block != v->block || !once(l.i)
            || (v->ops[0] != l.i && v->ops[1] != l.i))
            continue;
        const usize from = v->block->index_of(l.i), to = v->block->index_of(u.i);
        const bool changed = any_of(a.uses, [&](const Access& x) {
            return x.i->op == Op::Store && x.i != u.i && x.i->block == v->block && v->block->index_of(x.i) > from
                && v->block->index_of(x.i) < to;
        });
        return from < to && !changed ? l.i : nullptr;
    }
    return nullptr;
}

i64 ArraysInRegisters::cost(const Array& a, const Steps& steps) {
    i64 all = 0;
    for (const Access& u : a.uses)
        if (u.index) all += steps.contains(u.i) ? a.count / 2 : u.i->op == Op::Load ? a.count + 4 : 2 * a.count;
    return all;
}

Inst* ArraysInRegisters::choose_by_bits(IRBuilder& ib, Inst* index, Vec<Inst*> elements) const {
    const Ty t = index->ty;
    for (i64 bit = 1; elements.size() > 1; bit *= 2) {
        Inst* c = ib.cmp(Op::Ne, ib.make(Op::And, t, {index, ib.constant(t, bit)}), ib.constant(t, 0));
        Vec<Inst*> next;
        for (usize k = 0; k < elements.size(); k += 2)
            next.push_back(k + 1 < elements.size() ? ib.select(c, elements[k + 1], elements[k]) : elements[k]);
        elements = std::move(next);
    }
    return elements[0];
}

void ArraysInRegisters::choose_element(Inst* array, const Array& a, const Access& u, const Steps& steps) {
    Block* b = u.i->block;
    IRBuilder ib = IRBuilder(f_).before(u.i);
    Inst* index = u.index;
    if (index->op == Op::SExt || index->op == Op::ZExt) index = index->ops[0];
    const Ty t = index->ty;
    if (u.at) index = ib.make(Op::Add, t, {index, ib.constant(t, u.at)});
    Vec<Inst*> elements;
    for (i64 k = 0; k < a.count; ++k) {
        Inst* l = ib.load(a.mem, a.mem, ib.offset(array, k * ty_size(a.mem)));
        l->align_log = u.i->align_log, l->tbaa = u.i->tbaa;
        elements.push_back(l);
    }
    if (u.i->op == Op::Load) value_of_[u.i] = choose_by_bits(ib, index, std::move(elements));
    else {
        Inst* value = u.i->ops[1];
        const auto step = steps.find(u.i);
        for (i64 k = 0; k < a.count; ++k) {
            Inst *old = elements[usize(k)], *next = value;
            if (step != steps.end()) {
                auto operand = [&](Inst* o) { return o == step->second ? old : o; };
                next = ib.make(value->op, value->ty, {operand(value->ops[0]), operand(value->ops[1])});
            }
            Inst* s = ib.store(a.mem, ib.offset(array, k * ty_size(a.mem)),
                ib.select(ib.cmp(Op::Eq, index, ib.constant(t, k)), next, old));
            s->align_log = u.i->align_log, s->tbaa = u.i->tbaa;
        }
        if (step != steps.end()) b->erase_inst(value), b->erase_inst(step->second);
    }
    b->erase_at(b->index_of(u.i));
}

bool ArraysInRegisters::is_large_histogram(const Array& a) {
    constexpr i64 most_bins = 8;
    return a.count > most_bins && any_of(a.uses, [](const Access& u) {
        const u32 depth = u.i->block->loop_depth;
        return u.index && u.i->op == Op::Store && depth && u.index->block && u.index->block->loop_depth >= depth;
    });
}

bool ArraysInRegisters::run() {
    for (Inst* i : insts_of(f_))
        if (i->op == Op::Alloca && i->imm >= 8 && i->imm <= 128) arrays_.try_emplace(i);
    if (arrays_.empty()) return false;
    for (Inst* i : insts_of(f_))
        if (i->op != Op::Alloca && i->op != Op::Add)
            for (usize k = 0; k < i->ops.size(); ++k) note_operand(i, k);
    count_operand_uses(f_, operand_uses_);
    number_loops(f_);
    bool any = false;
    constexpr i64 most_words = 32;
    i64 words = 0;
    for (Inst* array : listed_insts_of(f_)) {
        const auto it = array->op == Op::Alloca ? arrays_.find(array) : arrays_.end();
        if (it == arrays_.end()) continue;
        const Array& a = it->second;
        if (!a.good || !a.scattered || a.count < 2 || a.count > 16 || is_large_histogram(a)) continue;
        Steps steps;
        for (const Access& u : a.uses)
            if (Inst* l = stepped(a, u)) steps[u.i] = l, steps[l] = u.i;
        if (cost(a, steps) > (a.count > 12 ? 300 : 1500) || words + a.words() > most_words) continue;
        words += a.words();
        for (const Access& u : a.uses)
            if (u.index && !(u.i->op == Op::Load && steps.contains(u.i))) choose_element(array, a, u, steps);
        any = true;
    }
    if (!value_of_.empty())
        for (Inst* i : insts_of(f_))
            for (usize k = 0; k < i->ops.size(); ++k) {
                Inst* v = i->ops[k];
                for (auto w = value_of_.find(v); w != value_of_.end(); w = value_of_.find(v)) v = w->second;
                if (v != i->ops[k]) set_operand(i, k, v);
            }
    return any;
}

static bool read_parameters_first(Function& f) {
    if (!f.kernel || none_of(f.kernel->params, &KernelParam::by_ref)) return false;
    const Vec<KernelParam>& ps = f.kernel->params;
    const Vec<u8> only_read = read_only_params(f);
    Block* entry = f.blocks[0];
    Vec<Pair<Inst*, i64>> loads;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Load) continue;
        auto [root, at] = base_offset(i->ops[0], false);
        if (root->op != Op::Arg || root->block != entry || !only_read[usize(root->imm)]) continue;
        const KernelParam& p = ps[usize(root->imm)];
        if (p.by_ref && at >= 0 && at + ty_size(i->mem) <= p.size) loads.push_back({i, at});
    }
    auto after_arguments = [&] {
        usize place = 0;
        for (usize k = 0; k < entry->insts.size(); ++k)
            if (entry->insts[k]->op == Op::Arg) place = k + 1;
        return place;
    };
    struct First {
        i64 arg, at;
        Inst* load;
    };
    Vec<First> firsts;
    Replacer rp(f);
    bool any = false;
    for (auto [i, at] : loads) {
        Inst* arg = base_offset(i->ops[0], false).base;
        auto same = find_if(firsts, [&](const First& x) {
            return x.arg == arg->imm && x.at == at && x.load->mem == i->mem && x.load->ty == i->ty
                && x.load->mem_signed == i->mem_signed;
        });
        if (same != firsts.end()) {
            rp.set(i, same->load), kill(i), any = true;
            continue;
        }
        if (i->block != entry) {
            Inst* a = arg;
            usize place = after_arguments();
            if (at) {
                Inst* c = IRBuilder(f).at(entry, place).entry_const(Ty::I64, at);
                place = max(after_arguments(), c->block == entry ? entry->index_of(c) + 1 : 0);
                a = IRBuilder(f).at(entry, place).make(Op::Add, Ty::I64, {arg, c});
                place = entry->index_of(a) + 1;
            }
            i->block->erase_at(i->block->index_of(i));
            i->ops[0] = a;
            entry->insts.insert(entry->insts.begin() + isize(place), i);
            i->block = entry, any = true;
        }
        firsts.push_back({arg->imm, at, i});
    }
    if (any) rp.apply(f, true);
    return any;
}

static bool mark_streamed(Function& f) {
    auto mark = [](const Inst* a) {
        return a->op == Op::Call && a->callee && a->callee->ptx && StringView(a->callee->ptx) == "ptx:mov.b64 %0, %1;";
    };
    Vec<Inst*> marks;
    for (Inst* i : insts_of(f)) {
        if (mark(i)) marks.push_back(i);
        if (i->op == Op::Load || i->op == Op::Store) i->streamed |= mark(base_offset(i->ops[0]).base);
    }
    for (Inst* i : marks) set_form(i, Op::Copy, {i->ops[0]});
    return !marks.empty();
}

static void drop_unchanged_stores(Function& f) {
    auto split = [](const Inst* a, i64& off) {
        for (off = 0; a->op == Op::Add && a->ops[1]->is_const(); a = a->ops[0]) off += a->ops[1]->imm;
        return a;
    };
    for (Block* b : f.blocks) {
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::Store || i->lifetime) continue;
            const Inst* v = i->ops[1];
            if (v->op != Op::Load || v->block != b || v->mem != i->mem || (i->mem == Ty::F32 && v->ty != Ty::F32))
                continue;
            i64 to = 0, from = 0;
            const Inst* base = split(i->ops[0], to);
            if (split(v->ops[0], from) != base || from != to) continue;
            const i64 n = ty_size(i->mem);
            bool same = true;
            usize j = k;
            while (same && b->insts[--j] != v) {
                const Inst* o = b->insts[j];
                if (o->op == Op::Store) {
                    i64 at = 0;
                    same = split(o->ops[0], at) == base && (at + i64(ty_size(o->mem)) <= to || to + n <= at);
                } else {
                    same = o->op != Op::Call && !has_side_effects(o->op);
                }
                if (k - j > 256) same = false;
            }
            if (same) b->erase_at(k--);
        }
    }
}

class OverwrittenStores {
   public:
    OverwrittenStores(const Module& m, Function& f) : f_(f), alias_(m, f, true) {}
    bool drop() {
        Vec<Inst*> dead;
        for (const Block* b : f_.blocks) {
            if (b->rpo < 0) continue;
            for (usize k = 0; k < b->insts.size(); ++k)
                if (is_overwritten(b, k)) dead.push_back(b->insts[k]);
        }
        for (Inst* s : dead) s->block->erase_inst(s);
        return !dead.empty();
    }

   private:
    static constexpr usize most_steps = 600, most_blocks = 24;
    Function& f_;
    const AliasInfo alias_;
    const Inst *store_ = nullptr, *base_ = nullptr;
    i64 from_ = 0, to_ = 0;
    Vec<const Block*> seen_;
    usize steps_ = 0;
    bool over_ = false;

    bool is_overwritten(const Block* b, usize k) {
        store_ = b->insts[k];
        if (store_->op != Op::Store || store_->lifetime || store_->mem != store_->ops[1]->ty) return false;
        const auto [base, off] = base_offset(store_->ops[0]);
        base_ = base, from_ = off, to_ = off + i64(ty_size(store_->mem));
        seen_.clear(), steps_ = 0, over_ = false;
        return written_from(b, k + 1) && over_;
    }
    bool written_from(const Block* b, usize k) {
        for (; k < b->insts.size(); ++k) {
            const Inst* i = b->insts[k];
            if (++steps_ > most_steps || i == base_) return false;
            if (is_terminator(i->op)) break;
            const bool access = (i->op == Op::Load || i->op == Op::Store) && !i->lifetime;
            if (!access) {
                if (i->op == Op::Load || i->op == Op::Store || i->op == Op::MemCopy || writes(i)) return false;
                continue;
            }
            const auto [base, off] = base_offset(i->ops[0]);
            const i64 end = off + i64(ty_size(i->mem));
            if (i->op == Op::Store) {
                if (base == base_ && off <= from_ && end >= to_) return over_ = true;
            } else if (base == base_ ? off < to_ && from_ < end : !alias_.disjoint(store_->ops[0], i->ops[0])) {
                return false;
            }
        }
        if (b->succs.empty()) return false;
        for (const Block* s : b->succs) {
            if (std::ranges::contains(seen_, s)) continue;
            seen_.push_back(s);
            if (seen_.size() > most_blocks || !written_from(s, 0)) return false;
        }
        return true;
    }
};

static bool drop_overwritten(const Module& m, Function& f) { return OverwrittenStores(m, f).drop(); }

class UnreadMemory {
   public:
    UnreadMemory(const Module& m, Function& f)
        : m_(m), f_(f), object_(usize(f.next_id), nullptr), open_(usize(f.next_id), 0), live_(usize(f.next_id), 0) {}
    bool drop() {
        find_objects();
        if (locals_.empty()) return false;
        follow_addresses();
        if (std::ranges::all_of(locals_, [&](const Inst* o) { return open_[o->id]; })) return false;
        find_live();
        if (stores_.empty()) return false;
        for (const auto& [o, all] : stores_)
            for (Inst* s : all) s->block->erase_inst(s);
        eliminate_dead_code(f_);
        return true;
    }

   private:
    const Module& m_;
    Function& f_;
    Vec<Inst*> object_;
    Vec<u8> open_;
    Vec<u8> live_;
    Vec<Inst*> locals_, work_;
    UnorderedMap<const Inst*, Vec<Inst*>> stores_;

    void find_objects() {
        const bool calls = any_inst(f_, [](const Inst* i) {
            return i->op == Op::Call && !(i->callee && i->callee->ptx);
        });
        UnorderedMap<i64, Inst*> shared;
        for (Inst* i : insts_of(f_)) {
            if (i->op == Op::Alloca) object_[i->id] = i, locals_.push_back(i);
            if (i->op != Op::GlobalAddr || !f_.kernel || calls || i->imm < 0) continue;
            if (m_.globals[usize(i->imm)].space != Cuda::Space::Shared) continue;
            const auto [p, fresh] = shared.try_emplace(i->imm, i);
            if (fresh) locals_.push_back(i);
            object_[i->id] = p->second;
        }
    }

    static bool passes_address(const Inst* i, usize operand) {
        return i->op == Op::Add || (i->op == Op::Sub && operand != 1) || i->op == Op::Copy || i->op == Op::Phi
            || i->op == Op::Select;
    }
    static bool walks(const Inst* i) { return passes_address(i, 0); }
    void follow_addresses() {
        for (bool more = true; exchange(more, false);)
            for (const Inst* i : insts_of(f_)) more |= follow(i);
        for (const Inst* i : insts_of(f_)) {
            Inst* o = object_[i->id];
            if ((i->op != Op::Phi && i->op != Op::Select) || !o) continue;
            for (usize k = i->op == Op::Select; k < i->ops.size(); ++k)
                if (object_[i->ops[k]->id] != o) open_[o->id] = 1;
        }
    }
    bool follow(const Inst* i) {
        bool more = false;
        Inst*& made = object_[i->id];
        for (usize k = 0; k < i->ops.size(); ++k) {
            Inst* o = object_[i->ops[k]->id];
            if (!o || (k == 0 && (i->op == Op::Load || i->op == Op::Store))) continue;
            if (passes_address(i, k) && (!made || made == o)) {
                if (!made) made = o, more = true;
                continue;
            }
            if (!exchange(open_[o->id], 1)) more = true;
            if (walks(i) && made && !exchange(open_[made->id], 1)) more = true;
        }
        return more;
    }

    Inst* closed_object(const Inst* access) const {
        Inst* o = object_[access->ops[0]->id];
        return o && !open_[o->id] ? o : nullptr;
    }
    void keep(Inst* i) {
        if (!exchange(live_[i->id], 1)) work_.push_back(i);
    }
    void find_live() {
        for (Inst* i : insts_of(f_)) {
            if (!has_side_effects(i->op)) continue;
            if (Inst* o = i->op == Op::Store ? closed_object(i) : nullptr) stores_[o].push_back(i);
            else if (!pure_call(i)) keep(i);
        }
        if (stores_.empty()) return;
        while (!work_.empty()) {
            const Inst* i = take_back(work_);
            for (Inst* o : i->ops) keep(o);
            if (i->op != Op::Load) continue;
            const auto read = stores_.find(closed_object(i));
            if (read == stores_.end()) continue;
            for (Inst* s : read->second) keep(s);
            stores_.erase(read);
        }
    }
};

static bool drop_unread_memory(const Module& m, Function& f) { return UnreadMemory(m, f).drop(); }

}
