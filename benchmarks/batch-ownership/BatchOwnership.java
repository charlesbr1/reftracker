package bench;

import com.lmax.disruptor.BusySpinWaitStrategy;
import com.lmax.disruptor.EventHandler;
import com.lmax.disruptor.RingBuffer;
import com.lmax.disruptor.dsl.Disruptor;
import com.lmax.disruptor.dsl.ProducerType;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import reftracker.RefTracker;

/** Measures ownership granularity against the same fixed-reader Disruptor gating. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class BatchOwnership {
    private static final int BYTES = 64;
    private static final int RING_GROUPS = 16;
    private static final int MESSAGES = 256;
    private static final int READERS = 3;

    private enum Ownership { nativeRing, perMessage, perGroup }

    private static final class Lifetime extends RefTracker {
        long returns;

        @Override protected void release() { returns++; }
    }

    private static final class Group {
        final byte[] data;
        final Lifetime[] scopes;
        long sequence = -1;

        Group(int messages, Ownership mode) {
            data = new byte[messages * BYTES];
            scopes = new Lifetime[switch (mode) {
                case nativeRing -> 0;
                case perMessage -> messages;
                case perGroup -> 1;
            }];
            for (int i = 0; i < scopes.length; i++) scopes[i] = new Lifetime();
        }

        void write(long groupSequence, int messages) {
            sequence = groupSequence;
            for (int message = 0, base = 0; message < messages; message++, base += BYTES) {
                int start = seed(groupSequence * messages + message);
                for (int i = 0; i < BYTES; i++) data[base + i] = (byte) (start + i);
            }
            for (Lifetime scope : scopes) {
                if (!scope.retainOwnedReferences(READERS - 1)) throw new AssertionError("Reference admission");
            }
        }

        void verify(long checkouts) {
            for (Lifetime scope : scopes) {
                if (scope.returns != checkouts) throw new AssertionError("Incorrect number of final returns");
            }
        }
    }

    private static int seed(long sequence) { return (int) (sequence ^ (sequence >>> 8)) & 127; }

    private static final class Reader implements EventHandler<Group> {
        private final int messages;
        private final Ownership mode;
        long next;
        volatile Throwable failure;

        Reader(int messages, Ownership mode) {
            this.messages = messages;
            this.mode = mode;
        }

        @Override public void onEvent(Group group, long sequence, boolean endOfBatch) {
            try {
                if (sequence != next++ || sequence != group.sequence) throw new AssertionError("Unexpected sequence");
                for (int message = 0, base = 0; message < messages; message++, base += BYTES) {
                    int sum = 0;
                    for (int i = 0; i < BYTES; i++) sum += group.data[base + i] & 255;
                    int start = seed(sequence * messages + message);
                    if (sum != BYTES * start + BYTES * (BYTES - 1) / 2)
                        failure = new AssertionError("Corrupt message payload");
                    if (mode == Ownership.perMessage) group.scopes[message].releaseReference();
                }
                if (mode == Ownership.perGroup) group.scopes[0].releaseReference();
            } catch (Throwable error) {
                failure = error;
            }
        }

        void check() {
            if (failure != null) throw new AssertionError("Reader failed", failure);
        }
    }

    @State(Scope.Thread)
    public static class Pipeline {
        @Param({"native", "perMessage", "perGroup"}) public String mode;
        @Param({"1", "4", "16"}) public int groupSize;
        private final Reader[] readers = new Reader[READERS];
        private Disruptor<Group> disruptor;
        private RingBuffer<Group> ring;

        @Setup public void start() {
            if (groupSize != 1 && groupSize != 4 && groupSize != 16)
                throw new IllegalArgumentException("Use 1, 4 or 16 messages per group");
            Ownership ownership = switch (mode) {
                case "native" -> Ownership.nativeRing;
                case "perMessage" -> Ownership.perMessage;
                case "perGroup" -> Ownership.perGroup;
                default -> throw new IllegalArgumentException(mode);
            };
            for (int i = 0; i < READERS; i++) readers[i] = new Reader(groupSize, ownership);
            disruptor = new Disruptor<>(() -> new Group(groupSize, ownership), RING_GROUPS,
                    Thread.ofPlatform().daemon().factory(), ProducerType.SINGLE, new BusySpinWaitStrategy());
            disruptor.handleEventsWith(readers);
            ring = disruptor.start();
        }

        long wave() {
            long last = ring.next(RING_GROUPS);
            long first = last - RING_GROUPS + 1;
            for (long sequence = first; sequence <= last; sequence++) ring.get(sequence).write(sequence, groupSize);
            ring.publish(first, last);
            for (Reader reader : readers) {
                while (disruptor.getSequenceValueFor(reader) < last) Thread.onSpinWait();
                reader.check();
            }
            return last;
        }

        @TearDown public void finish() {
            try {
                long last = ring.getCursor();
                for (Reader reader : readers) {
                    if (disruptor.getSequenceValueFor(reader) != last || reader.next != last + 1)
                        throw new AssertionError("Incomplete fan-out");
                    reader.check();
                }
                for (int slot = 0; slot < RING_GROUPS; slot++) ring.get(slot).verify((last + 1) / RING_GROUPS);
            } finally {
                disruptor.halt();
            }
        }
    }

    @Benchmark @OperationsPerInvocation(MESSAGES)
    public long publish(Pipeline pipeline) {
        long last = -1;
        for (int processed = 0; processed < MESSAGES; processed += RING_GROUPS * pipeline.groupSize)
            last = pipeline.wave();
        return last;
    }
}
