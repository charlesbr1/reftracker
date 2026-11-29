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
    private static final long MAX_ADMITTED_PROBES = Integer.MAX_VALUE;

    private static final class Cell {
        private static final long REVIVED = Long.MIN_VALUE;
        private static final VarHandle RIGHTS;
        private static final VarHandle PINS;
        private static final VarHandle STANDBY;
        static {
            try {
                MethodHandles.Lookup lookup = MethodHandles.lookup();
                RIGHTS = lookup.findVarHandle(Cell.class, "rights", long.class);
                PINS = lookup.findVarHandle(Cell.class, "pins", long.class);
                STANDBY = lookup.findVarHandle(Cell.class, "standby", Cell.class);
            } catch (ReflectiveOperationException failure) {
                throw new ExceptionInInitializerError(failure);
            }
        }

        private volatile long rights = RIGHT;
        // The low 63 bits count active probes, at most one per live Java thread.
        // The high bit permanently marks a weak revival of a transient zero.
        private volatile long pins;
        private volatile Cell standby;

        // Every weak acquisition prepares a successor before it can pin or revive zero.
        // A failed strong CAS means another thread installed a fresh successor.
        private void ensureStandby() {
            if (standby == null) STANDBY.compareAndSet(this, null, new Cell());
        }
    }

    protected volatile String id;
    private volatile Cell current = new Cell();

    protected RefTracker() {}

    /** May return this object to the pool. The next checkout may start during the callback. */
    protected abstract void release();

    /**
     * Acquire one right on the named checkout from a possibly stale Java reference.
     * Returns false on an id mismatch, retirement or admission limit. At most
     * Integer.MAX_VALUE simultaneous probes per cell may proceed to the counter.
     * Prepare the id and payload before publication and publish handles safely.
     */
    public final boolean acquireReference(String expectedId) {
        Objects.requireNonNull(expectedId, "expectedId");
        Cell cell = current;
        if (!expectedId.equals(id)) return false;
        cell.ensureStandby();
        long pinsBefore = (long) Cell.PINS.getAndAdd(cell, 1L);
        try {
            // This region does not call user code. Each probe occupies one live thread.
            if ((pinsBefore & Long.MAX_VALUE) >= MAX_ADMITTED_PROBES) return false;
            if (current != cell || !expectedId.equals(id)) return false;
            long observed = cell.rights;
            if ((observed & CLOSED) != 0 || (observed >>> 1) >= ADMISSION_WATERMARK) return false;
            long previous = (long) Cell.RIGHTS.getAndAdd(cell, RIGHT);
            // A successful acquisition from zero holds its right until the mark is visible.
            if (previous == 0L) Cell.PINS.getAndBitwiseOr(cell, Cell.REVIVED);
            return (previous & CLOSED) == 0;
        } finally {
            Cell.PINS.getAndAdd(cell, -1L);
        }
    }

    /** Duplicate one already-owned right. */
    public final boolean retainOwnedReference() {
        return retainOwnedReferences(1);
    }

    /**
     * Add rights while keeping the caller's original right through this call.
     * Each concurrent call must own its own right. A successful caller owns all
     * the new rights until it transfers them. A refusal adds none. Zero succeeds
     * without changing the counter. No reader or producer registration is required.
     *
     * @param additional the nonnegative number of rights to add
     * @return true on success, false when the admission watermark is reached
     * @throws IllegalArgumentException if additional is negative
     */
    public final boolean retainOwnedReferences(int additional) {
        if (additional < 0) throw new IllegalArgumentException("Negative number of additional rights");
        if (additional == 0) return true;
        Cell cell = current;
        // The raw word can use bit 63. Decode the unsigned count with >>>.
        if ((cell.rights >>> 1) > ADMISSION_WATERMARK - additional) return false;
        Cell.RIGHTS.getAndAdd(cell, RIGHT * additional);
        return true;
    }

    /** Return one owned right. A non-null mismatched id leaves the count unchanged. */
    public final void releaseReference(String expectedId) {
        if (expectedId == null || expectedId.equals(id)) releaseReference();
    }

    /** Return one owned right exactly once, after the owner's final use of the payload. */
    public final void releaseReference() {
        if (tryRetire()) release();
    }

    /** Run a scoped action on the requested checkout. Failed acquisition skips the action. */
    public static <T extends RefTracker> boolean tryUse(T item, String expectedId, Consumer<? super T> action) {
        Objects.requireNonNull(action, "action");
        if (!item.acquireReference(expectedId)) return false;
        try {
            action.accept(item);
        } catch (Throwable failure) {
            dropAfterFailure(item, failure);
            throw failure;
        }
        item.releaseReference();
        return true;
    }

    private static void dropAfterFailure(RefTracker item, Throwable failure) {
        try {
            item.releaseReference();
        } catch (Throwable cleanupFailure) {
            if (cleanupFailure != failure) failure.addSuppressed(cleanupFailure);
        }
    }

    /** Obtain a thread-confined AutoCloseable handle for the named checkout. */
    public static <T extends RefTracker> Borrow<T> tryBorrow(T item, String expectedId) {
        if (!item.acquireReference(expectedId)) return null;
        try {
            return new Borrow<>(item);
        } catch (Error failure) {
            dropAfterFailure(item, failure);
            throw failure;
        }
    }

    /** A successful tryBorrow creates a handle. Use it and close it on the acquiring thread. */
    public static final class Borrow<T extends RefTracker> implements AutoCloseable {
        private volatile Thread owner;
        private T item;

        private Borrow(T item) {
            this.item = item;
            owner = Thread.currentThread();
        }

        public T get() {
            if (owner != Thread.currentThread()) throw new IllegalStateException("Use an open borrow on its owning thread");
            return item;
        }

        @Override public void close() {
            Thread thread = owner;
            if (thread == null) return;
            if (thread != Thread.currentThread()) throw new IllegalStateException("Close an open borrow on its owning thread");
            T held = item;
            item = null;
            owner = null;
            held.releaseReference();
        }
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
