import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;
import java.util.function.IntConsumer;
import java.util.function.ToIntFunction;
import reftracker.PoolCheckout;
import reftracker.RefTracker;

/** Sends pooled payloads to two persistent workers. */
public final class WorkerHandoff {
    static final class WorkItem extends RefTracker {
        final byte[] bytes = new byte[4096];
        private final ArrayBlockingQueue<WorkItem> pool;

        WorkItem(ArrayBlockingQueue<WorkItem> pool) { this.pool = pool; }

        void prepare(String captureId, byte value) {
            Arrays.fill(bytes, value);
            setCheckoutId(captureId);
        }

        void prepare(long captureId, byte value) {
            Arrays.fill(bytes, value);
            setCheckoutId(captureId);
        }

        @Override protected void release() { pool.add(this); }
    }

    // Consumes the sender's right. The inbox accepts or rejects the delivery.
    static boolean handoff(WorkItem item, ArrayBlockingQueue<WorkItem> inbox) {
        if (inbox.offer(item)) return true;
        item.releaseReference();
        return false;
    }

    // Give each worker an additional right. The producer's right stays in its scope.
    static int share(WorkItem item, List<ArrayBlockingQueue<WorkItem>> readers) {
        int count = readers.size();
        if (!item.retainOwnedReferences(count)) return 0;
        int sent = 0;
        try {
            for (int i = 0; i < count; i++) {
                if (readers.get(i).offer(item)) sent++;
            }
            return sent;
        } finally {
            for (int i = sent; i < count; i++) item.releaseReference();
        }
    }

    static int processOne(ArrayBlockingQueue<WorkItem> inbox, ToIntFunction<WorkItem> work)
            throws InterruptedException {
        try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(inbox))) {
            return work.applyAsInt(checkout.get());
        }
    }

    static long processBatch(ArrayBlockingQueue<WorkItem> inbox, int messages, ToIntFunction<WorkItem> work)
            throws InterruptedException {
        long total = 0;
        RuntimeException failure = null;
        ToIntFunction<WorkItem> read = work;
        for (int i = 0; i < messages; i++) {
            try {
                total += processOne(inbox, read);
            } catch (RuntimeException error) {
                if (failure == null) {
                    failure = error;
                    // This finite stream still owes one return for each accepted publication.
                    read = ignored -> 0;
                }
            }
        }
        if (failure != null) throw failure;
        return total;
    }

    static <T> FutureTask<T> start(Callable<T> operation) {
        var task = new FutureTask<>(operation);
        Thread.ofPlatform().daemon().start(task);
        return task;
    }

    static void shareFromPool() throws Exception {
        int capacity = 16;
        int messages = 64;
        // Preallocate the stock once. Each WorkItem holds its own reusable payload.
        var pool = new ArrayBlockingQueue<WorkItem>(capacity);
        for (int i = 0; i < capacity; i++) pool.add(new WorkItem(pool));

        // Start two persistent workers, with one queue of references each.
        var left = new ArrayBlockingQueue<WorkItem>(capacity);
        var right = new ArrayBlockingQueue<WorkItem>(capacity);
        var readers = List.of(left, right);
        var header = start(() -> processBatch(left, messages, f -> Byte.toUnsignedInt(f.bytes[0])));
        var checksum = start(() -> processBatch(right, messages, f -> Arrays.hashCode(f.bytes)));

        for (int sequence = 0; sequence < messages; sequence++) {
            // Borrow a free instance and fill its payload before publication.
            try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(pool))) {
                WorkItem item = checkout.get();
                Arrays.fill(item.bytes, (byte) sequence);
                // Give each worker a right. Closing the scope returns the producer's right.
                share(item, readers);
            }
        }

        System.out.printf("Header total %d, checksum total %d%n", header.get(), checksum.get());
    }

    static boolean reportChecksum(WorkItem item, String captureId, IntConsumer report) {
        return RefTracker.tryUse(item, captureId, f -> report.accept(Arrays.hashCode(f.bytes)));
    }

    static int readHeaderIfLive(WorkItem item, long captureId) {
        try (var borrow = RefTracker.tryBorrow(item, captureId)) {
            return borrow == null ? -1 : Byte.toUnsignedInt(borrow.get().bytes[0]);
        }
    }

    public static void main(String[] args) throws Exception {
        shareFromPool();
    }
}
