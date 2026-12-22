package features;

import java.util.AbstractMap;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

/** Boxing, generic classes, lists, hash sets, hash maps and array helpers. */
public class Collections {
    static final class Point implements Comparable<Point> {
        final int a;
        final String b;

        Point(int a, String b) {
            this.a = a;
            this.b = b;
        }

        @Override
        public int compareTo(Point o) { return a != o.a ? Integer.compare(a, o.a) : b.compareTo(o.b); }

        @Override
        public boolean equals(Object o) { return this == o || o instanceof Point && a == ((Point) o).a && Objects.equals(b, ((Point) o).b); }

        @Override
        public int hashCode() { return Objects.hash(a, b); }

        @Override
        public String toString() { return "P(" + a + "," + b + ")"; }
    }

    static class Table<K, V> implements Iterable<K> {
        private final List<K> keys = new ArrayList<>();
        private final List<V> values = new ArrayList<>();

        void put(K key, V value) {
            int at = keys.indexOf(key);
            if (at < 0) {
                keys.add(key);
                values.add(value);
            } else {
                values.set(at, value);
            }
        }

        V get(K key) {
            int at = keys.indexOf(key);
            return at < 0 ? null : values.get(at);
        }

        public Iterator<K> iterator() { return keys.iterator(); }
    }

    public static void run() {
        Integer boxed = 127, other = 127, large = 128;
        System.out.print(boxed == other);
        boxed++;
        System.out.println(" " + (boxed == large) + " " + boxed.equals(large) + " " + boxed.equals(128L));
        List<Integer> list = new ArrayList<>();
        for (int i = 0; i < 300; i += 29) { list.add(i); }
        System.out.println(list + " " + list.size() + " " + list.contains(29) + list.indexOf(58));
        list.remove(2);
        list.remove((Integer) 0);
        int sum = 0;
        for (int i : list) { sum += i; }
        System.out.println(sum + " " + list.equals(new ArrayList<>(list)) + " " + list.hashCode());
        Table<Point, Integer> table = new Table<>();
        table.put(new Point(1, "x"), 5);
        table.put(new Point(0, "y"), 6);
        table.put(new Point(1, "x"), 7);
        for (Point p : table) { System.out.print(p + "=" + table.get(p) + " " + p.hashCode() + ";"); }
        System.out.println(table.get(new Point(3, null)) + " " + new Point(1, "q").compareTo(new Point(1, "p")));
        Set<String> set = new HashSet<>();
        for (String w : new String[] {"the", "quick", "brown", "fox", "jumps", "over", "the", "lazy", "dog", null}) {
            System.out.print(set.add(w) + " ");
        }
        System.out.println(set + " " + set.size() + set.contains("fox") + set.contains(null) + set.contains("cat") + set.hashCode());
        Map<String, Integer> map = new HashMap<>();
        for (int n = 0; n < 40; n++) { map.put("k" + n % 25, n); }
        System.out.println(map);
        int total = 0;
        for (Map.Entry<String, Integer> e : map.entrySet()) {
            if (e.getKey().endsWith("1")) { e.setValue(-1); }
            total += e.getValue();
        }
        System.out.println(total + " " + map.get("k1") + map.get("zz") + map.getOrDefault("zz", 4) + map.remove("k3")
            + map.containsKey("k3") + map.size() + " " + map.hashCode());
        System.out.println(new AbstractMap.SimpleImmutableEntry<>(3, 4L) + " "
            + new AbstractMap.SimpleImmutableEntry<Integer, Long>(3, 4L).equals(new AbstractMap.SimpleEntry<>(3, 4L)));
        int[] sorted = new int[50];
        for (int n = 0; n < 50; n++) { sorted[n] = n * 7919 % 101 - 50; }
        Arrays.sort(sorted);
        System.out.println(Arrays.toString(sorted) + Arrays.binarySearch(sorted, 3) + " " + Arrays.binarySearch(sorted, 1000)
            + " " + Arrays.hashCode(sorted) + Arrays.equals(sorted, new int[50]));
    }
}
