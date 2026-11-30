import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.Arrays;
import java.util.Objects;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;
import reftracker.RefTracker;

/** One producer and one relay passing pooled instances through a fixed array. */
public final class SpscWorkerHandoff {
    private static final int DEPTH = 4;
    private static final int SECONDS = 5;

    private static final class PooledInstance extends RefTracker {
        private final ArrayBlockingQueue<PooledInstance> stock;
        private final byte[] bytes = new byte[64];
        private int sequence;

        PooledInstance(ArrayBlockingQueue<PooledInstance> stock) { this.stock = stock; }

        void fill(int value) {
            sequence = value;
            Arrays.fill(bytes, (byte) value);
        }

        void verify(int expected) {
            if (sequence != expected) throw new AssertionError("Unexpected sequence");
            for (byte value : bytes) if (value != (byte) expected) throw new AssertionError("Corrupt payload");
        }

        @Override protected void release() { stock.add(this); }
    }

    /**
     * One producer calls tryOffer and close. The relay waits actively and uses a
     * transport right during the callback. An asynchronous handoff needs its own right.
     */
    private static final class Inbox implements AutoCloseable {
        private static final VarHandle ELEMENT = MethodHandles.arrayElementVarHandle(Object[].class);
        private final Object[] slots = new Object[DEPTH];
        private final Thread relay;
        private long writeSequence;
        private long readSequence;
        private volatile boolean stopping;
        private boolean closed;
        private Throwable failure;

        Inbox(Consumer<PooledInstance> handle) {
            relay = Thread.ofPlatform().daemon().name("spsc-relay").unstarted(() -> consume(handle));
            relay.start();
        }

        // Success transfers a right. Rejection leaves it with the caller.
        boolean tryOffer(PooledInstance instance) {
            Objects.requireNonNull(instance);
            if (stopping) return false;
            int slot = index(writeSequence);
            if (ELEMENT.getAcquire(slots, slot) != null) return false;
            ELEMENT.setRelease(slots, slot, instance);
            writeSequence++;
            return true;
        }

        private void consume(Consumer<PooledInstance> handle) {
            for (;;) {
                int slot = index(readSequence);
                PooledInstance instance = (PooledInstance) ELEMENT.getAcquire(slots, slot);
                if (instance == null) {
                    if (!stopping) {
                        Thread.onSpinWait();
                        continue;
                    }
                    // The stop read sees all accepted publications. Recheck the
                    // slot once after it so an earlier null cannot lose a right.
                    instance = (PooledInstance) ELEMENT.getAcquire(slots, slot);
                    if (instance == null) return;
                }
                try {
                    if (failure == null) handle.accept(instance);
                } catch (RuntimeException | Error error) {
                    record(error);
                } finally {
                    try {
                        instance.releaseReference();
                    } catch (RuntimeException | Error error) {
                        record(error);
                    } finally {
                        ELEMENT.setRelease(slots, slot, null);
                        readSequence++;
                    }
                }
            }
        }

        private void record(Throwable error) {
            if (failure == null) failure = error;
            else if (failure != error) failure.addSuppressed(error);
        }

        // A timeout leaves accepted rights with the relay and close may be retried.
        @Override public void close() {
            if (closed) return;
            stopping = true;
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(SECONDS);
            boolean interrupted = false;
            try {
                while (relay.isAlive()) {
                    long remaining = deadline - System.nanoTime();
                    if (remaining <= 0) throw new IllegalStateException("Timed out draining the inbox");
                    try {
                        TimeUnit.NANOSECONDS.timedJoin(relay, remaining);
                    } catch (InterruptedException error) {
                        interrupted = true;
                    }
                }
            } finally {
                if (interrupted) Thread.currentThread().interrupt();
            }
            closed = true;
            if (failure != null) throw new IllegalStateException("Relay failed", failure);
        }

        private static int index(long sequence) { return (int) sequence & (DEPTH - 1); }
    }

    private static FutureTask<Void> start(Callable<Void> task) {
        var future = new FutureTask<>(task);
        Thread.ofPlatform().daemon().start(future);
        return future;
    }

    private static ArrayBlockingQueue<PooledInstance> stock(int capacity) {
        var stock = new ArrayBlockingQueue<PooledInstance>(capacity);
        for (int n = 0; n < capacity; n++) stock.add(new PooledInstance(stock));
        return stock;
    }

    private static PooledInstance take(ArrayBlockingQueue<PooledInstance> stock) throws InterruptedException {
        PooledInstance instance = stock.poll(SECONDS, TimeUnit.SECONDS);
        if (instance == null) throw new AssertionError("Timed out waiting for an instance");
        return instance;
    }

    private static void send(Inbox inbox, PooledInstance instance, int sequence) {
        boolean sent = false;
        try {
            instance.fill(sequence);
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(SECONDS);
            while (!(sent = inbox.tryOffer(instance))) {
                if (System.nanoTime() - deadline >= 0) throw new AssertionError("Producer timed out");
                Thread.onSpinWait();
            }
        } finally {
            if (!sent) instance.releaseReference();
        }
    }

    private static void verifyRejected(Inbox inbox, PooledInstance instance, String message) {
        boolean sent = false;
        try {
            sent = inbox.tryOffer(instance);
            if (sent) throw new AssertionError(message);
        } finally {
            if (!sent) instance.releaseReference();
        }
    }

    private static void verifyWrap() throws Exception {
        var stock = stock(2);
        var delayed = new ArrayBlockingQueue<PooledInstance>(1);
        var mayRead = new CountDownLatch(1);
        int[] next = {0};
        var slowerReader = start(() -> {
            PooledInstance instance = take(delayed);
            try {
                if (!mayRead.await(SECONDS, TimeUnit.SECONDS)) throw new AssertionError("No wraparound observed");
                instance.verify(0);
            } finally {
                instance.releaseReference();
            }
            return null;
        });

        try (var inbox = new Inbox(instance -> {
            int expected = next[0]++;
            if (expected == 0) {
                if (!instance.retainOwnedReference()) throw new AssertionError("Cannot share the first instance");
                boolean sent = false;
                try {
                    sent = delayed.offer(instance);
                    if (!sent) throw new AssertionError("Delayed reader inbox is full");
                } finally {
                    if (!sent) instance.releaseReference();
                }
            }
            instance.verify(expected);
        })) {
            PooledInstance first = take(stock);
            send(inbox, first, 0);
            PooledInstance second = take(stock);
            send(inbox, second, 1);
            for (int sequence = 2; sequence <= DEPTH; sequence++) {
                PooledInstance recycled = take(stock);
                if (recycled != second) {
                    recycled.releaseReference();
                    throw new AssertionError("Instances did not recycle out of order");
                }
                send(inbox, recycled, sequence);
            }
            // Sequence DEPTH has overwritten the first slot, and sequence 0 is still live.
            mayRead.countDown();
            slowerReader.get(SECONDS, TimeUnit.SECONDS);
        } finally {
            mayRead.countDown();
        }
        if (stock.size() != 2 || next[0] != DEPTH + 1) throw new AssertionError("Pool or transport not drained");
    }

    private static void verifyFailure() throws InterruptedException {
        var stock = stock(DEPTH + 1);
        var mayFail = new CountDownLatch(1);
        var expected = new IllegalArgumentException("Deliberately failed relay");
        int[] handled = {0};
        var inbox = new Inbox(instance -> {
            handled[0]++;
            try {
                if (!mayFail.await(SECONDS, TimeUnit.SECONDS)) throw new AssertionError("Failure test timed out");
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                throw new IllegalStateException(error);
            }
            throw expected;
        });
        try (inbox) {
            try {
                for (int sequence = 0; sequence < DEPTH; sequence++) send(inbox, take(stock), sequence);
                verifyRejected(inbox, take(stock), "Full inbox accepted an instance");
            } finally {
                mayFail.countDown();
            }
        } catch (IllegalStateException reported) {
            if (reported.getCause() != expected) throw reported;
            if (handled[0] != 1 || stock.size() != DEPTH + 1)
                throw new AssertionError("Relay repeated work or leaked an accepted right");
            verifyRejected(inbox, take(stock), "Closed inbox accepted an instance");
            if (stock.size() != DEPTH + 1) throw new AssertionError("Rejection consumed the sender's right");
            return;
        }
        throw new AssertionError("Relay failure was not reported");
    }

    public static void main(String[] args) throws Exception {
        verifyWrap();
        verifyFailure();
        System.out.println("SPSC handoff, out-of-order recycling and failure drain passed");
    }
}
