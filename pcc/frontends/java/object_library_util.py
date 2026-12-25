"""Owned java.util, java.util.function, java.util.stream and java.math types.

The same rules as object_library_lang: independent Java source, all overloads
of a declared name listed, and an explicit gap for everything undeclared.
HashMap iterates in bucket order of the documented spread hash and power of
two table, so programs that print a set see the usual order.
"""

SOURCES = {}

SOURCES["java/util/Iterator"] = """
package java.util;
import java.util.function.Consumer;
public interface Iterator<E> {
    boolean hasNext();
    E next();
    default void remove() { throw new UnsupportedOperationException("remove"); }
    default void forEachRemaining(Consumer<? super E> action) {
        if (action == null) { throw new NullPointerException(); }
        while (hasNext()) { action.accept(next()); }
    }
}
"""
SOURCES["java/util/Comparator"] = """
package java.util;
public interface Comparator<T> {
    int compare(T left, T right);
    boolean equals(Object other);
}
"""
SOURCES["java/util/Collection"] = """
package java.util;
import java.util.function.Predicate;
import java.util.stream.PccStream;
import java.util.stream.Stream;
public interface Collection<E> extends Iterable<E> {
    int size();
    boolean isEmpty();
    boolean contains(Object item);
    Iterator<E> iterator();
    Object[] toArray();
    boolean add(E item);
    boolean remove(Object item);
    boolean containsAll(Collection<?> other);
    boolean addAll(Collection<? extends E> other);
    boolean removeAll(Collection<?> other);
    boolean retainAll(Collection<?> other);
    void clear();
    boolean equals(Object other);
    int hashCode();
    default boolean removeIf(Predicate<? super E> filter) {
        if (filter == null) { throw new NullPointerException(); }
        boolean changed = false;
        Iterator<E> items = iterator();
        while (items.hasNext()) {
            if (filter.test(items.next())) {
                items.remove();
                changed = true;
            }
        }
        return changed;
    }
    default Stream<E> stream() { return new PccStream<E>(iterator()); }
}
"""
SOURCES["java/util/List"] = """
package java.util;
public interface List<E> extends Collection<E> {
    E get(int index);
    E set(int index, E item);
    void add(int index, E item);
    boolean add(E item);
    E remove(int index);
    boolean remove(Object item);
    int indexOf(Object item);
    int lastIndexOf(Object item);
    boolean addAll(int index, Collection<? extends E> other);
    boolean addAll(Collection<? extends E> other);
}
"""
SOURCES["java/util/Set"] = "package java.util; public interface Set<E> extends Collection<E> {}"
SOURCES["java/util/RandomAccess"] = "package java.util; public interface RandomAccess {}"

SOURCES["java/util/AbstractCollection"] = """
package java.util;
public abstract class AbstractCollection<E> implements Collection<E> {
    protected AbstractCollection() {}
    public abstract Iterator<E> iterator();
    public abstract int size();
    public boolean isEmpty() { return size() == 0; }
    public boolean contains(Object item) {
        for (E current : this) {
            if (item == null ? current == null : item.equals(current)) { return true; }
        }
        return false;
    }
    public Object[] toArray() {
        Object[] result = new Object[size()];
        int index = 0;
        for (E current : this) { result[index++] = current; }
        return result;
    }
    public boolean add(E item) { throw new UnsupportedOperationException(); }
    public boolean remove(Object item) {
        Iterator<E> items = iterator();
        while (items.hasNext()) {
            E current = items.next();
            if (item == null ? current == null : item.equals(current)) {
                items.remove();
                return true;
            }
        }
        return false;
    }
    public boolean containsAll(Collection<?> other) {
        for (Object item : other) {
            if (!contains(item)) { return false; }
        }
        return true;
    }
    public boolean addAll(Collection<? extends E> other) {
        boolean changed = false;
        for (E item : other) { changed |= add(item); }
        return changed;
    }
    private boolean filter(Collection<?> other, boolean kept) {
        if (other == null) { throw new NullPointerException(); }
        boolean changed = false;
        Iterator<E> items = iterator();
        while (items.hasNext()) {
            if (other.contains(items.next()) != kept) {
                items.remove();
                changed = true;
            }
        }
        return changed;
    }
    public boolean removeAll(Collection<?> other) { return filter(other, false); }
    public boolean retainAll(Collection<?> other) { return filter(other, true); }
    public void clear() {
        Iterator<E> items = iterator();
        while (items.hasNext()) {
            items.next();
            items.remove();
        }
    }
    public String toString() {
        Iterator<E> items = iterator();
        if (!items.hasNext()) { return "[]"; }
        StringBuilder result = new StringBuilder();
        result.append('[');
        while (true) {
            E item = items.next();
            if (item == this) { result.append("(this Collection)"); } else { result.append(item); }
            if (!items.hasNext()) { return result.append(']').toString(); }
            result.append(',').append(' ');
        }
    }
}
"""
SOURCES["java/util/AbstractList"] = """
package java.util;
public abstract class AbstractList<E> extends AbstractCollection<E> implements List<E> {
    protected int modCount = 0;
    protected AbstractList() {}
    public abstract E get(int index);
    public boolean add(E item) { add(size(), item); return true; }
    public E set(int index, E item) { throw new UnsupportedOperationException(); }
    public void add(int index, E item) { throw new UnsupportedOperationException(); }
    public E remove(int index) { throw new UnsupportedOperationException(); }
    public int indexOf(Object item) {
        for (int i = 0; i < size(); i++) {
            E current = get(i);
            if (item == null ? current == null : item.equals(current)) { return i; }
        }
        return -1;
    }
    public int lastIndexOf(Object item) {
        for (int i = size() - 1; i >= 0; i--) {
            E current = get(i);
            if (item == null ? current == null : item.equals(current)) { return i; }
        }
        return -1;
    }
    public void clear() {
        for (int i = size() - 1; i >= 0; i--) { remove(i); }
    }
    public boolean addAll(int index, Collection<? extends E> other) {
        if (index < 0 || index > size()) {
            throw new IndexOutOfBoundsException("Index: " + index + ", Size: " + size());
        }
        boolean changed = false;
        for (E item : other) {
            add(index++, item);
            changed = true;
        }
        return changed;
    }
    public Iterator<E> iterator() { return new PccListIterator<E>(this); }
    int changes() { return modCount; }
    public boolean equals(Object other) {
        if (other == this) { return true; }
        if (!(other instanceof List)) { return false; }
        Iterator<E> left = iterator();
        Iterator<Object> right = ((List<Object>) other).iterator();
        while (left.hasNext() && right.hasNext()) {
            E item = left.next();
            Object match = right.next();
            if (!(item == null ? match == null : item.equals(match))) { return false; }
        }
        return !(left.hasNext() || right.hasNext());
    }
    public int hashCode() {
        int result = 1;
        for (E item : this) { result = 31 * result + (item == null ? 0 : item.hashCode()); }
        return result;
    }
}
"""
SOURCES["java/util/PccListIterator"] = """
package java.util;
final class PccListIterator<E> implements Iterator<E> {
    private final AbstractList<E> list;
    private int next;
    private int last = -1;
    private int changes;
    PccListIterator(AbstractList<E> list) { this.list = list; changes = list.changes(); }
    public boolean hasNext() { return next != list.size(); }
    private void check() {
        if (changes != list.changes()) { throw new ConcurrentModificationException(); }
    }
    public E next() {
        check();
        if (next >= list.size()) { throw new NoSuchElementException(); }
        last = next;
        return list.get(next++);
    }
    public void remove() {
        if (last < 0) { throw new IllegalStateException(); }
        check();
        list.remove(last);
        next = last;
        last = -1;
        changes = list.changes();
    }
}
"""
SOURCES["java/util/ArrayList"] = """
package java.util;
import java.io.Serializable;
public class ArrayList<E> extends AbstractList<E> implements List<E>, RandomAccess, Cloneable, Serializable {
    private Object[] items;
    private int size;
    public ArrayList() { items = new Object[10]; }
    public ArrayList(int capacity) {
        if (capacity < 0) { throw new IllegalArgumentException("Illegal Capacity: " + capacity); }
        items = new Object[capacity];
    }
    public ArrayList(Collection<? extends E> other) {
        items = new Object[other.size() + 1];
        for (E item : other) { add(item); }
    }
    public void ensureCapacity(int capacity) {
        if (capacity > items.length) {
            int grown = items.length + (items.length >> 1) + 1;
            Object[] copy = new Object[grown < capacity ? capacity : grown];
            System.arraycopy(items, 0, copy, 0, size);
            items = copy;
        }
    }
    public void trimToSize() {}
    private void check(int index) {
        if (index < 0 || index >= size) {
            throw new IndexOutOfBoundsException("Index " + index + " out of bounds for length " + size);
        }
    }
    public int size() { return size; }
    public boolean isEmpty() { return size == 0; }
    public E get(int index) { check(index); return (E) items[index]; }
    public E set(int index, E item) {
        check(index);
        E previous = (E) items[index];
        items[index] = item;
        return previous;
    }
    public boolean add(E item) {
        modCount++;
        ensureCapacity(size + 1);
        items[size++] = item;
        return true;
    }
    public void add(int index, E item) {
        if (index < 0 || index > size) {
            throw new IndexOutOfBoundsException("Index: " + index + ", Size: " + size);
        }
        modCount++;
        ensureCapacity(size + 1);
        System.arraycopy(items, index, items, index + 1, size - index);
        items[index] = item;
        size++;
    }
    public E remove(int index) {
        check(index);
        modCount++;
        E previous = (E) items[index];
        System.arraycopy(items, index + 1, items, index, size - index - 1);
        items[--size] = null;
        return previous;
    }
    public boolean remove(Object item) {
        int index = indexOf(item);
        if (index < 0) { return false; }
        remove(index);
        return true;
    }
    public void clear() {
        modCount++;
        for (int i = 0; i < size; i++) { items[i] = null; }
        size = 0;
    }
    public Object[] toArray() {
        Object[] result = new Object[size];
        System.arraycopy(items, 0, result, 0, size);
        return result;
    }
}
"""

SOURCES["java/util/Map"] = """
package java.util;
public interface Map<K, V> {
    int size();
    boolean isEmpty();
    boolean containsKey(Object key);
    boolean containsValue(Object value);
    V get(Object key);
    V put(K key, V value);
    V remove(Object key);
    void putAll(Map<? extends K, ? extends V> other);
    void clear();
    Set<K> keySet();
    Collection<V> values();
    Set<Map.Entry<K, V>> entrySet();
    boolean equals(Object other);
    int hashCode();
    default V getOrDefault(Object key, V fallback) {
        V value = get(key);
        return value != null || containsKey(key) ? value : fallback;
    }
    default V putIfAbsent(K key, V value) {
        V previous = get(key);
        return previous == null ? put(key, value) : previous;
    }
    interface Entry<K, V> {
        K getKey();
        V getValue();
        V setValue(V value);
        boolean equals(Object other);
        int hashCode();
    }
}
"""
SOURCES["java/util/AbstractSet"] = """
package java.util;
public abstract class AbstractSet<E> extends AbstractCollection<E> implements Set<E> {
    protected AbstractSet() {}
    public boolean equals(Object other) {
        if (other == this) { return true; }
        if (!(other instanceof Set)) { return false; }
        Collection<Object> items = (Collection<Object>) other;
        return items.size() == size() && containsAll(items);
    }
    public int hashCode() {
        int result = 0;
        for (E item : this) { result += item == null ? 0 : item.hashCode(); }
        return result;
    }
}
"""


def _entry(name, setter, mutable):
    return "\n".join((
        "    public static class " + name + "<K, V> implements Map.Entry<K, V>, Serializable {",
        "        private final K key;",
        "        private " + ("" if mutable else "final ") + "V value;",
        "        public " + name + "(K key, V value) { this.key = key; this.value = value; }",
        "        public " + name + "(Map.Entry<? extends K, ? extends V> entry) {",
        "            this.key = entry.getKey();",
        "            this.value = entry.getValue();",
        "        }",
        "        public K getKey() { return key; }",
        "        public V getValue() { return value; }",
        "        public V setValue(V value) { " + setter + " }",
        "        public boolean equals(Object other) {",
        "            if (!(other instanceof Map.Entry)) { return false; }",
        "            Map.Entry<Object, Object> entry = (Map.Entry<Object, Object>) other;",
        "            return Objects.equals(key, entry.getKey()) && Objects.equals(value, entry.getValue());",
        "        }",
        "        public int hashCode() { return Objects.hashCode(key) ^ Objects.hashCode(value); }",
        "        public String toString() { return key + \"=\" + value; }",
        "    }"))


SOURCES["java/util/AbstractMap"] = """
package java.util;
import java.io.Serializable;
public abstract class AbstractMap<K, V> implements Map<K, V> {
    protected AbstractMap() {}
    public abstract Set<Map.Entry<K, V>> entrySet();
    public int size() { return entrySet().size(); }
    public boolean isEmpty() { return size() == 0; }
    private Map.Entry<K, V> find(Object key) {
        for (Map.Entry<K, V> entry : entrySet()) {
            if (Objects.equals(key, entry.getKey())) { return entry; }
        }
        return null;
    }
    public boolean containsKey(Object key) { return find(key) != null; }
    public boolean containsValue(Object value) {
        for (Map.Entry<K, V> entry : entrySet()) {
            if (Objects.equals(value, entry.getValue())) { return true; }
        }
        return false;
    }
    public V get(Object key) {
        Map.Entry<K, V> entry = find(key);
        return entry == null ? null : entry.getValue();
    }
    public V put(K key, V value) { throw new UnsupportedOperationException(); }
    public V remove(Object key) {
        Iterator<Map.Entry<K, V>> entries = entrySet().iterator();
        while (entries.hasNext()) {
            Map.Entry<K, V> entry = entries.next();
            if (Objects.equals(key, entry.getKey())) {
                V value = entry.getValue();
                entries.remove();
                return value;
            }
        }
        return null;
    }
    public void putAll(Map<? extends K, ? extends V> other) {
        PccMaps.copy(other, this);
    }
    public void clear() { entrySet().clear(); }
    public Set<K> keySet() { return new PccMapKeys<K, V>(this); }
    public Collection<V> values() { return new PccMapValues<K, V>(this); }
    public boolean equals(Object other) {
        if (other == this) { return true; }
        if (!(other instanceof Map)) { return false; }
        Map<Object, Object> map = (Map<Object, Object>) other;
        if (map.size() != size()) { return false; }
        for (Map.Entry<K, V> entry : entrySet()) {
            V value = entry.getValue();
            if (!Objects.equals(value, map.get(entry.getKey())) || value == null && !map.containsKey(entry.getKey())) {
                return false;
            }
        }
        return true;
    }
    public int hashCode() {
        int result = 0;
        for (Map.Entry<K, V> entry : entrySet()) { result += entry.hashCode(); }
        return result;
    }
    public String toString() {
        StringBuilder result = new StringBuilder();
        result.append('{');
        boolean first = true;
        for (Map.Entry<K, V> entry : entrySet()) {
            if (!first) { result.append(", "); }
            first = false;
            K key = entry.getKey();
            V value = entry.getValue();
            if (key == this) { result.append("(this Map)"); } else { result.append(key); }
            result.append('=');
            if (value == this) { result.append("(this Map)"); } else { result.append(value); }
        }
        return result.append('}').toString();
    }
""" + _entry("SimpleEntry", "V previous = this.value; this.value = value; return previous;", True) + "\n" \
    + _entry("SimpleImmutableEntry", "throw new UnsupportedOperationException();", False) + "\n}\n"
SOURCES["java/util/PccMaps"] = """
package java.util;
final class PccMaps {
    private PccMaps() {}
    static void copy(Object source, Object target) {
        Map<Object, Object> into = (Map<Object, Object>) target;
        for (Map.Entry<Object, Object> entry : ((Map<Object, Object>) source).entrySet()) {
            into.put(entry.getKey(), entry.getValue());
        }
    }
}
"""
SOURCES["java/util/PccMapKeys"] = """
package java.util;
final class PccMapKeys<K, V> extends AbstractSet<K> {
    private final Map<K, V> map;
    PccMapKeys(Map<K, V> map) { this.map = map; }
    public int size() { return map.size(); }
    public boolean contains(Object key) { return map.containsKey(key); }
    public void clear() { map.clear(); }
    public Iterator<K> iterator() { return new PccMapIterator<K, V, K>(map.entrySet().iterator(), true); }
}
"""
SOURCES["java/util/PccMapValues"] = """
package java.util;
final class PccMapValues<K, V> extends AbstractCollection<V> {
    private final Map<K, V> map;
    PccMapValues(Map<K, V> map) { this.map = map; }
    public int size() { return map.size(); }
    public void clear() { map.clear(); }
    public Iterator<V> iterator() { return new PccMapIterator<K, V, V>(map.entrySet().iterator(), false); }
}
"""
SOURCES["java/util/PccMapIterator"] = """
package java.util;
final class PccMapIterator<K, V, E> implements Iterator<E> {
    private final Iterator<Map.Entry<K, V>> entries;
    private final boolean keys;
    PccMapIterator(Iterator<Map.Entry<K, V>> entries, boolean keys) { this.entries = entries; this.keys = keys; }
    public boolean hasNext() { return entries.hasNext(); }
    public E next() {
        Map.Entry<K, V> entry = entries.next();
        Object item = keys ? (Object) entry.getKey() : (Object) entry.getValue();
        return (E) item;
    }
    public void remove() { entries.remove(); }
}
"""
SOURCES["java/util/HashMap"] = """
package java.util;
import java.io.Serializable;
public class HashMap<K, V> extends AbstractMap<K, V> implements Map<K, V>, Cloneable, Serializable {
    static final class Node<K, V> implements Map.Entry<K, V> {
        final int hash;
        final K key;
        V value;
        Node<K, V> next;
        Node(int hash, K key, V value) { this.hash = hash; this.key = key; this.value = value; }
        public K getKey() { return key; }
        public V getValue() { return value; }
        public V setValue(V value) { V previous = this.value; this.value = value; return previous; }
        public boolean equals(Object other) {
            if (!(other instanceof Map.Entry)) { return false; }
            Map.Entry<Object, Object> entry = (Map.Entry<Object, Object>) other;
            return Objects.equals(key, entry.getKey()) && Objects.equals(value, entry.getValue());
        }
        public int hashCode() { return Objects.hashCode(key) ^ Objects.hashCode(value); }
        public String toString() { return key + "=" + value; }
    }
    static final class Entries<K, V> extends AbstractSet<Map.Entry<K, V>> {
        private final HashMap<K, V> map;
        Entries(HashMap<K, V> map) { this.map = map; }
        public int size() { return map.size; }
        public void clear() { map.clear(); }
        public boolean contains(Object item) {
            if (!(item instanceof Map.Entry)) { return false; }
            Map.Entry<Object, Object> entry = (Map.Entry<Object, Object>) item;
            Node<K, V> found = map.find(entry.getKey());
            return found != null && found.equals(entry);
        }
        public Iterator<Map.Entry<K, V>> iterator() { return new Walk<K, V>(map); }
    }
    static final class Walk<K, V> implements Iterator<Map.Entry<K, V>> {
        private final HashMap<K, V> map;
        private Node<K, V> next;
        private Node<K, V> last;
        private int bucket;
        private int changes;
        Walk(HashMap<K, V> map) { this.map = map; changes = map.changes; advance(); }
        private void advance() {
            while (next == null && bucket < map.table.length) { next = (Node<K, V>) map.table[bucket++]; }
        }
        public boolean hasNext() { return next != null; }
        public Map.Entry<K, V> next() {
            if (changes != map.changes) { throw new ConcurrentModificationException(); }
            if (next == null) { throw new NoSuchElementException(); }
            last = next;
            next = next.next;
            advance();
            return last;
        }
        public void remove() {
            if (last == null) { throw new IllegalStateException(); }
            if (changes != map.changes) { throw new ConcurrentModificationException(); }
            map.remove(last.key);
            last = null;
            changes = map.changes;
        }
    }

    private Object[] table;
    private int size;
    private int changes;
    private final float loadFactor;
    public HashMap() { this(16, 0.75f); }
    public HashMap(int capacity) { this(capacity, 0.75f); }
    public HashMap(int capacity, float loadFactor) {
        if (capacity < 0) { throw new IllegalArgumentException("Illegal initial capacity: " + capacity); }
        if (loadFactor <= 0 || loadFactor != loadFactor) { throw new IllegalArgumentException("Illegal load factor"); }
        int buckets = 1;
        while (buckets < capacity && buckets < 0x40000000) { buckets <<= 1; }
        table = new Object[buckets];
        this.loadFactor = loadFactor;
    }
    public HashMap(Map<? extends K, ? extends V> other) { this(other.size() * 4 / 3 + 1); putAll(other); }
    private static int spread(Object key) {
        if (key == null) { return 0; }
        int hash = key.hashCode();
        return hash ^ hash >>> 16;
    }
    private Node<K, V> find(Object key) {
        int hash = spread(key);
        Node<K, V> node = (Node<K, V>) table[hash & table.length - 1];
        while (node != null) {
            if (node.hash == hash && (node.key == key || key != null && key.equals(node.key))) { return node; }
            node = node.next;
        }
        return null;
    }
    private void grow() {
        Object[] grown = new Object[table.length << 1];
        for (int i = 0; i < table.length; i++) {
            Node<K, V> node = (Node<K, V>) table[i];
            while (node != null) {
                Node<K, V> rest = node.next;
                node.next = null;
                append(grown, node);
                node = rest;
            }
        }
        table = grown;
    }
    private void append(Object[] buckets, Node<K, V> node) {
        int index = node.hash & buckets.length - 1;
        Node<K, V> tail = (Node<K, V>) buckets[index];
        if (tail == null) {
            buckets[index] = node;
            return;
        }
        while (tail.next != null) { tail = tail.next; }
        tail.next = node;
    }
    public int size() { return size; }
    public boolean isEmpty() { return size == 0; }
    public boolean containsKey(Object key) { return find(key) != null; }
    public V get(Object key) {
        Node<K, V> node = find(key);
        return node == null ? null : node.value;
    }
    public V put(K key, V value) {
        Node<K, V> node = find(key);
        if (node != null) { return node.setValue(value); }
        append(table, new Node<K, V>(spread(key), key, value));
        changes++;
        size++;
        if (size > table.length * loadFactor && table.length < 0x40000000) { grow(); }
        return null;
    }
    public V remove(Object key) {
        int hash = spread(key);
        int index = hash & table.length - 1;
        Node<K, V> previous = null;
        Node<K, V> node = (Node<K, V>) table[index];
        while (node != null) {
            if (node.hash == hash && (node.key == key || key != null && key.equals(node.key))) {
                if (previous == null) { table[index] = node.next; } else { previous.next = node.next; }
                changes++;
                size--;
                return node.value;
            }
            previous = node;
            node = node.next;
        }
        return null;
    }
    public void clear() {
        changes++;
        for (int i = 0; i < table.length; i++) { table[i] = null; }
        size = 0;
    }
    public Set<Map.Entry<K, V>> entrySet() { return new Entries<K, V>(this); }
}
"""
SOURCES["java/util/HashSet"] = """
package java.util;
import java.io.Serializable;
public class HashSet<E> extends AbstractSet<E> implements Set<E>, Cloneable, Serializable {
    private static final Object PRESENT = new Object();
    private final HashMap<E, Object> map;
    public HashSet() { map = new HashMap<E, Object>(); }
    public HashSet(int capacity) { map = new HashMap<E, Object>(capacity); }
    public HashSet(int capacity, float loadFactor) { map = new HashMap<E, Object>(capacity, loadFactor); }
    public HashSet(Collection<? extends E> other) {
        map = new HashMap<E, Object>(Math.max(other.size() * 4 / 3 + 1, 16));
        for (E item : other) { add(item); }
    }
    public int size() { return map.size(); }
    public boolean isEmpty() { return map.isEmpty(); }
    public boolean contains(Object item) { return map.containsKey(item); }
    public boolean add(E item) { return map.put(item, PRESENT) == null; }
    public boolean remove(Object item) { return map.remove(item) == PRESENT; }
    public void clear() { map.clear(); }
    public Iterator<E> iterator() { return map.keySet().iterator(); }
}
"""
# JDK8u512 Collections.emptyList contract. Both private singleton values
# have no element storage, publication or mutable element path. The only
# unchecked conversions below are the retyping of these immutable empty
# views; user unchecked casts remain unsupported. The ordinary Java static
# initializer/managed root owner is unchanged.
SOURCES["java/util/Collections"] = """
package java.util;
import java.io.Serializable;
import java.util.function.Consumer;
import java.util.function.Predicate;
public final class Collections {
    private Collections() {}
    private static final Iterator<?> EMPTY_ITERATOR = new EmptyIterator<Object>();
    private static final List<?> EMPTY_LIST = new EmptyList<Object>();

    public static final <T> List<T> emptyList() { return (List<T>) EMPTY_LIST; }
    public static <T> List<T> singletonList(T value) { return new SingletonList<T>(value); }

    private static final class EmptyIterator<E> implements Iterator<E> {
        private EmptyIterator() {}
        public boolean hasNext() { return false; }
        public E next() { throw new NoSuchElementException(); }
        public void remove() { throw new IllegalStateException(); }
    }

    private static final class EmptyList<E> extends AbstractList<E> implements RandomAccess, Serializable {
        private EmptyList() {}
        public int size() { return 0; }
        public boolean isEmpty() { return true; }
        public boolean contains(Object value) { return false; }
        public boolean containsAll(Collection<?> other) { return other.isEmpty(); }
        public Object[] toArray() { return new Object[0]; }
        public Iterator<E> iterator() { return (Iterator<E>) Collections.EMPTY_ITERATOR; }
        public E get(int index) { throw new IndexOutOfBoundsException("Index: " + index); }
        public boolean equals(Object other) { return other instanceof List && ((List<?>) other).isEmpty(); }
        public int hashCode() { return 1; }
    }

    // Unlike the element-free singleton above, these fresh instances each
    // have one final typed element edge. No unchecked retyping is involved.
    private static final class SingletonList<E> extends AbstractList<E> implements RandomAccess, Serializable {
        private final E element;
        private SingletonList(E value) { this.element = value; }
        public int size() { return 1; }
        public boolean contains(Object value) { return value == null ? element == null : value.equals(element); }
        public E get(int index) {
            if (index != 0) { throw new IndexOutOfBoundsException("Index: " + index + ", Size: 1"); }
            return element;
        }
        public Iterator<E> iterator() { return new SingletonIterator<E>(element); }
        public void forEach(Consumer<? super E> action) { action.accept(element); }
        public boolean removeIf(Predicate<? super E> filter) { throw new UnsupportedOperationException(); }
    }

    private static final class SingletonIterator<E> implements Iterator<E> {
        private final E element;
        private boolean available = true;
        private SingletonIterator(E value) { this.element = value; }
        public boolean hasNext() { return available; }
        public E next() {
            if (!available) { throw new NoSuchElementException(); }
            available = false;
            return element;
        }
        public void remove() { throw new UnsupportedOperationException(); }
        public void forEachRemaining(Consumer<? super E> action) {
            if (action == null) { throw new NullPointerException(); }
            if (available) {
                // The JDK singleton iterator consumes only after a normal
                // callback return, not before invoking a possibly throwing action.
                action.accept(element);
                available = false;
            }
        }
    }
}
"""

SOURCES["java/util/Objects"] = """
package java.util;
public final class Objects {
    private Objects() {}
    public static boolean equals(Object left, Object right) {
        return left == right || left != null && left.equals(right);
    }
    public static int hashCode(Object item) { return item == null ? 0 : item.hashCode(); }
    public static int hash(Object... items) { return Arrays.hashCode(items); }
    public static String toString(Object item) { return String.valueOf(item); }
    public static String toString(Object item, String fallback) { return item == null ? fallback : item.toString(); }
    public static boolean isNull(Object item) { return item == null; }
    public static boolean nonNull(Object item) { return item != null; }
}
"""


def _arrays():
    parts = ["package java.util;", "public final class Arrays {", "    private Arrays() {}",
             "    private static void range(int length, int from, int to) {",
             "        if (from > to) {",
             "            throw new IllegalArgumentException(\"fromIndex(\" + from + \") > toIndex(\" + to + \")\");",
             "        }",
             "        if (from < 0) { throw new ArrayIndexOutOfBoundsException(from); }",
             "        if (to > length) { throw new ArrayIndexOutOfBoundsException(to); }",
             "    }"]
    for item in ("byte", "short", "char", "int", "long", "boolean", "Object"):
        same = "Objects.equals(left[i], right[i])" if item == "Object" else "left[i] == right[i]"
        hashed = {"long": "(int) (item ^ item >>> 32)", "boolean": "(item ? 1231 : 1237)",
                  "Object": "Objects.hashCode(item)"}.get(item, "item")
        parts += [
            "    public static boolean equals(" + item + "[] left, " + item + "[] right) {",
            "        if (left == right) { return true; }",
            "        if (left == null || right == null || left.length != right.length) { return false; }",
            "        for (int i = 0; i < left.length; i++) { if (!(" + same + ")) { return false; } }",
            "        return true;",
            "    }",
            "    public static int hashCode(" + item + "[] items) {",
            "        if (items == null) { return 0; }",
            "        int result = 1;",
            "        for (" + item + " item : items) { result = 31 * result + " + hashed + "; }",
            "        return result;",
            "    }",
            "    public static String toString(" + item + "[] items) {",
            "        if (items == null) { return \"null\"; }",
            "        StringBuilder result = new StringBuilder();",
            "        result.append('[');",
            "        for (int i = 0; i < items.length; i++) {",
            "            if (i != 0) { result.append(\", \"); }",
            "            result.append(items[i]);",
            "        }",
            "        return result.append(']').toString();",
            "    }",
            "    public static void fill(" + item + "[] items, " + item + " item) {",
            "        for (int i = 0; i < items.length; i++) { items[i] = item; }",
            "    }",
            "    public static void fill(" + item + "[] items, int from, int to, " + item + " item) {",
            "        range(items.length, from, to);",
            "        for (int i = from; i < to; i++) { items[i] = item; }",
            "    }"]
        if item == "Object":
            continue
        parts += [
            "    public static " + item + "[] copyOf(" + item + "[] items, int length) {",
            "        " + item + "[] result = new " + item + "[length];",
            "        System.arraycopy(items, 0, result, 0, Math.min(items.length, length));",
            "        return result;",
            "    }",
            "    public static " + item + "[] copyOfRange(" + item + "[] items, int from, int to) {",
            "        if (from > to) { throw new IllegalArgumentException(from + \" > \" + to); }",
            "        " + item + "[] result = new " + item + "[to - from];",
            "        System.arraycopy(items, from, result, 0, Math.min(items.length - from, to - from));",
            "        return result;",
            "    }"]
        if item == "boolean":
            continue
        parts += [
            "    public static int binarySearch(" + item + "[] items, " + item + " key) {",
            "        return search(items, 0, items.length, key);",
            "    }",
            "    public static int binarySearch(" + item + "[] items, int from, int to, " + item + " key) {",
            "        range(items.length, from, to);",
            "        return search(items, from, to, key);",
            "    }",
            "    private static int search(" + item + "[] items, int from, int to, " + item + " key) {",
            "        int low = from;",
            "        int high = to - 1;",
            "        while (low <= high) {",
            "            int middle = low + high >>> 1;",
            "            if (items[middle] < key) { low = middle + 1; }",
            "            else if (items[middle] > key) { high = middle - 1; }",
            "            else { return middle; }",
            "        }",
            "        return -(low + 1);",
            "    }",
            "    public static void sort(" + item + "[] items) { sift(items, 0, items.length); }",
            "    public static void sort(" + item + "[] items, int from, int to) {",
            "        range(items.length, from, to);",
            "        sift(items, from, to);",
            "    }",
            "    // Heap sort: equal primitive values are indistinguishable.",
            "    private static void sift(" + item + "[] items, int from, int to) {",
            "        int length = to - from;",
            "        for (int i = length / 2 - 1; i >= 0; i--) { sink(items, from, i, length); }",
            "        for (int end = length - 1; end > 0; end--) {",
            "            " + item + " top = items[from];",
            "            items[from] = items[from + end];",
            "            items[from + end] = top;",
            "            sink(items, from, 0, end);",
            "        }",
            "    }",
            "    private static void sink(" + item + "[] items, int from, int root, int length) {",
            "        " + item + " item = items[from + root];",
            "        while (2 * root + 1 < length) {",
            "            int child = 2 * root + 1;",
            "            if (child + 1 < length && items[from + child] < items[from + child + 1]) { child++; }",
            "            if (items[from + child] <= item) { break; }",
            "            items[from + root] = items[from + child];",
            "            root = child;",
            "        }",
            "        items[from + root] = item;",
            "    }"]
    parts += ["    public static native int binarySearch(Object[] items, Object key);",
              "    public static native void sort(Object[] items);", "}"]
    return "\n".join(parts)


SOURCES["java/util/Arrays"] = _arrays()

for _name in ("Function<T, R>|R apply(T item)", "BiFunction<T, U, R>|R apply(T left, U right)",
              "Supplier<T>|T get()", "Consumer<T>|void accept(T item)", "BiConsumer<T, U>|void accept(T left, U right)",
              "Predicate<T>|boolean test(T item)", "BiPredicate<T, U>|boolean test(T left, U right)",
              "ToIntFunction<T>|int applyAsInt(T item)", "ToLongFunction<T>|long applyAsLong(T item)",
              "IntFunction<R>|R apply(int item)", "IntPredicate|boolean test(int item)",
              "IntConsumer|void accept(int item)", "IntSupplier|int getAsInt()", "BooleanSupplier|boolean getAsBoolean()",
              "IntUnaryOperator|int applyAsInt(int item)", "IntBinaryOperator|int applyAsInt(int left, int right)",
              "LongUnaryOperator|long applyAsLong(long item)",
              "LongBinaryOperator|long applyAsLong(long left, long right)"):
    _head, _method = _name.split("|")
    SOURCES["java/util/function/" + _head.split("<")[0]] = (
        "package java.util.function; public interface " + _head + " { " + _method + "; }")
SOURCES["java/util/function/UnaryOperator"] = (
    "package java.util.function; public interface UnaryOperator<T> extends Function<T, T> {}")
SOURCES["java/util/function/BinaryOperator"] = (
    "package java.util.function; public interface BinaryOperator<T> extends BiFunction<T, T, T> {}")

SOURCES["java/util/stream/Stream"] = """
package java.util.stream;
import java.util.Iterator;
import java.util.function.BinaryOperator;
import java.util.function.Consumer;
import java.util.function.Predicate;
import java.util.function.ToIntFunction;
public interface Stream<T> {
    Iterator<T> iterator();
    Stream<T> filter(Predicate<? super T> predicate);
    IntStream mapToInt(ToIntFunction<? super T> mapper);
    void forEach(Consumer<? super T> action);
    T reduce(T identity, BinaryOperator<T> operator);
    long count();
    boolean anyMatch(Predicate<? super T> predicate);
    boolean allMatch(Predicate<? super T> predicate);
    boolean noneMatch(Predicate<? super T> predicate);
}
"""
SOURCES["java/util/stream/IntStream"] = """
package java.util.stream;
import java.util.function.IntBinaryOperator;
import java.util.function.IntConsumer;
import java.util.function.IntPredicate;
import java.util.function.IntUnaryOperator;
public interface IntStream {
    IntStream filter(IntPredicate predicate);
    IntStream map(IntUnaryOperator mapper);
    void forEach(IntConsumer action);
    int reduce(int identity, IntBinaryOperator operator);
    int sum();
    long count();
    int[] toArray();
}
"""
# Sequential and lazy: each terminal operation pulls one element at a time
# through every stage, and an operation consumes its stream (one use).
SOURCES["java/util/stream/PccStream"] = """
package java.util.stream;
import java.util.Iterator;
import java.util.NoSuchElementException;
import java.util.function.BinaryOperator;
import java.util.function.Consumer;
import java.util.function.Predicate;
import java.util.function.ToIntFunction;
public final class PccStream<T> implements Stream<T> {
    private final Iterator<T> source;
    private boolean used;
    public PccStream(Iterator<T> source) { this.source = source; }
    static final class Filter<T> implements Iterator<T> {
        private final Iterator<T> source;
        private final Predicate<? super T> predicate;
        private T item;
        private boolean ready;
        Filter(Iterator<T> source, Predicate<? super T> predicate) { this.source = source; this.predicate = predicate; }
        public boolean hasNext() {
            while (!ready && source.hasNext()) {
                item = source.next();
                ready = predicate.test(item);
            }
            return ready;
        }
        public T next() {
            if (!hasNext()) { throw new NoSuchElementException(); }
            ready = false;
            return item;
        }
    }
    private Iterator<T> take(Object operation) {
        if (operation == null) { throw new NullPointerException(); }
        if (used) { throw new IllegalStateException("stream has already been operated upon or closed"); }
        used = true;
        return source;
    }
    public Iterator<T> iterator() { return take(this); }
    public Stream<T> filter(Predicate<? super T> predicate) {
        return new PccStream<T>(new Filter<T>(take(predicate), predicate));
    }
    public IntStream mapToInt(ToIntFunction<? super T> mapper) {
        return new PccIntStream(new PccIntStream.Mapped<T>(take(mapper), mapper));
    }
    public void forEach(Consumer<? super T> action) {
        Iterator<T> items = take(action);
        while (items.hasNext()) { action.accept(items.next()); }
    }
    public T reduce(T identity, BinaryOperator<T> operator) {
        Iterator<T> items = take(operator);
        T result = identity;
        while (items.hasNext()) { result = operator.apply(result, items.next()); }
        return result;
    }
    public long count() {
        Iterator<T> items = take(this);
        long result = 0;
        while (items.hasNext()) { items.next(); result++; }
        return result;
    }
    private boolean search(Predicate<? super T> predicate, boolean wanted) {
        Iterator<T> items = take(predicate);
        while (items.hasNext()) {
            if (predicate.test(items.next()) == wanted) { return true; }
        }
        return false;
    }
    public boolean anyMatch(Predicate<? super T> predicate) { return search(predicate, true); }
    public boolean allMatch(Predicate<? super T> predicate) { return !search(predicate, false); }
    public boolean noneMatch(Predicate<? super T> predicate) { return !search(predicate, true); }
}
"""
SOURCES["java/util/stream/PccIntStream"] = """
package java.util.stream;
import java.util.Iterator;
import java.util.function.IntBinaryOperator;
import java.util.function.IntConsumer;
import java.util.function.IntPredicate;
import java.util.function.IntUnaryOperator;
import java.util.function.ToIntFunction;
final class PccIntStream implements IntStream {
    interface Source {
        boolean hasNext();
        int next();
    }
    static final class Mapped<T> implements Source {
        private final Iterator<T> source;
        private final ToIntFunction<? super T> mapper;
        Mapped(Iterator<T> source, ToIntFunction<? super T> mapper) { this.source = source; this.mapper = mapper; }
        public boolean hasNext() { return source.hasNext(); }
        public int next() { return mapper.applyAsInt(source.next()); }
    }
    static final class Changed implements Source {
        private final Source source;
        private final IntUnaryOperator mapper;
        Changed(Source source, IntUnaryOperator mapper) { this.source = source; this.mapper = mapper; }
        public boolean hasNext() { return source.hasNext(); }
        public int next() { return mapper.applyAsInt(source.next()); }
    }
    static final class Filter implements Source {
        private final Source source;
        private final IntPredicate predicate;
        private int item;
        private boolean ready;
        Filter(Source source, IntPredicate predicate) { this.source = source; this.predicate = predicate; }
        public boolean hasNext() {
            while (!ready && source.hasNext()) {
                item = source.next();
                ready = predicate.test(item);
            }
            return ready;
        }
        public int next() { hasNext(); ready = false; return item; }
    }
    private final Source source;
    private boolean used;
    PccIntStream(Source source) { this.source = source; }
    private Source take(Object operation) {
        if (operation == null) { throw new NullPointerException(); }
        if (used) { throw new IllegalStateException("stream has already been operated upon or closed"); }
        used = true;
        return source;
    }
    public IntStream filter(IntPredicate predicate) { return new PccIntStream(new Filter(take(predicate), predicate)); }
    public IntStream map(IntUnaryOperator mapper) { return new PccIntStream(new Changed(take(mapper), mapper)); }
    public void forEach(IntConsumer action) {
        Source items = take(action);
        while (items.hasNext()) { action.accept(items.next()); }
    }
    public int reduce(int identity, IntBinaryOperator operator) {
        Source items = take(operator);
        int result = identity;
        while (items.hasNext()) { result = operator.applyAsInt(result, items.next()); }
        return result;
    }
    public int sum() {
        Source items = take(this);
        int result = 0;
        while (items.hasNext()) { result += items.next(); }
        return result;
    }
    public long count() {
        Source items = take(this);
        long result = 0;
        while (items.hasNext()) { items.next(); result++; }
        return result;
    }
    public int[] toArray() {
        Source items = take(this);
        int[] result = new int[8];
        int size = 0;
        while (items.hasNext()) {
            if (size == result.length) {
                int[] grown = new int[size * 2];
                System.arraycopy(result, 0, grown, 0, size);
                result = grown;
            }
            result[size++] = items.next();
        }
        int[] exact = new int[size];
        System.arraycopy(result, 0, exact, 0, size);
        return exact;
    }
}
"""

# java.lang.String.format. %f, %e, %g and %a need a floating value, which has
# no boxed form here, so an integral argument is the documented mismatch.
SOURCES["java/lang/PccFormat"] = """
package java.lang;
import java.util.IllegalFormatException;
final class PccFormat {
    private PccFormat() {}
    private static IllegalFormatException bad(String kind, String text) {
        return new PccFormatFailure(kind, text);
    }
    static String text(String format, Object[] arguments) {
        StringBuilder result = new StringBuilder();
        int length = format.length();
        int ordinary = 0;
        int previous = -1;
        int i = 0;
        while (i < length) {
            char unit = format.charAt(i);
            if (unit != '%') { result.append(unit); i++; continue; }
            int start = i++;
            int number = 0;
            int digits = i;
            while (digits < length && format.charAt(digits) >= '0' && format.charAt(digits) <= '9') {
                number = number * 10 + format.charAt(digits++) - '0';
            }
            int selected = 0;
            if (digits > i && digits < length && format.charAt(digits) == '$') { selected = number; i = digits + 1; }
            boolean relative = false;
            boolean left = false;
            boolean zero = false;
            boolean group = false;
            boolean plus = false;
            boolean space = false;
            boolean paren = false;
            boolean alternate = false;
            while (i < length && "-#+ 0,(<".indexOf(format.charAt(i)) >= 0) {
                char flag = format.charAt(i++);
                left = left || flag == '-';
                zero = zero || flag == '0';
                group = group || flag == ',';
                plus = plus || flag == '+';
                space = space || flag == ' ';
                paren = paren || flag == '(';
                alternate = alternate || flag == '#';
                relative = relative || flag == '<';
            }
            int width = -1;
            while (i < length && format.charAt(i) >= '0' && format.charAt(i) <= '9') {
                width = (width < 0 ? 0 : width) * 10 + format.charAt(i++) - '0';
            }
            int precision = -1;
            if (i < length && format.charAt(i) == '.') {
                i++;
                while (i < length && format.charAt(i) >= '0' && format.charAt(i) <= '9') {
                    precision = (precision < 0 ? 0 : precision) * 10 + format.charAt(i++) - '0';
                }
                if (precision < 0) { throw bad("UnknownFormatConversion", "Conversion = '.'"); }
            }
            if (i >= length) { throw bad("UnknownFormatConversion", "Conversion = '%'"); }
            char conversion = format.charAt(i++);
            String specifier = format.substring(start, i);
            if ((left || zero) && width < 0) { throw bad("MissingFormatWidth", specifier); }
            if (left && zero || plus && space) { throw bad("IllegalFormatFlags", "Flags = '" + specifier + "'"); }
            if (conversion == 'n') { result.append('\\n'); continue; }
            if (conversion == '%') { pad(result, "%", width, left); continue; }
            if ("bBhHsScCdoxXeEfgGaAtT".indexOf(conversion) < 0) {
                throw bad("UnknownFormatConversion", "Conversion = '" + conversion + "'");
            }
            int index = relative ? previous : selected > 0 ? selected - 1 : ordinary++;
            previous = index;
            if (index < 0 || arguments != null && index >= arguments.length) {
                throw bad("MissingFormatArgument", "Format specifier '" + specifier + "'");
            }
            Object item = arguments == null ? null : arguments[index];
            boolean upper = conversion >= 'A' && conversion <= 'Z';
            char kind = upper ? (char) (conversion + 32) : conversion;
            String body;
            if (kind == 'd' || kind == 'o' || kind == 'x') {
                if (precision >= 0) { throw bad("IllegalFormatPrecision", String.valueOf(precision)); }
                if (item == null) {
                    body = "null";
                } else {
                    long value = 0;
                    int bits = 64;
                    if (item instanceof Integer) { value = (Integer) item; bits = 32; }
                    else if (item instanceof Long) { value = (Long) item; }
                    else if (item instanceof Short) { value = (Short) item; bits = 16; }
                    else if (item instanceof Byte) { value = (Byte) item; bits = 8; }
                    else { throw bad("IllegalFormatConversion", conversion + " != " + PccRuntime.className(item)); }
                    if (kind == 'd') {
                        if (alternate) { throw bad("FormatFlagsConversionMismatch", "Conversion = d, Flags = #"); }
                        body = decimal(value, group, plus, space, paren, zero ? width : 0);
                    } else {
                        if (group || plus || space || paren) {
                            throw bad("FormatFlagsConversionMismatch", "Conversion = " + kind);
                        }
                        if (bits < 64) { value &= (1L << bits) - 1; }
                        body = PccText.unsigned(value, kind == 'x' ? 4 : 3);
                        String prefix = !alternate ? "" : kind == 'x' ? "0x" : "0";
                        while (zero && body.length() + prefix.length() < width) { body = "0" + body; }
                        body = prefix + body;
                    }
                }
            } else if (kind == 'c') {
                if (precision >= 0) { throw bad("IllegalFormatPrecision", String.valueOf(precision)); }
                if (item == null) { body = "null"; }
                else if (item instanceof Character) { body = item.toString(); }
                else if (item instanceof Integer) { body = PccText.point((Integer) item); }
                else if (item instanceof Short || item instanceof Byte) {
                    body = PccText.point(((Number) item).intValue());
                }
                else { throw bad("IllegalFormatConversion", conversion + " != " + PccRuntime.className(item)); }
            } else if (kind == 's' || kind == 'b' || kind == 'h') {
                if (kind == 's') { body = String.valueOf(item); }
                else if (kind == 'b') { body = item instanceof Boolean ? item.toString() : item == null ? "false" : "true"; }
                else { body = item == null ? "null" : Integer.toHexString(item.hashCode()); }
                if (precision >= 0 && precision < body.length()) { body = body.substring(0, precision); }
            } else if (item == null) {
                body = "null";
            } else if (kind == 't' && item instanceof Long) {
                throw new InternalError("owned String.format does not implement date conversions");
            } else {
                throw bad("IllegalFormatConversion", conversion + " != " + PccRuntime.className(item));
            }
            if (upper) { body = upper(body); }
            pad(result, body, width, left);
        }
        return result.toString();
    }
    private static String decimal(long value, boolean group, boolean plus, boolean space, boolean paren, int width) {
        String digits = PccText.decimal(value);
        if (value < 0) { digits = digits.substring(1); }
        if (group) {
            StringBuilder grouped = new StringBuilder();
            for (int i = 0; i < digits.length(); i++) {
                if (i != 0 && (digits.length() - i) % 3 == 0) { grouped.append(','); }
                grouped.append(digits.charAt(i));
            }
            digits = grouped.toString();
        }
        String prefix = value < 0 ? paren ? "(" : "-" : plus ? "+" : space ? " " : "";
        String suffix = value < 0 && paren ? ")" : "";
        while (prefix.length() + digits.length() + suffix.length() < width) { digits = "0" + digits; }
        return prefix + digits + suffix;
    }
    private static String upper(String text) {
        char[] units = text.toCharArray();
        for (int i = 0; i < units.length; i++) {
            if (units[i] >= 'a' && units[i] <= 'z') { units[i] -= 32; }
            else if (units[i] >= 128) {
                throw new InternalError("owned String.format does not implement non-ASCII upper case");
            }
        }
        return String.valueOf(units);
    }
    private static void pad(StringBuilder result, String text, int width, boolean left) {
        if (left) { result.append(text); }
        for (int i = text.length(); i < width; i++) { result.append(' '); }
        if (!left) { result.append(text); }
    }
}
"""
SOURCES["java/lang/PccFormatFailure"] = """
package java.lang;
import java.util.IllegalFormatException;
public final class PccFormatFailure extends IllegalFormatException {
    private final String kind;
    PccFormatFailure(String kind, String text) { super(text); this.kind = kind; }
    public String toString() { return "java.util." + kind + "Exception: " + getMessage(); }
}
"""


def _throwable(simple, parent, constructors):
    SOURCES["java/util/" + simple] = "\n".join((
        "package java.util;", "public class " + simple + " extends " + parent + " {",
        *("    public " + simple + "(" + form + ") { super(" + ", ".join(
            item.split(" ")[-1] for item in form.split(", ") if item) + "); }" for form in constructors), "}"))


_throwable("NoSuchElementException", "RuntimeException", ("", "String message", "String message, Throwable cause",
                                                         "Throwable cause"))
_throwable("ConcurrentModificationException", "RuntimeException", ("", "String message", "String message, Throwable cause",
                                                                  "Throwable cause"))
_throwable("IllegalFormatException", "IllegalArgumentException", ("String message",))
_throwable("InputMismatchException", "NoSuchElementException", ("", "String message"))
