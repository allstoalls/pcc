package features;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Function;
import java.util.function.IntBinaryOperator;
import java.util.function.Supplier;

/** Lambda capture, functional interfaces and stream pipelines. */
public class Lambdas {
    interface Three<A> { A apply(A x, int y, long z); }

    private int field = 4;

    Supplier<Integer> supplier(int k) {
        Runnable r = () -> { field += k; };
        r.run();
        return () -> field + k;
    }

    public static void run() {
        Lambdas owner = new Lambdas();
        Supplier<Integer> s = owner.supplier(10);
        owner.field++;
        System.out.println(s.get() + " " + owner.field);
        int base = 7;
        IntBinaryOperator op = (x, y) -> { int q = x * base; return q - y; };
        Function<Integer, Function<Integer, Integer>> curried = x -> y -> x * 10 + y + base;
        Three<String> three = (x, y, z) -> x + y + z;
        System.out.println(op.applyAsInt(3, 1) + " " + curried.apply(3).apply(4) + " " + three.apply("t", 1, 2));
        List<Integer> list = new ArrayList<Integer>();
        for (int n : new int[] {5, 3, 9, 1}) { list.add(n); }
        System.out.println(list.stream().filter(n -> n > 2).mapToInt(n -> n * n).sum() + " " + list.stream().allMatch(n -> n < 9)
            + " " + list.stream().mapToInt(n -> n).reduce(1, (x, y) -> x * y) + " " + list.stream().reduce(0, (x, y) -> x + y));
        List<Runnable> actions = new ArrayList<>();
        for (int n : new int[] {1, 2, 3}) { actions.add(() -> System.out.print(n * base + " ")); }
        for (Runnable action : actions) { action.run(); }
        list.forEach(n -> System.out.print(n + ";"));
        System.out.println();
    }
}
