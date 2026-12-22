package features;

import java.math.BigInteger;

/** Exact integers: signs, division, powers and radix conversion. */
public class BigIntegers {
    static BigInteger factorial(int n) {
        BigInteger r = BigInteger.ONE;
        for (int i = 2; i <= n; i++) { r = r.multiply(BigInteger.valueOf(i)); }
        return r;
    }

    public static void run() {
        BigInteger f = factorial(45);
        System.out.println(f + " " + f.bitLength() + " " + f.negate().hashCode() + " " + f.signum());
        BigInteger m = new BigInteger("-123456789012345678901234567890"), k = BigInteger.valueOf(-987654321987L);
        System.out.println(m.add(k) + " " + m.subtract(k) + " " + m.multiply(k) + " " + m.divide(k) + " " + m.remainder(k));
        System.out.println(m.mod(BigInteger.valueOf(97)) + " " + m.compareTo(k) + " " + m.equals(new BigInteger("-123456789012345678901234567890"))
            + " " + m.toString(16) + " " + m.longValue() + " " + m.intValue() + " " + m.abs().bitLength() + m.testBit(3));
        System.out.println(BigInteger.valueOf(2).modPow(new BigInteger("1000000006"), new BigInteger("1000000007"))
            + " " + BigInteger.TEN.pow(30) + " " + BigInteger.valueOf(48).gcd(BigInteger.valueOf(-180))
            + " " + BigInteger.valueOf(Long.MIN_VALUE) + " " + BigInteger.valueOf(3).modPow(BigInteger.valueOf(-1), BigInteger.valueOf(7)));
        for (int i : new int[] {0, 1, 2, 3, 4, 15, 16, 17, 2147395600, 2147483647}) { System.out.print((int) Math.sqrt(i) + " "); }
        System.out.println();
    }
}
