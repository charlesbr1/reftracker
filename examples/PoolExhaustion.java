import java.util.ArrayDeque;
import java.util.NoSuchElementException;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import reftracker.PoolCheckout;
import reftracker.RefTracker;

/** Demonstrates allocating, failing and waiting when the producer's stock is empty. */
public final class PoolExhaustion {
    private abstract static class Frame extends RefTracker {
        final byte[] bytes = new byte[4096];
    }

    private static final class PooledFrame extends Frame {
        private final ArrayBlockingQueue<Frame> stock;

        PooledFrame(ArrayBlockingQueue<Frame> stock) { this.stock = stock; }

        @Override protected void release() { stock.add(this); }
    }

    private static final class TemporaryFrame extends Frame {
        @Override protected void release() {
            // With no stock entry, the frame can be collected once callers drop it.
        }
    }

    private static final class TemporaryFrames implements Supplier<Frame> {
        private int allocations;

        @Override public Frame get() {
            allocations++;
            return new TemporaryFrame();
        }
    }

    private static void failIfEmpty(ArrayBlockingQueue<Frame> stock) {
        try {
            PoolCheckout.takeOrThrow(stock).releaseReference();
            throw new AssertionError("takeOrThrow() succeeded on empty stock");
        } catch (NoSuchElementException expected) {
            // A producer can catch this and reject the request.
        }
    }

    private static void allocateOnMiss(ArrayBlockingQueue<Frame> stock, Frame pooled) {
        var allocator = new TemporaryFrames();
        Frame held = PoolCheckout.takeOrAllocate(stock, allocator);
        try {
            if (held != pooled || allocator.allocations != 0)
                throw new AssertionError("A stock hit must skip the allocator");
            failIfEmpty(stock);

            try (var owned = PoolCheckout.scoped(PoolCheckout.takeOrAllocate(stock, allocator))) {
                Frame temporary = owned.get();
                if (!(temporary instanceof TemporaryFrame) || allocator.allocations != 1)
                    throw new AssertionError("A stock miss must allocate once");
                temporary.bytes[0] = 42;
            }
            if (!stock.isEmpty())
                throw new AssertionError("A temporary frame must stay outside the stock");

            try {
                PoolCheckout.takeOrAllocate(stock, () -> null);
                throw new AssertionError("A null fallback must be rejected");
            } catch (NullPointerException expected) {
                // A fallback must provide an actual frame.
            }
        } finally {
            held.releaseReference();
        }
    }

    private static void waitForReturn(ArrayBlockingQueue<Frame> stock, Frame pooled) throws Exception {
        Frame held = PoolCheckout.takeOrThrow(stock);
        var nextCheckout = new FutureTask<Frame>(() -> PoolCheckout.takeOrWait(stock));
        try {
            Thread.ofPlatform().daemon().start(nextCheckout);
        } finally {
            held.releaseReference();
        }

        // The completed future hands the right from the waiting producer back to us.
        Frame returned = nextCheckout.get(5, TimeUnit.SECONDS);
        try {
            if (returned != pooled)
                throw new AssertionError("takeOrWait() must obtain the returned frame");
        } finally {
            returned.releaseReference();
        }
    }

    private static void scopeCheckout(ArrayBlockingQueue<Frame> stock, Frame pooled) {
        try {
            PoolCheckout.scoped(null);
            throw new AssertionError("scoped() must reject a null instance");
        } catch (NullPointerException expected) {
            // There is no right to transfer.
        }

        var previous = PoolCheckout.scoped(PoolCheckout.takeOrThrow(stock));
        try (var owned = previous) {
            if (owned.get() != pooled || !stock.isEmpty())
                throw new AssertionError("The handle must own the checked-out frame");
        }

        var failure = new IllegalStateException("intentional processing failure");
        try (var owned = PoolCheckout.scoped(PoolCheckout.takeOrThrow(stock))) {
            previous.close();
            try {
                previous.get();
                throw new AssertionError("A closed handle must reject access after reuse");
            } catch (IllegalStateException expected) {
                // The previous handle is still closed in the new checkout.
            }
            if (owned.get() != pooled || !stock.isEmpty())
                throw new AssertionError("Closing the previous handle must leave the new right intact");
            throw failure;
        } catch (IllegalStateException expected) {
            if (expected != failure) throw expected;
        }
        if (stock.peek() != pooled || stock.size() != 1)
            throw new AssertionError("The exceptional scope must return the frame once");
    }

    public static void main(String[] args) throws Exception {
        var stock = new ArrayBlockingQueue<Frame>(1);
        Frame pooled = new PooledFrame(stock);
        stock.add(pooled);
        allocateOnMiss(stock, pooled);
        waitForReturn(stock, pooled);
        scopeCheckout(stock, pooled);

        // The checkout helper also works with application-managed objects.
        var unmanagedStock = new ArrayDeque<byte[]>();
        byte[] bytes = PoolCheckout.takeOrAllocate(unmanagedStock, () -> new byte[4096]);
        if (bytes.length != 4096 || !unmanagedStock.isEmpty())
            throw new AssertionError("The caller owns the unmanaged fallback");
    }
}
