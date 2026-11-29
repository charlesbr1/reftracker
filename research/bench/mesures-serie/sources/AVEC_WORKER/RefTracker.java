import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.Objects;
import java.util.function.Consumer;

/**
 * Tracks the shared lifetime of one recyclable object. Each checkout starts with
 * one owned right. Initialize its payload and non-null id before safe publication.
 * Keep the id stable until retirement and choose distinct id values for checkouts
 * that an outstanding weak request could still name.
 *
 * <p>Access the payload while holding a right. Successful acquisition and retention
 * add rights. A handoff moves an existing right to its recipient. Each right must be
 * returned exactly once after its owner's last access, including any right for which
 * a handoff fails. The last return calls {@link #release()} to recycle the object.
 * The application supplies its pool and synchronizes modifications of its payload.
 */
public abstract class RefTracker {
    private static final long RIGHT = 2L;
    private static final long CLOSED = 1L;
    private static final long ADMISSION_WATERMARK = 0xffff_ffffL;
    // Bounds the delayed additions of at most one bulk operation per registered worker.
    private static final int MAX_ADDITIONAL = Integer.MAX_VALUE - 8;

    private static final class Cell {
        private static final int REVIVED = Integer.MIN_VALUE;
        private static final VarHandle RIGHTS;
        private static final VarHandle PINS;
        private static final VarHandle STANDBY;
        static {
            try {
                MethodHandles.Lookup lookup = MethodHandles.lookup();
                RIGHTS = lookup.findVarHandle(Cell.class, "rights", long.class);
                PINS = lookup.findVarHandle(Cell.class, "pins", int.class);
                STANDBY = lookup.findVarHandle(Cell.class, "standby", Cell.class);
            } catch (ReflectiveOperationException failure) {
                throw new ExceptionInInitializerError(failure);
            }
        }

        private volatile long rights = RIGHT;
        // Low bits count weak probes, one per registered worker at most.
        // The high bit permanently marks a weak revival of a transient zero.
        private volatile int pins;
        private volatile Cell standby;

        // Every weak acquisition prepares a successor before it can pin or revive zero.
        // A failed strong CAS means another thread installed a fresh successor.
        private void ensureStandby() {
            if (standby == null) STANDBY.compareAndSet(this, null, new Cell());
        }
    }

    /** Share one domain across the objects served by the same workers. */
    public static final class Domain {
        private final Worker[] workers;
        // Accessed only within register(), while holding the domain monitor.
        private int registeredPrefix;

        /** Set the maximum number of concurrent worker registrations. */
        public Domain(int maxWorkers) {
            if (maxWorkers <= 0) throw new IllegalArgumentException("maxWorkers must be positive");
            workers = new Worker[maxWorkers];
        }

        /** Register during setup, once per thread. Calls on the same thread return the same worker. */
        public synchronized Worker register() {
            Thread thread = Thread.currentThread();
            int limit = registeredPrefix;
            Worker free = null;
            for (int i = 0; i < limit; i++) {
                Worker worker = workers[i];
                if (worker.owner == thread) return worker;
                if (free == null && worker.owner == null) free = worker;
            }
            if (free == null) {
                if (limit == workers.length) throw new IllegalStateException("All worker slots are in use");
                free = new Worker(this);
                workers[limit] = free;
                registeredPrefix = limit + 1;
            }
            free.owner = thread;
            return free;
        }
    }

    public static final class Worker implements AutoCloseable {
        private final Domain domain;
        private volatile Thread owner;
        private boolean inCallback;
        private long openBorrows;

        private Worker(Domain domain) {
            this.domain = domain;
        }

        private void check(Domain expected) {
            if (domain != expected || owner != Thread.currentThread()) {
                throw new IllegalStateException("Use the current thread's worker for this domain");
            }
        }

        /**
         * Run a synchronous read on the requested checkout. A failed acquisition
         * skips the action. Keep this worker registered through the callback,
         * and finish all use of the borrowed payload before returning.
         */
        public <T extends RefTracker> boolean tryUse(T item, String expectedId, Consumer<? super T> action) {
            Objects.requireNonNull(action, "action");
            if (!item.acquireReference(this, expectedId)) return false;
            useAcquired(item, action);
            return true;
        }

        /**
         * Returns a thread-confined right for this checkout, or null if admission
         * fails. Use it in a try-with-resources block on this worker's thread.
         * Each successful call creates a handle that the JVM may optimize away.
         * tryUse offers scoped access with no handle creation.
         */
        public <T extends RefTracker> Borrow<T> tryBorrow(T item, String expectedId) {
            check(domain);
            if (openBorrows == Long.MAX_VALUE) return null;
            if (!item.acquireReference(this, expectedId)) return null;
            return borrowAcquired(item);
        }

        // The caller owns this right and has checked the thread-local capacity.
        private <T extends RefTracker> Borrow<T> borrowAcquired(T item) {
            Borrow<T> borrow;
            try {
                borrow = new Borrow<>(this, item);
            } catch (Error failure) {
                try {
                    item.releaseReference(this);
                } catch (Throwable cleanupFailure) {
                    if (cleanupFailure != failure) failure.addSuppressed(cleanupFailure);
                }
                throw failure;
            }
            openBorrows++;
            return borrow;
        }

        private <T extends RefTracker> void useAcquired(T item, Consumer<? super T> action) {
            boolean enclosingCallback = inCallback;
            inCallback = true;
            try {
                action.accept(item);
            } catch (Throwable failure) {
                inCallback = enclosingCallback;
                dropAfterFailure(item, failure);
                throw failure;
            }
            inCallback = enclosingCallback;
            // The worker was validated during acquisition and could not close during the action.
            ((RefTracker) item).drop();
        }

        private static void dropAfterFailure(RefTracker item, Throwable failure) {
            try {
                item.drop();
            } catch (Throwable cleanupFailure) {
                if (cleanupFailure != failure) failure.addSuppressed(cleanupFailure);
            }
        }

        /** Return the registration at worker shutdown, after completing its tracking calls. */
        @Override public void close() {
            check(domain);
            if (inCallback || openBorrows != 0)
                throw new IllegalStateException("Cannot close a worker while using a borrowed item");
            owner = null;
        }
    }

    /**
     * One local borrow of an exact checkout. Use the item only before close,
     * on the acquiring thread. To share its payload, retain the required additional
     * rights while the borrow is open and publish those rights to their recipients.
     */
    public static final class Borrow<T extends RefTracker> implements AutoCloseable {
        private volatile Worker worker;
        private T item;

        private Borrow(Worker worker, T item) {
            this.worker = worker;
            this.item = item;
        }

        private Worker requireOwner() {
            Worker owner = worker;
            if (owner == null) throw new IllegalStateException("Borrow is closed");
            owner.check(owner.domain);
            return owner;
        }

        public T get() {
            requireOwner();
            return item;
        }

        /** Return this right once. Closing an already closed handle is harmless on any thread. */
        @Override public void close() {
            Worker owner = worker;
            if (owner == null) return;
            owner.check(owner.domain);
            T held = item;
            item = null;
            worker = null;
            try {
                held.releaseReference(owner);
            } finally {
                owner.openBorrows--;
            }
        }
    }

    protected volatile String id;
    private final Domain domain;
    private volatile Cell current = new Cell();

    protected RefTracker(Domain domain) {
        this.domain = Objects.requireNonNull(domain, "domain");
    }

    /** May return this object to the pool. The next checkout may start during the callback. */
    protected abstract void release();

    /** Attempts to acquire from a possibly stale object reference and checkout id. */
    public final boolean acquireReference(Worker worker, String expectedId) {
        Objects.requireNonNull(expectedId, "expectedId");
        worker.check(domain);
        Cell cell = current;
        if (!expectedId.equals(id)) return false;
        cell.ensureStandby();
        Cell.PINS.getAndAdd(cell, 1);
        try {
            if (current != cell || !expectedId.equals(id)) return false;
            long observed = cell.rights;
            if ((observed & CLOSED) != 0 || (observed >>> 1) >= ADMISSION_WATERMARK) return false;
            long previous = (long) Cell.RIGHTS.getAndAdd(cell, RIGHT);
            // This new right prevents retirement until the mark is visible.
            if (previous == 0L) Cell.PINS.getAndBitwiseOr(cell, Cell.REVIVED);
            return (previous & CLOSED) == 0;
        } finally {
            Cell.PINS.getAndAdd(cell, -1);
        }
    }

    /**
     * Duplicate one right owned by the caller. Keep that right until this
     * method returns. Concurrent duplications must each hold their own right.
     */
    public final boolean retainOwnedReference() {
        Cell cell = current;
        long observed = cell.rights;
        if ((observed >>> 1) >= ADMISSION_WATERMARK) return false;
        Cell.RIGHTS.getAndAdd(cell, RIGHT);
        return true;
    }

    /**
     * Retain additional rights in a single counter update while keeping the caller's
     * own right. Use the current thread's registered worker for this object's domain.
     * Concurrent retentions must each hold their own right until the call returns.
     * A true result makes the caller responsible for every added right until it is
     * handed off. A false result adds no right. Zero is a successful no-op.
     *
     * @param additional the number of new rights, from 0 through Integer.MAX_VALUE - 8
     * @return true on success, false if the counter's admission limit was reached
     * @throws IllegalArgumentException for an unsupported number of rights
     */
    public final boolean retainOwnedReferences(Worker worker, int additional) {
        worker.check(domain);
        if (additional < 0 || additional > MAX_ADDITIONAL)
            throw new IllegalArgumentException("Unsupported number of additional rights");
        if (additional == 0) return true;
        Cell cell = current;
        if ((cell.rights >>> 1) > ADMISSION_WATERMARK - additional) return false;
        Cell.RIGHTS.getAndAdd(cell, RIGHT * additional);
        return true;
    }

    /**
     * Return one owned right. A non-null mismatched id skips the return. Repeating
     * a return with a matching id can consume another owner's right.
     */
    public final void releaseReference(Worker worker, String expectedId) {
        worker.check(domain);
        if (expectedId != null && !expectedId.equals(id)) return;
        drop();
    }

    /**
     * Return one owned right after the caller's final access to the payload. A
     * recipient of a safely transferred right may call this without registering.
     * Each right must be returned exactly once, including if other owners remain.
     */
    public final void releaseReference() {
        drop();
    }

    /** Return one owned right after validating the current worker and its domain. */
    public final void releaseReference(Worker worker) {
        releaseReference(worker, null);
    }

    private void drop() {
        if (tryRetire()) release();
    }

    // End this frame before invoking a possibly reentrant application callback.
    private boolean tryRetire() {
        Cell cell = current;
        // We keep our own right until this CAS, so the checkout cannot change.
        long observed = cell.rights;
        boolean last = observed == RIGHT;
        if (Cell.RIGHTS.compareAndSet(cell, observed, last ? CLOSED : observed - RIGHT)) {
            if (!last) return false;
        } else {
            // Only a weak acquisition can revive zero after our decrement. It
            // forces detachment before a different checkout can reuse this cell.
            long previous = (long) Cell.RIGHTS.getAndAdd(cell, -RIGHT);
            if (previous != RIGHT || !Cell.RIGHTS.compareAndSet(cell, 0L, CLOSED)) return false;
        }
        id = null;
        if (cell.pins != 0) {
            Cell successor = cell.standby;
            // Retiring this identity permanently lets Java collect a detached
            // cell as soon as readers finish, without retaining its descendants.
            cell.standby = null;
            current = successor;
        } else {
            // In-flight operations that pin later must validate the checkout again.
            Cell.RIGHTS.setVolatile(cell, RIGHT);
        }
        return true;
    }
}
