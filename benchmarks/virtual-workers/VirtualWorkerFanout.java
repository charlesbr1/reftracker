package bench;

import java.lang.management.ManagementFactory;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import com.sun.management.ThreadMXBean;
import org.openjdk.jmh.annotations.Benchmark;
import org.openjdk.jmh.annotations.BenchmarkMode;
import org.openjdk.jmh.annotations.Mode;
import org.openjdk.jmh.annotations.OutputTimeUnit;
import org.openjdk.jmh.annotations.Param;
import org.openjdk.jmh.annotations.Scope;
import org.openjdk.jmh.annotations.Setup;
import org.openjdk.jmh.annotations.State;
import org.openjdk.jmh.annotations.TearDown;
import org.openjdk.jmh.annotations.Threads;
import reftracker.RefTracker;

/** Publishes each pooled instance to one or four blocking workers in a fixed topology. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
@Threads(1)
public class VirtualWorkerFanout {
    private static final int BYTES = 64;
    private static final int MAILBOX = 65;
    private static final int TIMEOUT_SECONDS = 15;
    private static final Object STOP = new Object();

    private static final class PooledInstance extends RefTracker {
        final ArrayBlockingQueue<PooledInstance> stock;
        final byte[] payload = new byte[BYTES];
        long sequence;

        PooledInstance(ArrayBlockingQueue<PooledInstance> stock) { this.stock = stock; }

        void fill(long number) {
            sequence = number;
            for (int i = 0; i < payload.length; i++) payload[i] = value(number, i);
        }

        void verify(long expected) {
            if (sequence != expected) throw new AssertionError("Unexpected instance sequence");
            for (int i = 0; i < payload.length; i++)
                if (payload[i] != value(expected, i)) throw new AssertionError("Payload changed while in use");
        }

        private static byte value(long number, int offset) {
            return (byte) ((number ^ (number >>> 11)) + offset);
        }

        @Override protected void release() { stock.add(this); }
    }

    private static final class Worker {
        final ArrayBlockingQueue<Object> mailbox = new ArrayBlockingQueue<>(MAILBOX);
        final Thread thread;
        long completed;

        Worker(Thread.Builder builder, Pipeline pipeline, CountDownLatch ready, int ordinal) {
            thread = builder.unstarted(() -> consume(pipeline, ready, ordinal));
        }

        private void consume(Pipeline pipeline, CountDownLatch ready, int ordinal) {
            int stride = pipeline.recipientGroups;
            long expected = ordinal % stride;
            ready.countDown();
            try {
                for (;;) {
                    Object message = mailbox.take();
                    if (message == STOP) return;
                    PooledInstance instance = (PooledInstance) message;
                    try {
                        if (pipeline.simulatedIo) Thread.sleep(1);
                        instance.verify(expected);
                    } finally {
                        instance.releaseReference();
                    }
                    completed++;
                    expected += stride;
                }
            } catch (Throwable error) {
                pipeline.failure = error;
            }
        }
    }

    @State(Scope.Thread)
    public static class Pipeline {
        @Param({"platform", "virtual"}) public String kind;
        @Param({"1", "16", "64", "256"}) public int workers;
        @Param({"1"}) public int fanout;
        @Param({"checksum", "sleep1ms"}) public String workload;
        @Param({"64"}) public int stockSize;

        private ArrayBlockingQueue<PooledInstance> stock;
        private Worker[] readers;
        private int recipientGroups;
        private boolean simulatedIo;
        private long submitted;
        private volatile Throwable failure;

        @Setup public void start() throws InterruptedException {
            if (workers < 1 || workers > 4096 || (workers & (workers - 1)) != 0 ||
                    (fanout != 1 && fanout != 4) || workers < fanout || stockSize < 1 || stockSize > 4096)
                throw new IllegalArgumentException("Unsupported worker or fan-out count");
            // JMH's GC profiler should use the VM-wide counter, including carrier allocations.
            var allocation = ManagementFactory.getPlatformMXBean(ThreadMXBean.class);
            if (allocation == null || allocation.getTotalThreadAllocatedBytes() < 0)
                throw new IllegalStateException("The VM-wide thread allocation counter is unavailable");

            simulatedIo = switch (workload) {
                case "checksum" -> false;
                case "sleep1ms" -> true;
                default -> throw new IllegalArgumentException(workload);
            };
            recipientGroups = workers / fanout;
            stock = new ArrayBlockingQueue<>(stockSize);
            for (int i = 0; i < stockSize; i++) stock.add(new PooledInstance(stock));
            readers = new Worker[workers];
            var ready = new CountDownLatch(workers);
            Thread.Builder builder = switch (kind) {
                case "platform" -> Thread.ofPlatform().daemon();
                case "virtual" -> Thread.ofVirtual();
                default -> throw new IllegalArgumentException(kind);
            };
            builder.name("reftracker-worker-", 0);
            for (int i = 0; i < readers.length; i++) {
                readers[i] = new Worker(builder, this, ready, i);
                readers[i].thread.start();
            }
            if (!ready.await(TIMEOUT_SECONDS, TimeUnit.SECONDS))
                throw new AssertionError("Workers did not start");
        }

        private void check() {
            Throwable problem = failure;
            if (problem != null) throw new AssertionError("Worker failed", problem);
        }

        private void enqueue(Worker worker, Object message) throws InterruptedException {
            if (!worker.mailbox.offer(message) && !worker.mailbox.offer(message, TIMEOUT_SECONDS, TimeUnit.SECONDS)) {
                check();
                throw new AssertionError("Timed out waiting for a worker mailbox");
            }
        }

        void publish() throws InterruptedException {
            check();
            PooledInstance instance = stock.poll(TIMEOUT_SECONDS, TimeUnit.SECONDS);
            if (instance == null) {
                check();
                throw new AssertionError("Timed out waiting for the fixed stock");
            }
            int unsent = 1;
            try {
                instance.fill(submitted);
                if (fanout > 1 && !instance.retainOwnedReferences(fanout - 1))
                    throw new AssertionError("Fan-out retain failed");
                unsent = fanout;
                int group = (int) submitted & (recipientGroups - 1);
                for (int i = 0; i < fanout; i++) {
                    enqueue(readers[group + i * recipientGroups], instance);
                    unsent--;
                }
                submitted++;
            } finally {
                while (unsent-- > 0) instance.releaseReference();
            }
        }

        @TearDown public void finish() throws InterruptedException {
            check();
            for (Worker reader : readers) enqueue(reader, STOP);
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(TIMEOUT_SECONDS);
            for (int i = 0; i < readers.length; i++) {
                Worker reader = readers[i];
                long remaining = deadline - System.nanoTime();
                if (remaining > 0) TimeUnit.NANOSECONDS.timedJoin(reader.thread, remaining);
                if (reader.thread.isAlive()) throw new AssertionError("Worker did not drain its mailbox");
            }
            check();
            if (stock.size() != stockSize || submitted < recipientGroups)
                throw new AssertionError("Pool did not drain or not all workers were exercised");
            for (int i = 0; i < readers.length; i++) {
                Worker reader = readers[i];
                int group = i % recipientGroups;
                long expected = (submitted + recipientGroups - 1L - group) / recipientGroups;
                if (reader.completed != expected || !reader.mailbox.isEmpty())
                    throw new AssertionError("Unexpected worker task count: " + i);
            }
        }
    }

    @Benchmark public void publish(Pipeline pipeline) throws InterruptedException { pipeline.publish(); }
}
