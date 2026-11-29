package bench;

import com.lmax.disruptor.BusySpinWaitStrategy;
import com.lmax.disruptor.RingBuffer;
import com.lmax.disruptor.EventHandler;
import com.lmax.disruptor.dsl.Disruptor;
import com.lmax.disruptor.dsl.ProducerType;
import io.netty.util.AbstractReferenceCounted;
import java.lang.management.ManagementFactory;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.Blackhole;
import reftracker.RefTracker;

/** A ring handler delegates work to a slower thread and continues using its own right. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class SlowHandoff {
    static final int RING = 4;
    static final int WINDOW = 16;
    static final String[] IDS = {"even", "odd"};

    enum Mode { tracked, netty, copy, pooledCopy, gc }

    static class Frame {
        final byte[] data;
        long sequence;
        Frame(int size) { data = new byte[size]; }
        void begin(long seq) {}
        void share() {}
        void drop() {}
    }

    static final class Tracked extends Frame {
        private final class Lease extends RefTracker {
            final ArrayBlockingQueue<Frame> pool;
            Lease(ArrayBlockingQueue<Frame> pool) { this.pool = pool; }
            void open(String checkout) { id = checkout; }
            @Override protected void release() { pool.add(Tracked.this); }
        }
        final Lease life;
        Tracked(int size, ArrayBlockingQueue<Frame> pool) {
            super(size);
            life = new Lease(pool);
        }
        @Override void begin(long seq) { life.open(IDS[(int)(seq / WINDOW) & 1]); }
        @Override void share() {
            if (!life.retainOwnedReference()) throw new AssertionError("Unexpected admission limit");
        }
        @Override void drop() { life.releaseReference(); }
    }

    static final class Net extends Frame {
        final AbstractReferenceCounted life;
        Net(int size, ArrayBlockingQueue<Frame> pool) {
            super(size);
            life = new AbstractReferenceCounted() {
                @Override protected void deallocate() { setRefCnt(1); pool.add(Net.this); }
                @Override public AbstractReferenceCounted touch(Object hint) { return this; }
            };
        }
        @Override void share() { life.retain(); }
        @Override void drop() { life.release(); }
    }

    static final class ReusableCopy extends Frame {
        final ArrayBlockingQueue<Frame> pool;
        ReusableCopy(int size, ArrayBlockingQueue<Frame> pool) { super(size); this.pool = pool; }
        @Override void drop() { pool.add(this); }
    }

    static final class Slot { Frame input; }
    static int salt(long seq) { return (int)(seq ^ (seq >>> 7) ^ (seq >>> 17)) & 127; }
    static int pattern(int salt, int offset) { return salt + (offset & 63); }
    static long expected(long seq, int size) {
        return (long) size * salt(seq) + (long)(size / 64) * 2016;
    }

    @State(Scope.Thread)
    public static class Pipeline implements EventHandler<Slot> {
        @Param({"tracked","netty","copy","pooledCopy","gc"}) public String implementation;
        @Param({"64","256","512","1024","4096","16384","32768","65536","131072","262144","524288","1048576"})
        public int bytes;
        private Mode mode;
        private boolean copies;
        private ArrayBlockingQueue<Frame> pool;
        private final Frame[] inbox = new Frame[WINDOW];
        private Disruptor<Slot> disruptor;
        private RingBuffer<Slot> ring;
        private Thread slow;
        private volatile long delegated = -1, completed = -1;
        private volatile boolean hold, stop;
        private volatile Throwable failure;
        private long checkedWraps;

        @Setup public void start() {
            mode = Mode.valueOf(implementation);
            copies = mode == Mode.copy || mode == Mode.pooledCopy;
            if (mode == Mode.tracked || mode == Mode.netty || mode == Mode.pooledCopy) {
                pool = new ArrayBlockingQueue<>(WINDOW);
                for (int i = 0; i < WINDOW; i++) pool.add(switch (mode) {
                    case tracked -> new Tracked(bytes,pool);
                    case netty -> new Net(bytes,pool);
                    case pooledCopy -> new ReusableCopy(bytes,pool);
                    default -> throw new AssertionError();
                });
            }
            disruptor = new Disruptor<>(() -> {
                Slot slot = new Slot();
                if (copies) slot.input = new Frame(bytes);
                return slot;
            }, RING, Thread.ofPlatform().daemon().factory(), ProducerType.SINGLE, new BusySpinWaitStrategy());
            disruptor.handleEventsWith(this);
            ring = disruptor.start();
            slow = Thread.ofPlatform().daemon().name("slow-reader").start(this::consume);
        }

        void check() {
            if (failure != null) throw new AssertionError("Pipeline failed",failure);
        }

        @Override public void onEvent(Slot slot, long seq, boolean endOfBatch) {
            try {
                Frame input = slot.input;
                if (!copies) slot.input = null;
                Frame task = input;
                if (copies) {
                    task = pool == null ? new Frame(bytes) : pool.remove();
                    System.arraycopy(input.data,0,task.data,0,bytes);
                    task.sequence = seq;
                } else {
                    input.share();
                }
                inbox[(int)seq & (WINDOW - 1)] = task;
                delegated = seq;
                // The relay still owns the input after publishing the asynchronous task.
                int pivot = (int)seq & (bytes - 1);
                if (input.sequence != seq || input.data[pivot] != (byte)pattern(salt(seq),pivot))
                    throw new AssertionError("Relay read a different checkout");
                input.drop();
            } catch (Throwable t) { failure = t; }
        }

        private void consume() {
            try {
                for (long seq = 0; ; seq++) {
                    // Every window witnesses a real ring-slot overwrite before its first delayed read.
                    boolean first = (seq & (WINDOW - 1)) == 0;
                    long required = first ? seq + RING : seq;
                    while (delegated < required || hold) {
                        if (stop || failure != null) return;
                        Thread.onSpinWait();
                    }
                    int index = (int)seq & (WINDOW - 1);
                    Frame task = inbox[index];
                    if (task.sequence != seq) throw new AssertionError("Stale asynchronous frame");
                    int sum = 0;
                    for (byte value : task.data) sum += value & 255;
                    if (sum != expected(seq,bytes)) throw new AssertionError("Asynchronous data changed");
                    Blackhole.consumeCPU(256);
                    task.drop();
                    inbox[index] = null;
                    if (first) checkedWraps++;
                    completed = seq;
                }
            } catch (Throwable t) { failure = t; }
        }

        long submit() {
            long seq = -1;
            for (int n = 0; n < WINDOW; n++) {
                check();
                seq = ring.next();
                Slot slot = ring.get(seq);
                Frame input = copies ? slot.input : mode == Mode.gc ? new Frame(bytes) : pool.remove();
                input.begin(seq);
                int salt = salt(seq);
                for (int i = 0; i < bytes; i++) input.data[i] = (byte)pattern(salt,i);
                input.sequence = seq;
                slot.input = input;
                ring.publish(seq);
            }
            return seq;
        }

        void drain(long last) {
            while (completed < last || disruptor.getSequenceValueFor(this) < last) {
                check(); Thread.onSpinWait();
            }
            check();
        }

        @TearDown public void finish() throws InterruptedException {
            stop = true;
            slow.join(5000);
            disruptor.halt();
            check();
            long count = ring.getCursor() + 1;
            if (slow.isAlive() || completed + 1 != count || checkedWraps * WINDOW != count ||
                (pool != null && pool.size() != WINDOW)) throw new AssertionError("Incomplete drain");
            for (Frame frame : inbox) if (frame != null) throw new AssertionError("Task still queued");
        }
    }

    @Benchmark @OperationsPerInvocation(WINDOW)
    public long handoff(Pipeline p) {
        long last = p.submit();
        p.drain(last);
        return last;
    }

    private static void sample(String label) throws Exception {
        for (int i=0; i<3; i++) { System.gc(); Thread.sleep(25); }
        long heap = ManagementFactory.getMemoryMXBean().getHeapMemoryUsage().getUsed();
        System.out.println(label + " " + heap);
        System.out.flush();
        if (System.in.read() < 0) throw new AssertionError("Missing RSS observer");
    }

    /** Sample heap and process RSS at a verified, identical backlog in each implementation. */
    public static void main(String[] args) throws Exception {
        var p = new Pipeline();
        p.implementation = args[0];
        p.bytes = Integer.parseInt(args[1]);
        p.start();
        for (int i=0; i<12; i++) p.drain(p.submit());
        p.hold = true;
        long last = p.submit();
        while (p.disruptor.getSequenceValueFor(p) < last) { p.check(); Thread.onSpinWait(); }
        if (last - p.completed != WINDOW) throw new AssertionError("Wrong backlog");
        sample("backlog");
        p.hold = false;
        p.drain(last);
        sample("idle");
        p.finish();
    }
}
