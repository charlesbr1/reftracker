package reftracker;

import java.util.NoSuchElementException;
import java.util.Objects;
import java.util.Queue;
import java.util.concurrent.BlockingQueue;
import java.util.function.Supplier;

/** Producer-side checkout policies for application-owned stock. */
public final class PoolCheckout {
    private PoolCheckout() {}

    /**
     * Transfers one already-owned right to a handle for try-with-resources.
     * Use and close the handle on the calling thread. Closing the handle returns
     * the transferred right once. If creating the handle fails, cleanup attempts
     * to return the right before propagating the failure.
     *
     * @param <T> type of tracked instance
     * @param owned instance for which the caller holds the right to transfer
     * @return an open handle containing the instance
     * @throws NullPointerException if the instance is null
     */
    public static <T extends RefTracker> RefTracker.Borrow<T> scoped(T owned) {
        return RefTracker.borrowAcquired(Objects.requireNonNull(owned, "owned"));
    }

    /**
     * Takes an instance from the stock, waiting if necessary until one becomes available.
     *
     * @param <T> type of instance delivered to the producer
     * @param stock stock to take from
     * @return the instance taken from stock
     * @throws InterruptedException if interrupted while waiting
     * @throws NullPointerException if the stock is null
     */
    public static <T> T takeOrWait(BlockingQueue<? extends T> stock) throws InterruptedException {
        return stock.take();
    }

    /**
     * Removes an instance from the stock and throws if the stock is empty.
     *
     * @param <T> type of instance delivered to the producer
     * @param stock stock to remove from
     * @return the instance removed from stock
     * @throws NoSuchElementException if the stock is empty
     * @throws NullPointerException if the stock is null
     */
    public static <T> T takeOrThrow(Queue<? extends T> stock) {
        return stock.remove();
    }

    /**
     * Polls the stock once and invokes the allocator only if the poll returns null.
     * The stock supplies its own thread-safety and ordering guarantees. The caller
     * decides how to dispose of a fallback instance. This method never enqueues it.
     *
     * @param <T> type of instance delivered to the producer
     * @param stock stock whose spare instances are non-null
     * @param allocator supplier of a non-null fallback instance on an empty poll
     * @return the polled instance or the fallback instance
     * @throws NullPointerException if the stock is null, or if the allocator or its
     *         result is null when the poll returns null
     */
    public static <T> T takeOrAllocate(Queue<? extends T> stock, Supplier<? extends T> allocator) {
        T instance = stock.poll();
        if (instance != null) return instance;
        return Objects.requireNonNull(allocator.get(), "allocator returned null");
    }
}
