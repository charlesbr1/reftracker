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

/** Compares parked platform and virtual workers with the same queues and reusable stock. */
public final class VirtualWorkerMemory {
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

        Worker(Thread.Builder builder, int ordinal) {
            thread = builder.name("parked-worker-" + ordinal).unstarted(this);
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
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
        for (Worker worker : workers) {
            while (worker.thread.getState() != Thread.State.WAITING) {
                if (!worker.thread.isAlive() || System.nanoTime() - deadline >= 0)
                    throw new IllegalStateException(worker.thread.getName() + " did not park on its empty mailbox");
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

    private static void signal(String phase, int parked, long[] used, String stack) {
        int platformThreads = ManagementFactory.getThreadMXBean().getThreadCount();
        System.out.println("{\"phase\":\"" + phase + "\",\"parked_workers\":" + parked
                + ",\"live_heap_samples_bytes\":" + Arrays.toString(used)
                + ",\"jvm_platform_threads\":" + platformThreads + "," + stack + "}");
        System.out.flush();
    }

    private static void expect(BufferedReader input, String expected) throws Exception {
        if (!expected.equals(input.readLine())) throw new IllegalStateException("Expected command: " + expected);
    }

    private static void stop(Worker[] workers) throws InterruptedException {
        for (Worker worker : workers) if (worker != null) worker.thread.interrupt();
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(8);
        for (Worker worker : workers) {
            if (worker == null) continue;
            if (worker.thread.isAlive()) {
                long remaining = deadline - System.nanoTime();
                if (remaining > 0) worker.thread.join(Math.max(1, TimeUnit.NANOSECONDS.toMillis(remaining)));
            }
            if (worker.thread.isAlive() || !worker.mailbox.isEmpty())
                throw new IllegalStateException("Invalid worker shutdown: " + worker.thread.getName());
        }
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        int count = Integer.parseInt(args[1]);
        int limit = switch (kind) {
            case "control" -> 0;
            case "platform" -> 256;
            case "virtual" -> 4096;
            default -> throw new IllegalArgumentException("Unknown worker kind: " + kind);
        };
        if (count < 0 || count > limit || (count == 0 && limit > 0))
            throw new IllegalArgumentException("Invalid worker count for " + kind);

        ArrayBlockingQueue<Frame> stock = new ArrayBlockingQueue<>(STOCK);
        for (int i = 0; i < STOCK; i++) stock.add(new Frame(stock));
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        MemoryMXBean memory = ManagementFactory.getMemoryMXBean();
        ManagementFactory.getThreadMXBean();
        String stack = stackOption();
        long[] baseline = new long[SAMPLES];
        long[] parked = new long[SAMPLES];
        sample(memory, baseline);
        signal("baseline", 0, baseline, stack);
        expect(input, "start");

        Worker[] workers = new Worker[count];
        try {
            if (count > 0) {
                boolean virtual = kind.equals("virtual");
                Thread.Builder builder = virtual ? Thread.ofVirtual() : Thread.ofPlatform().daemon();
                for (int i = 0; i < count; i++) {
                    Worker worker = new Worker(builder, i);
                    if (worker.thread.isVirtual() != virtual) throw new AssertionError("Wrong thread kind");
                    workers[i] = worker;
                    worker.thread.start();
                }
            }
            awaitParked(workers);
            sample(memory, parked);
            awaitParked(workers);
            signal("parked", count, parked, stack);
            expect(input, "stop");
        } finally {
            stop(workers);
        }
        if (stock.size() != STOCK) throw new IllegalStateException("Fixed stock did not stay full");
        for (Frame frame : stock) if (frame.payload.length != BYTES) throw new AssertionError("Invalid payload");
    }
}
