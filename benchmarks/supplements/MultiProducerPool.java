package bench;

import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.ThreadParams;
import reftracker.RefTracker;

/** JMH producer threads borrow, use and return instances from one shared pool. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class MultiProducerPool {
    private static final int BYTES = 64;

    private static final class Frame extends RefTracker {
        private final ArrayBlockingQueue<Frame> stock;
        private final byte[] data = new byte[BYTES];

        Frame(ArrayBlockingQueue<Frame> stock) { this.stock = stock; }

        @Override protected void release() { stock.add(this); }

        int fillAndVerify(int start) {
            for (int i = 0; i < data.length; i++) data[i] = (byte) (start + i);
            int sum = 0;
            for (byte value : data) sum += value & 255;
            if (sum != BYTES * start + BYTES * (BYTES - 1) / 2)
                throw new AssertionError("Payload changed during checkout");
            return sum;
        }
    }

    @State(Scope.Benchmark)
    public static class Pool {
        @Param({"1", "16", "64"}) public int instances;

        private ArrayBlockingQueue<Frame> stock;
        private Frame[] prepared;

        @Setup public void prepare() {
            stock = new ArrayBlockingQueue<>(instances);
            prepared = new Frame[instances];
            for (int i = 0; i < instances; i++) {
                Frame frame = new Frame(stock);
                prepared[i] = frame;
                stock.add(frame);
            }
        }

        @TearDown public void verifyStock() {
            if (stock.size() != instances) throw new AssertionError("Incorrect final stock size");
            for (Frame frame : prepared) {
                if (!stock.contains(frame)) throw new AssertionError("A prepared instance is missing");
            }
        }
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
        Frame frame = pool.stock.take();
        try {
            return frame.fillAndVerify(writer.nextStart());
        } finally {
            frame.releaseReference();
        }
    }
}
