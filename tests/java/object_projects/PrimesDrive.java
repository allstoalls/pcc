package org.apache.commons.numbers.primes;

import java.util.ArrayList;
import java.util.List;

/** Calls the unmodified package; the last selector is its documented failure. */
public class PrimesDrive {
    private static final int[] PROBES = {
        0, 1, 2, 3, 4, 5, 9, 25, 49, 97, 3671, 3673, 3674, 13469249, 13469251, 2147483647, 2147483629, 2147483646,
        1073741824, 46337 * 46337, 46337 * 46327, 3673 * 3673, 3677 * 3677, 1000000007, 25326001, 1009 * 1013 * 7};

    public static void run(int selector) {
        if (selector == 1) {
            Primes.primeFactors(1);
            return;
        }
        for (int p : PROBES) {
            System.out.print(p + ":" + Primes.isPrime(p));
            if (p >= 2) { System.out.print(" " + Primes.primeFactors(p)); }
            if (p < 2147483640) { System.out.print(" next " + Primes.nextPrime(p)); }
            System.out.println();
        }
        int count = 0;
        for (int i = 0; i < 20000; i++) {
            if (Primes.isPrime(i)) { count++; }
        }
        List<Integer> factors = new ArrayList<Integer>();
        SmallPrimes.boundedTrialDivision(46337 * 46327, 50000, factors);
        System.out.println(count + " " + SmallPrimes.trialDivision(1234567890) + " " + factors + " "
            + SmallPrimes.millerRabinPrimeTest(2147483647) + SmallPrimes.millerRabinPrimeTest(1073741825));
    }
}
