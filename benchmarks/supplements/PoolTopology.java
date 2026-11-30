package bench;

import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import reftracker.RefTracker;

/** One producer sends pooled frames to one recipient or to every worker. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class PoolTopology {
    private static final int BATCH = 64;
    private static final int BYTES = 64;

    private static final class Frame extends RefTracker {
        private final ArrayBlockingQueue<Frame> stock;
        private final byte[] data = new byte[BYTES];
        private long sequence;

        Frame(ArrayBlockingQueue<Frame> stock) { this.stock = stock; }

        void fill(long next) {
            int start = salt(next);
            for (int i = 0; i < BYTES; i++) data[i] = (byte) (start + i);
            sequence = next;
        }

        void verify(long expected) {
            if (sequence != expected) throw new AssertionError("Unexpected frame sequence");
            int sum = 0;
            for (byte value : data) sum += value & 255;
            if (sum != BYTES * salt(expected) + BYTES * (BYTES - 1) / 2)
                throw new AssertionError("Payload changed during processing");
        }

        @Override protected void release() { stock.add(this); }
    }

    private static int salt(long sequence) { return (int) (sequence ^ (sequence >>> 7)) & 127; }

    @State(Scope.Thread)
    public static class Pipeline {
        @Param({"1", "16", "64"}) public int instances;
        @Param({"1", "3", "9"}) public int workers;
        @Param({"single", "shared"}) public String sharing;

        private ArrayBlockingQueue<Frame> stock;
        private Reader[] readers;
        private boolean shared;
        private int recipient;
        private long published = -1;
        private volatile boolean stopping;
        private volatile Throwable failure;

        @Setup public void start() {
            shared = switch (sharing) {
                case "single" -> false;
                case "shared" -> true;
                default -> throw new IllegalArgumentException(sharing);
            };
            stock = new ArrayBlockingQueue<>(instances);
            for (int i = 0; i < instances; i++) stock.add(new Frame(stock));
            readers = new Reader[workers];
            for (int i = 0; i < workers; i++) readers[i] = new Reader(i);
            for (Reader reader : readers) reader.thread.start();
        }

        private final class Reader implements Runnable {
            // The producer drains after every batch, so no reader can have more
            // than BATCH queued deliveries even if it has not started the batch.
            final ArrayBlockingQueue<Frame> mailbox = new ArrayBlockingQueue<>(BATCH);
            final Thread thread;
            final int index;
            volatile long completed = -1;

            Reader(int index) {
                this.index = index;
                thread = Thread.ofPlatform().daemon().name("pool-reader-" + index).unstarted(this);
            }

            @Override public void run() {
                int stride = shared ? 1 : workers;
                long first = shared ? 0 : index;
                for (long sequence = first; ; sequence += stride) {
                    Frame frame;
                    while ((frame = mailbox.poll()) == null) {
                        if (stopping) return;
                        Thread.onSpinWait();
                    }
                    try {
                        try {
                            frame.verify(sequence);
                        } finally {
                            frame.releaseReference();
                        }
                        completed = sequence;
                    } catch (Throwable error) {
                        // The producer will stop. Drain rights already accepted by this mailbox.
                        failure = error;
                    }
                }
            }

            long expectedAt(long last) {
                if (shared) return last;
                if (last < index) return -1;
                return last - (last - index) % workers;
            }
        }

        private void check() {
            if (failure != null) throw new AssertionError("Pool worker failed", failure);
        }

        private Frame borrow() {
            Frame frame;
            while ((frame = stock.poll()) == null) {
                check();
                Thread.onSpinWait();
            }
            return frame;
        }

        private void send(Frame frame) {
            if (!shared) {
                boolean sent = false;
                try {
                    readers[recipient].mailbox.add(frame);
                    sent = true;
                    if (++recipient == workers) recipient = 0;
                } finally {
                    if (!sent) frame.releaseReference();
                }
                return;
            }
            if (!frame.retainOwnedReferences(workers - 1)) {
                frame.releaseReference();
                throw new AssertionError("Reference admission limit");
            }
            int sent = 0;
            try {
                for (Reader reader : readers) {
                    reader.mailbox.add(frame);
                    sent++;
                }
            } finally {
                for (int unsent = sent; unsent < workers; unsent++) frame.releaseReference();
            }
        }

        long publishBatch() {
            long last = published + BATCH;
            for (long sequence = published + 1; sequence <= last; sequence++) {
                check();
                Frame frame = borrow();
                frame.fill(sequence);
                send(frame);
            }
            for (Reader reader : readers) {
                long expected = reader.expectedAt(last);
                while (reader.completed < expected) {
                    check();
                    Thread.onSpinWait();
                }
            }
            check();
            published = last;
            return last;
        }

        @TearDown public void finish() throws InterruptedException {
            stopping = true;
            for (Reader reader : readers) reader.thread.join(5000);
            check();
            for (Reader reader : readers) {
                if (reader.thread.isAlive() || reader.completed != reader.expectedAt(published) || !reader.mailbox.isEmpty())
                    throw new AssertionError("Worker did not drain its accepted deliveries");
            }
            if (stock.size() != instances) throw new AssertionError("Pool did not recover every instance");
        }
    }

    @Benchmark @OperationsPerInvocation(BATCH)
    public long publish(Pipeline pipeline) { return pipeline.publishBatch(); }
}
