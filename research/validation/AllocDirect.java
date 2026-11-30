package reftracker;

import com.sun.management.ThreadMXBean;
import java.lang.management.ManagementFactory;

public final class AllocDirect {
    static final int WARM = 25_000, MEASURE = 50_000, END = WARM + MEASURE;
    static final ThreadMXBean BEAN = ManagementFactory.getPlatformMXBean(ThreadMXBean.class);
    static volatile Object calibration;
    final Frame frame = new Frame();
    final Reader[] readers = new Reader[3];
    volatile int published;
    volatile Throwable failure;

    static final class Frame extends RefTracker {
        long seq, returns;
        @Override protected void release() { returns++; }
    }
    final class Reader extends Thread {
        volatile int done;
        long bytes, sum;
        Reader() { setDaemon(true); }
        @Override public void run() {
            try {
                bytes = BEAN.getCurrentThreadAllocatedBytes();
                for (int n=1; n<=END; n++) {
                    if (n == WARM+1) bytes = BEAN.getCurrentThreadAllocatedBytes();
                    while (published < n) {
                        if (failure != null) return;
                        Thread.onSpinWait();
                    }
                    try {
                        if (frame.seq != n) throw new AssertionError();
                        sum += frame.seq;
                    } finally { frame.releaseReference(); }
                    done = n;
                }
                bytes = BEAN.getCurrentThreadAllocatedBytes() - bytes;
            } catch (Throwable t) { failure = t; }
        }
    }

    void run() throws InterruptedException {
        if (!BEAN.isThreadAllocatedMemorySupported()) throw new AssertionError("No allocation counter");
        BEAN.setThreadAllocatedMemoryEnabled(true);
        long start = BEAN.getCurrentThreadAllocatedBytes();
        calibration = new byte[4096];
        if (BEAN.getCurrentThreadAllocatedBytes() - start < 4096) throw new AssertionError("Calibration");
        calibration = null;
        long producerBytes;
        for (int i=0; i<readers.length; i++) { readers[i] = new Reader(); readers[i].start(); }
        for (int n=1; n<=END; n++) {
            if (n == WARM+1) start = BEAN.getCurrentThreadAllocatedBytes();
            if (frame.returns != n-1) throw new AssertionError("Not recycled");
            frame.seq = n;
            // No weak requests in this workload. The three recipients get one root
            // and two additional rights, published together through a volatile write.
            frame.id = "current";
            if (!frame.retainOwnedReferences(2)) throw new AssertionError();
            published = n;
            for (var reader : readers) {
                while (reader.done < n) {
                    if (failure != null) throw new AssertionError(failure);
                    Thread.onSpinWait();
                }
            }
        }
        producerBytes = BEAN.getCurrentThreadAllocatedBytes() - start;
        long total = producerBytes;
        for (var reader : readers) {
            reader.join(10_000);
            long expected = (long)END * (END + 1) / 2;
            if (failure != null || reader.isAlive() || reader.sum != expected || reader.bytes < 0)
                throw new AssertionError(failure);
            total += reader.bytes;
        }
        if (frame.returns != END || producerBytes < 0) throw new AssertionError();
        System.out.printf("messages=%d releases=%d producer_B=%d reader_B=[%d,%d,%d] total_B=%d%n",
                          MEASURE,3*MEASURE,producerBytes,readers[0].bytes,readers[1].bytes,readers[2].bytes,total);
        if (total != 0) throw new AssertionError("Check unexpected allocator activity on measured threads");
    }

    private void probe(int count) {
        for (int i = 0; i < count; i++) {
            if (!frame.acquireReference(7L)) throw new AssertionError("Matching checkout refused");
            frame.releaseReference();
        }
    }

    private void measureLookup() {
        frame.setCheckoutId(7L);
        probe(WARM);
        long start = BEAN.getCurrentThreadAllocatedBytes();
        probe(MEASURE);
        long bytes = BEAN.getCurrentThreadAllocatedBytes() - start;
        frame.releaseReference();
        System.out.printf("warmed_id_lookups=%d allocated_B=%d%n", MEASURE, bytes);
        if (bytes != 0) throw new AssertionError("Allocation on the warmed id path");
    }

    public static void main(String[] args) throws InterruptedException {
        var test = new AllocDirect();
        test.run();
        test.measureLookup();
    }
}
