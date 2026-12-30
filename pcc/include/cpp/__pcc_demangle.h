// The names of the Itanium C++ ABI, section 5.1, as C++ writes them.
//
// A name is read into a tree of nodes. The tree is printed in two halves, because a declarator
// surrounds what it declares: `int (*)[3]` is a pointer whose element type is an array.
// A name that uses a rare form, such as a floating literal, is not demangled: its status is -2,
// like that of a string that is no name at all.
#ifndef _PCC_CXX_DEMANGLE
#define _PCC_CXX_DEMANGLE

#pragma GCC system_header

#include <cstddef>
#include <cstdlib>
#include <cstring>

namespace __pcc_demangle {

typedef decltype(sizeof(0)) __size;

enum __kind {
    __text,          // text
    __nested,        // a::b
    __instance,      // a<items>
    __arguments,     // The items of a template argument list.
    __argument_pack, // The items of a pack, as an argument.
    __pack,          // The items of a pack, one for each step of an expansion.
    __expansion,     // a, for each element of the packs in it.
    __forward,       // The template argument with the number `count`, which follows later.
    __qualified,     // a const
    __suffixed,      // a text, such as `a complex`
    __pointer,       // a*, a& or a&&: `flags` has the number of `&`.
    __array,         // a[text] or a[b]
    __member,        // a b::*
    __function,      // a(items), a type
    __encoding,      // a b(items), a declaration
    __structor,      // The constructor or destructor of a.
    __conversion,    // operator a
    __prefixed,      // text a
    __tagged,        // a[abi:text]
    __closure,       // 'lambda'(items)
    __construction,  // construction vtable for a-in-b
    __number,        // The literal `text` of the type a, which has the suffix or the name `suffix`.
    __unary,         // text a
    __postfix,       // a text
    __binary,        // a text b
    __conditional,   // a ? b : c
    __call,          // a(items)
    __braced,        // a{items}
    __cast,          // text<a>(b)
    __enclosed       // text (a)
};

enum { __q_const = 1, __q_volatile = 2, __q_restrict = 4, __q_lvalue = 8, __q_rvalue = 16, __q_noexcept = 32 };

struct __node {
    __kind kind;
    int flags;
    unsigned depth;
    const char *text;
    __size size;
    const __node *a, *b, *c;
    const __node **items;
    __size count;
};

// The nodes and the lists stay until the end.
struct __arena {
    struct __chunk { __chunk *next; };
    __chunk *blocks = nullptr;
    char *free = nullptr;
    __size left = 0;
    bool failed = false;

    __arena() {}
    __arena(const __arena &) = delete;
    ~__arena() {
        while (blocks != nullptr) {
            __chunk *next = blocks->next;
            std::free(blocks);
            blocks = next;
        }
    }
    void *take(__size bytes) {
        bytes = (bytes + 15) & ~(__size)15;
        if (bytes > left) {
            __size room = bytes > 4000 ? bytes : 4000;
            char *block = (char *)std::malloc(room + 16);
            if (block == nullptr) {
                failed = true;
                return nullptr;
            }
            ((__chunk *)block)->next = blocks;
            blocks = (__chunk *)block;
            free = block + 16;
            left = room;
        }
        char *result = free;
        free += bytes;
        left -= bytes;
        return result;
    }
};

struct __list {
    const __node **items = nullptr;
    __size count = 0, room = 0;

    bool add(__arena &arena, const __node *node) {
        if (count == room) {
            __size more = room == 0 ? 8 : room * 2;
            const __node **moved = (const __node **)arena.take(more * sizeof(const __node *));
            if (moved == nullptr) return false;
            for (__size i = 0; i < count; ++i) moved[i] = items[i];
            items = moved;
            room = more;
        }
        items[count++] = node;
        return true;
    }
};

struct __operator { char code[3]; char shape; const char *text; };

// The shape: u unary, b binary, p a prefix or a postfix, n no operator of an expression here.
inline const __operator *__find_operator(char first, char second) {
    static const __operator table[] = {
        {"aN", 'b', "&="}, {"aS", 'b', "="}, {"aa", 'b', "&&"}, {"ad", 'u', "&"}, {"an", 'b', "&"},
        {"aw", 'u', "co_await"}, {"cl", 'n', "()"}, {"cm", 'b', ","}, {"co", 'u', "~"}, {"dV", 'b', "/="},
        {"da", 'n', "delete[]"}, {"de", 'u', "*"}, {"dl", 'n', "delete"}, {"ds", 'b', ".*"}, {"dv", 'b', "/"}, {"eO", 'b', "^="},
        {"eo", 'b', "^"}, {"eq", 'b', "=="}, {"ge", 'b', ">="}, {"gt", 'b', ">"}, {"ix", 'n', "[]"},
        {"lS", 'b', "<<="}, {"le", 'b', "<="}, {"ls", 'b', "<<"}, {"lt", 'b', "<"}, {"mI", 'b', "-="},
        {"mL", 'b', "*="}, {"mi", 'b', "-"}, {"ml", 'b', "*"}, {"mm", 'p', "--"}, {"na", 'n', "new[]"},
        {"ne", 'b', "!="}, {"ng", 'u', "-"}, {"nt", 'u', "!"}, {"nw", 'n', "new"}, {"oR", 'b', "|="},
        {"oo", 'b', "||"}, {"or", 'b', "|"}, {"pL", 'b', "+="}, {"pl", 'b', "+"}, {"pm", 'b', "->*"},
        {"pp", 'p', "++"}, {"ps", 'u', "+"}, {"pt", 'n', "->"}, {"qu", 'n', "?"}, {"rM", 'b', "%="},
        {"rS", 'b', ">>="}, {"rm", 'b', "%"}, {"rs", 'b', ">>"}, {"ss", 'b', "<=>"},
    };
    for (const __operator &candidate : table)
        if (candidate.code[0] == first && candidate.code[1] == second) return &candidate;
    return nullptr;
}

struct __reader {
    // What the name of a function says about its type.
    struct __state {
        bool untyped = false;    // It is a constructor, a destructor or a conversion, which has no result type.
        bool arguments = false;  // It ends with template arguments.
        int flags = 0;           // The qualifiers of the object.
    };

    const char *first, *last;
    __arena arena;
    __list substitutions, parameters, forwards;
    int nesting = 0;
    bool forward_allowed = false, arguments_allowed = true, in_closure = false;

    __reader(const char *begin, const char *end) : first(begin), last(end) {}

    char peek(__size ahead = 0) const { return (__size)(last - first) > ahead ? first[ahead] : '\0'; }
    bool accept(char c) {
        if (peek() != c || first == last) return false;
        ++first;
        return true;
    }
    bool accept(const char *text) {
        if (peek() != text[0] || peek(1) != text[1]) return false;
        first += 2;
        return true;
    }
    static bool is_digit(char c) { return c >= '0' && c <= '9'; }

    // Nodes.

    __node *make(__kind kind, const __node *a = nullptr, const __node *b = nullptr, const __node *c = nullptr) {
        __node *node = (__node *)arena.take(sizeof(__node));
        if (node == nullptr) return nullptr;
        node->kind = kind;
        node->flags = 0;
        node->depth = 0;
        node->text = "";
        node->size = 0;
        node->a = a;
        node->b = b;
        node->c = c;
        node->items = nullptr;
        node->count = 0;
        return deepen(deepen(deepen(node, a), b), c);
    }
    // A name can refer to its own parts again and again, so the tree can be deeper than the name is nested.
    static __node *deepen(__node *node, const __node *part) {
        if (node == nullptr || part == nullptr) return node;
        if (part->depth >= 2000) return nullptr;
        if (node->depth <= part->depth) node->depth = part->depth + 1;
        return node;
    }
    __node *words(const char *text, __size size, __kind kind = __text, const __node *a = nullptr) {
        __node *node = make(kind, a);
        if (node == nullptr) return nullptr;
        node->text = text;
        node->size = size;
        return node;
    }
    __node *words(const char *text, __kind kind = __text, const __node *a = nullptr) {
        return words(text, std::strlen(text), kind, a);
    }
    __node *with(__kind kind, const __list &list, const __node *a = nullptr, const __node *b = nullptr) {
        __node *node = make(kind, a, b);
        for (__size i = 0; i < list.count; ++i) node = deepen(node, list.items[i]);
        if (node == nullptr) return nullptr;
        node->items = list.items;
        node->count = list.count;
        return node;
    }
    const __node *remember(const __node *node) {
        return node != nullptr && substitutions.add(arena, node) ? node : nullptr;
    }

    struct __nest {
        __reader &reader;
        bool valid;
        explicit __nest(__reader &r) : reader(r), valid(++r.nesting < 400) {}
        ~__nest() { --reader.nesting; }
    };

    // Numbers.

    bool digits(__size &value) {
        if (!is_digit(peek())) return false;
        value = 0;
        while (is_digit(peek())) {
            if (value > 100000000) return false;
            value = value * 10 + (__size)(*first++ - '0');
        }
        return true;
    }
    // Digits, or none, before a `_`: `_` is 0, `0_` is 1.
    bool sequence(__size &value) {
        value = 0;
        if (accept('_')) return true;
        if (!digits(value)) return false;
        ++value;
        return accept('_');
    }
    bool offset() {
        accept('n');
        __size ignored;
        return digits(ignored) && accept('_');
    }
    bool call_offset() {
        if (accept('h')) return offset();
        return accept('v') && offset() && offset();
    }

    // Encodings.

    bool at_end() const { return first == last || *first == 'E' || *first == '.' || *first == '_'; }

    const __node *encoding() {
        __nest nest(*this);
        if (!nest.valid) return nullptr;
        __list enclosing = parameters;
        parameters = __list();
        const __node *result = declaration();
        parameters = enclosing;
        return result;
    }
    const __node *declaration() {
        if (peek() == 'G' || peek() == 'T') return special();
        __state state;
        __size before = forwards.count;
        const __node *name = full_name(&state);
        if (name == nullptr || !resolve(before)) return nullptr;
        if (at_end()) return name;
        const __node *result = nullptr;
        if (state.arguments && !state.untyped) {
            result = type();
            if (result == nullptr) return nullptr;
        }
        __list list;
        if (!accept('v')) {
            do {
                const __node *parameter = type();
                if (parameter == nullptr || !list.add(arena, parameter)) return nullptr;
            } while (!at_end());
        }
        __node *node = with(__encoding, list, result, name);
        if (node != nullptr) node->flags = state.flags;
        return node;
    }
    bool resolve(__size before) {
        for (; forwards.count > before; --forwards.count) {
            __node *reference = (__node *)forwards.items[forwards.count - 1];
            if (reference->count >= parameters.count) return false;
            reference->a = parameters.items[reference->count];
            if (reference->a->depth >= 2000) return false;
        }
        return true;
    }
    const __node *prefixed(const char *text, const __node *node) {
        return node == nullptr ? nullptr : words(text, __prefixed, node);
    }
    const __node *special() {
        if (accept('G')) {
            if (accept('V')) return prefixed("guard variable for ", full_name(nullptr));
            if (!accept('R')) return nullptr;
            const __node *object = full_name(nullptr);
            while (is_digit(peek()) || peek() >= 'A' && peek() <= 'Z') ++first;
            return accept('_') ? prefixed("reference temporary for ", object) : nullptr;
        }
        ++first;
        switch (peek()) {
        case 'V': ++first; return prefixed("vtable for ", type());
        case 'T': ++first; return prefixed("VTT for ", type());
        case 'A': ++first; return prefixed("template parameter object for ", template_argument());
        case 'I': ++first; return prefixed("typeinfo for ", type());
        case 'S': ++first; return prefixed("typeinfo name for ", type());
        case 'W': ++first; return prefixed("thread-local wrapper routine for ", full_name(nullptr));
        case 'H': ++first; return prefixed("thread-local initialization routine for ", full_name(nullptr));
        case 'c':
            ++first;
            return call_offset() && call_offset() ? prefixed("covariant return thunk to ", encoding()) : nullptr;
        case 'h': return call_offset() ? prefixed("non-virtual thunk to ", encoding()) : nullptr;
        case 'v': return call_offset() ? prefixed("virtual thunk to ", encoding()) : nullptr;
        case 'C': {
            ++first;
            const __node *complete = type();
            if (complete == nullptr || !offset()) return nullptr;
            const __node *base = type();
            return base == nullptr ? nullptr : make(__construction, base, complete);
        }
        default: return nullptr;
        }
    }

    // Names.

    const __node *full_name(__state *state) {
        if (peek() == 'N') return nested_name(state);
        if (peek() == 'Z') return local_name(state);
        const __node *name;
        if (peek() == 'S' && peek(1) != 't') {
            name = substitution();
            if (name == nullptr || peek() != 'I') return nullptr;
            return instance(name, state);
        }
        const __node *scope = accept("St") ? words("std") : nullptr;
        name = unqualified(state, scope);
        if (name == nullptr || peek() != 'I') return name;
        return remember(name) == nullptr ? nullptr : instance(name, state);
    }
    const __node *instance(const __node *name, __state *state) {
        const __node *list = argument_list(state != nullptr);
        if (list == nullptr) return nullptr;
        if (state != nullptr) state->arguments = true;
        return make(__instance, name, list);
    }
    int qualifiers() {
        int flags = 0;
        if (accept('r')) flags |= __q_restrict;
        if (accept('V')) flags |= __q_volatile;
        if (accept('K')) flags |= __q_const;
        return flags;
    }
    const __node *nested_name(__state *state) {
        __nest nest(*this);
        if (!nest.valid || !accept('N')) return nullptr;
        int flags = qualifiers();
        if (accept('O')) flags |= __q_rvalue;
        else if (accept('R')) flags |= __q_lvalue;
        if (state != nullptr) state->flags = flags;
        const __node *name = nullptr;
        while (!accept('E')) {
            if (state != nullptr) state->arguments = false;
            if (peek() == 'T') {
                if (name != nullptr) return nullptr;
                name = template_parameter();
            } else if (peek() == 'I') {
                if (name == nullptr || name->kind == __instance) return nullptr;
                name = instance(name, state);
            } else if (peek() == 'D' && (peek(1) == 't' || peek(1) == 'T')) {
                if (name != nullptr) return nullptr;
                name = declared_type();
            } else if (peek() == 'S') {
                if (name != nullptr) return nullptr;
                bool standard = accept("St");
                name = standard ? words("std") : substitution();
                if (name == nullptr) return nullptr;
                if (!standard) continue;
                name = unqualified(state, name);
            } else {
                name = unqualified(state, name);
            }
            if (remember(name) == nullptr) return nullptr;
            accept('M');
        }
        if (name == nullptr || substitutions.count == 0) return nullptr;
        --substitutions.count;  // The type that has this name adds it.
        return name;
    }
    void discriminator() {
        if (peek() != '_') return;
        const char *start = first++;
        __size ignored;
        if (accept('_')) {
            if (digits(ignored) && accept('_')) return;
        } else if (is_digit(peek())) {
            ++first;
            return;
        }
        first = start;
    }
    const __node *local_name(__state *state) {
        if (!accept('Z')) return nullptr;
        const __node *function = encoding();
        if (function == nullptr || !accept('E')) return nullptr;
        if (accept('s')) {
            discriminator();
            return make(__nested, function, words("string literal"));
        }
        if (accept('d')) {
            __size ignored;
            if (!sequence(ignored)) return nullptr;
        }
        const __node *entity = full_name(state);
        if (entity == nullptr) return nullptr;
        discriminator();
        return make(__nested, function, entity);
    }
    const __node *source_name() {
        __size size;
        if (peek() == '0' || !digits(size) || size > (__size)(last - first)) return nullptr;
        const char *text = first;
        first += size;
        if (size >= 10 && std::memcmp(text, "_GLOBAL__N", 10) == 0) return words("(anonymous namespace)");
        return words(text, size);
    }
    const __node *unqualified(__state *state, const __node *scope) {
        accept('L');  // GNU: a name with internal linkage.
        const __node *name;
        if (is_digit(peek())) {
            name = source_name();
        } else if (peek() == 'U') {
            name = unnamed_type();
        } else if (scope != nullptr && (peek() == 'C' || peek() == 'D' && peek(1) != 'C')) {
            name = structor(scope, state);
        } else if (accept("DC")) {
            __list list;
            while (!accept('E')) {
                const __node *binding = source_name();
                if (binding == nullptr || !list.add(arena, binding)) return nullptr;
            }
            name = with(__call, list, nullptr, words("["));
        } else {
            name = operator_name(state);
        }
        while (name != nullptr && accept('B')) {
            const __node *tag = source_name();
            name = tag == nullptr ? nullptr : words(tag->text, tag->size, __tagged, name);
        }
        return name == nullptr || scope == nullptr ? name : make(__nested, scope, name);
    }
    const __node *structor(const __node *&scope, __state *state) {
        if (scope->kind == __text && scope->flags != 0) scope = words(expanded(scope->flags));
        __node *node = make(__structor, scope);
        if (node == nullptr) return nullptr;
        if (accept('C')) {
            bool inherited = accept('I');
            if (peek() < '1' || peek() > '5') return nullptr;
            if (inherited) {
                ++first;
                if (state != nullptr) state->untyped = true;
                return type() == nullptr ? nullptr : node;
            }
        } else {
            ++first;
            if (peek() < '0' || peek() > '5') return nullptr;
            node->flags = 1;
        }
        ++first;
        if (state != nullptr) state->untyped = true;
        return node;
    }
    const __node *unnamed_type() {
        if (accept("Ut") || accept("Ub")) {
            bool block = first[-1] == 'b';
            const char *number = first;
            while (is_digit(peek())) ++first;
            __size size = (__size)(first - number);
            if (!accept('_')) return nullptr;
            if (block) return words("'block-literal'");
            __node *node = words(number, size, __closure);
            if (node != nullptr) node->flags = 1;
            return node;
        }
        if (!accept("Ul")) return nullptr;
        bool enclosing = in_closure;
        in_closure = true;
        __list list;
        bool valid = true;
        if (!accept("vE")) {
            while (valid && !accept('E')) {
                const __node *parameter = type();
                valid = parameter != nullptr && list.add(arena, parameter);
            }
        }
        in_closure = enclosing;
        const char *number = first;
        while (is_digit(peek())) ++first;
        __size size = (__size)(first - number);
        if (!valid || !accept('_')) return nullptr;
        __node *node = with(__closure, list);
        if (node == nullptr) return nullptr;
        node->text = number;
        node->size = size;
        return node;
    }
    const __node *operator_name(__state *state) {
        if (accept("cv")) {
            // `operator T` is read before the template arguments that say what T is.
            bool forward = forward_allowed, arguments = arguments_allowed;
            forward_allowed = forward || state != nullptr;
            arguments_allowed = false;
            const __node *target = type();
            forward_allowed = forward;
            arguments_allowed = arguments;
            if (target == nullptr) return nullptr;
            if (state != nullptr) state->untyped = true;
            return make(__conversion, target);
        }
        if (accept("li")) return prefixed("operator\"\" ", source_name());
        const __operator *found = __find_operator(peek(), peek(1));
        if (found == nullptr) return nullptr;
        first += 2;
        bool word = found->text[0] >= 'a' && found->text[0] <= 'z';
        return prefixed(word ? "operator " : "operator", words(found->text));
    }

    // Substitutions and template arguments.

    static const char *expanded(int which) {
        switch (which) {
        case 's': return "std::basic_string<char, std::char_traits<char>, std::allocator<char>>";
        case 'i': return "std::basic_istream<char, std::char_traits<char>>";
        case 'o': return "std::basic_ostream<char, std::char_traits<char>>";
        case 'd': return "std::basic_iostream<char, std::char_traits<char>>";
        case 'a': return "std::allocator";
        default: return "std::basic_string";
        }
    }
    const __node *substitution() {
        if (!accept('S')) return nullptr;
        char which = peek();
        const char *text = which == 's' ? "std::string" : which == 'i' ? "std::istream" : which == 'o' ? "std::ostream"
                         : which == 'd' ? "std::iostream" : which == 'a' || which == 'b' ? expanded(which) : nullptr;
        if (text != nullptr) {
            ++first;
            __node *node = words(text);
            if (node != nullptr) node->flags = which;
            const __node *result = node;
            while (result != nullptr && accept('B')) {
                const __node *tag = source_name();
                result = tag == nullptr ? nullptr : remember(words(tag->text, tag->size, __tagged, result));
            }
            return result;
        }
        __size index = 0;
        if (!accept('_')) {
            while (is_digit(peek()) || peek() >= 'A' && peek() <= 'Z') {
                index = index * 36 + (__size)(is_digit(peek()) ? peek() - '0' : peek() - 'A' + 10);
                ++first;
                if (index > substitutions.count) return nullptr;
            }
            ++index;
            if (!accept('_')) return nullptr;
        }
        return index < substitutions.count ? substitutions.items[index] : nullptr;
    }
    const __node *template_parameter() {
        if (!accept('T')) return nullptr;
        bool leveled = accept('L');
        __size index;
        if (leveled && !sequence(index)) return nullptr;
        if (!sequence(index)) return nullptr;
        if (leveled) return in_closure ? words("auto") : nullptr;
        if (forward_allowed) {
            __node *reference = make(__forward);
            if (reference == nullptr || !forwards.add(arena, reference)) return nullptr;
            reference->count = index;
            return reference;
        }
        if (index < parameters.count) return parameters.items[index];
        return in_closure ? words("auto") : nullptr;
    }
    // `outer`: these are the arguments that T_ names in the rest of the declaration.
    const __node *argument_list(bool outer) {
        __nest nest(*this);
        if (!nest.valid || !accept('I')) return nullptr;
        if (outer) parameters = __list();
        __list list;
        while (!accept('E')) {
            const __node *argument = template_argument();
            if (argument == nullptr || !list.add(arena, argument)) return nullptr;
            if (!outer) continue;
            const __node *named = argument;
            if (argument->kind == __argument_pack) {
                __node *pack = make(__pack);
                if (pack == nullptr) return nullptr;
                pack->items = argument->items;
                pack->count = argument->count;
                pack->depth = argument->depth;
                named = pack;
            }
            if (!parameters.add(arena, named)) return nullptr;
        }
        return with(__arguments, list);
    }
    const __node *template_argument() {
        // What the parameter is declared as, for a parameter whose own declaration depends on another one.
        if (accept("Tn")) return type() == nullptr ? nullptr : template_argument();
        if (accept("Ty")) return template_argument();
        if (accept('X')) {
            const __node *value = expression();
            return value != nullptr && accept('E') ? value : nullptr;
        }
        if (accept('J')) {
            __list list;
            while (!accept('E')) {
                const __node *argument = template_argument();
                if (argument == nullptr || !list.add(arena, argument)) return nullptr;
            }
            return with(__argument_pack, list);
        }
        return peek() == 'L' ? literal() : type();
    }

    // Types.

    static const char *builtin(char code) {
        switch (code) {
        case 'v': return "void";
        case 'w': return "wchar_t";
        case 'b': return "bool";
        case 'c': return "char";
        case 'a': return "signed char";
        case 'h': return "unsigned char";
        case 's': return "short";
        case 't': return "unsigned short";
        case 'i': return "int";
        case 'j': return "unsigned int";
        case 'l': return "long";
        case 'm': return "unsigned long";
        case 'x': return "long long";
        case 'y': return "unsigned long long";
        case 'n': return "__int128";
        case 'o': return "unsigned __int128";
        case 'f': return "float";
        case 'd': return "double";
        case 'e': return "long double";
        case 'g': return "__float128";
        case 'z': return "...";
        default: return nullptr;
        }
    }
    static const char *extended_builtin(char code) {
        switch (code) {
        case 'd': return "decimal64";
        case 'e': return "decimal128";
        case 'f': return "decimal32";
        case 'h': return "half";
        case 'i': return "char32_t";
        case 's': return "char16_t";
        case 'u': return "char8_t";
        case 'a': return "auto";
        case 'c': return "decltype(auto)";
        case 'n': return "std::nullptr_t";
        default: return nullptr;
        }
    }
    const __node *pointer_to(int references) {
        ++first;
        const __node *pointee = type();
        if (pointee == nullptr) return nullptr;
        __node *node = make(__pointer, pointee);
        if (node != nullptr) node->flags = references;
        return node;
    }
    bool function_ahead(__size at) const {
        return peek(at) == 'F' || peek(at) == 'D' && (peek(at + 1) == 'o' || peek(at + 1) == 'x');
    }
    const __node *type() {
        __nest nest(*this);
        if (!nest.valid) return nullptr;
        const char *simple = builtin(peek());
        if (simple != nullptr) {
            ++first;
            return words(simple);
        }
        const __node *result;
        switch (peek()) {
        case 'r': case 'V': case 'K': {
            __size after = 0;
            while (peek(after) == 'r' || peek(after) == 'V' || peek(after) == 'K') ++after;
            if (function_ahead(after)) {
                result = function();
                break;
            }
            int flags = qualifiers();
            const __node *base = flags == 0 ? nullptr : type();
            if (base == nullptr) return nullptr;
            __node *node = make(__qualified, base);
            if (node == nullptr) return nullptr;
            node->flags = flags;
            result = node;
            break;
        }
        case 'F': result = function(); break;
        case 'P': result = pointer_to(0); break;
        case 'R': result = pointer_to(1); break;
        case 'O': result = pointer_to(2); break;
        case 'A': result = array(); break;
        case 'M': {
            ++first;
            const __node *owner = type();
            const __node *member = owner == nullptr ? nullptr : type();
            result = member == nullptr ? nullptr : make(__member, member, owner);
            break;
        }
        case 'C': case 'G': {
            const char *suffix = *first++ == 'C' ? " complex" : " imaginary";
            const __node *base = type();
            result = base == nullptr ? nullptr : words(suffix, __suffixed, base);
            break;
        }
        case 'T': {
            char tag = peek(1);
            if (tag == 's' || tag == 'u' || tag == 'e') {
                first += 2;
                result = prefixed(tag == 's' ? "struct " : tag == 'u' ? "union " : "enum ", full_name(nullptr));
                break;
            }
            result = template_parameter();
            if (result != nullptr && arguments_allowed && peek() == 'I') {
                if (remember(result) == nullptr) return nullptr;
                result = instance(result, nullptr);
            }
            break;
        }
        case 'S':
            if (peek(1) != 't') {
                result = substitution();
                if (result == nullptr || !arguments_allowed || peek() != 'I') return result;
                result = instance(result, nullptr);
                break;
            }
            result = full_name(nullptr);
            break;
        case 'U': {
            if (peek(1) == 'l' || peek(1) == 't' || peek(1) == 'b') {
                result = full_name(nullptr);
                break;
            }
            ++first;
            const __node *name = source_name();
            if (name != nullptr && peek() == 'I') name = instance(name, nullptr);
            const __node *base = name == nullptr ? nullptr : type();
            result = base == nullptr ? nullptr : make(__postfix, base, name);
            break;
        }
        case 'u':
            ++first;
            result = source_name();
            break;
        case 'D': {
            if (function_ahead(0)) {
                result = function();
                break;
            }
            simple = extended_builtin(peek(1));
            if (simple != nullptr) {
                first += 2;
                return words(simple);
            }
            result = other_type();
            break;
        }
        default: result = full_name(nullptr);
        }
        return remember(result);
    }
    const __node *numbered(const char *before, const char *after) {
        const char *start = first;
        while (is_digit(peek())) ++first;
        __size size = (__size)(first - start);
        if (size == 0 || !accept('_')) return nullptr;
        __node *node = words(after, __postfix, words(start, size));
        return prefixed(before, node);
    }
    const __node *other_type() {
        if (peek(1) == 't' || peek(1) == 'T') return declared_type();
        if (accept("Dp")) {
            const __node *pattern = type();
            return pattern == nullptr ? nullptr : make(__expansion, pattern);
        }
        if (accept("DF")) {
            if (peek() == '1' && peek(1) == '6' && peek(2) == 'b') {
                first += 3;
                return words("std::bfloat16_t");
            }
            return numbered("_Float", "");
        }
        if (accept("DB")) return numbered("_BitInt(", ")");
        if (accept("DU")) return numbered("unsigned _BitInt(", ")");
        if (accept("Dv")) {
            const char *start = first;
            while (is_digit(peek())) ++first;
            __size size = (__size)(first - start);
            if (size == 0 || !accept('_')) return nullptr;
            const __node *element = type();
            if (element == nullptr) return nullptr;
            const __node *bound = words("]", __postfix, words(start, size));
            return bound == nullptr ? nullptr : make(__postfix, element, prefixed("vector[", bound));
        }
        return nullptr;
    }
    const __node *declared_type() {
        first += 2;
        const __node *value = expression();
        if (value == nullptr || !accept('E')) return nullptr;
        return prefixed("decltype(", words(")", __suffixed, value));
    }
    const __node *array() {
        ++first;
        const char *start = first;
        const __node *bound = nullptr;
        while (is_digit(peek())) ++first;
        __size size = (__size)(first - start);
        if (peek() != '_') {
            bound = expression();
            if (bound == nullptr) return nullptr;
        }
        if (!accept('_')) return nullptr;
        const __node *element = type();
        if (element == nullptr) return nullptr;
        __node *node = make(__array, element, bound);
        if (node == nullptr) return nullptr;
        node->text = start;
        node->size = size;
        return node;
    }
    const __node *function() {
        int flags = qualifiers();
        if (accept("Do")) flags |= __q_noexcept;
        accept("Dx");
        if (!accept('F')) return nullptr;
        accept('Y');
        const __node *result = type();
        if (result == nullptr) return nullptr;
        __list list;
        while (!accept('E')) {
            if (accept('v')) continue;
            if (accept("RE")) {
                flags |= __q_lvalue;
                break;
            }
            if (accept("OE")) {
                flags |= __q_rvalue;
                break;
            }
            const __node *parameter = type();
            if (parameter == nullptr || !list.add(arena, parameter)) return nullptr;
        }
        __node *node = with(__function, list, result);
        if (node != nullptr) node->flags = flags;
        return node;
    }

    // Expressions.

    const __node *literal() {
        if (!accept('L')) return nullptr;
        if (accept("_Z")) {
            const __node *entity = encoding();
            return entity != nullptr && accept('E') ? entity : nullptr;
        }
        if (accept('b')) {
            char value = peek();
            if (value != '0' && value != '1' || peek(1) != 'E') return nullptr;
            first += 2;
            return words(value == '1' ? "true" : "false");
        }
        if (accept("Dn")) {
            accept('0');
            return accept('E') ? words("nullptr") : nullptr;
        }
        char code = peek();
        if (code == 'f' || code == 'd' || code == 'e' || code == 'g') return nullptr;
        const __node *dtype = type();
        if (dtype == nullptr) return nullptr;
        const char *start = first;
        accept('n');
        while (is_digit(peek())) ++first;
        __size size = (__size)(first - start);
        if (size == 0 || !accept('E')) return nullptr;
        __node *node = words(start, size, __number, dtype);
        if (node != nullptr) node->flags = code;
        return node;
    }
    bool until_end(__list &list) {
        while (!accept('E')) {
            const __node *value = expression();
            if (value == nullptr || !list.add(arena, value)) return false;
        }
        return true;
    }
    const __node *enclosed(const char *text, const __node *node) {
        return node == nullptr ? nullptr : words(text, __enclosed, node);
    }
    const __node *cast_of(const char *text) {
        const __node *target = type();
        const __node *value = target == nullptr ? nullptr : expression();
        if (value == nullptr) return nullptr;
        __node *node = make(__cast, target, value);
        if (node == nullptr) return nullptr;
        node->text = text;
        node->size = std::strlen(text);
        return node;
    }
    const __node *joined(const __node *a, const char *text, const __node *b) {
        if (a == nullptr || b == nullptr) return nullptr;
        __node *node = make(__nested, a, b);
        if (node == nullptr) return nullptr;
        node->text = text;
        node->size = std::strlen(text);
        return node;
    }
    const __node *simple_name() {
        const __node *name = accept("on") ? operator_name(nullptr) : source_name();
        return name != nullptr && peek() == 'I' ? instance(name, nullptr) : name;
    }
    const __node *unresolved_type() {
        const __node *result;
        if (peek() == 'T') {
            result = remember(template_parameter());
        } else if (peek() == 'D') {
            result = remember(declared_type());
        } else {
            result = accept("St") ? unqualified(nullptr, words("std")) : substitution();
        }
        if (result != nullptr && peek() == 'I') result = remember(instance(result, nullptr));
        return result;
    }
    const __node *unresolved_name() {
        const __node *scope;
        if (is_digit(peek())) {
            scope = nullptr;
        } else {
            bool levels = accept('N');
            scope = unresolved_type();
            if (scope == nullptr) return nullptr;
            if (!levels) {
                const __node *member = simple_name();
                return member == nullptr ? nullptr : make(__nested, scope, member);
            }
        }
        while (!accept('E')) {
            const __node *level = simple_name();
            if (level == nullptr) return nullptr;
            scope = scope == nullptr ? level : make(__nested, scope, level);
            if (scope == nullptr) return nullptr;
        }
        const __node *member = simple_name();
        return member == nullptr || scope == nullptr ? member : make(__nested, scope, member);
    }
    const __node *function_parameter() {
        if (accept("fp")) {
        } else if (accept("fL")) {
            __size ignored;
            if (!digits(ignored) || !accept('p')) return nullptr;
        } else {
            return nullptr;
        }
        if (accept('T')) return words("this");
        qualifiers();
        const char *start = first;
        while (is_digit(peek())) ++first;
        __size size = (__size)(first - start);
        return accept('_') ? prefixed("fp", words(start, size)) : nullptr;
    }
    const __node *expression() {
        __nest nest(*this);
        if (!nest.valid) return nullptr;
        bool global = accept("gs");
        char code = peek(), next = peek(1);
        if (code == 'L') return literal();
        if (code == 'T') return template_parameter();
        if (code == 'f') return function_parameter();
        if (is_digit(code) || code == 'o' && next == 'n') return simple_name();
        const __operator *found = __find_operator(code, next);
        if (found != nullptr && found->shape != 'n') {
            first += 2;
            bool prefix = found->shape == 'u' || found->shape == 'p' && accept('_');
            const __node *a = expression();
            if (a == nullptr) return nullptr;
            if (prefix) return words(found->text, __unary, a);
            if (found->shape == 'p') return make(__postfix, a, words(found->text));
            const __node *b = expression();
            if (b == nullptr) return nullptr;
            __node *node = make(__binary, a, b);
            if (node == nullptr) return nullptr;
            node->text = found->text;
            node->size = std::strlen(found->text);
            return node;
        }
        if (accept("sr")) {
            const __node *name = unresolved_name();
            return global ? prefixed("::", name) : name;
        }
        if (accept("st")) return enclosed("sizeof", type());
        if (accept("sz")) return enclosed("sizeof", expression());
        if (accept("at")) return enclosed("alignof", type());
        if (accept("az")) return enclosed("alignof", expression());
        if (accept("nx")) return enclosed("noexcept", expression());
        if (accept("ti")) return enclosed("typeid", type());
        if (accept("te")) return enclosed("typeid", expression());
        if (accept("sZ")) {
            const __node *pack = peek() == 'T' ? template_parameter() : function_parameter();
            return pack == nullptr ? nullptr : enclosed("sizeof...", make(__expansion, pack));
        }
        if (accept("sp")) {
            const __node *pattern = expression();
            return pattern == nullptr ? nullptr : make(__expansion, pattern);
        }
        if (accept("sc")) return cast_of("static_cast");
        if (accept("dc")) return cast_of("dynamic_cast");
        if (accept("rc")) return cast_of("reinterpret_cast");
        if (accept("cc")) return cast_of("const_cast");
        if (accept("dt") || accept("pt")) {
            const char *text = code == 'd' ? "." : "->";
            const __node *object = expression();
            const __node *member = object == nullptr ? nullptr : accept("sr") ? unresolved_name() : simple_name();
            return joined(object, text, member);
        }
        if (accept("ix")) {
            const __node *a = expression();
            const __node *b = a == nullptr ? nullptr : expression();
            return b == nullptr ? nullptr : make(__postfix, a, prefixed("[", words("]", __suffixed, b)));
        }
        if (accept("qu")) {
            const __node *a = expression();
            const __node *b = a == nullptr ? nullptr : expression();
            const __node *c = b == nullptr ? nullptr : expression();
            return c == nullptr ? nullptr : make(__conditional, a, b, c);
        }
        __list list;
        if (accept("cl")) {
            const __node *callee = expression();
            return callee != nullptr && until_end(list) ? with(__call, list, callee) : nullptr;
        }
        if (accept("cv")) {
            bool arguments = arguments_allowed;
            arguments_allowed = false;
            const __node *target = type();
            arguments_allowed = arguments;
            if (target == nullptr) return nullptr;
            if (accept('_')) {
                if (!until_end(list)) return nullptr;
            } else {
                const __node *value = expression();
                if (value == nullptr || !list.add(arena, value)) return nullptr;
            }
            return with(__call, list, enclosed("", target));
        }
        if (accept("tl")) {
            const __node *target = type();
            return target != nullptr && until_end(list) ? with(__braced, list, target) : nullptr;
        }
        if (accept("il")) return until_end(list) ? with(__braced, list) : nullptr;
        return nullptr;
    }

    const __node *whole() {
        const __node *result;
        if (peek() == '_' && peek(1) == '_' && peek(2) == 'Z') ++first;  // Object files on macOS add a `_`.
        if (accept("_Z")) {
            result = encoding();
            if (result != nullptr && peek() == '.') {
                const __node *suffix = words(first, (__size)(last - first));
                first = last;
                result = make(__postfix, result, prefixed(" (", words(")", __suffixed, suffix)));
            }
        } else {
            result = type();
        }
        return first == last ? result : nullptr;
    }
};

struct __writer {
    static constexpr __size unknown = (__size)-1;

    char *data;
    __size size = 0, room;
    bool failed = false;
    __size step = unknown, steps = unknown;  // Of the pack expansion that is being printed.
    unsigned long long enclosing = 0;        // The open brackets, the innermost in the lowest bit: 1 for `<`.

    __writer(char *buffer, __size bytes) : data(buffer), room(bytes) {}

    void put(const char *text, __size count) {
        if (count == 0 || failed) return;
        if (count > room - size) {
            __size more = room < 512 ? 1024 : room * 2;
            while (more - size < count) more *= 2;
            // A name can describe a type that is exponentially longer.
            char *moved = more > ((__size)1 << 28) ? nullptr : (char *)std::realloc(data, more);
            if (moved == nullptr) {
                failed = true;
                return;
            }
            data = moved;
            room = more;
        }
        std::memcpy(data + size, text, count);
        size += count;
    }
    void put(const char *text) { put(text, std::strlen(text)); }
    void own(const __node *node) { put(node->text, node->size); }

    // What a node stands for, where it does not print itself.
    const __node *seen(const __node *node) {
        while (true) {
            if (node->kind == __forward) {
                node = node->a;
            } else if (node->kind == __pack) {
                if (steps == unknown) {
                    steps = node->count;
                    step = 0;
                }
                if (step >= node->count) return nullptr;
                node = node->items[step];
            } else {
                return node;
            }
        }
    }
    __kind declarator(const __node *node) {
        while ((node = seen(node)) != nullptr && node->kind == __qualified) node = node->a;
        return node == nullptr ? __text : node->kind;
    }
    bool surrounds(const __node *node) {
        while ((node = seen(node)) != nullptr) {
            if (node->kind == __function || node->kind == __array || node->kind == __encoding) return true;
            if (node->kind != __pointer && node->kind != __member && node->kind != __qualified) return false;
            node = node->a;
        }
        return false;
    }

    // The brackets of a list of arguments, or others, in which `>` is an operator.
    void open(const char *text, bool list = false) {
        put(text);
        enclosing = enclosing << 1 | (list ? 1 : 0);
    }
    void close(const char *text) {
        put(text);
        enclosing >>= 1;
    }
    void print(const __node *node) {
        left(node);
        right(node);
    }
    void list(const __node *node) {
        bool any = false;
        for (__size i = 0; i < node->count; ++i) {
            __size before = size;
            if (any) put(", ");
            __size start = size;
            print(node->items[i]);
            if (size == start) size = before;  // An empty pack.
            else any = true;
        }
    }
    // [expr.compound]: an operator with a lower level binds its operands first.
    static int level(const __node *node) {
        static const char *const levels[] = {".* ->*", "* / %", "+ -", "<< >>", "<=>", "< > <= >=", "== !=", "&", "^",
                                             "|", "&&", "||", "= *= /= %= += -= <<= >>= &= ^= |=", ","};
        if (node->kind == __conditional) return 12;
        if (node->kind != __binary) return 0;
        int result = 0;
        for (const char *candidates : levels) {
            const char *at = candidates;
            while (*at != '\0') {
                __size length = std::strcspn(at, " ");
                if (length == node->size && std::memcmp(at, node->text, length) == 0) return result + (result < 12 ? 0 : 1);
                at += at[length] == '\0' ? length : length + 1;
            }
            ++result;
        }
        return result;
    }
    void operand(const __node *node, int most = 0) {
        const __node *shown = seen(node);
        bool enclose = shown != nullptr && (shown->kind == __binary || shown->kind == __conditional) && level(shown) > most;
        if (enclose) open("(");
        print(node);
        if (enclose) close(")");
    }
    void quality(int flags) {
        if (flags & __q_const) put(" const");
        if (flags & __q_volatile) put(" volatile");
        if (flags & __q_restrict) put(" restrict");
        if (flags & __q_lvalue) put(" &");
        if (flags & __q_rvalue) put(" &&");
        if (flags & __q_noexcept) put(" noexcept");
    }
    void expansion(const __node *pattern) {
        __size saved_step = step, saved_steps = steps, before = size;
        step = steps = unknown;
        print(pattern);
        if (steps == unknown) {
            put("...");
        } else if (steps == 0) {
            size = before;
        } else {
            for (__size i = 1; i < steps; ++i) {
                put(", ");
                step = i;
                print(pattern);
            }
        }
        step = saved_step;
        steps = saved_steps;
    }
    // The last component of a class name, without its arguments.
    void base_name(const __node *node) {
        while (true) {
            const __node *shown = seen(node);
            if (shown == nullptr) return;
            if (shown->kind == __nested) node = shown->b;
            else if (shown->kind == __instance || shown->kind == __tagged) node = shown->a;
            else if (shown->kind == __text) {
                __size end = 0, start = 0;
                while (end < shown->size && shown->text[end] != '<') ++end;
                for (__size i = 0; i + 1 < end; ++i)
                    if (shown->text[i] == ':' && shown->text[i + 1] == ':') start = i + 2;
                put(shown->text + start, end - start);
                return;
            } else {
                return;  // A class without a name.
            }
        }
    }
    // [dcl.ref]/6: a reference to a reference is one reference.
    const __node *referred(const __node *node, int &references) {
        references = node->flags;
        node = node->a;
        while (references != 0) {
            const __node *inner = seen(node);
            if (inner == nullptr || inner->kind != __pointer || inner->flags == 0) break;
            if (inner->flags < references) references = inner->flags;
            node = inner->a;
        }
        return node;
    }

    void left(const __node *node) {
        if (failed || (node = seen(node)) == nullptr) return;
        switch (node->kind) {
        case __text: own(node); break;
        case __nested:
            print(node->a);
            if (node->size != 0) own(node);
            else put("::");
            print(node->b);
            break;
        case __instance: {
            print(node->a);
            print(node->b);
            break;
        }
        case __arguments:
            open("<", true);
            list(node);
            close(">");
            break;
        case __argument_pack: list(node); break;
        case __expansion: expansion(node->a); break;
        case __qualified:
            left(node->a);
            quality(node->flags);
            break;
        case __suffixed:
            print(node->a);
            own(node);
            break;
        case __pointer: {
            int references;
            const __node *base = referred(node, references);
            left(base);
            __kind shape = declarator(base);
            if (shape == __array) put(" ");
            if (shape == __array || shape == __function) put("(");
            put(references == 0 ? "*" : references == 1 ? "&" : "&&");
            break;
        }
        case __array: left(node->a); break;
        case __member: {
            left(node->a);
            __kind shape = declarator(node->a);
            put(shape == __array || shape == __function ? "(" : " ");
            print(node->b);
            put("::*");
            break;
        }
        case __function:
            left(node->a);
            put(" ");
            break;
        case __encoding:
            if (node->a != nullptr) {
                left(node->a);
                if (!surrounds(node->a)) put(" ");
            }
            print(node->b);
            break;
        case __structor:
            if (node->flags) put("~");
            base_name(node->a);
            break;
        case __conversion:
            put("operator ");
            print(node->a);
            break;
        case __prefixed: {
            bool bracket = node->size != 0 && node->text[node->size - 1] == '(';
            if (bracket) enclosing <<= 1;
            own(node);
            print(node->a);
            if (bracket) enclosing >>= 1;
            break;
        }
        case __tagged:
            print(node->a);
            put("[abi:");
            own(node);
            put("]");
            break;
        case __closure:
            put(node->flags ? "'unnamed" : "'lambda");
            own(node);
            put("'");
            if (node->flags) break;
            open("(");
            list(node);
            close(")");
            break;
        case __construction:
            put("construction vtable for ");
            print(node->a);
            put("-in-");
            print(node->b);
            break;
        case __number: number(node); break;
        case __unary:
            own(node);
            operand(node->a);
            break;
        case __postfix:
            print(node->a);
            if (node->b == nullptr) {
                own(node);
                break;
            }
            if (node->b->kind == __text || node->b->kind == __instance) {
                bool symbol = node->b->kind == __text && node->b->size == 2 &&
                              (node->b->text[0] == '+' || node->b->text[0] == '-');
                if (!symbol) put(" ");
            } else if (node->b->kind == __prefixed && node->b->size == 7) {
                put(" ");  // vector[
            }
            print(node->b);
            break;
        case __binary: {
            bool closes = (enclosing & 1) && (node->text[0] == '>' || node->text[0] == ',');  // Not of the list.
            if (closes) open("(");
            int own_level = level(node);
            operand(node->a, own_level);
            bool member = node->text[node->size - 1] == '*' && node->size > 1;
            if (!member && node->text[0] != ',') put(" ");
            own(node);
            if (!member) put(" ");
            operand(node->b, own_level - 1);
            if (closes) close(")");
            break;
        }
        case __conditional:
            operand(node->a);
            put(" ? ");
            operand(node->b);
            put(" : ");
            operand(node->c);
            break;
        case __call:
            if (node->a != nullptr) print(node->a);
            open(node->a != nullptr ? "(" : "[");
            list(node);
            close(node->a != nullptr ? ")" : "]");
            break;
        case __braced:
            if (node->a != nullptr) print(node->a);
            open("{");
            list(node);
            close("}");
            break;
        case __cast:
            own(node);
            open("<", true);
            print(node->a);
            close(">");
            open("(");
            print(node->b);
            close(")");
            break;
        case __enclosed:
            own(node);
            if (node->size != 0 && node->text[node->size - 1] != '.') put(" ");
            open("(");
            print(node->a);
            close(")");
            break;
        case __forward: case __pack: break;
        }
    }
    void right(const __node *node) {
        if (failed || (node = seen(node)) == nullptr) return;
        switch (node->kind) {
        case __qualified: right(node->a); break;
        case __pointer: {
            int references;
            const __node *base = referred(node, references);
            __kind shape = declarator(base);
            if (shape == __array || shape == __function) put(")");
            right(base);
            break;
        }
        case __member: {
            __kind shape = declarator(node->a);
            if (shape == __array || shape == __function) put(")");
            right(node->a);
            break;
        }
        case __array:
            if (size == 0 || data[size - 1] != ']') put(" ");
            open("[");
            if (node->b != nullptr) print(node->b);
            else own(node);
            close("]");
            right(node->a);
            break;
        case __function: case __encoding:
            open("(");
            list(node);
            close(")");
            if (node->a != nullptr) right(node->a);
            quality(node->flags);
            break;
        default: break;
        }
    }
    void number(const __node *node) {
        const char *suffix = nullptr;
        switch (node->flags) {
        case 'i': suffix = ""; break;
        case 'j': suffix = "u"; break;
        case 'l': suffix = "l"; break;
        case 'm': suffix = "ul"; break;
        case 'x': suffix = "ll"; break;
        case 'y': suffix = "ull"; break;
        }
        if (suffix == nullptr) {
            put("(");
            print(node->a);
            put(")");
        }
        if (node->text[0] == 'n') {
            put("-");
            put(node->text + 1, node->size - 1);
        } else {
            own(node);
        }
        if (suffix != nullptr) put(suffix);
    }
};

// `room` is the size of `buffer`, which malloc gave, or null.
inline char *__demangle(const char *name, char *buffer, __size *room, int *status) {
    int ignored;
    if (status == nullptr) status = &ignored;
    if (name == nullptr || buffer != nullptr && room == nullptr) {
        *status = -3;
        return nullptr;
    }
    __reader reader(name, name + std::strlen(name));
    const __node *tree = reader.whole();
    if (tree == nullptr) {
        *status = reader.arena.failed ? -1 : -2;
        return nullptr;
    }
    __writer writer(buffer, buffer == nullptr ? 0 : *room);
    writer.print(tree);
    writer.put("", 1);
    if (writer.failed) {
        if (buffer == nullptr) std::free(writer.data);
        *status = -1;
        return nullptr;
    }
    if (room != nullptr) *room = writer.size;
    *status = 0;
    return writer.data;
}

}  // namespace __pcc_demangle

#endif
