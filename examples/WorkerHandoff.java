import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.function.IntConsumer;
import java.util.function.ToIntFunction;
import reftracker.RefTracker;

/** Shares a pooled frame between two workers, then exercises relay and checked acquisition. */
public final class WorkerHandoff {
    static final class Frame extends RefTracker {
        final byte[] bytes = new byte[4096];
        private final ArrayBlockingQueue<Frame> pool;

        Frame(ArrayBlockingQueue<Frame> pool) { this.pool = pool; }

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
    static boolean handoff(Frame frame, ArrayBlockingQueue<Frame> inbox) {
        if (inbox.offer(frame)) return true;
        frame.releaseReference();
        return false;
    }

    // Each accepted delivery takes one right. The sender returns all unsent rights.
    static int share(Frame frame, List<ArrayBlockingQueue<Frame>> readers) {
        int count = readers.size();
        if (count == 0 || !frame.retainOwnedReferences(count - 1)) {
            frame.releaseReference();
            return 0;
        }
        int sent = 0;
        try {
            for (int i = 0; i < count; i++) {
                if (readers.get(i).offer(frame)) sent++;
            }
            return sent;
        } finally {
            for (int i = sent; i < count; i++) frame.releaseReference();
        }
    }

    static int processOne(ArrayBlockingQueue<Frame> inbox, ToIntFunction<Frame> work)
            throws InterruptedException {
        Frame frame = inbox.take();
        try {
            return work.applyAsInt(frame);
        } finally {
            frame.releaseReference();
        }
    }

    static <T> FutureTask<T> start(Callable<T> operation) {
        var task = new FutureTask<>(operation);
        Thread.ofPlatform().daemon().start(task);
        return task;
    }

    static void shareFromPool() throws Exception {
        var pool = new ArrayBlockingQueue<Frame>(1);
        pool.add(new Frame(pool));
        var left = new ArrayBlockingQueue<Frame>(1);
        var right = new ArrayBlockingQueue<Frame>(1);
        var readers = List.of(left, right);

        var header = start(() -> processOne(left, f -> Byte.toUnsignedInt(f.bytes[0])));
        var checksum = start(() -> processOne(right, f -> Arrays.hashCode(f.bytes)));

        Frame frame = pool.take();
        Arrays.fill(frame.bytes, (byte) 42);
        int sent = share(frame, readers);

        if (sent != 2 || header.get(5, TimeUnit.SECONDS) != 42)
            throw new AssertionError("Header delivery failed");
        int hash = checksum.get(5, TimeUnit.SECONDS);
        Frame recycled = pool.remove();
        try {
            if (recycled != frame || hash != Arrays.hashCode(recycled.bytes))
                throw new AssertionError("Incorrect payload or final return");
        } finally {
            recycled.releaseReference();
        }
    }

    static boolean reportChecksum(Frame frame, String captureId, IntConsumer report) {
        return RefTracker.tryUse(frame, captureId, f -> report.accept(Arrays.hashCode(f.bytes)));
    }

    static int readHeaderIfLive(Frame frame, long captureId) {
        try (var borrow = RefTracker.tryBorrow(frame, captureId)) {
            return borrow == null ? -1 : Byte.toUnsignedInt(borrow.get().bytes[0]);
        }
    }

    public static void main(String[] args) throws Exception {
        shareFromPool();
        var stock = new ArrayBlockingQueue<Frame>(1);
        stock.add(new Frame(stock));
        var relayInbox = new ArrayBlockingQueue<Frame>(1);
        var left = new ArrayBlockingQueue<Frame>(1);
        var right = new ArrayBlockingQueue<Frame>(1);
        var destinations = List.of(left, right);

        var readerB = start(() -> processOne(left, f -> f.bytes[0]));
        var readerC = start(() -> processOne(right, f -> f.bytes[0]));
        var relay = start(() -> share(relayInbox.take(), destinations));
        Frame frame = stock.take();
        frame.prepare("capture-A", (byte) 42);
        if (!handoff(frame, relayInbox)) throw new AssertionError("Relay queue full");
        if (relay.get(5, TimeUnit.SECONDS) != 2 || readerB.get(5, TimeUnit.SECONDS) != 42
                || readerC.get(5, TimeUnit.SECONDS) != 42) throw new AssertionError("Delivery failed");

        Frame next = stock.remove();
        try {
            next.prepare("capture-B", (byte) 7);
            if (frame != next || reportChecksum(frame, "capture-A", sum -> {
                throw new AssertionError("Stale callback");
            }))
                throw new AssertionError("Previous checkout accepted");
            int expectedHash = Arrays.hashCode(next.bytes);
            if (!reportChecksum(frame, "capture-B", sum -> {
                if (sum != expectedHash) throw new AssertionError("Corrupt payload");
            }))
                throw new AssertionError("Current checkout inaccessible");
        } finally { next.releaseReference(); }

        Frame numeric = stock.remove();
        try {
            numeric.prepare(0L, (byte) 21);
            if (readHeaderIfLive(numeric, 0L) != 21 || readHeaderIfLive(numeric, 1L) != -1)
                throw new AssertionError("Wrong numeric checkout");
        } finally { numeric.releaseReference(); }
        if (readHeaderIfLive(numeric, 0L) != -1) throw new AssertionError("Idle frame accepted");

        Frame held = stock.remove();
        byte[] payload = held.bytes;
        if (share(held, destinations) != 2) throw new AssertionError("Share failed");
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
        Frame blocker = new Frame(new ArrayBlockingQueue<>(1));
        left.add(blocker);
        Frame partial = stock.remove();
        partial.prepare("capture-C", (byte) 11);
        if (share(partial, destinations) != 1 || !stock.isEmpty()
                || processOne(right, f -> f.bytes[0]) != 11)
            throw new AssertionError("Partial delivery lost a right");
        Frame rejected = stock.remove();
        if (handoff(rejected, left) || stock.size() != 1)
            throw new AssertionError("Rejected handoff lost a right");
        left.remove().releaseReference();
        System.out.println("Pool sharing, relay, rejected delivery and checked lookup passed.");
    }
}
