package bench;

import com.lmax.disruptor.BusySpinWaitStrategy;
import com.lmax.disruptor.EventHandler;
import com.lmax.disruptor.RingBuffer;
import com.lmax.disruptor.dsl.Disruptor;
import com.lmax.disruptor.dsl.ProducerType;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.Queue;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.jctools.queues.MpscArrayQueue;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.Blackhole;
import reftracker.RefTracker;

/** The tracked SlowHandoff pipeline with bounded, interchangeable recycling stocks. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class StockPipeline {
    private static final int RING = 4;
    private static final int WINDOW = 16;
    private static final int ALL_SLOTS = (1 << WINDOW) - 1;
    private static final String[] IDS = {"even", "odd"};

    private interface Stock {
        Frame remove();
        void add(Frame frame);
        int size();
    }

    private static final class QueueStock implements Stock {
        private final Queue<Frame> queue;

        QueueStock(Queue<Frame> queue, int bytes) {
            this.queue = queue;
            for (int slot = 0; slot < WINDOW; slot++) queue.add(new Frame(bytes, slot, this));
        }

        @Override public Frame remove() { return queue.remove(); }
        @Override public void add(Frame frame) { queue.add(frame); }
        @Override public int size() { return queue.size(); }
    }

    private static VarHandle maskHandle(Class<?> owner, String name) {
        try {
            return MethodHandles.lookup().findVarHandle(owner, name, int.class);
        } catch (ReflectiveOperationException error) {
            throw new ExceptionInInitializerError(error);
        }
    }

    /**
     * Fixed stock with one borrower and any number of final-return threads. Only the
     * borrower clears bits. A return publishes its frame with a volatile atomic OR.
     * Taking the lowest free slot does not provide FIFO ordering. Each operation is
     * bounded and allocates nothing on success once the stock is constructed.
     */
    private static final class BitmapStock implements Stock {
        private static final VarHandle FREE = maskHandle(BitmapStock.class, "free");

        private final Frame[] slots = new Frame[WINDOW];
        private volatile int free;

        BitmapStock(int bytes) {
            for (int slot = 0; slot < WINDOW; slot++) slots[slot] = new Frame(bytes, slot, this);
            free = ALL_SLOTS;
        }

        @Override public Frame remove() {
            int snapshot = free;
            if (snapshot == 0) throw new IllegalStateException("Stock exhausted");
            int slot = Integer.numberOfTrailingZeros(snapshot);
            int bit = 1 << slot;
            int previous = (int) FREE.getAndBitwiseAnd(this, ~bit);
            if ((previous & bit) == 0) throw new IllegalStateException("Stock must have one borrower");
            return slots[slot];
        }

        @Override public void add(Frame frame) {
            int bit = 1 << frame.stockSlot;
            int previous = (int) FREE.getAndBitwiseOr(this, bit);
            if ((previous & bit) != 0) throw new IllegalStateException("Stock slot already free");
        }

        @Override public int size() { return Integer.bitCount(free); }
    }

    /**
     * The sole borrower caches a batch of free slots locally. Final returns post to
     * the shared mask, which the borrower drains only when its local mask empties.
     * size() is for quiescent diagnostics; a duplicate return can evade the hot
     * check if its bit has already moved into the local mask.
     */
    private static final class DrainedBitmapStock implements Stock {
        private static final VarHandle RETURNED = maskHandle(DrainedBitmapStock.class, "returned");
        private final Frame[] slots = new Frame[WINDOW];
        private int localFree = ALL_SLOTS;
        private volatile int returned;

        DrainedBitmapStock(int bytes) {
            for (int slot = 0; slot < WINDOW; slot++) slots[slot] = new Frame(bytes, slot, this);
        }

        @Override public Frame remove() {
            if (localFree == 0) {
                localFree = (int) RETURNED.getAndSet(this, 0);
                if (localFree == 0) throw new IllegalStateException("Stock exhausted");
            }
            int slot = Integer.numberOfTrailingZeros(localFree);
            localFree &= localFree - 1;
            return slots[slot];
        }

        @Override public void add(Frame frame) {
            int bit = 1 << frame.stockSlot;
            int previous = (int) RETURNED.getAndBitwiseOr(this, bit);
            if ((previous & bit) != 0) throw new IllegalStateException("Stock slot already returned");
        }

        @Override public int size() {
            int pending = returned;
            if ((localFree & pending) != 0) throw new IllegalStateException("Duplicated stock slot");
            return Integer.bitCount(localFree | pending);
        }
    }

    /** One borrower clears flags; a frame's sole legal final return sets its flag. */
    private static final class FlagStock implements Stock {
        private static final VarHandle FLAG = MethodHandles.arrayElementVarHandle(int[].class);
        private final Frame[] slots = new Frame[WINDOW];
        private final int[] free = new int[WINDOW];

        FlagStock(int bytes) {
            for (int slot = 0; slot < WINDOW; slot++) {
                slots[slot] = new Frame(bytes, slot, this);
                free[slot] = 1;
            }
        }

        @Override public Frame remove() {
            // One bounded scan. A return after its slot was scanned can be picked up on retry.
            for (int slot = 0; slot < WINDOW; slot++) {
                if ((int) FLAG.getAcquire(free, slot) != 0) {
                    FLAG.setRelease(free, slot, 0);
                    return slots[slot];
                }
            }
            throw new IllegalStateException("Stock exhausted");
        }

        @Override public void add(Frame frame) {
            int slot = frame.stockSlot;
            if ((int) FLAG.getAcquire(free, slot) != 0) throw new IllegalStateException("Stock slot already free");
            FLAG.setRelease(free, slot, 1);
        }

        @Override public int size() {
            int count = 0;
            for (int slot = 0; slot < WINDOW; slot++) count += (int) FLAG.getAcquire(free, slot);
            return count;
        }
    }

    /**
     * One borrower remembers the last parity it claimed at each slot in a private
     * mask. The final holder release-publishes the opposite parity. Each slot is
     * permanently backed by one instance, so selecting by index needs no queue node.
     * Borrowing selects the lowest free index and provides no FIFO ordering.
     * Advancing a cursor modulo capacity alone cannot identify a free slot when
     * returns occur out of order.
     */
    private static final class ParityStock implements Stock {
        private static final VarHandle PARITY = MethodHandles.arrayElementVarHandle(int[].class);
        private final Frame[] slots = new Frame[WINDOW];
        private final int[] returned = new int[WINDOW];
        // Every new slot starts with parity 0 and has not yet been claimed.
        private int claimed = ALL_SLOTS;

        ParityStock(int bytes) {
            for (int slot = 0; slot < WINDOW; slot++) slots[slot] = new Frame(bytes, slot, this);
        }

        @Override public Frame remove() {
            int snapshot = claimed;
            for (int slot = 0; slot < WINDOW; slot++) {
                int previous = (snapshot >>> slot) & 1;
                if ((int) PARITY.getAcquire(returned, slot) == previous) continue;
                claimed = snapshot ^ (1 << slot);
                Frame frame = slots[slot];
                // The frame is exclusively held now. Its next final holder sees
                // this value via the same safe handoff that publishes its payload.
                frame.nextReturnParity = previous;
                return frame;
            }
            throw new IllegalStateException("Stock exhausted");
        }

        @Override public void add(Frame frame) {
            int slot = frame.stockSlot;
            if (slots[slot] != frame) throw new IllegalArgumentException("Wrong stock instance");
            int parity = frame.nextReturnParity;
            assert (int) PARITY.getOpaque(returned, slot) != parity : "Stock slot already returned";
            PARITY.setRelease(returned, slot, parity);
        }

        @Override public int size() {
            // The borrower calls this after drain; validate each publication as
            // well as counting which slots are available.
            int snapshot = claimed;
            int count = 0;
            for (int slot = 0; slot < WINDOW; slot++) {
                int parity = (int) PARITY.getAcquire(returned, slot);
                if (parity == ((snapshot >>> slot) & 1)) continue;
                if (parity != slots[slot].nextReturnParity) {
                    throw new IllegalStateException("Wrong stock return parity");
                }
                count++;
            }
            return count;
        }
    }

    static final class Frame {
        final byte[] data;
        final Lease life;
        final int stockSlot;
        long sequence;
        int nextReturnParity;

        Frame(int bytes, int stockSlot, Stock stock) {
            data = new byte[bytes];
            this.stockSlot = stockSlot;
            life = new Lease(stock);
        }

        final class Lease extends RefTracker {
            private final Stock stock;

            Lease(Stock stock) { this.stock = stock; }

            void open(long seq) { id = IDS[(int) (seq / WINDOW) & 1]; }

            @Override protected void release() { stock.add(Frame.this); }
        }
    }

    static final class Slot { Frame input; }

    static int salt(long seq) { return (int) (seq ^ (seq >>> 7) ^ (seq >>> 17)) & 127; }
    static int pattern(int salt, int offset) { return salt + (offset & 63); }
    static long expected(long seq, int size) { return (long) size * salt(seq) + (long) (size / 64) * 2016; }

    @State(Scope.Thread)
    public static class Pipeline implements EventHandler<Slot> {
        @Param({"arrayBlockingQueue", "mpsc", "bitmap", "drainedBitmap", "flags", "parity"}) public String stock;
        @Param({"none", "text"}) public String ids;
        @Param({"64", "4096", "1048576"}) public int bytes;

        private Stock pool;
        private boolean keyed;
        private final Frame[] inbox = new Frame[WINDOW];
        private Disruptor<Slot> disruptor;
        private RingBuffer<Slot> ring;
        private Thread slow;
        private volatile long delegated = -1;
        private volatile long completed = -1;
        private volatile boolean stop;
        private volatile Throwable failure;
        private long checkedWraps;

        @Setup public void start() {
            if (bytes < 64 || Integer.bitCount(bytes) != 1) throw new IllegalArgumentException("payload size");
            keyed = switch (ids) {
                case "none" -> false;
                case "text" -> true;
                default -> throw new IllegalArgumentException(ids);
            };
            // The producer drains stock. Either downstream thread may return the final right.
            pool = switch (stock) {
                case "arrayBlockingQueue" -> new QueueStock(new ArrayBlockingQueue<>(WINDOW), bytes);
                case "mpsc" -> new QueueStock(new MpscArrayQueue<>(WINDOW), bytes);
                case "bitmap" -> new BitmapStock(bytes);
                case "drainedBitmap" -> new DrainedBitmapStock(bytes);
                case "flags" -> new FlagStock(bytes);
                case "parity" -> new ParityStock(bytes);
                default -> throw new IllegalArgumentException(stock);
            };
            disruptor = new Disruptor<>(Slot::new, RING, Thread.ofPlatform().daemon().factory(),
                    ProducerType.SINGLE, new BusySpinWaitStrategy());
            disruptor.handleEventsWith(this);
            ring = disruptor.start();
            slow = Thread.ofPlatform().daemon().name("slow-reader").start(this::consume);
        }

        void check() {
            if (failure != null) throw new AssertionError("Pipeline failed", failure);
        }

        @Override public void onEvent(Slot slot, long seq, boolean endOfBatch) {
            try {
                Frame input = slot.input;
                slot.input = null;
                try {
                    if (!input.life.retainOwnedReference()) throw new AssertionError("Unexpected admission limit");
                    inbox[(int) seq & (WINDOW - 1)] = input;
                    delegated = seq;
                    // The relay still owns the input after publishing the asynchronous task.
                    int pivot = (int) seq & (bytes - 1);
                    if (input.sequence != seq || input.data[pivot] != (byte) pattern(salt(seq), pivot))
                        throw new AssertionError("Relay read a different checkout");
                } finally {
                    input.life.releaseReference();
                }
            } catch (Throwable problem) {
                failure = problem;
            }
        }

        private void consume() {
            try {
                for (long seq = 0; ; seq++) {
                    // The first item in each window outlives reuse of its ring slot.
                    boolean first = (seq & (WINDOW - 1)) == 0;
                    long required = first ? seq + RING : seq;
                    while (delegated < required) {
                        if (stop || failure != null) return;
                        Thread.onSpinWait();
                    }
                    int index = (int) seq & (WINDOW - 1);
                    Frame task = inbox[index];
                    try {
                        if (task.sequence != seq) throw new AssertionError("Stale asynchronous frame");
                        int sum = 0;
                        for (byte value : task.data) sum += value & 255;
                        if (sum != expected(seq, bytes)) throw new AssertionError("Asynchronous data changed");
                        Blackhole.consumeCPU(256);
                    } finally {
                        task.life.releaseReference();
                        inbox[index] = null;
                    }
                    if (first) checkedWraps++;
                    completed = seq;
                }
            } catch (Throwable problem) {
                failure = problem;
            }
        }

        long submit() {
            long seq = -1;
            for (int n = 0; n < WINDOW; n++) {
                check();
                seq = ring.next();
                Frame input = pool.remove();
                if (keyed) input.life.open(seq);
                int salt = salt(seq);
                for (int i = 0; i < bytes; i++) input.data[i] = (byte) pattern(salt, i);
                input.sequence = seq;
                ring.get(seq).input = input;
                ring.publish(seq);
            }
            return seq;
        }

        void drain(long last) {
            while (completed < last || disruptor.getSequenceValueFor(this) < last) {
                check();
                Thread.onSpinWait();
            }
            check();
        }

        @TearDown public void finish() throws InterruptedException {
            stop = true;
            slow.join(5000);
            disruptor.halt();
            check();
            long count = ring.getCursor() + 1;
            if (slow.isAlive() || completed + 1 != count || checkedWraps * WINDOW != count
                    || pool.size() != WINDOW) throw new AssertionError("Incomplete drain");
            for (Frame frame : inbox) if (frame != null) throw new AssertionError("Task still queued");
            for (int i = 0; i < RING; i++)
                if (ring.get(i).input != null) throw new AssertionError("Ring slot still holds a frame");
        }
    }

    @Benchmark @OperationsPerInvocation(WINDOW)
    public long handoff(Pipeline pipeline) {
        long last = pipeline.submit();
        pipeline.drain(last);
        return last;
    }
}
