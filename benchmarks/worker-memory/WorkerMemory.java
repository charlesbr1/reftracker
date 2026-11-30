import com.sun.management.HotSpotDiagnosticMXBean;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryMXBean;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.locks.LockSupport;
import reftracker.RefTracker;

public final class WorkerMemory {
    private static final int STOCK = 16;
    private static final int BYTES = 64;
    private static final int MAILBOX = 16;
    private static final int SAMPLES = 5;

    private static final class Frame extends RefTracker {
        private final ArrayBlockingQueue<Frame> stock;
        private final byte[] payload = new byte[BYTES];

        Frame(ArrayBlockingQueue<Frame> stock) { this.stock = stock; }

        @Override protected void release() { stock.add(this); }
    }

    private static final class Worker implements Runnable {
        final ArrayBlockingQueue<Frame> mailbox = new ArrayBlockingQueue<>(MAILBOX);
        final Thread thread;

        Worker(int ordinal) {
            thread = Thread.ofPlatform().name("parked-worker-" + ordinal).daemon().unstarted(this);
        }

        @Override public void run() {
            try {
                mailbox.take();
                throw new AssertionError("The idle mailbox was expected to stay empty");
            } catch (InterruptedException stop) {
                Thread.currentThread().interrupt();
            }
        }
    }

    private static void awaitParked(Worker[] workers) {
        long start = System.nanoTime();
        for (Worker worker : workers) {
            while (worker.thread.getState() != Thread.State.WAITING) {
                if (!worker.thread.isAlive() || System.nanoTime() - start > TimeUnit.SECONDS.toNanos(10))
                    throw new IllegalStateException("A worker did not park on its mailbox");
                LockSupport.parkNanos(TimeUnit.MILLISECONDS.toNanos(1));
            }
        }
    }

    private static String stackOption() {
        var diagnostic = ManagementFactory.getPlatformMXBean(HotSpotDiagnosticMXBean.class);
        if (diagnostic == null) return "\"thread_stack_size_kib\":null,\"thread_stack_size_origin\":null";
        var stack = diagnostic.getVMOption("ThreadStackSize");
        return "\"thread_stack_size_kib\":" + Long.parseLong(stack.getValue())
                + ",\"thread_stack_size_origin\":\"" + stack.getOrigin() + "\"";
    }

    private static void sample(MemoryMXBean memory, long[] used) {
        for (int i = 0; i < used.length; i++) {
            System.gc();
            used[i] = memory.getHeapMemoryUsage().getUsed();
        }
    }

    private static String report(String phase, int parked, long[] used, String stack) {
        return "{\"phase\":\"" + phase + "\",\"parked_workers\":" + parked
                + ",\"live_heap_samples_bytes\":" + Arrays.toString(used) + "," + stack + "}";
    }

    private static void announce(String phase, int parked, long[] used, String stack) {
        System.out.println(report(phase, parked, used, stack));
        System.out.flush();
    }

    private static void expect(BufferedReader input, String expected) throws Exception {
        if (!expected.equals(input.readLine())) throw new IllegalStateException("Expected command: " + expected);
    }

    public static void main(String[] args) throws Exception {
        int count = Integer.parseInt(args[0]);
        ArrayBlockingQueue<Frame> stock = new ArrayBlockingQueue<>(STOCK);
        for (int i = 0; i < STOCK; i++) stock.add(new Frame(stock));
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        MemoryMXBean memory = ManagementFactory.getMemoryMXBean();
        String stack = stackOption();
        // Hold the same sample arrays live at both phases.
        long[] baseline = new long[SAMPLES];
        long[] parked = new long[SAMPLES];
        report("warmup", 0, baseline, stack);
        sample(memory, baseline);
        announce("baseline", 0, baseline, stack);
        expect(input, "start");

        Worker[] workers = new Worker[count];
        try {
            for (int i = 0; i < count; i++) {
                workers[i] = new Worker(i);
                workers[i].thread.start();
            }
            awaitParked(workers);
            sample(memory, parked);
            awaitParked(workers);
            announce("parked", count, parked, stack);
            expect(input, "stop");
        } finally {
            for (Worker worker : workers) if (worker != null) worker.thread.interrupt();
            for (Worker worker : workers) {
                if (worker == null) continue;
                worker.thread.join(2000);
                if (worker.thread.isAlive() || !worker.mailbox.isEmpty())
                    throw new IllegalStateException("Invalid worker shutdown");
            }
        }
        if (stock.size() != STOCK) throw new IllegalStateException("Fixed stock did not stay full");
        for (Frame frame : stock) if (frame.payload.length != BYTES) throw new AssertionError("Invalid payload");
    }
}
