package bench;

import java.lang.management.ManagementFactory;

/** Times drained batches, optionally requesting a Full GC after the reader returns every frame in a block. */
public final class FullGc {
    public static void main(String[] args) throws InterruptedException {
        var pipeline = new SlowHandoff.Pipeline();
        pipeline.implementation = args[0];
        pipeline.bytes = 512 * 1024;
        int warmup = Integer.parseInt(args[1]);
        int batches = Integer.parseInt(args[2]);
        int interval = Integer.parseInt(args[3]);
        var runtime = ManagementFactory.getRuntimeMXBean();
        pipeline.start();
        try {
            for (int i = 0; i < warmup; i++) pipeline.drain(pipeline.submit());
            long startMs = runtime.getUptime();
            long startNs = System.nanoTime();
            for (int i = 1; i <= batches; i++) {
                pipeline.drain(pipeline.submit());
                if (interval > 0 && i % interval == 0) System.gc();
            }
            long elapsed = System.nanoTime() - startNs;
            long endMs = runtime.getUptime();
            System.out.printf("%d,%d,%d,%d%n", startMs, endMs, elapsed,
                    (long) batches * SlowHandoff.WINDOW);
        } finally {
            pipeline.finish();
        }
    }
}
