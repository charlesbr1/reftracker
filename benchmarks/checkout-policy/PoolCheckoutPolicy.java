package bench;

import java.util.Objects;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.BenchmarkParams;
import org.openjdk.jmh.infra.ThreadParams;
import reftracker.PoolCheckout;
import reftracker.RefTracker;

/** Compares manual checkout and the helper using independent producer stocks. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class PoolCheckoutPolicy {
    private static final int CAPACITY = 16;
    private static final int BYTES = 64;

    private static final class Frame extends RefTracker {
        private final ArrayBlockingQueue<Frame> home;
        private final byte[] data = new byte[BYTES];

        Frame(ArrayBlockingQueue<Frame> home) { this.home = home; }

        @Override protected void release() {
            if (home != null) home.add(this);
        }

        int fillAndVerify(int start) {
            for (int i = 0; i < BYTES; i++) data[i] = (byte) (start + i);
            int sum = 0;
            for (byte value : data) sum += value & 255;
            if (sum != BYTES * start + BYTES * (BYTES - 1) / 2)
                throw new AssertionError("Payload changed during checkout");
            return sum;
        }
    }

    @State(Scope.Thread)
    public static class Producer {
        @Param({"available"}) public String stock;

        private ArrayBlockingQueue<Frame> queue;
        private Frame[] prepared;
        private Supplier<Frame> allocator;
        private int seed;
        private long checkouts;
        private long allocations;
        private Frame lastTransient;

        @Setup public void prepare(ThreadParams thread, BenchmarkParams benchmark) {
            int initial = switch (stock) {
                case "available" -> CAPACITY;
                case "empty" -> 0;
                default -> throw new IllegalArgumentException(stock);
            };
            if (initial == 0 && !benchmark.getBenchmark().endsWith("TakeOrAllocate"))
                throw new IllegalArgumentException("Empty stock is only measured for takeOrAllocate");
            queue = new ArrayBlockingQueue<>(CAPACITY);
            prepared = new Frame[initial];
            for (int i = 0; i < initial; i++) {
                Frame frame = new Frame(queue);
                prepared[i] = frame;
                queue.add(frame);
            }
            allocator = this::allocate;
            seed = thread.getThreadIndex() * 13;
        }

        private Frame allocate() {
            allocations++;
            Frame frame = new Frame(null);
            // Let the frame escape the invocation so the empty case measures heap allocation.
            lastTransient = frame;
            return frame;
        }

        private int complete(Frame frame) {
            try {
                return frame.fillAndVerify((int) (seed + ++checkouts) & 127);
            } finally {
                frame.releaseReference();
            }
        }

        @TearDown public void verify() {
            long expectedAllocations = prepared.length == 0 ? checkouts : 0;
            if (allocations != expectedAllocations || (lastTransient == null) != (expectedAllocations == 0))
                throw new AssertionError("Supplier did not run exactly once per empty checkout");
            if (queue.size() != prepared.length) throw new AssertionError("Incorrect final stock size");
            for (Frame frame : prepared) {
                if (!queue.contains(frame)) throw new AssertionError("A prepared frame is missing");
            }
        }
    }

    @Benchmark
    public int manualTakeOrWait(Producer producer) throws InterruptedException {
        return producer.complete(producer.queue.take());
    }

    @Benchmark
    public int helperTakeOrWait(Producer producer) throws InterruptedException {
        return producer.complete(PoolCheckout.takeOrWait(producer.queue));
    }

    @Benchmark
    public int manualTakeOrThrow(Producer producer) {
        return producer.complete(producer.queue.remove());
    }

    @Benchmark
    public int helperTakeOrThrow(Producer producer) {
        return producer.complete(PoolCheckout.takeOrThrow(producer.queue));
    }

    @Benchmark
    public int manualTakeOrAllocate(Producer producer) {
        Frame frame = producer.queue.poll();
        if (frame == null) frame = Objects.requireNonNull(producer.allocator.get(), "allocator returned null");
        return producer.complete(frame);
    }

    @Benchmark
    public int helperTakeOrAllocate(Producer producer) {
        return producer.complete(PoolCheckout.takeOrAllocate(producer.queue, producer.allocator));
    }
}
