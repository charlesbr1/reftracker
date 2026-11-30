package bench;

import java.util.Arrays;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import reftracker.RefTracker;

/** Formats a cold-chain sensor sweep as NDJSON and routes and aggregates it in two readers. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class TelemetryFanout {
    private static final int WINDOW = 16;
    private static final int ROW_BYTES = 64;
    private static final int TIME_AT = 6, DEVICE_AT = 22, TEMP_AT = 37, RPM_AT = 48, BAY_AT = 59;
    private static final int FIRST_BAY = 100, BAYS = 16;
    private static final int TEMP_PHASES = 128;
    private static final int WARM_LIMIT = 4000;

    public enum Ownership { pooledBuilder, scratchString, slotBuilder }

    private static final class Owned extends RefTracker {
        final StringBuilder builder;
        final ArrayBlockingQueue<Owned> stock;

        Owned(int capacity, ArrayBlockingQueue<Owned> stock) {
            this.builder = new StringBuilder(capacity);
            this.stock = stock;
        }

        @Override protected void release() { stock.add(this); }
    }

    private static final class Slot {
        CharSequence text;
        StringBuilder local;
        Owned owner;
    }

    private static int timestamp(long sequence) { return 1_700_000_000 + (int) (sequence % 1_000_000); }
    private static int deviceAt(int row) { return 1000 + (row & 8191); }
    private static int bayFor(int device) { return FIRST_BAY + ((device - 1000) & (BAYS - 1)); }
    private static int phase(long sequence) { return (int) sequence & (TEMP_PHASES - 1); }
    private static int temperature(int row, int phase) { return 3500 + ((row * 37) & 511) + phase; }
    private static int rpm(int row) { return 1000 + ((row * 3) & 4095); }

    private static int unsigned(CharSequence text, int offset, int digits) {
        int value = 0;
        for (int i = offset; i < offset + digits; i++) {
            int digit = text.charAt(i) - '0';
            if (digit < 0 || digit > 9) throw new AssertionError("Invalid telemetry number");
            value = 10 * value + digit;
        }
        return value;
    }

    @State(Scope.Thread)
    public static class Pipeline {
        @Param({"pooledBuilder", "scratchString", "slotBuilder"}) public Ownership mode;
        @Param({"4096", "16384", "65536", "262144"}) public int payloadBytes;

        private int rows;
        private final Slot[] slots = new Slot[WINDOW];
        private final int[] expectedRoutes = new int[BAYS];
        private final int[] expectedTemperature = new int[TEMP_PHASES];
        private final int[] expectedWarm = new int[TEMP_PHASES];
        private int expectedRpm;
        private ArrayBlockingQueue<Owned> stock;
        private StringBuilder scratch;
        private final Reader[] readers = new Reader[2];
        private volatile long published = -1;
        private volatile boolean stopped;
        private volatile Throwable failure;

        @Setup public void start() {
            if (payloadBytes <= 0 || payloadBytes % ROW_BYTES != 0)
                throw new IllegalArgumentException("Payload must contain whole telemetry rows");
            rows = payloadBytes / ROW_BYTES;
            for (int row = 0; row < rows; row++) {
                expectedRoutes[bayFor(deviceAt(row)) - FIRST_BAY]++;
                expectedRpm += rpm(row);
                for (int phase = 0; phase < TEMP_PHASES; phase++) {
                    int temp = temperature(row, phase);
                    expectedTemperature[phase] += temp;
                    if (temp >= WARM_LIMIT) expectedWarm[phase]++;
                }
            }
            if (mode == Ownership.pooledBuilder) stock = new ArrayBlockingQueue<>(WINDOW);
            if (mode == Ownership.scratchString) scratch = new StringBuilder(payloadBytes);
            for (int i = 0; i < WINDOW; i++) {
                slots[i] = new Slot();
                if (stock != null) stock.add(new Owned(payloadBytes, stock));
                if (mode == Ownership.slotBuilder) slots[i].local = new StringBuilder(payloadBytes);
            }
            readers[0] = new Reader(true);
            readers[1] = new Reader(false);
            for (Reader reader : readers) reader.start();
        }

        private final class Reader extends Thread {
            private final boolean router;
            private final int[] routes;
            private volatile long done = -1;

            Reader(boolean router) {
                super(router ? "telemetry-router" : "telemetry-metrics");
                this.router = router;
                routes = router ? new int[BAYS] : null;
                setDaemon(true);
            }

            @Override public void run() {
                try {
                    for (long seq = 0; ; seq++) {
                        while (published < seq) {
                            if (stopped) return;
                            Thread.onSpinWait();
                        }
                        Slot slot = slots[(int) seq & (WINDOW - 1)];
                        try {
                            CharSequence text = slot.text;
                            if (text.length() != payloadBytes) throw new AssertionError("Incorrect payload length");
                            if (router) route(text);
                            else aggregate(text, seq);
                        } finally {
                            if (slot.owner != null) slot.owner.releaseReference();
                        }
                        done = seq;
                    }
                } catch (Throwable error) {
                    failure = error;
                }
            }

            private void route(CharSequence text) {
                Arrays.fill(routes, 0);
                for (int row = 0, base = 0; row < rows; row++, base += ROW_BYTES) {
                    int device = unsigned(text, base + DEVICE_AT, 4);
                    int bay = unsigned(text, base + BAY_AT, 3);
                    if (device != deviceAt(row) || bay != bayFor(device) || text.charAt(base + ROW_BYTES - 1) != '\n')
                        throw new AssertionError("Invalid device route");
                    routes[bay - FIRST_BAY]++;
                }
                if (!Arrays.equals(routes, expectedRoutes)) throw new AssertionError("Incorrect routing totals");
            }

            private void aggregate(CharSequence text, long sequence) {
                int time = timestamp(sequence);
                int tempTotal = 0, rpmTotal = 0, warm = 0;
                for (int row = 0, base = 0; row < rows; row++, base += ROW_BYTES) {
                    if (unsigned(text, base + TIME_AT, 10) != time) throw new AssertionError("Stale telemetry row");
                    int temp = unsigned(text, base + TEMP_AT, 4);
                    tempTotal += temp;
                    rpmTotal += unsigned(text, base + RPM_AT, 4);
                    if (temp >= WARM_LIMIT) warm++;
                }
                int phase = phase(sequence);
                if (tempTotal != expectedTemperature[phase] || rpmTotal != expectedRpm || warm != expectedWarm[phase])
                    throw new AssertionError("Incorrect telemetry totals");
            }
        }

        private void write(StringBuilder builder, long sequence) {
            int time = timestamp(sequence), phase = phase(sequence);
            builder.setLength(0);
            for (int row = 0; row < rows; row++) {
                int device = deviceAt(row);
                builder.append("{\"ts\":").append(time)
                        .append(",\"id\":").append(device)
                        .append(",\"temp_mc\":").append(temperature(row, phase))
                        .append(",\"rpm\":").append(rpm(row))
                        .append(",\"bay\":").append(bayFor(device)).append("}\n");
            }
        }

        long deliver() {
            long first = published + 1, last = first + WINDOW - 1;
            for (long seq = first; seq <= last; seq++) {
                Slot slot = slots[(int) seq & (WINDOW - 1)];
                StringBuilder builder = switch (mode) {
                    case pooledBuilder -> {
                        slot.owner = stock.remove();
                        yield slot.owner.builder;
                    }
                    case scratchString -> scratch;
                    // Both fixed readers must complete the preceding window before reuse.
                    case slotBuilder -> slot.local;
                };
                write(builder, seq);
                slot.text = mode == Ownership.scratchString ? builder.toString() : builder;
                if (slot.owner != null && !slot.owner.retainOwnedReference()) throw new AssertionError("Reference admission");
                published = seq;
            }
            for (Reader reader : readers) {
                while (reader.done < last) {
                    if (failure != null) throw new AssertionError(failure);
                    Thread.onSpinWait();
                }
            }
            if (failure != null) throw new AssertionError(failure);
            return last;
        }

        @TearDown public void finish() throws InterruptedException {
            stopped = true;
            for (Reader reader : readers) reader.join(5000);
            if (failure != null) throw new AssertionError(failure);
            for (Reader reader : readers) {
                if (reader.isAlive() || reader.done != published) throw new AssertionError("Unfinished reader");
            }
            if (stock != null && stock.size() != WINDOW) throw new AssertionError("Unreturned builders");
        }
    }

    @Benchmark @OperationsPerInvocation(WINDOW)
    public long fanout(Pipeline pipeline) { return pipeline.deliver(); }
}
