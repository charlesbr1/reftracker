package bench;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.HashSet;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.Blackhole;
import reftracker.RefTracker;

/** Sweeps the capacity of the local SPSC relay with a fixed asynchronous reader and stock. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class SpscCapacity {
    private static final int WINDOW = 128;
    private static final int WRAP_DISTANCE = 64;
    private static final String[] IDS = {"even", "odd"};

    private static final class Frame extends RefTracker {
        final byte[] data;
        final ArrayBlockingQueue<Frame> stock;
        long sequence;

        Frame(int bytes, ArrayBlockingQueue<Frame> stock) {
            data = new byte[bytes];
            this.stock = stock;
        }

        void fill(long sequence) {
            id = IDS[(int) (sequence / 16) & 1];
            this.sequence = sequence;
            int salt = salt(sequence);
            for (int i = 0; i < data.length; i++) data[i] = (byte) pattern(salt, i);
        }

        @Override protected void release() { stock.add(this); }
    }

    /** Each role owns its cursor. The relay clears the slot after its own final access. */
    private static final class Spsc {
        private static final VarHandle ELEMENT = MethodHandles.arrayElementVarHandle(Object[].class);
        private final Object[] slots;
        private final int mask;
        private long writeSequence;
        private long readSequence;

        Spsc(int capacity) {
            if (capacity < 1 || capacity > WRAP_DISTANCE || Integer.bitCount(capacity) != 1)
                throw new IllegalArgumentException("Capacity must be a power of two up to 64");
            slots = new Object[capacity];
            mask = capacity - 1;
        }

        boolean hasCapacity() { return emptyAt(writeSequence); }

        void publish(Frame frame) {
            ELEMENT.setRelease(slots, index(writeSequence), frame);
            writeSequence++;
        }

        Frame peek() { return (Frame) ELEMENT.getAcquire(slots, index(readSequence)); }

        void complete() {
            ELEMENT.setRelease(slots, index(readSequence), null);
            readSequence++;
        }

        boolean emptyAt(long sequence) { return ELEMENT.getAcquire(slots, index(sequence)) == null; }

        private int index(long sequence) { return (int) sequence & mask; }
    }

    private static int salt(long sequence) { return (int) (sequence ^ (sequence >>> 7) ^ (sequence >>> 17)) & 127; }
    private static int pattern(int salt, int offset) { return salt + (offset & 63); }

    @State(Scope.Thread)
    public static class Pipeline {
        @Param({"1", "2", "4", "8", "16", "64"}) public int capacity;
        @Param({"64", "4096"}) public int bytes;

        private final ArrayBlockingQueue<Frame> stock = new ArrayBlockingQueue<>(WINDOW);
        private final Frame[] inbox = new Frame[WINDOW];
        private Spsc transport;
        private Thread relay;
        private Thread reader;
        private long submitted = -1;
        private long checkedWraps;
        private volatile long delegated = -1;
        private volatile long completed = -1;
        private volatile boolean stop;
        private volatile Throwable failure;

        @Setup public void start() {
            if (bytes < 64 || Integer.bitCount(bytes) != 1) throw new IllegalArgumentException("Payload size");
            transport = new Spsc(capacity);
            for (int i = 0; i < WINDOW; i++) stock.add(new Frame(bytes, stock));
            relay = Thread.ofPlatform().daemon().name("spsc-capacity-relay").start(this::relay);
            reader = Thread.ofPlatform().daemon().name("spsc-capacity-reader").start(this::consume);
        }

        private boolean waiting() {
            Thread.onSpinWait();
            return !stop && failure == null;
        }

        private void relay() {
            try {
                for (long sequence = 0; ; sequence++) {
                    Frame frame;
                    while ((frame = transport.peek()) == null) if (!waiting()) return;
                    try {
                        if (!frame.retainOwnedReference()) throw new AssertionError("Reference admission");
                        inbox[(int) sequence & (WINDOW - 1)] = frame;
                        delegated = sequence;
                        int pivot = (int) sequence & (bytes - 1);
                        if (frame.sequence != sequence || frame.data[pivot] != (byte) pattern(salt(sequence), pivot))
                            throw new AssertionError("Relay observed the wrong frame");
                    } finally {
                        frame.releaseReference();
                        transport.complete();
                    }
                }
            } catch (Throwable error) { failure = error; }
        }

        private void consume() {
            try {
                for (long sequence = 0; ; sequence++) {
                    int slot = (int) sequence & (WINDOW - 1);
                    // The same deterministic lag forces the first transport slot
                    // to have wrapped at least once at every measured capacity.
                    long required = slot == 0 ? sequence + WRAP_DISTANCE : sequence;
                    while (delegated < required) if (!waiting()) return;
                    Frame frame = inbox[slot];
                    try {
                        if (frame.sequence != sequence) throw new AssertionError("Reader observed the wrong frame");
                        long sum = 0;
                        for (byte value : frame.data) sum += value & 255;
                        if (sum != (long) bytes * salt(sequence) + (long) (bytes / 64) * 2016)
                            throw new AssertionError("Asynchronous data changed");
                        Blackhole.consumeCPU(256);
                    } finally {
                        frame.releaseReference();
                        inbox[slot] = null;
                    }
                    if (slot == 0) checkedWraps++;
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
                while (!transport.hasCapacity()) {
                    check();
                    Thread.onSpinWait();
                }
                check();
                Frame frame = stock.remove();
                frame.fill(sequence);
                transport.publish(frame);
            }
            while (completed < last || !transport.emptyAt(last)) {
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
            reader.join(5000);
            check();
            if (relay.isAlive() || reader.isAlive() || completed != submitted || delegated != submitted
                    || checkedWraps * WINDOW != submitted + 1 || transport.readSequence != submitted + 1
                    || transport.writeSequence != submitted + 1 || stock.size() != WINDOW
                    || new HashSet<>(stock).size() != WINDOW)
                throw new AssertionError("Incomplete drain");
            for (int slot = 0; slot < capacity; slot++)
                if (!transport.emptyAt(slot)) throw new AssertionError("Transport slot still holds a frame");
            for (Frame frame : inbox) if (frame != null) throw new AssertionError("Reader task still queued");
        }
    }

    @Benchmark @OperationsPerInvocation(WINDOW)
    public long handoff(Pipeline pipeline) { return pipeline.handoffWindow(); }
}
