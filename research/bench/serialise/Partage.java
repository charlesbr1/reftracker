package bench;

import io.netty.util.AbstractReferenceCounted;
import io.netty.util.ReferenceCounted;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.IdentityHashMap;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;
import org.openjdk.jmh.infra.BenchmarkParams;

@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class Partage {
    static final int BATCH = 16;
    static final int READERS = 3;
    static final String[] IDS = {"pair", "impair"};
    public enum Mode { SANS_WORKER, AVEC_WORKER, MAIL_2017, NETTY, NEUF_GC, BARRIERE }

    // The allocated-and-collected variant consists only of this object and its byte array.
    // Every mode executes the same fill and read methods on the same layout for these fields.
    static class Frame {
        final byte[] bytes;
        long sequence;
        Frame(int size) { bytes = new byte[size]; }

        @CompilerControl(CompilerControl.Mode.DONT_INLINE)
        void fill(long seq) {
            sequence = seq;
            int seed = seed(seq);
            for (int i=0; i<bytes.length; i++) bytes[i] = (byte)(seed + i);
        }
        @CompilerControl(CompilerControl.Mode.DONT_INLINE)
        long read(long seq) {
            if (sequence != seq) throw new AssertionError("Premature reuse");
            int sum=0;
            for (byte b : bytes) sum += b & 255;
            return signal(seq,sum,bytes[0] & 255);
        }
        void consumed() { }
    }

    static int seed(long seq) { return (int)(seq ^ (seq >>> 8)) & 255; }
    static long signal(long seq, int sum, int first) {
        return Long.rotateLeft(seq, 17) ^ (sum * 0x9e3779b1L + first);
    }

    static abstract class Recyclable extends Frame {
        static final VarHandle AVAILABLE;
        static {
            try {
                AVAILABLE = MethodHandles.lookup().findVarHandle(Recyclable.class,"available",boolean.class);
            } catch (ReflectiveOperationException e) { throw new ExceptionInInitializerError(e); }
        }
        volatile boolean available = true;
        long loans, returns;
        Recyclable(int size) { super(size); }

        final void take(long seq) {
            if (!AVAILABLE.compareAndSet(this,true,false)) throw new AssertionError("Stock exhausted");
            loans++;
            fill(seq);
            // No deferred acquisition is outstanding beyond the end of a batch.
            split(IDS[(int)(loans & 1)]);
        }
        final void recycled() { returns++; available=true; }
        abstract void split(String id);
    }

    static final class NewFrame extends Recyclable {
        final class Counter extends candidate.RefTracker {
            Counter() { super(); }
            void arm(String key) { id=key; }
            @Override protected void release() { recycled(); }
        }
        final Counter counter;
        NewFrame(int size) { super(size); counter=new Counter(); }
        @Override void split(String key) {
            counter.arm(key);
            if (!counter.retainOwnedReferences(READERS - 1)) throw new AssertionError("Admission");
        }
        @Override void consumed() { counter.releaseReference(); }
    }

    static final class Previous extends Recyclable {
        final class Counter extends precedent.RefTracker {
            Counter(Domain domain) { super(domain); }
            void arm(String key) { id=key; }
            @Override protected void release() { recycled(); }
        }
        final precedent.RefTracker.Worker producer;
        final Counter counter;
        Previous(int size, precedent.RefTracker.Domain domain, precedent.RefTracker.Worker worker) {
            super(size); counter=new Counter(domain); producer=worker;
        }
        @Override void split(String key) {
            counter.arm(key);
            if (!counter.retainOwnedReferences(producer,READERS-1)) throw new AssertionError("Admission");
        }
        @Override void consumed() { counter.releaseReference(); }
    }

    static final class Original extends Recyclable {
        final class Counter extends mail.RefTracker {
            void arm(String key) { id=key; }
            @Override protected void release() { recycled(); }
        }
        final Counter counter=new Counter();
        Original(int size) { super(size); }
        @Override void split(String key) {
            counter.arm(key);
            if (!counter.acquireReference(key) || !counter.acquireReference(key)) throw new AssertionError("Mail admission");
        }
        @Override void consumed() { counter.releaseReference(); }
    }

    static final class Native extends Recyclable {
        final class Counter extends AbstractReferenceCounted {
            @Override public ReferenceCounted touch(Object hint) { return this; }
            @Override protected void deallocate() { setRefCnt(1); recycled(); }
        }
        final Counter counter=new Counter();
        Native(int size) { super(size); }
        @Override void split(String key) { counter.retain(READERS-1); }
        @Override void consumed() { counter.release(); }
    }

    static final class Reader implements Runnable {
        final Pipeline pipe;
        final Thread thread;
        volatile long entered, done;
        long sum, rendezvous;
        Reader(Pipeline pipe) {
            this.pipe=pipe;
            thread=Thread.ofPlatform().daemon().unstarted(this);
        }
        @Override public void run() {
            try {
                for (long first=1; ; first+=BATCH) {
                    while (pipe.published < first) {
                        if (pipe.stop) return;
                        Thread.onSpinWait();
                    }
                    for (int i=0; i<BATCH; i++) {
                        Frame frame=pipe.batch[i];
                        try {
                            if (i==0) {
                                entered=first;
                                for (Reader peer:pipe.readers) {
                                    while (peer.entered < first) {
                                        if (pipe.failure != null) throw new AssertionError(pipe.failure);
                                        Thread.onSpinWait();
                                    }
                                }
                                rendezvous++;
                            }
                            sum += frame.read(first+i);
                        } finally { synchronized (frame) { frame.consumed(); } }
                    }
                    done=first+BATCH-1;
                }
            } catch (Throwable t) { pipe.failure=t; }
        }
    }

    @State(Scope.Thread)
    public static class Pipeline {
        @Param public Mode mode;
        @Param({"64","4096"}) public int size;
        final Frame[] batch=new Frame[BATCH];
        final Reader[] readers=new Reader[READERS];
        Frame[] stock;
        precedent.RefTracker.Worker producer;
        int[] expectedSums = new int[256];
        volatile long published;
        volatile boolean stop;
        volatile Throwable failure;

        @Setup public void setup(BenchmarkParams params) {
            if (params.getThreads()!=1) throw new AssertionError();
            for (int start=0; start<256; start++)
                for (int i=0; i<size; i++) expectedSums[start] += (start+i)&255;
            if (mode != Mode.NEUF_GC) {
                stock=new Frame[BATCH];
                var old = mode==Mode.AVEC_WORKER ? new precedent.RefTracker.Domain(1) : null;
                if (old != null) producer=old.register();
                for (int i=0;i<BATCH;i++) stock[i]=switch(mode) {
                    case SANS_WORKER -> new NewFrame(size);
                    case AVEC_WORKER -> new Previous(size,old,producer);
                    case MAIL_2017 -> new Original(size);
                    case NETTY -> new Native(size);
                    case BARRIERE -> new Frame(size);
                    default -> throw new AssertionError();
                };
            }
            for (int i=0;i<READERS;i++) readers[i]=new Reader(this);
            for (Reader r:readers) r.thread.start();
        }

        void prepare(long first) {
            for (int i=0; i<BATCH; i++) {
                long seq=first+i;
                Frame f;
                switch(mode) {
                    case NEUF_GC -> { f=new Frame(size); f.fill(seq); }
                    case BARRIERE -> { f=stock[i]; f.fill(seq); }
                    default -> { Recyclable r=(Recyclable)stock[i]; r.take(seq); f=r; }
                }
                batch[i]=f;
            }
        }

        @TearDown public void verify() throws InterruptedException {
            stop=true;
            long expected=0;
            for (long n=1;n<=published;n++) {
                int seed=seed(n);
                expected+=signal(n,expectedSums[seed],seed);
            }
            for (Reader r: readers) {
                r.thread.join(10000);
                if (r.done!=published || r.thread.isAlive() || r.sum!=expected || r.rendezvous!=published/BATCH || failure!=null)
                    throw new AssertionError("Reader integrity",failure);
            }
            if (published<=0) throw new AssertionError("No work");
            if (stock!=null) {
                var seen=new IdentityHashMap<Frame,Boolean>();
                for (int i=0;i<BATCH;i++) {
                    Frame f=stock[i];
                    if (f!=batch[i] || seen.put(f,true)!=null || f.sequence!=published-BATCH+i+1)
                        throw new AssertionError("Stock or sequence");
                    if (f instanceof Recyclable r && (!r.available || r.returns!=published/BATCH || r.loans!=r.returns))
                        throw new AssertionError("Recycling");
                    if (f instanceof Native r && r.counter.refCnt()!=1) throw new AssertionError("Netty count");
                }
            }
            if (producer!=null) producer.close();
        }
    }

    @Benchmark @OperationsPerInvocation(BATCH)
    public long dispatch(Pipeline p) {
        long first=p.published+1;
        p.prepare(first);
        long last=first+BATCH-1;
        p.published=last;
        for (Reader r:p.readers) {
            while (r.done!=last) {
                if (p.failure!=null) throw new AssertionError(p.failure);
                Thread.onSpinWait();
            }
        }
        return last;
    }
}
