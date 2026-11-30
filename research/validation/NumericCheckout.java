package reftracker;

/** Checks numeric endpoints, type changes across reuse, and the ownership of each helper. */
public final class NumericCheckout extends RefTracker {
    private int returns;
    @Override protected void release() { returns++; }

    private static void check(boolean value) {
        if (!value) throw new AssertionError();
    }

    private void verify(long key) {
        int before = returns;
        String digits = Long.toString(key);
        check(!acquireReference(key));
        setCheckoutId(key);
        try {
            setCheckoutId(digits);
            throw new AssertionError("Second id accepted");
        } catch (IllegalStateException expected) {
            check(!acquireReference(digits));
        }
        check(!acquireReference(~key) && tryBorrow(this, digits) == null);
        releaseReference(~key);
        releaseReference(digits);
        check(acquireReference(key));
        releaseReference(key);
        int[] calls = {0};
        check(tryUse(this, key, f -> calls[0]++));
        check(!tryUse(this, digits, f -> calls[0]++));
        check(calls[0] == 1);
        var failure = new IllegalArgumentException();
        try {
            tryUse(this, key, f -> { throw failure; });
            throw new AssertionError("Lost callback failure");
        } catch (IllegalArgumentException observed) {
            check(observed == failure);
        }
        try (var borrow = tryBorrow(this, key)) {
            check(borrow != null && borrow.get() == this);
            releaseReference(key);
            check(returns == before);
        }
        check(returns == before + 1 && !acquireReference(key));
        check(!acquireReference(0L));
        setCheckoutId(digits);
        check(!acquireReference(key) && !acquireReference(0L));
        releaseReference(key);
        check(returns == before + 1 && acquireReference(new String(digits)));
        releaseReference(digits);
        releaseReference();
        check(returns == before + 2);
    }

    public static void main(String[] args) {
        var frame = new NumericCheckout();
        for (long key : new long[] {0L, -1L, Long.MIN_VALUE, Long.MAX_VALUE, 1L, 42L}) {
            frame.verify(key);
        }
        System.out.println("OK numeric and text keys, idle zero, signed limits, scoped and exceptional returns");
    }
}
