package bench;

import com.sun.management.ThreadMXBean;
import java.lang.management.ManagementFactory;
import java.util.concurrent.TimeUnit;

/** Executes the existing 16-message pipelines continuously, sampling only at interval boundaries. */
public final class SustainedGc {
    private static final int PERIODS = 6;
    private static final long PERIOD_NS = TimeUnit.SECONDS.toNanos(10);

    private static void measure(Runnable batch) {
        var runtime = ManagementFactory.getRuntimeMXBean();
        var threads = ManagementFactory.getPlatformMXBean(ThreadMXBean.class);
        threads.setThreadAllocatedMemoryEnabled(true);
        long[] time = new long[PERIODS + 1];
        long[] uptime = new long[PERIODS + 1];
        long[] allocation = new long[PERIODS + 1];
        long[] counts = new long[PERIODS];
        long warmUntil = System.nanoTime() + TimeUnit.SECONDS.toNanos(8);
        do { batch.run(); } while (System.nanoTime() < warmUntil);
        for (int i = 0; i <= PERIODS; i++) {
            time[i] = System.nanoTime();
            uptime[i] = runtime.getUptime();
            allocation[i] = threads.getTotalThreadAllocatedBytes();
            if (allocation[i] < 0) throw new IllegalStateException("Allocation counter unavailable");
            if (i == PERIODS) break;
            long deadline = time[0] + (i + 1) * PERIOD_NS;
            long done = 0;
            do {
                batch.run();
                done++;
            } while (System.nanoTime() < deadline);
            counts[i] = done;
        }
        for (int i = 0; i < PERIODS; i++) {
            System.out.printf("%d,%d,%d,%d,%d,%d%n", i + 1, uptime[i], uptime[i + 1],
                    time[i + 1] - time[i], counts[i] * 16, allocation[i + 1] - allocation[i]);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if (mode.equals("gc") || mode.equals("tracked")) {
            var p = new SlowHandoff.Pipeline();
            p.implementation = mode;
            p.bytes = 512 * 1024;
            p.start();
            try { measure(() -> p.drain(p.submit())); }
            finally { p.finish(); }
        } else {
            var p = new TextFanout.Pipeline();
            p.mode = TextFanout.Mode.valueOf(mode);
            p.bodyChars = 16384;
            p.start();
            try { measure(p::deliver); }
            finally { p.finish(); }
        }
    }
}
