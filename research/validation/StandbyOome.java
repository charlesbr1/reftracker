package reftracker;

import java.util.Arrays;

public final class StandbyOome {
    private static final class Item extends RefTracker {
        int returns;
        Item() { id = "x"; }
        @Override protected void release() { returns++; }
    }
    static void check(boolean c) { if (!c) throw new AssertionError(); }
    static final Object[] live = new Object[500_000];
    static void fill() {
        int n = 0;
        try {
            while (n < live.length) live[n++] = new byte[96];
        } catch (OutOfMemoryError exhausted) { return; }
        throw new AssertionError("Heap too large for fixture");
    }
    public static void main(String[] args) {
        var warm = new Item();
        var candidates = new Item[32_768];
        for (int i = 0; i < candidates.length; i++) candidates[i] = new Item();
        for (int i = 0; i < 64; i++) {
            check(warm.acquireReference("x"));
            warm.releaseReference();
        }
        warm.releaseReference(); // Load the final publication path before saturating.
        fill();
        Item item = null;
        for (Item candidate : candidates) {
            try {
                check(candidate.acquireReference("x"));
            } catch (OutOfMemoryError expected) {
                item = candidate;
                break;
            }
            candidate.releaseReference();
        }
        check(item != null);
        item.releaseReference();
        Arrays.fill(live, null);
        check(item.returns == 1);
        item.id = "again";
        check(item.acquireReference("again"));
        item.releaseReference();
        item.releaseReference();
        check(item.returns == 2);
        System.out.println("OK OOME preparing standby occurs before admission; root recycles under saturated heap, then is reusable");
    }
}
