package bench;

import com.lmax.disruptor.BusySpinWaitStrategy;
import com.lmax.disruptor.RingBuffer;
import com.lmax.disruptor.Sequence;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.Blackhole;
import reftracker.RefTracker;

/** Changes only the bounded producer-to-relay transport in a leased-frame pipeline. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class HybridTransport {
    private static final int DEPTH = 4;
    private static final int WINDOW = 16;
    private static final String[] IDS = {"even", "odd"};

    static final class Frame extends RefTracker {
        final byte[] data;
        final ArrayBlockingQueue<Frame> stock;
        long sequence;

        Frame(int bytes, ArrayBlockingQueue<Frame> stock) {
            this.data = new byte[bytes];
            this.stock = stock;
        }

        void fill(long sequence) {
            id = IDS[(int)(sequence / WINDOW) & 1];
            this.sequence = sequence;
            int salt = salt(sequence);
            for (int i = 0; i < data.length; i++) data[i] = (byte) pattern(salt, i);
        }

        @Override protected void release() { stock.add(this); }
    }

    static final class Slot { Frame frame; }

    static int salt(long sequence) {
        return (int)(sequence ^ (sequence >>> 7) ^ (sequence >>> 17)) & 127;
    }

    static int pattern(int salt, int offset) { return salt + (offset & 63); }

    @State(Scope.Thread)
    public static class Pipeline {
        @Param({"disruptor", "arrayBlockingQueue"}) public String transport;
        @Param({"64", "4096", "1048576"}) public int bytes;

        private final ArrayBlockingQueue<Frame> stock = new ArrayBlockingQueue<>(WINDOW);
        private final Frame[] inbox = new Frame[WINDOW];
        private final Sequence relayed = new Sequence();
        private RingBuffer<Slot> ring;
        private ArrayBlockingQueue<Frame> queue;
        private Thread relay;
        private Thread worker;
        private long submitted = -1;
        private long checkedWraps;
        private volatile long delegated = -1;
        private volatile long completed = -1;
        private volatile boolean stop;
        private volatile Throwable failure;

        @Setup public void start() {
            if (bytes < 64 || Integer.bitCount(bytes) != 1) throw new IllegalArgumentException("payload size");
            for (int i = 0; i < WINDOW; i++) stock.add(new Frame(bytes, stock));
            switch (transport) {
                case "disruptor" -> {
                    ring = RingBuffer.createSingleProducer(Slot::new, DEPTH, new BusySpinWaitStrategy());
                    ring.addGatingSequences(relayed);
                }
                case "arrayBlockingQueue" -> queue = new ArrayBlockingQueue<>(DEPTH);
                default -> throw new IllegalArgumentException(transport);
            }
            relay = Thread.ofPlatform().daemon().name("transport-relay").start(this::relay);
            worker = Thread.ofPlatform().daemon().name("transport-reader").start(this::consume);
        }

        private boolean waitForWorker() {
            Thread.onSpinWait();
            return !stop && failure == null;
        }

        private Frame receive(long sequence) {
            if (ring != null) {
                while (ring.getCursor() < sequence) if (!waitForWorker()) return null;
                Slot slot = ring.get(sequence);
                Frame frame = slot.frame;
                slot.frame = null;
                if (frame == null) throw new AssertionError("Missing ring publication");
                return frame;
            }
            for (;;) {
                Frame frame = queue.poll();
                if (frame != null || !waitForWorker()) return frame;
            }
        }

        private void relay() {
            try {
                for (long sequence = 0; ; sequence++) {
                    Frame frame = receive(sequence);
                    if (frame == null) return;
                    if (!frame.retainOwnedReference()) throw new AssertionError("Unexpected admission limit");
                    inbox[(int) sequence & (WINDOW - 1)] = frame;
                    delegated = sequence;
                    // The relay keeps its right after delegating the worker's right.
                    int pivot = (int) sequence & (bytes - 1);
                    if (frame.sequence != sequence || frame.data[pivot] != (byte) pattern(salt(sequence), pivot))
                        throw new AssertionError("Relay observed the wrong frame");
                    frame.releaseReference();
                    relayed.set(sequence);
                }
            } catch (Throwable error) { failure = error; }
        }

        private void consume() {
            try {
                for (long sequence = 0; ; sequence++) {
                    // The first item of each window survives reuse of its transport slot.
                    boolean first = (sequence & (WINDOW - 1)) == 0;
                    long required = first ? sequence + DEPTH : sequence;
                    while (delegated < required) if (!waitForWorker()) return;
                    int index = (int) sequence & (WINDOW - 1);
                    Frame frame = inbox[index];
                    if (frame.sequence != sequence) throw new AssertionError("Reader observed the wrong frame");
                    long sum = 0;
                    for (byte value : frame.data) sum += value & 255;
                    if (sum != (long) bytes * salt(sequence) + (long)(bytes / 64) * 2016)
                        throw new AssertionError("Asynchronous data changed");
                    Blackhole.consumeCPU(256);
                    frame.releaseReference();
                    inbox[index] = null;
                    if (first) checkedWraps++;
                    completed = sequence;
                }
            } catch (Throwable error) { failure = error; }
        }

        private void check() {
            if (failure != null) throw new AssertionError("Pipeline failed", failure);
        }

        long handoffWindow() {
            long last = submitted + WINDOW;
            for (long sequence = submitted + 1; sequence <= last; sequence++) {
                // Both transports admit at most DEPTH frames through the end of relay processing.
                while (sequence - DEPTH > relayed.get()) {
                    check();
                    Thread.onSpinWait();
                }
                check();
                Frame frame = stock.remove();
                frame.fill(sequence);
                if (ring != null) {
                    long claimed = ring.next();
                    if (claimed != sequence) throw new AssertionError("Unexpected transport sequence");
                    ring.get(claimed).frame = frame;
                    ring.publish(claimed);
                } else if (!queue.offer(frame)) throw new AssertionError("Backlog limit violated");
            }
            while (completed < last || relayed.get() < last) {
                check();
                Thread.onSpinWait();
            }
            check();
            submitted = last;
            return last;
        }

        @TearDown public void finish() throws InterruptedException {
            stop = true;
            relay.join(5000);
            worker.join(5000);
            check();
            if (relay.isAlive() || worker.isAlive() || completed != submitted || relayed.get() != submitted
                    || checkedWraps * WINDOW != submitted + 1 || stock.size() != WINDOW)
                throw new AssertionError("Incomplete drain");
            if (queue != null && !queue.isEmpty()) throw new AssertionError("Transport still queued");
            if (ring != null) for (int i = 0; i < DEPTH; i++)
                if (ring.get(i).frame != null) throw new AssertionError("Ring slot still holds a frame");
            for (Frame frame : inbox) if (frame != null) throw new AssertionError("Task still queued");
        }
    }

    @Benchmark @OperationsPerInvocation(WINDOW)
    public long handoff(Pipeline pipeline) { return pipeline.handoffWindow(); }
}
