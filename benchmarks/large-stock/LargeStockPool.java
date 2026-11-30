package bench;

import java.lang.management.ManagementFactory;
import java.lang.management.MemoryMXBean;
import java.util.Arrays;
import java.util.BitSet;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.ThreadParams;
import reftracker.RefTracker;

/** Measures direct checkout from the same bounded stock used by the idle heap probe. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class LargeStockPool {
    private static final int SAMPLE_COUNT = 5;

    private static final class Frame extends RefTracker {
        private final ArrayBlockingQueue<Frame> stock;
        private final int slot;
        private final byte[] data;

        Frame(ArrayBlockingQueue<Frame> stock, int slot, int bytes) {
            this.stock = stock;
            this.slot = slot;
            data = new byte[bytes];
        }

        @Override protected void release() { stock.add(this); }

        int fillAndVerify(int start) {
            for (int i = 0; i < data.length; i++) data[i] = (byte) (start + (i & 63));
            int sum = 0;
            for (byte value : data) sum += value & 255;
            int tail = data.length & 63;
            int expected = data.length * start + (data.length >>> 6) * 2016 + tail * (tail - 1) / 2;
            if (sum != expected) throw new AssertionError("Payload changed during checkout");
            return sum;
        }
    }

    private static final class Stock {
        private final ArrayBlockingQueue<Frame> queue;
        private final int capacity;

        Stock(int capacity, int bytes) {
            this.capacity = capacity;
            queue = new ArrayBlockingQueue<>(capacity);
            for (int slot = 0; slot < capacity; slot++) queue.add(new Frame(queue, slot, bytes));
        }

        void verifyFullyReturned() {
            if (queue.size() != capacity) throw new AssertionError("Incorrect final stock size");
            BitSet returned = new BitSet(capacity);
            for (Frame frame : queue) {
                if (frame.stock != queue || frame.slot < 0 || frame.slot >= capacity || returned.get(frame.slot))
                    throw new AssertionError("Invalid or duplicate frame in final stock");
                returned.set(frame.slot);
            }
        }
    }

    @State(Scope.Benchmark)
    public static class Pool {
        @Param({"64"}) public int bytes;
        @Param({"64"}) public int instances;
        private Stock stock;

        @Setup public void prepare() { stock = new Stock(instances, bytes); }

        @TearDown public void verifyStock() { stock.verifyFullyReturned(); }
    }

    @State(Scope.Thread)
    public static class Writer {
        private int start;

        @Setup public void prepare(ThreadParams thread) { start = thread.getThreadIndex() * 13; }

        int nextStart() {
            start = (start + 1) & 127;
            return start;
        }
    }

    @Benchmark
    public int checkout(Pool pool, Writer writer) throws InterruptedException {
        Frame frame = pool.stock.queue.take();
        try {
            return frame.fillAndVerify(writer.nextStart());
        } finally {
            frame.releaseReference();
        }
    }

    private static void sample(MemoryMXBean memory, long[] used) {
        for (int i = 0; i < used.length; i++) {
            System.gc();
            used[i] = memory.getHeapMemoryUsage().getUsed();
        }
    }

    private static long median(long[] samples) {
        long[] sorted = samples.clone();
        Arrays.sort(sorted);
        return sorted[sorted.length / 2];
    }

    private static void warmClasses() { new Stock(1, 64).verifyFullyReturned(); }

    public static void main(String[] args) {
        int bytes = Integer.parseInt(args[0]);
        int instances = Integer.parseInt(args[1]);
        MemoryMXBean memory = ManagementFactory.getMemoryMXBean();
        warmClasses();
        memory.getHeapMemoryUsage();
        long[] baseline = new long[SAMPLE_COUNT];
        long[] occupied = new long[SAMPLE_COUNT];
        sample(memory, baseline);
        Stock stock = new Stock(instances, bytes);
        sample(memory, occupied);
        stock.verifyFullyReturned();
        long empty = median(baseline);
        long live = median(occupied);
        System.out.printf("""
                {"payload_bytes":%d,"instances":%d,"storage":"ArrayBlockingQueue",\
                "baseline_samples_bytes":%s,"stock_samples_bytes":%s,\
                "heap_used_baseline_bytes":%d,"heap_used_stock_bytes":%d,\
                "live_heap_delta_bytes":%d,"heap_max_bytes":%d}%n""",
                bytes, instances, Arrays.toString(baseline), Arrays.toString(occupied),
                empty, live, live - empty, memory.getHeapMemoryUsage().getMax());
    }
}
