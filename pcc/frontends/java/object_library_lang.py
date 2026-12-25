"""Owned java.lang and java.io definitions for the native object lane.

Java source compiled by the same frontend as the program that uses it, not a
copy of any library and not a claim of complete API coverage. Every overload
of a declared method name is listed: one without a body here is `native`, and
selecting it without an intrinsic is an explicit gap instead of silently
choosing another overload. An undeclared name is a gap as well.
"""

SOURCES = {}

SOURCES["java/lang/Object"] = """
package java.lang;
public class Object {
    public Object() {}
    public boolean equals(Object other) { return this == other; }
    public native int hashCode();
    public String toString() { return PccRuntime.className(this) + "@" + Integer.toHexString(hashCode()); }
    public final native Class<?> getClass();
    protected native Object clone() throws CloneNotSupportedException;
    protected native void finalize() throws Throwable;
    public final native void notify();
    public final native void notifyAll();
    public final native void wait() throws InterruptedException;
    public final native void wait(long timeout) throws InterruptedException;
    public final native void wait(long timeout, int nanos) throws InterruptedException;
}
"""
SOURCES["java/lang/Class"] = """
package java.lang;
public final class Class<T> {
    private Class() {}
    public native String getName();
    public native String getSimpleName();
}
"""

# Services the lowering calls by name; package-private, so no program sees it.
SOURCES["java/lang/PccRuntime"] = """
package java.lang;
final class PccRuntime {
    private static boolean delivering;
    private PccRuntime() {}
    static native String className(Object value);
    static native int identity(Object value);
    static native void write(int descriptor, byte[] bytes, int length);
    static native void halt(int status);
    static native boolean initializing();
    static native int arrayLength(Object value);
    static native boolean sameClass(Object left, Object right);
    static native void copyBytes(Object source, int from, Object target, int to, int count);

    static void nullReference() { throw new NullPointerException(); }
    static void index(int index, int length) {
        throw new ArrayIndexOutOfBoundsException("Index " + index + " out of bounds for length " + length);
    }
    static void division() { throw new ArithmeticException("/ by zero"); }
    static void negativeSize(int size) { throw new NegativeArraySizeException(String.valueOf(size)); }
    static void cast(Object value, String target) {
        String source = className(value);
        String from = origin(source);
        String to = origin(target);
        throw new ClassCastException("class " + source + " cannot be cast to class " + target + " (" + source
            + (from.equals(to) ? " and " + target + " are" + to : " is" + from + "; " + target + " is" + to) + ")");
    }
    private static String origin(String name) {
        int at = 0;
        while (name.charAt(at) == '[') { at++; }
        boolean owned = at > 0 && name.length() == at + 1 || name.startsWith(at > 0 ? "Ljava." : "java.", at);
        return owned ? " in module java.base of loader 'bootstrap'" : " in unnamed module of loader 'app'";
    }
    static void store(Object value) { throw new ArrayStoreException(className(value)); }

    static String text(Object value) {
        if (value == null) { return "null"; }
        String result = value.toString();
        return result == null ? "null" : result;
    }

    static String concat(String left, String right) {
        return (left == null ? "null" : left).concat(right == null ? "null" : right);
    }

    static void print(int descriptor, String text) {
        // A UTF-16 unit needs at most three UTF-8 bytes; an unpaired surrogate
        // is replaced by '?', as the standard encoder does.
        int length = text.length();
        byte[] bytes = new byte[length * 3];
        int size = 0;
        for (int i = 0; i < length; i++) {
            int unit = text.charAt(i);
            if (unit < 0x80) {
                bytes[size++] = (byte) unit;
            } else if (unit < 0x800) {
                bytes[size++] = (byte) (0xc0 | unit >> 6);
                bytes[size++] = (byte) (0x80 | unit & 0x3f);
            } else if (unit < 0xd800 || unit > 0xdfff) {
                bytes[size++] = (byte) (0xe0 | unit >> 12);
                bytes[size++] = (byte) (0x80 | unit >> 6 & 0x3f);
                bytes[size++] = (byte) (0x80 | unit & 0x3f);
            } else if (unit < 0xdc00 && i + 1 < length && text.charAt(i + 1) >= 0xdc00 && text.charAt(i + 1) <= 0xdfff) {
                int point = 0x10000 + ((unit - 0xd800) << 10) + (text.charAt(++i) - 0xdc00);
                bytes[size++] = (byte) (0xf0 | point >> 18);
                bytes[size++] = (byte) (0x80 | point >> 12 & 0x3f);
                bytes[size++] = (byte) (0x80 | point >> 6 & 0x3f);
                bytes[size++] = (byte) (0x80 | point & 0x3f);
            } else {
                bytes[size++] = (byte) '?';
            }
        }
        write(descriptor, bytes, size);
    }

    // An exception reaches here only when the shared walker did not find a
    // handler. The first Java unwind phase still has no catch or finally.
    // End the main thread with this report and exit status 1 (JLS 11.3).
    static void uncaught(Throwable error) {
        if (error == null) { error = new NullPointerException(); }
        if (delivering) {
            print(2, "\\nException: " + className(error)
                + " thrown from the UncaughtExceptionHandler in thread \\"main\\"\\n");
            halt(1);
        }
        delivering = true;
        print(2, "Exception in thread \\"main\\" ");
        String report = "";
        if (initializing() && !(error instanceof Error)) {
            report = report + "java.lang.ExceptionInInitializerError\\nCaused by: ";
        }
        report = report + text(error) + "\\n";
        Throwable cause = error.getCause();
        while (cause != null) {
            report = report + "Caused by: " + text(cause) + "\\n";
            cause = cause.getCause();
        }
        print(2, report);
        halt(1);
    }

    private static String components(Object array) {
        if (array instanceof Object[]) { return "object array[]"; }
        if (array instanceof int[]) { return "int[]"; }
        if (array instanceof byte[]) { return "byte[]"; }
        if (array instanceof char[]) { return "char[]"; }
        if (array instanceof long[]) { return "long[]"; }
        return array instanceof short[] ? "short[]" : "boolean[]";
    }

    static void arraycopy(Object source, int from, Object target, int to, int count) {
        if (source == null || target == null) { throw new NullPointerException(); }
        int sourceLength = arrayLength(source);
        int targetLength = arrayLength(target);
        if (sourceLength < 0 || targetLength < 0) {
            throw new ArrayStoreException("arraycopy: " + (sourceLength < 0 ? "source" : "destination") + " type "
                + className(sourceLength < 0 ? source : target) + " is not an array");
        }
        boolean references = source instanceof Object[];
        if (references != target instanceof Object[] || !references && !sameClass(source, target)) {
            throw new ArrayStoreException("arraycopy: type mismatch: can not copy " + components(source)
                + " into " + components(target));
        }
        if (from < 0 || to < 0 || count < 0 || from > sourceLength - count || to > targetLength - count) {
            throw new ArrayIndexOutOfBoundsException("arraycopy: range of length " + count + " from " + from + " to "
                + to + " is outside arrays of length " + sourceLength + " and " + targetLength);
        }
        if (!references) {
            copyBytes(source, from, target, to, count);
            return;
        }
        Object[] left = (Object[]) source;
        Object[] right = (Object[]) target;
        if (source == target && from < to) {
            for (int i = count - 1; i >= 0; i--) { right[to + i] = left[from + i]; }
        } else {
            for (int i = 0; i < count; i++) { right[to + i] = left[from + i]; }
        }
    }
}
"""

SOURCES["java/lang/CharSequence"] = """
package java.lang;
public interface CharSequence {
    int length();
    char charAt(int index);
    CharSequence subSequence(int start, int end);
    String toString();
}
"""
SOURCES["java/lang/Comparable"] = """
package java.lang;
public interface Comparable<T> { int compareTo(T other); }
"""
SOURCES["java/lang/Runnable"] = """
package java.lang;
public interface Runnable { void run(); }
"""
SOURCES["java/lang/Cloneable"] = "package java.lang; public interface Cloneable {}"
SOURCES["java/io/Serializable"] = "package java.io; public interface Serializable {}"
SOURCES["java/lang/Iterable"] = """
package java.lang;
import java.util.Iterator;
import java.util.function.Consumer;
public interface Iterable<T> {
    Iterator<T> iterator();
    default void forEach(Consumer<? super T> action) {
        if (action == null) { throw new NullPointerException(); }
        for (T item : this) { action.accept(item); }
    }
}
"""

SOURCES["java/lang/String"] = """
package java.lang;
import java.io.Serializable;
public final class String implements Serializable, Comparable<String>, CharSequence {
    private final char[] value;
    private int hash;
    public String() { value = new char[0]; }
    public String(String original) { value = original.value; }
    public String(char[] units) { this(units, 0, units.length); }
    public String(char[] units, int offset, int count) {
        if (offset < 0 || count < 0 || offset > units.length - count) {
            throw new StringIndexOutOfBoundsException("offset " + offset + ", count " + count + ", length "
                + units.length);
        }
        value = new char[count];
        System.arraycopy(units, offset, value, 0, count);
    }
    private String(char[] units, boolean owned) { value = units; }
    static String wrap(char[] units) { return new String(units, true); }

    public int length() { return value.length; }
    public boolean isEmpty() { return value.length == 0; }
    public char charAt(int index) {
        if (index < 0 || index >= value.length) {
            throw new StringIndexOutOfBoundsException(index);
        }
        return value[index];
    }
    public boolean equals(Object other) {
        if (this == other) { return true; }
        if (!(other instanceof String)) { return false; }
        char[] left = value;
        char[] right = ((String) other).value;
        if (left.length != right.length) { return false; }
        for (int i = 0; i < left.length; i++) {
            if (left[i] != right[i]) { return false; }
        }
        return true;
    }
    public int hashCode() {
        int result = hash;
        if (result == 0) {
            for (char unit : value) { result = 31 * result + unit; }
            hash = result;
        }
        return result;
    }
    public int compareTo(String other) {
        char[] left = value;
        char[] right = other.value;
        int limit = left.length < right.length ? left.length : right.length;
        for (int i = 0; i < limit; i++) {
            if (left[i] != right[i]) { return left[i] - right[i]; }
        }
        return left.length - right.length;
    }
    public int indexOf(int point) { return indexOf(point, 0); }
    public int indexOf(int point, int from) {
        if (point > 0xffff) { return indexOf(PccText.point(point), from); }
        for (int i = from < 0 ? 0 : from; i < value.length; i++) {
            if (value[i] == point) { return i; }
        }
        return -1;
    }
    public int indexOf(String text) { return indexOf(text, 0); }
    public int indexOf(String text, int from) {
        int start = from < 0 ? 0 : from;
        if (start > value.length) { start = value.length; }
        for (int i = start; i <= value.length - text.value.length; i++) {
            if (matches(text, i)) { return i; }
        }
        return -1;
    }
    public int lastIndexOf(int point) { return lastIndexOf(point, value.length - 1); }
    public int lastIndexOf(int point, int from) {
        if (point > 0xffff) { return lastIndexOf(PccText.point(point), from); }
        for (int i = from < value.length ? from : value.length - 1; i >= 0; i--) {
            if (value[i] == point) { return i; }
        }
        return -1;
    }
    public int lastIndexOf(String text) { return lastIndexOf(text, value.length); }
    public int lastIndexOf(String text, int from) {
        int last = value.length - text.value.length;
        for (int i = from < last ? from : last; i >= 0; i--) {
            if (matches(text, i)) { return i; }
        }
        return -1;
    }
    private boolean matches(String text, int offset) {
        char[] other = text.value;
        if (offset < 0 || offset > value.length - other.length) { return false; }
        for (int i = 0; i < other.length; i++) {
            if (value[offset + i] != other[i]) { return false; }
        }
        return true;
    }
    public boolean contains(CharSequence text) { return indexOf(text.toString()) >= 0; }
    public boolean startsWith(String prefix) { return matches(prefix, 0); }
    public boolean startsWith(String prefix, int offset) { return matches(prefix, offset); }
    public boolean endsWith(String suffix) { return matches(suffix, value.length - suffix.value.length); }
    public String substring(int start) { return substring(start, value.length); }
    public String substring(int start, int end) {
        if (start < 0 || end > value.length || start > end) {
            throw new StringIndexOutOfBoundsException("begin " + start + ", end " + end + ", length " + value.length);
        }
        return start == 0 && end == value.length ? this : new String(value, start, end - start);
    }
    public CharSequence subSequence(int start, int end) { return substring(start, end); }
    public String concat(String text) {
        if (text.value.length == 0) { return this; }
        char[] units = new char[value.length + text.value.length];
        System.arraycopy(value, 0, units, 0, value.length);
        System.arraycopy(text.value, 0, units, value.length, text.value.length);
        return wrap(units);
    }
    public String replace(char before, char after) {
        if (before == after || indexOf(before) < 0) { return this; }
        char[] units = toCharArray();
        for (int i = 0; i < units.length; i++) {
            if (units[i] == before) { units[i] = after; }
        }
        return wrap(units);
    }
    public String replace(CharSequence before, CharSequence after) {
        String target = before.toString();
        String text = after.toString();
        StringBuilder result = new StringBuilder();
        int start = 0;
        int step = target.length() == 0 ? 1 : target.length();
        int found = indexOf(target);
        if (found < 0) { return this; }
        while (found >= 0) {
            result.append(this, start, found).append(text);
            start = found;
            if (target.length() == 0) {
                if (found == value.length) { break; }
                result.append(value[found]);
            }
            start = found + step;
            found = indexOf(target, start);
            if (start > value.length - target.length() && target.length() != 0) { break; }
        }
        if (start < value.length) { result.append(this, start, value.length); }
        return result.toString();
    }
    public String trim() {
        int start = 0;
        int end = value.length;
        while (start < end && value[start] <= ' ') { start++; }
        while (start < end && value[end - 1] <= ' ') { end--; }
        return substring(start, end);
    }
    public String repeat(int count) {
        if (count < 0) { throw new IllegalArgumentException("count is negative: " + count); }
        StringBuilder result = new StringBuilder(count * value.length);
        for (int i = 0; i < count; i++) { result.append(this); }
        return result.toString();
    }
    public char[] toCharArray() {
        char[] units = new char[value.length];
        System.arraycopy(value, 0, units, 0, units.length);
        return units;
    }
    public String toString() { return this; }

    public static String join(CharSequence separator, CharSequence... parts) {
        StringBuilder result = new StringBuilder();
        String between = separator.toString();
        for (int i = 0; i < parts.length; i++) {
            if (i != 0) { result.append(between); }
            result.append(parts[i]);
        }
        return result.toString();
    }
    public static String join(CharSequence separator, Iterable<? extends CharSequence> parts) {
        StringBuilder result = new StringBuilder();
        String between = separator.toString();
        boolean first = true;
        for (CharSequence part : parts) {
            if (!first) { result.append(between); }
            first = false;
            result.append(part);
        }
        return result.toString();
    }
    public static String format(String format, Object... arguments) { return PccFormat.text(format, arguments); }

    public static String valueOf(Object item) { return PccRuntime.text(item); }
    public static String valueOf(char[] units) { return new String(units); }
    public static String valueOf(char[] units, int offset, int count) { return new String(units, offset, count); }
    public static String valueOf(boolean item) { return item ? "true" : "false"; }
    public static String valueOf(char item) { return wrap(new char[] {item}); }
    public static String valueOf(int item) { return PccText.decimal(item); }
    public static String valueOf(long item) { return PccText.decimal(item); }
    public static native String valueOf(float item);
    public static native String valueOf(double item);
}
"""

SOURCES["java/lang/PccText"] = """
package java.lang;
final class PccText {
    private PccText() {}
    static String point(int point) {
        if (point < 0x10000) { return String.valueOf((char) point); }
        int rest = point - 0x10000;
        return String.wrap(new char[] {(char) (0xd800 + (rest >> 10)), (char) (0xdc00 + (rest & 0x3ff))});
    }
    static String decimal(long value) { return radix(value, 10); }
    static String radix(long value, int radix) {
        if (radix < 2 || radix > 36) { radix = 10; }
        char[] units = new char[65];
        int start = 65;
        // Work with nonpositive values so Long.MIN_VALUE needs no special case.
        long rest = value < 0 ? value : -value;
        do {
            int digit = (int) -(rest % radix);
            units[--start] = (char) (digit < 10 ? '0' + digit : 'a' + digit - 10);
            rest /= radix;
        } while (rest != 0);
        if (value < 0) { units[--start] = '-'; }
        return new String(units, start, 65 - start);
    }
    static String unsigned(long value, int shift) {
        char[] units = new char[64];
        int start = 64;
        do {
            int digit = (int) value & (1 << shift) - 1;
            units[--start] = (char) (digit < 10 ? '0' + digit : 'a' + digit - 10);
            value >>>= shift;
        } while (value != 0);
        return new String(units, start, 64 - start);
    }
    static int digit(char unit, int radix) {
        int digit = unit >= '0' && unit <= '9' ? unit - '0' : unit >= 'a' && unit <= 'z' ? unit - 'a' + 10
            : unit >= 'A' && unit <= 'Z' ? unit - 'A' + 10 : -1;
        return digit < radix ? digit : -1;
    }
    static long parse(String text, int radix, long minimum, long maximum) {
        if (text == null) { throw new NumberFormatException("Cannot parse null string"); }
        if (radix < 2 || radix > 36) { throw new NumberFormatException("radix " + radix + " out of range"); }
        int length = text.length();
        boolean negative = length > 0 && text.charAt(0) == '-';
        int start = negative || length > 0 && text.charAt(0) == '+' ? 1 : 0;
        long limit = negative ? minimum : -maximum;
        long result = 0;
        boolean valid = start < length;
        for (int i = start; valid && i < length; i++) {
            int digit = digit(text.charAt(i), radix);
            if (digit < 0 || result < limit / radix) {
                valid = false;
            } else {
                result *= radix;
                if (result < limit + digit) { valid = false; } else { result -= digit; }
            }
        }
        if (!valid) {
            throw new NumberFormatException("For input string: \\"" + text + "\\""
                + (radix == 10 ? "" : " under radix " + radix));
        }
        return negative ? result : -result;
    }
}
"""

SOURCES["java/lang/StringBuilder"] = """
package java.lang;
import java.io.Serializable;
public final class StringBuilder implements Serializable, Comparable<StringBuilder>, CharSequence {
    private char[] units;
    private int size;
    public StringBuilder() { units = new char[16]; }
    public StringBuilder(int capacity) { units = new char[capacity]; }
    public StringBuilder(String text) { units = new char[text.length() + 16]; append(text); }
    public StringBuilder(CharSequence text) { units = new char[text.length() + 16]; append(text); }
    private void reserve(int extra) {
        if (extra > units.length - size) {
            int capacity = units.length * 2 + 2;
            if (capacity - size < extra) { capacity = size + extra; }
            char[] grown = new char[capacity];
            System.arraycopy(units, 0, grown, 0, size);
            units = grown;
        }
    }
    public void ensureCapacity(int capacity) { if (capacity > size) { reserve(capacity - size); } }
    public int capacity() { return units.length; }
    public int length() { return size; }
    private void check(int index) {
        if (index < 0 || index >= size) {
            throw new StringIndexOutOfBoundsException("index " + index + ", length " + size);
        }
    }
    private void range(int start, int end, int length) {
        if (start < 0 || end > length || start > end) {
            throw new StringIndexOutOfBoundsException("start " + start + ", end " + end + ", length " + length);
        }
    }
    public char charAt(int index) { check(index); return units[index]; }
    public void setCharAt(int index, char unit) { check(index); units[index] = unit; }
    public void setLength(int length) {
        if (length < 0) { throw new StringIndexOutOfBoundsException(length); }
        if (length > size) {
            reserve(length - size);
            for (int i = size; i < length; i++) { units[i] = 0; }
        }
        size = length;
    }
    public StringBuilder append(Object item) { return append(String.valueOf(item)); }
    public StringBuilder append(String text) {
        if (text == null) { text = "null"; }
        int length = text.length();
        reserve(length);
        for (int i = 0; i < length; i++) { units[size + i] = text.charAt(i); }
        size += length;
        return this;
    }
    public StringBuilder append(CharSequence text) {
        return text == null ? append("null") : append(text, 0, text.length());
    }
    public StringBuilder append(CharSequence text, int start, int end) {
        CharSequence source = text == null ? "null" : text;
        range(start, end, source.length());
        reserve(end - start);
        for (int i = start; i < end; i++) { units[size++] = source.charAt(i); }
        return this;
    }
    public StringBuilder append(char[] text) { return append(text, 0, text.length); }
    public StringBuilder append(char[] text, int offset, int count) {
        range(offset, offset + count, text.length);
        reserve(count);
        System.arraycopy(text, offset, units, size, count);
        size += count;
        return this;
    }
    public StringBuilder append(boolean item) { return append(item ? "true" : "false"); }
    public StringBuilder append(char unit) { reserve(1); units[size++] = unit; return this; }
    public StringBuilder append(int item) { return append(PccText.decimal(item)); }
    public StringBuilder append(long item) { return append(PccText.decimal(item)); }
    public native StringBuilder append(float item);
    public native StringBuilder append(double item);
    public StringBuilder delete(int start, int end) {
        int last = end > size ? size : end;
        range(start, last, size);
        System.arraycopy(units, last, units, start, size - last);
        size -= last - start;
        return this;
    }
    public StringBuilder deleteCharAt(int index) { check(index); return delete(index, index + 1); }
    public StringBuilder reverse() {
        boolean surrogates = false;
        for (int i = 0, j = size - 1; i <= j; i++, j--) {
            char left = units[i];
            char right = units[j];
            units[i] = right;
            units[j] = left;
            surrogates = surrogates || left >= 0xd800 && left <= 0xdfff || right >= 0xd800 && right <= 0xdfff;
        }
        if (surrogates) {
            for (int i = 0; i < size - 1; i++) {
                char low = units[i];
                char high = units[i + 1];
                if (low >= 0xdc00 && low <= 0xdfff && high >= 0xd800 && high <= 0xdbff) {
                    units[i++] = high;
                    units[i] = low;
                }
            }
        }
        return this;
    }
    public int indexOf(String text) { return toString().indexOf(text); }
    public int indexOf(String text, int from) { return toString().indexOf(text, from); }
    public int lastIndexOf(String text) { return toString().lastIndexOf(text); }
    public int lastIndexOf(String text, int from) { return toString().lastIndexOf(text, from); }
    public String substring(int start) { return substring(start, size); }
    public String substring(int start, int end) { range(start, end, size); return new String(units, start, end - start); }
    public CharSequence subSequence(int start, int end) { return substring(start, end); }
    public int compareTo(StringBuilder other) { return toString().compareTo(other.toString()); }
    public String toString() { return new String(units, 0, size); }
}
"""

SOURCES["java/lang/Number"] = """
package java.lang;
import java.io.Serializable;
public abstract class Number implements Serializable {
    public Number() {}
    public abstract int intValue();
    public abstract long longValue();
    public abstract float floatValue();
    public abstract double doubleValue();
    public byte byteValue() { return (byte) intValue(); }
    public short shortValue() { return (short) intValue(); }
}
"""


def _integral(name, primitive, bits):
    """Byte, Short, Integer and Long share one definition (JLS 5.1.7, 4.2.1)."""
    parse = "int" if bits < 64 else "long"
    minimum = "(" + primitive + ") " + {8: "-128", 16: "-32768", 32: "0x80000000", 64: "0x8000000000000000L"}[bits]
    maximum = "(" + primitive + ") " + {8: "127", 16: "32767", 32: "0x7fffffff", 64: "0x7fffffffffffffffL"}[bits]
    hashed = "(int) (item ^ item >>> 32)" if bits == 64 else "item"
    compare = "item < other ? -1 : item == other ? 0 : 1" if bits >= 32 else "item - other"
    parser = name if bits != 32 else "Int"
    parts = ["package java.lang;",
             "public final class " + name + " extends Number implements Comparable<" + name + "> {",
             "    public static final " + primitive + " MIN_VALUE = " + minimum + ";",
             "    public static final " + primitive + " MAX_VALUE = " + maximum + ";",
             "    public static final int SIZE = " + str(bits) + ";",
             "    public static final int BYTES = " + str(bits // 8) + ";",
             "    private static final " + name + "[] CACHE = cache();",
             "    private final " + primitive + " value;",
             "    private static " + name + "[] cache() {",
             "        " + name + "[] result = new " + name + "[256];",
             "        for (int i = 0; i < 256; i++) { result[i] = new " + name + "((" + primitive + ") (i - 128)); }",
             "        return result;",
             "    }",
             "    public " + name + "(" + primitive + " value) { this.value = value; }",
             "    public " + name + "(String text) { this.value = parse" + parser + "(text, 10); }",
             "    public static " + name + " valueOf(" + primitive + " item) {",
             "        return item >= -128 && item <= 127 ? CACHE[(int) item + 128] : new " + name + "(item);",
             "    }",
             "    public static " + name + " valueOf(String text) { return valueOf(parse" + parser + "(text, 10)); }",
             "    public static " + name + " valueOf(String text, int radix) {",
             "        return valueOf(parse" + parser + "(text, radix));",
             "    }",
             "    public static " + primitive + " parse" + parser + "(String text) { return parse" + parser
             + "(text, 10); }",
             "    public static " + primitive + " parse" + parser + "(String text, int radix) {",
             "        return (" + primitive + ") PccText.parse(text, radix, MIN_VALUE, MAX_VALUE);",
             "    }"]
    for target in ("byte", "short", "int", "long", "float", "double"):
        parts.append("    public " + target + " " + target + "Value() { return (" + target + ") value; }")
    parts += ["    public String toString() { return PccText.decimal(value); }",
              "    public static String toString(" + primitive + " item) { return PccText.decimal(item); }",
              "    public int hashCode() { return hashCode(value); }",
              "    public static int hashCode(" + primitive + " item) { return " + hashed + "; }",
              "    public boolean equals(Object other) {",
              "        return other instanceof " + name + " && value == ((" + name + ") other).value;",
              "    }",
              "    public int compareTo(" + name + " other) { return compare(value, other.value); }",
              "    public static int compare(" + primitive + " item, " + primitive + " other) { return "
              + compare + "; }"]
    if bits >= 32:
        top = str(bits - 1)
        mask = {32: ("0x55555555", "0x33333333", "0x0f0f0f0f", "0x01010101", "24"),
                64: ("0x5555555555555555L", "0x3333333333333333L", "0x0f0f0f0f0f0f0f0fL",
                     "0x0101010101010101L", "56")}[bits]
        unsigned = "item" if bits == 64 else "item & 0xffffffffL"
        one = "1" if bits == 32 else "1L"
        parts += [
            "    public static String toString(" + primitive + " item, int radix) { return PccText.radix(item, radix); }",
            "    public static String toHexString(" + primitive + " item) { return PccText.unsigned(" + unsigned + ", 4); }",
            "    public static String toOctalString(" + primitive + " item) { return PccText.unsigned(" + unsigned + ", 3); }",
            "    public static String toBinaryString(" + primitive + " item) { return PccText.unsigned(" + unsigned + ", 1); }",
            "    public static int signum(" + primitive + " item) { return item > 0 ? 1 : item < 0 ? -1 : 0; }",
            "    public static " + primitive + " sum(" + primitive + " a, " + primitive + " b) { return a + b; }",
            "    public static " + primitive + " max(" + primitive + " a, " + primitive + " b) { return a >= b ? a : b; }",
            "    public static " + primitive + " min(" + primitive + " a, " + primitive + " b) { return a <= b ? a : b; }",
            "    public static int bitCount(" + primitive + " item) {",
            "        item = item - (item >>> 1 & " + mask[0] + ");",
            "        item = (item & " + mask[1] + ") + (item >>> 2 & " + mask[1] + ");",
            "        return (int) ((item + (item >>> 4) & " + mask[2] + ") * " + mask[3] + " >>> " + mask[4] + ");",
            "    }",
            "    public static int numberOfTrailingZeros(" + primitive + " item) {",
            "        return bitCount((item & -item) - 1);",
            "    }",
            "    public static int numberOfLeadingZeros(" + primitive + " item) {",
            "        int count = 0;",
            "        while (count < " + str(bits) + " && item >= 0) { item <<= 1; count++; }",
            "        return count;" if bits == 32 else "        return count;",
            "    }",
            "    public static " + primitive + " lowestOneBit(" + primitive + " item) { return item & -item; }",
            "    public static " + primitive + " highestOneBit(" + primitive + " item) {",
            "        return item == 0 ? 0 : " + one + " << " + top + " - numberOfLeadingZeros(item);",
            "    }",
            "    public static " + primitive + " rotateLeft(" + primitive + " item, int distance) {",
            "        return item << distance | item >>> -distance;",
            "    }",
            "    public static " + primitive + " rotateRight(" + primitive + " item, int distance) {",
            "        return item >>> distance | item << -distance;",
            "    }",
            "    public static " + primitive + " reverse(" + primitive + " item) {",
            "        " + primitive + " result = 0;",
            "        for (int i = 0; i < " + str(bits) + "; i++) { result = result << 1 | item & 1; item >>>= 1; }",
            "        return result;",
            "    }"]
    parts.append("}")
    assert parse in ("int", "long")
    return "\n".join(parts)


for _name, _primitive, _bits in (("Byte", "byte", 8), ("Short", "short", 16), ("Integer", "int", 32), ("Long", "long", 64)):
    SOURCES["java/lang/" + _name] = _integral(_name, _primitive, _bits)

SOURCES["java/lang/Boolean"] = """
package java.lang;
import java.io.Serializable;
public final class Boolean implements Serializable, Comparable<Boolean> {
    public static final Boolean TRUE = new Boolean(true);
    public static final Boolean FALSE = new Boolean(false);
    private final boolean value;
    public Boolean(boolean value) { this.value = value; }
    public Boolean(String text) { this(parseBoolean(text)); }
    public static Boolean valueOf(boolean item) { return item ? TRUE : FALSE; }
    public static Boolean valueOf(String text) { return valueOf(parseBoolean(text)); }
    public static boolean parseBoolean(String text) {
        if (text == null || text.length() != 4) { return false; }
        for (int i = 0; i < 4; i++) {
            if ((text.charAt(i) | 0x20) != "true".charAt(i)) { return false; }
        }
        return true;
    }
    public boolean booleanValue() { return value; }
    public String toString() { return value ? "true" : "false"; }
    public static String toString(boolean item) { return item ? "true" : "false"; }
    public int hashCode() { return hashCode(value); }
    public static int hashCode(boolean item) { return item ? 1231 : 1237; }
    public boolean equals(Object other) { return other instanceof Boolean && value == ((Boolean) other).value; }
    public int compareTo(Boolean other) { return compare(value, other.value); }
    public static int compare(boolean a, boolean b) { return a == b ? 0 : a ? 1 : -1; }
    public static boolean logicalAnd(boolean a, boolean b) { return a & b; }
    public static boolean logicalOr(boolean a, boolean b) { return a | b; }
    public static boolean logicalXor(boolean a, boolean b) { return a ^ b; }
}
"""
SOURCES["java/lang/Character"] = """
package java.lang;
import java.io.Serializable;
public final class Character implements Serializable, Comparable<Character> {
    public static final char MIN_VALUE = 0;
    public static final char MAX_VALUE = 0xffff;
    private static final Character[] CACHE = cache();
    private final char value;
    private static Character[] cache() {
        Character[] result = new Character[128];
        for (int i = 0; i < 128; i++) { result[i] = new Character((char) i); }
        return result;
    }
    public Character(char value) { this.value = value; }
    public static Character valueOf(char item) { return item < 128 ? CACHE[item] : new Character(item); }
    public char charValue() { return value; }
    public String toString() { return String.valueOf(value); }
    public static String toString(char item) { return String.valueOf(item); }
    public static String toString(int point) { return PccText.point(point); }
    public int hashCode() { return value; }
    public static int hashCode(char item) { return item; }
    public boolean equals(Object other) { return other instanceof Character && value == ((Character) other).value; }
    public int compareTo(Character other) { return value - other.value; }
    public static int compare(char a, char b) { return a - b; }
}
"""
# Values of these types cannot be created yet: their text needs owned
# binary-to-decimal conversion. The raw-bit conversions are intrinsics.
for _name, _primitive, _bits, _whole in (("Float", "float", "floatToRawIntBits", "int"),
                                         ("Double", "double", "doubleToRawLongBits", "long")):
    SOURCES["java/lang/" + _name] = "\n".join((
        "package java.lang;",
        "public final class " + _name + " extends Number implements Comparable<" + _name + "> {",
        "    public static final " + _primitive + " POSITIVE_INFINITY = 1.0"
        + ("f" if _primitive == "float" else "") + " / 0.0" + ("f" if _primitive == "float" else "") + ";",
        "    public static final " + _primitive + " NEGATIVE_INFINITY = -POSITIVE_INFINITY;",
        "    public static final " + _primitive + " NaN = POSITIVE_INFINITY - POSITIVE_INFINITY;",
        "    private final " + _primitive + " value;",
        "    private " + _name + "(" + _primitive + " value) { this.value = value; }",
        "    public static native " + _whole + " " + _bits + "(" + _primitive + " item);",
        "    public static native " + _primitive + " " + _whole + "BitsTo" + _name + "(" + _whole + " bits);",
        "    public static boolean isNaN(" + _primitive + " item) { return item != item; }",
        "    public static boolean isInfinite(" + _primitive + " item) {",
        "        return item == POSITIVE_INFINITY || item == NEGATIVE_INFINITY;",
        "    }",
        "    public boolean isNaN() { return value != value; }",
        "    public boolean isInfinite() { return isInfinite(value); }",
        "    public static native String toString(" + _primitive + " item);",
        "    public int intValue() { return (int) value; }",
        "    public long longValue() { return (long) value; }",
        "    public float floatValue() { return (float) value; }",
        "    public double doubleValue() { return value; }",
        "    public static int compare(" + _primitive + " a, " + _primitive + " b) {",
        "        if (a < b) { return -1; }",
        "        if (a > b) { return 1; }",
        "        " + _whole + " left = a != a ? " + _bits + "(NaN) : " + _bits + "(a);",
        "        " + _whole + " right = b != b ? " + _bits + "(NaN) : " + _bits + "(b);",
        "        return left == right ? 0 : a != a || b == b && left > right ? 1 : -1;",
        "    }",
        "    public int compareTo(" + _name + " other) { return compare(value, other.value); }",
        "}"))

SOURCES["java/lang/Math"] = """
package java.lang;
public final class Math {
    public static final double E = 2.718281828459045;
    public static final double PI = 3.141592653589793;
    private Math() {}
    public static int abs(int item) { return item < 0 ? -item : item; }
    public static long abs(long item) { return item < 0 ? -item : item; }
    public static float abs(float item) { return Float.intBitsToFloat(Float.floatToRawIntBits(item) & 0x7fffffff); }
    public static double abs(double item) {
        return Double.longBitsToDouble(Double.doubleToRawLongBits(item) & 0x7fffffffffffffffL);
    }
    public static int max(int a, int b) { return a >= b ? a : b; }
    public static long max(long a, long b) { return a >= b ? a : b; }
    public static float max(float a, float b) {
        return a != a ? a : a == 0 && b == 0 && Float.floatToRawIntBits(a) != 0 ? b : a >= b ? a : b;
    }
    public static double max(double a, double b) {
        return a != a ? a : a == 0 && b == 0 && Double.doubleToRawLongBits(a) != 0 ? b : a >= b ? a : b;
    }
    public static int min(int a, int b) { return a <= b ? a : b; }
    public static long min(long a, long b) { return a <= b ? a : b; }
    public static float min(float a, float b) {
        return a != a ? a : a == 0 && b == 0 && Float.floatToRawIntBits(b) != 0 ? b : a <= b ? a : b;
    }
    public static double min(double a, double b) {
        return a != a ? a : a == 0 && b == 0 && Double.doubleToRawLongBits(b) != 0 ? b : a <= b ? a : b;
    }
    // One result bit per step over an integer significand, with one extra bit
    // and a sticky remainder for the correctly rounded IEEE 754 result.
    public static double sqrt(double item) {
        if (item != item || item == 0 || item == Double.POSITIVE_INFINITY) { return item; }
        if (item < 0) { return Double.NaN; }
        long bits = Double.doubleToRawLongBits(item);
        int exponent = (int) (bits >>> 52);
        long rest = bits & 0xfffffffffffffL;
        if (exponent == 0) {
            int shift = Long.numberOfLeadingZeros(rest) - 11;
            rest <<= shift;
            exponent = 1 - shift;
        } else {
            rest |= 0x10000000000000L;
        }
        exponent -= 1023;
        if ((exponent & 1) != 0) { rest <<= 1; }
        exponent >>= 1;
        rest <<= 1;
        long root = 0;
        long twice = 0;
        for (long bit = 0x20000000000000L; bit != 0; bit >>= 1) {
            long trial = twice + bit;
            if (trial <= rest) {
                twice = trial + bit;
                rest -= trial;
                root += bit;
            }
            rest <<= 1;
        }
        if (rest != 0) { root += root & 1; }
        return Double.longBitsToDouble(((long) (exponent + 1022) << 52) + (root >> 1));
    }
    public static int floorDiv(int a, int b) { int q = a / b; return (a ^ b) < 0 && q * b != a ? q - 1 : q; }
    public static long floorDiv(long a, int b) { return floorDiv(a, (long) b); }
    public static long floorDiv(long a, long b) { long q = a / b; return (a ^ b) < 0 && q * b != a ? q - 1 : q; }
    public static int floorMod(int a, int b) { int r = a % b; return r != 0 && (r ^ b) < 0 ? r + b : r; }
    public static int floorMod(long a, int b) { return (int) floorMod(a, (long) b); }
    public static long floorMod(long a, long b) { long r = a % b; return r != 0 && (r ^ b) < 0 ? r + b : r; }
    public static int addExact(int a, int b) {
        int r = a + b;
        if (((a ^ r) & (b ^ r)) < 0) { throw new ArithmeticException("integer overflow"); }
        return r;
    }
    public static long addExact(long a, long b) {
        long r = a + b;
        if (((a ^ r) & (b ^ r)) < 0) { throw new ArithmeticException("long overflow"); }
        return r;
    }
    public static int subtractExact(int a, int b) {
        int r = a - b;
        if (((a ^ b) & (a ^ r)) < 0) { throw new ArithmeticException("integer overflow"); }
        return r;
    }
    public static long subtractExact(long a, long b) {
        long r = a - b;
        if (((a ^ b) & (a ^ r)) < 0) { throw new ArithmeticException("long overflow"); }
        return r;
    }
    public static int multiplyExact(int a, int b) {
        long r = (long) a * b;
        if ((int) r != r) { throw new ArithmeticException("integer overflow"); }
        return (int) r;
    }
    public static long multiplyExact(long a, int b) { return multiplyExact(a, (long) b); }
    public static long multiplyExact(long a, long b) {
        long r = a * b;
        if (a != 0 && (r / a != b || a == -1 && b == Long.MIN_VALUE)) {
            throw new ArithmeticException("long overflow");
        }
        return r;
    }
    public static int toIntExact(long item) {
        if ((int) item != item) { throw new ArithmeticException("integer overflow"); }
        return (int) item;
    }
}
"""

SOURCES["java/lang/System"] = """
package java.lang;
import java.io.PrintStream;
public final class System {
    public static final PrintStream out = PrintStream.standard$(1);
    public static final PrintStream err = PrintStream.standard$(2);
    private System() {}
    public static void arraycopy(Object source, int from, Object target, int to, int count) {
        PccRuntime.arraycopy(source, from, target, to, count);
    }
    public static int identityHashCode(Object item) { return item == null ? 0 : PccRuntime.identity(item); }
    public static String lineSeparator() { return "\\n"; }
    public static void exit(int status) { PccRuntime.halt(status); }
}
"""
SOURCES["java/lang/PccOutput"] = """
package java.lang;
public final class PccOutput {
    private PccOutput() {}
    public static void print(int descriptor, String text) { PccRuntime.print(descriptor, text); }
}
"""
SOURCES["java/io/PrintStream"] = """
package java.io;
public class PrintStream {
    private final int descriptor;
    PrintStream(int descriptor) { this.descriptor = descriptor; }
    public static PrintStream standard$(int descriptor) { return new PrintStream(descriptor); }
    private void write(String text) { PccOutput.print(descriptor, text); }
    public void flush() {}
    public void print(boolean item) { write(item ? "true" : "false"); }
    public void print(char item) { write(String.valueOf(item)); }
    public void print(int item) { write(String.valueOf(item)); }
    public void print(long item) { write(String.valueOf(item)); }
    public native void print(float item);
    public native void print(double item);
    public void print(char[] item) { write(String.valueOf(item)); }
    public void print(String item) { write(item == null ? "null" : item); }
    public void print(Object item) { write(String.valueOf(item)); }
    public void println() { write("\\n"); }
    public void println(boolean item) { write(item ? "true\\n" : "false\\n"); }
    public void println(char item) { write(item + "\\n"); }
    public void println(int item) { write(item + "\\n"); }
    public void println(long item) { write(item + "\\n"); }
    public native void println(float item);
    public native void println(double item);
    public void println(char[] item) { write(String.valueOf(item) + "\\n"); }
    public void println(String item) { write(item + "\\n"); }
    public void println(Object item) { write(String.valueOf(item) + "\\n"); }
    public PrintStream printf(String format, Object... arguments) {
        write(String.format(format, arguments));
        return this;
    }
    public PrintStream format(String format, Object... arguments) { return printf(format, arguments); }
}
"""

SOURCES["java/lang/Throwable"] = """
package java.lang;
import java.io.Serializable;
public class Throwable implements Serializable {
    private String message;
    private Throwable cause;
    private boolean caused;
    public Throwable() {}
    public Throwable(String message) { this.message = message; }
    public Throwable(String message, Throwable cause) {
        this.message = message;
        this.cause = cause;
        this.caused = true;
    }
    public Throwable(Throwable cause) { this(cause == null ? null : cause.toString(), cause); }
    protected Throwable(String message, Throwable cause, boolean suppression, boolean trace) { this(message, cause); }
    public String getMessage() { return message; }
    public String getLocalizedMessage() { return getMessage(); }
    public Throwable getCause() { return cause; }
    public Throwable initCause(Throwable cause) {
        if (caused) { throw new IllegalStateException("Can't overwrite cause", this); }
        if (cause == this) { throw new IllegalArgumentException("Self-causation not permitted", this); }
        this.cause = cause;
        this.caused = true;
        return this;
    }
    public String toString() {
        String text = getLocalizedMessage();
        String name = PccRuntime.className(this);
        return text == null ? name : name + ": " + text;
    }
}
"""

_FULL = ("", "String message", "String message, Throwable cause", "Throwable cause")
_WIDE = _FULL + ("protected String message, Throwable cause, boolean suppression, boolean trace",)


def _throwable(name, parent, forms=("", "String message"), extra=""):
    package, _, simple = name.rpartition("/")
    lines = ["package " + package.replace("/", ".") + ";", "public class " + simple + " extends " + parent + " {"]
    for form in forms:
        modifier = "public"
        if form.startswith("protected "):
            modifier, form = "protected", form[len("protected "):]
        names = ", ".join(item.split(" ")[-1] for item in form.split(", ")) if form else ""
        lines.append("    " + modifier + " " + simple + "(" + form + ") { super(" + names + "); }")
    SOURCES[name] = "\n".join(lines + ([extra] if extra else []) + ["}"])


_throwable("java/lang/Exception", "Throwable", _WIDE)
_throwable("java/lang/RuntimeException", "Exception", _WIDE)
_throwable("java/lang/Error", "Throwable", _WIDE)
_throwable("java/lang/IllegalArgumentException", "RuntimeException", _FULL)
_throwable("java/lang/IllegalStateException", "RuntimeException", _FULL)
_throwable("java/lang/UnsupportedOperationException", "RuntimeException", _FULL)
_throwable("java/lang/ArithmeticException", "RuntimeException")
_throwable("java/lang/ArrayStoreException", "RuntimeException")
_throwable("java/lang/ClassCastException", "RuntimeException")
_throwable("java/lang/NegativeArraySizeException", "RuntimeException")
_throwable("java/lang/NullPointerException", "RuntimeException")
_throwable("java/lang/NumberFormatException", "IllegalArgumentException")
for _name, _parent, _text in (("Index", "RuntimeException", "Index"), ("ArrayIndex", "IndexOutOfBoundsException",
                                                                       "Array index"),
                              ("StringIndex", "IndexOutOfBoundsException", "String index")):
    _throwable("java/lang/" + _name + "OutOfBoundsException", _parent, extra=(
        "    public " + _name + "OutOfBoundsException(int index) { super(\"" + _text + " out of range: \" + index); }"))
_throwable("java/lang/LinkageError", "Error", _FULL[:3])
_throwable("java/lang/ExceptionInInitializerError", "LinkageError", extra=(
    "    public ExceptionInInitializerError(Throwable cause) { super(null, cause); }"))
_throwable("java/lang/VirtualMachineError", "Error", _FULL)
SOURCES["java/lang/VirtualMachineError"] = SOURCES["java/lang/VirtualMachineError"].replace(
    "public class", "public abstract class")
_throwable("java/lang/InternalError", "VirtualMachineError", _FULL)
_throwable("java/lang/InterruptedException", "Exception")
_throwable("java/lang/CloneNotSupportedException", "Exception")
_throwable("java/io/IOException", "Exception", _FULL)
SOURCES["java/lang/AssertionError"] = """
package java.lang;
public class AssertionError extends Error {
    public AssertionError() {}
    private AssertionError(String text) { super(text); }
    public AssertionError(Object detail) {
        this(String.valueOf(detail));
        if (detail instanceof Throwable) { initCause((Throwable) detail); }
    }
    public AssertionError(boolean detail) { this(String.valueOf(detail)); }
    public AssertionError(char detail) { this(String.valueOf(detail)); }
    public AssertionError(int detail) { this(String.valueOf(detail)); }
    public AssertionError(long detail) { this(String.valueOf(detail)); }
    public AssertionError(String message, Throwable cause) { super(message, cause); }
}
"""
