package reftracker;

import java.lang.reflect.Field;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

public final class VerifierDirect {
    static final long WATERMARK = 0xffff_ffffL;
    static final int MAX_ADDITIONAL = Integer.MAX_VALUE;

    static final class Frame extends RefTracker {
        int generation, checksum;
        final int[] results = new int[3];
        final AtomicInteger returns = new AtomicInteger();
        Runnable onRecycle;
        Frame() { id = "A"; }
        @Override protected void release() {
            require(id == null);
            returns.incrementAndGet();
            if (onRecycle != null) onRecycle.run();
        }
    }

    static void require(boolean ok) { if (!ok) throw new AssertionError(); }
    static void expect(Class<? extends Throwable> type, Runnable action) {
        try { action.run(); }
        catch (Throwable ex) {
            if (type.isInstance(ex)) return;
            throw new AssertionError(ex);
        }
        throw new AssertionError("Expected " + type.getName());
    }
    static void await(CountDownLatch latch) {
        try { require(latch.await(10, TimeUnit.SECONDS)); }
        catch (InterruptedException ex) { throw new AssertionError(ex); }
    }
    static long word(Frame f) throws ReflectiveOperationException {
        Field current = RefTracker.class.getDeclaredField("current");
        current.setAccessible(true);
        Object cell = current.get(f);
        Field value = cell.getClass().getDeclaredField("rights");
        value.setAccessible(true);
        return value.getLong(cell);
    }

    static void boundaries() throws Exception {
        var f = new Frame();
        for (int n : new int[]{Integer.MIN_VALUE,-1}) {
            expect(IllegalArgumentException.class, () -> f.retainOwnedReferences(n));
            require(word(f) == 2);
        }
        require(f.retainOwnedReferences(0) && word(f) == 2);
        require(f.retainOwnedReferences(MAX_ADDITIONAL));
        require(word(f) == 2L * (1L + MAX_ADDITIONAL));
        require(f.retainOwnedReferences(MAX_ADDITIONAL));
        long remaining = WATERMARK - 1L - 2L * MAX_ADDITIONAL;
        require(!f.retainOwnedReferences(Math.toIntExact(remaining + 1)));
        require(word(f) == 2L * (WATERMARK - remaining));
        require(f.retainOwnedReferences(Math.toIntExact(remaining)));
        require(word(f) == 2L * WATERMARK);
        require(!f.retainOwnedReferences(1) && !f.retainOwnedReference());
        require(!f.acquireReference("A") && f.retainOwnedReferences(0));
        require(word(f) == 2L * WATERMARK && f.returns.get() == 0);
        // This fixture ends with billions of owned credits. No checkout or callback is
        // claimed for this fixture afterwards. No private counter was modified by the test.
    }

    static void shared() throws Exception {
        var f = new Frame();
        var entered = new CountDownLatch(3);
        var proceed = new CountDownLatch(1);
        var recycledBy = new AtomicReference<Thread>();
        try (var tasks = Executors.newFixedThreadPool(3)) {
            f.generation = 127;
            f.checksum = 127 * 31;
            f.onRecycle = () -> {
                // Every result was written AFTER the last input latch. No join, output
                // latch or signalling from a reader precedes this check. Visibility must
                // come from the chain of debits ending at this final callback.
                require(f.results[0] == 1 && f.results[1] == 4 && f.results[2] == 9);
                recycledBy.set(Thread.currentThread());
            };
            require(f.retainOwnedReferences(3));
            Future<?>[] futures = new Future<?>[3];
            for (int i=0; i<3; i++) {
                int lane = i;
                futures[i] = tasks.submit(() -> {
                    entered.countDown();
                    await(proceed);
                    try {
                        require(f.returns.get() == 0 && f.generation == 127 && f.checksum == 127 * 31);
                        f.results[lane] = (lane + 1) * (lane + 1);
                    } finally {
                        // The transferred right belongs to this reader.
                        f.releaseReference();
                    }
                });
            }
            await(entered);
            f.releaseReference();
            require(f.returns.get() == 0);
            proceed.countDown();
            for (var future : futures) future.get(10, TimeUnit.SECONDS);
            require(f.returns.get() == 1 && recycledBy.get() != Thread.currentThread());
        }
    }

    static void publicationById() throws Exception {
        var f = new Frame();
        f.id = null;
        var waiting = new CountDownLatch(1);
        try (var tasks = Executors.newSingleThreadExecutor()) {
            Future<?> future = tasks.submit(() -> {
                waiting.countDown();
                long until = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
                while (!RefTracker.tryUse(f, "B", x -> require(x.generation == 23 && x.checksum == 23*31))) {
                    if (System.nanoTime() - until >= 0) throw new AssertionError("Missing publication");
                    Thread.onSpinWait();
                }
            });
            // Reader -> producer signalling only. Volatile id publication carries the new
            // ordinary payload values from producer to reader.
            await(waiting);
            f.generation = 23;
            f.checksum = 23*31;
            f.id = "B";
            future.get(10,TimeUnit.SECONDS);
            require(!f.acquireReference("A"));
            f.releaseReference("A");
            require(f.returns.get() == 0);
            f.releaseReference("B");
            require(f.returns.get() == 1);
        }
    }

    static void partialSubmission() throws Exception {
        var f = new Frame();
        var admitted = new CountDownLatch(1);
        var finish = new CountDownLatch(1);
        var applicationError = new IllegalStateException("application");
        try (var accepted = Executors.newSingleThreadExecutor();
             var rejected = Executors.newSingleThreadExecutor()) {
            rejected.shutdown();  // AbortPolicy on this known shutdown ExecutorService: never ran.
            require(f.retainOwnedReferences(3)); // Root + three credits to distribute.
            Future<?> first = accepted.submit(() -> {
                admitted.countDown();
                await(finish);
                try { throw applicationError; } finally { f.releaseReference(); }
            });
            await(admitted);
            int neverHandedOff = 2; // A second submission is about to be rejected and a third is unattempted.
            try {
                rejected.execute(() -> { throw new AssertionError("Unexpected execution"); });
                throw new AssertionError("Expected rejection");
            } catch (RejectedExecutionException expected) {
                while (neverHandedOff-- > 0) f.releaseReference();
            }
            f.releaseReference(); // root
            require(f.returns.get() == 0);
            finish.countDown();
            try {
                first.get(10,TimeUnit.SECONDS);
                throw new AssertionError("Missing task failure");
            } catch (ExecutionException x) { require(x.getCause() == applicationError); }
            require(f.returns.get() == 1);
        }
    }

    static void callbackReentry() {
        var f = new Frame();
        var callbacks = new AtomicInteger();
        f.onRecycle = () -> {
            if (callbacks.incrementAndGet() == 1) {
                require(f.returns.get() == 1 && f.id == null);
                f.id = "B"; // Immediate next checkout during callback.
                require(f.retainOwnedReferences(2));
                f.releaseReference();
                f.releaseReference();
                require(f.returns.get() == 1 && "B".equals(f.id));
                f.releaseReference();
            }
        };
        f.releaseReference();
        require(f.returns.get() == 2 && callbacks.get() == 2 && f.id == null);
        var payload = new IllegalArgumentException("action");
        var recycle = new IllegalStateException("recycling");
        f.id = "C";
        f.onRecycle = () -> { throw recycle; };
        try {
            RefTracker.tryUse(f,"C",x -> { f.releaseReference(); throw payload; });
            throw new AssertionError("Missing failure");
        } catch (IllegalArgumentException ex) {
            require(ex == payload && ex.getSuppressed().length == 1 && ex.getSuppressed()[0] == recycle);
        }
        require(f.returns.get() == 3 && f.id == null);
    }

    // A synthetic representation boundary. Reaching this state solely via the
    // API would require billions of concurrent prechecks; the arithmetic proof
    // covers that case without relying on physically instantiating them.
    static void rawUnsignedBoundary() throws Exception {
        var f = new Frame();
        Field current = RefTracker.class.getDeclaredField("current");
        current.setAccessible(true);
        Object cell = current.get(f);
        Field rights = cell.getClass().getDeclaredField("rights");
        rights.setAccessible(true);
        for (long raw : new long[]{Long.MIN_VALUE, Long.MIN_VALUE+2, -2L}) {
            rights.setLong(cell, raw);
            require(!f.retainOwnedReference() && !f.retainOwnedReferences(Integer.MAX_VALUE));
            require(!f.acquireReference("A") && f.retainOwnedReferences(0));
            require(word(f)==raw);
            f.releaseReference();
            require(word(f)==raw-2 && f.returns.get()==0);
        }
    }

    static void scoped() throws Exception {
        var f = new Frame();
        var borrow = RefTracker.tryBorrow(f, "A");
        require(borrow != null && borrow.get() == f);
        try (var exec = Executors.newSingleThreadExecutor()) {
            exec.submit(() -> {
                expect(IllegalStateException.class, borrow::get);
                expect(IllegalStateException.class, borrow::close);
            }).get(10,TimeUnit.SECONDS);
            f.releaseReference();
            require(f.returns.get() == 0 && RefTracker.tryBorrow(f,"old") == null);
            borrow.close();
            require(f.returns.get()==1);
            expect(IllegalStateException.class,borrow::get);
            exec.submit(borrow::close).get(10,TimeUnit.SECONDS);
            require(f.returns.get()==1);
        }
    }

    private static final class Copyable extends RefTracker implements Cloneable {
        final Object payload = new Object();
        int returns;
        @Override protected void release() { returns++; }
        Copyable copy() throws CloneNotSupportedException { return (Copyable) super.clone(); }
    }

    static void independentClone() throws CloneNotSupportedException {
        for (long key : new long[]{0, Long.MIN_VALUE, 7}) {
            var original = new Copyable();
            if (key == 7) original.setCheckoutId("A");
            else original.setCheckoutId(key);
            var copy = original.copy();
            require(copy != original && copy.payload == original.payload);
            original.releaseReference();
            original.setCheckoutId("B");
            require(!copy.acquireReference("A") && !copy.acquireReference(key));
            copy.setCheckoutId("copy");
            require(copy.acquireReference("copy"));
            original.releaseReference("B");
            require(original.returns == 2 && copy.returns == 0);
            copy.releaseReference();
            require(copy.returns == 0);
            copy.releaseReference();
            require(copy.returns == 1 && original.returns == 2);
        }
        System.out.println("Cloning keeps the payload shallow and isolates checkout keys, rights and callbacks");
    }

    static void duplicateScopedReturn() throws Exception {
        var f = new Frame();
        var scoped = RefTracker.tryBorrow(f, "A");
        require(scoped != null);
        var entered = new CountDownLatch(1);
        var finish = new CountDownLatch(1);
        try (var executor = Executors.newSingleThreadExecutor()) {
            var reader = executor.submit(() -> {
                entered.countDown();
                await(finish);
                require(f.returns.get() == 0 && "A".equals(f.id));
                f.releaseReference(); // The initial right was transferred to this reader.
            });
            try {
                await(entered);
                scoped.close();
                scoped.close();
                require(f.returns.get() == 0);
            } finally {
                finish.countDown();
            }
            reader.get(10, TimeUnit.SECONDS);
            require(f.returns.get() == 1);
        }

        f.id = "B";
        var next = RefTracker.tryBorrow(f, "B");
        require(next != null);
        f.releaseReference();
        scoped.close();
        require(f.returns.get() == 1);
        f.onRecycle = () -> {
            next.close(); // Reentry while the outer close is still unwinding.
            throw new IllegalStateException("recycle");
        };
        expect(IllegalStateException.class, next::close);
        next.close();
        require(f.returns.get() == 2);
        System.out.println("Duplicate scoped close preserves a reader's right, reuse and callback failure");
    }

    static void continuousAcquisition() throws Exception {
        var f=new Frame();
        var start=new CountDownLatch(1);
        var error=new AtomicReference<Throwable>();
        Thread[] threads=new Thread[8];
        Runnable exercise=() -> {
            try {
                await(start);
                for (int i=0;i<10_000;i++) {
                    require(f.acquireReference("A"));
                    f.releaseReference();
                }
            } catch (Throwable t) { error.compareAndSet(null,t); }
        };
        for (int i=0;i<threads.length;i++) {
            threads[i] = i%2 == 0 ? Thread.ofPlatform().start(exercise) : Thread.ofVirtual().start(exercise);
        }
        start.countDown();
        for (Thread thread : threads) {
            thread.join(10_000);
            require(!thread.isAlive());
        }
        if (error.get()!=null) throw new AssertionError(error.get());
        require(word(f)==2 && f.returns.get()==0);
        f.releaseReference();
        require(f.returns.get()==1);
        System.out.println("OK 80000 valid id acquisitions from four virtual and four platform threads; no spurious refusal");
    }

    public static void main(String[] args) throws Exception {
        boundaries(); rawUnsignedBoundary(); scoped(); duplicateScopedReturn(); independentClone(); shared(); continuousAcquisition(); publicationById(); partialSubmission(); callbackReentry();
        System.out.println("OK bounded admission through the real watermark, "
                + "three unregistered owners, visible writes, one final recycle, rejection and reentry");
    }
}
