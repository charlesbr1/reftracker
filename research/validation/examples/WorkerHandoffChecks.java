import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import reftracker.PoolCheckout;

/** Exercises pooled ownership and the failure paths used by the examples. */
public final class WorkerHandoffChecks {
    public static void main(String[] args) throws Exception {
        var stock = new ArrayBlockingQueue<WorkerHandoff.WorkItem>(1);
        stock.add(new WorkerHandoff.WorkItem(stock));
        var relayInbox = new ArrayBlockingQueue<WorkerHandoff.WorkItem>(1);
        var left = new ArrayBlockingQueue<WorkerHandoff.WorkItem>(1);
        var right = new ArrayBlockingQueue<WorkerHandoff.WorkItem>(1);
        var destinations = List.of(left, right);

        var readerB = WorkerHandoff.start(() -> WorkerHandoff.processOne(left, f -> f.bytes[0]));
        var readerC = WorkerHandoff.start(() -> WorkerHandoff.processOne(right, f -> f.bytes[0]));
        var relay = WorkerHandoff.start(() -> {
            try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(relayInbox))) {
                return WorkerHandoff.share(checkout.get(), destinations);
            }
        });
        WorkerHandoff.WorkItem item = stock.take();
        item.prepare("capture-A", (byte) 42);
        if (!WorkerHandoff.handoff(item, relayInbox)) throw new AssertionError("Relay queue full");
        if (relay.get(5, TimeUnit.SECONDS) != 2 || readerB.get(5, TimeUnit.SECONDS) != 42
                || readerC.get(5, TimeUnit.SECONDS) != 42) throw new AssertionError("Delivery failed");

        WorkerHandoff.WorkItem next = stock.remove();
        try {
            next.prepare("capture-B", (byte) 7);
            if (item != next || WorkerHandoff.reportChecksum(item, "capture-A", sum -> {
                throw new AssertionError("Stale callback");
            }))
                throw new AssertionError("Previous checkout accepted");
            int expectedHash = Arrays.hashCode(next.bytes);
            if (!WorkerHandoff.reportChecksum(item, "capture-B", sum -> {
                if (sum != expectedHash) throw new AssertionError("Corrupt payload");
            }))
                throw new AssertionError("Current checkout inaccessible");
        } finally { next.releaseReference(); }

        WorkerHandoff.WorkItem numeric = stock.remove();
        try {
            numeric.prepare(0L, (byte) 21);
            if (WorkerHandoff.readHeaderIfLive(numeric, 0L) != 21 || WorkerHandoff.readHeaderIfLive(numeric, 1L) != -1)
                throw new AssertionError("Wrong numeric checkout");
        } finally { numeric.releaseReference(); }
        if (WorkerHandoff.readHeaderIfLive(numeric, 0L) != -1) throw new AssertionError("Idle item accepted");

        WorkerHandoff.WorkItem held;
        byte[] payload;
        try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrThrow(stock))) {
            held = checkout.get();
            payload = held.bytes;
            if (WorkerHandoff.share(held, destinations) != 2) throw new AssertionError("Share failed");
        }
        WorkerHandoff.processOne(left, f -> {
            if (f != held || f.bytes != payload) throw new AssertionError("First reader received a copy");
            return f.bytes[0];
        });
        if (!stock.isEmpty()) throw new AssertionError("Recycled before second reader");
        try {
            WorkerHandoff.processOne(right, f -> {
                if (f != held || f.bytes != payload) throw new AssertionError("Second reader received a copy");
                throw new IllegalStateException("Reader failed");
            });
            throw new AssertionError("Missing reader failure");
        } catch (IllegalStateException expected) {
            if (!"Reader failed".equals(expected.getMessage()) || stock.size() != 1)
                throw new AssertionError("Failed reader lost its right", expected);
        }

        // Keep one inbox full to exercise partial delivery and rejection.
        WorkerHandoff.WorkItem blocker = new WorkerHandoff.WorkItem(new ArrayBlockingQueue<>(1));
        left.add(blocker);
        int partial;
        try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrThrow(stock))) {
            checkout.get().prepare("capture-C", (byte) 11);
            partial = WorkerHandoff.share(checkout.get(), destinations);
        }
        if (partial != 1 || !stock.isEmpty() || WorkerHandoff.processOne(right, f -> f.bytes[0]) != 11)
            throw new AssertionError("Partial delivery lost a right");
        WorkerHandoff.WorkItem rejected = stock.remove();
        if (WorkerHandoff.handoff(rejected, left) || stock.size() != 1)
            throw new AssertionError("Rejected handoff lost a right");
        left.remove().releaseReference();
        verifyWorkerDrainsAfterFailure();
        System.out.println("Pool sharing, relay, rejected delivery and checked lookup passed.");
    }

    private static void verifyWorkerDrainsAfterFailure() throws InterruptedException {
        var stock = new ArrayBlockingQueue<WorkerHandoff.WorkItem>(2);
        var inbox = new ArrayBlockingQueue<WorkerHandoff.WorkItem>(2);
        inbox.add(new WorkerHandoff.WorkItem(stock));
        inbox.add(new WorkerHandoff.WorkItem(stock));
        var failure = new IllegalArgumentException("Failed processing");
        try {
            WorkerHandoff.processBatch(inbox, 2, item -> { throw failure; });
            throw new AssertionError("Missing worker failure");
        } catch (IllegalArgumentException error) {
            if (error != failure || !inbox.isEmpty() || stock.size() != 2)
                throw new AssertionError("Worker did not return all accepted references", error);
        }
    }
}
