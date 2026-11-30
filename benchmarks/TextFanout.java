package bench;

import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import reftracker.RefTracker;

/** Builds an ASCII record once and shares it with a routing reader and a checksum reader. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class TextFanout {
    static final int WINDOW = 16;
    static final String[] SYMBOLS = {"MSFT", "AAPL"};
    static final String PREFIX = "sym=", SEQUENCE = "|seq=", BODY = "|body=";

    public enum Mode { pooledBuilder, scratchString, concat, freshBuilder, slotBuilder }

    static final class Owned extends RefTracker {
        final StringBuilder builder;
        final ArrayBlockingQueue<Owned> pool;
        Owned(int capacity, ArrayBlockingQueue<Owned> pool) {
            this.builder = new StringBuilder(capacity);
            this.pool = pool;
        }
        @Override protected void release() { pool.add(this); }
    }

    static final class Slot {
        CharSequence text;
        StringBuilder local;
        Owned owner;
    }

    static int sum(CharSequence text) {
        int result = 0;
        for (int i = 0, n = text.length(); i < n; i++) result += text.charAt(i);
        return result;
    }

    static int digitSum(int number) {
        int sum = 0;
        do {
            sum += '0' + number % 10;
            number /= 10;
        } while (number != 0);
        return sum;
    }

    @State(Scope.Thread)
    public static class Pipeline {
        @Param({"pooledBuilder","scratchString","concat","freshBuilder","slotBuilder"}) public Mode mode;
        @Param({"32","1024","16384"}) public int bodyChars;
        private String body;
        private int capacity;
        private final int[] fixedSum = new int[2];
        private final Slot[] slots = new Slot[WINDOW];
        private ArrayBlockingQueue<Owned> pool;
        private StringBuilder scratch;
        private final Reader[] readers = new Reader[2];
        private volatile long published = -1;
        private volatile boolean stopped;
        private volatile Throwable error;

        @Setup public void start() {
            body = "abcdefghijklmnop".repeat(bodyChars / 16);
            capacity = bodyChars + 32;
            for (int i = 0; i < SYMBOLS.length; i++)
                fixedSum[i] = sum(PREFIX) + sum(SYMBOLS[i]) + sum(SEQUENCE) + sum(BODY) + sum(body);
            if (mode == Mode.pooledBuilder) pool = new ArrayBlockingQueue<>(WINDOW);
            if (mode == Mode.scratchString) scratch = new StringBuilder(capacity);
            for (int i = 0; i < WINDOW; i++) {
                slots[i] = new Slot();
                if (pool != null) pool.add(new Owned(capacity, pool));
                if (mode == Mode.slotBuilder) slots[i].local = new StringBuilder(capacity);
            }
            for (int i = 0; i < readers.length; i++) {
                readers[i] = new Reader(i == 0);
                readers[i].start();
            }
        }

        final class Reader extends Thread {
            final boolean router;
            volatile long done = -1;
            Reader(boolean router) { this.router = router; setDaemon(true); }
            @Override public void run() {
                try {
                    for (long seq = 0; ; seq++) {
                        while (published < seq) {
                            if (stopped) return;
                            Thread.onSpinWait();
                        }
                        Slot slot = slots[(int)seq & (WINDOW - 1)];
                        try {
                            int symbol = (int)seq & 1;
                            if (router) {
                                if (slot.text.charAt(PREFIX.length()) != SYMBOLS[symbol].charAt(0))
                                    throw new AssertionError("Wrong route");
                            } else if (sum(slot.text) != fixedSum[symbol] + digitSum((int)(seq % 1_000_000))) {
                                throw new AssertionError("Bad record checksum");
                            }
                        } finally {
                            if (slot.owner != null) slot.owner.releaseReference();
                        }
                        done = seq;
                    }
                } catch (Throwable t) { error = t; }
            }
        }

        long deliver() {
            long first = published + 1, last = first + WINDOW - 1;
            for (long seq = first; seq <= last; seq++) {
                Slot slot = slots[(int)seq & (WINDOW - 1)];
                String symbol = SYMBOLS[(int)seq & 1];
                int number = (int)(seq % 1_000_000);
                if (mode == Mode.concat) {
                    slot.text = PREFIX + symbol + SEQUENCE + number + BODY + body;
                } else {
                    StringBuilder builder;
                    switch (mode) {
                        case pooledBuilder -> {
                            slot.owner = pool.remove();
                            builder = slot.owner.builder;
                        }
                        case freshBuilder -> builder = new StringBuilder(capacity);
                        case scratchString -> builder = scratch;
                        case slotBuilder -> builder = slot.local;
                        default -> throw new AssertionError(mode);
                    }
                    builder.setLength(0);
                    builder.append(PREFIX).append(symbol).append(SEQUENCE).append(number).append(BODY).append(body);
                    slot.text = mode == Mode.scratchString ? builder.toString() : builder;
                    if (slot.owner != null && !slot.owner.retainOwnedReference()) throw new AssertionError("Admission");
                }
                published = seq;
            }
            for (Reader reader : readers) {
                while (reader.done < last) {
                    if (error != null) throw new AssertionError(error);
                    Thread.onSpinWait();
                }
            }
            return last;
        }

        @TearDown public void finish() throws InterruptedException {
            stopped = true;
            for (Reader reader : readers) {
                reader.join(5000);
                if (reader.isAlive() || reader.done != published) throw new AssertionError("Unfinished reader");
            }
            if (error != null) throw new AssertionError(error);
            if (pool != null && pool.size() != WINDOW) throw new AssertionError("Unreturned builders");
        }
    }

    @Benchmark @OperationsPerInvocation(WINDOW)
    public long fanout(Pipeline pipeline) { return pipeline.deliver(); }
}
