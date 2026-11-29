import java.util.List;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import reftracker.RefTracker;

/** Transfers one frame through a relay and two readers, then checks a stale checkout id. */
public final class WorkerHandoff {
    static final class Frame extends RefTracker {
        private final ArrayBlockingQueue<Frame> stock;
        final byte[] bytes = new byte[4096];

        Frame(ArrayBlockingQueue<Frame> stock) { this.stock = stock; }
        void fill(String checkout, byte value) {
            java.util.Arrays.fill(bytes, value);
            id = checkout;
        }
        @Override protected void release() { stock.add(this); }
    }

    // Consumes the sender's right on both normal outcomes.
    static boolean handoff(Frame frame, ArrayBlockingQueue<Frame> next) {
        if (next.offer(frame)) return true;
        frame.releaseReference();
        return false;
    }

    // Consumes the sender's right. Each successful offer transfers one right.
    static int share(Frame frame, List<ArrayBlockingQueue<Frame>> destinations) {
        int count = destinations.size();
        if (count == 0 || !frame.retainOwnedReferences(count - 1)) {
            frame.releaseReference();
            return 0;
        }
        int sent = 0;
        try {
            for (int i = 0; i < count; i++) {
                if (destinations.get(i).offer(frame)) sent++;
            }
            return sent;
        } finally {
            for (int i = sent; i < count; i++) frame.releaseReference();
        }
    }

    static <T> FutureTask<T> start(java.util.concurrent.Callable<T> operation) {
        var task = new FutureTask<>(operation);
        Thread.ofPlatform().daemon().start(task);
        return task;
    }

    static byte read(ArrayBlockingQueue<Frame> inbox) throws InterruptedException {
        Frame frame = inbox.take();
        try { return frame.bytes[0]; }
        finally { frame.releaseReference(); }
    }

    public static void main(String[] args) throws Exception {
        var stock = new ArrayBlockingQueue<Frame>(1);
        stock.add(new Frame(stock));
        var relayInbox = new ArrayBlockingQueue<Frame>(1);
        var left = new ArrayBlockingQueue<Frame>(1);
        var right = new ArrayBlockingQueue<Frame>(1);
        var destinations = List.of(left, right);

        var readerB = start(() -> read(left));
        var readerC = start(() -> read(right));
        var relay = start(() -> share(relayInbox.take(), destinations));
        Frame frame = stock.remove();
        frame.fill("capture-A", (byte) 42);
        if (!handoff(frame, relayInbox)) throw new AssertionError("Relay queue full");
        if (relay.get(5, TimeUnit.SECONDS) != 2 || readerB.get(5, TimeUnit.SECONDS) != 42
                || readerC.get(5, TimeUnit.SECONDS) != 42) throw new AssertionError("Delivery failed");

        Frame next = stock.remove();
        try {
            next.fill("capture-B", (byte) 7);
            if (frame != next || RefTracker.tryUse(frame, "capture-A", f -> {
                throw new AssertionError("Stale callback");
            })) throw new AssertionError("Previous checkout accepted");
            if (!RefTracker.tryUse(frame, "capture-B", f -> {
                if (f.bytes[0] != 7) throw new AssertionError("Corrupt payload");
            })) throw new AssertionError("Current checkout inaccessible");
            try (var borrow = RefTracker.tryBorrow(frame, "capture-B")) {
                if (borrow == null || borrow.get() != frame) throw new AssertionError("Borrow failed");
            }
        } finally { next.releaseReference(); }
        // Saturate one destination. Exactly one new right should reach the other.
        Frame blocker = new Frame(new ArrayBlockingQueue<>(1));
        blocker.fill("occupied", (byte) 0);
        left.add(blocker);
        Frame partial = stock.remove();
        partial.fill("capture-C", (byte) 11);
        if (share(partial, destinations) != 1 || !stock.isEmpty() || read(right) != 11)
            throw new AssertionError("Partial delivery lost a right");
        Frame rejected = stock.remove();
        rejected.fill("capture-D", (byte) 12);
        if (handoff(rejected, left) || stock.size() != 1)
            throw new AssertionError("Rejected handoff lost a right");
        left.remove().releaseReference();
        System.out.println("Handoff, two readers, final return, and checked lookup passed.");
    }
}
