import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.function.IntConsumer;
import java.util.function.ToIntFunction;
import reftracker.PoolCheckout;
import reftracker.RefTracker;

/** Shares a pooled item between two workers, then exercises relay and checked acquisition. */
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
        for (int i = 0; i < messages; i++) total += processOne(inbox, work);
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

        long expectedChecksum = 0;
        for (int sequence = 0; sequence < messages; sequence++) {
            // Borrow a free instance and fill its payload before publication.
            try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(pool))) {
                WorkItem item = checkout.get();
                Arrays.fill(item.bytes, (byte) sequence);
                expectedChecksum += Arrays.hashCode(item.bytes);
                // Give each worker a right. Closing the scope returns the producer's right.
                if (share(item, readers) != readers.size()) throw new IllegalStateException("Incomplete delivery");
            }
        }

        long expectedHeader = (long) messages * (messages - 1) / 2;
        if (header.get(5, TimeUnit.SECONDS) != expectedHeader)
            throw new AssertionError("Header delivery failed");
        if (checksum.get(5, TimeUnit.SECONDS) != expectedChecksum || pool.size() != capacity)
            throw new AssertionError("Incorrect payload or final return");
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
        var stock = new ArrayBlockingQueue<WorkItem>(1);
        stock.add(new WorkItem(stock));
        var relayInbox = new ArrayBlockingQueue<WorkItem>(1);
        var left = new ArrayBlockingQueue<WorkItem>(1);
        var right = new ArrayBlockingQueue<WorkItem>(1);
        var destinations = List.of(left, right);

        var readerB = start(() -> processOne(left, f -> f.bytes[0]));
        var readerC = start(() -> processOne(right, f -> f.bytes[0]));
        var relay = start(() -> {
            try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(relayInbox))) {
                return share(checkout.get(), destinations);
            }
        });
        WorkItem item = stock.take();
        item.prepare("capture-A", (byte) 42);
        if (!handoff(item, relayInbox)) throw new AssertionError("Relay queue full");
        if (relay.get(5, TimeUnit.SECONDS) != 2 || readerB.get(5, TimeUnit.SECONDS) != 42
                || readerC.get(5, TimeUnit.SECONDS) != 42) throw new AssertionError("Delivery failed");

        WorkItem next = stock.remove();
        try {
            next.prepare("capture-B", (byte) 7);
            if (item != next || reportChecksum(item, "capture-A", sum -> {
                throw new AssertionError("Stale callback");
            }))
                throw new AssertionError("Previous checkout accepted");
            int expectedHash = Arrays.hashCode(next.bytes);
            if (!reportChecksum(item, "capture-B", sum -> {
                if (sum != expectedHash) throw new AssertionError("Corrupt payload");
            }))
                throw new AssertionError("Current checkout inaccessible");
        } finally { next.releaseReference(); }

        WorkItem numeric = stock.remove();
        try {
            numeric.prepare(0L, (byte) 21);
            if (readHeaderIfLive(numeric, 0L) != 21 || readHeaderIfLive(numeric, 1L) != -1)
                throw new AssertionError("Wrong numeric checkout");
        } finally { numeric.releaseReference(); }
        if (readHeaderIfLive(numeric, 0L) != -1) throw new AssertionError("Idle item accepted");

        WorkItem held;
        byte[] payload;
        try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrThrow(stock))) {
            held = checkout.get();
            payload = held.bytes;
            if (share(held, destinations) != 2) throw new AssertionError("Share failed");
        }
        processOne(left, f -> {
            if (f != held || f.bytes != payload) throw new AssertionError("First reader received a copy");
            return f.bytes[0];
        });
        if (!stock.isEmpty()) throw new AssertionError("Recycled before second reader");
        try {
            processOne(right, f -> {
                if (f != held || f.bytes != payload) throw new AssertionError("Second reader received a copy");
                throw new IllegalStateException("Reader failed");
            });
            throw new AssertionError("Missing reader failure");
        } catch (IllegalStateException expected) {
            if (!"Reader failed".equals(expected.getMessage()) || stock.size() != 1)
                throw new AssertionError("Failed reader lost its right", expected);
        }

        // Keep one inbox full to exercise partial delivery and rejection.
        WorkItem blocker = new WorkItem(new ArrayBlockingQueue<>(1));
        left.add(blocker);
        int partial;
        try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrThrow(stock))) {
            checkout.get().prepare("capture-C", (byte) 11);
            partial = share(checkout.get(), destinations);
        }
        if (partial != 1 || !stock.isEmpty() || processOne(right, f -> f.bytes[0]) != 11)
            throw new AssertionError("Partial delivery lost a right");
        WorkItem rejected = stock.remove();
        if (handoff(rejected, left) || stock.size() != 1)
            throw new AssertionError("Rejected handoff lost a right");
        left.remove().releaseReference();
        System.out.println("Pool sharing, relay, rejected delivery and checked lookup passed.");
    }
}
