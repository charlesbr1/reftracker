package reftracker;

/** Compiled against the historical public signatures and run against the current binary. */
public final class LegacyClient extends RefTracker {
    private int returns;
    @Override protected void release() { returns++; }

    public static void main(String[] args) {
        var item = new LegacyClient();
        item.id = "first";
        if (!item.acquireReference(new String("first"))) throw new AssertionError();
        item.releaseReference("first");
        if (!tryUse(item, "first", frame -> {})) throw new AssertionError();
        try (var scoped = tryBorrow(item, "first")) {
            if (scoped == null || scoped.get() != item) throw new AssertionError();
        }
        item.releaseReference(null);
        if (item.returns != 1 || item.id != null) throw new AssertionError();
    }
}
