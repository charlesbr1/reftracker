import com.lmax.disruptor.BlockingWaitStrategy;
import com.lmax.disruptor.BusySpinWaitStrategy;
import com.lmax.disruptor.EventTranslatorOneArg;
import com.lmax.disruptor.RingBuffer;
import com.lmax.disruptor.WaitStrategy;
import com.lmax.disruptor.dsl.Disruptor;
import com.lmax.disruptor.dsl.ProducerType;
import java.util.Arrays;
import java.util.Objects;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;
import reftracker.RefTracker;

/** Uses Disruptor 4.0 to transport references to buffers owned by a separate pool. */
public final class DisruptorWorkerHandoff {
    private static final int RING_SIZE = 4;
    private static final int TIMEOUT_SECONDS = 5;

    private static final class Frame extends RefTracker {
        final byte[] bytes = new byte[4096];
        private final ArrayBlockingQueue<Frame> stock;
        int sequence;

        Frame(ArrayBlockingQueue<Frame> stock) { this.stock = stock; }

        void fill(int next) {
            sequence = next;
            Arrays.fill(bytes, (byte) next);
        }

        void check(int expected) {
            require(sequence == expected, "Wrong frame sequence");
            for (byte value : bytes) require(value == (byte) expected, "Frame data changed");
        }

        @Override protected void release() { stock.add(this); }
    }

    private static final class Slot { Frame frame; }

    // The sole producer calls tryPublish, publish and close in sequence.
    // The callback borrows the transport's right for its duration. It must reserve a
    // separate right before passing the frame on to work that could outlive the callback.
    private static final class Transport implements AutoCloseable {
        private static final EventTranslatorOneArg<Slot, Frame> STORE = (slot, seq, frame) -> slot.frame = frame;
        private final Disruptor<Slot> disruptor;
        private final RingBuffer<Slot> ring;
        private Thread relayThread;
        private boolean closed;
        private Throwable failure;

        Transport(Consumer<Frame> handle, WaitStrategy waitStrategy) {
            disruptor = new Disruptor<>(Slot::new, RING_SIZE,
                    task -> relayThread = Thread.ofPlatform().name("frame-relay").unstarted(task),
                    ProducerType.SINGLE, waitStrategy);
            disruptor.handleEventsWith((slot, seq, endOfBatch) -> relay(slot, handle));
            ring = disruptor.start();
        }

        // True transfers the caller's right. False leaves it with the caller.
        boolean tryPublish(Frame frame) {
            Objects.requireNonNull(frame);
            return !closed && ring.tryPublishEvent(STORE, frame);
        }

        // Waits for capacity and transfers the caller's right on success.
        void publish(Frame frame) {
            if (closed) throw new IllegalStateException("Transport is closed");
            ring.publishEvent(STORE, Objects.requireNonNull(frame));
        }

        private void relay(Slot slot, Consumer<Frame> handle) {
            Frame frame = slot.frame;
            slot.frame = null;
            if (frame == null) {
                disruptor.halt();
                return;
            }
            try {
                if (failure == null) handle.accept(frame);
            } catch (RuntimeException | Error thrown) {
                recordFailure(thrown);
            } finally {
                try {
                    frame.releaseReference();
                } catch (RuntimeException | Error thrown) {
                    recordFailure(thrown);
                }
            }
        }

        private void recordFailure(Throwable thrown) {
            if (failure == null) failure = thrown;
            else if (failure != thrown) failure.addSuppressed(thrown);
        }

        @Override public void close() {
            if (closed) return;
            closed = true;
            // Only close can publish null. The relay reaches it after returning all
            // accepted transport rights, including those whose callbacks were skipped.
            ring.publishEvent(STORE, null);
            boolean interrupted = false;
            for (;;) {
                try {
                    relayThread.join();
                    break;
                } catch (InterruptedException e) {
                    interrupted = true;
                }
            }
            if (interrupted) Thread.currentThread().interrupt();
            if (failure != null) throw new IllegalStateException("Relay failed", failure);
        }
    }

    private static ArrayBlockingQueue<Frame> stock(int capacity) {
        var stock = new ArrayBlockingQueue<Frame>(capacity);
        for (int i = 0; i < capacity; i++) stock.add(new Frame(stock));
        return stock;
    }

    private static Frame take(ArrayBlockingQueue<Frame> stock) throws InterruptedException {
        Frame frame = stock.poll(TIMEOUT_SECONDS, TimeUnit.SECONDS);
        require(frame != null, "Timed out waiting for a frame");
        return frame;
    }

    private static void require(boolean valid, String message) {
        if (!valid) throw new AssertionError(message);
    }

    private static void send(Transport transport, Frame frame, int seq, boolean wait) {
        boolean sent = false;
        try {
            frame.fill(seq);
            sent = transport.tryPublish(frame);
            if (!sent && wait) {
                transport.publish(frame);
                sent = true;
            }
            require(sent, "Publication was rejected");
        } finally {
            if (!sent) frame.releaseReference();
        }
    }

    private static void delegate(Frame frame, ArrayBlockingQueue<Frame> inbox) {
        require(frame.retainOwnedReference(), "Could not reserve the asynchronous right");
        boolean sent = false;
        try {
            sent = inbox.offer(frame);
            require(sent, "Asynchronous inbox is full");
        } finally {
            if (!sent) frame.releaseReference();
        }
    }

    private static void verifyRejected(Transport transport, Frame frame, String message) {
        boolean sent = false;
        try {
            sent = transport.tryPublish(frame);
            require(!sent, message);
        } finally {
            if (!sent) frame.releaseReference();
        }
    }

    private static void verifyReuse(WaitStrategy waitStrategy) throws Exception {
        var stock = stock(2);
        var inbox = new ArrayBlockingQueue<Frame>(1);
        var mayRead = new CountDownLatch(1);
        var slow = new FutureTask<Void>(() -> {
            Frame frame = take(inbox);
            try {
                require(mayRead.await(TIMEOUT_SECONDS, TimeUnit.SECONDS), "Did not witness wraparound");
                frame.check(1);
            } finally {
                frame.releaseReference();
            }
            return null;
        });
        Thread worker = Thread.ofPlatform().daemon().name("slow-reader").start(slow);

        try (var transport = new Transport(frame -> {
            int seq = frame.sequence;
            if (seq == 1) delegate(frame, inbox);
            frame.check(seq);  // The relay preserves its own right after delegation.
        }, waitStrategy)) {
            Frame first = take(stock);
            send(transport, first, 1, false);
            Frame second = take(stock);
            send(transport, second, 2, false);
            for (int seq = 3; seq <= RING_SIZE + 1; seq++) {
                Frame recycled = take(stock);
                if (recycled != second) {
                    recycled.releaseReference();
                    throw new AssertionError("Frames did not recycle out of order");
                }
                send(transport, recycled, seq, true);
            }
            // Publication five reused ring sequence zero's physical slot.
            mayRead.countDown();
            slow.get(TIMEOUT_SECONDS, TimeUnit.SECONDS);
        } finally {
            mayRead.countDown();
            worker.join(TimeUnit.SECONDS.toMillis(TIMEOUT_SECONDS));
        }
        require(stock.size() == 2, "A frame was not returned to the stock");
    }

    private static void verifyFailure() throws InterruptedException {
        var stock = stock(RING_SIZE + 1);
        var mayFail = new CountDownLatch(1);
        var expected = new IllegalArgumentException("Deliberately failed relay");
        var transport = new Transport(frame -> {
            try {
                mayFail.await();
            } catch (InterruptedException e) {
                throw new IllegalStateException(e);
            }
            require(frame.sequence == 1, "Ran a callback after the first failure");
            throw expected;
        }, new BlockingWaitStrategy());
        try (transport) {
            try {
                for (int seq = 1; seq <= RING_SIZE; seq++) send(transport, take(stock), seq, false);
                verifyRejected(transport, take(stock), "Full transport accepted a frame");
            } finally {
                mayFail.countDown();
            }
        } catch (IllegalStateException reported) {
            if (reported.getCause() != expected) throw reported;
            require(expected.getSuppressed().length == 0, "A callback ran after the relay failed");
            require(stock.size() == RING_SIZE + 1, "A failed or skipped callback leaked a right");
            verifyRejected(transport, take(stock), "Closed transport accepted a frame");
            require(stock.size() == RING_SIZE + 1, "Rejected publication consumed the sender's right");
            return;
        }
        throw new AssertionError("Relay failure was not reported");
    }

    public static void main(String[] args) throws Exception {
        verifyReuse(new BusySpinWaitStrategy());
        verifyFailure();
        System.out.println("Disruptor handoff, out-of-order reuse and shutdown passed.");
    }
}
