package bench;

import com.lmax.disruptor.BusySpinWaitStrategy;
import com.lmax.disruptor.RingBuffer;
import com.lmax.disruptor.Sequence;
import io.netty.util.AbstractReferenceCounted;
import org.apache.commons.pool2.BasePooledObjectFactory;
import org.apache.commons.pool2.PooledObject;
import org.apache.commons.pool2.impl.*;
import org.eclipse.jetty.io.ArrayByteBufferPool;
import org.eclipse.jetty.io.RetainableByteBuffer;
import reftracker.RefTracker;
import java.lang.management.ManagementFactory;
import java.util.concurrent.ArrayBlockingQueue;

/** Post-GC live payload and stock. A parent process samples RSS at each checkpoint. */
public final class HeapFootprint {
    static volatile Stock stock;
    static volatile Object[] active;

    static final class Plain {
        final byte[] bytes;
        Plain(int size) { bytes = new byte[size]; }
    }
    static final class Synced {
        final byte[] bytes;
        final Stock home;
        int owners = 1;
        Synced(Stock home) { this.home = home; bytes = new byte[home.size]; }
        synchronized void retain(int n) { owners += n; }
        synchronized void drop() {
            if (--owners == 0) { owners = 1; home.queue.add(this); }
        }
    }
    static final class Tracked extends RefTracker {
        final Stock home;
        final byte[] bytes;
        Tracked(Stock home) { this.home = home; bytes = new byte[home.size]; }
        void open() { id = "sample"; }
        @Override protected void release() { home.queue.add(this); }
    }
    static final class Net extends AbstractReferenceCounted {
        final Stock home;
        final byte[] bytes;
        Net(Stock home) { this.home = home; bytes = new byte[home.size]; }
        @Override public Net touch(Object hint) { return this; }
        @Override protected void deallocate() { setRefCnt(1); home.queue.add(this); }
    }
    enum Mode { GC, SYNCHRONIZED, REFTRACKER, REFTRACKER_ID, NETTY, JETTY, RING, COMMONS }
    static final class Stock {
        final Mode mode;
        final int size, count;
        ArrayBlockingQueue<Object> queue;
        GenericObjectPool<Plain> commons;
        ArrayByteBufferPool jetty;
        RingBuffer<Plain> ring;
        Stock(Mode m, int n, int bytes) {
            mode = m; count = n; size = bytes;
            switch (m) {
                case RING -> {
                    ring = RingBuffer.createSingleProducer(() -> new Plain(size), n, new BusySpinWaitStrategy());
                    ring.addGatingSequences(new Sequence(), new Sequence(), new Sequence());
                }
                case COMMONS -> {
                    var config = new GenericObjectPoolConfig<Plain>();
                    config.setJmxEnabled(false);
                    config.setMaxTotal(n); config.setMaxIdle(n);
                    commons = new GenericObjectPool<>(new BasePooledObjectFactory<Plain>() {
                        public Plain create() { return new Plain(size); }
                        public PooledObject<Plain> wrap(Plain p) { return new DefaultPooledObject<>(p); }
                    }, config);
                }
                case JETTY -> jetty = new ArrayByteBufferPool(0, bytes, 2 * bytes, n, 128L << 20, 128L << 20);
                case GC -> { }
                default -> queue = new ArrayBlockingQueue<>(n);
            }
        }
        Object take(int index) throws Exception {
            return switch (mode) {
                case GC -> new Plain(size);
                case RING -> ring.get(index);
                case COMMONS -> commons.borrowObject();
                case JETTY -> {
                    var b = jetty.acquire(size, false);
                    if (b.capacity() != size || b.isDirect()) throw new AssertionError();
                    b.retain(); b.retain();
                    yield b;
                }
                case NETTY -> {
                    var f = new Net(this); f.retain(2); yield f;
                }
                case SYNCHRONIZED -> {
                    var f = new Synced(this); f.retain(2); yield f;
                }
                case REFTRACKER, REFTRACKER_ID -> {
                    var f = new Tracked(this); f.open();
                    if (!f.retainOwnedReferences(2)) throw new AssertionError();
                    if (mode == Mode.REFTRACKER_ID) {
                        if (!f.acquireReference("sample")) throw new AssertionError();
                        f.releaseReference();
                    }
                    yield f;
                }
            };
        }
        void give(Object frame) {
            switch (mode) {
                case SYNCHRONIZED -> { var f = (Synced)frame; f.drop(); f.drop(); f.drop(); }
                case REFTRACKER, REFTRACKER_ID -> {
                    var f = (Tracked)frame; f.releaseReference(); f.releaseReference(); f.releaseReference();
                }
                case NETTY -> { var f = (Net)frame; f.release(); f.release(); f.release(); }
                case JETTY -> { var f = (RetainableByteBuffer)frame; f.release(); f.release(); f.release(); }
                case COMMONS -> commons.returnObject((Plain)frame);
                default -> { }
            }
        }
        long idleCount() {
            return switch (mode) {
                case GC -> 0;
                case RING -> count;
                case COMMONS -> commons.getNumIdle();
                case JETTY -> jetty.getAvailableHeapByteBufferCount();
                default -> queue.size();
            };
        }
    }

    static void fill(Mode mode, int count, int size) throws Exception {
        stock = new Stock(mode, count, size);
        active = new Object[count];
        for (int i = 0; i < count; i++) active[i] = stock.take(i);
    }
    static void giveAll() {
        for (Object f : active) stock.give(f);
        active = null;
    }
    static void checkpoint(String label, boolean report) throws Exception {
        var memory = ManagementFactory.getMemoryMXBean();
        for (int i = 0; i < 3; i++) { System.gc(); Thread.sleep(20); }
        long live = memory.getHeapMemoryUsage().getUsed();
        if (report) {
            System.out.println(label + " " + live);
            System.out.flush();
            if (System.in.read() < 0) throw new AssertionError("Missing observer");
        }
    }
    public static void main(String[] args) throws Exception {
        Mode mode = Mode.valueOf(args[0]);
        int size = Integer.parseInt(args[1]);
        int count = Integer.parseInt(args[2]);
        fill(mode, 32, size); giveAll(); stock.idleCount();
        if (mode == Mode.COMMONS) stock.commons.close();
        stock = null;
        checkpoint("warm", false);
        checkpoint("baseline", true);
        fill(mode, count, size);
        checkpoint("active", true);
        giveAll();
        long idle = stock.idleCount();
        if (idle != (mode == Mode.GC ? 0 : count)) throw new AssertionError("Idle count " + idle);
        checkpoint("idle", true);
    }
}
