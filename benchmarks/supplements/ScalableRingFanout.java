package bench;

import com.lmax.disruptor.BusySpinWaitStrategy;
import com.lmax.disruptor.EventHandler;
import com.lmax.disruptor.RingBuffer;
import com.lmax.disruptor.dsl.Disruptor;
import com.lmax.disruptor.dsl.ProducerType;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.BenchmarkParams;
import reftracker.RefTracker;
import io.netty.util.AbstractReferenceCounted;
import org.eclipse.jetty.io.ArrayByteBufferPool;
import org.eclipse.jetty.io.RetainableByteBuffer;

/** Measures completed fan-out on one Disruptor shared by the JMH producers. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class ScalableRingFanout {
    private static final int BATCH = 16;

    static final class Lifetime extends RefTracker {
        long returns;
        void begin(String key) { id = key; }
        @Override protected void release() { returns++; }
    }

    static final class NetCounter extends AbstractReferenceCounted {
        long returns;
        @Override public NetCounter touch(Object hint) { return this; }
        @Override protected void deallocate() { returns++; setRefCnt(1); }
    }
    static final class Monitor {
        private int owners = 1;
        long returns;
        synchronized void retain(int count) { owners += count; }
        synchronized void drop() {
            if (--owners == 0) { returns++; owners = 1; }
        }
    }
    static class Frame {
        byte[] bytes;
        long sequence = -1;
        Frame(int size) { bytes = new byte[size]; }
        void begin(long seq, int extraReaders) {}
        void drop() {}
        void verify(long checkouts) {}
        void fill(long seq) {
            sequence = seq;
            int start = seed(seq);
            for (int i = 0; i < bytes.length; i++) bytes[i] = (byte)(start + i);
        }
    }

    static final class TrackedFrame extends Frame {
        final Lifetime life = new Lifetime();
        TrackedFrame(int size) { super(size); }
        @Override void begin(long seq, int extraReaders) {
            life.begin(((seq / BATCH) & 1) == 0 ? "even" : "odd");
            if (!life.retainOwnedReferences(extraReaders)) throw new AssertionError("Admission");
        }
        @Override void drop() { life.releaseReference(); }
        @Override void verify(long checkouts) {
            if (life.returns != checkouts) throw new AssertionError("Missing final return");
        }
    }
    static final class NetFrame extends Frame {
        final NetCounter life = new NetCounter();
        NetFrame(int size) { super(size); }
        @Override void begin(long seq, int extraReaders) {
            if (extraReaders > 0) life.retain(extraReaders);
        }
        @Override void drop() { life.release(); }
        @Override void verify(long n) {
            if (life.returns != n || life.refCnt() != 1) throw new AssertionError("Netty count");
        }
    }
    static final class MonitorFrame extends Frame {
        final Monitor life = new Monitor();
        MonitorFrame(int size) { super(size); }
        @Override void begin(long seq, int extraReaders) {
            if (extraReaders > 0) life.retain(extraReaders);
        }
        @Override void drop() { life.drop(); }
        @Override void verify(long n) {
            if (life.returns != n) throw new AssertionError("Monitor count");
        }
    }
    static final class JettyFrame extends Frame {
        final int size;
        final ArrayByteBufferPool pool;
        RetainableByteBuffer buffer;
        JettyFrame(int size, ArrayByteBufferPool pool) { super(0); this.size = size; this.pool = pool; }
        @Override void begin(long seq, int extraReaders) {
            buffer = pool.acquire(size, false);
            var bb = buffer.getByteBuffer();
            if (bb.capacity() != size || bb.arrayOffset() != 0) throw new AssertionError("Buffer geometry");
            bytes = bb.array();
            for (int i = 0; i < extraReaders; i++) buffer.retain();
        }
        @Override void drop() { buffer.release(); }
    }

    static int seed(long seq) { return (int)(seq ^ (seq >>> 8)) & 255; }
    static long signal(long seq, int sum) { return Long.rotateLeft(seq, 17) ^ (sum * 0x9e3779b1L); }

    static final class Entry {
        Frame frame;
        Entry(Frame frame) { this.frame = frame; }
    }

    static final class Reader implements EventHandler<Entry> {
        long next;
        long checksum;
        volatile boolean broken;
        @Override public void onEvent(Entry entry, long sequence, boolean endOfBatch) {
            Frame frame = entry.frame;
            try {
                if (sequence != next++ || frame == null || frame.sequence != sequence)
                    throw new AssertionError("Unexpected sequence");
                try {
                    int sum = 0;
                    for (byte b : frame.bytes) sum += b & 255;
                    checksum += signal(sequence, sum);
                } finally {
                    frame.drop();
                }
            } catch (Throwable e) {
                broken = true;
            }
        }
    }

    @State(Scope.Benchmark)
    public static class Pipeline {
        @Param({"native", "tracked", "monitor", "netty", "jetty", "gc"}) public String mode;
        @Param({"64","256","512","1024","4096","16384","32768","65536"}) public int size;
        @Param({"3"}) public int readers;
        @Param({"single"}) public String publication;
        private Reader[] handlers;
        private Disruptor<Entry> disruptor;
        private RingBuffer<Entry> ring;
        private int capacity;

        private ArrayByteBufferPool buffers;
        private boolean fresh;

        @Setup public void start(BenchmarkParams benchmark) {
            if (readers < 1) throw new IllegalArgumentException("At least one reader is required");
            ProducerType producerType = switch (publication) {
                case "single" -> ProducerType.SINGLE;
                case "multi" -> ProducerType.MULTI;
                default -> throw new IllegalArgumentException(publication);
            };
            if (producerType == ProducerType.SINGLE && benchmark.getThreads() != 1)
                throw new IllegalArgumentException("SINGLE publication requires one JMH producer");
            capacity = producerType == ProducerType.SINGLE ? BATCH : 4 * BATCH;
            handlers = new Reader[readers];
            for (int i = 0; i < readers; i++) handlers[i] = new Reader();
            fresh = mode.equals("gc");
            if (mode.equals("jetty")) buffers = new ArrayByteBufferPool(0, size, 2 * size, capacity);
            disruptor = new Disruptor<>(() -> new Entry(switch (mode) {
                case "gc" -> null;
                case "native" -> new Frame(size);
                case "tracked" -> new TrackedFrame(size);
                case "netty" -> new NetFrame(size);
                case "monitor" -> new MonitorFrame(size);
                case "jetty" -> new JettyFrame(size, buffers);
                default -> throw new AssertionError(mode);
            }), capacity,
                    Thread.ofPlatform().daemon().factory(), producerType, new BusySpinWaitStrategy());
            disruptor.handleEventsWith(handlers);
            ring = disruptor.start();
        }
        @TearDown public void verify() {
            try {
                int[] sums = new int[256];
                for (int v = 0; v < sums.length; v++)
                    for (int j = 0; j < size; j++) sums[v] += (v + j) & 255;
                // MULTI advances the cursor at claim time. Every JMH producer waits
                // for all readers through its last publication before it returns.
                long last = ring.getCursor();
                long expected = 0;
                for (long i = 0; i <= last; i++) expected += signal(i, sums[seed(i)]);
                for (Reader reader : handlers)
                    if (disruptor.getSequenceValueFor(reader) != last || reader.broken
                            || reader.next != last + 1 || reader.checksum != expected)
                        throw new AssertionError("Incomplete reader");
                for (int slot = 0; slot < capacity; slot++) {
                    long checkouts = last < slot ? 0 : (last - slot) / capacity + 1;
                    Frame frame = ring.get(slot).frame;
                    if (frame != null) frame.verify(checkouts);
                    else if (checkouts != 0) throw new AssertionError("Missing frame");
                }
                if (buffers != null) {
                    long available = buffers.getAvailableHeapByteBufferCount();
                    if (available != buffers.getHeapByteBufferCount()
                            || (capacity == BATCH && last >= 0 && available != BATCH))
                        throw new AssertionError("Missing Jetty buffers");
                }
            } finally { disruptor.halt(); }
        }
    }

    @Benchmark @OperationsPerInvocation(BATCH)
    public long publish(Pipeline p) {
        long last = p.ring.next(BATCH);
        long first = last - BATCH + 1;
        try {
            for (long seq = first; seq <= last; seq++) {
                Entry entry = p.ring.get(seq);
                if (p.fresh) entry.frame = new Frame(p.size);
                Frame f = entry.frame;
                f.begin(seq, p.readers - 1);
                f.fill(seq);
            }
        } finally {
            // A failed publisher must still advance its claim so peers can drain.
            // Readers reject unfilled slots by sequence, and JMH reports the failure.
            p.ring.publish(first, last);
        }
        for (Reader reader : p.handlers)
            while (p.disruptor.getSequenceValueFor(reader) < last) Thread.onSpinWait();
        return last;
    }
}
