// C++17 [fs.class.directory.entry] and [fs.class.rec.dir.itr].
#ifndef _PCC_CXX_FILESYSTEM_ITERATOR
#define _PCC_CXX_FILESYSTEM_ITERATOR
#pragma GCC system_header

#include <__pcc_iterator.h>
#include <memory>
#include <dirent.h>

namespace std {
namespace filesystem {
class directory_entry {
    filesystem::path __file;
public:
    directory_entry() noexcept = default;
    explicit directory_entry(const filesystem::path &__p) : __file(__p) {}
    const filesystem::path &path() const noexcept { return __file; }
    bool is_regular_file() const { return filesystem::is_regular_file(__file); }
    bool is_regular_file(error_code &__ec) const noexcept { return filesystem::is_regular_file(__file, __ec); }
};

// Copies of a single-pass iterator share one cursor. The cursor owns an open
// stream for each ancestor and closes the stack even if a loop exits early.
struct __pcc_directory_level {
    path __dir;
    DIR *__stream;
    __pcc_directory_level *__parent;

    __pcc_directory_level(const path &__p, __pcc_directory_level *__prev)
        : __dir(__p), __stream(::opendir(__p.c_str())), __parent(__prev) {}
    ~__pcc_directory_level() { if (__stream) ::closedir(__stream); }
};

struct __pcc_directory_walk {
    __pcc_directory_level *__top = nullptr;
    directory_entry __entry;
    unsigned char __kind = DT_UNKNOWN;

    void __pop() {
        __pcc_directory_level *__old = __top;
        __top = __old->__parent;
        delete __old;
    }
    void __close() { while (__top) __pop(); }
    ~__pcc_directory_walk() { __close(); }

    bool __push(const path &__p, error_code &__ec) {
        __pcc_directory_level *__next = new __pcc_directory_level(__p, __top);
        if (!__next->__stream) {
            const int __failure = errno;
            delete __next;
            __ec.assign(__failure, generic_category());
            return false;
        }
        __top = __next;
        return true;
    }
    void __read(error_code &__ec) {
        __ec.clear();
        while (__top) {
            errno = 0;
            dirent *__item = ::readdir(__top->__stream);
            if (!__item) {
                const int __failure = errno;
                __pop();
                if (__failure) {
                    __ec.assign(__failure, generic_category());
                    return;
                }
                continue;
            }
            const std::string __name(__item->d_name);
            if (__name == "." || __name == "..") continue;
            __entry = directory_entry(__top->__dir / __name);
            __kind = __item->d_type;
            return;
        }
    }
    void __advance(error_code &__ec) {
        // Unlike directory_entry::is_regular_file, descent does not follow
        // symlinks. Some filesystems leave d_type unknown.
        bool __descend = __kind == DT_DIR;
        if (__kind == DT_UNKNOWN) {
            struct stat __info;
            if (::lstat(__entry.path().c_str(), &__info) != 0) {
                const int __failure = errno;
                __ec.assign(__failure, generic_category());
                return;
            }
            __descend = S_ISDIR(__info.st_mode);
        }
        if (__descend && !__push(__entry.path(), __ec)) return;
        __read(__ec);
    }
};

class recursive_directory_iterator {
    shared_ptr<__pcc_directory_walk> __walk;
    void __start(const path &__dir, error_code &__ec) {
        __walk = std::make_shared<__pcc_directory_walk>();
        if (__walk->__push(__dir, __ec)) __walk->__read(__ec);
        if (!__walk->__top) __walk.reset();
    }
    const __pcc_directory_walk *__cursor() const noexcept {
        return __walk && __walk->__top ? __walk.get() : nullptr;
    }
public:
    using iterator_category = input_iterator_tag;
    using value_type = directory_entry;
    using difference_type = ptrdiff_t;
    using pointer = const directory_entry *;
    using reference = const directory_entry &;

    recursive_directory_iterator() noexcept = default;
    explicit recursive_directory_iterator(const path &__dir) {
        error_code __ec;
        __start(__dir, __ec);
        if (__ec) throw filesystem_error("recursive_directory_iterator", __dir, __ec);
    }
    recursive_directory_iterator(const path &__dir, error_code &__ec) { __start(__dir, __ec); }
    reference operator*() const noexcept { return __walk->__entry; }
    pointer operator->() const noexcept { return &__walk->__entry; }
    recursive_directory_iterator &increment(error_code &__ec) {
        __walk->__advance(__ec);
        if (__ec) __walk->__close();
        if (!__walk->__top) __walk.reset();
        return *this;
    }
    recursive_directory_iterator &operator++() {
        error_code __ec;
        increment(__ec);
        if (__ec) throw filesystem_error("recursive_directory_iterator::increment", __ec);
        return *this;
    }
    class __postfix {
        directory_entry __previous;
    public:
        explicit __postfix(const directory_entry &__e) : __previous(__e) {}
        const directory_entry &operator*() const noexcept { return __previous; }
    };
    __postfix operator++(int) {
        __postfix __old(**this);
        ++*this;
        return __old;
    }
    bool operator==(const recursive_directory_iterator &__other) const noexcept {
        return __cursor() == __other.__cursor();
    }
    bool operator!=(const recursive_directory_iterator &__other) const noexcept { return !(*this == __other); }
};

inline recursive_directory_iterator begin(recursive_directory_iterator __it) noexcept { return __it; }
inline recursive_directory_iterator end(recursive_directory_iterator) noexcept { return {}; }
}
}
#endif
