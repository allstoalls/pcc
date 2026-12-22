"""Owned java.math.BigInteger for the native object lane.

An independent sign and magnitude implementation: little-endian 32-bit words
without a leading zero word, schoolbook multiplication and normalized long
division. Undeclared operations are explicit gaps.
"""

SOURCES = {}

SOURCES["java/math/BigInteger"] = """
package java.math;
public class BigInteger extends Number implements Comparable<BigInteger> {
    public static final BigInteger ZERO = new BigInteger(0, new int[0]);
    public static final BigInteger ONE = valueOf(1);
    public static final BigInteger TEN = valueOf(10);
    private final int sign;
    private final int[] words;

    private BigInteger(int sign, int[] words) {
        this.words = trim(words);
        this.sign = this.words.length == 0 ? 0 : sign;
    }
    public BigInteger(String text) { this(text, 10); }
    public BigInteger(String text, int radix) {
        int length = text.length();
        if (length == 0) { throw new NumberFormatException("Zero length BigInteger"); }
        if (radix < 2 || radix > 36) { throw new NumberFormatException("Radix out of range"); }
        boolean negative = text.charAt(0) == '-';
        int start = negative || text.charAt(0) == '+' ? 1 : 0;
        if (start == length) { throw new NumberFormatException("Zero length BigInteger"); }
        int[] result = new int[length * 6 / 32 + 2];
        for (int i = start; i < length; i++) {
            char unit = text.charAt(i);
            int digit = unit >= '0' && unit <= '9' ? unit - '0' : unit >= 'a' && unit <= 'z' ? unit - 'a' + 10
                : unit >= 'A' && unit <= 'Z' ? unit - 'A' + 10 : 36;
            if (digit >= radix) { throw new NumberFormatException("For input string: \\"" + text + "\\""); }
            long carry = digit;
            for (int j = 0; j < result.length; j++) {
                carry += (result[j] & 0xffffffffL) * radix;
                result[j] = (int) carry;
                carry >>>= 32;
            }
        }
        this.words = trim(result);
        this.sign = this.words.length == 0 ? 0 : negative ? -1 : 1;
    }
    private static int[] trim(int[] words) {
        int size = words.length;
        while (size > 0 && words[size - 1] == 0) { size--; }
        if (size == words.length) { return words; }
        int[] result = new int[size];
        System.arraycopy(words, 0, result, 0, size);
        return result;
    }
    public static BigInteger valueOf(long value) {
        long magnitude = value < 0 ? -value : value;
        return new BigInteger(value < 0 ? -1 : 1, new int[] {(int) magnitude, (int) (magnitude >>> 32)});
    }

    private static int compare(int[] a, int[] b) {
        if (a.length != b.length) { return a.length < b.length ? -1 : 1; }
        for (int i = a.length - 1; i >= 0; i--) {
            if (a[i] != b[i]) { return (a[i] & 0xffffffffL) < (b[i] & 0xffffffffL) ? -1 : 1; }
        }
        return 0;
    }
    private static int[] sum(int[] a, int[] b) {
        int size = Math.max(a.length, b.length);
        int[] result = new int[size + 1];
        long carry = 0;
        for (int i = 0; i < size; i++) {
            carry += (i < a.length ? a[i] & 0xffffffffL : 0) + (i < b.length ? b[i] & 0xffffffffL : 0);
            result[i] = (int) carry;
            carry >>>= 32;
        }
        result[size] = (int) carry;
        return result;
    }
    private static int[] difference(int[] a, int[] b) {
        int[] result = new int[a.length];
        long borrow = 0;
        for (int i = 0; i < a.length; i++) {
            borrow += (a[i] & 0xffffffffL) - (i < b.length ? b[i] & 0xffffffffL : 0);
            result[i] = (int) borrow;
            borrow >>= 32;
        }
        return result;
    }
    private static int[] product(int[] a, int[] b) {
        int[] result = new int[a.length + b.length];
        for (int i = 0; i < a.length; i++) {
            long carry = 0;
            long factor = a[i] & 0xffffffffL;
            for (int j = 0; j < b.length; j++) {
                carry += factor * (b[j] & 0xffffffffL) + (result[i + j] & 0xffffffffL);
                result[i + j] = (int) carry;
                carry >>>= 32;
            }
            result[i + b.length] = (int) carry;
        }
        return result;
    }
    // Unsigned 64-bit by nonzero 32-bit quotient.
    private static long quotient(long value, long divisor) {
        if (value >= 0) { return value / divisor; }
        long half = (value >>> 1) / divisor << 1;
        return value - half * divisor >= divisor ? half + 1 : half;
    }
    private static int[][] division(int[] a, int[] b) {
        if (compare(a, b) < 0) { return new int[][] {new int[0], a}; }
        int size = b.length;
        if (size == 1) {
            int[] result = new int[a.length];
            long rest = 0;
            long divisor = b[0] & 0xffffffffL;
            for (int i = a.length - 1; i >= 0; i--) {
                long part = rest << 32 | a[i] & 0xffffffffL;
                long digit = quotient(part, divisor);
                result[i] = (int) digit;
                rest = part - digit * divisor;
            }
            return new int[][] {result, {(int) rest}};
        }
        // Normalize so the top divisor bit is set: an estimated digit is then
        // at most two too large and one correction step is enough.
        int shift = Integer.numberOfLeadingZeros(b[size - 1]);
        int[] u = shifted(a, shift);
        int[] v = shifted(b, shift);
        int[] result = new int[a.length - size + 1];
        long top = v[size - 1] & 0xffffffffL;
        long second = v[size - 2] & 0xffffffffL;
        for (int j = a.length - size; j >= 0; j--) {
            long part = (long) u[j + size] << 32 | u[j + size - 1] & 0xffffffffL;
            long digit = quotient(part, top);
            long rest = part - digit * top;
            while (rest >>> 32 == 0 && (digit >>> 32 != 0
                    || above(digit * second, rest << 32 | u[j + size - 2] & 0xffffffffL))) {
                digit--;
                rest += top;
            }
            long borrow = 0;
            long carry = 0;
            for (int i = 0; i < size; i++) {
                carry += (digit & 0xffffffffL) * (v[i] & 0xffffffffL);
                borrow += (u[i + j] & 0xffffffffL) - (carry & 0xffffffffL);
                u[i + j] = (int) borrow;
                borrow >>= 32;
                carry >>>= 32;
            }
            borrow += (u[j + size] & 0xffffffffL) - carry;
            u[j + size] = (int) borrow;
            if (borrow < 0) {
                digit--;
                carry = 0;
                for (int i = 0; i < size; i++) {
                    carry += (u[i + j] & 0xffffffffL) + (v[i] & 0xffffffffL);
                    u[i + j] = (int) carry;
                    carry >>>= 32;
                }
                u[j + size] += (int) carry;
            }
            result[j] = (int) digit;
        }
        int[] rest = new int[size];
        for (int i = 0; i < size; i++) {
            rest[i] = shift == 0 ? u[i] : u[i] >>> shift | u[i + 1] << 32 - shift;
        }
        return new int[][] {result, rest};
    }
    private static boolean above(long a, long b) { return (a ^ 0x8000000000000000L) > (b ^ 0x8000000000000000L); }
    private static int[] shifted(int[] words, int shift) {
        int[] result = new int[words.length + 1];
        int carry = 0;
        for (int i = 0; i < words.length; i++) {
            result[i] = words[i] << shift | carry;
            carry = shift == 0 ? 0 : words[i] >>> 32 - shift;
        }
        result[words.length] = carry;
        return result;
    }

    public int signum() { return sign; }
    public BigInteger negate() { return new BigInteger(-sign, words); }
    public BigInteger abs() { return sign < 0 ? negate() : this; }
    public BigInteger add(BigInteger other) {
        if (other.sign == 0) { return this; }
        if (sign == 0) { return other; }
        if (sign == other.sign) { return new BigInteger(sign, sum(words, other.words)); }
        int order = compare(words, other.words);
        return order == 0 ? ZERO : order > 0 ? new BigInteger(sign, difference(words, other.words))
            : new BigInteger(other.sign, difference(other.words, words));
    }
    public BigInteger subtract(BigInteger other) { return add(other.negate()); }
    public BigInteger multiply(BigInteger other) {
        return new BigInteger(sign * other.sign, product(words, other.words));
    }
    public BigInteger[] divideAndRemainder(BigInteger other) {
        if (other.sign == 0) { throw new ArithmeticException("BigInteger divide by zero"); }
        int[][] parts = division(words, other.words);
        return new BigInteger[] {new BigInteger(sign * other.sign, parts[0]), new BigInteger(sign, parts[1])};
    }
    public BigInteger divide(BigInteger other) { return divideAndRemainder(other)[0]; }
    public BigInteger remainder(BigInteger other) { return divideAndRemainder(other)[1]; }
    public BigInteger mod(BigInteger modulus) {
        if (modulus.sign <= 0) { throw new ArithmeticException("BigInteger: modulus not positive"); }
        BigInteger result = remainder(modulus);
        return result.sign < 0 ? result.add(modulus) : result;
    }
    public BigInteger gcd(BigInteger other) {
        BigInteger a = abs();
        BigInteger b = other.abs();
        while (b.sign != 0) {
            BigInteger rest = a.remainder(b);
            a = b;
            b = rest;
        }
        return a;
    }
    public BigInteger pow(int exponent) {
        if (exponent < 0) { throw new ArithmeticException("Negative exponent"); }
        BigInteger result = ONE;
        BigInteger base = this;
        for (int rest = exponent; rest != 0; rest >>>= 1) {
            if ((rest & 1) != 0) { result = result.multiply(base); }
            if (rest != 1) { base = base.multiply(base); }
        }
        return result;
    }
    public BigInteger modPow(BigInteger exponent, BigInteger modulus) {
        if (modulus.sign <= 0) { throw new ArithmeticException("BigInteger: modulus not positive"); }
        if (exponent.sign < 0) { return modInverse(modulus).modPow(exponent.negate(), modulus); }
        BigInteger result = ONE.mod(modulus);
        BigInteger base = mod(modulus);
        int bits = exponent.bitLength();
        for (int i = bits - 1; i >= 0; i--) {
            result = result.multiply(result).mod(modulus);
            if (exponent.testBit(i)) { result = result.multiply(base).mod(modulus); }
        }
        return result;
    }
    public BigInteger modInverse(BigInteger modulus) {
        if (modulus.sign <= 0) { throw new ArithmeticException("BigInteger: modulus not positive"); }
        BigInteger a = modulus;
        BigInteger b = mod(modulus);
        BigInteger previous = ZERO;
        BigInteger current = ONE;
        while (b.sign != 0) {
            BigInteger[] parts = a.divideAndRemainder(b);
            BigInteger next = previous.subtract(parts[0].multiply(current));
            previous = current;
            current = next;
            a = b;
            b = parts[1];
        }
        if (!a.equals(ONE)) { throw new ArithmeticException("BigInteger not invertible."); }
        return previous.mod(modulus);
    }
    public int bitLength() {
        if (sign == 0) { return 0; }
        int length = words.length * 32 - Integer.numberOfLeadingZeros(words[words.length - 1]);
        if (sign < 0) {
            boolean power = Integer.bitCount(words[words.length - 1]) == 1;
            for (int i = 0; power && i < words.length - 1; i++) { power = words[i] == 0; }
            if (power) { length--; }
        }
        return length;
    }
    // Word `index` of the infinite two's complement representation.
    private int word(int index) {
        if (sign >= 0) { return index < words.length ? words[index] : 0; }
        if (index >= words.length) { return -1; }
        int borrow = 0;
        while (borrow < index && words[borrow] == 0) { borrow++; }
        return borrow == index ? -words[index] : ~words[index];
    }
    public boolean testBit(int bit) {
        if (bit < 0) { throw new ArithmeticException("Negative bit address"); }
        return (word(bit >>> 5) & 1 << (bit & 31)) != 0;
    }
    public int intValue() { return word(0); }
    public long longValue() { return (long) word(1) << 32 | word(0) & 0xffffffffL; }
    public native float floatValue();
    public native double doubleValue();
    public int intValueExact() {
        if (bitLength() > 31) { throw new ArithmeticException("BigInteger out of int range"); }
        return intValue();
    }
    public long longValueExact() {
        if (bitLength() > 63) { throw new ArithmeticException("BigInteger out of long range"); }
        return longValue();
    }
    public BigInteger min(BigInteger other) { return compareTo(other) < 0 ? this : other; }
    public BigInteger max(BigInteger other) { return compareTo(other) > 0 ? this : other; }
    public int compareTo(BigInteger other) {
        if (sign != other.sign) { return sign < other.sign ? -1 : 1; }
        return sign * compare(words, other.words);
    }
    public boolean equals(Object other) {
        return other instanceof BigInteger && compareTo((BigInteger) other) == 0;
    }
    public int hashCode() {
        int result = 0;
        for (int i = words.length - 1; i >= 0; i--) { result = 31 * result + words[i]; }
        return result * sign;
    }
    public String toString() { return toString(10); }
    public String toString(int radix) {
        if (radix < 2 || radix > 36) { radix = 10; }
        if (sign == 0) { return "0"; }
        int digits = 1;
        int chunk = radix;
        while ((long) chunk * radix <= 0x7fffffff) { chunk *= radix; digits++; }
        int[] divisor = new int[] {chunk};
        int[] rest = words;
        String result = "";
        while (rest.length != 0) {
            int[][] parts = division(rest, divisor);
            rest = trim(parts[0]);
            int[] last = trim(parts[1]);
            String text = Integer.toString(last.length == 0 ? 0 : last[0], radix);
            while (rest.length != 0 && text.length() < digits) { text = "0" + text; }
            result = text + result;
        }
        return sign < 0 ? "-" + result : result;
    }
}
"""
