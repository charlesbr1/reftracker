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
    private abstract static class Instance extends RefTracker {
        final byte[] bytes = new byte[4096];
    }

    private static final class PooledInstance extends Instance {
        private final ArrayBlockingQueue<Instance> stock;

        PooledInstance(ArrayBlockingQueue<Instance> stock) { this.stock = stock; }

        @Override protected void release() { stock.add(this); }
    }

    private static final class TemporaryInstance extends Instance {
        @Override protected void release() {
            // With no stock entry, the instance can be collected once callers drop it.
        }
    }

    private static final class TemporaryInstances implements Supplier<Instance> {
        private int allocations;

        @Override public Instance get() {
            allocations++;
            return new TemporaryInstance();
        }
    }

    private static void failIfEmpty(ArrayBlockingQueue<Instance> stock) {
        try {
            PoolCheckout.takeOrThrow(stock).releaseReference();
            throw new AssertionError("takeOrThrow() succeeded on empty stock");
        } catch (NoSuchElementException expected) {
            // A producer can catch this and reject the request.
        }
    }

    private static void allocateOnMiss(ArrayBlockingQueue<Instance> stock, Instance pooled) {
        var allocator = new TemporaryInstances();
        Instance held = PoolCheckout.takeOrAllocate(stock, allocator);
        try {
            if (held != pooled || allocator.allocations != 0)
                throw new AssertionError("A stock hit must skip the allocator");
            failIfEmpty(stock);

            try (var owned = PoolCheckout.scoped(PoolCheckout.takeOrAllocate(stock, allocator))) {
                Instance temporary = owned.get();
                if (!(temporary instanceof TemporaryInstance) || allocator.allocations != 1)
                    throw new AssertionError("A stock miss must allocate once");
                temporary.bytes[0] = 42;
            }
            if (!stock.isEmpty())
                throw new AssertionError("A temporary instance must stay outside the stock");

            try {
                PoolCheckout.takeOrAllocate(stock, () -> null);
                throw new AssertionError("A null fallback must be rejected");
            } catch (NullPointerException expected) {
                // A fallback must provide an actual instance.
            }
        } finally {
            held.releaseReference();
        }
    }

    private static void waitForReturn(ArrayBlockingQueue<Instance> stock, Instance pooled) throws Exception {
        Instance held = PoolCheckout.takeOrThrow(stock);
        var nextCheckout = new FutureTask<Void>(() -> {
            try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(stock))) {
                if (checkout.get() != pooled)
                    throw new AssertionError("takeOrWait() must obtain the returned instance");
            }
            return null;
        });
        try {
            Thread.ofPlatform().daemon().start(nextCheckout);
        } finally {
            held.releaseReference();
        }

        // The waiting producer returns its own right before reporting completion.
        nextCheckout.get(5, TimeUnit.SECONDS);
    }

    private static void scopeCheckout(ArrayBlockingQueue<Instance> stock, Instance pooled) {
        try {
            PoolCheckout.scoped(null);
            throw new AssertionError("scoped() must reject a null instance");
        } catch (NullPointerException expected) {
            // There is no right to transfer.
        }

        var previous = PoolCheckout.scoped(PoolCheckout.takeOrThrow(stock));
        try (var owned = previous) {
            if (owned.get() != pooled || !stock.isEmpty())
                throw new AssertionError("The handle must own the checked-out instance");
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
            throw new AssertionError("The exceptional scope must return the instance once");
    }

    public static void main(String[] args) throws Exception {
        var stock = new ArrayBlockingQueue<Instance>(1);
        Instance pooled = new PooledInstance(stock);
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
